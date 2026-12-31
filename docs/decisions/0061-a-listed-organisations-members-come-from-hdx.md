---
status: "proposed"
date: 2026-12-23
deciders: Zack Arno
---

# A listed organisation's members come from HDX, and the site holds no HDX key

## Context and Problem Statement

A provider's data is on HDX before it reaches the platform, and the people who publish it are
already members of the provider's organisation there. Today they register a second time with
us: the first person registers the organisation, and each colleague asks to join and is let in
by a member (ADR-0053), or removed by one (ADR-0056). We keep a second list of who belongs to
which organisation, and nobody checks it against HDX.

Can HDX's membership decide who signs in for a provider organisation, without the provider
site holding a key to HDX?

## Decision Drivers

* A provider should not register twice, and a person removed from an organisation on HDX
  should lose access here.
* We decide which organisations count as damage providers (decided 2026-12-22). HDX says who
  belongs to each. It does not choose the organisations.
* HDX's answer describes real people. The site is deployed from a public repository, and its
  settings are copied to every pull-request preview. A key to HDX must not sit there.
* The key HDX issues will change: a narrower one is expected. Swapping it must not touch the
  site.
* Providers who are not on HDX, and today's test organisations, must keep working.

## Considered Options

1. Keep registration and joining for everyone (ADR-0053, ADR-0056 as they are).
2. The site asks HDX at sign-in, with a key in its settings.
3. A separate step asks HDX and writes a copy of each listed organisation's members, as email
   fingerprints only, to the registry folder. The site reads the copy.

## Decision Outcome

Proposed: option 3.

* **Our list.** `_hdx_organisations.json` in the registry folder names the organisations whose
  members come from HDX. The operator edits it; no route writes it. Each has an organisation
  record carrying `hdx: { organisation: <its name on HDX> }`, also kept by the operator.
* **Our copy.** `_hdx_members/<organisation>.json` holds `organisation`, `hdx_organisation`,
  `source`, `fetched_at` and `fingerprints`. A fingerprint is HDX's `email_hash`: MD5 of the
  address, trimmed and lower-cased. Nothing else about anyone is kept. `source` is `fixture`
  (made-up members for testing), `hdx-dev` or `hdx-prod`, and the pages show it, so a test copy
  is never taken for HDX itself.
* **The fetch step** (`pipelines/hdx_members.py`, `src/gie/hdx_members.py`) is the only code
  that talks to HDX. It makes one request for an organisation with its users, an answer that
  carries no readable address, keeps the fingerprints of active members who are not HDX
  sysadmins, and drops the rest. It never follows a redirect, and its errors repeat nothing
  HDX wrote. It refuses to write a copy anywhere git would track.
* **Sign-in.** The site makes the fingerprint of the typed address and looks for it in the
  copies. HDX decides first: an address found there belongs to that organisation whatever the
  registry says, and a listed organisation's own member list lets nobody in. The emailed link
  still proves the person controls the mailbox. The order was confirmed on 2026-12-23.
* **Beside, not instead.** An organisation that is not listed keeps ADR-0053 and ADR-0056
  unchanged. For a listed one, asking to join, letting in, removing and editing the record
  through registration are refused, and anyone its record listed before it was linked is
  neither counted nor shown.
* **Only a session is told.** Registration and asking to join are open to anyone, so what they
  answer about a typed address does not depend on whether HDX has it. A person is told they
  belong to a listed organisation only when signed in with that address.
* **Fail loudly.** A listed organisation with no copy, a malformed copy or list, a record not
  linked to the HDX organisation its copy was made from, and an address in two listed
  organisations are errors. None is read as "nobody".

### Consequences

* Good, because the site never holds an HDX key, in production or in a preview.
* Good, because a different key, or a different request to HDX, changes the fetch step only.
* Good, because removal takes effect at the next request after the copy is refreshed: every
  route looks the person up again.
* Bad, because a person added on HDX waits for the next refresh. Option 2 would let them in at
  once.
* Bad, because one listed organisation with a missing or malformed copy stops every sign-in,
  members in the registry included: HDX decides first, so every sign-in reads every copy. It
  is loud and it fails closed. The operator adds an organisation in this order: its record,
  its copy, and its name on the list last.
* Bad, because the copy is refreshed by hand for now. Nothing yet refuses a copy that has gone
  stale; the pages show when it was made.
* Bad, because an MD5 fingerprint can be tested against guessed addresses. The copy stays in
  the private registry folder, which already holds members' addresses.
* Bad, because the sign-in page still says whether an address is known, as it does today. For
  a listed organisation that tells whoever types an address whether HDX has it as a member.
  A yes mails the person a link, so it is not silent. The other open routes say nothing.
* Bad, because listing an organisation trusts whoever manages its members on HDX. If HDX lets
  an organisation's admin add a user who has not agreed, that admin can make any HDX user a
  member here, and a person who was a member of another organisation in our registry would be
  moved to the listed one. To check with HDX before a copy from HDX itself is used. The other
  order, the registry first, would let anyone lock a member out by registering their address.
* Bad, because the site's storage key can write the registry folder, so the site could write a
  copy. No route does. A read-only key for these records would close it.

## Pros and Cons of the Options

### 1. Keep registration and joining for everyone

* Good, because nothing changes and nothing depends on HDX.
* Bad, because providers register twice and our list drifts from HDX's.

### 2. The site asks HDX at sign-in

* Good, because a new member signs in at once.
* Bad, because the key sits in the site's settings and in every preview, in reach of
  unmerged code.
* Bad, because sign-in then fails whenever HDX is slow or down.

### 3. A separate step writes a copy the site reads

* Good, because everything that touches HDX and real people's records is in one small step.
* Good, because made-up members use the same record, so the screens built against them are
  the real ones.
* Bad, because of the wait and the hand-run refresh described above.

## More Information

* Changes ADR-0053 and ADR-0056 for listed organisations only. They stand for the others.
* Direction, not decided here: membership from HDX may later be the only way in. That would
  retire registration and joining, and needs its own decision.
* Not built here: a scheduled refresh, a limit on how old a copy may be, putting a copy in the
  registry folder, and choosing datasets from the organisation's HDX datasets.
* Still to settle with HDX: the account the production fetch uses. A read-only one that can
  list an organisation's members is the request.
* The copy's shape is checked on both sides: `member_copy` where it is written, `hdxMembers`
  (`api-spike/shared/lib.js`) where it is read.
