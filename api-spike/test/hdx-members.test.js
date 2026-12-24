// Signing in by membership of an organisation on HDX (ADR-0061). The site holds no HDX key and
// never talks to HDX: it reads our list of provider organisations and, for each, our copy of its
// members' email fingerprints, both from the registry folder. What decides who signs in must
// fail loudly: a record that is missing or malformed is never read as "nobody".
// Every organisation, person and address here is made up.
// Run: node --test api-spike/test/hdx-members.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("crypto");
const { lib, seed, put, read, names, call, organisation, mailbox } = require("./_registry");
const requestLink = require("../request-link/index");
const session = require("../session/index");
const join = require("../join/index");
const signup = require("../signup/index");
const members = require("../members/index");
const submissions = require("../submissions/index");

const md5 = (e) => crypto.createHash("md5").update(e).digest("hex");
const ANALYST = "analyst@example.org", SECOND = "second.analyst@example.org", STRANGER = "stranger@example.com";
const LIST = "_hdx_organisations.json", ORG = "_organisations/sample_lab.json", COPY = "_hdx_members/sample_lab.json";
const lab = (hdx = { organisation: "sample-lab" }) => ({ organisation: { slug: "sample_lab", name: "Sample Lab", type: "private sector", licence: "CC BY", licence_url: "", public: "yes" },
  ...(hdx ? { hdx } : {}), members: [], registered_at: "2026-12-01T10:00:00.000Z", updated_at: "2026-12-01T10:00:00.000Z" });
const copy = (addresses, more = {}) => ({ organisation: "sample_lab", hdx_organisation: "sample-lab", source: "fixture", fetched_at: "2026-12-23T10:00:00Z", fingerprints: addresses.map(md5), ...more });
// Sample Lab is on our list, and HDX says the analyst belongs to it.
const linked = (addresses = [ANALYST]) => ({ [LIST]: { organisations: ["sample_lab"] }, [ORG]: lab(), [COPY]: copy(addresses) });
let places = 0;
const from = (path) => ({ "x-ms-original-url": `https://cda-submission-test.unocha.org/api/${path}`, "x-forwarded-for": `198.51.100.${++places}` });

test("a fingerprint is HDX's recipe: MD5 of the address, trimmed and lower-cased", () => {
  assert.equal(lib.fingerprint("analyst@example.org"), "ab03d35dc4cc6d34d5d9901cd2b87582"); // the same value pins the Python side (tests/test_hdx_members.py)
  assert.equal(lib.fingerprint("  Analyst@Example.ORG "), "ab03d35dc4cc6d34d5d9901cd2b87582");
});

test("a person HDX has as a member of a listed organisation belongs to it, and nobody else does", async () => {
  seed(linked());
  assert.equal((await lib.registryFor(ANALYST)).organisation.slug, "sample_lab");
  assert.equal(await lib.registryFor(STRANGER), null);
});

test("someone taken off our copy has no organisation at the next request", async () => {
  seed(linked([ANALYST, SECOND]));
  assert.equal((await lib.registryFor(SECOND)).organisation.slug, "sample_lab");
  put(COPY, copy([ANALYST]));
  assert.equal(await lib.registryFor(SECOND), null);
});

test("with no list of provider organisations, nobody comes in through HDX and the registry works as before", async () => {
  seed({ ...organisation("other_lab", "Other Lab", "member@example.net") });
  assert.equal((await lib.registryFor("member@example.net")).organisation.slug, "other_lab");
  assert.equal(await lib.registryFor(ANALYST), null);
});

test("a listed organisation with no copy of its members is an error, not an organisation with no members", async () => {
  const records = linked(); delete records[COPY];
  seed(records);
  await assert.rejects(lib.registryFor(ANALYST), /_hdx_members\/sample_lab\.json is missing/);
});

for (const [why, broken] of [
  ["a fingerprint that is not one", copy([ANALYST], { fingerprints: [md5(ANALYST), "analyst@example.org"] })],
  ["fingerprints that are not a list", copy([ANALYST], { fingerprints: md5(ANALYST) })],
  ["another organisation's key", copy([ANALYST], { organisation: "other_lab" })],
  ["a source the site does not know", copy([ANALYST], { source: "somewhere" })],
  ["no moment it was fetched at", copy([ANALYST], { fetched_at: undefined })],
  ["more members than a copy may hold", copy([ANALYST], { fingerprints: Array.from({ length: 2001 }, (_, i) => md5(`member${i}@example.org`)) })],
]) {
  test(`a copy with ${why} is refused whole`, async () => {
    seed({ ...linked(), [COPY]: broken });
    await assert.rejects(lib.registryFor(ANALYST), /_hdx_members\/sample_lab\.json is malformed/);
  });
}

test("a broken copy never repeats an address or a fingerprint in its error", async () => {
  seed({ ...linked(), [COPY]: copy([ANALYST], { fingerprints: [md5(ANALYST), "second.analyst@example.org"] }) });
  await assert.rejects(lib.registryFor(ANALYST), (e) => !e.message.includes("@") && !e.message.includes(md5(ANALYST)));
});

for (const [why, list] of [["not an object with a list", ["sample_lab"]], ["a key that is not one", { organisations: ["../sample_lab"] }], ["a key twice", { organisations: ["sample_lab", "sample_lab"] }]]) {
  test(`a list of provider organisations that is ${why} is refused`, async () => {
    seed({ ...linked(), [LIST]: list });
    await assert.rejects(lib.registryFor(ANALYST), /_hdx_organisations\.json is malformed/);
  });
}

test("a listed organisation must have a record that names the same HDX organisation as its copy", async () => {
  const none = linked(); delete none[ORG];
  seed(none);
  await assert.rejects(lib.registryFor(ANALYST), /registry inconsistent/);
  seed({ ...linked(), [ORG]: lab(null) }); // a record that is not linked to HDX
  await assert.rejects(lib.registryFor(ANALYST), /registry inconsistent/);
  seed({ ...linked(), [ORG]: lab({ organisation: "another-lab" }) }); // the copy was made from a different HDX organisation
  await assert.rejects(lib.registryFor(ANALYST), /registry inconsistent/);
});

test("HDX decides first: registering a member's address into a made-up organisation does not move them", async () => {
  seed({ ...linked(), ...organisation("made_up", "Made Up", ANALYST) });
  assert.equal((await lib.registryFor(ANALYST)).organisation.slug, "sample_lab");
});

test("a listed organisation's members come from HDX only: an entry in its own record lets nobody in", async () => {
  const withEntry = { ...lab(), members: [{ email: STRANGER, name: "Test persona", added_at: null, added_by: "registration" }] };
  seed({ ...linked(), [ORG]: withEntry, [`_contacts/${crypto.createHash("sha256").update(STRANGER).digest("hex")}.json`]: { email: STRANGER, slug: "sample_lab" } });
  assert.equal(await lib.registryFor(STRANGER), null);
});

test("an organisation that had members before it was listed shows and counts none of them", async () => {
  const before = { ...lab(), contact: STRANGER, contact_name: "Test persona", members: [{ email: STRANGER, name: "Test persona", added_at: null, added_by: "registration" }] };
  seed({ ...linked(), [ORG]: before });
  assert.deepEqual(lib.membersOf(before), []);
  assert.equal(lib.memberOf(before, STRANGER), false);
  const r = await call(session, { as: ANALYST });
  assert.deepEqual(r.body.members, []);
  assert.ok(!JSON.stringify(r.body).includes(STRANGER)); // an earlier member's address is not shown to the members HDX has now
});

test("an address HDX has in two listed organisations is refused, since an address belongs to one", async () => {
  const two = { ...lab(), organisation: { ...lab().organisation, slug: "second_lab", name: "Second Lab" }, hdx: { organisation: "second-lab" } };
  seed({ ...linked(), [LIST]: { organisations: ["sample_lab", "second_lab"] }, "_organisations/second_lab.json": two,
    "_hdx_members/second_lab.json": copy([ANALYST], { organisation: "second_lab", hdx_organisation: "second-lab" }),
    ...organisation("other_lab", "Other Lab", "member@example.net") });
  // The error's words reach a browser on routes that do not expect it, so they name no organisation.
  await assert.rejects(lib.registryFor(ANALYST), (e) => e.code === "hdx_several" && !e.message.includes("@") && !/sample|second/i.test(e.message)
    && e.organisations.join() === "sample_lab,second_lab");
  const sent = mailbox(), lines = [];
  const context = { log: Object.assign(() => {}, { error: (...a) => lines.push(a.map(String).join(" ")) }), res: null };
  await requestLink(context, { method: "POST", headers: from("request-link"), body: { email: ANALYST }, query: {} });
  const r = context.res;
  assert.equal(r.status, 409);
  assert.ok(!/sample|second/i.test(r.body.message)); // whoever types the address is not told which organisations
  assert.ok(lines.some((l) => l.includes("sample_lab") && l.includes("second_lab"))); // the operator is
  assert.deepEqual(sent, []);
  // A route that does not expect the error passes its words to the browser. Asking to join an
  // organisation that is not listed reaches the lookup; the answer names neither organisation.
  const viaJoin = await call(join, { method: "POST", as: ANALYST, body: { email: ANALYST, name: "Test persona", slug: "other_lab" }, headers: from("join") });
  assert.equal(viaJoin.status, 500);
  assert.match(viaJoin.body.message, /2 listed organisations/);
  assert.ok(!/sample|second/i.test(JSON.stringify(viaJoin.body)));
});

// HDX decides first, so every sign-in reads every listed organisation's copy. One that is missing
// or broken therefore stops everyone, members in the registry included: carrying on without it
// would mean deciding who a person is without the record that decides it. The operator adds an
// organisation in this order: its record, its copy, and its name on the list last.
test("a listed organisation whose copy is broken stops every sign-in, not only its own", async () => {
  const records = { ...linked(), ...organisation("other_lab", "Other Lab", "member@example.net") };
  delete records[COPY];
  seed(records);
  await assert.rejects(lib.registryFor("member@example.net"), /_hdx_members\/sample_lab\.json is missing/);
  const sent = mailbox();
  const r = await call(requestLink, { method: "POST", body: { email: "member@example.net" }, headers: from("request-link") });
  assert.equal(r.status, 502);
  assert.deepEqual(sent, []);
});

test("registering writes no address to the log", async () => {
  seed(linked());
  mailbox();
  const lines = [];
  const context = { log: Object.assign((...a) => lines.push(a.join(" ")), { error: (...a) => lines.push(a.map(String).join(" ")) }), res: null };
  await signup(context, { method: "POST", headers: from("signup"), body: form("Logged Group", "logged.contact@example.com"), query: {} });
  assert.equal(context.res.status, 200);
  assert.ok(lines.length > 0);
  for (const line of lines) assert.ok(!line.includes("@"), line);
});

test("a member on HDX asks for a link and it goes to their address only", async () => {
  seed(linked(["link.one@example.org"]));
  const sent = mailbox();
  const r = await call(requestLink, { method: "POST", body: { email: " Link.One@example.org " }, headers: from("request-link") });
  assert.equal(r.status, 200);
  assert.equal(r.body.sent, true);
  assert.equal(r.body.organisation, "Sample Lab");
  assert.deepEqual(sent.map((m) => m.to), ["link.one@example.org"]);
});

test("a member on HDX has never registered, so the mail relay is told the address before the link is sent", async () => {
  seed(linked(["link.three@example.org"]));
  mailbox();
  const relay = [], real = global.fetch;
  global.fetch = async (url, opts = {}) => { const u = new URL(url); if (u.host === "relay.test") relay.push(`${opts.method || "GET"} ${u.pathname}`); return real(url, opts); };
  try { await call(requestLink, { method: "POST", body: { email: "link.three@example.org" }, headers: from("request-link") }); }
  finally { global.fetch = real; }
  assert.deepEqual(relay, ["GET /api/subscribers", "POST /api/subscribers", "POST /api/tx"]);
});

test("an address HDX does not have gets no link", async () => {
  seed(linked());
  const sent = mailbox();
  const r = await call(requestLink, { method: "POST", body: { email: "nobody@example.com" }, headers: from("request-link") });
  assert.equal(r.body.registered, false);
  assert.deepEqual(sent, []);
});

test("asking for a link writes no address and no fingerprint to the log", async () => {
  seed(linked(["link.two@example.org"]));
  mailbox();
  const lines = [];
  const log = Object.assign((...a) => lines.push(a.join(" ")), { error: (...a) => lines.push(a.map(String).join(" ")) });
  for (const email of ["link.two@example.org", "unknown.two@example.com"]) {
    const context = { log, res: null };
    await requestLink(context, { method: "POST", headers: from("request-link"), body: { email }, query: {} });
    assert.equal(context.res.status, 200);
  }
  assert.ok(lines.length > 0);
  for (const line of lines) assert.ok(!line.includes("@") && !line.includes(md5("link.two@example.org")), line);
});

test("the session says the membership comes from HDX, from which copy, and names no other member", async () => {
  seed(linked([ANALYST, SECOND]));
  const r = await call(session, { as: ANALYST });
  assert.equal(r.body.org.slug, "sample_lab");
  assert.equal(r.body.membership, "hdx");
  assert.deepEqual(r.body.hdx, { organisation: "sample-lab", source: "fixture", fetched_at: "2026-12-23T10:00:00Z", members: 2 });
  assert.deepEqual(r.body.members, []);
  assert.ok(!JSON.stringify(r.body).includes(md5(SECOND)));
});

test("the session of a registry member says so, and carries nothing about HDX", async () => {
  seed({ ...linked(), ...organisation("other_lab", "Other Lab", "member@example.net") });
  const r = await call(session, { as: "member@example.net" });
  assert.equal(r.body.membership, "registry");
  assert.equal(r.body.hdx, undefined);
});

test("a member on HDX reaches their organisation's deliveries", async () => {
  seed(linked());
  const r = await call(submissions, { as: ANALYST });
  assert.equal(r.status, 200);
  assert.equal(r.body.organisation.slug, "sample_lab");
});

test("nobody asks to join a listed organisation: its members are managed on HDX", async () => {
  seed(linked());
  const r = await call(join, { method: "POST", body: { email: "asker@example.com", name: "Test persona", slug: "sample_lab" }, headers: from("join") });
  assert.equal(r.status, 409);
  assert.match(r.body.message, /HDX/);
  assert.ok(!names().includes("_joins/sample_lab.json"));
});

test("a member on HDX, signed in, is told they cannot ask to join a second organisation", async () => {
  seed({ ...linked(["join.two@example.org"]), ...organisation("other_lab", "Other Lab", "member@example.net") });
  const r = await call(join, { method: "POST", as: "join.two@example.org", body: { email: "join.two@example.org", name: "Test persona", slug: "other_lab" }, headers: from("join") });
  assert.equal(r.status, 409);
  assert.match(r.body.message, /HDX/);
  assert.ok(!names().includes("_joins/other_lab.json"));
});

// Typing an address proves nothing; only a session does. So what an open route answers about a
// typed address must not depend on whether HDX has it: otherwise anyone could test addresses
// against HDX's membership, without the person ever being mailed.
test("asking to join under a member's address, signed out, is answered like any other address", async () => {
  const answer = async (email) => {
    seed({ ...linked(["join.three@example.org"]), ...organisation("other_lab", "Other Lab", "member@example.net") });
    const r = await call(join, { method: "POST", body: { email, name: "Test persona", slug: "other_lab" }, headers: from("join") });
    return [r.status, r.body.message.replaceAll(email, "<the address>")];
  };
  assert.deepEqual(await answer("join.three@example.org"), await answer("join.other@example.com"));
});

const form = (org_name, contact) => ({ org_name, org_type: "academic", licence: "CC BY", licence_url: "", public: "yes", contact, contact_name: "Test persona" });

test("a listed organisation's record is not edited through registration, so its link to HDX cannot be dropped", async () => {
  seed(linked());
  const sent = mailbox();
  const r = await call(signup, { method: "POST", as: ANALYST, body: form("Sample Lab", ANALYST), headers: from("signup") });
  assert.equal(r.status, 409);
  assert.deepEqual(read(ORG), lab());
  assert.deepEqual(sent, []);
});

test("a member on HDX, signed in, is told they cannot register a second organisation", async () => {
  seed(linked(["signup.two@example.org"]));
  const sent = mailbox();
  const before = names();
  const r = await call(signup, { method: "POST", as: "signup.two@example.org", body: form("Brand New Group", "signup.two@example.org"), headers: from("signup") });
  assert.equal(r.status, 409);
  assert.match(r.body.message, /HDX/);
  assert.deepEqual(names(), before);
  assert.deepEqual(sent, []);
});

test("registration under a member's address, signed out, is answered like any other address", async () => {
  // against an organisation that exists: the quiet probe, which sends no mail and writes nothing
  const existing = async (contact) => {
    seed({ ...linked(["signup.three@example.org"]), ...organisation("other_lab", "Other Lab", "member@example.net") });
    const sent = mailbox(), before = names();
    const r = await call(signup, { method: "POST", body: form("Other Lab", contact), headers: from("signup") });
    assert.deepEqual([names(), sent], [before, []]);
    return [r.status, JSON.stringify(r.body).replaceAll(contact, "<the address>")];
  };
  assert.deepEqual(await existing("signup.three@example.org"), await existing("signup.other@example.com"));
  // and for a new organisation: registered, and the link goes to the address, as for anyone.
  // HDX still decides where that address signs in.
  seed(linked(["signup.four@example.org"]));
  const sent = mailbox();
  const r = await call(signup, { method: "POST", body: form("Brand New Group", "signup.four@example.org"), headers: from("signup") });
  assert.equal(r.status, 200);
  assert.deepEqual(sent.map((m) => m.to), ["signup.four@example.org"]);
  assert.equal((await lib.registryFor("signup.four@example.org")).organisation.slug, "sample_lab");
});

test("a listed organisation has nobody waiting, and its members are not let in or removed here", async () => {
  seed({ ...linked(), "_reviewers.json": { reviewers: ["reviewer@example.com"] } });
  const got = await call(members, { as: ANALYST });
  assert.deepEqual([got.status, got.body.waiting, got.body.managed], [200, [], "hdx"]);
  for (const decision of ["let_in", "decline", "remove"]) {
    const r = await call(members, { method: "POST", as: ANALYST, body: { email: STRANGER, decision }, headers: from("members") });
    assert.equal(r.status, 409, decision);
    assert.match(r.body.message, /HDX/);
  }
  const byReviewer = await call(members, { method: "POST", as: "reviewer@example.com", body: { email: ANALYST, decision: "remove", organisation: "sample_lab" }, headers: from("members") });
  assert.equal(byReviewer.status, 409);
  assert.deepEqual(read(ORG), lab());
});
