// Shared by the organisation page and the review queue: a short-form delivery's answers in words.
// It returns text, built from what a provider typed. The pages escape it before it goes into markup.
// Answers in a shape this file does not know throw: the pages then show the row as unreadable,
// never as a delivery with nothing to say.
function answersWords(answers) {
  if (!answers || !answers.damage || !answers.analysed) throw new Error("this delivery has no answers");
  const d = answers.damage, a = answers.analysed;
  let damage;
  if (d.mode === "every_row") damage = "every row is a damaged building";
  else if (d.mode === "threshold") damage = `in ${d.column}, ${d.damaged_when === "at_least" ? "at least" : "at most"} ${d.threshold} = damaged`;
  else if (d.mode === "values") {
    damage = `in ${d.column}, ` + [[d.damaged, "damaged"], [d.not_damaged, "not damaged"], [d.not_assessed, "not assessed"]]
      .filter(([values]) => values.length).map(([values, meaning]) => `${values.join(", ")} = ${meaning}`).join("; ");
  } else throw new Error(`this delivery states damage in a way this page does not know: ${d.mode}`);
  const analysed = { area_file: "every building inside the area file", rows: "the buildings in the file",
    not_stated: "not known, so the map shows a count and no rate" }[a.mode];
  if (!analysed) throw new Error(`this delivery states the analysed buildings in a way this page does not know: ${a.mode}`);
  return `Damage: ${damage}. Analysed: ${analysed}.`;
}

// The Node tests load this file too (api-spike/test/delivery-words.test.js).
if (typeof module !== "undefined") module.exports = { answersWords };
