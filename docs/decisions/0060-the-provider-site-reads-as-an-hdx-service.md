---
status: "accepted"
date: 2026-12-21
deciders: Zack Arno
---

# The provider site reads as an HDX service: HDX's header bar replaces the OCHA logo

## Context and Problem Statement

The provider site (`provider-site/form-spike/`) was restyled on 2026-12-03 on the team's HDX
style skill (the `styles` skill of OCHA-DAP/hdx-ai-hub, copied to `.claude/skills/hdx-styles/`):
HDX's colours, fonts and spacing. It kept OCHA's logo on a white header with a blue line above.
The team wants partners to read the site as an HDX service: their files already live on HDX,
and the form takes a link to one.

The style skill covers HDX's tokens and components but not HDX's own header, footer or logo;
it treats HDX's site chrome as out of scope unless asked for. So the identity has to come from
somewhere else.

## Decision Drivers

* Partners should read the site as part of HDX.
* Stay on the team's style skill wherever it reaches; take what it lacks from HDX itself rather
  than drawing something new.
* Keep the change small: the pages' own markup and styles stay as they are.

## Considered Options

1. HDX's own header bar: the dark teal bar (`--hdx-brand-7`, 4rem tall) with the white HDX logo,
   above each page's existing header.
2. The HDX logo in place of OCHA's on the white header, with the line above it in HDX teal.
3. Keep the OCHA logo.

## Decision Outcome

Chosen option: 1, HDX's own header bar, because it is the one that reads as HDX: it is what
every page of data.humdata.org opens with. Zack Arno chose it on 2026-12-21.

The bar's two style rules and the logo are taken from HDX's v2 design site (its navbar and its
`hdx.svg` logo, as served on 2026-12-21). The logo is the same drawing filled white, because a
page cannot recolour an `<img>`. The logo is not a link: on HDX it leads home, here it would
take a partner off the form.

### Consequences

* Good, because the site now looks like the HDX pages partners already use for their files.
* Bad, because the skill does not carry the bar or the logo, so they are kept in step with HDX
  by hand. If HDX changes its header, `.brandbar` in `_shared.css` and `hdx_logo.svg` change too.
* Bad, because a proof of concept now looks like an HDX product. Each page's own header still
  says who runs it ("Centre for Humanitarian Data · Data Science · proof of concept").
* Neutral: the damage viewer (`web/`) keeps the OCHA logo; this record is about the provider
  site only.

## Pros and Cons of the Options

### HDX's own header bar

* Good, because it is HDX's own identity, not an approximation of it.
* Bad, because it sits outside the style skill, which leaves HDX's site chrome out.

### The HDX logo on the white header

* Good, because it stays inside the skill: its colour table reserves the brand teal for HDX
  identity marks.
* Bad, because a small logo on a white page reads as a partner's tool that mentions HDX, not
  as HDX.

### Keep the OCHA logo

* Good, because nothing changes.
* Bad, because the site reads as an OCHA page, not as part of HDX.
