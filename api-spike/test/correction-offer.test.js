// What the organisation page offers for correcting a delivery (ADR-0055, step 2): a link to
// correct it, on every delivery, unless a later delivery already corrects it. Then it says so,
// and, while an accepted delivery's correction waits for review, that the delivery still counts.
// The function lives with the pages (provider-site/form-spike/_delivery.js); it is tested here
// because this folder's tests are the ones the deploy runs.
// Run: node --test api-spike/test/correction-offer.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const { correctionOffer } = require("../../provider-site/form-spike/_delivery.js");

const path = (time) => `2026-12-14/sample_institute_20260624-ve-earthquake-rehearsal_2026-12-14T${time}-00-000Z.json`;
const row = (time, status, corrects) => ({ saved_to: path(time), received_at: `2026-12-14T${time.replace("-", ":")}:00.000Z`,
  review: { status }, ...(corrects ? { corrects: path(corrects) } : {}) });

test("every delivery that nothing corrects yet can be corrected, whatever became of it", () => {
  for (const status of ["submitted", "accepted", "returned"]) {
    const d = row("10-00", status);
    assert.deepEqual(correctionOffer(d, [d]), { from: d.saved_to });
  }
});

test("a delivery a later one corrects says so, instead of offering a second correction", () => {
  const first = row("10-00", "returned"), fix = row("11-00", "submitted", "10-00");
  assert.deepEqual(correctionOffer(first, [fix, first]), { by: fix, stillCounts: false });
  assert.deepEqual(correctionOffer(fix, [fix, first]), { from: fix.saved_to }); // the correction itself can be corrected
});

test("an accepted delivery still counts until its correction is accepted", () => {
  const first = row("10-00", "accepted");
  for (const [status, stillCounts] of [["submitted", true], ["returned", true], ["accepted", false]]) {
    const fix = row("11-00", status, "10-00");
    assert.deepEqual(correctionOffer(first, [fix, first]), { by: fix, stillCounts });
  }
});

test("a delivery also stops counting when a correction of its correction is accepted (the pipeline's rule)", () => {
  const first = row("10-00", "accepted"), fix = row("11-00", "returned", "10-00"), again = row("12-00", "accepted", "11-00");
  assert.deepEqual(correctionOffer(first, [again, fix, first]), { by: fix, stillCounts: false });
});
