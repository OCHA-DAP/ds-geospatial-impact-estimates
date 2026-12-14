---
status: "accepted"
date: 2026-12-10
deciders: Zack Arno
---

# A data contract is optional, one per organisation, and recorded by staff

> **Superseded in part by [ADR-0054](0054-an-organisations-members-save-its-data-contract.md)
> (2026-12-11):** an organisation's members save its data contract; staff no longer record it
> for them. The rest of this record stands.

## Context and Problem Statement

The provider form asks four questions with each delivery (ADR-0051). For a partner we have met
before a crisis, three of the answers are known in advance and do not change between
deliveries: which column holds the damage, what its values mean, and how the analysed buildings
are given. Asking for them again with every delivery is work for the partner and a chance to
type them differently each time.

A partner who arrives during a crisis has agreed nothing with us and must still be able to
submit.

Where do answers agreed in advance live, who records them, and what do they change?

## Considered Options

1. No such record: every delivery is answered in full.
2. The answers are kept inside the organisation's registry record, and the organisation edits
   them.
3. A record of its own per organisation, written by staff, that fills in the form.
4. As 3, but the contract is applied on the server: a delivery carries only the link and the
   event.

## Decision Outcome

Option 3.

* A data contract holds questions 2 to 4, checked by the form's own rules. It is optional. An
  organisation without one answers the four questions with each delivery, as before.
* An area is agreed as the way the analysed buildings are given. Which file it is differs for
  every delivery, so the link is not in the contract and is asked each time.
* Staff record it, after agreeing it with the partner. "Staff" is the reviewers' list, the
  only staff role the site has. The partner sees the contract on their organisation page and
  cannot change it. **Superseded on 2026-12-11 by
  [ADR-0054](0054-an-organisations-members-save-its-data-contract.md): the organisation's
  members save it.**
* It fills in the form and nothing more. The partner can change any answer for one delivery,
  the delivery's record holds the answers it was submitted with, and those answers are checked
  like any others. A delivery that came back opens with its own answers, not the contract's.
* It is a record of its own, `_contracts/<organisation>.json`. Registration rebuilds the
  organisation's record from a fixed set of fields when an organisation is edited, so anything
  stored there would be dropped (the reason option 2's storage fails), and a member could
  rewrite it.
* Option 1 is what a new partner does, and stays possible.
* Option 4 hides from the partner what is being said about their file, and a delivery's record
  would no longer say by itself how to read the file.

### Consequences

* Good, because an onboarded partner submits with a link, an event and, where it applies, an
  area link.
* Good, because a new partner is not held up: nothing requires a contract.
* Bad, because a contract can go stale when a partner changes their file's layout. The check
  against the file catches that per delivery, once the job runs; nothing warns before.
* Removing a contract writes a record that says there is none. The registry folder's key
  cannot delete, and the record keeps who removed it and when.
* Only the latest contract is kept. Earlier versions are not. (ADR-0054 keeps them.)

## More Information

`provider-site/README.md` describes the route and the record. The route is
`api-spike/contract/index.js`.
