---
name: "Rebooking Discovery Engine"
description: "Calm, editorial research tool design system for analyzing public customer feedback with transparent counts, ranges, and data limitations."
---

## Overview

The Rebooking Discovery Engine is a research notebook for a product manager and mentors testing evidence-backed product hypotheses. The interface prioritizes calm legibility, honest uncertainty, and zero visual noise. Every number is paired with its sample size, range, and explicit limitations.

The design system follows an editorial research-notebook aesthetic: cool grey-white paper ground, crisp white cards with 1px hairline borders, serif headings, and tabular sans-serif body and tables.

### Do's and Don'ts

- **Do** pair every color signal with a text label or geometric pattern (such as diagonal stripes on secondary chart bars) so nothing relies on color alone.
- **Do** keep all body text at `16px` and all labels, captions, tags, and metadata at `14px` minimum.
- **Do** use `tabular-nums` on all counts, percentages, ranges, and table columns.
- **Don't** use gradients, drop shadows, illustrations, stock photos, emojis, decorative icons, or all-caps labels anywhere.
- **Don't** add more than two accent colors (deep blue and burnt amber).

## Colors

The palette is restrained to cool neutrals, one primary deep blue for interactive actions and primary data series, and one burnt amber for cautions, limitations, and secondary patterned data series.

```yaml
colors:
  background: "#F3F6F7"
  surface: "#FFFFFF"
  surface-subtle: "#EBF0F2"
  outline: "#D5DDE2"
  on-surface: "#14213D"
  on-surface-muted: "#4A5568"
  primary: "#1F5F8B"
  primary-hover: "#174A6E"
  on-primary: "#FFFFFF"
  primary-tint: "#DCEAF3"
  on-primary-tint: "#14213D"
  caution: "#B35F00"
  on-caution: "#FFFFFF"
  caution-tint: "#FBE9D0"
  on-caution-tint: "#14213D"
```

## Typography

Headings use **Newsreader** to give research questions and findings an editorial, notebook-like authority. Body copy, controls, and data tables use **IBM Plex Sans** at `16px` for comfortable reading, with `14px` as the strict floor for secondary metadata, tags, and pipeline captions. Never use all-caps text transforms.

```yaml
typography:
  display-lg:
    fontFamily: "Newsreader"
    fontSize: 34px
    fontWeight: 600
    lineHeight: 42px
    letterSpacing: -0.3px
  display-lg-mobile:
    fontFamily: "Newsreader"
    fontSize: 28px
    fontWeight: 600
    lineHeight: 34px
    letterSpacing: -0.2px
  headline-lg:
    fontFamily: "Newsreader"
    fontSize: 26px
    fontWeight: 600
    lineHeight: 34px
    letterSpacing: -0.2px
  headline-md:
    fontFamily: "Newsreader"
    fontSize: 20px
    fontWeight: 600
    lineHeight: 28px
  title-md:
    fontFamily: "IBM Plex Sans"
    fontSize: 16px
    fontWeight: 600
    lineHeight: 24px
  body-md:
    fontFamily: "IBM Plex Sans"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 24px
  body-sm:
    fontFamily: "IBM Plex Sans"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 20px
  label-lg:
    fontFamily: "IBM Plex Sans"
    fontSize: 15px
    fontWeight: 500
    lineHeight: 20px
  label-sm:
    fontFamily: "IBM Plex Sans"
    fontSize: 14px
    fontWeight: 500
    lineHeight: 20px
```

## Layout & Spacing

The layout uses a left-aligned, fixed-max-width container (`1080px` max width) on the `#F3F6F7` canvas, giving generous margins on wide desktop monitors while collapsing cleanly to a single column on smaller viewports. A `4px` base unit (`8px` rhythm) governs all internal padding and section gaps.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 40px
  page-margin: 32px
```

## Elevation & Depth

Hierarchy is established purely through **low-contrast 1px hairline borders** (`#D5DDE2`) and surface contrast (`#FFFFFF` cards sitting on `#F3F6F7` background), with **no heavy shadows** and no backdrop blur. Active tabs use a `3px` bottom border in `#1F5F8B`.

## Shapes

Cards, inputs, buttons, and notice bars use crisp `6px` corners (`DEFAULT: 6px`). Smaller tags use `4px` corners, while the segment pill chip uses `9999px`.

```yaml
rounded:
  sm: 4px
  DEFAULT: 6px
  md: 6px
  lg: 6px
  full: 9999px
```

## Motion & Micro-interaction

Transitions are immediate and understated: interactive hover and tab states shift color over `120ms` with `ease-out`. Nothing bounces, loops, or animates layout geometry.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 180ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
```

## Voice & Content Strategy

- **Tone:** Matter-of-fact, candid, and analytical. State what the sample shows, the exact item count, the range, and what the data cannot tell us.
- **Capitalisation:** Sentence case everywhere—headings, tabs, tags, table headers, and buttons. Never use all-caps.
- **Numbers:** Always show item counts (`n = ...`), ranges (`42%–58%`), and explicit placeholder markers where sample data is shown. Never name real people.

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`
- **Tabs** → `@components/tabs.html` — `tabs-horizontal`, `tabs-with-icon`
