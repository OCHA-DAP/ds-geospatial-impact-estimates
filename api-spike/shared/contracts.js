const lib = require("./lib");
// An organisation's data contract: its answers to questions 2 to 4 of the form, kept so that its
// deliveries start from them (ADR-0052, ADR-0054). It is a setting of the organisation, changed
// in place, and its record is one per organisation:
//   _contracts/<organisation>.json -> { organisation, contract: { typed, damage, analysed } | null,
//     recorded_at, recorded_by, earlier: [{ contract, recorded_at, recorded_by }, ...] }
// `contract` is null when it was removed: the folder's key cannot delete, and the record keeps
// who removed it and when. `earlier` is what each save replaced, oldest first, so that a contract
// changed by mistake can be put back by hand. It is a record of its own, not part of the
// organisation's: registration rewrites that record when an organisation is edited.
const PREFIX = "_contracts";
const KEPT = 20; // how many earlier versions stay in the record
const rel = (slug) => `${PREFIX}/${slug}.json`;

// An organisation's record with the version it was read at, or null when none was ever saved.
// A record that is not shaped like one throws: a broken record must never read as "no contract".
async function read(slug) {
  const got = await lib.getJsonWithEtag(rel(slug));
  if (!got) return null;
  const rec = got.value, c = rec && rec.contract;
  const shaped = rec && rec.organisation === slug && "contract" in rec && (c === null || (c && c.typed && c.damage && c.analysed))
    && (rec.earlier === undefined || Array.isArray(rec.earlier)); // a record made before earlier versions were kept has none
  if (!shaped) throw new Error(`${rel(slug)} is malformed: expected { organisation: "${slug}", contract: { typed, damage, analysed } or null }`);
  return got;
}

// Save `contract` as the organisation's, by the address `by`; null removes it. Returns the
// record, or null when someone else saved at the same moment: only the version that was read is
// replaced, so that neither save is lost without anyone being told.
async function save(slug, contract, by) {
  const current = await read(slug);
  const was = current ? current.value : null;
  const earlier = was ? [...(was.earlier || []), { contract: was.contract, recorded_at: was.recorded_at, recorded_by: was.recorded_by }].slice(-KEPT) : [];
  const rec = { organisation: slug, contract, recorded_at: new Date().toISOString(), recorded_by: by, earlier };
  return (await lib.putJsonIf(rel(slug), rec, current ? current.etag : null)) ? rec : null;
}

module.exports = { PREFIX, KEPT, rel, read, save };
