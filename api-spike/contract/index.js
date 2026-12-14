const lib = require("../shared/lib");
const contracts = require("../shared/contracts");
const { contractFrom, Refused } = require("../shared/answers");
// The data contract: an organisation's answers to questions 2 to 4 of the form (which column
// holds the damage, what its values mean, how the analysed buildings are given). It is optional.
// An organisation that has one finds its form filled in from it.
//   GET  /api/contract                      a member: their own organisation's contract, or null
//   GET  /api/contract?organisation=<key>   a reviewer: that organisation's (a member: their own)
//   GET  /api/contract?all=1                a reviewer: every organisation, with its contract or null
//   POST /api/contract                      a member: { column, kind, ... } saves their own organisation's,
//                                           and { remove: true } saves that there is none;
//                                           a reviewer: the same for any organisation, with { organisation: <key> }.
//                                           { seen: <the version the page showed, 0 for none> } refuses the
//                                           save when the contract has changed since.
// A member's organisation is the one behind the signed-in address, never one named in the request
// (ADR-0054). The record itself is api-spike/shared/contracts.js.

// What is told about a record. A reviewer is told who saved it. A member is told who when the
// saver acted as a member of their organisation, and otherwise only that it was the review team:
// a provider is not told which reviewer. The record says which it was at the time; one made
// before that was written down goes by who is, or was until removed, a member.
function told(orgRec, rec, toReviewer) {
  const org = orgRec.organisation, by = rec ? rec.recorded_by : null;
  const team = Boolean(by) && (rec.recorded_as ? rec.recorded_as === "review team" : !lib.wasMember(orgRec, by));
  return { organisation: { slug: org.slug, name: org.name }, contract: rec ? rec.contract : null, version: contracts.versionOf(rec), recorded_at: rec ? rec.recorded_at : null,
    ...(toReviewer ? { recorded_by: by } : { recorded_by: by && !team ? by : null, by_review_team: team }) };
}
const recordOf = async (slug) => { const got = await contracts.read(slug); return got ? got.value : null; };
// The record of the organisation with this key, or null. The key is checked before it names a record.
async function organisationRecord(slug) {
  if (typeof slug !== "string" || !lib.SLUG.test(slug)) return undefined; // not a key at all
  const rec = await lib.getJson(lib.orgRel(slug));
  return rec && rec.organisation ? rec : null;
}

async function read(context, req, s) {
  const q = req.query || {};
  const mine = await lib.registryFor(s.email);
  // their own: with no organisation named, or with their own named
  if (!q.all && (!q.organisation || (mine !== null && q.organisation === mine.organisation.slug))) {
    if (!mine) return lib.json(context, 403, { ok: false, message: "Your address is not a member of a registered organisation." });
    return lib.json(context, 200, { ok: true, ...told(mine, await recordOf(mine.organisation.slug), false) });
  }
  if (!(await lib.isReviewer(s.email))) return lib.json(context, 403, { ok: false, message: "This address is not a reviewer. Only a reviewer reads another organisation's data contract." });
  if (q.all) {
    const names = (await lib.listBlobs()).map((b) => b.name.replace(/^ds-geospatial-impact-estimates\/spike\/submissions\//, ""));
    const organisations = [];
    for (const n of names.filter((x) => x.startsWith(`${lib.ORG_PREFIX}/`) && x.endsWith(".json"))) {
      const rec = await lib.getJson(n);
      if (!rec || !rec.organisation) throw new Error(`${n} is not an organisation record`);
      organisations.push({ slug: rec.organisation.slug, ...told(rec, await recordOf(rec.organisation.slug), true) });
    }
    organisations.sort((a, b) => a.slug.localeCompare(b.slug));
    return lib.json(context, 200, { ok: true, organisations });
  }
  const orgRec = await organisationRecord(q.organisation);
  if (orgRec === undefined) return lib.json(context, 400, { ok: false, message: "organisation must be an organisation's key." });
  if (!orgRec) return lib.json(context, 404, { ok: false, message: "No such organisation." });
  lib.json(context, 200, { ok: true, ...told(orgRec, await recordOf(orgRec.organisation.slug), true) });
}

async function write(context, req, s) {
  const body = (req.body && typeof req.body === "object" && !Array.isArray(req.body)) ? req.body : null;
  if (!body) return lib.json(context, 400, { ok: false, message: "Body must be a JSON object." });
  // Whose contract. With no organisation named, or the caller's own: the caller's, as its member.
  // Any other organisation: only a reviewer.
  const mine = await lib.registryFor(s.email);
  const named = body.organisation;
  const own = named === undefined || named === null || named === "" || (mine !== null && named === mine.organisation.slug);
  let orgRec;
  if (own) {
    if (!mine) return lib.json(context, 403, { ok: false, message: "Your address is not a member of a registered organisation. Nothing saved." });
    orgRec = mine;
  } else {
    if (!(await lib.isReviewer(s.email))) return lib.json(context, 403, { ok: false, message: "A member saves their own organisation's data contract. Only a reviewer saves another organisation's. Nothing saved." });
    orgRec = await organisationRecord(named);
    if (orgRec === undefined) return lib.json(context, 400, { ok: false, message: "organisation must be an organisation's key. Nothing saved." });
    if (!orgRec) return lib.json(context, 404, { ok: false, message: "No such organisation. Nothing saved." });
  }
  // What the saver's page showed: the contract's version, 0 for none.
  if ("seen" in body && !(Number.isInteger(body.seen) && body.seen >= 0)) {
    return lib.json(context, 400, { ok: false, message: "seen must be the version of the contract the page showed, 0 for none. Nothing saved." });
  }
  let contract = null; // removing: the folder's key cannot delete, and a record that says "none" keeps who and when
  if (body.remove !== true) {
    try { contract = contractFrom(body); }
    catch (e) {
      if (!(e instanceof Refused)) throw e;
      return lib.json(context, 400, { ok: false, message: e.message });
    }
  }
  const done = await contracts.save(orgRec.organisation.slug, contract, s.email, { as: own ? "member" : "review team", ...("seen" in body ? { seen: body.seen } : {}) });
  if (!done.saved) {
    return lib.json(context, 409, { ok: false, message: done.why === "changed"
      ? "This data contract was changed since you opened the page. Reload the page to see it, then make your change again. Nothing saved."
      : "Someone else saved this data contract at the same moment. Reload the page and look at it before you save again. Nothing saved." });
  }
  lib.json(context, 200, { ok: true, ...told(orgRec, done.record, !own) });
}

module.exports = lib.guarded(async function (context, req) {
  const s = lib.sessionFrom(req);
  if (!s) return lib.json(context, 401, { ok: false, message: "Sign in first." });
  if (String(req.method).toUpperCase() === "GET") return read(context, req, s);
  return write(context, req, s);
});
