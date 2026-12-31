const lib = require("../shared/lib");
// Email-first sign-in. Unlike the earlier neutral reply, this says whether the address is in the
// registry, because the page branches on it: known address → link sent; unknown → registration.
// That lets anyone test whether an address is registered (one probe per address per minute per
// instance). Accepted for the spike at the user's request; see the local security note.
module.exports = lib.guarded(async function (context, req) {
  const email = String((req.body && req.body.email) || "").trim().toLowerCase();
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
    return lib.json(context, 400, { ok: false, message: "That does not look like an email address." });
  }
  let rec;
  try { rec = await lib.registryFor(email); }
  catch (e) {
    context.log.error(e);
    // HDX has the address in two listed organisations. Whoever typed it is not told which;
    // the log is, so that the review team can put it right.
    if (e.code === "hdx_several") context.log.error(`the listed organisations that hold the address: ${e.organisations.join(", ")}`);
    if (e.code === "hdx_several") return lib.json(context, 409, { ok: false, message: "This address belongs to more than one provider organisation on HDX, and the platform takes one organisation for an address. Write to the review team." });
    return lib.json(context, 502, { ok: false, message: `The registry could not be read (${e.message.slice(0, 120)}). Try again in a minute.` });
  }
  // No address is written to the log: a typed address may be a member's on HDX (ADR-0061).
  if (!rec) {
    context.log("an address that is not registered was sent to registration");
    return lib.json(context, 200, { ok: true, registered: false, message: "That address is not registered yet. Register your organisation first; the sign-in link follows." });
  }
  if (lib.throttled(`link:${email}`)) {
    return lib.json(context, 200, { ok: true, registered: true, sent: false, message: `A link went to ${email} less than a minute ago. Check your inbox and junk folder, or try again shortly.` });
  }
  try {
    // A member through HDX has never registered here, so the mail relay may not know the
    // address yet, and it delivers only to an address it has a record of.
    if (lib.hdxLink(rec) !== null) await lib.ensureSubscriber(email, `Member of ${rec.organisation.name}`);
    // One address in, one link out, to that address only.
    await lib.sendLink(email, lib.linkFor(req, email));
    context.log(`a sign-in link was sent for ${rec.organisation.slug}`);
  } catch (e) {
    context.log.error(e);
    return lib.json(context, 502, { ok: false, message: `The sign-in link could not be sent (${e.message.slice(0, 120)}). Try again in a minute.` });
  }
  lib.json(context, 200, { ok: true, registered: true, sent: true, organisation: rec.organisation.name,
    message: `A sign-in link is on its way to ${email} for ${rec.organisation.name}. Open it to continue; it works for 15 minutes.` });
});
