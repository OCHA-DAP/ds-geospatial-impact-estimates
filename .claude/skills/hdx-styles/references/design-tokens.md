# HDX Design Tokens

Source of truth: `assets/tokens.css` (extracted from HDX's compiled stylesheet, feature-flagged component library at `/components`). Drop that file into a project as-is — it's a real `:root { }` block of CSS custom properties.

All HDX components are built from these tokens. When applying HDX styling to a project, get these tokens in place **first** — most component-level styling is just these variables wired into existing markup.

## Color scales

Six scales, each running from `05` (lightest tint) through `5`/`6` (base/mid) to `9`/`95` (darkest shade), plus a `0` = pure white:

| Scale | Custom property prefix | Base (mid) value | Use for |
|---|---|---|---|
| Brand | `--hdx-brand-*` | `--hdx-brand-5` `#269777` (teal/green) | HDX identity marks, secondary accents |
| Primary | `--hdx-primary-*` | `--hdx-primary-5` `#1862d8` (blue) | Primary actions, links, focus states |
| Neutral | `--hdx-neutral-*` | grayscale, `01`→`#fafbfb` through `10`→`#000000` | Text, borders, backgrounds, surfaces |
| Success | `--hdx-success-*` | `--hdx-success-5` `#2f9e6f` | Success states, positive indicators |
| Warning | `--hdx-warning-*` | `--hdx-warning-5` `#d48f2a` | Warning states |
| Error | `--hdx-error-*` | `--hdx-error-5` `#c44536` | Error states, destructive actions |

Each scale has these steps: `05, 1, 15, 2, 3, 4, 5, 6, 7, 8, 85, 9, 95` (neutral also has `01` and `10`). Lower numbers = lighter, closer to white; higher = darker, closer to black. `5`/`6` is the "base" saturated color most components use for solid fills.

There are also translucent overlay tokens for use over images/dark surfaces: `--hdx-overlay-white-10/15/20/90` and `--hdx-overlay-black-40`.

Exact hex values are in `assets/tokens.css` — read that file rather than retyping values here, it's the authoritative copy.

## Choosing colors for data (not just UI)

The step values above aren't just a design nicety — they're the tool for building a data-encoding color scale once step 4 of the main workflow has confirmed the user wants a chart/dataviz element mapped onto HDX tokens. Which pattern to use depends on what kind of data it is:

- **Ordinal / sequential** (an ordered progression with no natural zero-crossing — confidence, severity, a skill/quality rating): walk ONE scale's lightness steps in data order (e.g. `brand-2` → `brand-5` → `brand-8`). Resist picking each category from whichever scale "feels right" for its meaning (success for the good end, warning for the middle, error for the bad) — that jumps hue families at every step and reads as scattered rather than ordered. Staying in one hue and only varying depth is what makes the sequence legible at a glance.
- **An outlier/alert layered on an ordinal scale** (e.g. "negative", "no data", "out of range" sitting alongside an otherwise-ordered set): this is the one place breaking hue is correct — give it its own distinct scale (usually `error` or `warning`) precisely because it should visually interrupt the ramp rather than read as the next rung. But match its *visual weight* to the ramp it's interrupting, not just its hue: a scale's base step (`-5`/`-6`) is tuned for UI alerts — badges, buttons — popping against plain white, which is a louder, higher-saturation target than a step sitting inside an already-muted data legend. If the ordinal ramp uses soft/light-to-mid steps, pull the outlier from a darker, more muted step of its scale too (e.g. `error-7`/`error-8` rather than `error-5`) so it reads as "deliberately different," not "an alarm color that wandered in from a different design system."
- **Diverging** (a meaningful center, values moving two directions from it — below-normal vs. above-normal): pair two scales that meet at a shared light/neutral point, matching depth on both sides (`warning-3/-5/-7` against `primary-3/-5/-7`, not `warning-2` against `primary-6` — mismatched depth makes one side read as more severe regardless of the data).
- **Categorical / qualitative** (distinct unordered groups, e.g. separate membership sets with no ranking): the only case where a different named scale per category is correct, since there's no order to protect and maximum hue separation is the goal.

If it's unclear which of these the data is, resolve that before picking colors — styling ordinal data as if it were categorical is exactly what produces a jumbled result. For general color-theory grounding beyond HDX's tokens (contrast ratios, palette formulas), see the `dataviz` skill; this section is the "which step of which HDX scale" layer on top of that.

Before finalizing any of the above, check whether the project already has other data legends or charts elsewhere — a different map, a different tab — that established a color for a similar concept. "Severe" in one legend and "negative" in another are often the same underlying idea wearing a different label. Reuse the hue that's already established rather than re-deriving an independently "correct" token from scratch each time; a dashboard with several views reads as one coherent system when related concepts share a color language, even if each view's ideal token, picked in isolation, would have come out slightly different.

## Typography

Two font families:
- `--hdx-font-display: 'Merriweather', serif` — headings/display text, bold weight
- `--hdx-font-body: 'Roboto', sans-serif` — everything else (body copy, UI labels, links)

Both are Google Fonts. If the target project doesn't already load them, add a `<link>`/`@import` for Merriweather (weight 700) and Roboto (weights 400/500/600/700), or self-host if the project avoids external font requests (common in low-connectivity humanitarian deployments — ask the user which they'd prefer).

Font size scale (`--hdx-fs-*`): `xs` 0.75rem, `s` 0.875rem, `m` 1rem (base), `l` 1.125rem, `xl` 1.25rem, `2xl` 1.5rem, `3xl` 1.75rem, `4xl` 2rem, `5xl` 3rem.

Font weights (`--hdx-fw-*`): `regular` 400, `medium` 500, `semibold` 600, `bold` 700.

Line heights (`--hdx-lh-*`): `tight` 1.2, `normal` 1.3.

### Named type compositions

The style guide demo shows named combinations like `.hdx-display-xl`, `.hdx-heading-h1`, `.hdx-body-m`, `.hdx-link-s` — **these are not real CSS classes that ship anywhere**, they're illustrations in the demo page composed by combining the raw tokens above via inline styles. If you want reusable classes for these in the target project, you're defining new ones — compose them from the token table below rather than guessing:

| Style | font-family | font-size | font-weight | line-height |
|---|---|---|---|---|
| Display XL | display | `--hdx-fs-5xl` (48px) | bold | normal |
| Display L | display | `--hdx-fs-4xl` (32px) | bold | normal |
| Display M | display | `--hdx-fs-3xl` (28px) | bold | normal |
| Display S | display | `--hdx-fs-2xl` (24px) | bold | normal |
| Display XS | display | `--hdx-fs-xl` (20px) | bold | normal |
| Heading H1 | body | `--hdx-fs-2xl` (24px) | medium | normal |
| Heading H2 | body | `--hdx-fs-xl` (20px) | semibold | normal |
| Heading H3 | body | `--hdx-fs-l` (18px) | semibold | normal |
| Heading H4 | body | `--hdx-fs-m` (16px) | semibold | normal |
| Lead | body | `--hdx-fs-2xl` (24px) | regular | normal |
| Body L/M/S/XS | body | fs-l / fs-m / fs-s / fs-xs | regular (or medium/semibold variant) | normal |
| Link (any size) | body | matches body size | medium | underlined, `color: var(--hdx-primary-5)` |

## Spacing

`--hdx-space-*` scale, values in rem (px shown for reference): `15`→2px, `1`→4px, `13`→6px, `2`→8px, `14`→10px, `3`→12px, `4`→16px, `5`→20px, `6`→24px, `8`→32px, `10`→40px, `12`→48px, `16`→14px *(sic — non-monotonic name, don't assume `16` > `12`)*, `24`→96px.

Prefer these tokens over arbitrary padding/margin/gap values when restyling spacing on matched components.

## Elevation & radius

- Shadows: `--hdx-shadow-none`, `--hdx-shadow-sm`, `--hdx-shadow-md`, `--hdx-shadow-lg`, `--hdx-shadow-overlay` (for modals/drawers/dropdowns floating above content).
- Radius: `--hdx-radius-sm` (2px, most controls) and `--hdx-radius-md` (4px, cards/containers). HDX doesn't use large/pill radii outside of avatars and status dots — don't invent a `--hdx-radius-lg`.
