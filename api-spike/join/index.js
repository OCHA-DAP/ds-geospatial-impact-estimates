const lib = require("../shared/lib");
// Join an existing organisation. Self-service: the person picks their organisation from the
// list, is written to its member list and the per-address index, and gets the sign-in link at
// once. Spike shortcut: no approval by the organisation or by staff; the real build gates joins.
// "One address, one organisation": an address already a member elsewhere is refused.
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
module.exports = lib.guarded(async function (context, req) {
  const b = (req.body && typeof req.body === "object") ? req.body : {};
  const email = String(b.email || "").trim().toLowerCase(), name = String(b.name || "").trim(), slug = String(b.slug || "");
  if (!EMAIL.test(email)) return lib.json(context, 400, { ok: false, message: "That does not look like an email address." });
  if (name.length < 1 || name.length > 120) return lib.json(context, 400, { ok: false, message: "Your name is required." });
  if (!lib.SLUG.test(slug)) return lib.json(context, 400, { ok: false, message: "Unknown organisation." });
  const rec = await lib.getJson(lib.orgRel(slug));
  if (!rec) return lib.json(context, 404, { ok: false, message: "Unknown organisation." });
  if (lib.memberOf(rec, email)) return lib.json(context, 200, { ok: true, message: "You are already a member. Enter your email on the sign-in page for a link." });
  const theirs = await lib.getJson(lib.contactRel(email));
  if (theirs && theirs.slug !== slug) {
    const other = await lib.getJson(lib.orgRel(theirs.slug));
    if (other && lib.memberOf(other, email)) {
      return lib.json(context, 409, { ok: false, message: `${email} is already a member of "${other.organisation.name}". One organisation per address in this spike; use another address for a second organisation.` });
    }
  }
  if (lib.throttled(`join:${email}`) || lib.throttled(`join-ip:${lib.clientIp(req)}`)) {
    return lib.json(context, 429, { ok: false, message: "One join per minute. Try again shortly." });
  }
  const now = new Date().toISOString();
  const how = await lib.ensureSubscriber(email, name);
  rec.members = lib.membersOf(rec); // normalise a pre-members record before any write
  rec.members.push({ email, name, added_at: now, added_by: "self" });
  rec.updated_at = now;
  await lib.putJson(lib.orgRel(slug), rec);
  await lib.putJson(lib.contactRel(email), { email, slug, updated_at: now });
  await lib.sendLink(email, lib.linkFor(req, email), `You joined <b>${lib.escHtml(rec.organisation.name)}</b> on the damage analysis platform. This link signs you in so you can submit.`,
    `[test] Your sign-in link for ${rec.organisation.name} on the damage analysis platform`);
  context.log(`joined ${email} to ${slug} (subscriber ${how})`);
  lib.json(context, 200, { ok: true, message: `You are now a member of ${rec.organisation.name}. A sign-in link is on its way to ${email}; open it to submit.`, organisation: rec.organisation, subscriber: how });
});
