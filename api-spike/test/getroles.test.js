// Tests for the Entra roles function. Run: node --test api-spike/test/getroles.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const getRoles = require("../GetRoles/index");
const { rolesFor } = getRoles;

const ADMIN = "11111111-1111-1111-1111-111111111111";
const MEMBER = "22222222-2222-2222-2222-222222222222";
const ENV = { ENTRA_ADMIN_GROUP_ID: ADMIN, ENTRA_MEMBER_GROUP_ID: MEMBER };
const user = (...claims) => ({ identityProvider: "aad", userId: "u", userDetails: "a@un.org", claims });
const g = (val, typ = "groups") => ({ typ, val });

test("admin group gives admin", () => {
  assert.deepEqual(rolesFor(user(g("x"), g(ADMIN)), ENV), ["admin"]);
});

test("member group gives member only", () => {
  assert.deepEqual(rolesFor(user(g(MEMBER)), ENV), ["member"]);
});

test("both groups give both roles", () => {
  assert.deepEqual(rolesFor(user(g(MEMBER), g(ADMIN)), ENV), ["admin", "member"]);
});

test("long claim type and upper-case IDs still match", () => {
  const long = "http://schemas.microsoft.com/ws/2008/06/identity/claims/groups";
  assert.deepEqual(rolesFor(user(g(ADMIN.toUpperCase(), long)), { ENTRA_ADMIN_GROUP_ID: ` ${ADMIN} ` }), ["admin"]);
});

test("other groups give no access, and the count is reported", () => {
  assert.deepEqual(rolesFor(user(g("33333333-3333-3333-3333-333333333333"), g("x")), ENV), ["diag_groups_2"]);
});

test("no group claim is reported, without access", () => {
  assert.deepEqual(rolesFor(user({ typ: "name", val: "A" }), ENV), ["diag_no_groups"]);
  assert.deepEqual(rolesFor({}, ENV), ["diag_no_groups"]);
});

test("group overage is reported, without access", () => {
  assert.deepEqual(rolesFor(user({ typ: "_claim_names", val: '{"groups":"src1"}' }), ENV), ["diag_overage"]);
  assert.deepEqual(rolesFor(user({ typ: "_claim_names", val: { groups: "src1" } }), ENV), ["diag_overage"]);
  assert.deepEqual(rolesFor(user({ typ: "hasgroups", val: "true" }), ENV), ["diag_overage"]);
});

test("missing settings give no access role", () => {
  assert.deepEqual(rolesFor(user(g(ADMIN)), {}), ["diag_no_config", "diag_groups_1"]);
});

test("a blank setting never matches a blank claim", () => {
  const blank = { ENTRA_ADMIN_GROUP_ID: " ", ENTRA_MEMBER_GROUP_ID: "" };
  assert.deepEqual(rolesFor(user(g(""), g("  ")), blank), ["diag_no_config", "diag_no_groups"]);
  assert.deepEqual(rolesFor(user(g(""), g(MEMBER)), { ...ENV, ENTRA_ADMIN_GROUP_ID: " " }), ["member"]);
});

test("a claim holding a JSON array of groups is read", () => {
  assert.deepEqual(rolesFor(user(g(JSON.stringify(["x", ADMIN]))), ENV), ["admin"]);
});

test("a claim value that is not a string is ignored", () => {
  assert.deepEqual(rolesFor(user({ typ: "groups", val: null }, g(ADMIN)), ENV), ["admin"]);
});

test("handler always answers 200 with a roles list", async () => {
  const saved = { ...process.env };
  Object.assign(process.env, ENV);
  try {
    const context = { log: { error() {} } };
    await getRoles(context, { body: user(g(ADMIN)) });
    assert.equal(context.res.status, 200);
    assert.deepEqual(context.res.body, { roles: ["admin"] });
    await getRoles(context, { body: null });
    assert.deepEqual(context.res.body, { roles: ["diag_no_groups"] });
    await getRoles(context, { body: JSON.stringify(user(g(ADMIN))) });
    assert.deepEqual(context.res.body, { roles: ["admin"] });
    await getRoles(context, { body: Buffer.from(JSON.stringify(user(g(MEMBER)))) });
    assert.deepEqual(context.res.body, { roles: ["member"] });
    await getRoles(context, { body: "not json" });
    assert.deepEqual(context.res.body, { roles: ["diag_no_groups"] });
  } finally {
    for (const k of Object.keys(ENV)) if (!(k in saved)) delete process.env[k];
  }
});
