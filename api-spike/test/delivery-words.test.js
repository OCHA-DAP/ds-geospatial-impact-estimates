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

test("a data contract reads the same way, and says that an area's file comes with each delivery", () => {
  const { contractWords } = require("../../provider-site/form-spike/_delivery.js");
  assert.equal(contractWords({ typed: {}, damage: { mode: "values", column: "damage_class", damaged: ["destroyed"], not_damaged: ["none"], not_assessed: [] }, analysed: { mode: "area_file" } }),
    "Damage: in damage_class, destroyed = damaged; none = not damaged. Analysed: every building inside an area, whose file is linked with each delivery.");
  assert.equal(contractWords({ typed: {}, damage: { mode: "every_row" }, analysed: { mode: "not_stated" } }),
    "Damage: every row is a damaged building. Analysed: not known, so the map shows a count and no rate.");
  assert.throws(() => contractWords({ typed: {} }), /this data contract has no answers/);
});

test("each state the delivery job can leave a delivery in has its words; an unknown state is an error", () => {
  const { processingWords } = require("../../provider-site/form-spike/_delivery.js");
  assert.equal(processingWords(null).chip, "received"); // the job has not taken it
  assert.match(processingWords(null).note, /started by hand for now/);
  assert.deepEqual(processingWords({ state: "checking" }), { chip: "processing: checking your answers", kind: "info", note: "" });
  assert.equal(processingWords({ state: "checked" }).chip, "your answers fit the file");
  assert.match(processingWords({ state: "checked" }).note, /not switched on yet/); // placing is the next part of the job
  assert.deepEqual(processingWords({ state: "could_not_be_processed", reason: "the file has no column named damage_class" }),
    { chip: "could not be processed", kind: "warn", note: "the file has no column named damage_class", correct: true });
  assert.equal(processingWords({ state: "could_not_be_read", reason: "totals per district, no shapes" }).correct, true);
  // an error of ours: a provider gets no reason and is told it is not their file; a reviewer gets the reason
  assert.match(processingWords({ state: "error" }).note, /Not in your file/);
  assert.equal(processingWords({ state: "error", reason: "OSError: no route to HDX" }).note, "OSError: no route to HDX");
  assert.equal(processingWords({ state: "error" }).correct, undefined);
  assert.throws(() => processingWords({ state: "preview_ready" }), /a state this page does not know: preview_ready/);
});
