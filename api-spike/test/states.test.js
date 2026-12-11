// What the pages are told about where the delivery job has got to with a delivery. The job
// (pipelines/delivery_job.py) writes _states/<delivery path>; the API only reads it.
// Run: node --test api-spike/test/states.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const { seed, put, call, organisation } = require("./_registry");
const submissions = require("../submissions/index");
const review = require("../review/index");

const EVENT = "20260624-ve-earthquake-rehearsal";
const PROVIDER = "provider@example.org", REVIEWER = "reviewer@example.org";
const FILE = "https://data.humdata.org/dataset/sample-damage-assessment/resource/11111111-2222-3333-4444-555555555555";
const DELIVERY = `2026-12-10/sample_institute_${EVENT}_2026-12-10T10-00-00-000Z.json`;
const answers = { event: EVENT, damage: { mode: "every_row" }, analysed: { mode: "not_stated" }, relation: { how: "starts" } };
const record = { received_at: "2026-12-10T10:00:00.000Z", submitted_by: PROVIDER, organisation: { slug: "sample_institute", name: "Sample Institute" },
  form: { version: 2, event: EVENT, url: FILE, extent_url: "", answers, typed: { link: FILE } } };
const states = (...list) => ({ delivery: DELIVERY, states: list.map(([state, reason]) => ({ state, at: "2026-12-10T10:05:00+00:00", run: "run-1", ...(reason ? { reason } : {}) })) });
function start(extra = {}) {
  seed({ "_reviewers.json": { reviewers: [REVIEWER] }, ...organisation("sample_institute", "Sample Institute", PROVIDER),
    ...organisation("review_team", "Review Team", REVIEWER), [DELIVERY]: record, ...extra });
}
const mine = async () => (await call(submissions, { as: PROVIDER })).body.submissions;
const queue = async () => (await call(review, { as: REVIEWER })).body.deliveries;

test("a delivery the job has not taken has no processing state: null, on both pages", async () => {
  start();
  assert.equal((await mine())[0].processing, null);
  assert.equal((await queue())[0].processing, null);
});

test("the last state the job wrote is the delivery's state, with the reason it wrote for the provider", async () => {
  start({ [`_states/${DELIVERY}`]: states(["checking"], ["could_not_be_processed", "the file has no column named damage_class"]) });
  const want = { state: "could_not_be_processed", at: "2026-12-10T10:05:00+00:00", reason: "the file has no column named damage_class" };
  assert.deepEqual((await mine())[0].processing, want);
  assert.deepEqual((await queue())[0].processing, want);
  put(`_states/${DELIVERY}`, states(["checking"]));
  assert.deepEqual((await mine())[0].processing, { state: "checking", at: "2026-12-10T10:05:00+00:00" });
});

test("the reason of an error of ours goes to the reviewer and not to the provider", async () => {
  start({ [`_states/${DELIVERY}`]: states(["checking"], ["error", "OSError: no route to HDX"]) });
  assert.deepEqual((await mine())[0].processing, { state: "error", at: "2026-12-10T10:05:00+00:00" });
  assert.equal((await queue())[0].processing.reason, "OSError: no route to HDX");
});

test("a state record that cannot be read as one makes the row unreadable, never 'not taken yet'", async () => {
  start({ [`_states/${DELIVERY}`]: { delivery: DELIVERY, states: [] } });
  const row = (await mine())[0];
  assert.match(row.error, /state record is malformed/);
  assert.equal("processing" in row, false);
  assert.match((await queue())[0].error, /state record is malformed/);
});

test("what the job keeps beside the deliveries is never listed as a delivery", async () => {
  const stem = DELIVERY.replace(/\.json$/, "");
  start({ [`_states/${DELIVERY}`]: states(["checked"]), [`_work/${stem}/reading.json`]: { file: {} }, [`_work/${stem}/spec.json`]: { version: 1 },
    "_runs/run-1.json": { run: "run-1", taken: { 1: DELIVERY } } });
  assert.equal((await mine()).length, 1);
  assert.deepEqual((await queue()).map((d) => d.delivery), [DELIVERY]);
});

test("a folder listing that does not fit in one page is an error, never a list with deliveries missing", async () => {
  // The job keeps several records beside each delivery, so the folder grows faster than before.
  // Storage returns a listing in pages; this API reads one. Past that it must say so.
  start();
  const real = global.fetch;
  global.fetch = async (url, opts) => {
    const r = await real(url, opts);
    if (!String(url).includes("comp=list")) return r;
    const body = await r.text();
    return { ...r, text: async () => `${body}<NextMarker>2!88!bW9yZQ--</NextMarker>` };
  };
  try {
    for (const [handler, as] of [[submissions, PROVIDER], [review, REVIEWER]]) {
      const r = await call(handler, { as });
      assert.equal(r.status, 500);
      assert.match(r.body.message, /more records than one listing returns/);
    }
  } finally { global.fetch = real; }
});
