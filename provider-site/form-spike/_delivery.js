// Shared by the organisation page and the review queue: a delivery's answers, or an organisation's
// data contract, in words. It returns text, built from what was typed. The pages escape it before
// it goes into markup. Answers in a shape this file does not know throw: the pages then show
// the row as unreadable, never as something with nothing to say.
function words(what, answers, area) {
  if (!answers || !answers.damage || !answers.analysed) throw new Error(`this ${what} has no answers`);
  const d = answers.damage, a = answers.analysed;
  let damage;
  if (d.mode === "every_row") damage = "every row is a damaged building";
  else if (d.mode === "threshold") damage = `in ${d.column}, ${d.damaged_when === "at_least" ? "at least" : "at most"} ${d.threshold} = damaged`;
  else if (d.mode === "values") {
    damage = `in ${d.column}, ` + [[d.damaged, "damaged"], [d.not_damaged, "not damaged"], [d.not_assessed, "not assessed"]]
      .filter(([values]) => values.length).map(([values, meaning]) => `${values.join(", ")} = ${meaning}`).join("; ");
  } else throw new Error(`this ${what} states damage in a way this page does not know: ${d.mode}`);
  const analysed = { area_file: area, rows: "the buildings in the file", not_stated: "not known, so the map shows a count and no rate" }[a.mode];
  if (!analysed) throw new Error(`this ${what} states the analysed buildings in a way this page does not know: ${a.mode}`);
  return `Damage: ${damage}. Analysed: ${analysed}.`;
}
// A short-form delivery's answers (the record's form.answers).
function answersWords(answers) { return words("delivery", answers, "every building inside the area file"); }
// An organisation's data contract (what /api/contract returns as `contract`). It agrees that an
// area is given; which file it is comes with each delivery.
function contractWords(contract) { return words("data contract", contract, "every building inside an area, whose file is linked with each delivery"); }

// The Node tests load this file too (api-spike/test/delivery-words.test.js).
if (typeof module !== "undefined") module.exports = { answersWords, contractWords };
