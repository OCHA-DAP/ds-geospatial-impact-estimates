---
status: "proposed"
date: 2026-12-11
deciders: Zack Arno
---

# An organisation's members save its data contract

## Context and Problem Statement

ADR-0052 made the data contract a record that staff write after agreeing it with the partner,
and that the partner can read and not change. Trying it on the live site showed what that
costs. The contract had no home for the partner: a sentence on their organisation page with
nothing to press. The only way to set one was a reviewer's, at the bottom of the review queue.
And every change needed us, although a contract only fills in a form whose answers the partner
can change with any delivery.

Partners are to be trained and should leave with their contract set. Who saves it, and where?

## Considered Options

1. Staff only, as ADR-0052 decided.
2. The organisation's members save it, and a reviewer can save it for them.
3. A member proposes it, and it takes effect when a reviewer confirms.

## Decision Outcome

Option 2. It supersedes the part of ADR-0052 that says staff record the contract and the
partner cannot change it. The rest of ADR-0052 stands: a contract is optional, one per
organisation, holds questions 2 to 4, is a record of its own, and fills in the form and
nothing more.

* Any member saves, changes or removes their organisation's contract, from a "Data contract"
  section on the organisation page. The organisation is the member's own: it comes from the
  session, never from the request.
* A reviewer does the same for any organisation, from the review queue.
* Both sides see who saved it and when. A member is shown a colleague's address, and "the
  review team" when a reviewer saved it, not which reviewer. The record says which of the two
  the saver was at the time, so the answer does not change when someone later leaves.
* What each save replaces is kept in the record, the last twenty versions. ADR-0052 kept only
  the latest. More people can change a contract now, so one changed by mistake has to be
  recoverable. No page shows the earlier versions yet. Saving what is already there, or
  removing where there is none, writes nothing and uses none of the twenty places.
* Nobody saves over a change they have not seen. The record counts its versions. A page says
  which version it is showing when it saves, and the save is refused if the contract has
  changed since: two colleagues with the page open at the same time are the likely case, in a
  training above all. Beneath that, a write replaces only the stored version it read, so two
  saves in the same instant cannot both go through.
* A record that is not a contract (its three parts, its eight answers as text, a known way of
  stating the damage and the analysed buildings) is an error on every page and is never saved
  over. Only someone with the storage can repair it.
* A delivery's answers can be kept as the contract, with a box at the end of the delivery
  form. It shows when the organisation has no contract, or when the answers differ from it.
  It is unticked, so that a contract is always set on purpose: a file with an unusual layout
  would otherwise set the starting answers for every later delivery. The delivery is saved
  first and is never undone if the contract cannot be saved; the page says which was saved.
  Like any save, it does not go over a change made while the form was open.
* Two other ways to do that were not chosen. Saving a first delivery's answers automatically
  leaves the partner no choice. Offering it only once the job has checked the answers against
  the file would prove the contract on a real file, but setting one would then wait for the job.
* This is safe to open because a contract decides nothing by itself. A delivery carries its
  own answers, and those are checked against its file and reviewed.
* It rests on ADR-0053: the only members are people a member let in.
* Option 1 protects nothing, for the reason above, and makes us the delay for a setting that
  is the partner's.
* Option 3 is the closest to an agreement between two sides. But every change would wait for
  us, and all it would protect is a form's starting answers.

### Consequences

* Good, because a partner sets their contract themselves, in the place where they see it.
* Good, because training a partner needs no reviewer at the keyboard.
* Bad, because the word "contract" suggests that both sides agreed, and nothing now records
  that we did. What is recorded is who saved it. If an agreed version is needed later, the
  confirmation of option 3 can be added on top.
* Bad, because a contract is still not checked against a file when it is saved. A wrong
  column name shows only at the first delivery.

## More Information

`provider-site/README.md`, "Data contract". The record is read and saved in
`api-spike/shared/contracts.js`, and the route is `api-spike/contract/index.js`.
