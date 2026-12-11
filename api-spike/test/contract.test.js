// The data contract: an organisation's answers to questions 2 to 4, kept so that its deliveries
// start from them. Its members save and read their own; a reviewer saves and reads any
// organisation's; nobody else reads or writes it.
// Run: node --test api-spike/test/contract.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("crypto");
const { seed, put, read, names, call, organisation } = require("./_registry");
const { contractFrom, Refused } = require("../shared/answers");
const contract = require("../contract/index");

const PROVIDER = "provider@example.org", COLLEAGUE = "colleague@example.org", OTHER = "other@example.org", REVIEWER = "reviewer@example.org", STRANGER = "stranger@example.org";
const REL = "_contracts/sample_institute.json";
// Questions 2 to 4 as they are typed: categories in a column, and an area whose file comes with each delivery.
// `organisation` names whose contract it is; a member who leaves it out means their own.
const agreed = (changes = {}) => ({ organisation: "sample_institute", column: "damage_class", kind: "values", damaged: "destroyed, major", not_damaged: "none",
  not_assessed: "", when: "at_least", threshold: "", analysed: "area", ...changes });
// Sample Institute has two members; the reviewer belongs to an organisation of their own.
function start(extra = {}) {
  const sample = organisation("sample_institute", "Sample Institute", PROVIDER);
  sample["_organisations/sample_institute.json"].members.push({ email: COLLEAGUE, name: "Test persona (colleague)", added_at: null, added_by: PROVIDER });
  seed({ "_reviewers.json": { reviewers: [REVIEWER] }, ...sample,
    [`_contacts/${crypto.createHash("sha256").update(COLLEAGUE).digest("hex")}.json`]: { email: COLLEAGUE, slug: "sample_institute" },
    ...organisation("example_lab", "Example Lab", OTHER), ...organisation("review_team", "Review Team", REVIEWER), ...extra });
}
const own = (changes = {}) => { const { organisation: _, ...answers } = agreed(changes); return answers; }; // the same answers, naming no organisation
const record = (body = agreed(), as = REVIEWER) => call(contract, { method: "POST", as, body });
const mine = (as = PROVIDER) => call(contract, { as });
const refusal = (body) => { try { contractFrom(body); } catch (e) { if (e instanceof Refused) return e.message; throw e; } return null; };

test("a contract is questions 2 to 4, checked by the form's own rules, with no link asked for an area", () => {
  const got = contractFrom({ ...agreed(), link: "https://example.org/x", event: "anything", area: "https://example.org/y" });
  assert.deepEqual(Object.keys(got.typed).sort(), ["analysed", "column", "damaged", "kind", "not_assessed", "not_damaged", "threshold", "when"]);
  assert.deepEqual(got.damage, { mode: "values", column: "damage_class", damaged: ["destroyed", "major"], not_damaged: ["none"], not_assessed: [] });
  assert.deepEqual(got.analysed, { mode: "area_file" }); // which file: each delivery says
  assert.equal(refusal(agreed({ analysed: "" })), "Question 4: say which buildings were analysed.");
  assert.equal(refusal(agreed({ column: "" })), "Question 2: you answered question 3 but named no column.");
  assert.match(refusal(agreed({ not_damaged: "", analysed: "rows" })), /^Question 4: the file cannot list every building analysed/);
});

test("signed out is 401; a provider neither saves nor reads another organisation's contract", async () => {
  start();
  assert.equal((await call(contract)).status, 401);
  assert.equal((await call(contract, { method: "POST", body: own() })).status, 401);
  assert.equal((await record(agreed({ organisation: "example_lab" }), PROVIDER)).status, 403);
  assert.equal((await call(contract, { method: "POST", as: PROVIDER, body: { organisation: "example_lab", remove: true } })).status, 403);
  assert.equal((await call(contract, { as: PROVIDER, query: { organisation: "example_lab" } })).status, 403);
  assert.equal((await call(contract, { as: PROVIDER, query: { all: "1" } })).status, 403);
  assert.equal((await mine(STRANGER)).status, 403); // signed in, but in no organisation
  assert.equal((await record(own(), STRANGER)).status, 403);
  assert.equal(names().some((n) => n.startsWith("_contracts/")), false);
});

test("a member saves their own organisation's contract, and a colleague is told who saved it", async () => {
  start();
  const before = read("_organisations/sample_institute.json");
  const r = await record(own(), PROVIDER); // no organisation named: their own, from the session
  assert.equal(r.status, 200, JSON.stringify(r.body));
  const rec = read(REL);
  assert.deepEqual([rec.organisation, rec.recorded_by], ["sample_institute", PROVIDER]);
  assert.equal(rec.contract.typed.damaged, "destroyed, major");
  assert.deepEqual(read("_organisations/sample_institute.json"), before); // the organisation record is not touched
  assert.deepEqual(names().filter((n) => n.startsWith("_contracts/")), [REL]); // and nobody else's contract is
  const seen = await mine(COLLEAGUE);
  assert.deepEqual([seen.status, seen.body.recorded_by, seen.body.by_review_team], [200, PROVIDER, false]);
  assert.deepEqual(seen.body.contract, rec.contract);
  // naming their own organisation is the same thing, and a colleague can change it or remove it
  assert.equal((await record(agreed({ column: "grade" }), COLLEAGUE)).status, 200);
  assert.deepEqual([read(REL).contract.typed.column, read(REL).recorded_by], ["grade", COLLEAGUE]);
  assert.equal((await call(contract, { method: "POST", as: PROVIDER, body: { remove: true } })).status, 200);
  assert.deepEqual([read(REL).contract, read(REL).recorded_by], [null, PROVIDER]);
});

test("a reviewer saves any organisation's, and its members are told it was the review team, not who", async () => {
  start();
  const before = read("_organisations/sample_institute.json");
  const r = await record();
  assert.equal(r.status, 200, JSON.stringify(r.body));
  const rec = read(REL);
  assert.deepEqual(Object.keys(rec).sort(), ["contract", "earlier", "organisation", "recorded_at", "recorded_by"]);
  assert.deepEqual([rec.organisation, rec.recorded_by], ["sample_institute", REVIEWER]);
  assert.equal(rec.contract.typed.damaged, "destroyed, major");
  assert.deepEqual(read("_organisations/sample_institute.json"), before); // the organisation record is not touched
  const seen = await mine();
  assert.equal(seen.status, 200);
  assert.deepEqual(seen.body.contract, rec.contract);
  assert.equal(seen.body.recorded_at, rec.recorded_at);
  assert.deepEqual([seen.body.recorded_by, seen.body.by_review_team], [null, true]); // a provider is not told which reviewer
  assert.equal((await mine(OTHER)).body.contract, null); // another organisation has none
});

test("no contract is a state: null, not an error", async () => {
  start();
  const r = await mine();
  assert.deepEqual([r.status, r.body.ok, r.body.contract], [200, true, null]);
});

test("a refused contract says which answer is wrong and saves nothing; so does an organisation that does not exist", async () => {
  start();
  const bad = await record(agreed({ damaged: "" }));
  assert.deepEqual([bad.status, bad.body.message], [400, "Question 3: say which values mean damaged."]);
  assert.equal((await record(agreed({ organisation: "nobody_here" }))).status, 404);
  assert.equal((await record(agreed({ organisation: "../_reviewers" }))).status, 400);
  assert.equal((await record({ column: "x" })).status, 400); // no organisation named: the reviewer's own, and question 3 is not answered
  assert.equal(names().some((n) => n.startsWith("_contracts/")), false);
});

test("removing a contract writes that there is none, and keeps who did it and when", async () => {
  start();
  await record();
  const r = await call(contract, { method: "POST", as: REVIEWER, body: { organisation: "sample_institute", remove: true } });
  assert.equal(r.status, 200);
  const rec = read(REL);
  assert.deepEqual([rec.contract, rec.recorded_by], [null, REVIEWER]);
  assert.equal((await mine()).body.contract, null);
});

test("a contract record that cannot be read as one is an error, never 'no contract'", async () => {
  start({ [REL]: { organisation: "sample_institute", contract: { typed: {} } } }); // no damage, no analysed
  const r = await mine();
  assert.equal(r.status, 500);
  assert.match(r.body.message, /malformed/);
  start({ [REL]: { organisation: "example_lab", contract: null } }); // another organisation's record under this name
  assert.equal((await mine()).status, 500);
});

test("a reviewer reads one organisation's contract, or every organisation with its contract or none", async () => {
  start();
  await record();
  const one = await call(contract, { as: REVIEWER, query: { organisation: "sample_institute" } });
  assert.deepEqual([one.status, one.body.organisation.name, one.body.recorded_by], [200, "Sample Institute", REVIEWER]);
  assert.equal((await call(contract, { as: REVIEWER, query: { organisation: "nobody_here" } })).status, 404);
  const all = await call(contract, { as: REVIEWER, query: { all: "1" } });
  assert.equal(all.status, 200);
  assert.deepEqual(all.body.organisations.map((o) => [o.slug, o.contract ? o.contract.typed.column : null]),
    [["example_lab", null], ["review_team", null], ["sample_institute", "damage_class"]]);
});

test("what a save replaces is kept in the record, the last twenty, oldest first", async () => {
  start();
  await record(own({ column: "first" }), PROVIDER);
  await record(agreed({ column: "second" }), REVIEWER);
  await call(contract, { method: "POST", as: COLLEAGUE, body: { remove: true } });
  const rec = read(REL);
  assert.equal(rec.contract, null);
  assert.deepEqual(rec.earlier.map((e) => [e.contract.typed.column, e.recorded_by]), [["first", PROVIDER], ["second", REVIEWER]]);
  assert.equal(rec.earlier.every((e) => typeof e.recorded_at === "string"), true);
  // a long history stops growing: the oldest goes
  put(REL, { ...rec, earlier: Array.from({ length: 20 }, (_, i) => ({ contract: null, recorded_at: `2026-12-01T10:00:${String(i).padStart(2, "0")}.000Z`, recorded_by: PROVIDER })) });
  await record(own({ column: "latest" }), PROVIDER);
  const full = read(REL).earlier;
  assert.equal(full.length, 20);
  assert.equal(full[0].recorded_at, "2026-12-01T10:00:01.000Z"); // the first of the twenty went
  assert.equal(full[19].recorded_at, rec.recorded_at); // and what was current is the newest of them
  // none of it is sent to a page
  assert.equal("earlier" in (await mine()).body, false);
  assert.equal("earlier" in (await call(contract, { as: REVIEWER, query: { organisation: "sample_institute" } })).body, false);
});

test("two saves at the same moment: the second is refused, and the first is not overwritten", async () => {
  start();
  await record(own({ column: "first" }), PROVIDER);
  const real = global.fetch;
  let raced = false;
  global.fetch = async (url, opts = {}) => {
    // a colleague's save lands just before this one is written
    if (!raced && opts.method === "PUT" && String(url).includes("/_contracts/sample_institute.json")) { raced = true; put(REL, { ...read(REL), recorded_by: COLLEAGUE }); }
    return real(url, opts);
  };
  let r;
  try { r = await record(own({ column: "second" }), PROVIDER); } finally { global.fetch = real; }
  assert.equal(raced, true);
  assert.equal(r.status, 409);
  assert.deepEqual([read(REL).contract.typed.column, read(REL).recorded_by], ["first", COLLEAGUE]);
});
