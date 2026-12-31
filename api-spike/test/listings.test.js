// The layers of a provider's HDX files, on the provider site (ADR-0062). The site opens no file
// and asks HDX nothing: it reads our copy of what HDX lists for an organisation and each file's
// listing from the registry folder, and for a file with no listing it asks the reader app, or
// leaves a note for the listing job. A listing was made by something that opened somebody
// else's file, so it is checked before it is kept or shown.
// Every organisation, person, file and address here is made up. No request leaves this process.
// Run: node --test api-spike/test/listings.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("crypto");
const fs = require("fs");
const path = require("path");
const { seed, put, read, names, call, organisation } = require("./_registry");
const listings = require("../shared/listings");
const hdxData = require("../hdx-data/index");
const layers = require("../layers/index");

const CASES = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "tests", "fixtures", "listing_cases.json"), "utf8"));
const md5 = (e) => crypto.createHash("md5").update(e).digest("hex");
const ANALYST = "analyst@example.org", OUTSIDER = "member@other-org.example";
const DID = "9a8b7c6d-0000-4000-8000-00000000000a";
const rid = (n) => `${String(n).padStart(8, "0")}-0000-4000-8000-000000000000`;
const file = (n, name, more = {}) => ({ id: rid(n), name, format: name.split(".").pop().toUpperCase(), bytes: 100, modified: "2026-12-01T00:00:00", stored_by_hdx: true, ...more });
const dataset = (files, more = {}) => ({ id: DID, name: "some-dataset", title: "Some title", period: "[2026-06-24T00:00:00 TO 2026-06-27T23:59:59]",
  countries: ["Venezuela"], country_codes: ["ven"], events: ["20260624-ve-earthquake-rehearsal"], files, ...more });
const copyOf = (datasets) => ({ organisation: "sample_lab", hdx_organisation: "sample-lab", fetched_at: "2026-12-31T10:00:00+00:00",
  asked_for: [{ id: "20260624-ve-earthquake-rehearsal", countries: ["ven"], onset: "2026-06-24" }], datasets });
const listingOf = (n, more = {}) => ({ ...structuredClone(CASES.valid[0].listing), file: { hdx_dataset: DID, hdx_resource: rid(n), name: "buildings.gpkg", bytes: 100 }, ...more });
// Sample Lab is one of our provider organisations and HDX says the analyst belongs to it.
const lab = (datasets) => ({
  "_hdx_organisations.json": { organisations: ["sample_lab"] },
  "_organisations/sample_lab.json": { organisation: { slug: "sample_lab", name: "Sample Lab", type: "private sector" }, hdx: { organisation: "sample-lab" }, members: [] },
  "_hdx_members/sample_lab.json": { organisation: "sample_lab", hdx_organisation: "sample-lab", source: "fixture", fetched_at: "2026-12-23T10:00:00Z", fingerprints: [md5(ANALYST)] },
  ...(datasets ? { "_hdx_datasets/sample_lab.json": copyOf(datasets) } : {}),
  ...organisation("other_org", "Other Org", OUTSIDER),
});

// The reader app, stood in for. The registry stays behind the fetch that ./_registry installed.
const registryFetch = global.fetch;
let reader = { asked: [], answer: null };
global.fetch = async (url, opts = {}) => {
  const u = new URL(url);
  if (u.host !== "reader.test") return registryFetch(url, opts);
  reader.asked.push({ path: u.pathname, dataset: u.searchParams.get("dataset"), resource: u.searchParams.get("resource"), key: (opts.headers || {})["x-reader-key"] });
  if (reader.answer instanceof Error) throw reader.answer;
  const { status, body } = reader.answer;
  return { status, ok: status === 200, json: async () => { if (body === undefined) throw new Error("not JSON"); return body; } };
};
function settings(how = "app") {
  for (const k of ["LAYER_READER", "READER_URL", "READER_KEY"]) delete process.env[k];
  if (how) process.env.LAYER_READER = how;
  if (how === "app") { process.env.READER_URL = "https://reader.test"; process.env.READER_KEY = "a-made-up-key-for-tests"; }
  reader = { asked: [], answer: { status: 200, body: { state: "done", listing: listingOf(1) } } };
}
const ask = (n, as = ANALYST) => call(layers, { as, query: { resource: rid(n) } });
const record = (n) => read(`_listings/${rid(n)}.json`);

test("the site's check of a listing agrees with the listing job's on every shared case", () => {
  for (const c of CASES.valid) assert.doesNotThrow(() => listings.checkListing(c.listing), c.why);
  for (const c of CASES.invalid) assert.throws(() => listings.checkListing(c.listing), listings.Malformed, c.why);
  assert.deepEqual(listings.KINDS, CASES.kinds);
  assert.deepEqual(listings.READABLE, CASES.readable_suffixes);
  assert.equal(listings.MAX_NAME_CHARS, CASES.max_name_chars);
  assert.equal(listings.MAX_LISTING_BYTES, CASES.max_listing_bytes);
  assert.equal(listings.MAX_FILE_BYTES, CASES.max_file_bytes);
  const big = listingOf(1);
  big.layers[0].columns = Array.from({ length: 6000 }, (_, i) => ({ name: `c${i}`.padEnd(190, "x") }));
  assert.throws(() => listings.checkListing(big), /larger than/);
});

test("an organisation sees its own datasets for the open events, and each file says whether it can be listed", async () => {
  seed(lab([dataset([file(1, "buildings.gpkg"), file(2, "mask.geojson"), file(3, "overview.jpg"), file(4, "elsewhere.gpkg", { stored_by_hdx: false })]),
    dataset([file(5, "old.gpkg")], { id: DID.replace("a", "b"), name: "another-year", events: [] })]));
  const r = await call(hdxData, { as: ANALYST });
  assert.equal(r.status, 200);
  assert.equal(r.body.linked, true); assert.equal(r.body.copied, true);
  assert.deepEqual(r.body.datasets.map((d) => d.name), ["some-dataset"]);
  assert.equal(r.body.elsewhere, 1); // in the copy, and fitting no open event
  assert.deepEqual(r.body.datasets[0].files.map((f) => [f.name, f.can_be_listed]), [["buildings.gpkg", true], ["mask.geojson", true], ["overview.jpg", false], ["elsewhere.gpkg", false]]);
  assert.equal(r.body.datasets[0].files[0].link, `https://data.humdata.org/dataset/some-dataset/resource/${rid(1)}`);
  assert.equal(r.body.datasets[0].events[0].id, "20260624-ve-earthquake-rehearsal");
});

test("no copy yet, and an organisation that is not from HDX, are said as what they are", async () => {
  seed(lab(null));
  assert.deepEqual((await call(hdxData, { as: ANALYST })).body, { ok: true, linked: true, copied: false, hdx_organisation: "sample-lab" });
  assert.deepEqual((await call(hdxData, { as: OUTSIDER })).body, { ok: true, linked: false });
  assert.equal((await call(hdxData, {})).status, 401);
  // a copy that is not shaped like one is an error, never "no datasets"
  put("_hdx_datasets/sample_lab.json", { organisation: "sample_lab", datasets: "none" });
  assert.equal((await call(hdxData, { as: ANALYST })).status, 500);
});

test("a listing that is there, of the file as HDX has it now, is returned and nobody is asked", async () => {
  settings();
  seed({ ...lab([dataset([file(1, "buildings.gpkg")])]),
    [`_listings/${rid(1)}.json`]: { resource: rid(1), state: "done", at: "2026-12-31T10:05:00+00:00", stated: { bytes: 100, modified: "2026-12-01T00:00:00" }, listing: listingOf(1) } });
  const r = await ask(1);
  assert.equal(r.body.state, "done"); assert.equal(r.body.read_at, "2026-12-31T10:05:00+00:00");
  assert.equal(r.body.listing.layers[0].name, "buildings");
  assert.deepEqual(reader.asked, []);
});

test("a file with no listing is read by the reader app, and what comes back is kept", async () => {
  settings();
  seed(lab([dataset([file(1, "buildings.gpkg")])]));
  const r = await ask(1);
  assert.equal(r.status, 200); assert.equal(r.body.state, "done");
  assert.equal(r.body.listing.file.hdx_resource, rid(1));
  // the dataset's name comes from our copy, never from the browser, and the app's key goes with it
  assert.deepEqual(reader.asked, [{ path: "/layers", dataset: "some-dataset", resource: rid(1), key: "a-made-up-key-for-tests" }]);
  const kept = record(1);
  assert.equal(kept.state, "done"); assert.equal(kept.by, "reader-app");
  assert.deepEqual(kept.stated, { bytes: 100, modified: "2026-12-01T00:00:00" });
  assert.equal(kept.link, `https://data.humdata.org/dataset/some-dataset/resource/${rid(1)}`);
  await ask(1);
  assert.equal(reader.asked.length, 1); // the second time it is there
});

test("a file that changed on HDX since it was listed is read again", async () => {
  settings();
  seed({ ...lab([dataset([file(1, "buildings.gpkg", { bytes: 250, modified: "2026-12-30T00:00:00" })])]),
    [`_listings/${rid(1)}.json`]: { resource: rid(1), state: "done", at: "x", stated: { bytes: 100, modified: "2026-12-01T00:00:00" }, listing: listingOf(1) } });
  assert.equal((await ask(1)).body.state, "done");
  assert.equal(reader.asked.length, 1);
  assert.deepEqual(record(1).stated, { bytes: 250, modified: "2026-12-30T00:00:00" });
});

test("only a file among the organisation's own datasets can be asked for", async () => {
  settings();
  seed(lab([dataset([file(1, "buildings.gpkg")])]));
  assert.equal((await ask(9)).status, 404); // not in the copy: another organisation's, or nobody's
  assert.equal((await ask(1, OUTSIDER)).status, 403); // an organisation that is not from HDX
  assert.equal((await call(layers, { query: { resource: rid(1) } })).status, 401);
  assert.equal((await call(layers, { as: ANALYST, query: { resource: "../_organisations/sample_lab" } })).status, 400);
  assert.deepEqual(reader.asked, []);
});

test("a reader that is busy says so, and one that fails leaves nothing behind", async () => {
  settings();
  seed(lab([dataset([file(1, "buildings.gpkg")])]));
  reader.answer = { status: 429, body: { state: "busy" } };
  assert.equal((await ask(1)).body.state, "reading");
  for (const answer of [{ status: 502, body: { state: "failed" } }, { status: 504, body: { state: "timeout" } }, { status: 200 }, { status: 200, body: { state: "odd" } }, new Error("no route to the reader")]) {
    reader.answer = answer;
    const r = await ask(1);
    assert.equal(r.status, 200); assert.deepEqual(r.body, { ok: true, state: "failed" });
  }
  assert.equal(record(1), null);
});

test("what the reader sends back is kept only if it is a listing, and of the file asked for", async () => {
  settings();
  seed(lab([dataset([file(1, "buildings.gpkg")])]));
  for (const listing of [listingOf(7), { version: 1 }, CASES.invalid.find((c) => c.why === "a layer name too long").listing, null]) {
    reader.answer = { status: 200, body: { state: "done", listing } };
    assert.deepEqual((await ask(1)).body, { ok: true, state: "failed" });
  }
  assert.equal(record(1), null);
  // a file that cannot be read is a listing too: it says why, and it is kept
  reader.answer = { status: 200, body: { state: "done", listing: listingOf(1, { refused: { reason: "the file holds no rows", rule: "file" }, layers: [] }) } };
  const r = await ask(1);
  assert.equal(r.body.state, "done"); assert.equal(r.body.listing.refused.reason, "the file holds no rows");
  assert.equal(record(1).state, "done");
});

test("a file whose layers cannot be listed is said to be one, and nobody is asked", async () => {
  settings();
  seed(lab([dataset([file(3, "overview.jpg"), file(4, "elsewhere.gpkg", { stored_by_hdx: false }), file(5, "huge.gpkg", { bytes: listings.MAX_FILE_BYTES + 1 })])]));
  for (const n of [3, 4, 5]) assert.equal((await ask(n)).body.state, "cannot");
  assert.deepEqual(reader.asked, []);
});

test("with the listing job as the reader, a note is left for it and not left twice", async () => {
  settings("job");
  seed(lab([dataset([file(1, "buildings.gpkg")])]));
  assert.equal((await ask(1)).body.state, "wanted");
  const note = record(1);
  assert.equal(note.state, "wanted"); assert.equal(note.tries, 0);
  assert.deepEqual(note.stated, { bytes: 100, modified: "2026-12-01T00:00:00" });
  assert.equal(note.link, `https://data.humdata.org/dataset/some-dataset/resource/${rid(1)}`);
  const writes = names().length;
  assert.equal((await ask(1)).body.state, "wanted");
  put(`_listings/${rid(1)}.json`, { ...note, state: "reading" });
  assert.equal((await ask(1)).body.state, "reading"); // the job took it
  assert.equal(names().length, writes);
  assert.deepEqual(reader.asked, []);
});

test("how listings are made is one setting, and a missing or unknown one is an error", async () => {
  seed(lab([dataset([file(1, "buildings.gpkg")])]));
  for (const how of [null, "sometimes"]) {
    settings(how);
    const r = await ask(1);
    assert.equal(r.status, 500); assert.match(r.body.message, /LAYER_READER/);
  }
  settings("app"); delete process.env.READER_KEY;
  assert.match((await ask(1)).body.message, /READER_KEY/);
  settings("app"); process.env.READER_URL = "http://reader.test/somewhere";
  assert.match((await ask(1)).body.message, /READER_URL/);
  assert.equal(record(1), null);
});
