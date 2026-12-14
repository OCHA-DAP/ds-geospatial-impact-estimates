// When a delivery was received, read from its record's name. The review queue shows a
// correction's target this way, as the organisation page does, instead of the raw file name.
// The function lives with the pages (provider-site/form-spike/_delivery.js); it is tested here
// because this folder's tests are the ones the deploy runs.
// Run: node --test api-spike/test/received-at.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const { receivedAt } = require("../../provider-site/form-spike/_delivery.js");

test("a delivery's name gives the moment it was received, as the record's received_at writes it", () => {
  // api-spike/submit names a record from received_at, with ":" and "." written as "-"
  assert.equal(receivedAt("2026-12-02/unosat_20260624-ve-earthquake_2026-12-02T20-30-39-529Z.json"), "2026-12-02T20:30:39.529Z");
});

test("a name that is not a delivery's gives nothing, never a made-up date", () => {
  assert.equal(receivedAt("not-a-delivery.json"), null);
  assert.equal(receivedAt("2026-12-02/unosat_20260624-ve-earthquake.json"), null);
  assert.equal(receivedAt(undefined), null);
  // ends like a delivery's name, but is not one: a review record's, and a moment with no day and organisation before it
  assert.equal(receivedAt("_reviews/2026-12-02/unosat_20260624-ve-earthquake_2026-12-02T20-30-39-529Z.json"), null);
  assert.equal(receivedAt("2026-12-02T20-30-39-529Z.json"), null);
});

test("a moment that is not a real time gives nothing, never \"Invalid Date\"", () => {
  assert.equal(receivedAt("2026-12-02/unosat_20260624-ve-earthquake_2026-13-45T99-99-99-999Z.json"), null);
});
