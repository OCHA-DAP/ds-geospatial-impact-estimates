// Roles function for Entra ID sign-in (auth.rolesSource in provider-site/staticwebapp.config.json).
// Static Web Apps calls it once after each Entra sign-in, with the claims from the ID token, and
// gives the user the roles it returns. It cannot be called from outside once rolesSource is set.
//
// A role is given only when the user's group claim contains the group ID held in an application
// setting. Anything else (no setting, no group claim, too many groups) gives no access role.
// The diag_* roles carry no access; they show up in userRoles at /.auth/me, so a failed test can
// be read there without logs.
const GROUP_CLAIMS = new Set(["groups", "http://schemas.microsoft.com/ws/2008/06/identity/claims/groups"]);

const asText = (v) => (typeof v === "string" ? v : JSON.stringify(v ?? ""));
const norm = (s) => String(s).trim().toLowerCase();

// Group IDs from the claims. One claim per group is expected; a claim holding a JSON array is
// also read. Empty values are dropped.
function groupIds(claims) {
  const out = new Set();
  for (const c of Array.isArray(claims) ? claims : []) {
    if (!c || !GROUP_CLAIMS.has(c.typ)) continue;
    let vals = [c.val];
    if (Array.isArray(c.val)) vals = c.val;
    else if (typeof c.val === "string" && c.val.trim().startsWith("[")) {
      try { vals = JSON.parse(c.val); } catch (e) { vals = [c.val]; }
    }
    for (const v of Array.isArray(vals) ? vals : [vals]) {
      if (typeof v === "string" && norm(v)) out.add(norm(v));
    }
  }
  return out;
}

// Entra leaves out the group list when a user is in too many groups ("overage"): the token then
// has _claim_names pointing at groups, or hasgroups=true.
function hasOverage(claims) {
  return (Array.isArray(claims) ? claims : []).some((c) => c && (
    (c.typ === "_claim_names" && asText(c.val).includes("groups")) ||
    c.typ === "hasgroups" || String(c.typ).endsWith("/claims/hasgroups")));
}

function rolesFor(principal, env) {
  const claims = principal && principal.claims;
  const groups = groupIds(claims);
  const mapping = [["admin", env.ENTRA_ADMIN_GROUP_ID], ["member", env.ENTRA_MEMBER_GROUP_ID]]
    .map(([role, id]) => [role, norm(id || "")])
    .filter(([, id]) => id);
  const access = mapping.filter(([, id]) => groups.has(id)).map(([role]) => role);
  const diag = [];
  if (mapping.length === 0) diag.push("diag_no_config");
  if (groups.size === 0) diag.push(hasOverage(claims) ? "diag_overage" : "diag_no_groups");
  else if (access.length === 0) diag.push(`diag_groups_${groups.size}`); // groups came, none matched
  return [...access, ...diag];
}

function bodyOf(req) {
  let b = req && req.body;
  if (Buffer.isBuffer(b)) b = b.toString("utf8");
  if (typeof b === "string") { try { b = JSON.parse(b); } catch (e) { b = {}; } }
  return b && typeof b === "object" ? b : {};
}

module.exports = async function (context, req) {
  let roles;
  try { roles = rolesFor(bodyOf(req), process.env); }
  catch (e) { context.log.error(e); roles = ["diag_error"]; }
  context.res = { status: 200, headers: { "Content-Type": "application/json" }, body: { roles } };
};
module.exports.rolesFor = rolesFor;
