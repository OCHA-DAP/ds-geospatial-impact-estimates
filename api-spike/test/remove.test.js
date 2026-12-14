// Removing a member (ADR-0056). Any member removes any member of their own organisation, themselves
// included, but never the last one. A reviewer removes anyone, naming the organisation, the last
// member too. Access ends at once, nobody is mailed, and the record keeps who was removed, by whom
// and when. Every name and address here is made up.
// Run: node --test api-spike/test/remove.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const { lib, seed, put, read, call, organisation, mailbox } = require("./_registry");
const members = require("../members/index");
const join = require("../join/index");
const signup = require("../signup/index");
const contract = require("../contract/index");

const MEMBER = "member@example.org", COLLEAGUE = "colleague@example.org", THIRD = "third@example.org";
const ELSEWHERE = "elsewhere@example.net", REVIEWER = "reviewer@example.int";
const ORG = "_organisations/sample_institute.json", ASKED = "_joins/sample_institute.json";
const SITE = { "x-ms-original-url": "https://cda-submission-test.unocha.org/api/members" };
const post = (as, body) => call(members, { method: "POST", as, body, headers: SITE });
const remove = (as, email, organisationKey) =>
  post(as, { email, decision: "remove", ...(organisationKey ? { organisation: organisationKey } : {}) });
const emails = (list) => (list || []).map((m) => m.email);
// The join and registration routes take one request a minute from an address and from a place on
// the network: each test that asks or registers uses a person of its own, and each request a place.
let places = 0;
const ask = (email, slug = "sample_institute") =>
  call(join, { method: "POST", body: { slug, email, name: "Test persona (asker)" }, headers: { "x-forwarded-for": `198.51.100.${++places}` } });
const register = (as, org_name, contact) => call(signup, { method: "POST", as,
  body: { org_name, org_type: "academic", licence: "CC BY", licence_url: "", public: "yes", contact, contact_name: "Test persona" },
  headers: { "x-ms-original-url": "https://cda-submission-test.unocha.org/api/signup", "x-forwarded-for": `198.51.100.${++places}` } });

// Sample Institute with MEMBER and the `others` (COLLEAGUE unless told); Other Lab with ELSEWHERE;
// REVIEWER on the reviewers' list.
function start({ others = [COLLEAGUE], extra = {} } = {}) {
  const records = { ...organisation("sample_institute", "Sample Institute", MEMBER), ...organisation("other_lab", "Other Lab", ELSEWHERE),
    "_reviewers.json": { reviewers: [REVIEWER] } };
  for (const email of others) {
    records[ORG].members.push({ email, name: "Test persona", added_at: "2026-12-11T10:00:00.000Z", added_by: MEMBER });
    records[lib.contactRel(email)] = { email, slug: "sample_institute" };
  }
  seed({ ...records, ...extra });
}

test("a member removes another member: out at once, kept in the record with who removed them, nobody mailed, free to join elsewhere", async () => {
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
  assert.deepEqual(emails(r.body.members), [MEMBER]);
  assert.deepEqual(sent, []);
  const elsewhere = await ask(COLLEAGUE, "other_lab"); // not "already a member of Sample Institute"
  assert.equal(elsewhere.status, 200);
  assert.equal(elsewhere.body.waiting, true);
});

test("a member leaves: removing themselves is allowed while someone else remains", async () => {
  start();
  const r = await remove(COLLEAGUE, COLLEAGUE);
  assert.equal(r.status, 200);
  assert.equal(r.body.left, true);
  assert.match(r.body.message, /You left Sample Institute/);
  assert.equal(await lib.registryFor(COLLEAGUE), null);
});

test("a member cannot remove the last member: nobody would be left to let people in", async () => {
  start({ others: [] });
  const before = read(ORG);
  const r = await remove(MEMBER, MEMBER);
  assert.equal(r.status, 409);
  assert.match(r.body.message, /last member/);
  assert.deepEqual(read(ORG), before);
});

test("a reviewer removes a member of any organisation, the last one too, by naming it", async () => {
  start({ others: [] });
  const r = await remove(REVIEWER, MEMBER, "sample_institute");
  assert.equal(r.status, 200);
  assert.deepEqual(read(ORG).members, []);
  assert.equal(read(ORG).removed[0].removed_by, REVIEWER);
});

test("a reviewer who is the last member of their own organisation is held to the members' rule unless they name it", async () => {
  start({ extra: organisation("review_team", "Review Team", REVIEWER) });
  const TEAM = "_organisations/review_team.json";
  assert.equal((await remove(REVIEWER, REVIEWER)).status, 409);
  assert.equal(read(TEAM).members.length, 1);
  assert.equal((await remove(REVIEWER, REVIEWER, "review_team")).status, 200);
  assert.deepEqual(read(TEAM).members, []);
});

test("only a reviewer removes members of another organisation", async () => {
  start();
  const before = read(ORG);
  const r = await remove(ELSEWHERE, MEMBER, "sample_institute");
  assert.equal(r.status, 403);
  assert.deepEqual(read(ORG), before);
});

test("a signed-in address with no organisation removes nobody", async () => {
  start();
  const before = read(ORG);
  assert.equal((await remove("stranger@example.org", MEMBER)).status, 403);
  assert.deepEqual(read(ORG), before);
});

test("an address that is not a member is not removed, and says so", async () => {
  start();
  const r = await remove(MEMBER, "nobody@example.org");
  assert.equal(r.status, 404);
  assert.match(r.body.message, /not a member of Sample Institute/);
});

test("the address to remove is matched whatever its case, and a member may name their own organisation", async () => {
  start();
  const r = await remove(MEMBER, COLLEAGUE.toUpperCase(), "sample_institute");
  assert.equal(r.status, 200);
  assert.deepEqual(emails(read(ORG).members), [MEMBER]);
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

test("a member removed while their own request is under way removes nobody", async () => {
  start({ others: [COLLEAGUE, THIRD] });
  const real = global.fetch;
  let reads = 0;
  // MEMBER's request reads the organisation's record twice: to find their organisation, then the
  // version its write replaces. Between the two, COLLEAGUE removes MEMBER.
  global.fetch = async (url, opts = {}) => {
    const what = decodeURIComponent(String(url));
    if ((opts.method || "GET") === "GET" && what.includes("_organisations/sample_institute.json") && ++reads === 2) {
      global.fetch = real;
      assert.equal((await remove(COLLEAGUE, MEMBER)).status, 200);
    }
    return real(url, opts);
  };
  let r;
  try { r = await remove(MEMBER, THIRD); } finally { global.fetch = real; }
  assert.equal(r.status, 403);
  assert.deepEqual(emails(read(ORG).members), [COLLEAGUE, THIRD]);
});

test("removals are added to the record, never replacing earlier ones", async () => {
  start({ others: [COLLEAGUE, THIRD] });
  assert.equal((await remove(MEMBER, COLLEAGUE)).status, 200);
  assert.equal((await remove(MEMBER, THIRD)).status, 200);
  assert.deepEqual(emails(read(ORG).removed), [COLLEAGUE, THIRD]);
});

test("a list of removals that is not a list is refused, never replaced", async () => {
  start();
  put(ORG, { ...read(ORG), removed: "not a list" });
  const before = read(ORG);
  assert.equal((await remove(MEMBER, COLLEAGUE)).status, 500);
  assert.deepEqual(read(ORG), before);
});

test("editing the organisation keeps the record of removals", async () => {
  start();
  await remove(MEMBER, COLLEAGUE);
  mailbox(); // the edit emails a sign-in link to the address it is saved under
  assert.equal((await register(MEMBER, "Sample Institute", MEMBER)).status, 200);
  assert.deepEqual(emails(read(ORG).removed), [COLLEAGUE]);
});

test("a removed person can register an organisation of their own", async () => {
  const FOUNDER = "founder@example.org";
  start({ others: [FOUNDER] });
  await remove(MEMBER, FOUNDER);
  mailbox();
  const r = await register(FOUNDER, "New Lab", FOUNDER); // their old session: not "already a member of Sample Institute"
  assert.equal(r.status, 200);
  assert.equal((await lib.registryFor(FOUNDER)).organisation.slug, "new_lab");
});

test("a request to join made before the removal does not count: they ask again", async () => {
  const EARLY = "early@example.org";
  // a request left over from before they were let in, as when a let-in's tidying up loses a race
  start({ others: [EARLY], extra: { [ASKED]: { organisation: "sample_institute", waiting: [{ email: EARLY, name: "Test persona", asked_at: "2026-12-11T09:00:00.000Z" }] } } });
  await remove(MEMBER, EARLY);
  assert.deepEqual((await call(members, { method: "GET", as: MEMBER })).body.waiting, []);
  assert.equal((await post(MEMBER, { email: EARLY, decision: "let_in" })).status, 404); // nobody let in on the old request
  const again = await ask(EARLY);
  assert.equal(again.status, 200);
  assert.match(again.body.message, /is with its members/); // a new request, not "already with its members"
  mailbox();
  assert.equal((await post(MEMBER, { email: EARLY, decision: "let_in" })).status, 200);
});

test("a decision that is not a plain word lets nobody in", async () => {
  start({ extra: { [ASKED]: { organisation: "sample_institute", waiting: [{ email: THIRD, name: "Test persona", asked_at: new Date().toISOString() }] } } });
  mailbox();
  assert.equal((await post(MEMBER, { email: THIRD, decision: ["remove"] })).status, 400);
  assert.equal(await lib.registryFor(THIRD), null);
});

test("a removed person can ask to join again, and a member lets them back in; the earlier removal stays on record", async () => {
  const AGAIN = "again@example.org";
  start({ others: [AGAIN] });
  await remove(MEMBER, AGAIN);
  assert.equal((await ask(AGAIN)).status, 200);
  mailbox();
  const back = await post(MEMBER, { email: AGAIN, decision: "let_in" });
  assert.equal(back.status, 200);
  assert.deepEqual(emails(read(ORG).members).sort(), [AGAIN, MEMBER]);
  assert.deepEqual(emails(read(ORG).removed), [AGAIN]);
});

test("a data contract saved by someone later removed is still said to be theirs", async () => {
  const typed = { column: "", kind: "", damaged: "", not_damaged: "", not_assessed: "", when: "", threshold: "", analysed: "not_stated" };
  // saved before a record said who acted as what: the page reads who it was from the members
  start({ extra: { "_contracts/sample_institute.json": { organisation: "sample_institute",
    contract: { typed, damage: { mode: "every_row" }, analysed: { mode: "not_stated" } }, recorded_at: "2026-12-11T10:00:00.000Z", recorded_by: COLLEAGUE } } });
  await remove(MEMBER, COLLEAGUE);
  const r = await call(contract, { method: "GET", as: MEMBER });
  assert.equal(r.status, 200);
  assert.equal(r.body.recorded_by, COLLEAGUE);
  assert.equal(r.body.by_review_team, false);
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
