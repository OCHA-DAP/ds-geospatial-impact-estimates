// What the short form's answers become, and which answers are refused, before anything is saved.
// Run: node --test api-spike/test/answers.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const { answersFrom, Refused } = require("../shared/answers");

const FILE = "https://data.humdata.org/dataset/sample-damage-assessment/resource/11111111-2222-3333-4444-555555555555";
const AREA = "https://data.humdata.org/dataset/sample-damage-assessment/resource/AAAAAAAA-bbbb-cccc-dddd-eeeeeeeeeeee/download/analysed_area.geojson";
const EVENT = "20260624-ve-earthquake-rehearsal";
const OPEN = [EVENT];
// A complete form: categories in a column, and an area file.
const typed = (changes = {}) => ({ link: FILE, event: EVENT, column: "damage_class", kind: "values", damaged: "destroyed, major", not_damaged: "none",
  not_assessed: "cloud", when: "at_least", threshold: "", analysed: "area", area: AREA, ...changes });
const refusal = (body) => { try { answersFrom(body, OPEN); } catch (e) { if (e instanceof Refused) return e.message; throw e; } return null; };

test("categories and an area file become the answers the specification is built from", () => {
  const got = answersFrom(typed(), OPEN);
  assert.deepEqual(got.answers, {
    event: EVENT,
    damage: { mode: "values", column: "damage_class", damaged: ["destroyed", "major"], not_damaged: ["none"], not_assessed: ["cloud"] },
    analysed: { mode: "area_file", hdx_resource: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee" },
    relation: { how: "starts" },
  });
});

test("numbers become a threshold and its direction; the three boxes are not used", () => {
  const got = answersFrom(typed({ kind: "threshold", when: "at_most", threshold: "0.35", analysed: "rows", area: "" }), OPEN);
  assert.deepEqual(got.answers.damage, { mode: "threshold", column: "damage_class", threshold: 0.35, damaged_when: "at_most" });
  assert.deepEqual(got.answers.analysed, { mode: "rows" });
});

test("no column means every row is a damaged building", () => {
  const got = answersFrom(typed({ column: "", kind: "", damaged: "", not_damaged: "", not_assessed: "", analysed: "not_stated", area: "" }), OPEN);
  assert.deepEqual(got.answers.damage, { mode: "every_row" });
  assert.deepEqual(got.answers.analysed, { mode: "not_stated" });
});

test("what was typed is kept as text, known fields only, so a returned delivery can be corrected", () => {
  const got = answersFrom({ ...typed({ column: "  damage_class  " }), organisation: "someone_else", extra: { deep: true } }, OPEN);
  assert.deepEqual(Object.keys(got.typed).sort(), ["analysed", "area", "area_layer", "area_member", "column", "damaged", "event", "kind", "layer", "link", "member", "not_assessed", "not_damaged", "threshold", "when"]);
  assert.equal(got.typed.column, "damage_class");
});

test("the link has to be one file on HDX", () => {
  for (const link of ["", "not a link", "http://data.humdata.org/dataset/x/resource/11111111-2222-3333-4444-555555555555",
    "https://example.org/dataset/x/resource/11111111-2222-3333-4444-555555555555", "https://data.humdata.org/dataset/sample-damage-assessment"]) {
    assert.match(refusal(typed({ link })), /^(Paste the link to your file on HDX|The link has to be the link of one file on HDX)/, link);
  }
});

test("the event has to be one that takes deliveries", () => {
  assert.equal(refusal(typed({ event: "" })), "Question 1: choose the event.");
  assert.equal(refusal(typed({ event: "20260624-ve-earthquake" })), "Question 1: 20260624-ve-earthquake does not take deliveries.");
});

test("each unanswered question is named in the refusal", () => {
  assert.equal(refusal(typed({ column: "" })), "Question 2: you answered question 3 but named no column.");
  assert.equal(refusal(typed({ kind: "" })), "Question 3: say whether the column holds categories or numbers.");
  assert.equal(refusal(typed({ damaged: " , " })), "Question 3: say which values mean damaged.");
  assert.equal(refusal(typed({ kind: "threshold", threshold: "half" })), "Question 3: give the number.");
  assert.equal(refusal(typed({ kind: "threshold", threshold: "" })), "Question 3: give the number.");
  assert.equal(refusal(typed({ analysed: "" })), "Question 4: say which buildings were analysed.");
  assert.equal(refusal(typed({ area: "" })), "Question 4: paste the link to the area file on HDX.");
});

test("a value cannot be given twice", () => {
  assert.equal(refusal(typed({ not_damaged: "none, major" })), "Question 3: major is given twice. Each value goes in one box.");
});

test("the rows cannot be the analysed buildings when none of them is a building found not damaged", () => {
  const sentence = /^Question 4: the file cannot list every building analysed/;
  assert.match(refusal(typed({ not_damaged: "", analysed: "rows", area: "" })), sentence);
  assert.match(refusal(typed({ column: "", kind: "", analysed: "rows", area: "" })), sentence);
});

test("anything that is not short text is refused, never cleaned up", () => {
  assert.equal(refusal(typed({ column: ["damage_class"] })), "column has to be text.");
  assert.equal(refusal(typed({ damaged: "x".repeat(501) })), "damaged is longer than 500 characters.");
  assert.equal(refusal(typed({ kind: "other" })), "Question 3: say whether the column holds categories or numbers.");
  assert.equal(refusal(typed({ kind: "threshold", threshold: "0.5", when: "sometimes" })), "Question 3: say whether a building is damaged at least or at most at the number.");
});

// ---- layers picked from a file that holds several (ADR-0062): a GeoPackage of two layers, a zip
const SAME = FILE; // the delivery's own file, as the link of the area
test("a layer picked from a file of several is part of the answers, with the zip member it is in", () => {
  const got = answersFrom(typed({ layer: "buildings", member: "shapes/buildings.shp", area_layer: "aoi", area_member: "" }), OPEN);
  assert.deepEqual(got.answers.layer, { member: "shapes/buildings.shp", name: "buildings" });
  assert.deepEqual(got.answers.analysed, { mode: "area_file", hdx_resource: "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", member: null, layer: "aoi" });
  // and with nothing picked the answers are what they always were
  assert.equal("layer" in answersFrom(typed(), OPEN).answers, false);
});

test("the area can be another layer of the delivery's own file, and never the damage layer itself", () => {
  const got = answersFrom(typed({ area: SAME, layer: "buildings", area_layer: "aoi" }), OPEN);
  assert.equal(got.answers.analysed.hdx_resource, got.answers.analysed.hdx_resource.toLowerCase());
  assert.deepEqual([got.answers.layer.name, got.answers.analysed.layer], ["buildings", "aoi"]);
  assert.match(refusal(typed({ area: SAME, layer: "buildings" })), /Question 4.*which of its layers/);
  assert.match(refusal(typed({ area: SAME, layer: "buildings", area_layer: "buildings" })), /cannot be the same layer/);
  assert.match(refusal(typed({ area: SAME })), /Question 4/);
});

test("a pick is text of a sensible length, and a zip member is never named without its layer", () => {
  assert.match(refusal(typed({ member: "shapes/buildings.shp" })), /no layer/);
  assert.match(refusal(typed({ area_member: "aoi.geojson" })), /no layer/);
  assert.match(refusal(typed({ layer: "n".repeat(201) })), /too long/);
  assert.match(refusal(typed({ layer: { name: "buildings" } })), /layer has to be text/);
});
