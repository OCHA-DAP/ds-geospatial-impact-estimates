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

// Where the delivery job has got to with a delivery (what the API returns as `processing`): the
// words for a small label, a line under it, and whether the provider can correct and resubmit.
// null means the job has not taken the delivery. This first part of the job stops once the
// answers are checked; placing a delivery and its preview bring further states, and a state this
// file does not know throws rather than being shown as something else.
function processingWords(p) {
  if (p === null) return { chip: "received", kind: "info", note: "Your answers are checked against the file at the job's next run. It is started by hand for now, so this can take a while." };
  switch (p.state) {
    case "checking": return { chip: "processing: checking your answers", kind: "info", note: "" };
    case "checked": return { chip: "your answers fit the file", kind: "ok", note: "Placing it on the building map is the next step, and is not switched on yet. A reviewer looks at it." };
    case "could_not_be_read": return { chip: "could not be read", kind: "warn", note: p.reason || "", correct: true };
    case "could_not_be_processed": return { chip: "could not be processed", kind: "warn", note: p.reason || "", correct: true };
    // a provider is not sent the reason of an error of ours; a reviewer is
    case "error": return { chip: "something failed on our side", kind: "warn", note: p.reason || "Not in your file. The check is tried again, and we are told." };
    default: throw new Error(`this delivery is in a state this page does not know: ${p.state}`);
  }
}

// What the organisation page offers for correcting a delivery (ADR-0055). Any delivery can be
// corrected, whatever became of it, by a new delivery that names it: { from } is the delivery to
// correct. Once a later delivery corrects it, the page says so instead of offering a second
// correction: { by } is the newest such delivery. An accepted delivery still counts until a
// correction in its chain is accepted (the pipeline's rule, gie.submissions.superseded):
// stillCounts says so. `all` is the organisation's deliveries, as /api/submissions returns them.
function correctionOffer(r, all) {
  const fixes = all.filter((o) => o.corrects === r.saved_to);
  if (!fixes.length) return { from: r.saved_to };
  const accepted = (d) => Boolean(d.review) && d.review.status === "accepted";
  const chain = [], next = [...fixes];
  while (next.length) {
    const d = next.pop();
    chain.push(d);
    next.push(...all.filter((o) => o.corrects === d.saved_to));
  }
  const by = fixes.reduce((a, b) => (b.received_at > a.received_at ? b : a));
  return { by, stillCounts: accepted(r) && !chain.some(accepted) };
}

// When a delivery was received, from its record's name: `YYYY-MM-DD/<organisation>_<event>_<moment>.json`
// (the shape of lib.DELIVERY_REL), where the moment is that time written with "-" for ":" and "."
// (api-spike/submit). Null for any other name, and for a moment that is not a real time: never a
// made-up date.
function receivedAt(path) {
  const m = /^\d{4}-\d{2}-\d{2}\/[a-z0-9][a-z0-9_-]{0,140}_(\d{4}-\d{2}-\d{2})T(\d{2})-(\d{2})-(\d{2})-(\d{3})Z\.json$/.exec(String(path || ""));
  if (!m) return null;
  const iso = `${m[1]}T${m[2]}:${m[3]}:${m[4]}.${m[5]}Z`, t = new Date(iso);
  return !Number.isNaN(t.getTime()) && t.toISOString() === iso ? iso : null;
}

// The Node tests load this file too (api-spike/test/delivery-words.test.js, correction-offer.test.js,
// received-at.test.js).
if (typeof module !== "undefined") module.exports = { answersWords, contractWords, processingWords, correctionOffer, receivedAt };
