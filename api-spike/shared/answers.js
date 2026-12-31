// The short form: a link to one file on HDX and four answers. This turns what a provider typed
// into the answers the specification is built from (damage, analysed, relation: the shapes in
// src/gie/delivery/specification.py), or refuses with a sentence written for the provider.
//
// Only what can be known without the file is checked here. Whether the column exists, and
// whether the values are the column's values, is checked against the file by the job that
// reads it. This API never opens a file and never asks HDX anything.
const EVENTS = require("./events.json"); // a copy of events.yaml, kept equal to it by a test
const TAKES_DELIVERIES = ["active", "rehearsal"]; // an event's status, as events.yaml has it
// What the form sends: each field as text, as typed. Nothing else in a request is read.
// The last four are not typed: "Add data from HDX" fills them in when the provider picks a layer
// of a file that holds several (ADR-0062). A layer is told apart by its name and, in a zip, by
// the member it is in.
const FIELDS = ["link", "event", "column", "kind", "damaged", "not_damaged", "not_assessed", "when", "threshold", "analysed", "area",
  "layer", "member", "area_layer", "area_member"];
const MAX_TEXT = 500;
const MAX_NAME = 200; // of a layer's name or a member's path, as a listing holds them
// One file on HDX: /dataset/<name or id>/resource/<id>, with or without its download part.
const HDX_FILE = /^\/dataset\/([^/]+)\/resource\/([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})(?:\/|\/download\/[^/]+\/?)?$/i;

// An answer is missing or cannot be right. The message goes to the provider as it is.
class Refused extends Error {}

function openEvents() {
  return EVENTS.filter((e) => TAKES_DELIVERIES.includes(e.status)).map((e) => ({ id: e.id, name: e.name }));
}

// The file id of a link to one file on HDX, or null when the link is anything else.
function hdxFileId(link) {
  let url;
  try { url = new URL(link); } catch { return null; }
  if (url.protocol !== "https:" || url.hostname !== "data.humdata.org") return null;
  const m = url.pathname.match(HDX_FILE);
  return m ? m[2].toLowerCase() : null;
}

function typedFrom(body, fields = FIELDS) {
  const t = {};
  for (const f of fields) {
    const v = body[f] === undefined || body[f] === null ? "" : body[f];
    if (typeof v !== "string") throw new Refused(`${f} has to be text.`);
    if (v.length > MAX_TEXT) throw new Refused(`${f} is longer than ${MAX_TEXT} characters.`);
    t[f] = v.trim();
  }
  return t;
}

const list = (text) => text.split(",").map((v) => v.trim()).filter(Boolean);

// Questions 2 and 3.
function damageOf(t) {
  if (!t.column) {
    if (t.kind) throw new Refused("Question 2: you answered question 3 but named no column.");
    return { mode: "every_row" };
  }
  if (t.kind === "values") {
    const marks = { damaged: list(t.damaged), not_damaged: list(t.not_damaged), not_assessed: list(t.not_assessed) };
    if (!marks.damaged.length) throw new Refused("Question 3: say which values mean damaged.");
    const seen = new Set();
    for (const v of [...marks.damaged, ...marks.not_damaged, ...marks.not_assessed]) {
      if (seen.has(v)) throw new Refused(`Question 3: ${v} is given twice. Each value goes in one box.`);
      seen.add(v);
    }
    return { mode: "values", column: t.column, ...marks };
  }
  if (t.kind === "threshold") {
    if (t.threshold === "" || !Number.isFinite(Number(t.threshold))) throw new Refused("Question 3: give the number.");
    if (!["at_least", "at_most"].includes(t.when)) throw new Refused("Question 3: say whether a building is damaged at least or at most at the number.");
    return { mode: "threshold", column: t.column, threshold: Number(t.threshold), damaged_when: t.when };
  }
  throw new Refused("Question 3: say whether the column holds categories or numbers.");
}

// Question 4.
function analysedOf(t, damage) {
  if (t.analysed === "area") {
    const id = hdxFileId(t.area);
    if (!id) throw new Refused("Question 4: paste the link to the area file on HDX.");
    return { mode: "area_file", hdx_resource: id };
  }
  if (t.analysed === "rows") {
    // The rule the specification applies, said now and not after the file is read.
    if (damage.mode === "every_row" || (damage.mode === "values" && !damage.not_damaged.length)) {
      throw new Refused("Question 4: the file cannot list every building analysed when none of its rows is a building found not damaged. Choose the area, or neither.");
    }
    return { mode: "rows" };
  }
  if (t.analysed === "not_stated") return { mode: "not_stated" };
  throw new Refused("Question 4: say which buildings were analysed.");
}

// A picked layer as { member, name }, or null when none was picked. `what` starts the sentence
// when the pick cannot be right.
function pickOf(name, member, what) {
  if (!name) {
    if (member) throw new Refused(`${what}: a file inside a zip is named, and no layer of it. Choose the layer again on Add data from HDX.`);
    return null;
  }
  if (name.length > MAX_NAME || member.length > MAX_NAME) throw new Refused(`${what}: the layer's name is too long.`);
  return { member: member || null, name };
}

// { typed, answers } for a request body, where `open` lists the ids of the events that take
// deliveries. Throws Refused for the first answer that is missing or cannot be right.
function answersFrom(body, open) {
  const t = typedFrom(body);
  if (!t.link) throw new Refused("Paste the link to your file on HDX.");
  if (!hdxFileId(t.link)) throw new Refused("The link has to be the link of one file on HDX (https://data.humdata.org/dataset/…/resource/…).");
  if (!t.event) throw new Refused("Question 1: choose the event.");
  if (!open.includes(t.event)) throw new Refused(`Question 1: ${t.event.slice(0, 80)} does not take deliveries.`);
  const damage = damageOf(t);
  let analysed = analysedOf(t, damage);
  // The layers picked, when the files hold several. The job reads exactly these, so the area can
  // be another layer of the delivery's own file, and can never be the damage layer itself.
  const layer = pickOf(t.layer, t.member, "The damage layer");
  if (analysed.mode === "area_file") {
    const area = pickOf(t.area_layer, t.area_member, "Question 4");
    if (analysed.hdx_resource === hdxFileId(t.link)) {
      if (!area) throw new Refused("Question 4: the area is in the same file as the damage. Say which of its layers it is: choose it on Add data from HDX.");
      if (layer && area.name === layer.name && area.member === layer.member) throw new Refused("Question 4: the damage and the analysed area cannot be the same layer.");
    }
    if (area) analysed = { ...analysed, member: area.member, layer: area.name };
  } else if (t.area_layer || t.area_member) {
    pickOf(t.area_layer, t.area_member, "Question 4"); // still refused when it cannot be right
  }
  // Every delivery starts a line of its own for now. Saying that one updates or replaces an
  // earlier one is the versions design's question, which the form does not ask yet.
  return { typed: t, answers: { event: t.event, ...(layer ? { layer } : {}), damage, analysed, relation: { how: "starts" } } };
}

// A data contract: what was agreed with an organisation, before a crisis, about questions 2 to 4.
// The same rules as a delivery's answers, with one difference: an area is agreed as the way the
// analysed buildings are given, and which file it is differs for every delivery, so no link is
// part of the contract. Returns { typed, damage, analysed }. Throws Refused like answersFrom.
const CONTRACT_FIELDS = ["column", "kind", "damaged", "not_damaged", "not_assessed", "when", "threshold", "analysed"];
function contractFrom(body) {
  const t = typedFrom(body, CONTRACT_FIELDS);
  const damage = damageOf(t);
  const analysed = t.analysed === "area" ? { mode: "area_file" } : analysedOf(t, damage);
  return { typed: t, damage, analysed };
}

module.exports = { answersFrom, contractFrom, openEvents, Refused };
