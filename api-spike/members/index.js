const lib = require("../shared/lib");
// Who is waiting to join the signed-in member's organisation, and what is decided about each.
//   GET  /api/members   { waiting: [{ email, name, asked_at }] }
//   POST /api/members   { email, decision: "let_in" | "decline" }
// Only a member decides, and only for their own organisation: it comes from the registry record
// behind the signed-in address, never from the request. Letting someone in is the one place where
// an address becomes a member of an organisation that exists already (api-spike/join only asks).
const DECISIONS = ["let_in", "decline"];
const same = (a, b) => String(a).toLowerCase() === String(b).toLowerCase();
const shown = (rec) => lib.membersOf(rec).map((m) => ({ email: m.email, name: m.name, added_at: m.added_at }));
// The requests still to decide. Someone who is a member by now is not waiting.
const open = (rec, waiting) => waiting.filter((w) => !lib.memberOf(rec, w.email)).map((w) => ({ email: w.email, name: w.name, asked_at: w.asked_at }));

async function decide(context, req, s, mine) {
  const b = (req.body && typeof req.body === "object" && !Array.isArray(req.body)) ? req.body : null;
  if (!b) return lib.json(context, 400, { ok: false, message: "Body must be a JSON object." });
  const email = String(b.email || "").trim().toLowerCase(), decision = String(b.decision || "");
  if (!DECISIONS.includes(decision)) return lib.json(context, 400, { ok: false, message: `decision must be one of: ${DECISIONS.join(", ")}. Nothing changed.` });
  const slug = mine.organisation.slug, org = mine.organisation.name;
  const asked = await lib.joinRequests(slug);
  const entry = asked.value.waiting.find((w) => same(w.email, email));
  if (!entry) return lib.json(context, 404, { ok: false, message: `Nobody with that address is waiting to join ${org}. Nothing changed.` });
  // The request leaves the list whatever is decided. Only the version that was read is replaced.
  const rest = asked.value.waiting.filter((w) => !same(w.email, email));
  const close = () => lib.putJsonIf(lib.joinRel(slug), { organisation: slug, waiting: rest }, asked.etag);
  const moved = "The list of requests changed at the same moment. Reload the page and decide again.";

  if (decision === "decline") {
    if (!(await close())) return lib.json(context, 409, { ok: false, message: `${moved} Nothing changed.` });
    return lib.json(context, 200, { ok: true, waiting: open(mine, rest), message: `${entry.email} was not let in.` });
  }

  // One address, one organisation. They may have registered or joined elsewhere since asking.
  // The per-address index is read with its version, and written below only over what was read
  // here: a registration or another decision for the same address at the same moment then fails
  // instead of leaving the address a member of two organisations.
  const index = await lib.getJsonWithEtag(lib.contactRel(entry.email));
  const theirs = index && lib.SLUG.test(index.value.slug || "") && index.value.slug !== slug ? await lib.getJson(lib.orgRel(index.value.slug)) : null;
  if (theirs && lib.memberOf(theirs, entry.email)) {
    return lib.json(context, 409, { ok: false, message: `${entry.email} has become a member of "${theirs.organisation.name}" since asking, and an address belongs to one organisation. Nobody was let in. Decline the request to remove it.` });
  }
  // The organisation's record again, with its version: the write below replaces only what is read here.
  const current = await lib.getJsonWithEtag(lib.orgRel(slug));
  if (!current || !lib.memberOf(current.value, s.email)) return lib.json(context, 403, { ok: false, message: "Your address is not a member of this organisation any more. Nobody was let in." });
  const rec = current.value;
  if (lib.memberOf(rec, entry.email)) { // decided twice: only the request is left to remove
    if (!(await close())) return lib.json(context, 409, { ok: false, message: `${moved} Nothing changed.` });
    return lib.json(context, 200, { ok: true, members: shown(rec), waiting: open(rec, rest), message: `${entry.email} is a member already.` });
  }
  // The relay delivers only to an address it has a record of. It is asked before anything is
  // written: if it cannot be reached, nobody is let in.
  try { await lib.ensureSubscriber(entry.email, entry.name); }
  catch (e) {
    // Which kind of failure: the relay answered and refused (trying again will not help), it
    // answered with an error of its own, or it could not be reached at all.
    context.log.error(e);
    const why = e.message.slice(0, 120), status = (why.match(/HTTP (\d)\d\d/) || [])[1];
    const said = status === "4" ? "The mail relay refused the request" : status ? "The mail relay failed" : "The mail relay could not be reached";
    return lib.json(context, 502, { ok: false, message: `${said} (${why}), so nobody was let in. ${status === "4" ? "Trying again will not help: tell the review team." : "Try again in a minute."}` });
  }
  const now = new Date().toISOString();
  // The index first. By itself it signs nobody in: the organisation's member list is the authority.
  if (!(await lib.putJsonIf(lib.contactRel(entry.email), { email: entry.email, slug, updated_at: now }, index ? index.etag : null))) {
    return lib.json(context, 409, { ok: false, message: `Something else changed for ${entry.email} at the same moment. Reload the page and decide again. Nobody was let in.` });
  }
  rec.members = [...lib.membersOf(rec), { email: entry.email, name: entry.name, added_at: now, added_by: s.email }];
  rec.updated_at = now;
  if (!(await lib.putJsonIf(lib.orgRel(slug), rec, current.etag))) {
    return lib.json(context, 409, { ok: false, message: "The organisation's record changed at the same moment. Reload the page and decide again. Nobody was let in." });
  }
  // They are a member now. Taking the request off the list is tidying up: if that write fails, or
  // loses to someone asking at the same moment, the request stays in the record and is neither
  // shown nor counted again, because a member is not waiting. It must not turn a person who was
  // let in into an error, so a failure here is logged and the mail still goes.
  try { await close(); } catch (e) { context.log.error(e); }
  const by = (lib.memberEntry(rec, s.email) || {}).name || "A member";
  let sent = true, why = "";
  try {
    await lib.sendLink(entry.email, lib.linkFor(req, entry.email),
      `${lib.escHtml(by)} let you in to <b>${lib.escHtml(org)}</b> on the damage analysis platform. This link signs you in so you can submit.`,
      `[test] Your sign-in link for ${org} on the damage analysis platform`);
  } catch (e) {
    // They are in whether or not the mail went: said to the member, with the way to a link.
    context.log.error(e);
    sent = false; why = e.message.slice(0, 120);
  }
  context.log(`a request to join ${slug} was accepted (link ${sent ? "sent" : "not sent"})`);
  lib.json(context, 200, { ok: true, sent, members: shown(rec), waiting: open(rec, rest),
    message: sent ? `${entry.email} is now a member of ${org}. A sign-in link is on its way to them.`
      : `${entry.email} is now a member of ${org}, but the sign-in link could not be sent (${why}). They can ask for one on the sign-in page.` });
}

module.exports = lib.guarded(async function (context, req) {
  const s = lib.sessionFrom(req);
  if (!s) return lib.json(context, 401, { ok: false, message: "Sign in first." });
  const mine = await lib.registryFor(s.email);
  if (!mine) return lib.json(context, 403, { ok: false, message: "Your address is not a member of a registered organisation." });
  if (String(req.method).toUpperCase() === "GET") {
    return lib.json(context, 200, { ok: true, waiting: open(mine, (await lib.joinRequests(mine.organisation.slug)).value.waiting) });
  }
  return decide(context, req, s, mine);
});
