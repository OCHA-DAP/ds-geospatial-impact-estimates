const lib = require("../shared/lib");
// The review gate. Reviewers only: the allow-list is _reviewers.json in the registry folder.
//   GET  /api/review[?event=<id>]  every organisation's deliveries with their review history
//   POST /api/review               { delivery, status: "accepted" | "returned", note }
// A decision is appended to a record beside the delivery (_reviews/<delivery path>). The
// delivery itself is never rewritten, and earlier decisions are kept.
const FOLDER = /^ds-geospatial-impact-estimates\/spike\/submissions\//;

async function queue(context, req) {
  const event = req.query && req.query.event ? String(req.query.event) : null;
  if (event !== null && !lib.SLUG.test(event)) return lib.json(context, 400, { ok: false, message: "event must be an event id." });
  const names = (await lib.listBlobs()).map((b) => b.name.replace(FOLDER, ""));
  const reviewed = new Set(names.filter((n) => n.startsWith(`${lib.REVIEW_PREFIX}/`)).map((n) => n.slice(lib.REVIEW_PREFIX.length + 1)));
  const stated = new Set(names.filter((n) => n.startsWith(`${lib.STATE_PREFIX}/`)).map((n) => n.slice(lib.STATE_PREFIX.length + 1)));
  const rows = [];
  // Newest first, by the moment each was received, which ends its record's name. Sorting whole
  // names would order a day by organisation, since a name starts with the day and the organisation.
  // Ties (one moment, two names) go by the names' characters, as the pipeline orders them, whatever
  // the server's language.
  const moment = (rel) => rel.slice(-29, -5), byText = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  const newestFirst = (a, b) => byText(moment(b), moment(a)) || byText(b, a);
  for (const rel of names.filter((n) => lib.DELIVERY_REL.test(n)).sort(newestFirst).slice(0, 200)) {
    const d = await lib.getJson(rel);
    if (!d) { rows.push({ delivery: rel, error: "record vanished between listing and read" }); continue; }
    const f = d.form || {};
    if (event !== null && f.event !== event) continue;
    const rev = reviewed.has(rel) ? await lib.getJson(lib.reviewRel(rel)) : null;
    // where the delivery job has got to; a reviewer is also told the reason of an error of ours
    let processing;
    try { processing = lib.processingState(stated.has(rel) ? await lib.getJson(lib.stateRel(rel)) : null, true); }
    catch (e) { rows.push({ delivery: rel, error: e.message }); continue; }
    // form_version 2 is the short form and carries its answers; no version means the earlier long form.
    rows.push({ delivery: rel, received_at: d.received_at, submitted_by: d.submitted_by, organisation: d.organisation ? { slug: d.organisation.slug, name: d.organisation.name } : null,
      form_version: f.version === undefined ? 1 : f.version, answers: f.answers || null, corrects: f.corrects || null, event: f.event, product: f.product, category: f.category, method: f.method, status: f.status, provider_version: f.provider_version, url: f.url, extent_url: f.extent_url,
      processing, review: lib.reviewState(rev), decisions: (rev && rev.decisions) || [] });
  }
  lib.json(context, 200, { ok: true, count: rows.length, deliveries: rows });
}

async function decide(context, req, session) {
  const b = (req.body && typeof req.body === "object" && !Array.isArray(req.body)) ? req.body : null;
  if (!b) return lib.json(context, 400, { ok: false, message: "Body must be a JSON object." });
  const delivery = String(b.delivery || ""), status = String(b.status || ""), note = String(b.note || "").trim();
  if (!lib.DELIVERY_REL.test(delivery)) return lib.json(context, 400, { ok: false, message: "delivery must be the path of a delivery record. Nothing saved." });
  if (!lib.REVIEW_STATUSES.includes(status)) return lib.json(context, 400, { ok: false, message: `status must be one of: ${lib.REVIEW_STATUSES.join(", ")}. Nothing saved.` });
  if (note.length > 1000) return lib.json(context, 400, { ok: false, message: "note must be 1000 characters or fewer. Nothing saved." });
  if (status === "returned" && !note) return lib.json(context, 400, { ok: false, message: "A returned delivery needs a note saying what to change. Nothing saved." });
  if (!(await lib.getJson(delivery))) return lib.json(context, 404, { ok: false, message: "No such delivery. Nothing saved." });
  const rel = lib.reviewRel(delivery);
  const current = await lib.getJsonWithEtag(rel);
  const record = current ? current.value : { delivery, decisions: [] };
  if (!Array.isArray(record.decisions)) throw new Error(`review record ${rel} is malformed: no decisions list`);
  record.decisions.push({ status, by: session.email, at: new Date().toISOString(), note });
  if (!(await lib.putJsonIf(rel, record, current ? current.etag : null))) {
    return lib.json(context, 409, { ok: false, message: "Someone else reviewed this delivery at the same moment. Reload and decide again. Nothing saved." });
  }
  lib.json(context, 200, { ok: true, delivery, review: lib.reviewState(record), decisions: record.decisions });
}

module.exports = lib.guarded(async function (context, req) {
  const s = lib.sessionFrom(req);
  if (!s) return lib.json(context, 401, { ok: false, message: "Sign in first." });
  if (!(await lib.isReviewer(s.email))) return lib.json(context, 403, { ok: false, message: "This address is not a reviewer." });
  if (String(req.method).toUpperCase() === "GET") return queue(context, req);
  return decide(context, req, s);
});
