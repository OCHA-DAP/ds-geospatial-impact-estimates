const lib = require("../shared/lib");
const listings = require("../shared/listings");
const { openEvents } = require("../shared/answers");
// The signed-in organisation's datasets on HDX, for the events that take deliveries: what a
// provider chooses the files of a delivery from (ADR-0062). Read from our copy of what HDX
// lists, which the listing job makes. This API asks HDX nothing and opens no file.
//   { linked: false }                 the organisation's members are not from HDX: it gives a link
//   { linked: true, copied: false }   no copy has been made yet
//   { linked: true, copied: true, datasets: [...], elsewhere: n, ... }
// `datasets` are the ones that fit an open event by country and time; `elsewhere` counts the
// rest of the copy. Each file says whether its layers can be listed at all.
module.exports = lib.guarded(async function (context, req) {
  const s = lib.sessionFrom(req);
  if (!s) return lib.json(context, 401, { ok: false, message: "Sign in first." });
  const rec = await lib.registryFor(s.email);
  if (!rec) return lib.json(context, 403, { ok: false, message: "Your address is not a member of a registered organisation." });
  const hdx = lib.hdxLink(rec);
  if (hdx === null) return lib.json(context, 200, { ok: true, linked: false });
  const copy = await listings.datasetsOf(rec.organisation.slug);
  if (copy === null) return lib.json(context, 200, { ok: true, linked: true, copied: false, hdx_organisation: hdx });
  const names = new Map(openEvents().map((e) => [e.id, e.name]));
  const fitting = copy.datasets.filter((d) => d.events.length);
  const datasets = fitting.map((d) => ({ id: d.id, name: d.name, title: d.title, period: d.period, countries: d.countries,
    events: d.events.map((id) => ({ id, name: names.get(id) || id })),
    files: d.files.map((f) => ({ id: f.id, name: f.name, format: f.format, bytes: f.bytes, modified: f.modified,
      link: listings.hdxLinkTo(d.name, f.id), can_be_listed: listings.canBeListed(f) })) }));
  lib.json(context, 200, { ok: true, linked: true, copied: true, hdx_organisation: hdx, fetched_at: copy.fetched_at,
    asked_for: copy.asked_for.map((e) => ({ id: e.id, name: names.get(e.id) || e.id })), datasets, elsewhere: copy.datasets.length - fitting.length });
});
