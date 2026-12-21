// Tests for the review gate. Run: node --test api-spike/test/review.test.js
// The registry folder is replaced by an in-memory map behind fetch(), with the two blob
// behaviours the code relies on: ETags, and conditional writes that refuse a stale version.
const test = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("crypto");

// The library refuses to start without its seven settings. None is used for real here.
for (const k of ["LISTMONK_BASE_URL", "LISTMONK_USER", "LISTMONK_KEY", "LISTMONK_MANAGE_USER", "LISTMONK_MANAGE_KEY"]) process.env[k] = "unused";
process.env.SIGNING_SECRET = "test-signing-secret";
process.env.BLOB_SAS = "sig=test";

const lib = require("../shared/lib");
const review = require("../review/index");
const submissions = require("../submissions/index");
const session = require("../session/index");

const DIR = "https://imb0chd0dev.blob.core.windows.net/projects/ds-geospatial-impact-estimates/spike/submissions";
let store, version, beforeNextPut;
const put = (rel, obj) => store.set(rel, { body: JSON.stringify(obj), etag: `"v${++version}"` });
const read = (rel) => (store.has(rel) ? JSON.parse(store.get(rel).body) : null);
const res = (status, body, headers = {}) => ({ status, ok: status >= 200 && status < 300,
  headers: { get: (k) => headers[k.toLowerCase()] ?? null }, json: async () => JSON.parse(body), text: async () => body });
global.fetch = async (url, opts = {}) => {
  const u = new URL(url);
  if (u.searchParams.get("comp") === "list") {
    return res(200, [...store.entries()].map(([rel, v]) =>
      `<Blob><Name>ds-geospatial-impact-estimates/spike/submissions/${rel}</Name><Properties><Last-Modified>Thu, 03 Dec 2026 12:00:00 GMT</Last-Modified><Content-Length>${v.body.length}</Content-Length></Properties></Blob>`).join(""));
  }
  const rel = decodeURIComponent(u.origin + u.pathname).slice(DIR.length + 1);
  if ((opts.method || "GET") === "GET") { const cur = store.get(rel); return cur ? res(200, cur.body, { etag: cur.etag }) : res(404, ""); }
  if (beforeNextPut) { const hook = beforeNextPut; beforeNextPut = null; hook(); } // another writer gets in first
  const cur = store.get(rel), h = opts.headers || {};
  if (h["If-None-Match"] === "*" && cur) return res(409, "BlobAlreadyExists");
  if (h["If-Match"] && (!cur || cur.etag !== h["If-Match"])) return res(412, "ConditionNotMet");
  store.set(rel, { body: opts.body, etag: `"v${++version}"` });
  return res(201, "");
};

const EVENT = "20260624-ve-earthquake-rehearsal";
const DELIVERY = `2026-12-03/unosat_${EVENT}_2026-12-03T10-00-00-000Z.json`;
const OTHER = "2026-12-03/disha_20260810-co-earthquake_2026-12-03T11-00-00-000Z.json";
const REVIEWER = "reviewer@example.org", PROVIDER = "provider@example.org", OTHER_PROVIDER = "other@example.org";
const sha = (e) => crypto.createHash("sha256").update(e).digest("hex");
const org = (slug, name, email) => ({ organisation: { slug, name, type: "UN agency" }, contact: email, contact_name: "Test persona",
  members: [{ email, name: "Test persona", added_at: null, added_by: "registration" }] });
const delivery = (slug, name, email, event) => ({ received_at: "2026-12-03T10:00:00.000Z", submitted_by: email, organisation: { slug, name }, form: { event, product: "Damage points" } });
function seed(overrides = {}) {
  store = new Map(); version = 0; beforeNextPut = null;
  const all = {
    "_reviewers.json": { reviewers: [REVIEWER] },
    "_organisations/unosat.json": org("unosat", "UNOSAT", PROVIDER),
    [`_contacts/${sha(PROVIDER)}.json`]: { email: PROVIDER, slug: "unosat" },
    "_organisations/disha.json": org("disha", "DISHA", OTHER_PROVIDER),
    [`_contacts/${sha(OTHER_PROVIDER)}.json`]: { email: OTHER_PROVIDER, slug: "disha" },
    [DELIVERY]: delivery("unosat", "UNOSAT", PROVIDER, EVENT),
    [OTHER]: delivery("disha", "DISHA", OTHER_PROVIDER, "20260810-co-earthquake"),
    ...overrides,
  };
  for (const [rel, obj] of Object.entries(all)) if (obj !== undefined) put(rel, obj);
}
async function call(handler, { method = "GET", as, body, query } = {}) {
  const context = { log: Object.assign(() => {}, { error: () => {} }), res: null };
  const headers = as ? { cookie: `spike_session=${lib.mint("session", { email: as, via: "test" }, 600)}` } : {};
  await handler(context, { method, headers, body, query: query || {} });
  return context.res;
}
const accept = (as = REVIEWER, target = DELIVERY) => call(review, { method: "POST", as, body: { delivery: target, status: "accepted" } });

test("the gate itself: signed out is 401, a provider is 403, and neither writes anything", async () => {
  seed();
  assert.equal((await call(review)).status, 401);
  assert.equal((await call(review, { as: PROVIDER })).status, 403);
  assert.equal((await accept(PROVIDER)).status, 403);
  assert.equal(read(lib.reviewRel(DELIVERY)), null);
});

test("no reviewer list means nobody may review; a broken list is an error, not 'nobody'", async () => {
  seed({ "_reviewers.json": undefined });
  assert.equal((await accept()).status, 403);
  seed({ "_reviewers.json": { reviewers: "reviewer@example.org" } }); // a string, not a list
  const r = await accept();
  assert.equal(r.status, 500);
  assert.match(r.body.message, /malformed/);
  assert.equal(read(lib.reviewRel(DELIVERY)), null);
});

test("accepting writes a record beside the delivery and leaves the delivery untouched", async () => {
  seed();
  const before = store.get(DELIVERY).body;
  const r = await accept();
  assert.equal(r.status, 200);
  assert.equal(r.body.review.status, "accepted");
  assert.equal(store.get(DELIVERY).body, before);
  const rec = read(lib.reviewRel(DELIVERY));
  assert.equal(rec.delivery, DELIVERY);
  assert.deepEqual(rec.decisions.map((d) => [d.status, d.by]), [["accepted", REVIEWER]]);
});

test("a later decision is appended: the history is kept and the last one is the state", async () => {
  seed();
  await accept();
  const r = await call(review, { method: "POST", as: REVIEWER, body: { delivery: DELIVERY, status: "returned", note: "Extent link is missing." } });
  assert.equal(r.status, 200);
  assert.deepEqual(read(lib.reviewRel(DELIVERY)).decisions.map((d) => d.status), ["accepted", "returned"]);
  assert.deepEqual([r.body.review.status, r.body.review.note], ["returned", "Extent link is missing."]);
});

test("refused requests say why and save nothing", async () => {
  seed();
  const post = (body) => call(review, { method: "POST", as: REVIEWER, body });
  assert.equal((await post({ delivery: DELIVERY, status: "returned" })).status, 400, "returned without a note");
  assert.equal((await post({ delivery: DELIVERY, status: "published" })).status, 400, "unknown status");
  assert.equal((await post({ delivery: DELIVERY.replace("unosat", "nobody"), status: "accepted" })).status, 404, "no such delivery");
  // A review may name a delivery record and nothing else: not the allow-list, an organisation, or a path outside.
  for (const target of ["_reviewers.json", "_organisations/unosat.json", "../outside.json", `2026-12-03/../_reviewers.json`, `_reviews/${DELIVERY}`]) {
    assert.equal((await post({ delivery: target, status: "accepted" })).status, 400, target);
  }
  assert.deepEqual([...store.keys()].filter((k) => k.startsWith("_reviews/")), []);
  assert.deepEqual(read("_reviewers.json"), { reviewers: [REVIEWER] });
});

test("two reviewers at the same moment: the second is refused, the first decision stands", async () => {
  seed();
  beforeNextPut = () => put(lib.reviewRel(DELIVERY), { delivery: DELIVERY, decisions: [{ status: "returned", by: "second@example.org", at: "2026-12-03T12:00:00.000Z", note: "first in" }] });
  const r = await accept();
  assert.equal(r.status, 409);
  assert.deepEqual(read(lib.reviewRel(DELIVERY)).decisions.map((d) => d.by), ["second@example.org"]);
});

test("a provider sees the state of their own deliveries, never the reviewer's address or another organisation", async () => {
  seed();
  let r = await call(submissions, { as: PROVIDER });
  assert.deepEqual(r.body.submissions.map((s) => [s.saved_to, s.review.status]), [[DELIVERY, "submitted"]]);
  await call(review, { method: "POST", as: REVIEWER, body: { delivery: DELIVERY, status: "returned", note: "Extent link is missing." } });
  r = await call(submissions, { as: PROVIDER });
  assert.deepEqual(r.body.submissions[0].review.status, "returned");
  assert.equal(r.body.submissions[0].review.note, "Extent link is missing.");
  assert.ok(!JSON.stringify(r.body).includes(REVIEWER));
});

test("the queue is newest first by when each delivery was received, whichever organisation sent it", async () => {
  // On 3 December DISHA's at 11:00 and UNOSAT's at 10:00: sorted by name, UNOSAT's would come first.
  // And one on 2 December, which comes last: sorted oldest first, it would come first.
  const EARLIER = "2026-12-02/disha_20260810-co-earthquake_2026-12-02T12-00-00-000Z.json";
  seed({ [EARLIER]: delivery("disha", "DISHA", OTHER_PROVIDER, "20260810-co-earthquake") });
  const q = await call(review, { as: REVIEWER });
  assert.deepEqual(q.body.deliveries.map((d) => d.delivery), [OTHER, DELIVERY, EARLIER]);
});

test("the queue lists every organisation and can be narrowed to one event", async () => {
  seed();
  await accept();
  const all = await call(review, { as: REVIEWER });
  assert.deepEqual(all.body.deliveries.map((d) => [d.organisation.slug, d.review.status]).sort(), [["disha", "submitted"], ["unosat", "accepted"]]);
  const one = await call(review, { as: REVIEWER, query: { event: EVENT } });
  assert.deepEqual(one.body.deliveries.map((d) => d.delivery), [DELIVERY]);
});

test("the session says who is a reviewer, and says so when the list cannot be read", async () => {
  seed();
  assert.equal((await call(session, { as: REVIEWER })).body.reviewer, true);
  assert.equal((await call(session, { as: PROVIDER })).body.reviewer, false);
  seed({ "_reviewers.json": { reviewers: 7 } });
  const r = await call(session, { as: PROVIDER });
  assert.equal(r.body.reviewer, null);
  assert.match(r.body.reviewer_error, /reviewer list/);
});
