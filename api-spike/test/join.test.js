// Joining an organisation: a colleague asks, and a member of that organisation lets them in.
// Asking is open to anyone on the internet, so it must grant nothing: no membership, no sign-in
// and no mail. Letting in is the one place where an address becomes a member of an organisation
// that exists already.
// Run: node --test api-spike/test/join.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const { lib, seed, put, read, names, call, organisation, mailbox } = require("./_registry");
const join = require("../join/index");
const members = require("../members/index");
const requestLink = require("../request-link/index");

const MEMBER = "member@example.org", ELSEWHERE = "elsewhere@example.net";
const ORG = "_organisations/sample_institute.json", ASKED = "_joins/sample_institute.json";
// A sign-in link is built for the address the site was asked at, which Static Web Apps passes on.
const SITE = { "x-ms-original-url": "https://cda-submission-test.unocha.org/api/members" };
// The join route takes one request a minute from an address and from a place on the network, and
// remembers them for as long as the process lives. So every asker here has an address of their
// own, and every request comes from a place of its own.
let askers = 0, places = 0;
const someone = () => `asker${++askers}@example.org`;
const ask = (email, slug = "sample_institute") =>
  call(join, { method: "POST", body: { slug, email, name: "Test persona (asker)" }, headers: { "x-forwarded-for": `198.51.100.${++places}` } });
const decide = (as, email, decision) => call(members, { method: "POST", as, body: { email, decision }, headers: SITE });
const waiting = (rel = ASKED) => (read(rel) || { waiting: [] }).waiting.map((w) => w.email);
const request = (email) => ({ email, name: "Test persona (asker)", asked_at: "2026-12-11T10:00:00.000Z" });
function start(extra = {}) {
  seed({ ...organisation("sample_institute", "Sample Institute", MEMBER), ...organisation("other_lab", "Other Lab", ELSEWHERE), ...extra });
}

test("asking to join grants nothing: no membership, no index entry, no sign-in link and no mail", async () => {
  start(); // no mailbox is opened: a request to the mail relay would throw, and the reply would be a 500
  const asker = someone(), before = names(), org = read(ORG);
  const r = await ask(asker);
  assert.equal(r.status, 200);
  assert.equal(r.body.waiting, true);
  assert.deepEqual(names().filter((x) => !before.includes(x)), [ASKED]); // one new record, and it is the request
  assert.deepEqual(read(ASKED).waiting.map((w) => [w.email, w.name]), [[asker, "Test persona (asker)"]]);
  assert.deepEqual(read(ORG), org); // the record that decides who signs in is as it was
  assert.equal(await lib.registryFor(asker), null);
  const link = await call(requestLink, { method: "POST", body: { email: asker }, headers: SITE });
  assert.equal(link.body.registered, false); // the sign-in page sends them no link either
});

test("a member lets them in: they are a member, the record says who let them in, and only they are mailed", async () => {
  start();
  const asker = someone();
  await ask(asker);
  const sent = mailbox();
  const r = await decide(MEMBER, asker, "let_in");
  assert.equal(r.status, 200);
  const entry = read(ORG).members.find((m) => m.email === asker);
  assert.equal(entry.added_by, MEMBER);
  assert.equal(entry.name, "Test persona (asker)");
  assert.equal((await lib.registryFor(asker)).organisation.slug, "sample_institute");
  assert.deepEqual(sent.map((m) => m.to), [asker]);
  assert.match(sent[0].content, /\/api\/redeem\?t=/);
  assert.deepEqual(waiting(), []);
  assert.deepEqual(r.body.waiting, []);
  assert.deepEqual(r.body.members.map((m) => m.email), [MEMBER, asker]);
});

test("only a member of that organisation decides, and sees only its own requests", async () => {
  start();
  const asker = someone();
  await ask(asker);
  mailbox(); // so that a wrongly allowed decision would go through and be seen below
  assert.equal((await decide(undefined, asker, "let_in")).status, 401);
  assert.equal((await decide(ELSEWHERE, asker, "let_in")).status, 404); // nobody by that address waits for THEIR organisation
  assert.equal((await decide(asker, asker, "let_in")).status, 403); // the asker is nobody's member
  assert.equal(await lib.registryFor(asker), null);
  assert.deepEqual(waiting(), [asker]);
  assert.deepEqual((await call(members, { as: MEMBER })).body.waiting.map((w) => w.email), [asker]);
  assert.deepEqual((await call(members, { as: ELSEWHERE })).body.waiting, []);
  assert.equal((await call(members, {})).status, 401);
  assert.equal((await call(members, { as: asker })).status, 403);
});

test("declining removes the request and changes nothing else", async () => {
  start();
  const asker = someone(), other = someone();
  await ask(asker);
  await ask(other);
  const org = read(ORG);
  const r = await decide(MEMBER, asker, "decline"); // no mailbox: declining sends no mail
  assert.equal(r.status, 200);
  assert.deepEqual(waiting(), [other]);
  assert.deepEqual(r.body.waiting.map((w) => w.email), [other]);
  assert.deepEqual(read(ORG), org);
  assert.equal(await lib.registryFor(asker), null);
});

test("asking twice is one request, a member who asks is told so, and a full list takes no more", async () => {
  start();
  const asker = someone();
  await ask(asker);
  const again = await ask(asker);
  assert.equal(again.status, 200);
  assert.equal(again.body.waiting, true);
  assert.deepEqual(waiting(), [asker]);
  assert.equal((await ask(MEMBER)).body.member, true);
  assert.deepEqual(waiting(), [asker]);
  put(ASKED, { organisation: "sample_institute", waiting: Array.from({ length: lib.MAX_WAITING }, (_, i) => request(`waiting${i}@example.org`)) });
  const full = await ask(someone());
  assert.equal(full.status, 409);
  assert.match(full.body.message, /requests waiting/);
  assert.equal(read(ASKED).waiting.length, lib.MAX_WAITING);
});

test("someone who joined another organisation while waiting cannot be let in to a second", async () => {
  const asker = someone();
  start({ [ASKED]: { organisation: "sample_institute", waiting: [request(asker)] }, "_joins/other_lab.json": { organisation: "other_lab", waiting: [request(asker)] } });
  mailbox();
  assert.equal((await decide(ELSEWHERE, asker, "let_in")).status, 200);
  const r = await decide(MEMBER, asker, "let_in");
  assert.equal(r.status, 409);
  assert.match(r.body.message, /Other Lab/);
  assert.equal(lib.memberOf(read(ORG), asker), false);
  assert.equal((await lib.registryFor(asker)).organisation.slug, "other_lab");
});

test("when the organisation's record changes while a member decides, nobody is let in and the request stays", async () => {
  start();
  const asker = someone();
  await ask(asker);
  mailbox();
  const real = global.fetch;
  let raced = false;
  global.fetch = async (url, opts = {}) => {
    // another write to the organisation's record lands just before this one
    if (!raced && opts.method === "PUT" && String(url).includes("/_organisations/sample_institute.json")) {
      raced = true;
      put(ORG, { ...read(ORG), updated_at: "2026-12-11T12:00:00.000Z" });
    }
    return real(url, opts);
  };
  let r;
  try { r = await decide(MEMBER, asker, "let_in"); } finally { global.fetch = real; }
  assert.equal(raced, true);
  assert.equal(r.status, 409);
  assert.equal(lib.memberOf(read(ORG), asker), false);
  assert.equal(await lib.registryFor(asker), null);
  assert.deepEqual(waiting(), [asker]);
});

test("when the mail relay cannot be reached, nobody is let in, and it is said as that", async () => {
  start(); // no mailbox: the relay does not answer
  const asker = someone();
  await ask(asker);
  const org = read(ORG);
  const r = await decide(MEMBER, asker, "let_in");
  assert.equal(r.status, 502);
  assert.match(r.body.message, /nobody was let in/);
  assert.deepEqual(read(ORG), org);
  assert.deepEqual(waiting(), [asker]);
});

test("when only the sign-in link fails to send, they are in, and the member is told how they get a link", async () => {
  start();
  const asker = someone();
  await ask(asker);
  mailbox();
  const real = global.fetch;
  global.fetch = async (url, opts = {}) => (String(url).endsWith("/tx") ? { status: 500, ok: false, text: async () => "relay down" } : real(url, opts));
  let r;
  try { r = await decide(MEMBER, asker, "let_in"); } finally { global.fetch = real; }
  assert.equal(r.status, 200);
  assert.equal(r.body.sent, false);
  assert.match(r.body.message, /sign-in page/);
  assert.equal((await lib.registryFor(asker)).organisation.slug, "sample_institute");
});

test("a request or a decision that cannot be right is refused and changes nothing", async () => {
  start();
  const asker = someone();
  assert.equal((await ask(`${"a".repeat(250)}@example.org`)).status, 400); // longer than an address can be
  assert.equal((await ask(someone(), "no_such_organisation")).status, 404);
  assert.deepEqual(names().filter((x) => x.startsWith("_joins/")), []);
  await ask(asker);
  assert.equal((await decide(MEMBER, asker, "approve")).status, 400); // not one of the two decisions
  assert.equal((await decide(MEMBER, "nobody@example.org", "let_in")).status, 404);
  assert.deepEqual(waiting(), [asker]);
});

test("a list of requests that cannot be read as one is an error, never 'nobody is waiting'", async () => {
  start({ [ASKED]: { organisation: "sample_institute", waiting: "asker@example.org" } });
  const r = await call(members, { as: MEMBER });
  assert.equal(r.status, 500);
  assert.match(r.body.message, /malformed/);
  assert.equal((await ask(someone())).status, 500); // and nothing is added to it
});
