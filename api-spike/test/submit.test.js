// The short form end to end through the API: what /api/submit saves and refuses, what the
// organisation page and the review queue are told about a delivery, and the list of events.
// Run: node --test api-spike/test/submit.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs");
const path = require("path");
const { lib, seed, put, read, names, call, organisation } = require("./_registry");
const submit = require("../submit/index");
const submissions = require("../submissions/index");
const review = require("../review/index");
const events = require("../events/index");

const FILE = "https://data.humdata.org/dataset/sample-damage-assessment/resource/11111111-2222-3333-4444-555555555555";
const AREA = "https://data.humdata.org/dataset/sample-damage-assessment/resource/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";
const EVENT = "20260624-ve-earthquake-rehearsal";
const PROVIDER = "provider@example.org", OTHER = "other@example.org", REVIEWER = "reviewer@example.org", STRANGER = "stranger@example.org";
const typed = (changes = {}) => ({ link: FILE, event: EVENT, column: "damage_class", kind: "values", damaged: "destroyed", not_damaged: "none",
  not_assessed: "", when: "at_least", threshold: "", analysed: "area", area: AREA, ...changes });
// A delivery made with the long form the short one replaces, as those records are stored.
const OLD = `2026-12-03/sample_institute_${EVENT}_2026-12-03T10-00-00-000Z.json`;
const THEIRS = `2026-12-03/example_lab_${EVENT}_2026-12-03T11-00-00-000Z.json`;
const longForm = (slug, name, email) => ({ received_at: "2026-12-03T10:00:00.000Z", submitted_by: email, organisation: { slug, name },
  form: { event: EVENT, product: "Damage points", category: "analysis", method: "optical_ml", url: FILE, extent: "polygon", extent_url: AREA } });
function start(extra = {}) {
  seed({ "_reviewers.json": { reviewers: [REVIEWER] },
    ...organisation("sample_institute", "Sample Institute", PROVIDER), ...organisation("example_lab", "Example Lab", OTHER),
    ...organisation("review_team", "Review Team", REVIEWER),
    [OLD]: longForm("sample_institute", "Sample Institute", PROVIDER), [THEIRS]: longForm("example_lab", "Example Lab", OTHER), ...extra });
}
const send = (body, as = PROVIDER) => call(submit, { method: "POST", as, body });
const deliveries = () => names().filter((n) => lib.DELIVERY_REL.test(n)).sort();

test("signed out is 401 and an unregistered address is 403; neither saves anything", async () => {
  start();
  const before = names().length;
  assert.equal((await send(typed(), null)).status, 401);
  assert.equal((await send(typed(), STRANGER)).status, 403);
  assert.equal(names().length, before);
});

test("a complete form is saved as one record: checked answers, what was typed, and nothing else from the browser", async () => {
  start();
  const r = await send({ ...typed(), org_slug: "example_lab", organisation: { slug: "example_lab" }, anything: "else" });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  const added = deliveries().filter((n) => n !== OLD && n !== THEIRS);
  assert.equal(added.length, 1);
  assert.match(added[0], new RegExp(`^\\d{4}-\\d{2}-\\d{2}/sample_institute_${EVENT}_`));
  assert.equal(r.body.saved_to.endsWith(added[0]), true);
  const rec = read(added[0]);
  assert.equal(rec.submitted_by, PROVIDER);
  assert.equal(rec.organisation.slug, "sample_institute"); // from the registry, whatever the browser says
  assert.deepEqual(Object.keys(rec.form).sort(), ["answers", "event", "extent_url", "typed", "url", "version"]);
  assert.equal(rec.form.version, 2);
  assert.deepEqual([rec.form.event, rec.form.url, rec.form.extent_url], [EVENT, FILE, AREA]); // the keys the pipeline's reader of this folder relies on
  assert.deepEqual(rec.form.answers.damage, { mode: "values", column: "damage_class", damaged: ["destroyed"], not_damaged: ["none"], not_assessed: [] });
  assert.equal(rec.form.typed.damaged, "destroyed");
});

test("with no area file the record's area link is empty, whatever was left in the box", async () => {
  start();
  const r = await send(typed({ analysed: "not_stated" }));
  assert.equal(r.status, 200);
  const rec = read(deliveries().find((n) => n !== OLD && n !== THEIRS));
  assert.equal(rec.form.extent_url, "");
  assert.deepEqual(rec.form.answers.analysed, { mode: "not_stated" });
});

test("a refused form says which answer is wrong and saves nothing", async () => {
  start();
  const before = names().length;
  const r = await send(typed({ damaged: "" }));
  assert.equal(r.status, 400);
  assert.equal(r.body.message, "Question 3: say which values mean damaged.");
  assert.equal(names().length, before);
});

test("the long form's fields are no longer accepted", async () => {
  start();
  const before = names().length;
  const r = await send({ event: EVENT, product: "Damage points", url: FILE, geom: "points", enc: "class" });
  assert.equal(r.status, 400);
  assert.equal(names().length, before);
});

test("a correction names the delivery it corrects, and only one of the organisation's own", async () => {
  start();
  const fine = await send({ ...typed(), from: OLD });
  assert.equal(fine.status, 200, JSON.stringify(fine.body));
  assert.equal(read(deliveries().find((n) => n !== OLD && n !== THEIRS)).form.corrects, OLD);
  const before = names().length;
  for (const from of [THEIRS, "2026-12-03/sample_institute_nothing_2026-12-03T10-00-00-000Z.json", "_organisations/example_lab.json", 7]) {
    const r = await send({ ...typed(), from });
    assert.equal(r.status, 400, String(from));
    assert.match(r.body.message, /Nothing saved/);
  }
  assert.equal(names().length, before);
});

test("the organisation page is told a short-form delivery's answers, and still lists a long-form one", async () => {
  start();
  await send({ ...typed(), from: OLD });
  const r = await call(submissions, { as: PROVIDER });
  assert.equal(r.status, 200);
  assert.equal(r.body.count, 2); // the organisation's own two, not the other organisation's
  const [latest, old] = r.body.submissions;
  assert.equal(latest.form_version, 2);
  assert.deepEqual(latest.answers.analysed, { mode: "area_file", hdx_resource: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee" });
  assert.equal(latest.typed.column, "damage_class");
  assert.deepEqual([latest.url, latest.extent_url, latest.corrects], [FILE, AREA, OLD]);
  assert.equal(latest.review.status, "submitted");
  assert.equal(old.form_version, 1);
  assert.deepEqual([old.product, old.answers, old.typed], ["Damage points", null, null]);
});

test("the review queue is told the answers too", async () => {
  start();
  await send(typed());
  const r = await call(review, { as: REVIEWER });
  assert.equal(r.status, 200);
  const row = r.body.deliveries.find((d) => d.form_version === 2);
  assert.equal(row.organisation.slug, "sample_institute");
  assert.deepEqual(row.answers.damage.damaged, ["destroyed"]);
  assert.equal(r.body.deliveries.find((d) => d.delivery === OLD).form_version, 1);
});

test("the list of events offers only those that take deliveries", async () => {
  const r = await call(events);
  assert.equal(r.status, 200);
  assert.deepEqual(r.body.events, [{ id: EVENT, name: "Venezuela rehearsal" }]);
  start();
  assert.equal((await send(typed({ event: "20260810-co-earthquake" }))).body.message, "Question 1: 20260810-co-earthquake does not take deliveries.");
});

test("the API's copy of the events is the event registry's: a new or changed event fails here until it is copied", () => {
  // events.yaml is the authority; the API cannot read it once deployed, so it carries a copy.
  const yaml = fs.readFileSync(path.join(__dirname, "..", "..", "events.yaml"), "utf8");
  const blocks = yaml.split(/^\s*- event_id:\s*/m).slice(1);
  assert.ok(blocks.length > 0, "no event found in events.yaml: has its layout changed?");
  const registry = blocks.map((b) => {
    const field = (name) => { const m = b.match(new RegExp(`^\\s*${name}:\\s*(.+?)\\s*(?:#.*)?$`, "m")); assert.ok(m, `an event in events.yaml has no ${name}`); return m[1]; };
    return { id: b.match(/^(\S+)/)[1], name: field("name"), status: field("status") };
  });
  assert.deepEqual(require("../shared/events.json"), registry);
});

// "Keep these answers as our data contract": a tick at the end of the form (ADR-0054).
const CONTRACT = "_contracts/sample_institute.json";
const mine = () => deliveries().filter((n) => n !== OLD && n !== THEIRS);

test("ticking 'keep these answers' saves them as the organisation's data contract, under the submitter's address", async () => {
  start();
  const r = await send({ ...typed(), keep_as_contract: true });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.deepEqual(r.body.contract, { saved: true });
  const delivery = read(mine()[0]), kept = read(CONTRACT);
  assert.deepEqual([kept.organisation, kept.recorded_by], ["sample_institute", PROVIDER]);
  assert.deepEqual(kept.contract.damage, delivery.form.answers.damage); // the same answers as the delivery's
  // a contract keeps the way the analysed buildings are given, never one delivery's link, area file or event
  assert.deepEqual(kept.contract.analysed, { mode: "area_file" });
  assert.deepEqual(Object.keys(kept.contract.typed).sort(), ["analysed", "column", "damaged", "kind", "not_assessed", "not_damaged", "threshold", "when"]);
  assert.equal(JSON.stringify(kept).includes("data.humdata.org"), false);
});

test("without the tick no contract is written, and only a tick counts as one", async () => {
  start();
  for (const keep of [undefined, false, "true", "yes", 1]) {
    const r = await send({ ...typed(), ...(keep === undefined ? {} : { keep_as_contract: keep }) });
    assert.equal(r.status, 200);
    assert.equal("contract" in r.body, false);
  }
  assert.equal(names().some((n) => n.startsWith("_contracts/")), false);
});

test("a refused form saves neither the delivery nor the contract", async () => {
  start();
  const before = names();
  assert.equal((await send({ ...typed({ damaged: "" }), keep_as_contract: true })).status, 400);
  assert.deepEqual(names(), before);
});

test("when the contract cannot be saved the delivery stays saved, and the answer says which is which", async () => {
  const unreadable = { organisation: "sample_institute", contract: { typed: {} } }; // not a contract: no damage, no analysed
  start({ [CONTRACT]: unreadable });
  const r = await send({ ...typed(), keep_as_contract: true });
  assert.equal(r.status, 200);
  assert.equal(r.body.contract.saved, false);
  assert.match(r.body.contract.message, /malformed/);
  assert.equal(mine().length, 1); // the delivery is there
  assert.deepEqual(read(CONTRACT), unreadable); // and the record that could not be read is left as it was
});

test("keeping the answers replaces a contract the organisation had, and what it replaced stays in the record", async () => {
  start({ [CONTRACT]: { organisation: "sample_institute", contract: { typed: { column: "old" }, damage: { mode: "every_row" }, analysed: { mode: "not_stated" } },
    recorded_at: "2026-12-01T10:00:00.000Z", recorded_by: REVIEWER } });
  const r = await send({ ...typed(), keep_as_contract: true });
  assert.deepEqual(r.body.contract, { saved: true });
  const kept = read(CONTRACT);
  assert.equal(kept.contract.typed.column, "damage_class");
  assert.deepEqual(kept.earlier.map((e) => [e.contract.typed.column, e.recorded_by]), [["old", REVIEWER]]);
});
