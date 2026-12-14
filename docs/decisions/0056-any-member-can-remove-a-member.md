---
status: "accepted"
date: 2026-12-14
deciders: Zack Arno
---

# Any member can remove a member, and the removal is kept

## Context and Problem Statement

Since ADR-0053, a person joins an organisation when one of its members lets them in. Nothing
takes anyone out: no route removes a member. Someone who leaves a partner organisation keeps
their access, to submit for it and to change its details, until the team edits the registry
by hand. A mistaken "Let in" cannot be put right on the site either. How does a person stop
being a member, who decides, and what is kept?

## Decision Drivers

* Someone who leaves an organisation loses access without a hand edit of the registry.
* A mistaken "Let in" can be put right on the site.
* Nothing is erased: who was a member, who added them, and who removed them, and when, stay in
  the record (the registry rewrites as little as it can; ADR-0055).
* An organisation is never left with nobody to let people in.
* The site's mail rule: mail goes only to the one address a request is about, and nothing new
  is sent without the team's agreement.

## Considered Options

1. Any member removes any member, themselves included. Reviewers can remove anyone.
2. Only the person who registered the organisation, or people they name, remove members: an
   owner role.
3. No removal on the site. The team edits the registry by hand when asked.

## Decision Outcome

Chosen option 1 (decided 2026-12-14), with these rules:

* Every member has the same rights. A member removes another member, or themselves to leave,
  from the organisation page.
* A member cannot remove the last member: nobody would be left to let people in. A reviewer
  can, naming the organisation, as a reviewer does for a data contract (ADR-0054).
* Access ends at once. Every route finds a person's organisation from the record's list of
  members on each request, so a session that has not expired no longer acts for it.
* The removed person is not emailed.
* They can ask to join again, and a member decides, as for anyone (ADR-0053). A request they
  made before the removal no longer counts, so nobody is let back in on it: they ask again.
* The organisation's record keeps them. Their entry moves from `members` to `removed`, with
  when and by whom they were removed, and keeps when and by whom they were added. The record
  also keeps who registered the organisation. Their address is freed, so it can register or
  join elsewhere.

### Consequences

* Good, because a person who leaves, or a mistaken "Let in", is put right on the site, and the
  record says who did what and when.
* Good, because there is no owner role to build, hand over or lose.
* Bad, because any member can remove any other, so one member acting in bad faith can remove
  their colleagues. The record shows who did it, a reviewer can remove that member, and the
  colleagues can ask to join again. An organisation left with no member is mended in storage
  by the team, as ADR-0053 says.
* Bad, because no button undoes a removal: the person asks to join again.

## Pros and Cons of the Options

### An owner role

* Good, because one person controls who is in.
* Bad, because a role, naming other admins and handing the role over must all be built, and
  when the owner leaves, nobody can manage the group without the team.

### By hand

* Good, because nothing is built.
* Bad, because every departure is a hand edit of the registry, and access lasts until someone
  asks for it to end.

## More Information

Builds on ADR-0053. The route is `api-spike/members/index.js`, which already lets people in and
declines them; the organisation page is `provider-site/form-spike/dashboard.html`.
