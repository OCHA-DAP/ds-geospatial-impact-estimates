---
status: "accepted"
date: 2026-12-21
deciders: Zack Arno
---

# The provider site and the viewer read as HDX services: HDX's header bar replaces the OCHA logo

## Context and Problem Statement

The provider site (`provider-site/form-spike/`) was restyled on 2026-12-03 on the team's HDX
style skill (the `styles` skill of OCHA-DAP/hdx-ai-hub, copied to `.claude/skills/hdx-styles/`):
HDX's colours, fonts and spacing. It kept OCHA's logo on a white header with a blue line above.
The damage viewer (`web/`) carried the OCHA logo too, and was not on the skill at all: system
fonts and about fifty colours of its own.

The team wants partners and users to read both as HDX services: partners' files already live on
HDX, and the form takes a link to one.

The style skill covers HDX's tokens and components but not HDX's own header, footer or logo;
it treats HDX's site chrome as out of scope unless asked for. So the identity has to come from
somewhere else.

## Decision Drivers

* Partners and users should read the provider site and the viewer as part of HDX.
* Stay on the team's style skill wherever it reaches; take what it lacks from HDX itself rather
  than drawing something new.
* Keep the change small: the pages keep their own markup, layout and sizes.
* Leave the colours that carry data alone: changing them changes what the map says.

## Considered Options

1. HDX's own header bar: the dark teal bar (`--hdx-brand-7`, 4rem tall, full width) with the
   white HDX logo, above each page.
2. The HDX logo in place of OCHA's on the white header, with the line above it in HDX teal.
3. Keep the OCHA logo.

## Decision Outcome

Chosen option: 1, HDX's own header bar, because it is the one that reads as HDX: it is what
every page of data.humdata.org opens with (checked on the live site on 2026-12-21). Zack Arno
chose it on 2026-12-21, for the provider site and then for the viewer and its event pages.

The bar's two style rules and the logo are taken from HDX's v2 design site (its navbar and its
`hdx.svg` logo, as served on 2026-12-21). The logo is the same drawing filled white, because a
page cannot recolour an `<img>`. The logo is not a link: on HDX it leads home, here it would
take a partner off the form or a user off the map.

The viewer also moves onto the skill: its tokens (`web/src/hdx-tokens.css`, the skill's
`tokens.css` verbatim) and fonts, and its components by purpose: the panel and event cards as
`c-content-card`, the download as `c-button` primary, the Methodology button and the providers
link as `c-button` secondary, the event status as `c-label`, the hover card as
`c-tooltip--dark`. Its data colours stay: each source's colour, the damage-fraction scale and the
damage bar in the hover card. The methodology sheet keeps its own dark styles; only its button
changes.

### Consequences

* Good, because both now look like the HDX pages partners and users already know.
* Bad, because the skill does not carry the bar or the logo, so they are kept in step with HDX
  by hand. If HDX changes its header, `.brandbar` in `provider-site/form-spike/_shared.css` and
  `web/src/style.css`, and both `hdx_logo.svg` files, change too.
* Bad, because a proof of concept now looks like an HDX product. Each provider page's own header
  still says who runs it ("Centre for Humanitarian Data · Data Science · proof of concept"), and
  the viewer's panel says it is an exploratory tool from the OCHA Centre for Humanitarian Data.
* Bad, because the public viewer, the App Service's July build, cannot be redeployed (issue 11):
  it keeps the OCHA logo until that is settled. The development viewer (Static Web App) changes
  on merge.
* Neutral: the viewer's panel is no longer see-through, and the map starts below the bar, so it
  shows 4rem less.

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
* Bad, because the sites read as OCHA pages, not as part of HDX.
