const lib = require("../shared/lib");
// Ask to join an organisation that is already registered. The person picks it from the list, and
// their request is written beside the registry (_joins/<organisation>.json) for the
// organisation's members to see. That is all it does. They are not a member, nothing signs them
// in and no mail is sent, until a member lets them in (api-spike/members).
// This route is open to anyone. So it never writes the organisation's record or the per-address
// index, which decide who signs in, and it never sends mail to an address nobody has vouched for.
// "One address, one organisation": an address already a member elsewhere is refused.
// What is typed here is shown to an organisation's members, and "check the address" is what the
// whole step rests on. So an address is plain printable ASCII: the letters, digits and
// punctuation an address is made of, one @, at most 64 characters before it and 254 in all. No
// letter that only looks like another, no mark that changes how it reads on screen, no comma or
// space. A person whose address has other letters in it cannot ask here, and writes to the team.
const ADDRESS = /^[a-z0-9!#$%&'*+\/=?^_`{|}~.-]{1,64}@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$/;
const MAX_ADDRESS = 254;
// A name may be in any script. It may not carry the marks that reorder text on screen, or control
// characters: they could make what follows it, the address, read as something else.
const HIDDEN = /[\u0000-\u001F\u007F-\u009F\u061C\u200E\u200F\u202A-\u202E\u2066-\u2069]/;
module.exports = lib.guarded(async function (context, req) {
  const b = (req.body && typeof req.body === "object") ? req.body : {};
  const email = String(b.email || "").trim().toLowerCase(), name = String(b.name || "").trim(), slug = String(b.slug || "");
  if (email.length > MAX_ADDRESS || !ADDRESS.test(email)) return lib.json(context, 400, { ok: false, message: "That does not look like an email address. Use its plain form: unaccented letters, digits and the usual punctuation." });
  if (name.length < 1 || name.length > 120) return lib.json(context, 400, { ok: false, message: "Your name is required, in 120 characters or fewer." });
  if (HIDDEN.test(name)) return lib.json(context, 400, { ok: false, message: "Your name holds a character that cannot be shown. Type it again, without pasting." });
  if (!lib.SLUG.test(slug)) return lib.json(context, 400, { ok: false, message: "Unknown organisation." });
  const rec = await lib.getJson(lib.orgRel(slug));
  if (!rec) return lib.json(context, 404, { ok: false, message: "Unknown organisation." });
  const org = rec.organisation.name;
  // A listed organisation's members come from HDX (ADR-0061): nobody here could let an asker in.
  if (lib.hdxLink(rec) !== null) return lib.json(context, 409, { ok: false, message: `Members of ${org} are managed on HDX. If HDX has you as a member of it, enter the address you use on HDX on the sign-in page for a link.` });
  if (lib.memberOf(rec, email)) return lib.json(context, 200, { ok: true, member: true, message: "You are already a member. Enter your email on the sign-in page for a link." });
  const theirs = await lib.getJson(lib.contactRel(email));
  if (theirs && theirs.slug !== slug) {
    const other = await lib.getJson(lib.orgRel(theirs.slug));
    if (other && lib.memberOf(other, email)) {
      return lib.json(context, 409, { ok: false, message: `${email} is already a member of "${other.organisation.name}". One organisation per address in this spike; use another address for a second organisation.` });
    }
  }
  // Whether HDX has an address is said only to the person signed in with it. This route is open,
  // and typing an address proves nothing: an answer that depended on HDX would let anyone test
  // addresses against HDX's membership. A request made under a member's address by someone else
  // changes nothing for the member, because HDX decides first (lib.registryFor).
  const s = lib.sessionFrom(req);
  const viaHdx = s && String(s.email).toLowerCase() === email ? await lib.hdxOrganisationFor(email) : null;
  if (viaHdx) {
    return lib.json(context, 409, { ok: false, message: `You are already a member of "${viaHdx.rec.organisation.name}" through HDX. One organisation per address in this spike; use another address for a second organisation.` });
  }
  const asked = await lib.joinRequests(slug);
  // A request that no longer counts (lib.stillWaiting: its asker was let in since, or removed
  // after asking) is done with: it is neither counted nor kept.
  const waiting = lib.stillWaiting(rec, asked.value.waiting);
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
    return lib.json(context, 409, { ok: false, message: "Someone else asked to join at the same moment. Try again in a minute. Nothing saved." });
  }
  context.log(`a request to join ${slug} was added (${record.waiting.length} waiting)`);
  lib.json(context, 200, { ok: true, waiting: true, organisation: org, message: `Your request to join ${org} is with its members. ${next}` });
});
