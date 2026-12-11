---
status: "proposed"
date: 2026-12-11
deciders: Zack Arno
---

# A person joins an organisation when one of its members lets them in

## Context and Problem Statement

Anyone could join a registered organisation: they picked it on the registration page and the
sign-in link came at once. Nobody approved it. A person who had joined could submit in the
organisation's name and edit its details, and would be able to change its data contract once
members may save one. Partners are about to be trained on the site under their real
organisation names.

Who decides that an address belongs to an organisation, and what can a person who has only
asked cause to happen?

## Considered Options

1. Open joining, as it was.
2. Joining is a request, and a member of the organisation lets the person in.
3. Staff (the reviewers) approve every join.
4. An address joins freely when its mail domain is the organisation's.
5. No public request: a member types a colleague's address to add them.

## Decision Outcome

Option 2.

* Asking is open to anyone and grants nothing. The request is a record of its own,
  `_joins/<organisation>.json`. The route that takes it never writes the organisation's record
  or the per-address index, which decide who signs in. It sends no mail either: the address is
  not proven, and nobody has vouched for it.
* A signed-in member lets the person in, or declines, on the organisation page. The
  organisation is the member's own: it comes from the session, never from the request.
* Letting in adds the address to the member list with who did it and when. Only then is the
  sign-in link sent, and only to that address.
* The organisation's record is written with a check on the version that was read, so a
  decision cannot overwrite another change made at the same moment.
* At most 20 requests wait per organisation, because anyone can add one.
* Registration is open to anyone too, and it had three ways around the same rule. They are
  closed with it, because a typed address proves nothing and only a session does:
  * An organisation that exists is edited only by one of its members, signed in. Typing its
    name and a member's address used to be enough to rewrite its licence and whether it may be
    shown publicly.
  * It is edited under the address signed in with. A member used to be able to type another
    address on the edit form, and that address became a member.
  * An address that is a member of an organisation cannot be registered to a new one, whoever
    types it. Only the organisation's first contact was protected, so anyone could move another
    member into an organisation of their own making, and that member lost access to theirs.
* Option 3 puts us between a partner and their own colleagues, and in a crisis we would be the
  delay. The members know who works with them. We do not.
* Option 4 fails for partners on a shared mail domain, and many organisations use several.
* Option 5 leaves nothing that a stranger can write to, which is safer. But a newcomer would
  have to find a member some other way, and the registration page already shows them their
  organisation. It can be added beside option 2 later.

### Consequences

* Good, because nobody acts for an organisation unless one of its members let them in.
* Good, because a stranger's request writes nothing that grants access and sends no mail.
* Bad, because nothing tells the members that someone asked. Mail to members, set off by a
  stranger's request, would break the rule that the site only mails the address a request is
  about. Members see a request when they open their organisation page, which says at its top
  how many are waiting.
* Bad, because the name on a request is whatever the asker typed. The page shows the address
  first and says what letting in grants.
* Bad, because a person who is declined is not told. Telling them would mean mailing an address
  nobody vouched for, which is what this design avoids. They can ask again.
* Bad, because an organisation whose only member has left cannot let anyone in. The team then
  edits its record in storage, as it does the reviewers' list.
* Registering a new organisation is still open to anyone: the proof of concept has no staff
  approval of a registration. What this closes is joining an organisation that exists.

## More Information

`provider-site/README.md`, "Joining an organisation". The routes are
`api-spike/join/index.js`, `api-spike/members/index.js` and `api-spike/signup/index.js`. The
tests are `api-spike/test/join.test.js` and `api-spike/test/signup.test.js`.
