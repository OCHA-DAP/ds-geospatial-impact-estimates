// Secrets are the Static Web App's application settings, which reach the managed Function as
// environment variables (set with `az staticwebapp appsettings set`; copied to preview
// environments too). Nothing is bundled with the code. This is the seam: swapping the secret
// store later means changing this one function.
const crypto = require("crypto");

const SETTINGS = { listmonk_base_url: "LISTMONK_BASE_URL", listmonk_user: "LISTMONK_USER", listmonk_key: "LISTMONK_KEY",
  listmonk_manage_user: "LISTMONK_MANAGE_USER", listmonk_manage_key: "LISTMONK_MANAGE_KEY", signing_secret: "SIGNING_SECRET", blob_sas: "BLOB_SAS" };
let SECRETS = null;
function secrets() {
  if (SECRETS) return SECRETS;
  const s = {}, missing = [];
  for (const [k, name] of Object.entries(SETTINGS)) { if (process.env[name]) s[k] = process.env[name]; else missing.push(name); }
  if (missing.length) throw new Error(`application setting(s) not set on the Static Web App: ${missing.join(", ")}`);
  s.blob_sas = s.blob_sas.replace(/^\?/, ""); // team SAS values carry a leading ?
  SECRETS = s;
  return SECRETS;
}

// Listmonk is a mail relay only. The allowlist is the registry on blob (organisation records plus
// a per-address index); no Listmonk list is consulted. A subscriber record still has to exist for
// the transactional endpoint to deliver, so sign-up creates one, on no list, tagged for cleanup.
const TEMPLATE_ID = 12; // base_transactional, renders .Tx.Data.content
const SUBSCRIBER_TAG = { source: "damage-platform-spike" };
const LINK_TTL_S = 15 * 60;
const SESSION_TTL_S = 30 * 24 * 3600;
const COOKIE = "spike_session";
// The directory-scoped SAS covers exactly this folder, so organisation records live under it too.
const BLOB_DIR = "https://imb0chd0dev.blob.core.windows.net/projects/ds-geospatial-impact-estimates/spike/submissions";
const BLOB_REL = "projects/ds-geospatial-impact-estimates/spike/submissions";
const ORG_PREFIX = "_organisations";
const CONTACT_PREFIX = "_contacts"; // <sha256(email)>.json -> { email, slug }
// Review gate. A decision is written beside the delivery, never into it: the delivery record stays
// exactly as the provider sent it.
const REVIEW_PREFIX = "_reviews"; // _reviews/<delivery path> -> { delivery, decisions: [{ status, by, at, note }] }
const REVIEWERS_REL = "_reviewers.json"; // { reviewers: [address, ...] }; edited by the operator, no API route writes it
const REVIEW_STATUSES = ["accepted", "returned"]; // a delivery with no decision yet is "submitted"
// A delivery record's path under the folder, exactly as submit writes it:
// <date>/<slug>_<event>_<timestamp>.json. Nothing else may be named in a review.
const DELIVERY_REL = /^\d{4}-\d{2}-\d{2}\/[a-z0-9][a-z0-9_-]{0,140}_\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}-\d{3}Z\.json$/;
const ORG_TYPES = ["UN agency", "NGO", "academic", "private sector", "government", "network"];
const LICENCES = ["CC BY", "CC BY-SA", "ODbL", "terms", "restricted"];
const SLUG = /^[a-z0-9][a-z0-9_-]{0,63}$/;

function b64u(buf) { return Buffer.from(buf).toString("base64url"); }
function sign(payloadB64) {
  return crypto.createHmac("sha256", secrets().signing_secret).update(payloadB64).digest("base64url");
}
// Every token carries its kind ("link" = 15-minute emailed token, "session" = 30-day cookie) and
// verify() demands the kind the caller expects, so one can never be presented as the other.
function mint(typ, claims, ttl) {
  const now = Math.floor(Date.now() / 1000);
  const p = b64u(JSON.stringify({ typ, ...claims, iat: now, exp: now + ttl, nonce: crypto.randomBytes(8).toString("hex") }));
  return `${p}.${sign(p)}`;
}
function verify(token, typ) {
  if (typeof token !== "string" || !token.includes(".")) return null;
  const [p, sig] = token.split(".");
  const want = sign(p);
  if (sig.length !== want.length || !crypto.timingSafeEqual(Buffer.from(sig), Buffer.from(want))) return null;
  let claims;
  try { claims = JSON.parse(Buffer.from(p, "base64url").toString("utf8")); } catch { return null; }
  if (!claims.exp || claims.exp * 1000 < Date.now()) return null;
  if (claims.typ !== typ) return null;
  return claims;
}

// Two Listmonk credentials: the sender key (look up subscribers, send mail) is used everywhere;
// the manage key (create and update subscribers) only by sign-up.
function basic(user, key) { return "Basic " + Buffer.from(`${user}:${key}`).toString("base64"); }
function authHeader() { const s = secrets(); return basic(s.listmonk_user, s.listmonk_key); }
function manageAuthHeader() { const s = secrets(); return basic(s.listmonk_manage_user, s.listmonk_manage_key); }

// The subscriber record for an address, or null. Exact, case-insensitive match on the email.
async function findSubscriber(email) {
  // 'search' (plain text), not 'query' (SQL): the sender key lacks subscribers:sql_query.
  const u = new URL(`${secrets().listmonk_base_url}/subscribers`);
  u.searchParams.set("search", email); u.searchParams.set("per_page", "50");
  const r = await fetch(u, { headers: { Authorization: authHeader() } });
  if (!r.ok) throw new Error(`Listmonk subscriber lookup failed: HTTP ${r.status}`);
  return (await r.json()).data.results.find((h) => h.email.toLowerCase() === email.toLowerCase()) || null;
}
// Make sure Listmonk can deliver to this address: create the subscriber record if it is missing.
// No list membership; the record exists only so /tx accepts the address.
async function ensureSubscriber(email, name) {
  const existing = await findSubscriber(email);
  if (existing) return "exists";
  const r = await fetch(`${secrets().listmonk_base_url}/subscribers`, { method: "POST",
    headers: { Authorization: manageAuthHeader(), "Content-Type": "application/json" },
    body: JSON.stringify({ email, name, status: "enabled", lists: [], attribs: SUBSCRIBER_TAG, preconfirm_subscriptions: true }) });
  if (r.status === 409) return "exists"; // Listmonk has the address already (its search missed it: see findSubscriber); the relay can deliver, which is all we need
  if (!r.ok) throw new Error(`Listmonk subscriber create failed: HTTP ${r.status} ${(await r.text()).slice(0, 200)}`);
  return "created";
}
// The registry: who may sign in and which organisation they belong to. Null when the address is
// not registered. A read failure throws; callers must not treat it as "not registered".
function contactRel(email) { return `${CONTACT_PREFIX}/${crypto.createHash("sha256").update(email.toLowerCase()).digest("hex")}.json`; }
function orgRel(slug) { return `${ORG_PREFIX}/${slug}.json`; }
// An organisation has members; the registrant is the first. The per-address index points at the
// organisation, and the organisation record's member list is the authority (an index left behind
// after a removal does not sign anyone in).
// Records written before members existed (2026-11-23 afternoon) carry only `contact`; they read
// as an organisation whose sole member is that contact. Writers normalise before saving.
// An organisation linked to HDX has no members here, whatever its record lists: its members
// come from HDX (ADR-0061), and anyone it listed before it was linked is neither counted nor shown.
function membersOf(rec) {
  if (!rec) return [];
  if (hdxLink(rec) !== null) return [];
  if (Array.isArray(rec.members)) return rec.members;
  return rec.contact ? [{ email: String(rec.contact).toLowerCase(), name: rec.contact_name || "", added_at: rec.registered_at || null, added_by: "registration" }] : [];
}
function memberOf(rec, email) {
  return membersOf(rec).some((m) => String(m.email).toLowerCase() === email.toLowerCase());
}
// Membership through HDX (ADR-0061). For an organisation on our list, HDX says who belongs to it.
// This API holds no HDX key and never talks to HDX. It reads two kinds of record from the
// registry folder, and writes neither:
//   _hdx_organisations.json      { organisations: [key, ...] }: our list of provider
//                                organisations, edited by the operator
//   _hdx_members/<key>.json      { organisation, hdx_organisation, source, fetched_at,
//                                fingerprints: [...] }: our copy of that organisation's members,
//                                made by pipelines/hdx_members.py
// A fingerprint is HDX's `email_hash`: MD5 of the address, trimmed and lower-cased. The copy holds
// nothing else about anyone. Neither a fingerprint nor an address is ever put in an error or a
// log line here: an error names the record and what is wrong with it.
const HDX_LIST_REL = "_hdx_organisations.json";
const HDX_MEMBERS_PREFIX = "_hdx_members";
const HDX_SOURCES = ["fixture", "hdx-dev", "hdx-prod"]; // made-up members, HDX's development copy, HDX itself
const MAX_HDX_MEMBERS = 2000;
const FINGERPRINT = /^[0-9a-f]{32}$/;
const HDX_NAME = /^[a-z0-9][a-z0-9_-]{1,99}$/; // an organisation's name (its id) on HDX
const MOMENT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/;
function fingerprint(email) { return crypto.createHash("md5").update(String(email).trim().toLowerCase()).digest("hex"); }
function hdxMembersRel(slug) { return `${HDX_MEMBERS_PREFIX}/${slug}.json`; }
// The HDX organisation a record is linked to, or null for an organisation whose members are in
// the registry. A record that carries `hdx` at all is linked: one whose link is malformed throws,
// and is never read as an ordinary organisation that anyone may ask to join.
function hdxLink(rec) {
  if (!rec || rec.hdx === undefined) return null;
  if (!rec.hdx || typeof rec.hdx !== "object" || typeof rec.hdx.organisation !== "string" || !HDX_NAME.test(rec.hdx.organisation)) {
    throw new Error(`the record of ${rec.organisation ? rec.organisation.slug : "an organisation"} is malformed: "hdx" must be { organisation: <its name on HDX> }`);
  }
  return rec.hdx.organisation;
}
// Our list of provider organisations. No file means none is listed: a state, not an error. A
// file that does not have the expected shape throws, so a broken list never reads as "none".
async function hdxOrganisations() {
  const d = await getJson(HDX_LIST_REL);
  if (d === null) return [];
  const list = d && !Array.isArray(d) ? d.organisations : null;
  if (!Array.isArray(list) || list.some((k) => typeof k !== "string" || !SLUG.test(k)) || new Set(list).size !== list.length) {
    throw new Error(`${HDX_LIST_REL} is malformed: expected { "organisations": [key, ...] }, each an organisation's key, listed once`);
  }
  return list;
}
// Our copy of a listed organisation's members. A listed organisation with no copy, or with one
// that is not shaped like a copy, throws: it is never read as an organisation with no members.
async function hdxMembers(slug) {
  const rel = hdxMembersRel(slug);
  const c = await getJson(rel);
  if (c === null) throw new Error(`${rel} is missing: ${slug} is on the list of provider organisations, but no copy of its members has been made`);
  const bad = (why) => new Error(`${rel} is malformed: ${why}`);
  if (!c || typeof c !== "object" || Array.isArray(c)) throw bad("it is not a record");
  if (c.organisation !== slug) throw bad(`it is not the copy for ${slug}`);
  if (typeof c.hdx_organisation !== "string" || !HDX_NAME.test(c.hdx_organisation)) throw bad("hdx_organisation is not an organisation's name on HDX");
  if (!HDX_SOURCES.includes(c.source)) throw bad(`source must be one of: ${HDX_SOURCES.join(", ")}`);
  if (typeof c.fetched_at !== "string" || !MOMENT.test(c.fetched_at)) throw bad("fetched_at must be a moment like 2026-12-23T10:00:00Z");
  if (!Array.isArray(c.fingerprints) || c.fingerprints.length > MAX_HDX_MEMBERS) throw bad(`fingerprints must be a list of at most ${MAX_HDX_MEMBERS}`);
  const odd = c.fingerprints.findIndex((f) => typeof f !== "string" || !FINGERPRINT.test(f));
  if (odd !== -1) throw bad(`fingerprint ${odd + 1} of ${c.fingerprints.length} is not 32 lower-case hex characters`);
  return c;
}
// The listed organisation HDX has this address in: { rec, copy }, or null when it is in none.
// An address belongs to one organisation, so one that HDX has in two listed organisations throws
// (`code: "hdx_several"`). The error's words name no organisation, because they can reach a
// browser; `organisations` holds their keys for the log. The organisation's record must be linked to the same HDX organisation
// its copy was made from: a copy fetched for the wrong organisation lets nobody in.
async function hdxOrganisationFor(email) {
  const listed = await hdxOrganisations();
  if (!listed.length) return null;
  const print = fingerprint(email);
  const found = (await Promise.all(listed.map(hdxMembers))).filter((c) => c.fingerprints.includes(print));
  if (!found.length) return null;
  if (found.length > 1) {
    const e = new Error(`an address is a member of ${found.length} listed organisations on HDX, and an address belongs to one`);
    e.code = "hdx_several";
    e.organisations = found.map((c) => c.organisation);
    throw e;
  }
  const copy = found[0];
  const rec = await getJson(orgRel(copy.organisation));
  if (!rec || !rec.organisation || rec.organisation.slug !== copy.organisation || hdxLink(rec) !== copy.hdx_organisation) {
    throw new Error(`registry inconsistent: ${copy.organisation} is on the list of provider organisations, but its record is missing or is not linked to the HDX organisation its copy of members was made from`);
  }
  return { rec, copy };
}
// HDX decides first. An address HDX has in a listed organisation belongs to that organisation,
// whatever the registry says: registering it into another organisation moves nobody. And a listed
// organisation's members come from HDX only, so an entry in its own record lets nobody in.
async function registryFor(email) {
  const viaHdx = await hdxOrganisationFor(email);
  if (viaHdx) return viaHdx.rec;
  const idx = await getJson(contactRel(email));
  if (!idx || !SLUG.test(idx.slug || "")) return null;
  const rec = await getJson(orgRel(idx.slug));
  if (!rec) throw new Error(`registry inconsistent: contact index points at ${idx.slug} but that organisation record is missing`);
  if (hdxLink(rec) !== null) return null;
  return memberOf(rec, email) ? rec : null;
}
// One member's record (name etc.) from an organisation record.
function memberEntry(rec, email) {
  return membersOf(rec).find((m) => String(m.email).toLowerCase() === email.toLowerCase()) || null;
}
// Who has been removed from an organisation (ADR-0056): [{ email, removed_at, removed_by, ... }],
// oldest first. None is a record with no `removed`. One that is not shaped like this throws: it
// is never read as "nobody was removed", and never written over.
function removedOf(rec) {
  if (!rec || rec.removed === undefined) return [];
  if (!Array.isArray(rec.removed) || rec.removed.some((r) => !r || typeof r.email !== "string" || typeof r.removed_at !== "string")) {
    throw new Error(`the record of ${rec.organisation ? rec.organisation.slug : "an organisation"} is malformed: "removed" must be a list of { email, removed_at, removed_by }`);
  }
  return rec.removed;
}
// A member now, or one removed since.
function wasMember(rec, email) {
  return memberOf(rec, email) || removedOf(rec).some((r) => r.email.toLowerCase() === email.toLowerCase());
}
// The requests to join that still count. Someone who is a member by now is not waiting, and a
// request made before its address was last removed from the organisation was answered by that
// removal: they ask again (ADR-0056).
function stillWaiting(rec, waiting) {
  const removed = removedOf(rec);
  const lastRemoved = (email) => removed.filter((r) => r.email.toLowerCase() === email.toLowerCase())
    .reduce((at, r) => (r.removed_at > at ? r.removed_at : at), "");
  return waiting.filter((w) => !memberOf(rec, w.email) && !(String(w.asked_at || "") < lastRemoved(w.email)));
}
const maskEmail = (e) => String(e).replace(/^(.)[^@]*(@.*)$/, "$1***$2");
async function sendLink(email, link, intro, subject) {
  // Invariant: exactly one recipient, the address this request is about. Only the singular
  // `subscriber_email` field of the transactional endpoint is ever used; never `subscriber_emails`,
  // `subscriber_ids` or a campaign.
  if (typeof email !== "string" || !email.includes("@") || email.includes(",")) throw new Error("sendLink needs exactly one address");
  const content = `
<p>${intro || "You asked for a sign-in link to the <b>damage analysis submission form</b>."}</p>
<p style="margin:24px 0"><a href="${link}" style="background:#1862d8;color:#fff;padding:12px 18px;text-decoration:none;font-weight:600">Open the form</a></p>
<p>The link works for ${LINK_TTL_S / 60} minutes and signs in the browser it is opened in. After that you stay signed in on that device for the rest of the activation.</p>
<p style="color:#5e6a6b;font-size:13px">If you did not request this, ignore it; nothing happens unless the link is opened. Your address received it because it is on the provider list. This is a test of the next-event platform's sign-in.</p>`;
  const r = await fetch(`${secrets().listmonk_base_url}/tx`, {
    method: "POST", headers: { Authorization: authHeader(), "Content-Type": "application/json" },
    body: JSON.stringify({ subscriber_email: email, template_id: TEMPLATE_ID, content_type: "html",
      subject: subject || "[test] Your sign-in link for the damage analysis submission form", data: { content } }),
  });
  if (!r.ok) throw new Error(`Listmonk tx send failed: HTTP ${r.status} ${(await r.text()).slice(0, 200)}`);
}
// A plain transactional email to one address (no sign-in link). Same single-recipient rule.
async function sendNote(email, subject, html) {
  if (typeof email !== "string" || !email.includes("@") || email.includes(",")) throw new Error("sendNote needs exactly one address");
  const r = await fetch(`${secrets().listmonk_base_url}/tx`, {
    method: "POST", headers: { Authorization: authHeader(), "Content-Type": "application/json" },
    body: JSON.stringify({ subscriber_email: email, template_id: TEMPLATE_ID, content_type: "html", subject, data: { content: html } }),
  });
  if (!r.ok) throw new Error(`Listmonk tx send failed: HTTP ${r.status} ${(await r.text()).slice(0, 200)}`);
}
const escHtml = (v) => String(v).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
function linkFor(req, email) {
  return `${origin(req)}/api/redeem?t=${mint("link", { email }, LINK_TTL_S)}`;
}

// Blob helpers for the spike folder. `rel` is a path under the folder; callers build it from
// validated values only, because the SAS allows writes anywhere inside the folder.
function blobHeaders(extra) { return { "x-ms-version": "2021-08-06", ...(extra || {}) }; }
async function putJson(rel, obj) {
  const r = await fetch(`${BLOB_DIR}/${rel}?${secrets().blob_sas}`, { method: "PUT",
    headers: blobHeaders({ "x-ms-blob-type": "BlockBlob", "Content-Type": "application/json" }), body: JSON.stringify(obj, null, 2) });
  if (!r.ok) throw new Error(`blob write failed for ${rel}: HTTP ${r.status} ${(await r.text()).slice(0, 300)}`);
  return `${BLOB_REL}/${rel}`;
}
// Parsed JSON, or null when the blob does not exist. Any other failure throws.
async function getJson(rel) {
  const r = await fetch(`${BLOB_DIR}/${rel}?${secrets().blob_sas}`, { headers: blobHeaders() });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`blob read failed for ${rel}: HTTP ${r.status}`);
  return r.json();
}
async function listBlobs() {
  const u = `https://imb0chd0dev.blob.core.windows.net/projects?restype=container&comp=list&prefix=ds-geospatial-impact-estimates/spike/submissions/&${secrets().blob_sas}`;
  const r = await fetch(u, { headers: blobHeaders() });
  if (!r.ok) throw new Error(`blob listing failed: HTTP ${r.status}`);
  const xml = await r.text();
  // Storage returns a listing in pages and names the next page in <NextMarker>. This function
  // reads one page. A longer folder must stop here: carrying on would show pages with deliveries
  // missing, and nothing would say so.
  if (/<NextMarker>[^<]+<\/NextMarker>/.test(xml)) throw new Error("the registry folder holds more records than one listing returns; the listing has to be read in pages before any page can be trusted");
  return [...xml.matchAll(/<Blob><Name>([^<]+)<\/Name>.*?<Last-Modified>([^<]+)<\/Last-Modified>.*?<Content-Length>(\d+)<\/Content-Length>/gs)].map((m) => ({ name: m[1], modified: m[2], bytes: Number(m[3]) }));
}
// Parsed JSON with the version it was read at, or null when the blob does not exist.
async function getJsonWithEtag(rel) {
  const r = await fetch(`${BLOB_DIR}/${rel}?${secrets().blob_sas}`, { headers: blobHeaders() });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`blob read failed for ${rel}: HTTP ${r.status}`);
  return { value: await r.json(), etag: r.headers.get("etag") };
}
// Conditional write. `etag` replaces only the version that was read; without it the write creates
// and refuses to overwrite. Returns false when someone else wrote first; any other failure throws.
async function putJsonIf(rel, obj, etag) {
  const r = await fetch(`${BLOB_DIR}/${rel}?${secrets().blob_sas}`, { method: "PUT",
    headers: blobHeaders({ "x-ms-blob-type": "BlockBlob", "Content-Type": "application/json", ...(etag ? { "If-Match": etag } : { "If-None-Match": "*" }) }),
    body: JSON.stringify(obj, null, 2) });
  if (r.status === 412 || r.status === 409) return false;
  if (!r.ok) throw new Error(`blob write failed for ${rel}: HTTP ${r.status} ${(await r.text()).slice(0, 300)}`);
  return true;
}
// People who asked to join an organisation and wait for one of its members to let them in:
// _joins/<organisation>.json -> { organisation, waiting: [{ email, name, asked_at }] }.
// A record of its own, never the organisation's: asking is open to anyone, and nothing that
// anyone can do without signing in may write the record that decides who signs in.
const JOIN_PREFIX = "_joins";
const MAX_WAITING = 20; // per organisation: anyone can add a request, so the list has an end
function joinRel(slug) { return `${JOIN_PREFIX}/${slug}.json`; }
// An organisation's requests with the version they were read at, so that a write replaces only
// what was read. No record means nobody has asked: { value, etag: null }. A record that is not
// shaped like one throws, so a broken list never reads as "nobody is waiting".
async function joinRequests(slug) {
  const got = await getJsonWithEtag(joinRel(slug));
  if (!got) return { value: { organisation: slug, waiting: [] }, etag: null };
  const v = got.value;
  if (!v || v.organisation !== slug || !Array.isArray(v.waiting) || v.waiting.some((w) => !w || typeof w.email !== "string")) {
    throw new Error(`${joinRel(slug)} is malformed: expected { organisation: "${slug}", waiting: [{ email, name, asked_at }, ...] }`);
  }
  return got;
}
// Who may review. No file means nobody may: a state, not an error. A file that cannot be read
// or does not have the expected shape throws, so a broken allow-list never reads as "nobody".
async function reviewers() {
  const d = await getJson(REVIEWERS_REL);
  if (d === null) return [];
  if (!d || !Array.isArray(d.reviewers) || d.reviewers.some((e) => typeof e !== "string")) {
    throw new Error(`${REVIEWERS_REL} is malformed: expected { "reviewers": [address, ...] }`);
  }
  return d.reviewers.map((e) => e.trim().toLowerCase());
}
async function isReviewer(email) { return (await reviewers()).includes(String(email).toLowerCase()); }
function reviewRel(deliveryRel) { return `${REVIEW_PREFIX}/${deliveryRel}`; }
// Where the delivery job has got to with a delivery. The job (pipelines/delivery_job.py) writes
// _states/<delivery path> -> { delivery, states: [{ state, at, run, reason? }, ...] } and only
// appends to it; this API only reads it. The last entry is the delivery's state.
const STATE_PREFIX = "_states";
function stateRel(deliveryRel) { return `${STATE_PREFIX}/${deliveryRel}`; }
// What a page is told: null when the job has not taken the delivery, else the last state. A
// record that is not shaped like one throws, so a broken record never reads as "not taken yet".
// A reason written for the provider (the file could not be read, an answer does not fit) goes to
// everyone. The reason of an error of ours goes to reviewers only.
const PROVIDER_REASONS = ["could_not_be_read", "could_not_be_processed"];
function processingState(rec, forReviewer) {
  if (rec === null) return null;
  const s = rec && Array.isArray(rec.states) && rec.states.length ? rec.states[rec.states.length - 1] : null;
  if (!s || typeof s.state !== "string") throw new Error("the delivery's state record is malformed: expected { states: [{ state, at }, ...] }");
  return { state: s.state, at: s.at, ...(s.reason && (forReviewer || PROVIDER_REASONS.includes(s.state)) ? { reason: s.reason } : {}) };
}
// What a provider is told about a delivery's review: the last decision, without the reviewer's address.
function reviewState(rec) {
  const d = rec && Array.isArray(rec.decisions) && rec.decisions.length ? rec.decisions[rec.decisions.length - 1] : null;
  return d ? { status: d.status, at: d.at, note: d.note || "" } : { status: "submitted" };
}

function readCookie(req) {
  const raw = req.headers && (req.headers.cookie || req.headers.Cookie);
  if (!raw) return null;
  for (const part of raw.split(";")) {
    const [k, ...v] = part.trim().split("=");
    if (k === COOKIE) return v.join("=");
  }
  return null;
}
function sessionFrom(req) {
  const c = readCookie(req);
  return c ? verify(c, "session") : null;
}
function setCookie(value, maxAge) {
  return `${COOKIE}=${value}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${maxAge}`;
}
// Hosts an emailed link may point at: the CDA submission app's generated hostname, its PR
// previews (numeric suffix), and its custom domain, with or without the datascience label.
// Static Web Apps overwrites x-ms-original-url itself (verified: a client-supplied value is
// replaced), so this allowlist is defence in depth, not the only barrier.
const SITE_HOST = /^(witty-pond-0f3e2c70f(-\d+)?(\.[a-z0-9]+)*\.azurestaticapps\.net|cda-submission-test(\.datascience)?\.unocha\.org)$/;
function origin(req) {
  // Inside a managed Function the Host header is the Function app's internal
  // <guid>.azurewebsites.net, which must never appear in an emailed link (Safe Browsing flags it
  // wholesale). Static Web Apps forwards the original URL; use that or refuse.
  const h = req.headers || {};
  const orig = h["x-ms-original-url"] || h["X-MS-ORIGINAL-URL"];
  if (!orig) throw new Error("x-ms-original-url missing: not behind Static Web Apps; refusing to build a link");
  const u = new URL(orig);
  if (u.protocol !== "https:" || !SITE_HOST.test(u.hostname)) throw new Error(`refusing to build a link for host ${u.hostname}: not this site`);
  return u.origin;
}
function json(context, status, body, extraHeaders) {
  context.res = { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store", ...(extraHeaders || {}) }, body };
}
// Best-effort per-instance throttle: one action per key per minute. Resets on cold start.
const recent = new Map();
function throttled(key) {
  const last = recent.get(key) || 0;
  if (Date.now() - last < 60_000) return true;
  recent.set(key, Date.now());
  return false;
}
function clientIp(req) {
  const h = req.headers || {};
  return String(h["x-forwarded-for"] || h["X-Forwarded-For"] || "").split(",")[0].trim() || "unknown";
}

// Wrap a handler so an unexpected throw becomes a JSON 500 instead of an empty response.
function guarded(fn) {
  return async function (context, req) {
    try { await fn(context, req); }
    catch (e) {
      context.log.error(e);
      json(context, 500, { ok: false, message: `Function error: ${e.message}` });
    }
  };
}
module.exports = { LINK_TTL_S, SESSION_TTL_S, BLOB_REL, ORG_PREFIX, CONTACT_PREFIX, ORG_TYPES, LICENCES, SLUG, secrets, mint, verify,
  findSubscriber, ensureSubscriber, registryFor, membersOf, memberOf, memberEntry, removedOf, wasMember, stillWaiting, maskEmail, contactRel, orgRel, sendLink, sendNote, escHtml, linkFor, putJson, getJson, listBlobs,
  REVIEW_PREFIX, REVIEWERS_REL, REVIEW_STATUSES, DELIVERY_REL, getJsonWithEtag, putJsonIf, reviewers, isReviewer, reviewRel, reviewState,
  JOIN_PREFIX, MAX_WAITING, joinRel, joinRequests,
  HDX_LIST_REL, HDX_MEMBERS_PREFIX, fingerprint, hdxLink, hdxOrganisations, hdxMembers, hdxOrganisationFor,
  STATE_PREFIX, stateRel, processingState,
  sessionFrom, setCookie, origin, json, throttled, clientIp, guarded };
