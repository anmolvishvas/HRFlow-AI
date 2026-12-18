# HRFlow AI — Design System & UX Specification (DESIGN.md)

> **Status:** v0.3. Design decisions D-D1 to D-D15 approved by the owner on 16 Dec 2026, D-D16 on 18 Dec 2026 (see §17).
> **Date:** 16 Dec 2026
> **Scope:** visual design and UX for the HRFlow AI web app (Vue 3 + TypeScript + Tailwind CSS).
> **Companion documents:** `PRD.md` is the product source of truth. This document is the design source of truth.

---

## 0. How to use this document

### 0.1 Sources and precedence

| Source | Role |
|---|---|
| `PRD.md` | **What** to build: scope, roles, permissions, approval points. If the PRD and Figma disagree on scope, **the PRD wins**. |
| `DESIGN.md` (this file) | **How** it looks and behaves. If this file and Figma disagree on a visual rule, **this file wins**, and Figma is updated to match. |
| Figma file "HRFlow AI – UI Design" (`figma.com/design/97B1hwNLmBFRwkxj7PoMpl`) | Visual reference: foundations, 7 component sets and 93 screens (75 desktop at 1440×900, 18 mobile at 390×844). Read via the Figma API on 16 Dec 2026 (file last modified 16 Dec 2026, 04:55 UTC). |

### 0.2 Labels used in this document

- **Implementation status.** The repository contains only `PRD.md`, so **every rule here is `Proposed`**; nothing is implemented. Statuses are updated per component as it is built: `Implemented`, `Partial` or `Proposed`.
- **Design-source labels:**
  - **[FIGMA]** — taken directly from the Figma file.
  - **[CHANGED]** — deviates from Figma, with the reason stated (usually accessibility or consistency).
  - **[NEW]** — not present in Figma; defined here.
- **Other tags:**
  - `[DECISION D-xx]` — needs owner approval (§17).
  - `[ASSUMPTION]` — not yet confirmed.

### 0.3 Rules for the coding agent

1. **Use tokens only.**
   - Never use raw hex values, arbitrary pixel values or one-off Tailwind arbitrary values in components.
   - If a token is missing, add it to this document first, then to the theme.
2. **Build every screen from the components in §5 and the patterns in §7–§9.** A new component needs a reason recorded here.
3. **Every data view must implement all its states (§9):**
   - loading
   - empty (first use)
   - empty (filtered)
   - error
   - permission-restricted

   A view missing any of them is not "done".
4. **Do not build screens for features the PRD marks out of scope, even if Figma has a frame for them** (see §16).

---

## 1. Visual direction and principles

### 1.1 Direction: "a calm ledger"

HRFlow handles pay, leave, careers and personal data. It should feel like a **well-kept professional record**: quiet, precise and trustworthy. It should not look like a marketing site or an "AI wow" demo.

- **Warm neutral paper.** The canvas is warm off-white (`#F6F5F2`) with white working surfaces.
- **One deep teal brand colour (`#1F4D5C`)** for primary actions and navigation state.
- **One reserved violet (`#5A3FD6`) that means "AI produced or involved this"**, and nothing else.
- **Status colours carry meaning only.** They are never decoration.
- **Typography does the hierarchy work**, not colour, boxes or shadows.

**Explicitly avoided:**

- gradients
- glassmorphism
- glowing or "sparkle" AI motifs
- illustrations in working screens
- decorative icons in headings
- drop-shadow stacks
- emoji
- hero banners inside the app
- animated backgrounds
- purple-everywhere "AI" theming

### 1.2 Principles, in priority order when they conflict

1. **Truth over polish.** Never show a number, state or AI claim the system cannot back up.
   - Calculated values say where they come from ("Calculated by the leave service").
   - AI output says that it is AI.
2. **Provenance is visible.** Every value is either:
   - **deterministic** (rules engine or database), with no special styling; or
   - **AI-generated**, marked with violet and labelled.

   The two never share a visual treatment.
3. **Humans decide; the UI makes that obvious.** Consequential actions (PRD §8) always end in an explicit, named human action. AI never sits in the primary-button position of a consequential decision.
4. **Permission and privacy are visible, not silent.** If something is hidden, masked or logged, the UI says so (§8).
5. **Density with calm.** HR users scan tables all day. Favour compact, aligned, scannable layouts over large cards and whitespace theatre.
6. **Consistency over novelty.** The same thing looks and behaves the same everywhere. One table, one form layout, one approval pattern.
7. **Accessible by default.** WCAG 2.1 AA is a requirement, not a polish item (§12).

---

## 2. Design tokens

Tokens are defined once in the Tailwind theme (Tailwind v4 CSS-first `@theme` variables are recommended, `[DECISION D-D1]`). Components use the semantic Tailwind utility names listed below, such as `bg-surface`, `text-secondary` and `border-input`, never the raw palette.

### 2.1 Colour: semantic tokens

| Token | Value | Source | Use |
|---|---|---|---|
| `bg/canvas` | `#F6F5F2` | [FIGMA] | App background behind surfaces |
| `bg/surface` | `#FFFFFF` | [FIGMA] | Cards, tables, panels, inputs, modals |
| `bg/subtle` | `#EFEDE8` | [FIGMA] | Table header rows, list-item fills, skeletons, read-only callouts |
| `bg/overlay` | `#1B1F23` at 40% | [NEW] | Modal and drawer scrim |
| `border/default` | `#E2DFD8` | [FIGMA] | Card outlines, dividers, table row lines. Decorative only. |
| `border/strong` | `#C9C5BB` | [FIGMA] | Secondary button outline, hover outlines |
| `border/input` | `#8C877C` | **[CHANGED]** | Outline of inputs, selects, checkboxes and toggles in the off state. Figma uses `#C9C5BB` (1.7:1 against white), which fails WCAG 1.4.11 non-text contrast (needs 3:1). `#8C877C` gives 3.6:1 on white and 3.3:1 on canvas. |
| `text/primary` | `#1B1F23` | [FIGMA] | Body text, values, headings (16.6:1) |
| `text/secondary` | `#5B6470` | [FIGMA] | Labels, metadata, helper text (≥ 5.1:1 on all surfaces) |
| `text/muted` | `#646B75` | **[CHANGED]** | Placeholders, timestamps, captions. Figma's `#8A919B` measures 3.2:1 on white and 2.7:1 on subtle, which fails AA. Figma used it for important disclaimers such as "Advisory only…". The new value passes 4.6:1 on every surface. |
| `text/disabled` | `#8A919B` | [NEW] (reuses the Figma muted value) | Disabled controls only. WCAG exempts disabled controls from contrast requirements; never use for readable content. |
| `text/on-brand` | `#FFFFFF` | [FIGMA] | Text on brand, AI and danger fills |
| `brand/primary` | `#1F4D5C` | [FIGMA] | Primary buttons, active nav text, active tab underline, links, focus ring, user chat bubbles (9.2:1) |
| `brand/primary-hover` | `#183E4A` | [NEW] | Hover or pressed state of brand fills |
| `brand/soft` | `#E1EDF0` | [FIGMA] | Active nav background, Info badges, selected table row |
| `ai/accent` | `#5A3FD6` | [FIGMA] | **AI only** (see §2.2): AI badge text, AI button fill, AI nav state, citation markers, factor bars (6.7:1) |
| `ai/accent-hover` | `#4A31B8` | [NEW] | Hover state of AI fills |
| `ai/soft` | `#ECE8FB` | [FIGMA] | AI badge background, AI panel background, citation chip background |
| `status/success` | `#1F7A4D` | [FIGMA] | Success text and icons (4.6:1 on its soft colour) |
| `status/success-soft` | `#E1F2E9` | [FIGMA] | Success badge and callout background |
| `status/warning` | `#8A5700` | **[CHANGED]** | Warning text and icons. Figma's `#A86A0D` measures 3.9:1 on its soft colour (fails AA at 12 px). `#8A5700` gives 5.4:1. |
| `status/warning-soft` | `#FBEFD5` | [FIGMA] | Warning badge and callout background |
| `status/danger` | `#B3261E` | [FIGMA] | Errors, destructive buttons, danger text (5.4:1 on soft) |
| `status/danger-soft` | `#FBE4E2` | [FIGMA] | Error callout background |
| `status/danger-hover` | `#931F18` | [NEW] | Destructive button hover |
| `focus/ring` | `#1F4D5C` | [NEW] | 2 px ring, 2 px offset, on every focusable element |
| `sensitive/fill` | `#EFEDE8` (= `bg/subtle`) | [NEW] | Background of masked or restricted fields (§8) |

**No dark mode in the MVP.** `[DECISION D-D2]` Dark mode doubles the visual QA work for one developer and is not in the PRD. Tokens are semantic, so it can be added later without touching components.

### 2.2 Colour usage rules

1. **Violet means AI, and only AI.**
   - Use `ai/*` tokens only where content, a control or a state is produced or driven by an AI or ML component: Copilot, AI drafts, AI scores, agent activity, predictions.
   - Never use violet for decoration, charts of deterministic data, or as a "nice second accent".
   - If a screen contains no AI, it contains no violet.
2. **Teal means "act here or you are here".**
   - Use it for primary buttons, links, the active nav item, the active tab and the focus ring.
   - At most **one primary (teal-filled) button per view region**.
3. **Status colours describe state, never category.**
   - Use them for success, warning and danger only. They always come with a text label, and with an icon where space allows. Never use colour alone.
   - Do not use status colours for departments, chart series or decoration.
4. **Danger red is for failure and destruction only.**
   - Use it for errors, failed jobs, destructive actions and blocking problems.
   - Degraded-but-working states (an AI provider falling back, a slow response) use **warning**, not danger. **[CHANGED]** Figma's "Service notice" on "AI Copilot – No source found" uses a danger fill for a provider fallback.
5. **Surfaces stack in one direction only:** canvas → surface → subtle. Never put a white card on a white card. Use `bg/subtle` rows inside cards, as Figma does.
6. **Text never takes a status or series colour unless it is the status label itself.** Values stay `text/primary`.

### 2.3 Colour: data visualisation

Most HR charts need few series: headcount trends, leave utilisation and payroll cost trends. The chart rules are stricter than the UI rules.

| Role | Values | Rule |
|---|---|---|
| **Sequential** (magnitude: heatmaps, utilisation) | One hue, light → dark: `#CCE3FD`, `#9DC8F7`, `#6AABF1`, `#338CED`, `#2370CD`, `#1757AC`, `#0E3D7E` | Single hue. Never a rainbow. |
| **Categorical** (identity) | Slot 1 `#257DE0` (blue), slot 2 `#F47230` (orange), slot 3 `#00B894` (aqua) | **Maximum 3 series.** This set is validated colour-blind-safe in **all pairs** (reference palette of the data-viz method). Fold anything beyond into "Other", or use small multiples. Always assign in fixed order; colour follows the entity, never its rank. |
| **Extended categorical** (bars and lines only, never scatter) | Add slot 4 `#F2A600` (yellow), slot 5 `#EE7FAC` (magenta), slot 6 `#008A17` (green) | Only for adjacent-series charts. Validated for adjacent pairs, not all pairs. Slots 2–5 are below 3:1 contrast on white, so **direct labels or a table view are mandatory**. |
| **Diverging** | Blue `#257DE0` ↔ red `#EC4647`, neutral grey midpoint `#EFEFEF` | Polarity only, for example change against the previous period. |
| **Status in charts** | Reuse `status/*` with icon + label | Never as a series colour. |
| **AI-derived values** (forecast band, risk band) | `ai/accent` at 100% (line) or 20% (band) | Only for AI or ML output. A forecast continuation of a deterministic actual line switches to a violet **dashed** line. |

**Chart rules:**

- one y-axis only, never dual axes;
- 2 px lines;
- bar ends rounded 4 px, anchored to the baseline;
- a 2 px surface-coloured gap between stacked segments;
- recessive grid lines (`border/default`);
- direct labels for 4 or fewer series;
- a legend for 2 or more series;
- a hover tooltip on every mark;
- **a "View as table" toggle on every chart**, which is also the accessibility path;
- violet slot 7 of the reference palette is **deliberately excluded** because violet is reserved for AI.

### 2.4 Typography

**Typeface:** Inter [FIGMA], self-hosted (WOFF2, weights 400, 500 and 600). Do not load it from a third-party CDN at runtime; this is a privacy decision, as the app holds employee data. Numbers in tables, KPIs and payroll use **tabular figures** (`font-variant-numeric: tabular-nums`) so columns align. **[NEW]**

| Token | Size / line height | Weight | Source | Use |
|---|---|---|---|---|
| `display` | 28 / 36 | 600 | [FIGMA] | Page title (one per page), KPI value |
| `heading` | 20 / 28 | 600 | [FIGMA] | Section headings, modal titles |
| `title` | 16 / 24 | 600 | [FIGMA] | Card titles, panel titles, person name in profile header |
| `body` | 14 / 20 | 400 | [FIGMA] | Default text, table cells, inputs |
| `body-strong` | 14 / 20 | 500 | [FIGMA] | Emphasis, button labels, row primary text |
| `label` | 12 / 16 | 500 | [FIGMA] | Form labels, badges, table headers, KPI labels |
| `caption` | 12 / 16 | 400 | [FIGMA] | Metadata, helper text, timestamps, disclaimers |
| `mono` | 13 / 20 | 400 | [NEW] | IDs (run IDs, employee codes, request IDs), tool names in agent traces. System monospace stack. |

**Rules:**

- **Minimum text size is 12 px.** Nothing smaller, ever. Disclaimers and advisory text use `caption` in `text/secondary`, never muted, because they carry meaning.
- Sentence case everywhere: titles, buttons, tabs, table headers. No ALL CAPS, except two-letter avatar initials.
- One `display` per page. Do not skip levels: page title → section heading → card title.
- Line length for prose (Copilot answers, policy text, descriptions) is at most 72 characters (`max-w-prose` equivalent).
- Indian number formatting (`en-IN`: 1,10,000) with the ₹ symbol. Large KPI money values may use L or Cr abbreviations, as Figma does ("₹ 1.12 Cr"). The full value is shown on hover and in the table view.
- Dates: `12 Dec 2026` in tables; `Monday, 7 December 2026` only in page subtitles. Times use the 24-hour format `09:12` ([FIGMA] uses it). All times are in the organisation's time zone, and the zone is shown wherever times from different zones could be confused.

### 2.5 Spacing

A 4 px base scale. Use only these steps: **4, 8, 12, 16, 24, 32, 48** (Tailwind `1, 2, 3, 4, 6, 8, 12`).

| Context | Value | Source |
|---|---|---|
| Page padding (desktop) | 32 | [FIGMA] |
| Gap between page header and content | 24 | [CHANGED] Figma varies between 16 and 28. Standardised. |
| Gap between cards and grid columns | 16 | [FIGMA] |
| Card padding | 16 | [FIGMA] |
| Gap between stacked list rows inside a card | 12 | [FIGMA] |
| Form field vertical gap | 16 | [NEW] |
| Form section gap | 32 | [NEW] |
| Label → input gap | 4 | [FIGMA] |
| Inline gap between buttons | 8 | [FIGMA] |
| Table cell padding | 12 horizontal; row height per §2.7 | [FIGMA] |

### 2.6 Radius, borders and elevation

| Token | Value | Use | Source |
|---|---|---|---|
| `radius/sm` | 6 | Badges, nav items, citation chips, small list rows | [FIGMA] |
| `radius/md` | 10 | Buttons, inputs, selects, list rows inside cards, callouts | [FIGMA] |
| `radius/lg` | 14 | Cards, panels, KPI tiles, modals | [FIGMA] |
| `radius/full` | 9999 | Avatars, toggles, status dots | [FIGMA] |

- **Borders:** 1 px `border/default` on cards and tables. 1 px `border/input` on form controls.
- **Elevation:** flat by default; Figma uses none.
  - Only floating layers get a shadow: dropdowns, popovers, toasts, modals and drawers.
  - One shadow token `shadow/overlay` (y 8, blur 24, `#1B1F23` at 12%) **[NEW]**.
  - Do not put shadows on cards.

### 2.7 Sizing

| Element | Size | Source |
|---|---|---|
| Control height, default (buttons, inputs, selects) | **40** | **[CHANGED]** Figma buttons are 36 (secondary 38, because its stroke sits outside) and inputs are 46. These must match so they align in a row. 40 is a compromise that keeps touch targets usable. Figma strokes are set to "inside". |
| Control height, compact (table row actions, toolbar filters) | 32 | [NEW] |
| Table row height | 48 default, 40 compact (user toggle) | [FIGMA] rows ≈ 49 |
| Nav item height | 36 | [FIGMA] |
| Sidebar width | 240 (collapsed: 64) | [FIGMA] / [NEW] |
| Right context panel (Copilot sources, run details) | 340 | [FIGMA] ≈ 340–380 |
| Icon sizes | 16 (inline, buttons), 20 (nav) | [NEW] |
| Minimum touch target (mobile) | 44 × 44 | [NEW] |

### 2.8 Iconography [NEW]

Figma currently has **no icons**, and the nav, mobile tab bar and badges are text only. Icons are needed for scanability and because status must not rely on colour alone.

- **One outline icon set**, 1.5 px stroke, at 16 and 20 px. `[DECISION D-D3]` Lucide (it has a Vue package) is recommended.
- Every nav item, status badge (where width allows) and mobile tab gets an icon.
- **Icons never appear without a text label**, except universally understood actions (close, more, search). Those have an `aria-label` and a tooltip.
- **No "sparkle" icon for AI.** AI content is identified by the violet "AI" badge and wording. `[DECISION D-D4]`

---

## 3. Layout

### 3.1 App shell (desktop ≥ 1280 px) [FIGMA]

```
┌──────────┬───────────────────────────────────────────────┬──────────────┐
│ Sidebar  │ Top bar (org switcher*, search, notifications,│              │
│ 240 px   │ Copilot button, user menu)          [NEW] 56px│              │
│          ├───────────────────────────────────────────────┤  Context     │
│ grouped  │ Page header: title · subtitle · actions       │  panel       │
│ nav      │ ─────────────────────────────────────────────  │  340 px      │
│ (§4)     │ Content (32 px padding, max width 1376)       │  (optional:  │
│          │                                               │  sources,    │
│          │                                               │  run details,│
│          │                                               │  Copilot)    │
└──────────┴───────────────────────────────────────────────┴──────────────┘
```
\* The org switcher is shown only to Super Admin (platform console). Tenant users belong to exactly one organisation.

- **Top bar [NEW].** Figma has no global top bar, which leaves notifications, the user menu, logout, global search and the Copilot entry point without a consistent home. The top bar is 56 px tall on `bg/surface` with a bottom border. It holds global search, the notifications bell with unread count, the "Ask HR Copilot" button (AI style) and the user menu (name, role, My account, Sign out).
- **Page header [FIGMA]:**
  - Left: `display` title, then a `body` subtitle in `text/secondary` (context such as "December 2026 run · Amounts come from the payroll rules engine").
  - Right: page actions. At most one primary button; secondary actions sit to its left.
  - Breadcrumbs sit under the title on detail pages ("Employees / Priya Shah") [FIGMA].
- **Content grid:** 12 columns with a 16 px gutter. Standard splits:
  - **full** (tables)
  - **8 + 4** (main + side card, e.g. dashboard approvals + insights)
  - **6 + 6** (profile sections)
  - **3 × 4** (KPI row of 4 tiles)
- **Context panel:** used for Copilot sources, agent run details, record previews and the docked Copilot.
  - Closable.
  - Never contains the only path to a required action.

### 3.2 Page templates

Every screen uses one of these six templates. No bespoke layouts.

| Template | Structure | Examples |
|---|---|---|
| **T1 List** | Header → filter toolbar → table → pagination | Employees directory, Jobs, Payroll history, Audit log |
| **T2 Detail** | Header with breadcrumb → identity card with tabs → tab content (6+6 or full) | Employee profile, Candidate, Payroll run, Course |
| **T3 Dashboard** | Header → KPI row (max 4) → 8+4 work area | Role home dashboards, Analytics overview |
| **T4 Form** | Header → single-column form (max width 720) in sections → sticky action bar | Add employee, New job, Leave policy setup, New objective |
| **T5 Workspace** | Header → main work area + context panel | HR Copilot, Agent run detail, Candidate screening |
| **T6 Settings** | Header → left sub-nav (200 px) → settings form sections | Settings: organisation, roles, AI, users |

Modals hold short tasks (≤ 5 fields: Request leave, Invite user). Drawers (right, 480 px) hold record previews and longer side tasks without losing list context. Anything longer gets a T4 page.

---

## 4. Navigation per role

### 4.1 Problem with the current Figma nav

Figma shows the **same flat list of 16 items to everyone**, with no grouping. For an employee, most items would be empty or forbidden. For HR, 16 ungrouped items are slow to scan. **[CHANGED]**

### 4.2 Rules

1. **The nav shows only destinations the user has permission for.** The server is still the authority (PRD FR-AUTH-06). Hiding is a convenience; a direct URL to a forbidden page shows the 403 state (§9).
2. **Grouped sections** with `label`-style group headings in `text/secondary`: **Me**, **Team**, **People ops**, **Talent**, **Intelligence**, **Admin**. A group with no visible items is not rendered.
3. **Users with several roles get one merged nav**, not a role switcher. A Manager who is also an Employee sees both Me and Team.
4. Active item: `brand/soft` background, `brand/primary` text and weight 500 [FIGMA]. AI destinations (Copilot, Agents, Insights) use `ai/soft` and `ai/accent` when active [FIGMA].
5. Badges on nav items show counts only for actionable queues (Approvals, Notifications), up to 99, then "99+".
6. The sidebar collapses to icons (64 px) by user choice. The choice is remembered per user.

### 4.3 Navigation map

| Group | Item | Employee | Manager | Recruiter | HR Manager | Org Admin | Super Admin |
|---|---|---|---|---|---|---|---|
| — | Home (role dashboard) | ✔ | ✔ | ✔ | ✔ | ✔ | Platform home |
| Me | My attendance | ✔ | ✔ | ✔ | ✔ | ✔ | — |
| Me | My leave | ✔ | ✔ | ✔ | ✔ | ✔ | — |
| Me | My pay (payslips) | ✔ | ✔ | ✔ | ✔ | ✔ | — |
| Me | My goals and reviews | ✔ | ✔ | ✔ | ✔ | ✔ | — |
| Me | My learning and skills | ✔ | ✔ | ✔ | ✔ | ✔ | — |
| Me | My timesheets | ✔ | ✔ | ✔ | ✔ | ✔ | — |
| Team | Approvals | — | ✔ | — | ✔ | — | — |
| Team | Team (calendar, attendance, OKRs, reviews, skills) | — | ✔ | — | — | — | — |
| Team | Projects | — | ✔ | — | ✔ (read) | ✔ (read) | — |
| People ops | Employees | Directory only | Directory only | Directory only | ✔ | ✔ (read) | — |
| People ops | Attendance and leave (admin) | — | — | — | ✔ | — | — |
| People ops | Payroll | — | — | — | ✔ | — | — |
| People ops | Performance cycles | — | — | — | ✔ | — | — |
| People ops | Learning catalogue | — | — | — | ✔ | — | — |
| People ops | Documents (policies) | — | — | — | ✔ | ✔ | — |
| Talent | Recruitment | — | Own dept. jobs (read) | ✔ | ✔ | ✔ (read) | — |
| Intelligence | HR Copilot | ✔ | ✔ | ✔ | ✔ | ✔ | — |
| Intelligence | Agents (onboarding) | — | — | — | ✔ | — | — |
| Intelligence | Workforce insights | — | Team aggregate | — | ✔ | ✔ | — |
| Intelligence | Analytics | — | Team | Recruitment | ✔ | ✔ | — |
| Admin | Settings | — | — | — | Leave, payroll and automation settings | ✔ | — |
| Admin | Audit log | — | — | — | ✔ | ✔ | — |
| Platform | Tenants, health, AI usage | — | — | — | — | — | ✔ |

### 4.4 Mobile navigation

- **Bottom tab bar, maximum 5 items, each with an icon and a label.** [CHANGED] Figma's tab bar is text only.
  - Employee: Home · Leave · Pay · Copilot · More.
  - Manager: Home · Approvals · Team · Copilot · More.
- The active tab uses `brand/primary` icon and label plus a 2 px top indicator.
- "More" opens a full-screen list of the remaining permitted destinations.

---

## 5. Components

Each component has one implementation in `components/ui/` (primitives) or `components/patterns/` (composed). Interactive primitives (dialog, popover, menu, select, combobox, tabs, tooltip) wrap **a headless accessible library** (`[DECISION D-D5]`; Reka UI is recommended), so focus management and ARIA are not hand-rolled. Tables use a headless table library (TanStack Table for Vue is recommended) for sorting and selection logic only. All styling comes from the tokens.

### 5.1 Button

| Variant | Look | When to use |
|---|---|---|
| **Primary** [FIGMA] | `brand/primary` fill, white text | The one main action in a region: Save, Submit for approval, Approve |
| **Secondary** [FIGMA] | White fill, `border/strong` outline, `text/primary` | Alternative actions: Cancel, Export, Edit |
| **AI** [FIGMA] | `ai/accent` fill, white text | **Only** to invoke AI: Ask Copilot, Generate draft, Parse resume, Run screening. Never used to approve or commit anything. |
| **Danger** [NEW] | `status/danger` fill, white text | Irreversible or destructive: Reject (in final confirmations), Exit employee, Delete, Cancel run |
| **Ghost** [NEW] | No fill or border, `brand/primary` text | Low-emphasis inline actions: View all, Clear filters |

- **Sizes:** default 40, compact 32. Padding 16 horizontal (12 compact). Icon and label gap 8.
- **States:** hover (darker fill or `bg/subtle` for secondary), pressed, focus (ring), disabled (`bg/subtle` fill, `text/disabled`, `cursor-not-allowed`), loading (spinner replaces the leading icon, label kept, width locked, `aria-busy`).
- **Labels are verb-first and specific:** "Approve leave", not "OK"; "Submit for approval", not "Submit".
- A disabled button that the user might expect to work must explain why, in a tooltip or helper text. For example: "You can't approve your own request."
- **[CHANGED]** Figma's "Review" in the Approvals table is styled like an Info badge, which reads as a status rather than a button. Use a compact Secondary button.

### 5.2 Status badge

Shape [FIGMA]: `radius/sm`, `label` type, padding 8 × 4, soft fill with strong text. A **leading 6 px dot or 12 px icon is mandatory** when the badge conveys state. [CHANGED]

**Badges are domain-mapped, never chosen ad hoc.** The coding agent uses one central status → tone map.

| Tone | Used for (examples) |
|---|---|
| **Success** | Approved, Active, Calculated, Done, Completed, Paid, Ready |
| **Warning** | Pending, Needs approval, Waiting, Draft (payroll), On notice, Exception, Partial |
| **Danger** | Rejected, Failed, Exited, Overdue, Blocked |
| **Info** (brand soft) | Neutral facts: Full time, Interview (stage), Person (source), Probation |
| **AI** (violet soft) | AI draft, Agent draft, AI screened, AI suggestion, AI generated |
| **Neutral** [NEW] (`bg/subtle` + `text/secondary`) | Cancelled, Archived, Not started, Withdrawn |

**Rules:**

- A badge describes state. It is never clickable. If it needs to be clickable, use a button or a link.
- Pipeline **stage** and **AI involvement** are separate badges, never one badge. **[CHANGED]** Figma's "Ranked candidates" uses "AI screened" in the Status column, mixing a pipeline stage with AI processing. Show the stage (Applied / Screening / Interview…) in Status, and "AI scored" as a separate AI badge beside the score.

### 5.3 Data table [FIGMA + rules]

The data table is the most-used component, so it gets the strictest rules.

- **Anatomy:**
  - Toolbar: search, filters, active-filter chips, a "Columns" menu and export on the right.
  - Header row: `bg/subtle`, `label` type, `text/secondary`.
  - Rows: 48 px, 1 px `border/default` bottom.
  - Footer: "Showing 1–25 of 248", page size (25/50/100), pager.
- **Alignment:** text left; numbers and money **right-aligned with tabular figures**; status centre-left; row actions right-aligned in the last column.
- **First column** is the identifying column (name with avatar, or the request title). It is a link to the detail page. It is never a rank number.
- **Row actions:** at most one visible compact button. Further actions go in a "⋯" menu. Never more than 3 inline actions.
- **Sorting:** clickable headers with a direction icon and `aria-sort`. Default sort is stated in the empty-filter state.
- **Selection:** checkboxes only where a bulk action exists. Bulk actions appear in a toolbar that replaces the filter bar while rows are selected ("3 selected · Approve · Clear").
- **Bulk approval is restricted** (see §7.6). **[CHANGED]** Figma has a global "Bulk approve" on the Approvals inbox.
- **Pagination is server-side** (PRD NFR-PERF-05). There is no infinite scroll in tables.
- **Sensitive columns** follow §8: masked by default, with a lock icon in the header for restricted columns.
- **Responsive:** below 1024 px, tables switch to stacked cards (§11). They are not squeezed.
- **Every table implements all five states** in §9.

### 5.4 Forms and inputs

Specified in §6.

### 5.5 KPI tile [FIGMA]

- **Anatomy:** `label` (text/secondary) → value (`display`, tabular figures) → detail line (`caption`).
- **Tones [FIGMA]** colour **only the detail line**: neutral, success, warning, danger or AI. The value always stays `text/primary`.
- **Rules:**
  - At most 4 tiles in a row.
  - Every tile is clickable through to the filtered list it summarises ("On leave today 12" → the leave list for today).
  - A tile's detail line must state its basis: "+6 this quarter", "4.8% of workforce", "Finance approval required".
  - **AI-toned detail lines are used only when the figure itself came from AI.** For example, "2 drafted by agents" is acceptable. A deterministic headcount is never AI-toned.
  - Loading state: skeleton blocks matching the anatomy [FIGMA "Dashboard – Loading"].

### 5.6 Card and section

- **Card:** `bg/surface`, `border/default`, `radius/lg`, padding 16, `title` heading.
- **List rows inside a card** [FIGMA]: `bg/subtle` fill, `radius/md`, padding 12, 12 px gap. Primary text is `body-strong`; the metadata line is `caption` `text/secondary`, with segments separated by " · ".
- **Key–value list** [FIGMA profile]: two columns, label in `text/secondary` (fixed width 152) and value in `text/primary`, 32 px row rhythm.

### 5.7 Tabs [FIGMA]

- Active tab: `brand/primary` text, weight 500, 2 px underline.
- Inactive tab: `text/secondary`.
- Counts are allowed in labels ("Leave 3").
- Tabs switch views of **the same object or list**. They are never used for navigation between modules.
- The selected tab is reflected in the URL (`?tab=`), so it is linkable and works with the back button.

### 5.8 Toggle [FIGMA] and checkbox

- **Toggle**: only for settings that take effect immediately (for example "AI features on"). It must have a visible label.
  - **[CHANGED]** The off state gets a `border/input` outline so it meets 3:1.
  - Changing an AI or privacy setting shows a toast confirmation and is audit-logged.
- **Checkbox**: for form values that are saved with the form, and for table selection.

### 5.9 Approval card [FIGMA dashboard rows + rules]

Used in the Approvals inbox, the dashboard "Pending approvals" list and the decision screens.

- **Anatomy, top to bottom:**
  1. Title: type and subject ("Leave request: Priya Shah").
  2. Metadata: the key facts, with calculated facts labelled ("Balance after: 8 days (calculated)") [FIGMA].
  3. Source badge: Person / Agent draft / System.
  4. Waiting time.
  5. Action.
- **In lists**, the only action is **Review** (a compact secondary button), which opens the decision view. Approve and reject are never available inline for consequential items. Exception: leave and timesheet approvals by managers may offer inline **Approve** with a reject option in the menu, because both are reversible and low risk. `[DECISION D-D6]`
- **The decision view** (drawer or page) contains:
  1. The request details.
  2. Deterministic facts (balance, overlaps, policy limits) in a "Checks" block, each check showing pass or warn.
  3. Optionally an AI decision brief (§7.7), visually separate and labelled.
  4. A comment field: optional for approval, **required for rejection**.
  5. Approve and Reject buttons. Reject uses the Danger style **only in its confirmation**; the first Reject button is Secondary.

### 5.10 Notifications and toasts

- **Toasts** (bottom right; on mobile, top), 4 s, pausable on hover.
  - Used only for confirmations of the user's own actions ("Leave request sent to Neha Kapoor").
  - Errors that need action do **not** use toasts. They use inline callouts.
- **Notification centre:** a list grouped by Today, Earlier. Unread items have a 6 px brand dot and `body-strong` titles. Each item deep-links to its record.
- **Callout (inline banner):** soft status fill, icon, `body-strong` title and body text, with optional actions. Tones are info, success, warning, danger and AI.

### 5.11 Modal and drawer

- **Modal:** maximum width 560, `radius/lg`, `shadow/overlay`, with an overlay scrim.
  - Focus is trapped. Esc closes, unless there are unsaved changes, in which case "Discard changes?" is confirmed first.
  - The title in the header is `heading`. Actions are right-aligned in the footer: primary rightmost.
- **Confirmation dialog** is required for consequential, irreversible actions. It names the action and the object ("Lock December 2026 payroll for 248 employees? This cannot be undone."). The confirm button repeats the verb ("Lock payroll").
- **Drawer:** 480 px from the right, for previews and decision views opened from lists.

### 5.12 Avatar and person reference

- An initials avatar (soft brand fill, `label` text) [FIGMA]. **No profile photos in the MVP** (privacy, and they are not needed).
- A person reference is name plus a hover card (designation, department) on desktop.

### 5.13 Empty, loading and error blocks

Specified in §9 and built as shared components so every screen uses the same ones.

### 5.14 Component inventory and Figma coverage

| Component | In Figma | Action |
|---|---|---|
| Button (Primary / Secondary / AI) | ✔ | Add Danger and Ghost variants, sizes and states |
| Badge (5 tones) | ✔ | Add Neutral tone and icon or dot slot |
| Nav item (Default / Active / AI active) | ✔ | Add icon slot, count badge, group heading, collapsed state |
| Input field (Empty / Filled) | ✔ | Add Focus, Error, Disabled, Read-only and Masked states; select, textarea, date, file upload |
| KPI tile (5 tones) | ✔ | Add loading skeleton and link affordance |
| Tab (Active / Inactive) | ✔ | Add count |
| Toggle (On / Off) | ✔ | Fix the off-state contrast |
| Data table, approval card, callout, modal, drawer, toast, citation chip, chat message, agent step, prediction card, masked field, empty state, pagination, filter chip | Shown only as one-off layers inside screens | **Promote to Figma components** before the 9 Jan review |

---

## 6. Forms

### 6.1 Layout

- **Single column, labels above inputs** [FIGMA]. Maximum width 720.
- Two-column layouts are allowed only for tightly paired short fields (start and end date, city and PIN code).
- Group fields into **sections** with a `title` heading and an optional one-line description. Long forms (Add employee) use sections and a sticky in-page section index on desktop. Do not use multi-step wizards unless the steps truly depend on each other.
- **Sticky action bar** at the bottom of T4 pages: primary action on the right ("Save employee"), Cancel to its left, and on the far left a "Last saved…" or "Unsaved changes" indicator.

### 6.2 Fields

- **Label** (`label`, `text/secondary`, always visible; never placeholder-only).
- **Required vs optional:** mark the **optional** fields with "(optional)" in the label, because most HR fields are required. State this convention once at the top of each long form.
- **Helper text** below (`caption`, `text/secondary`), for format or policy hints: "As on PAN card".
- **Placeholder text** is for examples only ("e.g. Senior Backend Engineer"), in `text/muted`.
- **Read-only fields** show their value as plain text in a key–value layout, not as disabled inputs.
- Use **specific controls**: date pickers for dates; a select for 7 or fewer options; a searchable combobox for longer lists (employees, departments); radio cards for 2–3 meaningful choices (leave type with its balance shown on each).
- **Money inputs:** a ₹ prefix, right-aligned, en-IN grouping applied on blur.
- **Units are always shown** ("days", "hours", "%").

### 6.3 Validation and errors

- **Validate on blur and on submit**, never on every keystroke (except for live counters).
- **Error styling:** 1 px `status/danger` border, an error icon and the message under the field in `status/danger` `caption`. The message is linked with `aria-describedby`.
- **On submit with errors:** an error summary callout at the top lists the errors as links to the fields, focus moves to the summary, and the user's input is never cleared.
- **Server errors map to fields** where possible (the PRD requires specific errors, such as leave overlap). They show the server's specific reason: "Overlaps with your approved leave on 13 Dec", not "Invalid dates".
- **Rule-engine feedback is live and visible** while filling in rule-driven forms. Example: the Request leave modal shows "Working days: 3 · Balance after: 4 days (calculated)" before submission [FIGMA modal]. This is deterministic, never AI.

### 6.4 Saving behaviour

- **Explicit save for records.** Autosave is only for long free-text drafts (reviews, the JD editor), shown as "Draft saved 09:14".
- **Unsaved-changes guard** on navigation away.
- **Double-submit is prevented** (loading button). A successful save shows a toast and either returns to the detail page or stays put, as the form type dictates.

---

## 7. AI-specific patterns

All AI patterns share the **AI provenance kit**, a set of rules applied to every AI artefact:

1. **Label.** An AI badge ("AI draft", "AI suggestion", "AI scored") or a violet "Copilot" label on the artefact.
2. **Container.** AI-produced blocks sit on `ai/soft` or carry a 2 px `ai/accent` left rule. Deterministic data inside an AI response (balances, amounts) is shown in a **neutral `bg/subtle` "fact block"** with a source caption ("Calculated by the leave service") [FIGMA Copilot]. AI must never appear to own a calculated number.
3. **Details on demand.** An "About this result" disclosure showing model and provider, prompt version, generated time and the inputs used (by category, never raw personal data).
4. **Feedback.** "Helpful / Not helpful / Report incorrect source" [FIGMA] on answers and drafts.
5. **Editable.** Every AI draft opens editable. The saved version is the human's, and the record notes "Edited from an AI draft".
6. **Degradation.** Every AI entry point has a non-AI path. If AI is off, over budget or failing, the UI says so plainly and the manual path stays (§9.3).

### 7.1 HR Copilot panel and page [FIGMA "AI Copilot – Cited answer", "No source found", "History", "Mobile – HR Copilot"]

**Surfaces:**

- **Full page (T5).** Conversation in the centre (max width 760) and a **Sources panel** on the right (340) [FIGMA].
- **Docked panel [NEW].** Opened from the top-bar button on any page. A right drawer of 420 px containing conversation and sources stacked (sources collapse under each answer). The docked panel keeps page context and does **not** read the current page's data. `[DECISION D-D7]`
- **Mobile.** Full screen, with sources as an expandable list under each answer.

**Header text:** "Answers come only from your organisation's documents and are cited. Calculations come from the leave and payroll services, not the model." [FIGMA] This is shown on first use and kept as a collapsible info line.

**Messages:**

- **User message:** right-aligned bubble, `brand/primary` fill, white text, `radius/lg` [FIGMA].
- **Copilot answer:**
  - A white card with the header "Copilot · Grounded in N documents" [FIGMA].
  - The answer text follows (max 72 characters per line).
  - **Citation markers** `[1]` `[2]` are small `ai/soft` chips. They sit **inline at the end of the sentence they support**, not floating at the right edge as in Figma [CHANGED]. That way each claim visibly maps to a source (PRD FR-RAG-04).
  - Hovering or focusing a marker highlights the matching source card. Clicking it opens the source passage.
- **Fact block:** neutral `bg/subtle` row with the value and a source caption on the right ("Calculated by the leave service") [FIGMA].
- **Deep link to action:** when a question implies an action ("apply for leave"), the answer ends with a secondary button such as "Open leave request" (pre-filled). The Copilot never performs the action (PRD FR-RAG-07).

**Sources panel [FIGMA]:**

- One card per source, numbered to match the markers: number chip, document title, "Section 4.2, page 6", and a two-line quoted excerpt in `caption`.
- Each card opens the document viewer scrolled to that passage, with the passage highlighted.
- Footer note: "Only documents you have permission to read are searched." [FIGMA]

**Streaming:**

- On send, the user bubble appears immediately. The answer card shows "Searching your documents…" (step 1), then "Writing answer…" (step 2). These are real pipeline phases, not fake progress.
- Tokens then stream into the card.
- **Citations render as they arrive.** Sources animate into the panel once retrieval completes, which is before generation finishes.
- A **Stop** button replaces Send while streaming. A stopped answer is marked "Stopped. Answer may be incomplete."
- The streamed text sits in an `aria-live="polite"` region, announced per sentence rather than per token.
- Auto-scroll follows the stream only while the user is at the bottom. If the user scrolls up, a "Jump to latest" chip appears.

**Not-found state [FIGMA "No source found"]:**

- A **neutral info callout**, not warning. [CHANGED] A missing document is not a fault.
  - Title: "I couldn't find this in your organisation's documents".
  - Body text explains: "…so I won't guess."
  - Actions: "Ask HR" (primary) and "Rephrase" (secondary) [FIGMA].
- There is never an uncited policy answer.

**Composer:**

- Multi-line, growing up to 6 lines. Enter sends; Shift+Enter adds a new line.
- Placeholder: "Ask about policies, benefits or your own leave and payslips…" [FIGMA].
- Character limit with a counter in the last 10%.
- Suggested starter questions appear only in the empty state, generated from the categories of the organisation's documents, never invented.

**History:** a list of past conversations by date. Each can be deleted by the user ("Delete conversation", with a confirmation).

### 7.2 Agent run timeline [FIGMA "Agents – Run detail", "Run history", "Workflows"]

**Layout (T5):**

- Header: "Onboarding: Priya Shah", with a status badge and "Started 09:12 by Isha Patel".
- Main area: a **vertical step timeline**.
- Right panel: **Run details** [FIGMA]:
  - Workflow
  - Acts as (user)
  - Permissions
  - Model layer
  - Run ID (mono)
  - "Every step recorded in the audit log"

**Step row [FIGMA]:**

- A status icon plus dot on a connecting vertical line (the line is [NEW]: Figma uses separate boxes; the connector shows sequence).
- Step title (`body-strong`), then a metadata line: **tool name in mono** · result summary ("Tool: documents.fetch · 3 files").
- **Deterministic steps are labelled as such** ("Rule engine · within band") [FIGMA]. They are not violet.
- Status badges: Done (success), Running (brand, with an animated spinner), Waiting for approval (warning, highlighted row) [FIGMA], Failed (danger, with "Retry step"), Skipped (neutral).
- Each row expands to show its inputs and outputs, in readable form, with sensitive fields masked (§8).

**Human gate [FIGMA]:**

- The waiting step is highlighted: `status/warning-soft` fill, `status/warning` outline.
- It holds the **proposed actions** list (§7.3) directly beneath it.

**Run states:** Running · Waiting for approval · Completed · Completed with rejections · Failed · Cancelled. Cancel run is a secondary button with a confirmation [FIGMA].

**Live updates:** steps stream in by polling or server-sent events. New steps fade in (150 ms). Status changes are announced politely to screen readers.

### 7.3 Human-approval screen ("Action review") [FIGMA run detail + "Mobile – Agent approval"]

This pattern is mandatory for every agent-proposed or AI-drafted consequential action (PRD §8, H13 and H14).

- **Heading:** "N proposed actions need your review". **This is an approval point, not a notification.**
- **One card per proposed action:**
  - Action type icon and title ("Create employee record", "Assign course: Information Security Basics", "Send welcome email").
  - "Proposed by Onboarding agent", with an AI badge.
  - **Rationale** (1–2 lines, AI-written, labelled).
  - **What will change**: a diff-style summary (field → value; new values marked), plus the target record.
  - Links to any sources (policies) used.
  - **Per-action controls:** **Approve**, **Edit** (opens the prefilled form or editor) and **Reject** (requires a reason).
  - After a decision, the card shows the outcome badge (Approved / Edited & approved / Rejected) with the actor and time. Executed actions then show Executed or Failed (with retry).
- **"Approve all remaining"** is **not offered** for agent proposals. Each action requires its own decision. `[DECISION D-D8]` This adds friction, deliberately, at consequential points.
- **Email actions** show the full rendered email (recipient, subject, body) before approval. The button label is "Approve and send" [FIGMA].
- **Primary-position rule:** the human's commit button is teal (brand), never violet. Violet means "AI did this"; teal means "you are deciding".
- **Footer note:** "Nothing is executed until you approve it. Approved actions run with your permissions and are recorded in the audit log."

### 7.4 Prediction card (attrition-risk indicators) [FIGMA "Analytics – Individual indicators", "Attrition indicators"]

**Anatomy:**

1. **Header:** the subject (team, or an individual for HR only) and the visibility note "Shown to HR only · Access logged in audit trail" [FIGMA].
2. **Band, not number:** a band badge (Low / Elevated / High) [FIGMA "Elevated"]. **No precise percentage probability** is shown (PRD FR-PRED-03). Band tone: Low = neutral, Elevated = warning, High = danger. All bands carry the AI marker, because the band comes from an ML model.
3. **Confidence** (§7.5): a separate badge, "Medium confidence" [FIGMA], with a "What does this mean?" disclosure.
4. **Contributing factors:** horizontal bars [FIGMA] in `ai/accent`, sorted by contribution.
   - **[CHANGED]** Figma labels the bars "80%", "65%", which reads as probabilities. Use relative wording without false precision: bar length plus "Strong / Moderate / Minor influence".
   - Each factor shows its **plain-language observed value**: "Overtime: 22 h/week avg, last 8 weeks".
   - Factors only from PRD FR-PRED-02.
5. **Disclaimer (always visible, `caption`, `text/secondary`):** "This is an early signal to start a conversation. It does not predict that this person will leave and must not be used for any employment decision." [FIGMA] Plus: "Protected attributes are never used." [FIGMA]
6. **Model card link:** model version, training data summary, last scored date.
7. **Actions:** only supportive, non-consequential ones.
   - **No "Add private note".** [CHANGED] Notes on risk indicators are not in the PRD (decision D-D9).
   - **[CHANGED]** Remove "Plan stay interview" as a *primary* (teal) button. It frames the score as a call to action. Make it a secondary link to guidance, or drop it.
   - No buttons that trigger HR processes.

**Team aggregate view (managers):**

- A distribution across bands with counts, no names.
- A **minimum group size of 5**: smaller groups show "Not enough people to show this safely". [NEW]

### 7.5 Confidence and uncertainty display (all AI and ML outputs)

| Situation | Display |
|---|---|
| ML band with model confidence | Band badge, then a separate confidence badge (High / Medium / Low confidence), with an explanation disclosure. Never merge them ("High risk (92%)"). |
| Low confidence | Warning-toned confidence badge, plus a caption: "Treat with extra caution: limited data for this person." |
| AI criterion judgement (resume) | Met / Partially met / Not met / **No evidence**. "No evidence" is a neutral grey badge, visually distinct from "Not met", because the AI found nothing either way. |
| AI extraction (parsed resume, skills) | Each extracted field shows its source snippet on hover. Fields the model could not extract are shown as empty with "Not found in resume", never guessed. |
| RAG retrieval | "Grounded in N documents". If grounding fails, the not-found state appears (§7.1). There is no confidence percentage, because LLM self-reported confidence is not meaningful. |
| Overall candidate score | Shown as a number **with its derivation** ("4 of 5 must-haves met; weights applied") and an "AI scored" badge. Not a bare "91%". **[CHANGED]** Figma "Ranked candidates" shows a bare percentage in a violet badge. |
| Forecast or projection (if built) | A range band, not a single line, labelled "Projection". (Headcount forecasting is out of scope in the PRD; see §16.) |

**Rules:**

- **Never show more precision than the method has.** No decimals on AI scores, and no percentages on LLM judgements.
- **Uncertainty is shown in words and badges, not colour alone.**
- AI ranking lists show the caption "Ranking is a starting point. Recruiters can view and move any applicant, and scores are logged for audit." [FIGMA]

### 7.6 Candidate screening (AI recruitment) [FIGMA "Recruitment – Ranked candidates", "Candidate", "Resume upload"]

**Ranked list (T1 table):**

| Column | Content |
|---|---|
| Candidate | Name |
| Stage | Info badge |
| AI score | Derivation chip plus AI badge |
| Key evidence | Top 2 criteria met |
| Gaps | Unmet must-haves |
| Action | Review |

Drop the "Rank" first column: the sort order already shows rank, and a "1, 2, 3" column overstates certainty. **[CHANGED]**

**Blind review mode [NEW], PRD FR-AIR-02:**

- A toggle on the ranked list hides names, contact details and institutions. Candidates are shown as "Candidate A7".
- The toggle is on by default during the Screening stage. `[DECISION D-D10]`
- Identity is revealed when the candidate is moved to Interview, or explicitly by the user (logged).

**Candidate detail (T5):**

- Left: the resume viewer. Right: a **criterion-by-criterion evidence list**. Each criterion shows:
  - the judgement badge;
  - the quoted evidence (highlighted in the resume when clicked);
  - an "Override" control, where the recruiter's override sets the judgement shown and records the change.
- Stage changes (Reject / Move to offer) are human actions at the top right. Reject requires a reason and a confirmation.

**Resume upload:**

- Drag and drop or file picker; multiple files allowed.
- Per-file progress: Uploading → Parsing → Ready to review / Failed (reason).
- Parsed profiles open for **correction before scoring**.

**Bulk actions:** bulk "Move to Screening" is allowed. **Bulk reject is not allowed.** **[CHANGED]**

### 7.7 Decision brief (AI decision support) [NEW, PRD FR-AUTO-03/04]

- Appears inside the decision view, **below** the deterministic Checks block, in a collapsible `ai/soft` panel titled "Decision brief · AI summary".
- It contains facts in short bullets (team overlap, deadlines, balance) and the relevant policy clause **with a citation chip**.
- **It contains no recommendation**: no "Suggest: approve", no traffic light.
- The panel closes with the caption: "Summary of facts and policy only. The decision is yours."

### 7.8 AI drafts (JD, review summary, welcome email, interview questions)

- The **draft panel** sits beside or above the editor: "AI draft · Generated 09:14 from: job criteria, level" (AI badge).
  - Actions: **Insert into editor** and **Regenerate** (with optional instructions).
  - The draft is never written straight into the saved field.
- **Review drafts never contain or suggest a rating** (PRD FR-SKL-05). The rating control sits outside the AI panel, empty until the manager sets it.
- After insertion, the editor shows a subtle "Includes AI-drafted text" marker until the text is edited. The record keeps that fact for audit.

### 7.9 AI settings and usage (Org Admin) [FIGMA "Settings – AI", "AI usage", "AI call logs"]

- Per-feature toggles with a one-line description of what data each feature sends to the AI provider (PRD FR-LLM-08 allow-list, in human language).
- Budget meter: usage against the monthly cap, with warning at 80% and stop at 100%.
- The call log table shows metadata only: no prompt bodies unless debug is on, in which case a visible warning banner is shown.

---

## 8. Sensitive data, permissions and masking

Privacy must be **visible in the UI**, not only enforced invisibly on the server.

### 8.1 Sensitivity markers

| Class (PRD §15.1) | UI treatment |
|---|---|
| Internal | No marker |
| Confidential (reviews, attendance, AI scores, risk) | A section-level visibility note in `caption`, for example "Visible to you, Neha Kapoor (manager) and HR" |
| Restricted (bank, PAN, UAN, ESI, salary, DOB, address) | A lock icon on the field label, masked by default, and reveal logged |

### 8.2 Masked field pattern [FIGMA "Reveal (logged)"]

- **Default display:** partial masking in the value's natural format.
  - Phone: `+91 98•• ••210` [FIGMA].
  - Bank account: `•••• •••• 4821`.
  - PAN: `••••••234F`.
  - Salary: `••••••••` [FIGMA].
- Masked values sit in a `sensitive/fill` row with a lock icon and the label "Restricted".
- **Reveal control:** a secondary compact button, **"Reveal (logged)"** [FIGMA]. The wording must say that the reveal is logged.
  - On click, the value is fetched (not pre-loaded) and shown for **60 seconds or until the user navigates away**, then masked again.
  - An audit entry is created.
  - A caption shows "Revealed 09:14 · logged".
- **No permission:** the value shows as "Hidden" with a lock icon and the caption "Shown to HR only" [FIGMA "Emergency contact: Shown to HR only"]. There is **no reveal button**, and the value is never sent to the client.
  - **[CHANGED]** Figma's profile shows "Shown to HR only" on what looks like the HR view. Show the actual value, masked or revealed, to HR. The "Shown to HR only" text is the non-HR view.
- **Copy and export:** masked fields are never copyable while masked. Exports mask restricted columns unless the exporter has permission and confirms "Include restricted data (logged)".

### 8.3 Permission visibility

- **Hide, don't disable, actions the user can never perform** (for example, an employee never sees "Approve"). **Disable with a reason** actions the user could perform in another state ("You can't approve your own request", "Payroll is locked").
- **Permission-restricted sections** in a shared view (for example, a manager viewing a report's profile) render a compact "Restricted section" placeholder ("Payroll details are visible to HR only") instead of silently vanishing. Users should know something exists and who can see it. Tabs the user can't access are hidden; sections inside allowed tabs use the placeholder.
- **"Viewing as" context** on sensitive screens: a caption under the page title such as "You're viewing as HR Manager · Access logged". [NEW]
- **Audit trail access:** HR and Org Admin see a "History" tab on employee and payroll records, showing who changed or revealed what and when (from the audit log).

### 8.4 Data on screen: never show

- Full statutory IDs or bank numbers in lists, tables, notifications, emails, toasts or the browser tab title.
- Personal data in URLs (use IDs).
- Other employees' salary or risk data in any employee- or manager-facing view outside the permission matrix (PRD §14).

---

## 9. Loading, empty and error states

Shared components implement these states, so every screen behaves the same.

### 9.1 Loading

| Case | Pattern |
|---|---|
| First load of a page or region | **Skeletons** that match the final layout (KPI tile skeletons, table row skeletons) in `bg/subtle` [FIGMA "Dashboard – Loading"]. The page header and nav render immediately; the subtitle may read "Loading…". |
| Refetch with data already shown | Keep the data and show a thin 2 px progress bar at the top of the region. No skeleton flash. |
| Action in progress | Loading button (§5.1). For actions over 2 s, an inline status line ("Calculating payroll for 248 employees…"). |
| Long-running background job (payroll run, ingestion, parsing, agent run) | A **job status row or badge**: Queued → Processing (with determinate progress if known) → Ready / Failed. The user may leave the page; completion triggers a notification. |
| Skeleton timing | Show skeletons only after 150 ms (to avoid flicker), and keep them for at least 300 ms once shown. |

### 9.2 Empty states

| Type | Content | Example |
|---|---|---|
| **First use** | Title (what goes here), one line on why it matters, a primary action **only if the user can take it** | "No leave types yet" · "Create leave types to let employees request leave." · [Create leave type] |
| **Filtered / no results** | "No results match these filters", the active filters shown, [Clear filters] [FIGMA "Employees – No results"] | |
| **Nothing to do** (queues) | A positive and calm message with no action | "No approvals waiting. You're all caught up." |
| **Role-limited** | Explains why it is empty for this role | "You don't have any direct reports, so there's nothing to approve." |
| **AI not configured** | "Upload policy documents to start using HR Copilot", plus an action for HR or Org Admin; employees see "HR hasn't added any documents yet." | |

Empty states use text, plus at most one small outline icon (48 px, `text/muted`). **No illustrations.**

### 9.3 Errors

| Case | Pattern |
|---|---|
| Field validation | §6.3 |
| Region failed to load | Inline danger callout inside the region: "Couldn't load approvals." [Retry]. The rest of the page stays usable. |
| Page-level failure (500, network) | Full-page error template: short title, plain-language explanation, [Retry] and [Go to Home], plus a **request ID** in mono for support. |
| 403 Access denied [FIGMA] | "You don't have access to this page." · "If you think you should, contact your administrator." · [Go to Home]. It never reveals what the resource is. |
| 404 Not found [FIGMA] | "We can't find that page." The same template is used for cross-tenant IDs (PRD FR-AUTH-07). |
| 409 Conflict | Warning callout: "This payroll run was locked by Isha Patel at 10:02." [Reload] |
| Session expired [FIGMA modal] | The modal asks the user to sign in again, and after sign-in the user returns to the same page. Unsaved form data is preserved in memory where possible. `[DECISION D-D16]` The modal opens over the current page (and over any open dialog) without leaving it, so the page and its typed input stay as they were. It shows the account, asks only for the password, and cannot be dismissed: Esc and clicks outside do nothing, and its actions are [Sign out] and [Sign in]. A save that failed because the session ended says "Your session expired before this was saved. Sign in again, then try again." |
| Offline | A persistent top banner (warning): "You're offline. Changes can't be saved." Save buttons are disabled with a reason. |
| Upload error [FIGMA "Documents – Upload error"] | A per-file row with the reason ("File type not supported. Upload PDF, DOCX, MD or TXT"), with Retry and Remove. |
| **AI provider degraded** | **Warning** callout (not danger): "AI is responding slowly. Using backup provider; answers may take longer." [CHANGED from the danger style] |
| **AI unavailable** | Warning callout plus the manual path: "AI screening is unavailable right now. You can still review candidates manually." |
| **AI disabled or over budget** | Info callout: "AI features are turned off by your administrator" or "Monthly AI limit reached". The feature entry point stays visible with this reason. |
| **AI output failed validation** | "Couldn't process this automatically. Please review or enter it manually." The manual form opens pre-filled with whatever was valid. |
| Agent step failed | The step row turns danger and shows the error summary, with [Retry step] and [Cancel run]. |

**Error copy rules:** say what happened, why if known, and what to do next. Never blame the user. No codes or stack traces apart from the request ID. Never say "Oops".

---

## 10. Interactions and animation

### 10.1 Motion tokens [NEW]

| Token | Duration | Easing | Use |
|---|---|---|---|
| `motion/instant` | 100 ms | ease-out | Hover, pressed, focus colour changes |
| `motion/fast` | 150 ms | ease-out | Fade-in of new rows and steps, tooltip, dropdown |
| `motion/base` | 200 ms | ease-out (enter), ease-in (exit) | Modal, drawer, accordion |
| `motion/slow` | 300 ms | ease-in-out | Sidebar collapse, docked Copilot panel |

### 10.2 Rules

- Animate **opacity and transform only**, never layout properties.
- Motion explains a change (where something came from or went). It is never decorative.
  - No bouncing, parallax, typing-cursor theatrics beyond a simple blinking caret during streaming, celebratory confetti, or shimmer gradients. Skeletons are static `bg/subtle` blocks, or use a subtle opacity pulse at most.
- **`prefers-reduced-motion`:** every transition drops to an instant change. Streaming text still streams; that is content, not decoration.
- **Optimistic UI** only for low-risk toggles (mark a notification read, collapse a section). **Never** for approvals, payroll, stage changes or anything audited. Those wait for the server.
- **Hover is never the only way** to reveal an action or information. Keyboard focus shows the same, and touch has a tap equivalent.
- **Keyboard shortcuts [NEW], minimal:**
  - `/` focuses search;
  - `Ctrl/⌘ K` opens the docked Copilot;
  - `Esc` closes the top layer;
  - `J`/`K` move through approvals in the decision drawer.

  Shortcuts are listed under "Keyboard shortcuts" in the user menu.
- **Undo:** for reversible, low-risk actions (archive a notification, remove a filter), a toast with Undo (5 s). Consequential actions use a confirmation, never undo.

---

## 11. Responsive behaviour

| Breakpoint | Width | Layout |
|---|---|---|
| `sm` | < 640 | Mobile: bottom tab bar, single column, full-screen modals (sheets) |
| `md` | 640–1023 | Tablet: sidebar hidden behind a menu button; single column; context panels become drawers |
| `lg` | 1024–1279 | Small desktop: collapsed sidebar (64 px icons); context panel becomes a drawer |
| `xl` | ≥ 1280 | Full desktop: sidebar 240, context panel inline (Figma frames are 1440 wide) |

**Mobile scope** follows the PRD NFR-UX-01: **employee self-service and manager approvals are designed for mobile.** HR and admin work (payroll runs, policy setup, recruiting pipelines, analytics, agent runs) is **desktop-first**. On mobile those screens remain usable (no broken layout), but they are not optimised.

**[CHANGED]** Figma includes mobile frames for Recruitment, Analytics, Employees directory and Employee profile. These are lower priority. Keep them as reference, but do not build mobile-specific layouts for them in the MVP. `[DECISION D-D11]`

**Component rules:**

- **Tables → stacked cards** below `lg`. Each card shows the identifying field (title), 2–3 key fields and the status badge, with the row action as a full-width button.
- **KPI row:** 4 → 2 × 2 (`md`) → horizontal scroll strip or 2 × 2 (`sm`).
- **Forms:** already single column. Sticky action bar at the bottom on mobile.
- **Copilot:** full-screen; sources collapse under each answer.
- **Agent approval on mobile** [FIGMA "Mobile – Agent approval"]: one proposed action per screen, with Approve / Edit / Reject. Edit may redirect to desktop for complex records, which is stated plainly.
- **Touch targets ≥ 44 px.** Compact (32 px) controls are desktop-only.
- No horizontal page scroll at any breakpoint down to 320 px (WCAG reflow).

---

## 12. Accessibility (WCAG 2.1 AA, required)

| Area | Requirement |
|---|---|
| Contrast | Text ≥ 4.5:1 (≥ 3:1 for 18 px or larger, or 14 px bold). UI component boundaries and focus indicators ≥ 3:1. The tokens in §2.1 are corrected for this; measured values are listed there. |
| Colour independence | Status, AI provenance, chart series and validation never rely on colour alone. Always add text, an icon or a pattern. |
| Keyboard | Every interactive element is reachable and operable by keyboard in a logical order. No keyboard traps (modals trap focus intentionally and release on close). A **"Skip to content"** link comes first in the tab order. |
| Focus | A visible 2 px `focus/ring` with 2 px offset on every focusable element. Never removed. On route change, focus moves to the page `<h1>`. On modal open, focus moves to the first field or the title; on close, it returns to the trigger. |
| Semantics | Real `<button>`, `<a>`, `<table>`, `<label>` and landmark elements (`header`, `nav`, `main`, `aside`). Tables have `<th scope>` and a caption (it may be visually hidden). |
| Forms | Every input has a programmatic label. Errors are linked by `aria-describedby`, and the error summary gets focus on failed submit. Required fields use `aria-required`. |
| Live regions | Toasts use `role="status"` (errors use `role="alert"`). The streaming Copilot answer uses `aria-live="polite"`, announced per sentence. Agent step changes and job completions are announced politely. |
| Masked data | Masked values have an accessible name: "Bank account, restricted, hidden". The reveal button is labelled "Reveal bank account. This is logged." |
| Charts | Every chart has a text summary and a "View as table" alternative. |
| Motion | `prefers-reduced-motion` respected (§10). |
| Zoom and reflow | Usable at 200% zoom and at 320 px width without horizontal scrolling. |
| Language | `lang="en-IN"`. Plain language, short sentences. Avoid HR jargon in employee-facing copy, or explain it on first use ("LOP (loss of pay)"). |
| Testing | Automated axe checks in the Playwright E2E runs for journeys J1–J6. A manual keyboard-only pass and one screen-reader pass (NVDA or VoiceOver) on core flows, recorded in the project report. |

---

## 13. Page-level layout guidance

Each page maps to a template (§3.2), names its key components and lists its AI and sensitive-data obligations. The Figma frame is listed where one exists.

| Page | Template | Key content and rules | Figma frame |
|---|---|---|---|
| Login, Forgot password, Reset, Accept invite | Centred card, max 400, on canvas | Product name and wordmark, form, generic errors ("Email or password is incorrect"), no account enumeration | Login, Auth – Forgot password, Mobile – Login |
| Employee home | T3 | Check-in card (primary action), leave balance tiles (by type), quick actions, upcoming holidays, Copilot entry | Employee – Home, Mobile – Employee home |
| Manager home | T3 | KPIs (team present today, on leave, pending approvals), approvals list (8 cols), team calendar strip (4 cols) | Mobile – Manager dashboard |
| HR home | T3 | KPIs (headcount, on leave, open positions, pending approvals) [FIGMA]; approvals (8 cols) + AI insights (4 cols, AI-styled panel, with the disclaimer at the top, not the bottom). **[CHANGED]** Figma's insights panel stretches to full height while mostly empty; size it to its content. | Dashboard – HR Manager |
| Employees directory | T1 | Search, department/location/status filters, table (name, code, designation, department, manager, status) | Employees – Directory, No results |
| Employee profile | T2 | Identity card (avatar, name, designation · department · manager, status and type badges) + tabs; restricted fields per §8; History tab for HR | Employees – Profile |
| Add employee | T4 | Sections: Identity, Job, Personal, Statutory (restricted), Bank (restricted), Salary and leave policy. Restricted sections show the lock and "Visible to HR only". | Employees – Add employee |
| Attendance (self) | T1 variant | Today card (check in/out), month calendar with status per day (icon + label), regularisation requests list | Attendance & Leave, Attendance – Daily log |
| Leave (self) | T1 variant | Balance tiles, [Request leave] modal with live calculation, history table | Modal – Request leave, Mobile – My leave |
| Leave policy setup | T4 / T6 | Leave type table and editor; rule fields with units; preview of the accrual result for an example joiner (deterministic) | Attendance – Leave policy setup |
| Holiday calendar | T1 | Year list grouped by month; location filter | Attendance – Holiday calendar |
| Approvals inbox | T1 + drawer | Tabs by type with counts [FIGMA]; table (request, from, summary, source badge, waiting, Review); the decision drawer follows §5.9; bulk rules in §7.6 and §5.3 | Approvals – Inbox, Mobile – Approvals |
| Payroll run | T2 | KPIs (gross, net, exceptions, status) [FIGMA]; exceptions table first if any; employee lines table; the run status stepper Draft → Under review → Approved → Locked; the footer note "calculated by deterministic rules, never AI" [FIGMA]; approve and lock confirmation (§5.11). **[CHANGED]** Figma says "Finance approval required"; the PRD has no Finance role, so it is "HR Manager approval required". | Payroll – December run |
| Payslip | Document view | A printable layout (A4 proportion) with components, calculation basis and download PDF; employee sees only their own | Payroll – Payslip, Mobile – Payslip |
| Salary structure | T4 | Component table with type (fixed / % of / statutory) and an example calculation preview | Payroll – Salary structure |
| Jobs list / New job | T1 / T4 | The criteria editor (must-have, nice-to-have, experience) is the core of the form; [Generate JD draft] is an AI button with the draft panel (§7.8) | Recruitment – Job openings, New job |
| Pipeline | T1 (list) | Stage tabs with counts; table per stage. **[CHANGED]** Use a list, not a Kanban board (the PRD's ATS is Tier 2). `[DECISION D-D12]` | Recruitment – Pipeline |
| Ranked candidates / Candidate | T1 / T5 | §7.6 | Recruitment – Ranked candidates, Candidate, Resume upload |
| Interview record | Modal / T4 | Manual date and time, interviewers, per-criterion feedback. No calendar integration (PRD out of scope). | Recruitment – Schedule interview (rename to "Add interview") |
| OKRs | T1 + detail | Objective cards with key-result progress bars (deterministic, brand colour), check-in drawer | Performance – OKRs, New objective |
| Review form | T4 | Self or manager sections; the AI draft panel for managers (§7.8); a rating control outside the AI area | Performance – Review form |
| Timesheet | Grid form | Week grid (projects × days) with row and column totals, Submit; manager approvals list | Projects – Timesheet, Timesheet approvals |
| Projects | T1 | List of projects and tasks (list only; see §16) | Projects – Board (convert to list), Task detail |
| Learning | T1 + T2 | Catalogue and assigned courses; course detail with "Mark complete" | Learning, Catalogue, Course detail |
| Skills | T2 tab | Confirmed skills, AI suggestions to confirm (§7.5), gaps against role, recommended courses | Employees – Skill profile, Analytics – Skills |
| Documents (policies) | T1 | Upload with audience selector; ingestion status column (§9.1); replace and delete | Documents – Knowledge base, Upload error |
| HR Copilot | T5 | §7.1 | AI Copilot – Cited answer, No source found, History |
| Agents | T1 + T5 | Run history list; run detail with timeline and action review (§7.2–§7.3); a start-workflow entry point for the onboarding workflow only | Agents – Run detail, Run history, Workflows |
| Workforce insights | T3 + T2 | Team aggregates (§7.4) and the individual view for HR | Analytics – Attrition indicators, Individual indicators |
| Analytics overview | T3 | Deterministic charts (headcount, joiners and exits, leave utilisation, payroll cost trend) following §2.3 | Analytics – Overview |
| Audit log | T1 | Filters (actor, entity, action, date); rows expand to show the change summary; export | Audit log |
| Notifications | List | §5.10 | Notifications |
| Settings (org, users, roles, AI, AI usage, call logs) | T6 | Roles page shows the **fixed** role permission matrix read-only (PRD D-01: no custom roles) | Settings – Organisation, Users, Roles, AI, AI usage, AI call logs, My account |
| Compliance | T1 | Privacy acknowledgements list; "My data" export (employee) | Compliance – Policy acknowledgements, Data requests |
| Errors | Full-page template | §9.3 | Error – 403, Error – 404, Modal – Session expired |
| Super Admin console | T1 / T3 | Tenants table with metadata only; platform health; aggregate AI usage | **None.** Needs design. |

---

## 14. Content and voice

- **Plain, calm and specific.** "Leave request sent to Neha Kapoor", not "Success!"
- **Name the actor and the source:** "Calculated by the leave service", "Drafted by Onboarding agent", "Approved by Isha Patel at 10:02".
- **AI speaks in the first person only inside the Copilot**, and never claims certainty it doesn't have ("I couldn't find this… so I won't guess" [FIGMA]). Everywhere else, AI output is described in the third person ("AI draft").
- **No anthropomorphic agent names or avatars.** Agents are named by function: "Onboarding agent".
- **Consistent vocabulary:**
  - **Approve / Reject**, not Accept / Decline.
  - **Request**, not Apply, for leave (the action is "Request leave").
  - **Employee**, not Resource.
  - **Leave**, not Leaves.
- **Use the organisation's terms** where they are configured (leave type names, designations).

---

## 15. Implementation notes (Vue 3 + Tailwind)

No code is prescribed here, only structure, so that the coding agent builds this consistently.

1. **Tokens.** All §2 tokens are defined once in the Tailwind theme as semantic names (for example `colors.surface`, `colors.text-secondary`, `colors.ai-accent`, `radius.md`). Raw palette values are not exposed to components. Arbitrary values (`[#xxxxxx]`, `[13px]`) are disallowed by lint review.
2. **Component layers.**
   - `ui/`: Button, Badge, Input, Select, Combobox, Checkbox, Toggle, Tabs, Modal, Drawer, Tooltip, Toast, Avatar, Skeleton, Callout, Pagination.
   - `patterns/`: DataTable, PageHeader, KpiTile, ApprovalCard, DecisionPanel, MaskedField, RestrictedSection, EmptyState, ErrorState, JobStatus, CitationChip, SourceCard, ChatMessage, StreamingAnswer, AgentStep, ProposedActionCard, PredictionCard, ConfidenceBadge, AiDraftPanel, ChartFrame (with table toggle).
   - `layouts/`: AppShell, the six page templates, AuthLayout.
3. **Status mapping.** A single typed map from domain statuses to badge tone, icon and label (§5.2). No component picks badge colours itself.
4. **Permission-aware rendering.** A single `can(permission, scope)` helper drives nav visibility, action visibility and restricted-section placeholders. It mirrors, and never replaces, server enforcement.
5. **Formatting utilities.** One formatter each for money (en-IN, ₹, with an L/Cr option), dates (organisation time zone), durations and masked values. No inline formatting in templates.
6. **Headless primitives** (D-D5) supply focus management and ARIA; HRFlow owns the styling.
7. **Fonts and icons** are self-hosted and bundled (§2.4 and §2.8).
8. **Figma ↔ code parity.** Component names in code match Figma component names. When a component changes here, update Figma in the same week.

---

## 16. Figma audit: divergences from the PRD and this document

The Figma file is well aligned with the product's principles: the AI colour rule, cited answers, "Reveal (logged)", the "Advisory only" disclaimers and the deterministic-payroll notes are all already there. However, **several frames depict features the approved PRD does not include.** They must not be built from Figma without a PRD change.

| Figma frame(s) | Issue | Recommendation |
|---|---|---|
| Agents – Run detail ("candidate offer", **Recruitment Agent**); Approvals ("Offer letter" by Recruitment Agent; "Policy change" by Onboarding Agent) | The PRD defines **one** agent workflow: **new-hire onboarding** (FR-AGT-01). Offer-letter agents and agents editing policy FAQs are not in scope. | Redraw the run-detail example as an onboarding run. Remove the policy-editing agent item. `[DECISION D-D13]` |
| Agents – Workflow builder, Agents – Registry | The PRD has no agent builder or registry (it would be over-engineering for one workflow). | Do not build. Keep "Workflows" as a simple list with one entry. |
| Analytics – Headcount forecast | Out of scope (PRD FR-PRED-07). | Do not build. |
| Employees – Career paths | Not in the PRD. | Do not build. |
| Performance – 1:1s | Not in the PRD (Tier 2 Performance is OKRs and reviews only). Also, "Manager 1:1 gaps" appears as an attrition factor, but no 1:1 data exists. | Do not build. Remove that factor. |
| Analytics – Individual indicators: factors "Time since promotion", "Manager 1:1 gaps", "Engagement trend" | HRFlow has no promotion, 1:1 or engagement data (PRD FR-PRED-02 feature list). | Replace with real features: tenure, leave usage, LOP days, overtime from timesheets, rating trend, time since last salary revision, manager change count. |
| Analytics – Fairness report | Not in the PRD. It is a good idea for the evaluation, but it is a report rather than a product feature. | Keep as an optional **report-only** artefact (in the project report, not the app) unless approved. `[DECISION D-D14]` |
| Auth – Two-factor code | 2FA is `COULD` in the PRD. | Keep the design; build only if ahead of schedule. |
| Settings – Integrations | Integrations (SSO, calendar, job boards) are out of scope. | Do not build. The email provider is configured through the environment. |
| Projects – Board (Kanban) | The PRD says list view only (FR-PRJ-02). | Convert to list. |
| Recruitment – Offers | The PRD has an Offer **stage**, but no offer-letter management. | Treat as a filtered pipeline view (stage = Offer), with no letter generation. |
| Payroll run: "Finance approval required" | The PRD has no Finance role; the HR Manager approves (H6). | Fix the copy. |
| Approvals: "Bulk approve" | Conflicts with the per-item human-approval rule for agent drafts and payroll. | Restrict as in §5.3 and §7.3. |
| Dashboard and others: flat 16-item nav | Not role-aware. | §4. |
| Ranked candidates: bare % match, "Rank" column, "AI screened" as a status, no blind mode | Conflicts with PRD FR-AIR-02/03 (blind, per-criterion, derived score). | §7.6. |
| Colour tokens `text/muted`, `status/warning`, input and toggle borders | Fail WCAG AA. | §2.1 corrections. Update the Figma styles. |
| Control heights (36/38 button vs 46 input) | Misaligned rows. | §2.7: 40 / 32. |
| No icons, no top bar, no Super Admin screens | Gaps. | §2.8, §3.1, §13. |
| Copilot citation markers at the right edge | Weak claim-to-source mapping. | Inline markers (§7.1). |
| AI Copilot "Service notice" in danger red | A degraded state is shown as an error. | Warning tone (§9.3). |
| Mobile frames for HR and recruiter tasks | Beyond the PRD mobile scope. | Lower priority (§11). |

**Figma update checklist before the 9 Jan design review:**

1. Apply the token corrections.
2. Promote the repeated patterns to components (§5.14).
3. Add icons and the top bar.
4. Fix the agent example to onboarding.
5. Mark out-of-scope frames with a "Not in MVP" label instead of deleting them, since they can count as future-scope evidence in the report.

---

## 17. Design decisions

D-D1 to D-D15 were **approved as recommended** by the owner on 16 Dec 2026, and D-D16 on 18 Dec 2026.

| ID | Decision | Approved choice |
|---|---|---|
| D-D1 | Tailwind version | ✅ Tailwind v4 (CSS-first theme variables), as the repo is greenfield. |
| D-D2 | Dark mode in MVP | ✅ No. Semantic tokens keep it possible later. |
| D-D3 | Icon set | ✅ Lucide (outline, Vue package, ISC licence). |
| D-D4 | AI symbol | ✅ No sparkle icon. AI is identified by the violet badge and wording. |
| D-D5 | Headless component library and table logic | ✅ Reka UI for primitives; TanStack Table for table logic. |
| D-D6 | Inline approve in lists | ✅ Allowed only for manager leave and timesheet approvals. Never for payroll, agent proposals or recruitment. |
| D-D7 | Docked Copilot reads current page context? | ✅ No, for privacy and simplicity. It answers from documents and tools only. |
| D-D8 | "Approve all" for agent proposals | ✅ Not offered. Each action is decided individually. |
| D-D9 | Private notes on risk indicators (Figma) | ✅ Dropped: not in the PRD. Remove "Add private note" from the Figma frame. |
| D-D10 | Blind review default | ✅ On during the Screening stage; identity revealed at Interview or by a logged reveal. |
| D-D11 | Mobile scope | ✅ Employee self-service and manager approvals only. |
| D-D12 | Pipeline view | ✅ Stage tabs plus list (no Kanban) for the Tier 2 ATS. |
| D-D13 | Agent example in Figma | ✅ Redraw as the onboarding workflow (PRD FR-AGT-01). |
| D-D14 | Fairness report | ✅ Evaluation artefact in the project report, not an app screen. |
| D-D15 | Corrected colour tokens (§2.1) | ✅ **Approved** (16 Dec 2026). Figma updated by hand; the owner confirmed it in Figma on 16 Dec 2026. Not yet re-checked through the Figma API, which is rate-limited until about 21 Dec 2026. See the note after this table. |
| D-D16 | Session-expired modal (§9.3) | ✅ **Approved** (18 Dec 2026). Opens over the current page and any open dialog, keeps it, asks only for the password, and cannot be dismissed (Esc and clicks outside do nothing; an exception to "Esc closes the top layer", §10.2). Proposed because closing it would leave a page whose every request fails. |

**Figma update for D-D15.** The Figma file has no colour styles or variables. Colours are hard-coded on layers, so these changes were applied by hand:

1. `#8A919B` → `#646B75` everywhere (127 layers, all text plus one swatch).
2. `#A86A0D` → `#8A5700` everywhere (83 layers).
3. `#C9C5BB` → `#8C877C` **only** on input, search, drop-zone and toggle-off layers. Secondary button outlines stay `#C9C5BB` (`border/strong`).
4. Add Foundations swatches for `border/input` `#8C877C` and `text/disabled` `#8A919B`.

**Recommended:** create Figma colour variables for every §2.1 token, so that future changes are made in one place.
