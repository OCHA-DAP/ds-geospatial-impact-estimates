// The sentence the organisation page and the review queue show for a delivery's answers.
// The function lives with the pages (provider-site/form-spike/_delivery.js); it is tested here
// because this folder's tests are the ones the deploy runs.
// Run: node --test api-spike/test/delivery-words.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const { answersWords } = require("../../provider-site/form-spike/_delivery.js");

const answers = (damage, analysed) => ({ event: "20260624-ve-earthquake-rehearsal", damage, analysed, relation: { how: "starts" } });

test("a delivery's answers read as one sentence each for damage and for the analysed buildings", () => {
  assert.equal(answersWords(answers({ mode: "values", column: "damage_class", damaged: ["destroyed", "major"], not_damaged: ["none"], not_assessed: [] }, { mode: "area_file", hdx_resource: "x" })),
    "Damage: in damage_class, destroyed, major = damaged; none = not damaged. Analysed: every building inside the area file.");
  assert.equal(answersWords(answers({ mode: "threshold", column: "score", threshold: 0.35, damaged_when: "at_most" }, { mode: "rows" })),
    "Damage: in score, at most 0.35 = damaged. Analysed: the buildings in the file.");
  assert.equal(answersWords(answers({ mode: "every_row" }, { mode: "not_stated" })),
    "Damage: every row is a damaged building. Analysed: not known, so the map shows a count and no rate.");
});

test("answers in a shape the page does not know are an error, never an empty cell", () => {
  assert.throws(() => answersWords(answers({ mode: "grades" }, { mode: "rows" })), /states damage in a way this page does not know: grades/);
  assert.throws(() => answersWords(answers({ mode: "every_row" }, { mode: "somewhere" })), /states the analysed buildings in a way this page does not know: somewhere/);
  assert.throws(() => answersWords(null), /has no answers/);
});
