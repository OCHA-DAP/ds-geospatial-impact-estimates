const lib = require("../shared/lib");
const { openEvents } = require("../shared/answers");
// The events a delivery can be submitted for: id and name, for the form's list. Nothing here is
// private (the event registry, events.yaml, is in the public repository), so no session is asked.
module.exports = lib.guarded(async function (context) {
  lib.json(context, 200, { ok: true, events: openEvents() });
});
