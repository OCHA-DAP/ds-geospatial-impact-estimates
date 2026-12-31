const lib = require("../shared/lib");
function safeOrigin(req) { try { return lib.origin(req); } catch (e) { return null; } }
// Who is signed in and, from the registry on blob, which organisation they belong to.
// `org` is null both when none is registered and when the registry could not be read; the second
// case also carries `org_error`, so the pages show a failure instead of "not registered".
module.exports = lib.guarded(async function (context, req) {
  const s = lib.sessionFrom(req);
  if (!s) return lib.json(context, 200, { email: null, link_origin: safeOrigin(req) });
  // `hdx` is set when the organisation's members come from HDX (ADR-0061): which HDX
  // organisation, where our copy of its members came from and when, and how many it holds. The
  // pages show it, so that made-up members or a development copy are never taken for HDX itself.
  let rec = null, org_error = null, hdx = null;
  try {
    rec = await lib.registryFor(s.email);
    if (rec && lib.hdxLink(rec) !== null) {
      const copy = await lib.hdxMembers(rec.organisation.slug);
      hdx = { organisation: copy.hdx_organisation, source: copy.source, fetched_at: copy.fetched_at, members: copy.fingerprints.length };
    }
  }
  catch (e) { context.log.error(e); rec = null; hdx = null; org_error = `could not read the registry: ${e.message}`; }
  const me = lib.memberEntry(rec, s.email);
  // null = the reviewer list could not be read; the pages then say so instead of hiding the queue.
  let reviewer = false, reviewer_error = null;
  try { reviewer = await lib.isReviewer(s.email); }
  catch (e) { context.log.error(e); reviewer = null; reviewer_error = `could not read the reviewer list: ${e.message}`; }
  lib.json(context, 200, { email: s.email, name: (me && me.name) || "", exp: s.exp, via: s.via, org: rec ? rec.organisation : null,
    membership: rec ? (hdx ? "hdx" : "registry") : null, ...(hdx ? { hdx } : {}),
    members: lib.membersOf(rec).map((m) => ({ email: m.email, name: m.name, added_at: m.added_at })), ...(org_error ? { org_error } : {}),
    reviewer, ...(reviewer_error ? { reviewer_error } : {}), link_origin: safeOrigin(req) });
});
