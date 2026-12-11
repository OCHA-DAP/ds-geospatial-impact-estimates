const lib = require("../shared/lib");
const { contractFrom, Refused } = require("../shared/answers");
// The data contract: what was agreed with an organisation, before a crisis, about questions 2 to 4
// of the form (which column holds the damage, what its values mean, how the analysed buildings
// are given). It is optional. An organisation that has one finds its form filled in from it.
//   GET  /api/contract                      a member: their own organisation's contract, or null
//   GET  /api/contract?organisation=<key>   a reviewer: that organisation's
//   GET  /api/contract?all=1                a reviewer: every organisation, with its contract or null
//   POST /api/contract                      a reviewer: { organisation, column, kind, ... } records it;
//                                           { organisation, remove: true } records that there is none
// Staff record it, and "staff" here is the reviewers' list, the only staff role the site has.
// It lives in a record of its own (_contracts/<organisation>.json), not in the organisation's
// record: registration rewrites that record when an organisation is edited, and would drop it.
const PREFIX = "_contracts";
const rel = (slug) => `${PREFIX}/${slug}.json`;

// An organisation's contract record, or null when none was ever recorded. A record that is not
// shaped like one throws: a broken record must never read as "no contract".
async function recordFor(slug) {
  const rec = await lib.getJson(rel(slug));
  if (rec === null) return null;
  const c = rec && rec.contract;
  const shaped = rec && rec.organisation === slug && "contract" in rec && (c === null || (c && c.typed && c.damage && c.analysed));
  if (!shaped) throw new Error(`${rel(slug)} is malformed: expected { organisation: "${slug}", contract: { typed, damage, analysed } or null }`);
  return rec;
}
// What is told about a record. A provider is not told which reviewer recorded it.
function told(org, rec, toReviewer) {
  return { organisation: { slug: org.slug, name: org.name }, contract: rec ? rec.contract : null, recorded_at: rec ? rec.recorded_at : null,
    ...(toReviewer ? { recorded_by: rec ? rec.recorded_by : null } : {}) };
}
// The organisation with this key, or null. The key is checked before it names a record.
async function organisationOf(slug) {
  if (typeof slug !== "string" || !lib.SLUG.test(slug)) return undefined; // not a key at all
  const rec = await lib.getJson(lib.orgRel(slug));
  return rec && rec.organisation ? rec.organisation : null;
}

async function read(context, req, s) {
  const q = req.query || {};
  if (!q.all && !q.organisation) {
    const reg = await lib.registryFor(s.email);
    if (!reg) return lib.json(context, 403, { ok: false, message: "Your address is not a member of a registered organisation." });
    return lib.json(context, 200, { ok: true, ...told(reg.organisation, await recordFor(reg.organisation.slug), false) });
  }
  if (!(await lib.isReviewer(s.email))) return lib.json(context, 403, { ok: false, message: "This address is not a reviewer. Only a reviewer reads another organisation's data contract." });
  if (q.all) {
    const names = (await lib.listBlobs()).map((b) => b.name.replace(/^ds-geospatial-impact-estimates\/spike\/submissions\//, ""));
    const organisations = [];
    for (const n of names.filter((x) => x.startsWith(`${lib.ORG_PREFIX}/`) && x.endsWith(".json"))) {
      const rec = await lib.getJson(n);
      if (!rec || !rec.organisation) throw new Error(`${n} is not an organisation record`);
      organisations.push({ slug: rec.organisation.slug, ...told(rec.organisation, await recordFor(rec.organisation.slug), true) });
    }
    organisations.sort((a, b) => a.slug.localeCompare(b.slug));
    return lib.json(context, 200, { ok: true, organisations });
  }
  const org = await organisationOf(q.organisation);
  if (org === undefined) return lib.json(context, 400, { ok: false, message: "organisation must be an organisation's key." });
  if (!org) return lib.json(context, 404, { ok: false, message: "No such organisation." });
  lib.json(context, 200, { ok: true, ...told(org, await recordFor(org.slug), true) });
}

async function write(context, req, s) {
  if (!(await lib.isReviewer(s.email))) return lib.json(context, 403, { ok: false, message: "This address is not a reviewer. Only a reviewer records a data contract." });
  const body = (req.body && typeof req.body === "object" && !Array.isArray(req.body)) ? req.body : null;
  if (!body) return lib.json(context, 400, { ok: false, message: "Body must be a JSON object." });
  const org = await organisationOf(body.organisation);
  if (org === undefined) return lib.json(context, 400, { ok: false, message: "organisation must be an organisation's key. Nothing saved." });
  if (!org) return lib.json(context, 404, { ok: false, message: "No such organisation. Nothing saved." });
  let contract = null; // removing: the folder's key cannot delete, and a record that says "none" keeps who and when
  if (body.remove !== true) {
    try { contract = contractFrom(body); }
    catch (e) {
      if (!(e instanceof Refused)) throw e;
      return lib.json(context, 400, { ok: false, message: e.message });
    }
  }
  const rec = { organisation: org.slug, contract, recorded_at: new Date().toISOString(), recorded_by: s.email };
  await lib.putJson(rel(org.slug), rec);
  lib.json(context, 200, { ok: true, ...told(org, rec, true) });
}

module.exports = lib.guarded(async function (context, req) {
  const s = lib.sessionFrom(req);
  if (!s) return lib.json(context, 401, { ok: false, message: "Sign in first." });
  if (String(req.method).toUpperCase() === "GET") return read(context, req, s);
  return write(context, req, s);
});
