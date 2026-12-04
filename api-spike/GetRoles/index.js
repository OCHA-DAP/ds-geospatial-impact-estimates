// Roles function for Entra ID sign-in (auth.rolesSource in provider-site/staticwebapp.config.json).
// Static Web Apps calls it once after each Entra sign-in, with the claims from the ID token, and
// gives the user the roles it returns. It cannot be called from outside once rolesSource is set.
//
// A role is given only when the user's group claim contains the group ID held in an application
// setting. Anything else (no setting, no group claim, too many groups) gives no access role.
// The diag_* roles carry no access; they show up in userRoles at /.auth/me, so a failed test can
// be read there without logs.
const GROUP_CLAIMS = new Set(["groups", "http://schemas.microsoft.com/ws/2008/06/identity/claims/groups"]);

function claimValues(claims, types) {
  return (Array.isArray(claims) ? claims : [])
    .filter((c) => c && types.has(c.typ) && typeof c.val === "string")
    .map((c) => c.val.toLowerCase());
}

// Entra leaves out the group list when a user is in too many groups ("overage"): the token then
// has _claim_names pointing at groups, or hasgroups=true.
function hasOverage(claims) {
  return (Array.isArray(claims) ? claims : []).some((c) => c && (
    (c.typ === "_claim_names" && String(c.val).includes("groups")) ||
    c.typ === "hasgroups" || String(c.typ).endsWith("/claims/hasgroups")));
}

function rolesFor(principal, env) {
  const claims = principal && principal.claims;
  const groups = new Set(claimValues(claims, GROUP_CLAIMS));
  const roles = [];
  const mapping = [["admin", env.ENTRA_ADMIN_GROUP_ID], ["member", env.ENTRA_MEMBER_GROUP_ID]];
  if (!mapping.some(([, id]) => id)) roles.push("diag_no_config");
  for (const [role, id] of mapping) if (id && groups.has(id.trim().toLowerCase())) roles.push(role);
  if (groups.size === 0) roles.push(hasOverage(claims) ? "diag_overage" : "diag_no_groups");
  return roles;
}

module.exports = async function (context, req) {
  let roles;
  try { roles = rolesFor(req.body || {}, process.env); }
  catch (e) { context.log.error(e); roles = ["diag_error"]; }
  context.res = { status: 200, headers: { "Content-Type": "application/json" }, body: { roles } };
};
module.exports.rolesFor = rolesFor;
