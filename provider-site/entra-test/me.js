// Entra ID access test: show who is signed in and which roles Static Web Apps gave them.
(async () => {
  const el = document.getElementById("me");
  if (!el) return;
  const esc = (v) => String(v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const here = location.origin + location.pathname;
  const signIn = "/.auth/login/aad?post_login_redirect_uri=" + encodeURIComponent(here);
  const signOut = "/.auth/logout?post_logout_redirect_uri=" + encodeURIComponent(location.origin + "/entra-test/");
  try {
    const r = await fetch("/.auth/me", { cache: "no-store", credentials: "same-origin" });
    const p = r.ok ? (await r.json()).clientPrincipal : null;
    if (!p) {
      el.innerHTML = `Not signed in. <a href="${esc(signIn)}">Sign in</a>`;
      return;
    }
    sessionStorage.removeItem("entraTestSignin"); // signed in: the sign-in page may send the user again
    const roles = (p.userRoles || []).filter((x) => x !== "anonymous");
    el.innerHTML = `Signed in as <strong>${esc(p.userDetails || "(no name)")}</strong>. ` +
      `Roles: <code>${roles.map(esc).join(", ") || "none"}</code>. <a href="${esc(signOut)}">Sign out</a>`;
  } catch (e) {
    el.textContent = "Could not read the sign-in status.";
  }
})();
