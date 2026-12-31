// A file's layers, for the provider site (ADR-0062). A provider picks the damage layer and the
// analysed area from a listing: every layer of one HDX file, and where in the file it sits.
//
// This API opens no file. It reads two kinds of record from the registry folder:
//   _hdx_datasets/<organisation>.json   what HDX lists for the organisation, made by the
//                                       listing job (src/gie/delivery/listing_job.py)
//   _listings/<HDX file id>.json        one file's listing, or where it stands
// and, for a file that has no listing yet, it asks for one. One setting says how:
//   LAYER_READER=job   it leaves a note ("wanted") and the listing job reads the file on its
//                      next run
//   LAYER_READER=app   it asks the reader app (reader-app/app.py), which answers in seconds,
//                      and stores what comes back. Needs READER_URL and READER_KEY.
// A missing or unknown value is an error, never "no reader".
//
// A listing is made by something that opened somebody else's file, so it is checked before it
// is kept or shown: `checkListing` holds the same rules as gie.delivery.listing.check, and both
// run the cases in tests/fixtures/listing_cases.json.
const lib = require("./lib");

const DATASETS_PREFIX = "_hdx_datasets", LISTINGS_PREFIX = "_listings";
const FILE_ID = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/;
const HDX_NAME = /^[a-z0-9][a-z0-9_-]{1,99}$/;
const KINDS = ["building_polygons", "points", "cells", "areas", "table", "raster", "other"];
const RULES = ["hdx", "file"];
const STATES = ["wanted", "reading", "done", "failed"];
const READABLE = [".csv", ".fgb", ".geojson", ".gpkg", ".json", ".parquet", ".shp", ".tif", ".tiff", ".zip"];
const MAX_NAME_CHARS = 200, MAX_LISTING_BYTES = 2 ** 20, MAX_FILE_BYTES = 500 * 1024 * 1024;
const READER_WAIT_MS = 40_000; // the reader stops itself after 60 s; a page asks again sooner

class Malformed extends Error {}

const isRecord = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const sameKeys = (v, keys) => Object.keys(v).length === keys.length && keys.every((k) => k in v);
function name(value, what) {
  if (typeof value !== "string" || value.length < 1 || value.length > MAX_NAME_CHARS) throw new Malformed(`${what} is not a name of 1 to ${MAX_NAME_CHARS} characters`);
}
// Throws Malformed unless `value` is shaped like a listing.
function checkListing(value) {
  if (!isRecord(value) || !sameKeys(value, ["version", "file", "refused", "layers"])) throw new Malformed("it is not a record of version, file, refused and layers");
  if (value.version !== 1) throw new Malformed("its version is not 1");
  const { file, refused, layers } = value;
  if (!isRecord(file)) throw new Malformed("file is not a record");
  if ("hdx_resource" in file && !(typeof file.hdx_resource === "string" && FILE_ID.test(file.hdx_resource))) throw new Malformed("file.hdx_resource is not a file's id on HDX");
  if (refused !== null && !(isRecord(refused) && sameKeys(refused, ["reason", "rule"]) && typeof refused.reason === "string" && RULES.includes(refused.rule))) {
    throw new Malformed("refused is not null or a reason with a known rule");
  }
  if (!Array.isArray(layers) || (refused && layers.length)) throw new Malformed("layers is not a list, or a refused file has layers");
  const seen = new Set();
  for (const layer of layers) {
    if (!isRecord(layer)) throw new Malformed("a layer is not a record");
    if (layer.member !== null && layer.member !== undefined) name(layer.member, "a layer's member");
    name(layer.name, "a layer's name");
    if (!Number.isInteger(layer.rows) || layer.rows < 0) throw new Malformed("a layer's rows is not a count");
    if (!KINDS.includes(layer.kind)) throw new Malformed("a layer's kind is not one the reader gives");
    if (!Array.isArray(layer.columns)) throw new Malformed("a layer's columns is not a list");
    for (const column of layer.columns) name(isRecord(column) ? column.name : null, "a column's name");
    const key = JSON.stringify([layer.member ?? null, layer.name]);
    if (seen.has(key)) throw new Malformed("two layers have the same member and name");
    seen.add(key);
  }
  if (Buffer.byteLength(JSON.stringify(value)) > MAX_LISTING_BYTES) throw new Malformed(`it is larger than ${MAX_LISTING_BYTES} bytes as JSON`);
}

function datasetsRel(slug) { return `${DATASETS_PREFIX}/${slug}.json`; }
function listingRel(resource) { return `${LISTINGS_PREFIX}/${resource}.json`; }
function hdxLinkTo(datasetName, resource) { return `https://data.humdata.org/dataset/${datasetName}/resource/${resource}`; }

// Our copy of what HDX lists for an organisation, or null when the listing job has made none
// yet. A copy that is not shaped like one throws: it is never read as "no datasets".
async function datasetsOf(slug) {
  const rel = datasetsRel(slug);
  const c = await lib.getJson(rel);
  if (c === null) return null;
  const bad = (why) => new Error(`${rel} is malformed: ${why}`);
  if (!isRecord(c) || c.organisation !== slug) throw bad(`it is not the copy for ${slug}`);
  if (typeof c.fetched_at !== "string" || !Array.isArray(c.asked_for) || !Array.isArray(c.datasets)) throw bad("it has no fetched_at, asked_for or datasets");
  for (const d of c.datasets) {
    if (!isRecord(d) || !FILE_ID.test(String(d.id)) || !HDX_NAME.test(String(d.name)) || !Array.isArray(d.events) || !Array.isArray(d.files)) throw bad("a dataset has no id, name, events or files");
    for (const f of d.files) {
      if (!isRecord(f) || !FILE_ID.test(String(f.id)) || typeof f.name !== "string") throw bad(`a file of ${d.name} has no id or name`);
      if (!(f.bytes === null || Number.isInteger(f.bytes)) || !(f.modified === null || typeof f.modified === "string")) throw bad(`a file of ${d.name} has a size or a change date that is not one`);
    }
  }
  return c;
}
// Whether the reader takes this file at all: stored by HDX, of a type it reads, not too large.
function canBeListed(file) {
  const dot = file.name.lastIndexOf(".");
  const suffix = dot < 0 ? "" : file.name.slice(dot).toLowerCase();
  return file.stored_by_hdx === true && READABLE.includes(suffix) && (file.bytes === null || file.bytes <= MAX_FILE_BYTES);
}
// The file with this id among the organisation's datasets: { dataset, file }, or null.
function fileIn(copy, resource) {
  for (const dataset of copy.datasets) {
    const file = dataset.files.find((f) => f.id === resource);
    if (file) return { dataset, file };
  }
  return null;
}
// One file's record, or null when nobody has asked for its listing. A record with no known
// state throws.
async function recordOf(resource) {
  const rel = listingRel(resource);
  const r = await lib.getJson(rel);
  if (r === null) return null;
  if (!isRecord(r) || !STATES.includes(r.state)) throw new Error(`${rel} is malformed: it has none of the states ${STATES.join(", ")}`);
  return r;
}
// A listing is of the file as HDX has it now when HDX states the size and change date it stated
// when the file was read. A record that carries neither was asked for by link, and stands.
function fresh(record, file) {
  if (!record || record.state !== "done" || !record.listing) return false;
  return !record.stated || (record.stated.bytes === file.bytes && record.stated.modified === file.modified);
}

// How a listing is made when a provider asks for one that is not there.
function producer() {
  const how = process.env.LAYER_READER;
  if (how === "job") return { how };
  if (how === "app") {
    const url = process.env.READER_URL, key = process.env.READER_KEY;
    if (!url || !/^https:\/\/[^/]+$/.test(url) || !key) throw new Error("application settings READER_URL (https://host, no path) and READER_KEY have to be set when LAYER_READER is \"app\"");
    return { how, url, key };
  }
  throw new Error(`application setting LAYER_READER is ${how === undefined ? "not set" : `"${how}"`}: it has to be "job" or "app"`);
}
// Ask the reader app for one file's listing: { state: "done", listing }, { state: "busy" } or
// { state: "failed" }. What went wrong is logged and never sent on. The listing is not checked
// here: the caller checks it before it keeps it.
async function askReader(p, datasetName, resource, log) {
  let r;
  try {
    r = await fetch(`${p.url}/layers?dataset=${encodeURIComponent(datasetName)}&resource=${resource}`,
      { headers: { "x-reader-key": p.key }, signal: AbortSignal.timeout(READER_WAIT_MS) });
  } catch (e) { log(`the reader app did not answer: ${e.name}`); return { state: "failed" }; }
  if (r.status === 429) return { state: "busy" };
  if (r.status !== 200) { log(`the reader app answered HTTP ${r.status}`); return { state: "failed" }; }
  let body;
  try { body = await r.json(); } catch { log("the reader app's answer is not JSON"); return { state: "failed" }; }
  if (!isRecord(body) || body.state !== "done") { log("the reader app's answer is not a finished listing"); return { state: "failed" }; }
  return { state: "done", listing: body.listing };
}

module.exports = { Malformed, checkListing, KINDS, READABLE, MAX_NAME_CHARS, MAX_LISTING_BYTES, MAX_FILE_BYTES,
  datasetsRel, listingRel, hdxLinkTo, datasetsOf, canBeListed, fileIn, recordOf, fresh, producer, askReader };
