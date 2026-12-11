// Registering an organisation, and editing one. Registration is open to anyone: that is how a
// provider gets in. So it must not be a way to act on an organisation that exists already, or on
// a person who belongs to one. Typing an address proves nothing; only a session does.
// Run: node --test api-spike/test/signup.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("crypto");
const { lib, seed, put, read, names, call, mailbox } = require("./_registry");
const signup = require("../signup/index");

// Each test types an address of its own: the route takes one registration a minute from an
// address, and no test's result may hang on what an earlier one typed.
const CONTACT = "contact@example.org", COLLEAGUE = "colleague@example.org", SECOND = "second.colleague@example.org", ELSEWHERE = "elsewhere@example.net";
const STRANGER = "stranger@example.com", NEWCOMER = "newcomer@example.com";
const ORG = "_organisations/sample_institute.json";
const index = (email) => `_contacts/${crypto.createHash("sha256").update(email).digest("hex")}.json`;
const member = (email, added_by = "registration") => ({ email, name: "Test persona", added_at: "2026-12-01T10:00:00.000Z", added_by });
// Sample Institute keeps its products restricted and off the public map; it has a contact and two colleagues.
const SAMPLE = { organisation: { slug: "sample_institute", name: "Sample Institute", type: "academic", licence: "restricted", licence_url: "", public: "no" },
  contact: CONTACT, contact_name: "Test persona", members: [member(CONTACT), member(COLLEAGUE, CONTACT), member(SECOND, CONTACT)], registered_at: "2026-12-01T10:00:00.000Z", updated_at: "2026-12-01T10:00:00.000Z" };
const OTHER = { organisation: { slug: "other_lab", name: "Other Lab", type: "NGO", licence: "CC BY", licence_url: "", public: "yes" },
  contact: ELSEWHERE, contact_name: "Test persona", members: [member(ELSEWHERE)], registered_at: "2026-12-01T10:00:00.000Z", updated_at: "2026-12-01T10:00:00.000Z" };
function start() {
  seed({ [ORG]: SAMPLE, "_organisations/other_lab.json": OTHER,
    [index(CONTACT)]: { email: CONTACT, slug: "sample_institute" }, [index(COLLEAGUE)]: { email: COLLEAGUE, slug: "sample_institute" }, [index(SECOND)]: { email: SECOND, slug: "sample_institute" }, [index(ELSEWHERE)]: { email: ELSEWHERE, slug: "other_lab" } });
}
// It also takes one a minute from a place on the network: every request comes from a place of its own.
let places = 0;
const post = (body, as) => call(signup, { method: "POST", as, body,
  headers: { "x-ms-original-url": "https://cda-submission-test.unocha.org/api/signup", "x-forwarded-for": `198.51.100.${++places}` } });
// what the registration form sends: the organisation as it should be, and who is sending it
const form = (org_name, contact, more = {}) => ({ org_name, org_type: "academic", licence: "CC BY", licence_url: "", public: "yes", contact, contact_name: "Test persona", ...more });

test("registering a new organisation is open: the registrant is its first member and is sent the link", async () => {
  start();
  const sent = mailbox();
  const r = await post(form("Brand New Group", STRANGER));
  assert.equal(r.status, 200);
  const rec = read("_organisations/brand_new_group.json");
  assert.deepEqual(rec.members.map((m) => [m.email, m.added_by]), [[STRANGER, "registration"]]);
  assert.equal((await lib.registryFor(STRANGER)).organisation.slug, "brand_new_group");
  assert.deepEqual(sent.map((m) => m.to), [STRANGER]);
});

test("nobody rewrites an organisation by typing its name and a member's address: only a session proves membership", async () => {
  start();
  const sent = mailbox();
  const r = await post(form("Sample Institute", CONTACT)); // signed out, asking for "CC BY" and public
  assert.equal(r.status, 409);
  assert.equal(r.body.joinable, true);
  assert.deepEqual(read(ORG), SAMPLE);
  assert.deepEqual(sent, []);
});

test("a member edits their organisation under their own address, and the members stay as they are", async () => {
  start();
  const sent = mailbox();
  const r = await post(form("Sample Institute", COLLEAGUE, { contact_name: "Test persona (renamed)" }), COLLEAGUE);
  assert.equal(r.status, 200);
  const rec = read(ORG);
  assert.equal(rec.organisation.licence, "CC BY");
  assert.equal(rec.contact, CONTACT); // the organisation's first contact does not change with an edit
  assert.deepEqual(rec.members.map((m) => [m.email, m.name, m.added_by]), [[CONTACT, "Test persona", "registration"], [COLLEAGUE, "Test persona (renamed)", CONTACT], [SECOND, "Test persona", CONTACT]]);
  assert.deepEqual(sent.map((m) => m.to), [COLLEAGUE]);
});

test("a member cannot make another address a member by typing it on the edit form", async () => {
  start();
  const sent = mailbox();
  const r = await post(form("Sample Institute", NEWCOMER), CONTACT);
  assert.equal(r.status, 400);
  assert.match(r.body.message, /signed in as/);
  assert.deepEqual(read(ORG), SAMPLE);
  assert.equal(await lib.registryFor(NEWCOMER), null);
  assert.deepEqual(sent, []);
});

test("a member of another organisation cannot edit this one", async () => {
  start();
  const r = await post(form("Sample Institute", ELSEWHERE), ELSEWHERE);
  assert.equal(r.status, 409);
  assert.deepEqual(read(ORG), SAMPLE);
});

test("an address that belongs to an organisation cannot be registered to a new one, by anyone", async () => {
  start();
  const sent = mailbox(), before = names();
  const r = await post(form("Another New Group", SECOND)); // signed out: a stranger typing a member's address
  assert.equal(r.status, 409);
  assert.match(r.body.message, /Sample Institute/);
  assert.deepEqual(names(), before); // no new organisation
  assert.equal((await lib.registryFor(SECOND)).organisation.slug, "sample_institute"); // and the colleague still signs in to their own
  assert.deepEqual(sent, []);
});

test("an edit does not undo a change to the organisation made at the same moment", async () => {
  start();
  const sent = mailbox();
  const letIn = { ...SAMPLE, members: [...SAMPLE.members, member(NEWCOMER, COLLEAGUE)] };
  const real = global.fetch;
  let raced = false;
  global.fetch = async (url, opts = {}) => {
    // a colleague is let in just before the edit is written
    if (!raced && opts.method === "PUT" && String(url).includes("/_organisations/sample_institute.json")) { raced = true; put(ORG, letIn); }
    return real(url, opts);
  };
  let r;
  try { r = await post(form("Sample Institute", CONTACT), CONTACT); } finally { global.fetch = real; }
  assert.equal(raced, true);
  assert.equal(r.status, 409);
  assert.deepEqual(read(ORG), letIn); // the colleague is still a member, and nothing of the edit was written
  assert.deepEqual(sent, []);
});

test("two registrations of one new name at the same moment: one is refused, and the other's organisation is not replaced", async () => {
  start();
  const sent = mailbox();
  const theirs = { organisation: { slug: "racing_group", name: "Racing Group", type: "NGO", licence: "CC BY", licence_url: "", public: "yes" },
    contact: NEWCOMER, contact_name: "Test persona", members: [member(NEWCOMER)], registered_at: "2026-12-11T10:00:00.000Z", updated_at: "2026-12-11T10:00:00.000Z" };
  const real = global.fetch;
  let raced = false;
  global.fetch = async (url, opts = {}) => {
    // someone else's registration of the same name lands just before this one is written
    if (!raced && opts.method === "PUT" && String(url).includes("/_organisations/racing_group.json")) { raced = true; put("_organisations/racing_group.json", theirs); }
    return real(url, opts);
  };
  let r;
  try { r = await post(form("Racing Group", "racer@example.com")); } finally { global.fetch = real; }
  assert.equal(raced, true);
  assert.equal(r.status, 409);
  assert.deepEqual(read("_organisations/racing_group.json"), theirs);
  assert.equal(await lib.registryFor("racer@example.com"), null);
  assert.deepEqual(sent, []);
});

test("if the organisation's record cannot be written, a second try still works: nobody is left registered and locked out", async () => {
  start();
  const sent = mailbox();
  const real = global.fetch;
  global.fetch = async (url, opts = {}) => (opts.method === "PUT" && String(url).includes("/_organisations/second_try.json") ? { status: 500, ok: false, text: async () => "storage is down" } : real(url, opts));
  let failed;
  try { failed = await post(form("Second Try", "retry@example.com")); } finally { global.fetch = real; }
  assert.equal(failed.status, 500);
  assert.equal(read("_organisations/second_try.json"), null);
  assert.equal(await lib.registryFor("retry@example.com"), null);
  assert.deepEqual(sent, []);
  // The address's index entry is there already: alone it signs nobody in, and it does not stand
  // in the way of the same person trying again. The route takes one registration a minute from
  // an address, so the second try is made a minute later.
  const now = Date.now;
  Date.now = () => now() + 61_000;
  let again;
  try { again = await post(form("Second Try", "retry@example.com")); } finally { Date.now = now; }
  assert.equal(again.status, 200, JSON.stringify(again.body));
  assert.equal((await lib.registryFor("retry@example.com")).organisation.slug, "second_try");
  assert.deepEqual(sent.map((m) => m.to), ["retry@example.com"]);
});

test("the per-address index is written before the organisation's record, so a failure there leaves nothing half done", async () => {
  start();
  mailbox();
  const before = names();
  const real = global.fetch;
  global.fetch = async (url, opts = {}) => (opts.method === "PUT" && String(url).includes("/_contacts/") ? { status: 500, ok: false, text: async () => "storage is down" } : real(url, opts));
  let r;
  try { r = await post(form("Index First", "index.first@example.com")); } finally { global.fetch = real; }
  assert.equal(r.status, 500);
  assert.deepEqual(names(), before); // no organisation without a way in
});
