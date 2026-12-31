const lib = require("../shared/lib");
// Organisation sign-up. Unauthenticated by design: this is how a provider gets into the registry.
// It (1) validates the organisation fields, (2) makes sure Listmonk has a subscriber record for the
// contact so the relay can deliver (no list membership), (3) writes the organisation record and the
// per-address index to the registry on blob, (4) emails the contact the sign-in link.
// So registering and first sign-in are one step, and the emailed link proves the address.
// Spike shortcut: no staff approval. Anyone who registers can submit. The real build gates on review.
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const slugOf = (name) => name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 64);

function validate(b) {
  const errs = [];
  const org_name = String(b.org_name || "").trim();
  const contact = String(b.contact || "").trim().toLowerCase();
  const contact_name = String(b.contact_name || "").trim();
  const org_type = String(b.org_type || "");
  const licence = String(b.licence || "");
  const licence_url = String(b.licence_url || "").trim();
  const pub = String(b.public || "");
  if (org_name.length < 2 || org_name.length > 120) errs.push("organisation name must be 2 to 120 characters");
  const slug = slugOf(org_name);
  if (!lib.SLUG.test(slug)) errs.push("organisation name must contain at least one letter or digit");
  if (!EMAIL.test(contact)) errs.push("contact email does not look like an email address");
  if (contact_name.length < 1 || contact_name.length > 120) errs.push("contact name is required");
  if (!lib.ORG_TYPES.includes(org_type)) errs.push(`organisation type must be one of ${lib.ORG_TYPES.join(", ")}`);
  if (!lib.LICENCES.includes(licence)) errs.push(`licence must be one of ${lib.LICENCES.join(", ")}`);
  if (licence === "terms" && !/^https:\/\/\S+$/.test(licence_url)) errs.push("a link to the terms (https) is required for 'provider terms'");
  if (!["yes", "no"].includes(pub)) errs.push("'may be shown publicly' must be yes or no");
  const org = { slug, name: org_name, type: org_type, licence, licence_url: licence === "terms" ? licence_url : "",
    public: licence === "restricted" ? "no" : pub };
  return { errs, org, contact, contact_name };
}

module.exports = lib.guarded(async function (context, req) {
  const body = (req.body && typeof req.body === "object" && !Array.isArray(req.body)) ? req.body : null;
  if (!body) return lib.json(context, 400, { ok: false, message: "Body must be a JSON object." });
  const { errs, org, contact, contact_name } = validate(body);
  if (errs.length) return lib.json(context, 400, { ok: false, message: "Cannot register: " + errs.join("; ") + ".", errors: errs });

  // Ownership rules. This route is open to anyone, and a typed address proves nothing: only a
  // session does. So it must not be a way to act on an organisation that exists, or on a person
  // who belongs to one.
  // 1. An address belongs to one organisation. One that is a member of another is refused,
  //    whoever types it: otherwise anyone could move a member into an organisation of their own
  //    making, and that member would no longer reach their own.
  //    The per-address index is read with its version, and written below only over what was
  //    read here, so that two changes for one address at the same moment cannot both go through.
  const index = await lib.getJsonWithEtag(lib.contactRel(contact));
  const mine = index ? index.value : null;
  if (mine && mine.slug !== org.slug) {
    const theirs = await lib.getJson(lib.orgRel(mine.slug));
    if (theirs && lib.memberOf(theirs, contact)) {
      return lib.json(context, 409, { ok: false, message: `${contact} is already a member of "${theirs.organisation.name}". Sign in and edit that registration, or use another address for a second organisation.` });
    }
  }
  // 2. An organisation that exists is edited only by one of its members, signed in. Read with its
  //    version: the write below replaces only what was read (api-spike/members writes it too).
  const current = await lib.getJsonWithEtag(lib.orgRel(org.slug));
  const existing = current ? current.value : null;
  //    A listed organisation's record is kept by the review team. This route rebuilds a record
  //    from the form, which would drop its link to HDX and leave its members with no way in.
  if (existing && lib.hdxLink(existing) !== null) {
    return lib.json(context, 409, { ok: false, message: `"${existing.organisation.name}" takes its members from HDX, and its details are kept by the review team. Write to the team to change them. Nothing saved.` });
  }
  const session = lib.sessionFrom(req);
  const sessionRec = session ? await lib.registryFor(session.email) : null;
  const isMember = existing && sessionRec && sessionRec.organisation.slug === org.slug;
  if (existing && !isMember) {
    // Someone else's organisation, or a member who is not signed in. Offer the way in instead of a dead end.
    return lib.json(context, 409, { ok: false, joinable: true, slug: org.slug, organisation: existing.organisation.name,
      message: `"${existing.organisation.name}" is already registered. Choose it in the list above and ask to join it. If you are one of its members, sign in to edit it.` });
  }
  //    A person HDX has in a listed organisation (ADR-0061) is told so when they register
  //    another under the address they are signed in with. Nobody else is: what this open route
  //    answers about a typed address must not depend on whether HDX has it, or anyone could test
  //    addresses against HDX's membership. A registration made under a member's address by
  //    someone else moves nobody, because HDX decides first (lib.registryFor).
  if (sessionRec && lib.hdxLink(sessionRec) !== null && sessionRec.organisation.slug !== org.slug && contact === session.email.toLowerCase()) {
    return lib.json(context, 409, { ok: false, message: `You are already a member of "${sessionRec.organisation.name}" through HDX. Use another address for a second organisation. Nothing saved.` });
  }
  // 3. ... and under the address they signed in with. A colleague becomes a member by asking
  //    (api-spike/join) and being let in (api-spike/members), never by being typed here.
  if (existing && contact !== session.email.toLowerCase()) {
    return lib.json(context, 400, { ok: false, message: `You are signed in as ${session.email}. An organisation is edited under the address you signed in with. A colleague joins by asking on the registration page.` });
  }
  if (lib.throttled(`signup:${contact}`) || lib.throttled(`signup-ip:${lib.clientIp(req)}`)) {
    return lib.json(context, 429, { ok: false, message: "One registration per minute. Try again shortly." });
  }

  const now = new Date().toISOString();
  const how = await lib.ensureSubscriber(contact, contact_name);
  // Members: on create, the registrant; on update, the list as it is, with this member's name refreshed.
  const members = existing ? lib.membersOf(existing).map((m) => (String(m.email).toLowerCase() === contact ? { ...m, name: contact_name } : m)) : [{ email: contact, name: contact_name, added_at: now, added_by: "registration" }];
  // Who was removed, and by whom, is kept as it is (ADR-0056).
  const record = { organisation: org, contact: existing ? existing.contact : contact, contact_name: existing ? existing.contact_name : contact_name, members,
    ...(existing && existing.removed !== undefined ? { removed: existing.removed } : {}),
    registered_at: existing ? existing.registered_at : now, updated_at: now };
  // The per-address index first. Alone it signs nobody in, so a failure after it leaves nothing
  // half done. The other order could leave an organisation whose first member has no index
  // entry: nobody could sign in to it, edit it or register it again.
  if (!(await lib.putJsonIf(lib.contactRel(contact), { email: contact, slug: org.slug, updated_at: now }, index ? index.etag : null))) {
    return lib.json(context, 409, { ok: false, message: `Something else changed for ${contact} at the same moment. Try again in a minute. Nothing saved.` });
  }
  // An edit replaces the version that was read; a registration creates and never overwrites.
  let written;
  try { written = await lib.putJsonIf(lib.orgRel(org.slug), record, current ? current.etag : null); }
  catch (e) {
    // The record could not be written at all. The index entry is put back as it was, or marked as
    // pointing nowhere (the folder's key cannot delete), so that it does not name an organisation
    // that was never written. If that fails too it is logged, and the first failure is the one said.
    try { await lib.putJson(lib.contactRel(contact), mine || { email: contact, slug: "", updated_at: now }); }
    catch (again) { context.log.error(again); }
    throw e;
  }
  if (!written) {
    return lib.json(context, 409, { ok: false, message: `The record of ${org.name} changed at the same moment. Reload the page and try again. Nothing saved.` });
  }
  const saved_to = `${lib.BLOB_REL}/${lib.orgRel(org.slug)}`;
  const link = lib.linkFor(req, contact);
  await lib.sendLink(contact, link, `<b>${org.name.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]))}</b> is ${existing ? "updated" : "registered"} on the damage analysis platform. This link signs you in so you can submit.`);
  // No address is written to the log: a typed address may be a member's on HDX (ADR-0061).
  context.log(`signup for ${org.slug} (subscriber ${how})`);
  lib.json(context, 200, { ok: true, message: `${existing ? "Updated" : "Registered"} ${org.name}. A sign-in link is on its way to ${contact}; open it to submit.`,
    organisation: org, subscriber: how, saved_to });
});
