// The organisation page lists an organisation's own deliveries and nobody else's. A delivery's name
// starts with its organisation's key, and one key can be the start of another's ("reach" and
// "reach_initiative"), so the name alone never decides whose a delivery is: the record does.
// Every name here is made up.
// Run: node --test api-spike/test/own-deliveries.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const { seed, call, organisation } = require("./_registry");
const submissions = require("../submissions/index");

const EVENT = "20260624-ve-earthquake-rehearsal";
const SHORT = "member@short-key.example", LONG = "member@long-key.example";
const name = (slug, time) => `2026-12-14/${slug}_${EVENT}_2026-12-14T${time}-00-000Z.json`;
const delivery = (slug, email) => ({ received_at: "2026-12-14T10:00:00.000Z", submitted_by: email, organisation: { slug, name: slug },
  form: { version: 2, event: EVENT, url: "https://data.humdata.org/dataset/x/resource/y", answers: null } });
const listFor = async (as) => (await call(submissions, { as })).body.submissions;
// A record that is not JSON, written the way the registry folder takes any write.
const unreadable = (rel) => global.fetch(`https://imb0chd0dev.blob.core.windows.net/projects/ds-geospatial-impact-estimates/spike/submissions/${rel}?sig=test`,
  { method: "PUT", body: "{ not json" });

// "reach" and "reach_initiative", one delivery each.
function start(extra = {}) {
  seed({ ...organisation("reach", "Reach", SHORT), ...organisation("reach_initiative", "Reach Initiative", LONG),
    [name("reach", "09-00")]: delivery("reach", SHORT), [name("reach_initiative", "10-00")]: delivery("reach_initiative", LONG), ...extra });
}

test("an organisation sees its own deliveries and none of another's whose key starts with its own", async () => {
  start();
  assert.deepEqual((await listFor(SHORT)).map((r) => r.saved_to), [name("reach", "09-00")]);
  assert.deepEqual((await listFor(LONG)).map((r) => r.saved_to), [name("reach_initiative", "10-00")]);
});

test("a record under an organisation's exact name that names another organisation is an error there, never a delivery", async () => {
  start({ [name("reach", "11-00")]: delivery("someone_else", "someone@else.example") }); // written by hand
  const rows = await listFor(SHORT);
  const odd = rows.find((r) => r.saved_to === name("reach", "11-00"));
  assert.ok(odd && odd.error, JSON.stringify(rows));
  assert.equal(odd.submitted_by, undefined); // nothing of what it holds is shown
});

test("a record that cannot be read is said to be unreadable to the organisation whose name it has, and to no other", async () => {
  start();
  await unreadable(name("reach_initiative", "12-00"));
  assert.ok((await listFor(LONG)).some((r) => r.saved_to === name("reach_initiative", "12-00") && r.error));
  assert.deepEqual((await listFor(SHORT)).map((r) => r.saved_to), [name("reach", "09-00")]);
});
