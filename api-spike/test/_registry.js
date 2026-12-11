// The registry folder in memory, behind fetch(), for the tests of the short form.
// review.test.js carries its own copy of this fake (it also needs a writer that gets in first).
// Every name here is made up: no real organisation, person or file.
const crypto = require("crypto");

// The library refuses to start without its seven settings. None is used for real here.
for (const k of ["LISTMONK_USER", "LISTMONK_KEY", "LISTMONK_MANAGE_USER", "LISTMONK_MANAGE_KEY"]) process.env[k] = "unused";
process.env.LISTMONK_BASE_URL = "https://relay.test/api"; // an address, so that a request to the mail relay can be told from one to the registry
process.env.SIGNING_SECRET = "test-signing-secret";
process.env.BLOB_SAS = "sig=test";

const lib = require("../shared/lib");

const HOST = "imb0chd0dev.blob.core.windows.net";
const DIR = `https://${HOST}/projects/ds-geospatial-impact-estimates/spike/submissions`;
let store = new Map(), version = 0;
const put = (rel, obj) => store.set(rel, { body: JSON.stringify(obj), etag: `"v${++version}"` });
const read = (rel) => (store.has(rel) ? JSON.parse(store.get(rel).body) : null);
const names = () => [...store.keys()];
const res = (status, body, headers = {}) => ({ status, ok: status >= 200 && status < 300,
  headers: { get: (k) => headers[k.toLowerCase()] ?? null }, json: async () => JSON.parse(body), text: async () => body });

// The mail relay answers only in a test that opened a mailbox, and what was sent is kept there.
// In every other test a request to it throws like any request outside the registry folder, which
// is how "this sends no mail" is tested.
let sent = null;
function mailbox() { sent = []; return sent; }

global.fetch = async (url, opts = {}) => {
  const u = new URL(url);
  if (u.host === "relay.test" && sent) {
    if (u.pathname.endsWith("/tx")) { const m = JSON.parse(opts.body); sent.push({ to: m.subscriber_email, subject: m.subject, content: m.data.content }); return res(200, "{}"); }
    if (u.pathname.endsWith("/subscribers")) return res(200, JSON.stringify({ data: { results: [] } })); // nobody is known to the relay yet: it is asked, then told
  }
  // Otherwise the API talks to the registry folder and to nothing else in these tests: no mail, no HDX.
  if (u.host !== HOST) throw new Error(`a test made a request outside the registry folder: ${u.host}`);
  if (u.searchParams.get("comp") === "list") {
    return res(200, [...store.entries()].map(([rel, v]) =>
      `<Blob><Name>ds-geospatial-impact-estimates/spike/submissions/${rel}</Name><Properties><Last-Modified>Thu, 10 Dec 2026 12:00:00 GMT</Last-Modified><Content-Length>${v.body.length}</Content-Length></Properties></Blob>`).join(""));
  }
  const rel = decodeURIComponent(u.origin + u.pathname).slice(DIR.length + 1);
  if ((opts.method || "GET") === "GET") { const cur = store.get(rel); return cur ? res(200, cur.body, { etag: cur.etag }) : res(404, ""); }
  const cur = store.get(rel), h = opts.headers || {};
  if (h["If-None-Match"] === "*" && cur) return res(409, "BlobAlreadyExists");
  if (h["If-Match"] && (!cur || cur.etag !== h["If-Match"])) return res(412, "ConditionNotMet");
  store.set(rel, { body: opts.body, etag: `"v${++version}"` });
  return res(201, "");
};

const sha = (e) => crypto.createHash("sha256").update(e).digest("hex");
// An organisation record with one member, and the index entry that signs that member in.
const organisation = (slug, name, email) => ({
  [`_organisations/${slug}.json`]: { organisation: { slug, name, type: "academic" }, contact: email, contact_name: "Test persona",
    members: [{ email, name: "Test persona", added_at: null, added_by: "registration" }] },
  [`_contacts/${sha(email)}.json`]: { email, slug },
});
// Start a test from these records and nothing else.
function seed(records) {
  store = new Map(); version = 0; sent = null;
  for (const [rel, obj] of Object.entries(records)) put(rel, obj);
}
async function call(handler, { method = "GET", as, body, query, headers: extra } = {}) {
  const context = { log: Object.assign(() => {}, { error: () => {} }), res: null };
  const headers = { ...(extra || {}), ...(as ? { cookie: `spike_session=${lib.mint("session", { email: as, via: "test" }, 600)}` } : {}) };
  await handler(context, { method, headers, body, query: query || {} });
  return context.res;
}

module.exports = { lib, seed, put, read, names, call, organisation, mailbox };
