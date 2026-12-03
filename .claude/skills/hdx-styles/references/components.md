# HDX Component Catalog

46 components, extracted from HDX's compiled stylesheet (BEM naming: `.c-name`, `.c-name__element`, `.c-name--modifier`). Exact CSS rules for any component live in `assets/hdx-components.css` — **grep that file for the class name rather than reading it end to end** (it's ~4,500 lines); e.g. `grep -A 20 '^\.c-button ' assets/hdx-components.css`.

Every component is built from the tokens in `references/design-tokens.md` — colors, spacing, radius, shadow are always `var(--hdx-*)`, never hardcoded. When porting a component's look into a project that isn't using these exact class names (e.g. a React component with its own prop-driven API), carry over the *token usage and structural relationships* (padding scale, color-per-state, radius), not the literal class names — unless the project is plain HTML/CSS and adopting the class names directly is the simplest path.

## Actions

| Component | Modifiers | Elements | Notes |
|---|---|---|---|
| `c-button` | primary / secondary / tertiary; size-l/m/s; icon-only | icon, label | Solid/outline/ghost button. Primary = filled `--hdx-primary-5`. |
| `c-text-button` | primary/secondary/tertiary; size-l/m/s | icon, label | Button with no container — text + optional icon only. |
| `c-copy-button` | secondary/tertiary; icon-left/icon-right; size m/s | icon | "Copy to clipboard" affordance, icon-adjacent text button. |
| `c-text-link` | primary/secondary/tertiary; size xs/s/m/l/xl | — | Inline hyperlink style — see typography Link styles in design-tokens.md. |

## Cards

| Component | Modifiers | Elements | Notes |
|---|---|---|---|
| `c-content-card` | — | desc, title | Generic minimal card. |
| `c-dataset-card` | — | title, org, desc, formats, locations, subnational, date, footer, left/right | HDX dataset search-result card. |
| `c-resource-card` | hdx-connect | title, header, top, desc, file-type, tags, actions, footer | Individual file/resource within a dataset. |
| `c-highlight-card` | — | title, subtitle, image (+ placeholder), body | Featured-content card with image. |
| `c-showcase-card` | — | title, desc, image (+ img/placeholder), actions, body | Showcase/gallery card. |
| `c-signal-card` | sm | title, description, date, meta, image (+placeholder), graph, header, footer | Card with an embedded small graph — see `c-graph-point`. |
| `c-org-list-card` | — | title, description/desc-text, date, meta, left/right, inner, sep | Organization listing row/card. |
| `c-activity-card` | size-lg/md/sm/responsive | header, heading, subtitle, icon, body, footer | Activity/event summary card. |
| `c-kpi-card` (+ `c-kpi-row` wrapper) | — | header, label, value | Stat tile for a single metric; `c-kpi-row` lays several out in a row. |
| `c-signup-tier` | primary | title (+title-group), description, features (+feature/feature-icon/feature-badge/feature-text), header-area, footer-area, footer | Pricing/tier comparison card. |

## Forms & inputs

| Component | Modifiers | Elements | Notes |
|---|---|---|---|
| `c-form-field` | — | label, hint, required | Wrapper providing label/hint/required-marker around any input. |
| `c-form-validator` | — | live-feedback, live-feedback-item (--pass/--fail/--indent) | Live validation checklist (e.g. password rules). |
| `c-checkbox` | error | box, icon, input, label, error | Custom checkbox. |
| `c-radio` | checked, disabled, focused | body, dot, ring, input, label, hint (+hint-wrap) | Custom radio button. |
| `c-toggle` | on, off | thumb | Switch/toggle control. |
| `c-search-input` | active, error, filled, textarea; size l/m | icon (+icon--search), value, label, required, error, clear, toggle | Search box, also doubles as general text input per `--filled`/`--error` states. |
| `c-autocomplete` | — | panel, results, result-row/-label/-link, result-count, chips (+chip), no-results, confirm-btn, section-title | Type-ahead search with multi-select chips. |
| `c-dropdown` | active, disabled, filter, native, open; size m/s | trigger (+trigger-icon/-value/-count), panel, list (+list--empty), list-wrap, chevron, label, footer | Select/dropdown menu. **`--native` styles a plain HTML `<select>`** (chevron background-image + border/hover states) — check this before assuming a project's native `<select>` has no HDX equivalent and needs a custom trigger/panel widget built. |
| `c-dropdown-calendar` | — | header, grid, month-btn, nav-btn, year | Date picker calendar panel, pairs with `c-dropdown`. |
| `c-drawer-form` | — | description, text, alert, checkbox-row, update-freq, buttons, recaptcha | Form laid out inside a `c-drawer`. |

## Navigation

| Component | Modifiers | Elements | Notes |
|---|---|---|---|
| `c-breadcrumb` | — | item, current, separator | Breadcrumb trail. |
| `c-nav-item` | active, active-dropdown, disabled | label, chevron | Single nav link/menu item. |
| `c-pagination` | size md/sm | item (+ --active/--ellipsis/--next/--prev/--page) | Page navigation. |
| `c-anchor-links` (+ `c-anchor-links-wrapper`, `c-anchor-links-mobile`) | item--active/--inactive | heading, item, label, content, border, ext-icon; mobile: chevron, panel, toggle | In-page section jump nav (desktop sidebar + mobile dropdown variant). |
| `c-letter-anchor` | size-lg/sm | letter | A–Z jump-to-letter control (e.g. org directory). |
| `c-step-pager` | — | step (+--active/--completed), badge, connector (+--filled), label | Multi-step progress indicator. |

## Feedback & overlay

| Component | Modifiers | Elements | Notes |
|---|---|---|---|
| `c-tooltip` (+ `c-tooltip-anchor`) | dark, light, graph; arrow--above/--below | title, subtitle, text, body, content, arrow, icon-btn, legend (+legend-row/-key/-label/-value/-swatch) | Tooltip; `graph` variant includes a color-key legend for chart use. |
| `c-drawer` | — | header, title, close, body, container, overlay | Slide-in side panel. |
| `c-notification-item` | sysadmin | title, tag, meta, arrow | Notification list row. |
| `c-info-icon` | — | — | Small inline "i" info-hint icon, usually paired with `c-tooltip`. |

## Data display

| Component | Modifiers | Elements | Notes |
|---|---|---|---|
| `c-table` (+ `c-table-container`) | — | scroll | Data table + scroll-container wrapper for horizontal overflow. |
| `c-badge` | — | — | A tiny (~6px) status dot, e.g. an unread indicator on an avatar/icon — **not** a colored text pill. Projects often have a generic `.badge`/`.pill`/`.chip` class for things like "Live" / "Processing" / "Failed" status text — those map to `c-label` below, not `c-badge`, despite the name looking like the obvious match. |
| `c-label` | blue, cyan, dark, grey, light, yellow; icon-only; size xs/s/m | icon, text | Colored tag/chip — this is HDX's categorical tag system (dataset topics, cluster tags, etc.), and also the right target for colored status pills (see "Semantic status colors" below). |
| `c-file-type` | document, geo, tabular, web, neutral; size xs/s/m | icon | File-format indicator icon (csv/geojson/pdf/etc. styling), used inside resource cards. |
| `c-avatar` | active, enabled; size xs/sm/md/l | image, initials, badge | User/org avatar, image or initials fallback. |
| `c-selection-item` | active, cyan, light, has-icon, has-count; size s/m/l | icon, label, count, close | Selected-filter chip (e.g. active facet in a filter panel). |
| `c-list-item` | child, type-list/type-checklist; size sm/md | content, label, count | Generic list row, plain or checklist style. |
| `c-activity-stream` (+ `c-activity-item`) | — | stream: empty; item: actor, action, content, time, dot, line, timeline | Chronological activity feed — `c-activity-item` is one entry, connected by a `line`/`dot` timeline rail. |
| `c-graph-point` | — | dot, halo | A single data point marker on a chart, pairs with `c-tooltip--graph`. |
| `c-accordion` | — | item, trigger, chevron, title, content, body | Expand/collapse panel group. |
| `c-divider` | — | — | Horizontal rule / separator. |
| `c-page-header` | resource | title, subtitle, description(+desc-text), metadata (+meta/meta-item/meta-label/meta-value), labels, format(+format-label), downloads, logo, cta, top, left, right-card (+--md-up/--sm-only), link-group, source-view-more | Large page-top banner (dataset/resource page header) — the most composite component, has a dedicated `--resource` variant. |

## Common patterns not covered by a single component

**Semantic status tags/badges (success/warning/error).** `c-label`'s shipped color modifiers (`blue`, `cyan`, `dark`, `grey`, `light`, `yellow`) are categorical — there's no `--green`/`--red` for "this succeeded" / "this failed." Most projects being retrofitted have exactly that need (build status, validation state, live/processing/failed indicators), so it comes up often enough to standardize rather than re-derive each time. Apply `c-label`'s own structural formula — background from a scale's `1` step, text from that same scale's `8` step, radius/padding/size unchanged — to the semantic scales instead of the categorical ones:

| Status | background | text |
|---|---|---|
| Success | `--hdx-success-1` | `--hdx-success-8` |
| Warning | `--hdx-warning-1` | `--hdx-warning-8` |
| Error | `--hdx-error-1` | `--hdx-error-8` |

(`c-label--yellow` happens to already equal the warning pair above, so warning status can reuse it directly; success/error are the same formula applied to scales HDX doesn't ship as named label modifiers.)

## Things this catalog does NOT cover

The compiled CSS also ships `hdx-v2-*` classes (`hdx-v2-search-filter-overlay`, `hdx-v2-nav-controls`, `hdx-v2-search-filters`) — this is the **dataset-search filter panel** from HDX's own platform (data.humdata.org's search page), not a general-purpose component. It's out of scope for "apply the styleguide to a project" unless the user is specifically building something that replicates that HDX platform search UI. Don't apply those without asking first, and don't grep-and-reuse them just because they turn up alongside the real components in `assets/hdx-components.css`.
