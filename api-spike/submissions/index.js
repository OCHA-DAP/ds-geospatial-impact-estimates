const lib = require("../shared/lib");
const EVENTS = require("../shared/events.json").map((e) => e.id);
// The signed-in organisation's submissions, as table rows: the records are read back from the
// spike folder and summarised. Scoped to the organisation (no cross-organisation listing).
// A delivery's name starts with its organisation's key, and one key can be the start of another's
// ("reach", "reach_initiative"). So a name only makes a record a candidate: a record is listed when
// the record itself names this organisation. One that cannot be read, or that names another
// organisation or none, is listed as an error only where its name is exactly this organisation's
// (an event the site knows, then a moment); anywhere else it is left out and logged, since whose
// it is cannot be told.
const MOMENT = /^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}-\d{3}Z\.json$/;
module.exports = lib.guarded(async function (context, req) {
  const s = lib.sessionFrom(req);
  if (!s) return lib.json(context, 401, { ok: false, message: "Sign in first." });
  const rec = await lib.registryFor(s.email);
  if (!rec) return lib.json(context, 403, { ok: false, message: "Your address is not a member of a registered organisation." });
  const slug = rec.organisation.slug, prefix = `${lib.ORG_PREFIX}/`, cprefix = `${lib.CONTACT_PREFIX}/`;
  const all = await lib.listBlobs();
  const rel = (b) => b.name.replace(/^ds-geospatial-impact-estimates\/spike\/submissions\//, "");
  // Blob names are <date>/<slug>_<event>_<ts>.json; the slug is validated at write time so the
  // underscore split is reliable only on our own prefix, hence the exact-prefix test.
  const mine = all.filter((b) => { const r = rel(b); return !r.startsWith(prefix) && !r.startsWith(cprefix) && /^\d{4}-\d{2}-\d{2}\//.test(r) && r.slice(11).startsWith(`${slug}_`); });
  // Review records sit beside the deliveries; only the ones the listing shows are read.
  const reviewed = new Set(all.map(rel).filter((r) => r.startsWith(`${lib.REVIEW_PREFIX}/`)).map((r) => r.slice(lib.REVIEW_PREFIX.length + 1)));
  // So do the states the delivery job writes.
  const stated = new Set(all.map(rel).filter((r) => r.startsWith(`${lib.STATE_PREFIX}/`)).map((r) => r.slice(lib.STATE_PREFIX.length + 1)));
  const rows = [];
  const exactly = (r) => { const rest = r.slice(11 + slug.length + 1); return EVENTS.some((ev) => rest.startsWith(`${ev}_`) && MOMENT.test(rest.slice(ev.length + 1))); };
  const wrong = (r, why) => {
    if (exactly(r)) return rows.push({ saved_to: r, error: why });
    context.log.error(`${r}: ${why}. Its name is not exactly ${slug}'s, so it is left out of ${slug}'s list.`);
  };
  for (const b of mine.slice().reverse()) {
    if (rows.length >= 100) break;
    const r = rel(b);
    let d;
    try { d = await lib.getJson(r); } catch (e) { wrong(r, e.message); continue; }
    if (!d) { wrong(r, "record vanished between listing and read"); continue; }
    if (!d.organisation || d.organisation.slug !== slug) {
      if (!d.organisation) wrong(r, "the record names no organisation");
      else if (exactly(r)) rows.push({ saved_to: r, error: "the record names another organisation" }); // nothing it holds is shown
      continue; // otherwise another organisation's, whose key starts with this one's
    }
    const f = d.form || {};
    let processing;
    try { processing = lib.processingState(stated.has(r) ? await lib.getJson(lib.stateRel(r)) : null, false); }
    catch (e) { rows.push({ saved_to: r, error: e.message }); continue; }
    // form_version 2 is the short form (answers, and what was typed, so that a returned delivery can
    // be corrected). A record with no version was made with the long form the short one replaced.
    rows.push({ saved_to: r, received_at: d.received_at, submitted_by: d.submitted_by, form_version: f.version === undefined ? 1 : f.version,
      answers: f.answers || null, typed: f.typed || null, corrects: f.corrects || null, event: f.event, product: f.product, category: f.category, method: f.method,
      status: f.status, provider_version: f.provider_version, url: f.url, extent_url: f.extent_url, extent: f.extent, post_from: f.post_from, post_to: f.post_to,
      n_analysed: f.n_analysed, n_damaged: f.n_damaged, delivery: f.delivery,
      processing, review: lib.reviewState(reviewed.has(r) ? await lib.getJson(lib.reviewRel(r)) : null) });
  }
  lib.json(context, 200, { ok: true, organisation: rec.organisation, count: rows.length, submissions: rows });
});
