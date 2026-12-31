const lib = require("../shared/lib");
const listings = require("../shared/listings");
// The layers of one of the signed-in organisation's HDX files (ADR-0062): GET ?resource=<file id>.
// Only a file in our copy of the organisation's datasets can be asked for. That is what makes
// the file theirs, and it gives the dataset's name without anything from the browser.
//   { state: "done", listing, read_at }   the listing; a file that cannot be read is done too
//   { state: "reading" }                  being read: ask again in a few seconds
//   { state: "wanted" }                   noted for the listing job's next run
//   { state: "failed" }                   the reader failed, which is ours to look at
//   { state: "cannot", why }              not a file whose layers can be listed
// This API opens no file. With LAYER_READER=app it asks the reader app and keeps what comes
// back, after checking that it is a listing, and a listing of the file that was asked for.
module.exports = lib.guarded(async function (context, req) {
  const s = lib.sessionFrom(req);
  if (!s) return lib.json(context, 401, { ok: false, message: "Sign in first." });
  const rec = await lib.registryFor(s.email);
  if (!rec) return lib.json(context, 403, { ok: false, message: "Your address is not a member of a registered organisation." });
  if (lib.hdxLink(rec) === null) return lib.json(context, 403, { ok: false, message: "Your organisation's datasets are not read from HDX. Give a link to your file instead." });
  const resource = String((req.query || {}).resource || "").toLowerCase();
  if (!/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/.test(resource)) return lib.json(context, 400, { ok: false, message: "Say which file: resource has to be a file's id on HDX." });
  const copy = await listings.datasetsOf(rec.organisation.slug);
  const found = copy ? listings.fileIn(copy, resource) : null;
  if (!found) return lib.json(context, 404, { ok: false, message: "That file is not among your organisation's datasets on HDX as we last copied them." });
  const { dataset, file } = found;
  if (!listings.canBeListed(file)) {
    const why = file.stored_by_hdx !== true ? "HDX only links to this file, which is stored elsewhere." : file.bytes !== null && file.bytes > listings.MAX_FILE_BYTES ? "The file is larger than the reader takes." : "This kind of file holds no layers to list.";
    return lib.json(context, 200, { ok: true, state: "cannot", why });
  }
  const record = await listings.recordOf(resource);
  if (listings.fresh(record, file)) return lib.json(context, 200, { ok: true, state: "done", listing: record.listing, read_at: record.at });
  const p = listings.producer();
  const stated = { bytes: file.bytes, modified: file.modified };
  const link = listings.hdxLinkTo(dataset.name, resource);
  const same = record && record.stated && record.stated.bytes === file.bytes && record.stated.modified === file.modified;
  if (p.how === "job") {
    // A note for the listing job, unless one is there for the file as it is now.
    if (same && ["wanted", "reading"].includes(record.state)) return lib.json(context, 200, { ok: true, state: record.state });
    await lib.putJson(listings.listingRel(resource), { resource, link, state: "wanted", at: new Date().toISOString(), run: null, tries: 0, stated, listing: null, reason: null });
    return lib.json(context, 200, { ok: true, state: "wanted" });
  }
  const answer = await listings.askReader(p, dataset.name, resource, (m) => context.log.error(`${m} (file ${resource})`));
  if (answer.state === "busy") return lib.json(context, 200, { ok: true, state: "reading" });
  if (answer.state === "failed") return lib.json(context, 200, { ok: true, state: "failed" });
  try {
    listings.checkListing(answer.listing);
    if (answer.listing.file.hdx_resource !== resource) throw new listings.Malformed("it is a listing of another file");
  } catch (e) {
    if (!(e instanceof listings.Malformed)) throw e;
    context.log.error(`the reader app's listing of ${resource} was not kept: ${e.message}`);
    return lib.json(context, 200, { ok: true, state: "failed" });
  }
  const at = new Date().toISOString();
  await lib.putJson(listings.listingRel(resource), { resource, link, state: "done", at, run: null, tries: 1, stated, listing: answer.listing, reason: null, by: "reader-app" });
  lib.json(context, 200, { ok: true, state: "done", listing: answer.listing, read_at: at });
});
