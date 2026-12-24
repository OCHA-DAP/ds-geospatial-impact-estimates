const lib = require("../shared/lib");
// Who is waiting to join the signed-in member's organisation, and what is decided about each; and
// removing a member (ADR-0056).
//   GET  /api/members          { waiting: [{ email, name, asked_at }] }
//   GET  /api/members?all=1    a reviewer: every organisation with its members
//   POST /api/members          { email, decision: "let_in" | "decline" | "remove" }
//                              a reviewer removes in any organisation with { organisation: <key> }
// A member decides only for their own organisation: it comes from the registry record behind the
// signed-in address, never from the request. Letting someone in is the one place where an address
// becomes a member of an organisation that exists already (api-spike/join only asks).
const DECISIONS = ["let_in", "decline", "remove"];
const same = (a, b) => String(a).toLowerCase() === String(b).toLowerCase();
const shown = (rec) => lib.membersOf(rec).map((m) => ({ email: m.email, name: m.name, added_at: m.added_at }));
// The requests still to decide (lib.stillWaiting).
const open = (rec, waiting) => lib.stillWaiting(rec, waiting).map((w) => ({ email: w.email, name: w.name, asked_at: w.asked_at }));

async function decide(context, req, s, mine) {
  const b = (req.body && typeof req.body === "object" && !Array.isArray(req.body)) ? req.body : null;
  if (!b) return lib.json(context, 400, { ok: false, message: "Body must be a JSON object." });
  // A decision is one of the words, as a string: anything else is refused, never turned into one.
  const email = String(b.email || "").trim().toLowerCase(), decision = typeof b.decision === "string" ? b.decision : "";
  if (!DECISIONS.includes(decision)) return lib.json(context, 400, { ok: false, message: `decision must be one of: ${DECISIONS.join(", ")}. Nothing changed.` });
  const slug = mine.organisation.slug, org = mine.organisation.name;
  const asked = await lib.joinRequests(slug);
  const entry = lib.stillWaiting(mine, asked.value.waiting).find((w) => same(w.email, email));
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

// Removing a member (ADR-0056). A member removes any member of their own organisation, themselves
// included, but not the last one: nobody would be left to let people in. A reviewer removes anyone,
// the last member too, naming the organisation: a reviewer who names none is a member like any
// other. The member's entry moves to `removed`, with who removed them and when, and keeps who
// added them. Nobody is mailed.
async function remove(context, s, b) {
  const email = String(b.email || "").trim().toLowerCase(), named = b.organisation;
  const naming = !(named === undefined || named === null || named === "");
  const mine = await lib.registryFor(s.email);
  const own = !naming || (mine !== null && named === mine.organisation.slug);
  let slug;
  if (own) {
    if (!mine) return lib.json(context, 403, { ok: false, message: "Your address is not a member of a registered organisation. Nobody was removed." });
    slug = mine.organisation.slug;
  } else {
    if (!(await lib.isReviewer(s.email))) return lib.json(context, 403, { ok: false, message: "A member removes members of their own organisation. Only a reviewer removes them in another. Nobody was removed." });
    if (typeof named !== "string" || !lib.SLUG.test(named)) return lib.json(context, 400, { ok: false, message: "organisation must be an organisation's key. Nobody was removed." });
    slug = named;
  }
  // The organisation's record with its version: the write below replaces only what is read here.
  const current = await lib.getJsonWithEtag(lib.orgRel(slug));
  if (!current || !current.value.organisation) return lib.json(context, 404, { ok: false, message: "No such organisation. Nobody was removed." });
  const rec = current.value, org = rec.organisation.name, removed = lib.removedOf(rec);
  // A listed organisation's members come from HDX (ADR-0061): a person is removed there.
  if (lib.hdxLink(rec) !== null) return lib.json(context, 409, { ok: false, message: `Members of ${org} are managed on HDX: a person is removed from the organisation there. Nobody was removed.` });
  if (own && !lib.memberOf(rec, s.email)) return lib.json(context, 403, { ok: false, message: "Your address is not a member of this organisation any more. Nobody was removed." });
  const entry = lib.memberEntry(rec, email);
  if (!entry) return lib.json(context, 404, { ok: false, message: `${email || "That address"} is not a member of ${org}. Nobody was removed.` });
  const left = lib.membersOf(rec).filter((m) => !same(m.email, email));
  if (!left.length && !(naming && await lib.isReviewer(s.email))) {
    return lib.json(context, 409, { ok: false, message: `${entry.email} is the last member of ${org}, and a member cannot remove the last member: nobody would be left to let people in. The review team can. Nobody was removed.` });
  }
  const now = new Date().toISOString();
  rec.members = left;
  rec.removed = [...removed, { ...entry, removed_at: now, removed_by: s.email }];
  rec.updated_at = now;
  if (!(await lib.putJsonIf(lib.orgRel(slug), rec, current.etag))) {
    return lib.json(context, 409, { ok: false, message: "The organisation's record changed at the same moment. Reload the page and try again. Nobody was removed." });
  }
  // Their access has ended: every route finds a person's organisation through its list of members.
  // Their per-address index entry is left as it is. Every reader of the index checks that list
  // too, so the entry grants and blocks nothing, and the address can join or register elsewhere.
  // Writing it here could undo a let-in made at the same moment.
  const self = same(entry.email, s.email);
  context.log(`a member of ${slug} was removed`);
  return lib.json(context, 200, { ok: true, left: self, members: shown(rec),
    message: self ? `You left ${org}.` : `${entry.email} is no longer a member of ${org}.` });
}

// A reviewer's list: every organisation with its members, for the review page.
async function everyOrganisation(context, s) {
  if (!(await lib.isReviewer(s.email))) return lib.json(context, 403, { ok: false, message: "This address is not a reviewer. Only a reviewer sees every organisation's members." });
  const prefix = `${lib.BLOB_REL.replace(/^projects\//, "")}/`;
  const names = (await lib.listBlobs()).map((blob) => blob.name.replace(prefix, ""));
  const organisations = [];
  for (const n of names.filter((x) => x.startsWith(`${lib.ORG_PREFIX}/`) && x.endsWith(".json"))) {
    const rec = await lib.getJson(n);
    if (!rec || !rec.organisation) throw new Error(`${n} is not an organisation record`);
    organisations.push({ slug: rec.organisation.slug, name: rec.organisation.name, members: shown(rec) });
  }
  organisations.sort((a, b) => a.slug.localeCompare(b.slug));
  return lib.json(context, 200, { ok: true, organisations });
}

module.exports = lib.guarded(async function (context, req) {
  const s = lib.sessionFrom(req);
  if (!s) return lib.json(context, 401, { ok: false, message: "Sign in first." });
  const get = String(req.method).toUpperCase() === "GET";
  if (get && req.query && req.query.all) return everyOrganisation(context, s);
  const body = (req.body && typeof req.body === "object" && !Array.isArray(req.body)) ? req.body : null;
  if (!get && body && body.decision === "remove") return remove(context, s, body); // a reviewer may name another organisation
  const mine = await lib.registryFor(s.email);
  if (!mine) return lib.json(context, 403, { ok: false, message: "Your address is not a member of a registered organisation." });
  // A listed organisation's members come from HDX (ADR-0061): nobody waits to join it here, and
  // nobody is let in here.
  const managed = lib.hdxLink(mine) !== null;
  if (String(req.method).toUpperCase() === "GET") {
    if (managed) return lib.json(context, 200, { ok: true, waiting: [], managed: "hdx" });
    return lib.json(context, 200, { ok: true, waiting: open(mine, (await lib.joinRequests(mine.organisation.slug)).value.waiting) });
  }
  if (managed) return lib.json(context, 409, { ok: false, message: `Members of ${mine.organisation.name} are managed on HDX. Nothing changed.` });
  return decide(context, req, s, mine);
});
