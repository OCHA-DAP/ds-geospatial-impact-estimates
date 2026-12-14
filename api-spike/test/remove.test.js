// Removing a member (ADR-0056). Any member removes any member of their own organisation, themselves
// included, but never the last one. A reviewer removes anyone, naming the organisation, the last
// member too. Access ends at once, nobody is mailed, and the record keeps who was removed, by whom
// and when. Every name and address here is made up.
// Run: node --test api-spike/test/remove.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const { lib, seed, read, call, organisation, mailbox } = require("./_registry");
const members = require("../members/index");
const join = require("../join/index");

const MEMBER = "member@example.org", COLLEAGUE = "colleague@example.org";
const ELSEWHERE = "elsewhere@example.net", REVIEWER = "reviewer@example.int";
const ORG = "_organisations/sample_institute.json";
const SITE = { "x-ms-original-url": "https://cda-submission-test.unocha.org/api/members" };
const post = (as, body) => call(members, { method: "POST", as, body, headers: SITE });
const remove = (as, email, organisationKey) =>
  post(as, { email, decision: "remove", ...(organisationKey ? { organisation: organisationKey } : {}) });
const emails = (list) => (list || []).map((m) => m.email);
let places = 0;

// Sample Institute with MEMBER and COLLEAGUE; Other Lab with ELSEWHERE; REVIEWER on the reviewers' list.
function start({ alone = false } = {}) {
  const records = { ...organisation("sample_institute", "Sample Institute", MEMBER), ...organisation("other_lab", "Other Lab", ELSEWHERE),
    "_reviewers.json": { reviewers: [REVIEWER] } };
  if (!alone) {
    records[ORG].members.push({ email: COLLEAGUE, name: "Test persona (colleague)", added_at: "2026-12-11T10:00:00.000Z", added_by: MEMBER });
    Object.assign(records, { [lib.contactRel(COLLEAGUE)]: { email: COLLEAGUE, slug: "sample_institute" } });
  }
  seed(records);
}

test("a member removes another member: out at once, kept in the record with who removed them, address freed, nobody mailed", async () => {
  start();
  const sent = mailbox();
  const r = await remove(MEMBER, COLLEAGUE);
  assert.equal(r.status, 200);
  assert.deepEqual(emails(read(ORG).members), [MEMBER]);
  const kept = read(ORG).removed.find((m) => m.email === COLLEAGUE);
  assert.equal(kept.removed_by, MEMBER);
  assert.match(kept.removed_at, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/);
  assert.equal(kept.added_by, MEMBER); // when and by whom they were added stays
  assert.equal(await lib.registryFor(COLLEAGUE), null); // their session no longer acts for it
  assert.equal(read(lib.contactRel(COLLEAGUE)).slug, ""); // the address is free
  assert.deepEqual(emails(r.body.members), [MEMBER]);
  assert.deepEqual(sent, []);
});

test("a member leaves: removing themselves is allowed while someone else remains", async () => {
  start();
  const r = await remove(COLLEAGUE, COLLEAGUE);
  assert.equal(r.status, 200);
  assert.equal(r.body.left, true);
  assert.match(r.body.message, /You left Sample Institute/);
  assert.equal(await lib.registryFor(COLLEAGUE), null);
});

test("a member cannot remove the last member, themselves or not: nobody would be left to let people in", async () => {
  start({ alone: true });
  const before = read(ORG);
  const r = await remove(MEMBER, MEMBER);
  assert.equal(r.status, 409);
  assert.match(r.body.message, /last member/);
  assert.deepEqual(read(ORG), before);
});

test("a reviewer removes a member of any organisation, the last one too, by naming it", async () => {
  start({ alone: true });
  const r = await remove(REVIEWER, MEMBER, "sample_institute");
  assert.equal(r.status, 200);
  assert.deepEqual(read(ORG).members, []);
  assert.equal(read(ORG).removed[0].removed_by, REVIEWER);
});

test("only a reviewer removes members of another organisation", async () => {
  start();
  const before = read(ORG);
  const r = await remove(ELSEWHERE, MEMBER, "sample_institute");
  assert.equal(r.status, 403);
  assert.deepEqual(read(ORG), before);
});

test("an address that is not a member is not removed, and says so", async () => {
  start();
  const r = await remove(MEMBER, "nobody@example.org");
  assert.equal(r.status, 404);
  assert.match(r.body.message, /not a member of Sample Institute/);
});

test("two members removing each other at the same moment never leave the organisation empty", async () => {
  start();
  const [a, b] = await Promise.all([remove(MEMBER, COLLEAGUE), remove(COLLEAGUE, MEMBER)]);
  // One goes through. The other is refused, as "changed at the same moment" (409) or, if it is
  // read after the first was written, as "no longer a member" (403): never both.
  assert.deepEqual([a.status, b.status].filter((s) => s === 200), [200]);
  assert.ok([a.status, b.status].some((s) => s === 409 || s === 403));
  assert.equal(read(ORG).members.length, 1);
});

test("a removed person can ask to join again, and a member lets them back in; the earlier removal stays on record", async () => {
  start();
  await remove(MEMBER, COLLEAGUE);
  const asked = await call(join, { method: "POST", body: { slug: "sample_institute", email: COLLEAGUE, name: "Test persona (colleague)" },
    headers: { "x-forwarded-for": `198.51.100.${++places}` } });
  assert.equal(asked.status, 200);
  mailbox();
  const back = await post(MEMBER, { email: COLLEAGUE, decision: "let_in" });
  assert.equal(back.status, 200);
  assert.deepEqual(emails(read(ORG).members).sort(), [COLLEAGUE, MEMBER]);
  assert.deepEqual(emails(read(ORG).removed), [COLLEAGUE]);
});

test("a reviewer sees every organisation's members; nobody else does", async () => {
  start();
  const r = await call(members, { method: "GET", as: REVIEWER, query: { all: "1" } });
  assert.equal(r.status, 200);
  const sample = r.body.organisations.find((o) => o.slug === "sample_institute");
  assert.deepEqual(emails(sample.members), [MEMBER, COLLEAGUE]);
  const refused = await call(members, { method: "GET", as: MEMBER, query: { all: "1" } });
  assert.equal(refused.status, 403);
});

test("a request with no address, or naming no real organisation, removes nobody", async () => {
  start();
  const before = read(ORG);
  assert.equal((await post(MEMBER, { decision: "remove" })).status, 404); // no address: nobody to remove
  assert.equal((await remove(REVIEWER, MEMBER, "../sample_institute")).status, 400); // not a key at all
  assert.equal((await remove(REVIEWER, MEMBER, "no_such_place")).status, 404);
  assert.deepEqual(read(ORG), before);
});
