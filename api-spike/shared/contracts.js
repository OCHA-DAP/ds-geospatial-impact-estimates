const lib = require("./lib");
// An organisation's data contract: its answers to questions 2 to 4 of the form, kept so that its
// deliveries start from them (ADR-0052, ADR-0054). It is a setting of the organisation, changed
// in place, and its record is one per organisation:
//   _contracts/<organisation>.json -> { organisation, contract: { typed, damage, analysed } | null,
//     version, recorded_at, recorded_by, recorded_as,
//     earlier: [{ contract, recorded_at, recorded_by, recorded_as }, ...] }
// `version` counts the saves, from 1. A page says which version it was showing when it saves.
// `contract` is null when it was removed: the folder's key cannot delete, and the record keeps
// who removed it and when. `recorded_as` says whether the saver acted as a "member" of the
// organisation or as the "review team", as it was at the time. `earlier` is what each save
// replaced, oldest first, so that a contract changed by mistake can be put back by hand. It is a
// record of its own, not part of the organisation's: registration rewrites that record when an
// organisation is edited.
const PREFIX = "_contracts";
const KEPT = 20; // how many earlier versions stay in the record
const AS = ["member", "review team"];
const rel = (slug) => `${PREFIX}/${slug}.json`;

// The record is there and cannot be read as a contract. Never "no contract", and never something
// a save may write over: only someone with the storage can repair it.
class Unreadable extends Error {}

// What a contract holds, as far as this file can tell without the form's rules: the eight answers
// as text, and a way of stating the damage and the analysed buildings that the pages know.
const TYPED = ["column", "kind", "damaged", "not_damaged", "not_assessed", "when", "threshold", "analysed"];
const DAMAGE = ["every_row", "values", "threshold"], ANALYSED = ["area_file", "rows", "not_stated"];
const isContract = (c) => Boolean(c && c.typed && c.damage && c.analysed) && TYPED.every((f) => typeof c.typed[f] === "string")
  && DAMAGE.includes(c.damage.mode) && ANALYSED.includes(c.analysed.mode);

// Which version a record is: 0 when there is none, and 1 for a record made before versions were counted.
const versionOf = (rec) => (rec ? (Number.isInteger(rec.version) ? rec.version : 1) : 0);

// An organisation's record with the storage version it was read at, or null when none was ever saved.
async function read(slug) {
  const got = await lib.getJsonWithEtag(rel(slug));
  if (!got) return null;
  const rec = got.value;
  const shaped = rec && rec.organisation === slug && "contract" in rec && (rec.contract === null || isContract(rec.contract))
    && (rec.earlier === undefined || Array.isArray(rec.earlier)); // a record made before earlier versions were kept has none
  if (!shaped) throw new Unreadable(`${rel(slug)} is malformed: expected { organisation: "${slug}", contract: { typed, damage, analysed } or null }`);
  return got;
}

// Save `contract` as the organisation's (null removes it), by the address `by`, acting `as` a
// member of it or as the review team. Returns { saved: true, record }, where `record` is the
// record as it is afterwards (null when there is none), or { saved: false, why, record } when
// nothing was written:
//   "changed"   it is not the contract the saver was looking at. `seen` is the version their page
//               showed, 0 when it showed none; leave it out to save over whatever is there.
//   "conflict"  someone else saved at the same moment: only the version read here is replaced.
// Saving what is already there, or removing where there is none, writes nothing. It is not a
// change, and it would use up a place in `earlier` or leave a record saying "removed" when
// nothing ever was.
async function save(slug, contract, by, { as, seen } = {}) {
  if (!AS.includes(as)) throw new Error(`a contract is saved as one of: ${AS.join(", ")}`);
  const current = await read(slug);
  const was = current ? current.value : null;
  if (seen !== undefined && versionOf(was) !== seen) return { saved: false, why: "changed", record: was };
  if (was ? JSON.stringify(was.contract) === JSON.stringify(contract) : contract === null) return { saved: true, record: was };
  const kept = was ? { contract: was.contract, recorded_at: was.recorded_at, recorded_by: was.recorded_by, ...(was.recorded_as ? { recorded_as: was.recorded_as } : {}) } : null;
  const record = { organisation: slug, contract, version: versionOf(was) + 1, recorded_at: new Date().toISOString(), recorded_by: by, recorded_as: as,
    earlier: kept ? [...(was.earlier || []), kept].slice(-KEPT) : [] };
  return (await lib.putJsonIf(rel(slug), record, current ? current.etag : null)) ? { saved: true, record } : { saved: false, why: "conflict", record: was };
}

module.exports = { PREFIX, KEPT, Unreadable, rel, read, save, versionOf };
