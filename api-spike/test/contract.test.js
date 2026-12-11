// The data contract: what was agreed with an organisation before a crisis about questions 2 to 4.
// A reviewer records it; the organisation's members read their own; nobody else reads or writes it.
// Run: node --test api-spike/test/contract.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const { seed, put, read, names, call, organisation } = require("./_registry");
const { contractFrom, Refused } = require("../shared/answers");
const contract = require("../contract/index");

const PROVIDER = "provider@example.org", OTHER = "other@example.org", REVIEWER = "reviewer@example.org", STRANGER = "stranger@example.org";
const REL = "_contracts/sample_institute.json";
// Questions 2 to 4 as staff type them: categories in a column, and an area whose file comes with each delivery.
const agreed = (changes = {}) => ({ organisation: "sample_institute", column: "damage_class", kind: "values", damaged: "destroyed, major", not_damaged: "none",
  not_assessed: "", when: "at_least", threshold: "", analysed: "area", ...changes });
function start(extra = {}) {
  seed({ "_reviewers.json": { reviewers: [REVIEWER] }, ...organisation("sample_institute", "Sample Institute", PROVIDER),
    ...organisation("example_lab", "Example Lab", OTHER), ...organisation("review_team", "Review Team", REVIEWER), ...extra });
}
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

test("signed out is 401; a provider can neither record a contract nor read another organisation's", async () => {
  start();
  assert.equal((await call(contract)).status, 401);
  assert.equal((await record(agreed(), PROVIDER)).status, 403);
  assert.equal((await call(contract, { as: PROVIDER, query: { organisation: "example_lab" } })).status, 403);
  assert.equal((await call(contract, { as: PROVIDER, query: { all: "1" } })).status, 403);
  assert.equal((await mine(STRANGER)).status, 403); // signed in, but in no organisation
  assert.equal(names().some((n) => n.startsWith("_contracts/")), false);
});

test("a reviewer records it in a record of its own, and the organisation's members read it", async () => {
  start();
  const before = read("_organisations/sample_institute.json");
  const r = await record();
  assert.equal(r.status, 200, JSON.stringify(r.body));
  const rec = read(REL);
  assert.deepEqual(Object.keys(rec).sort(), ["contract", "organisation", "recorded_at", "recorded_by"]);
  assert.deepEqual([rec.organisation, rec.recorded_by], ["sample_institute", REVIEWER]);
  assert.equal(rec.contract.typed.damaged, "destroyed, major");
  assert.deepEqual(read("_organisations/sample_institute.json"), before); // the organisation record is not touched
  const seen = await mine();
  assert.equal(seen.status, 200);
  assert.deepEqual(seen.body.contract, rec.contract);
  assert.equal(seen.body.recorded_at, rec.recorded_at);
  assert.equal("recorded_by" in seen.body, false); // a provider is not told which reviewer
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
  assert.equal((await record({ column: "x" })).status, 400); // no organisation named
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
