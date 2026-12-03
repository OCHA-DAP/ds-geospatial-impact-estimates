---
name: hdx-styles
description: Apply the HDX (Humanitarian Data Exchange) design system — color tokens, typography, spacing, and the full component library (buttons, cards, forms, tables, tooltips, etc.) — to a project, whether that means restyling an existing codebase to match HDX or building new UI from scratch using HDX's components as the building blocks. Use this whenever the user wants to reskin, rebrand, or align a project with "HDX style," "the HDX styleguide," "HDX components," or OCHA/HDX visual identity, even if they just say "make this look like HDX," paste a link to the HDX components page, or ask to build a new page/dashboard/component that should look like it belongs on HDX. Not for HDX's own site chrome (navbar/footer) — flag that as out of scope if asked.
---

<!-- Project copy of OCHA-DAP/hdx-ai-hub skills/styles (commit 5a7d14e51ea5, copied 2026-12-03). Pull a fresh copy from the hub rather than editing here; the hub also has dataviz-guidelines for charts and key figures. -->

# HDX Styles

Applies HDX's design system to a project — whether that means retrofitting an existing codebase to match HDX, or building new UI from scratch using HDX's components as the starting building blocks.

**Retrofitting an existing project** is not a rewrite: the goal is a project that keeps its own structure, framework, and component API, but looks and feels like it belongs on HDX. Don't rebuild components from scratch when adjusting colors/spacing/type on the existing markup will get there.

**Building new UI** runs the same workflow in reverse: instead of matching existing markup to the nearest HDX component, start from the catalog and build directly with it — same tokens, same component shapes, just no existing code to reconcile against.

## Reference material

- `references/design-tokens.md` — color scales, typography, spacing, shadow, radius. Read this first; almost everything downstream is these tokens applied consistently.
- `references/components.md` — catalog of all 46 HDX components (buttons, cards, forms, nav, tables, etc.) with their class names, modifiers, and purpose. Use it to find the nearest match for something in the target project.
- `assets/tokens.css` — the real `:root` CSS custom property block, ready to copy into a project.
- `assets/hdx-components.css` — the full compiled CSS for every component. It's ~4,500 lines; grep it for the specific class you need (e.g. `grep -A 20 '^\\.c-button ' assets/hdx-components.css`) rather than reading it all — the catalog in `components.md` tells you what to look for.

## Quick-start by styling approach

Picking the right entry point makes retrofitting faster. Here's what to do for the most common setups:

- **Plain CSS/HTML:** Copy `assets/tokens.css` into your global stylesheet (or a new `hdx-tokens.css` that gets imported first), then use the token custom properties throughout. Then component-by-component, match your existing markup to the nearest HDX component in `references/components.md` and restyle using `var(--hdx-*)` instead of hardcoded colors.
- **React + styled-components or Emotion:** Pull the token values from `assets/tokens.css` into a theme object (colors, spacing, shadows, etc.), wire it into your `ThemeProvider`, then access them in your component styles via theme props. Components stay named however your project names them, but internally use HDX tokens and patterns.
- **Tailwind:** Map token values into your `tailwind.config` theme extensions (colors, fontSize, spacing, boxShadow, borderRadius) so utilities like `bg-hdx-primary-5` become available, then refactor classes to use them. Don't just drop the raw CSS file in — Tailwind projects expect a config, not static CSS.
- **Vue, Angular, or other frameworks:** Same principle as React — extract tokens into a theme/design-system object and wire it into your framework's theming layer, then use the component catalog to guide visual changes.

## Understanding the assets

The two asset files serve different purposes, and knowing when to reach for each saves time:

- **`assets/tokens.css`** — The authoritative source of truth for all token values (colors, spacing, fonts, shadows, etc.). When you need a hex value, a rem measurement, a font name, or anything else exact, pull it from here. This is the file you copy into target projects, or parse to populate theme objects for JS frameworks.
- **`assets/hdx-components.css`** — The compiled CSS for every cataloged component (46 total). The catalog in `references/components.md` *describes* what each component does and its structure (class names, modifiers, element children); this file *shows* how it actually looks (exact spacing, hover/focus/disabled states, shadows, transitions, etc.). Start with the catalog to pick the right component, then grep this file if you need pixel-perfect precision for a specific state or you're unsure whether an existing element's layout assumptions will break when you apply the component's CSS. Example: the catalog says `c-table-container` uses `overflow: hidden` for rounded corners, but the target project's table has a sticky header that needs `overflow-y: auto` — grep the CSS to confirm, then decide whether to override that one property or structure the layout differently.

## Workflow

### 1. Detect the stack

Look at what's actually in the project before deciding how to apply anything — a Tailwind config, CSS-in-JS (styled-components/emotion), CSS Modules, plain global CSS, and a component library all need tokens wired in differently. Check `package.json`, existing style files, and how components are currently built. If it's genuinely ambiguous (e.g. multiple styling approaches coexist), ask rather than guessing — picking the wrong integration point means redoing this later.

If there's no existing UI yet (a brand-new page, dashboard, or project), this step is about the project's *tooling* choice instead — what CSS approach the rest of the codebase already uses, or what the user wants for a from-scratch build — rather than reacting to current styling. The rest of the workflow still applies; you're just skipping the "find and match existing markup" half of it.

### 2. Apply foundation tokens

This comes before touching any individual component — components are built *from* the tokens, so getting tokens in place first means component restyling is mostly "swap hardcoded values for `var(--hdx-*)`" rather than reinventing colors per component.

- Plain CSS/HTML: copy `assets/tokens.css` into the project's global stylesheet (or a new `hdx-tokens.css` that gets imported first) so the custom properties are available everywhere.
- Tailwind: map the token values into `tailwind.config` theme extensions (colors, fontSize, spacing, boxShadow, borderRadius) so `bg-hdx-primary-5` etc. become available — don't just drop the raw CSS file in, that fights the project's existing convention.
- CSS-in-JS: create a theme object from the tokens and wire it into the existing ThemeProvider/theme file.
- Whatever the mechanism, don't hand-transcribe hex values from memory — pull them from `assets/tokens.css`, that's the authoritative copy.

Also handle fonts: HDX uses Merriweather (display/headings) and Roboto (body). If the project doesn't already load them, ask whether to pull from Google Fonts or self-host — humanitarian tooling is sometimes built for low-connectivity/offline field use, so don't assume an external font CDN is fine without checking.

### 3. Match existing UI, or build new UI, component by component

For each distinct UI element — existing or newly needed (buttons, cards, form inputs, nav, tables, badges, tooltips, etc.) — look it up in `references/components.md` to find the nearest HDX equivalent.

**Retrofitting:**
- Match on **purpose**, not name — a project's `<Chip>` might map to `c-selection-item` or `c-label` depending on what it's actually used for (an active filter vs. a static tag). Read the component's element/modifier list in the catalog to check the shape actually fits before applying it.
- Carry over token usage and structural relationships (which color per state, the padding/radius pattern, size steps) rather than literally renaming classes to `c-*` — unless the project is plain HTML/CSS with no existing naming convention, in which case adopting the HDX class names directly is the path of least resistance.
- Exception to the above: components whose visual identity depends on being a self-contained inline box — badges, labels, pills, tags, buttons — should stay wrapped in their own element (e.g. a nested `<span class="c-label"><span class="c-label__text">...`) even when the rest of the retrofit keeps the project's own naming conventions rather than adopting `c-*` classes. Collapsing one of these onto a shared/container element instead (e.g. putting a status color directly on a `<td>` rather than a `<span>` inside it) risks a CSS specificity collision with that container's own rules — row striping, hover states — and the badge's background can silently lose to the container's, with no error, just a wrong-looking row that's easy to miss until someone points it out.

**Building new:** there's no existing markup to reconcile, so build directly from the catalog — pick the component whose purpose matches the new UI element (a settings toggle is `c-toggle`, a filter chip is `c-selection-item`) and use its documented classes/modifiers/structure as-is, the same way you'd use any component library. Don't freehand a visual pattern for something the catalog already covers just because it's faster than looking it up.

Either way, grep `assets/hdx-components.css` for the matched component's exact rules when you need precision (hover/focus/disabled states, exact spacing) rather than approximating from the catalog summary alone.

Before copying a component's layout-affecting properties (`position`, `overflow`, fixed heights) verbatim, check whether the retrofit target's existing markup already has structural or interactive behavior — a sticky header, a scroll container, an animated state — that those properties assume away. HDX's reference CSS is written for its own structural context and doesn't always transfer cleanly: e.g. `c-table-container`'s `overflow: hidden` clips content to its rounded corners, but would silently break a table that needs `overflow-y: auto` for its own sticky header; a `thead th` with no explicit background looks fine in HDX's own (non-scrolling) tables but lets body rows show through a `position: sticky` header once the target's table scrolls. Resolve the conflict explicitly and tell the user what you kept or dropped and why, rather than copying the value and letting it break something quietly.

Do tokens-then-components in that order, but it's fine to circle back — if a component surfaces a token gap (e.g. a spacing value HDX doesn't define), decide it then rather than blocking step 2 on it.

### 4. When something has no clear HDX equivalent

Stop and ask the user how to handle it — don't silently skip it and don't silently invent a component that doesn't exist in the catalog. Give them the real choice: leave it unstyled, approximate it using HDX tokens (color/spacing/type) without a named component to anchor to, or skip it entirely. Which is right depends on how prominent that element is in the UI, and that's a judgment call worth surfacing rather than making unilaterally.

Common example: something that's clearly chart/dataviz-related (a legend, an axis, a bar/line/pie chart, a custom D3 element, a "key figure" stat tile). Check the `dataviz-guidelines` skill first — it covers chart-type selection and structural rules (bar vs. line vs. pie, zero baselines, category limits, sorting, rounding) and points back here for the actual tokens/components to build with (`c-graph-point`, `c-tooltip--graph`, `c-kpi-card`, `c-table`, `c-signal-card`). Only fall back to asking the user if the element in question isn't a chart/dataviz question `dataviz-guidelines` actually covers.

If the user says yes, map it to HDX tokens: don't pick each category's color independently by matching its "vibe" to a named scale. See design-tokens.md's *Choosing colors for data* section first — which pattern applies (ordinal, diverging, categorical) determines which scales you should reach for.

### 5. HDX's own platform UI is out of scope by default

The compiled CSS also includes `hdx-v2-*` classes for HDX's own dataset-search filter overlay (data.humdata.org's search page) — that's a specific piece of the HDX platform's UI, not a general component a random project should adopt wholesale. It'll turn up in `assets/hdx-components.css` alongside the real cataloged components since it's the same compiled file, so don't assume something is fair game just because it's in there — check `components.md`'s catalog first. If the user's project has its own nav/footer/search UI, restyle it using the tokens (colors, type, spacing) like any other component, but don't paste in HDX's literal search-overlay markup unless they specifically ask to replicate that platform UI.

### 6. Report back

Summarize what changed: which tokens got wired in and how, which components were used — restyled from existing markup, or built fresh — and what they mapped to, and anything left unresolved (asked-and-pending, or intentionally left alone). Whether this was a retrofit or a from-scratch build, the user needs the map of what moved, not just a diff to scroll through.
