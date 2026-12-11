const lib = require("../shared/lib");
// Ask to join an organisation that is already registered. The person picks it from the list, and
// their request is written beside the registry (_joins/<organisation>.json) for the
// organisation's members to see. That is all it does. They are not a member, nothing signs them
// in and no mail is sent, until a member lets them in (api-spike/members).
// This route is open to anyone. So it never writes the organisation's record or the per-address
// index, which decide who signs in, and it never sends mail to an address nobody has vouched for.
// "One address, one organisation": an address already a member elsewhere is refused.
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const MAX_EMAIL = 254; // as long as an address can be; what is typed here is stored and shown to members
module.exports = lib.guarded(async function (context, req) {
  const b = (req.body && typeof req.body === "object") ? req.body : {};
  const email = String(b.email || "").trim().toLowerCase(), name = String(b.name || "").trim(), slug = String(b.slug || "");
  if (email.length > MAX_EMAIL || !EMAIL.test(email)) return lib.json(context, 400, { ok: false, message: "That does not look like an email address." });
  if (name.length < 1 || name.length > 120) return lib.json(context, 400, { ok: false, message: "Your name is required." });
  if (!lib.SLUG.test(slug)) return lib.json(context, 400, { ok: false, message: "Unknown organisation." });
  const rec = await lib.getJson(lib.orgRel(slug));
  if (!rec) return lib.json(context, 404, { ok: false, message: "Unknown organisation." });
  const org = rec.organisation.name;
  if (lib.memberOf(rec, email)) return lib.json(context, 200, { ok: true, member: true, message: "You are already a member. Enter your email on the sign-in page for a link." });
  const theirs = await lib.getJson(lib.contactRel(email));
  if (theirs && theirs.slug !== slug) {
    const other = await lib.getJson(lib.orgRel(theirs.slug));
    if (other && lib.memberOf(other, email)) {
      return lib.json(context, 409, { ok: false, message: `${email} is already a member of "${other.organisation.name}". One organisation per address in this spike; use another address for a second organisation.` });
    }
  }
  const asked = await lib.joinRequests(slug);
  // A request whose asker has been let in since is done with: it is neither counted nor kept.
  const waiting = asked.value.waiting.filter((w) => !lib.memberOf(rec, w.email));
  const next = "One of them lets you in on their organisation page, and your sign-in link is emailed to you then.";
  if (waiting.some((w) => w.email === email)) {
    return lib.json(context, 200, { ok: true, waiting: true, message: `Your request to join ${org} is already with its members. ${next}` });
  }
  if (waiting.length >= lib.MAX_WAITING) {
    return lib.json(context, 409, { ok: false, message: `${org} has ${lib.MAX_WAITING} requests waiting already. One of its members has to look at them before another is taken.` });
  }
  if (lib.throttled(`join:${email}`) || lib.throttled(`join-ip:${lib.clientIp(req)}`)) {
    return lib.json(context, 429, { ok: false, message: "One request per minute. Try again shortly." });
  }
  const record = { organisation: slug, waiting: [...waiting, { email, name, asked_at: new Date().toISOString() }] };
  if (!(await lib.putJsonIf(lib.joinRel(slug), record, asked.etag))) {
    return lib.json(context, 409, { ok: false, message: "Someone else asked to join at the same moment. Try again. Nothing saved." });
  }
  context.log(`a request to join ${slug} was added (${record.waiting.length} waiting)`);
  lib.json(context, 200, { ok: true, waiting: true, organisation: org, message: `Your request to join ${org} is with its members. ${next}` });
});
