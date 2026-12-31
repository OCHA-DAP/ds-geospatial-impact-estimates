// How often the listing job runs follows the event registry. While no real event is open it runs
// once a day: there is little to find, and a file somebody needs sooner is read on request. When
// an event is made "active" it has to run every 10 minutes, so that what providers publish is
// listed before they come to choose it. This test is what says so to whoever opens or closes an
// event: it runs whenever events.yaml changes, and fails until the schedule in
// .github/workflows/listing-job.yml is changed with it.
// Run: node --test api-spike/test/listing-schedule.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs");
const path = require("path");
const EVENTS = require("../shared/events.json"); // a copy of events.yaml, kept equal to it by a test

const WHILE_AN_EVENT_IS_ACTIVE = "*/10 * * * *", OTHERWISE = "0 6 * * *";
const workflow = fs.readFileSync(path.join(__dirname, "..", "..", ".github", "workflows", "listing-job.yml"), "utf8");
const schedules = [...workflow.matchAll(/^\s*- cron: "([^"]+)"\s*$/gm)].map((m) => m[1]);

test("the listing job runs every 10 minutes while a real event is active, and once a day otherwise", () => {
  const active = EVENTS.filter((e) => e.status === "active").map((e) => e.id);
  const wanted = active.length ? WHILE_AN_EVENT_IS_ACTIVE : OTHERWISE;
  assert.deepEqual(schedules, [wanted], active.length
    ? `${active.join(", ")} is active: set the schedule in .github/workflows/listing-job.yml to "${WHILE_AN_EVENT_IS_ACTIVE}"`
    : `no event is active: set the schedule in .github/workflows/listing-job.yml back to "${OTHERWISE}"`);
});
