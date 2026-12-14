const lib = require("../shared/lib");
const contracts = require("../shared/contracts");
const { answersFrom, contractFrom, openEvents, Refused } = require("../shared/answers");
// One delivery from the short form: a link to a file on HDX and four answers.
// The record is built here from checked answers only. Nothing the browser sends is stored as
// it came, except the text of the answers themselves (`typed`), which is kept so that a
// delivery that comes back can be corrected instead of typed again.
// With { keep_as_contract: true } the same answers are also saved as the organisation's data
// contract, so that its next delivery starts from them (ADR-0054).
// Spike persistence: one JSON record per delivery in a test folder on the dev account.

// `from`, when a delivery corrects an earlier one: that delivery's path, if it is one of this
// organisation's own. Null for anything else.
async function ownDelivery(from, slug) {
  if (typeof from !== "string" || !lib.DELIVERY_REL.test(from)) return null;
  const rec = await lib.getJson(from);
  return rec && rec.organisation && rec.organisation.slug === slug ? from : null;
}

module.exports = lib.guarded(async function (context, req) {
  const s = lib.sessionFrom(req);
  if (!s) return lib.json(context, 401, { ok: false, message: "Sign in with an emailed link first." });
  // The organisation comes from the registry record behind the signed-in address, never from the body.
  const reg = await lib.registryFor(s.email);
  const org = reg ? reg.organisation : null;
  if (!org) return lib.json(context, 403, { ok: false, message: "No organisation is registered for this address. Register it first (For data providers > Register), then submit." });
  const body = (req.body && typeof req.body === "object" && !Array.isArray(req.body)) ? req.body : null;
  if (!body) return lib.json(context, 400, { ok: false, message: "Body must be a JSON object." });
  let got;
  try { got = answersFrom(body, openEvents().map((e) => e.id)); }
  catch (e) {
    if (!(e instanceof Refused)) throw e;
    return lib.json(context, 400, { ok: false, message: e.message });
  }
  const { typed, answers } = got;
  // The event id goes into the record's name. It is one of the event registry's ids by now;
  // an id that could not name a record would be a mistake in our copy of that registry.
  if (!lib.SLUG.test(answers.event)) throw new Error(`the events list holds an id that cannot name a record: ${answers.event}`);
  let corrects = null;
  if (body.from !== undefined && body.from !== null && body.from !== "") {
    corrects = await ownDelivery(body.from, org.slug);
    if (!corrects) return lib.json(context, 400, { ok: false, message: "The delivery this one corrects is not one of your organisation's deliveries. Nothing saved." });
  }
  const ts = new Date();
  // `event`, `url` and `extent_url` keep the names the pipeline's reader of this folder relies on (src/gie/submissions.py).
  const form = { version: 2, event: answers.event, url: typed.link, extent_url: answers.analysed.mode === "area_file" ? typed.area : "", answers, typed,
    ...(corrects ? { corrects } : {}) };
  const record = { received_at: ts.toISOString(), submitted_by: s.email, organisation: org, form };
  const name = `${ts.toISOString().slice(0, 10)}/${org.slug}_${answers.event}_${ts.toISOString().replace(/[:.]/g, "-")}.json`;
  let saved_to;
  try { saved_to = await lib.putJson(name, record); }
  catch (e) { context.log.error(e); return lib.json(context, 502, { ok: false, message: `Could not write the record to blob storage (${e.message.slice(0, 120)}). Nothing saved.` }); }
  // "Keep these answers as our data contract": a tick on the form, and only a tick. The delivery
  // is saved by now and stays saved whatever happens here. A failure is not thrown: an error
  // would make the provider submit the delivery a second time. What happened is said in the
  // answer, in words written for the provider. What was raised goes to the log and not to them.
  // `contract_seen` is the version of the contract the form was showing (0 for none): with it,
  // the answers are not saved over a change a colleague made while the form was open.
  let contract;
  if (body.keep_as_contract === true) {
    const seen = Number.isInteger(body.contract_seen) && body.contract_seen >= 0 ? { seen: body.contract_seen } : {};
    try {
      const done = await contracts.save(org.slug, contractFrom(body), s.email, { as: "member", ...seen });
      contract = done.saved ? { saved: true }
        : { saved: false, message: done.why === "changed" ? "A colleague changed it while this form was open. Look at it on your organisation page."
          : "Someone else saved it at the same moment. Look at it on your organisation page." };
    } catch (e) {
      context.log.error(e);
      contract = { saved: false, message: e instanceof contracts.Unreadable ? "Its record cannot be read, and only the review team can repair it. Tell them."
        : "It could not be written just now. Set it from your organisation page." };
    }
  }
  lib.json(context, 200, { ok: true, saved_to, received_at: record.received_at, submitted_by: s.email, organisation: org.slug, ...(contract ? { contract } : {}) });
});
