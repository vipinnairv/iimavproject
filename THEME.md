# Miyee Tech Labs App Theme

The design system behind **MiyeeSpace**: light, colourful and professional. Copy this file into any new project to give it the same look.

Built for **Tailwind CSS v4** (React / Next.js). The colours, gradients and rules work in any web stack.

---

## 1. Look and feel

| Principle | What it means |
|---|---|
| **Light first** | White cards on a soft blue-grey page (`#f3f6fc`). No dark mode by default. |
| **One brand colour** | **Cyberblue `#0057d9`** for buttons, links, active states and focus rings. |
| **One highlight colour** | **Amber `#f59e0b`** for things that need attention: counts, warnings, calls to action on dark backgrounds. |
| **Colour with purpose** | Six supporting hues (blue, amber, green, violet, rose, teal) give each figure, icon or section its own identity. |
| **Dark navy frame** | The sidebar and footer are deep navy tinted with the brand colour, so the white content stands out. |
| **Gradients for moments** | Hero panels, sign-in pages and section headers use one brand gradient. Everyday screens stay flat. |
| **Readable** | Verdana at a 14px base, generous spacing, numbers in tabular figures. |

---

## 2. Colour tokens

### Core

| Token | Hex | Use |
|---|---|---|
| `--background` | `#ffffff` | Page background on public pages |
| `--surface` | `#f3f6fc` | App page wash behind cards |
| `--card` | `#ffffff` | Cards, inputs, header |
| `--foreground` | `#0f172a` | Main text |
| `--muted` | `#f1f5f9` | Table headers, hover rows, quiet boxes |
| `--muted-foreground` | `#5b6474` | Secondary text, hints, labels |
| `--border` | `#e3e8ef` | All lines and card borders |
| `--ring` | `#0057d9` | Keyboard focus outline |

### Brand

| Token | Hex | Use |
|---|---|---|
| `--primary` | `#0057d9` | **Cyberblue**: buttons, links, active nav |
| `--primary-hover` | `#0047b3` | Button hover |
| `--primary-soft` | `#e8f0fd` | Selected rows, active tab background, soft badges |
| `--accent` | `#f59e0b` | **Amber**: attention counts, CTA on dark |
| `--accent-soft` | `#fef3c7` | Notes, alerts, highlighted intro boxes |
| `--accent-foreground` | `#78350f` | Text on amber |

### Status

| Token | Hex | Soft | Use |
|---|---|---|---|
| `--success` | `#15803d` | `#dcfce7` | Approved, active, paid |
| `--danger` | `#b91c1c` | `#fee2e2` | Errors, delete, rejected |

### Supporting hues ("tones")

| Token | Hex | Bright version on dark backgrounds |
|---|---|---|
| `--tone-blue` | `#2563eb` | `#7dd3fc` (sky-300) |
| `--tone-amber` | `#d97706` | `#fcd34d` (amber-300) |
| `--tone-green` | `#059669` | `#6ee7b7` (emerald-300) |
| `--tone-violet` | `#7c3aed` | `#c4b5fd` (violet-300) |
| `--tone-rose` | `#e11d48` | `#fda4af` (rose-300) |
| `--tone-teal` | `#0d9488` | `#5eead4` (teal-300) |

Soft icon tiles on white use the Tailwind `100` background with `700` text, e.g. `bg-blue-100 text-blue-700`, `bg-amber-100 text-amber-700`.

### Sidebar navy

```css
--sidebar: color-mix(in srgb, var(--primary) 28%, #0b1426);
```

This gives `#082758` with Cyberblue. If an app lets each client choose a brand colour, the sidebar follows it automatically.

---

## 3. Signature elements

### Brand gradient (`.brand-gradient`)
A blue-to-indigo diagonal with a violet glow top-right and a teal glow bottom-left. Use it for hero sections, the sign-in side panel, page-title bands, logo tiles and avatar circles. Always put white text on it (add `.on-dark`).

### Rainbow bar (`.rainbow-bar`)
A thin line: blue → violet → rose → amber → green.
- **4px high** across the very top of every app and website page.
- **4px × 48px** pill above every page title.

### Dark surfaces (`.on-dark`)
Put this class on any dark area (sidebar, footer, gradient panels). It flips the text, muted text, borders and hover colours inside it to white versions, so the same components work on dark without changes.

### Coloured stat cards (`.stat-card`)
Headline-number cards. Each card in a row automatically takes the next hue: **blue → amber → green → violet**.
- 3px coloured top border
- faint diagonal tint of the same colour
- label in uppercase, in the card's colour
- value large and bold in dark text

To emphasise one card, pin it to the brand colour or amber and use a stronger tint.

---

## 4. Typography

| Item | Setting |
|---|---|
| Font | `Verdana, Calibri, "Segoe UI", Tahoma, Geneva, sans-serif` |
| Base size | `14px` on `html` (Verdana runs wide; 14px reads like 16px elsewhere) |
| Page title | `text-2xl font-bold tracking-tight`, rainbow pill above |
| Card title | `text-base font-semibold` |
| Section label / table header | `text-xs font-semibold uppercase tracking-wide text-muted-foreground` |
| Body | `text-sm`, secondary text `text-muted-foreground` |
| Numbers | `tabular-nums`, big figures `text-2xl font-bold` |
| Hero headline (public site) | `text-4xl sm:text-5xl font-bold tracking-tight` |

Indian formats: `₹2,74,000` (en-IN grouping), dates `23 Dec 2026` or `23-12-2026`.

---

## 5. Shape, spacing and shadow

| Item | Value |
|---|---|
| Base radius | `0.5rem` (inputs, buttons); cards `rounded-lg`; feature tiles and hero cards `rounded-xl` / `rounded-2xl` |
| Card shadow | `0 1px 3px rgba(15,23,42,.06), 0 1px 2px rgba(15,23,42,.03)` |
| Raised card (sign-in, forms on gradient) | `shadow-lg` plus a 4px top border in `--primary` |
| Card padding | `p-5` (20px) |
| Gap between sections | `gap-6` (24px) |
| Content width | `max-w-6xl`, centred |
| Sidebar width | `w-64` (256px) |
| Control height | `h-9` (36px); small `h-8`; large `h-10` |

---

## 6. Layouts

### App screen (signed in)
```
┌──────────┬───────────────────────────────────────────┐
│ NAVY     │ ▀▀▀▀ rainbow bar ▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀ │
│ SIDEBAR  │ White header: context · user name + avatar│
│ logo     ├───────────────────────────────────────────┤
│          │  ▬ rainbow pill                            │
│ ● nav    │  Page title                [Action button] │
│ ● nav    │  description                               │
│ ● nav    │  [stat][stat][stat][stat]  coloured cards  │
│          │  ┌ card ─────────┐ ┌ card ───────┐         │
│          │  └───────────────┘ └─────────────┘         │
│ Sign out │        © · About · Privacy · Terms          │
└──────────┴───────────────────────────────────────────┘
```
- Nav item: coloured icon (each item its own hue) + white text. Active item: `bg-white/14`, bold, with a 4px **amber** bar on its left edge.
- Counts on nav items: amber pill with dark amber text.
- Phone: sidebar disappears; the nav becomes a sideways-scrolling row under the header.

### Sign-in screen
Two columns: **left** brand-gradient panel (logo, one-line promise, 4 feature rows with coloured icons in translucent tiles); **right** a raised white card on the page wash, with legal links below.

### Public website
White sticky header (logo · links · Sign in · primary CTA) → gradient hero with amber CTA → feature grid of white cards with soft coloured icon tiles → pale section → gradient CTA band → **navy footer** with three columns.

### Policy / long-text pages
Gradient title band (amber eyebrow text, white title, "Last updated") → left "On this page" list with a blue left rule → numbered sections, an amber-soft summary box at the top, bordered tables.

---

## 7. Components

### Buttons
| Variant | Classes |
|---|---|
| Primary | `bg-primary text-primary-foreground shadow-sm hover:bg-primary-hover` |
| Outline | `border bg-card hover:bg-muted` |
| Ghost | `hover:bg-muted` |
| Accent (CTA on dark/gradient) | `bg-accent text-accent-foreground hover:brightness-95` |
| Destructive | `bg-danger text-white hover:brightness-110` |
| Link | `text-primary underline-offset-4 hover:underline` |

All: `inline-flex items-center gap-2 rounded-md text-sm font-semibold`, icons 16px.

### Badges (pills)
`rounded-full px-2.5 py-0.5 text-xs font-semibold`
- default `bg-primary-soft text-primary` · accent `bg-accent-soft text-accent-foreground` · success `bg-success-soft text-success` · danger `bg-danger-soft text-danger` · muted `bg-muted text-muted-foreground`

### Inputs
`h-9 w-full rounded-md border bg-card px-3 text-sm shadow-xs placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring`
Labels: `text-sm font-semibold`. Hints under fields: `text-xs text-muted-foreground`.

### Tables
- Header row: `bg-muted/60`, cells `h-10 px-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground`
- Body rows: `border-b hover:bg-muted/50`, cells `px-3 py-3`
- Footer totals: `border-t-2 bg-muted/40`
- Money and numbers right-aligned with `tabular-nums`

### Notes and alerts
- Note: `border-l-4 border-accent bg-accent-soft/60 rounded-xl p-5`
- Error text: `text-sm text-danger`, `role="alert"`
- Privacy notice on forms: `bg-muted rounded-md px-3 py-2.5 text-xs`, green shield icon

### Avatar
Initials (max 2) in a `size-9 rounded-full` circle with `.brand-gradient`, white bold text.

### Logo tile
`size-9 rounded-lg` with `.brand-gradient`, white initials, `ring-1 ring-white/30` so it shows on both light and dark. Uploaded logos sit on a white rounded tile.

---

## 8. Charts

Separate from the UI tones, tested for colour-blind safety:

| Series | Hex |
|---|---|
| 1 | `#257de0` (blue) |
| 2 | `#f47230` (orange) |
| 3 | `#00b894` (aqua) |

Sequential ramp (heatmaps, light → dark): `#cce3fd #9dc8f7 #6aabf1 #338ced #2370cd #1757ac #0e3d7e`

Rules: 2px gaps between bars, rounded top on the last segment, a legend when there are two or more series, a tooltip on every bar or cell, and a table of the same numbers alongside.

---

## 9. Accessibility

- Text on white: use `--foreground` or `--muted-foreground` (both pass WCAG AA). Never put amber text (`#f59e0b` or `--tone-amber`) on white; use `--accent-foreground` (`#78350f`). The tone colours are for borders, icons and large text.
- Keyboard focus is always visible: 2px Cyberblue outline, 2px offset.
- Coloured icons sit next to a text label; colour is never the only signal.
- Status uses colour **and** a word (Active, Draft, Rejected).

---

## 10. Copy-paste: `globals.css`

Drop this in as the app's global stylesheet (Tailwind v4). Change `--primary` and `--accent` to rebrand; everything else follows.

```css
@import "tailwindcss";

/*
 * MiyeeSpace theme: light-first, white surfaces,
 * Cyberblue for primary actions, Amber for highlights.
 */
:root {
  --background: #ffffff;
  --foreground: #0f172a;
  --surface: #f3f6fc;          /* page wash behind cards */
  --card: #ffffff;
  --muted: #f1f5f9;
  --muted-foreground: #5b6474;
  --border: #e3e8ef;
  --ring: #0057d9;

  --primary: #0057d9;          /* Cyberblue */
  --primary-hover: #0047b3;
  --primary-foreground: #ffffff;
  --primary-soft: #e8f0fd;

  --accent: #f59e0b;           /* Amber */
  --accent-soft: #fef3c7;
  --accent-foreground: #78350f;

  --success: #15803d;
  --success-soft: #dcfce7;
  --danger: #b91c1c;
  --danger-soft: #fee2e2;

  /* Supporting hues for stat cards, nav icons and public pages */
  --tone-blue: #2563eb;
  --tone-amber: #d97706;
  --tone-green: #059669;
  --tone-violet: #7c3aed;
  --tone-rose: #e11d48;
  --tone-teal: #0d9488;

  /* Sidebar: a deep navy tinted by the organisation's brand colour */
  --sidebar: color-mix(in srgb, var(--primary) 28%, #0b1426);

  --radius: 0.5rem;
}

@theme inline {
  --font-sans: Verdana, Calibri, "Segoe UI", Tahoma, Geneva, sans-serif;

  --color-background: var(--background);
  --color-foreground: var(--foreground);
  --color-surface: var(--surface);
  --color-card: var(--card);
  --color-muted: var(--muted);
  --color-muted-foreground: var(--muted-foreground);
  --color-border: var(--border);
  --color-ring: var(--ring);

  --color-primary: var(--primary);
  --color-primary-hover: var(--primary-hover);
  --color-primary-foreground: var(--primary-foreground);
  --color-primary-soft: var(--primary-soft);

  --color-accent: var(--accent);
  --color-accent-soft: var(--accent-soft);
  --color-accent-foreground: var(--accent-foreground);

  --color-success: var(--success);
  --color-success-soft: var(--success-soft);
  --color-danger: var(--danger);
  --color-danger-soft: var(--danger-soft);

  --radius-sm: calc(var(--radius) - 2px);
  --radius-md: var(--radius);
  --radius-lg: calc(var(--radius) + 4px);
}

@layer base {
  * {
    border-color: var(--color-border);
  }
  html {
    font-size: 14px; /* Verdana runs wide; 14px reads like 15–16px elsewhere */
  }
  body {
    background: var(--color-surface);
    color: var(--color-foreground);
    font-family: var(--font-sans);
    -webkit-font-smoothing: antialiased;
  }
  :focus-visible {
    outline: 2px solid var(--color-ring);
    outline-offset: 2px;
  }
}

/* Dark surfaces (sidebar, hero panels): flip the text and line colours inside. */
.on-dark {
  --foreground: #ffffff;
  --muted-foreground: rgb(255 255 255 / 0.72);
  --muted: rgb(255 255 255 / 0.09);
  --border: rgb(255 255 255 / 0.14);
  color: var(--foreground);
}

.brand-gradient {
  background:
    radial-gradient(110% 90% at 100% 0%, color-mix(in srgb, var(--tone-violet) 55%, transparent) 0%, transparent 60%),
    radial-gradient(90% 80% at 0% 100%, color-mix(in srgb, var(--tone-teal) 45%, transparent) 0%, transparent 60%),
    linear-gradient(140deg, var(--primary) 0%, color-mix(in srgb, var(--primary) 55%, #1e1b4b) 100%);
}

.rainbow-bar {
  background: linear-gradient(90deg, var(--primary), var(--tone-violet), var(--tone-rose), var(--accent), var(--tone-green));
}

/* Stat cards take the next hue in turn, so every row of figures is colourful. */
.stat-card { --tone: var(--tone-blue); }
.stat-card:nth-child(4n + 2) { --tone: var(--tone-amber); }
.stat-card:nth-child(4n + 3) { --tone: var(--tone-green); }
.stat-card:nth-child(4n + 4) { --tone: var(--tone-violet); }
a:nth-child(4n + 1) > .stat-card { --tone: var(--tone-blue); }
a:nth-child(4n + 2) > .stat-card { --tone: var(--tone-amber); }
a:nth-child(4n + 3) > .stat-card { --tone: var(--tone-green); }
a:nth-child(4n + 4) > .stat-card { --tone: var(--tone-violet); }

@media print {
  @page {
    size: A4;
    margin: 16mm;
  }
  body {
    background: #fff;
  }
}
```

---

## 11. Copy-paste: key components (React + Tailwind)

`cn()` is the usual `clsx` + `tailwind-merge` helper.

### Stat card
```tsx
export function StatCard({ label, value, hint, tone = "default" }: {
  label: string; value: React.ReactNode; hint?: React.ReactNode; tone?: "default" | "primary" | "accent";
}) {
  const pinned = tone === "primary" ? "var(--primary)" : tone === "accent" ? "var(--tone-amber)" : undefined;
  return (
    <div
      style={pinned ? ({ "--tone": pinned } as React.CSSProperties) : undefined}
      className={cn(
        "stat-card flex flex-col gap-1 overflow-hidden rounded-lg border border-t-[3px] p-5 shadow-sm [border-top-color:var(--tone)]",
        tone === "default"
          ? "bg-[linear-gradient(150deg,color-mix(in_srgb,var(--tone)_7%,white)_0%,white_55%)]"
          : "bg-[linear-gradient(150deg,color-mix(in_srgb,var(--tone)_16%,white)_0%,color-mix(in_srgb,var(--tone)_6%,white)_100%)]",
      )}
    >
      <span className="text-xs font-semibold uppercase tracking-wide text-[color-mix(in_srgb,var(--tone)_80%,#0f172a)]">{label}</span>
      <span className="text-2xl font-bold tabular-nums">{value}</span>
      {hint && <span className="text-xs text-muted-foreground">{hint}</span>}
    </div>
  );
}
```
Put several in `grid gap-4 sm:grid-cols-2 lg:grid-cols-4`; they colour themselves.

### Page header
```tsx
export function PageHeader({ title, description, actions }: {
  title: string; description?: React.ReactNode; actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="flex flex-col gap-1.5">
        <span aria-hidden className="rainbow-bar h-1 w-12 rounded-full" />
        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
        {description && <p className="text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}
```

### App shell
```tsx
<div className="flex min-h-dvh">
  <div className="on-dark hidden w-64 shrink-0 bg-(--sidebar) md:block">
    <aside className="sticky top-0 flex h-dvh flex-col px-3 py-5">
      {/* logo */}
      <nav className="mt-8 flex flex-1 flex-col gap-1 overflow-y-auto">{/* nav items */}</nav>
      {/* sign out, with border-t pt-3 */}
    </aside>
  </div>
  <div className="flex min-w-0 flex-1 flex-col">
    <header className="sticky top-0 z-10 border-b bg-card/95 backdrop-blur">
      <div aria-hidden className="rainbow-bar h-1" />
      {/* context left, user name + avatar right */}
    </header>
    <main className="flex-1 px-4 py-6 md:px-8 md:py-8">
      <div className="mx-auto flex max-w-6xl flex-col gap-6">{children}</div>
    </main>
  </div>
</div>
```

### Sidebar nav item
```tsx
const HUE = {
  blue: "text-sky-300", amber: "text-amber-300", green: "text-emerald-300",
  violet: "text-violet-300", rose: "text-rose-300", teal: "text-teal-300",
};
<Link
  href={href}
  aria-current={active ? "page" : undefined}
  className={cn(
    "relative flex items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors",
    active
      ? "bg-white/14 font-semibold text-white before:absolute before:inset-y-1.5 before:left-0 before:w-1 before:rounded-full before:bg-accent"
      : "text-white/75 hover:bg-white/8 hover:text-white",
  )}
>
  <Icon className={cn("size-4", HUE[hue])} />
  <span className="flex-1">{label}</span>
  {count > 0 && <span className="rounded-full bg-accent px-2 py-0.5 text-[11px] font-bold text-accent-foreground">{count}</span>}
</Link>
```

### Hero section
```tsx
<section className="brand-gradient on-dark">
  <div className="mx-auto max-w-6xl px-6 py-20 lg:py-28">
    <span className="rounded-full bg-white/15 px-3 py-1 text-xs font-semibold">Made in India</span>
    <h1 className="mt-6 text-4xl font-bold tracking-tight sm:text-5xl">Headline goes here.</h1>
    <p className="mt-4 max-w-xl text-lg text-white/85">One or two sentences.</p>
    {/* Accent button + outline button with border-white/40 bg-white/10 text-white */}
  </div>
</section>
```

---

## 12. Using it in a new app

1. Create the app with Tailwind v4 (`npx create-next-app@latest --tailwind`).
2. Replace `app/globals.css` with section 10.
3. Add the components in section 11 (or use shadcn/ui and restyle with the classes in section 7).
4. Icons: [lucide-react](https://lucide.dev), 16px in buttons and nav, 20px in feature tiles.
5. Change only `--primary` (and optionally `--accent`) for a different product colour. The sidebar, gradients, focus rings and soft tints all follow.

### Prompt to give Claude for a new app
> Build this app using the Miyee Tech Labs theme in `THEME.md`: light pages on `#f3f6fc`, Cyberblue `#0057d9` primary, Amber `#f59e0b` accent, Verdana at 14px, a dark brand-tinted navy sidebar with coloured nav icons and an amber active marker, a 4px rainbow bar on top of every page and a rainbow pill above page titles, coloured stat cards (blue, amber, green, violet), brand-gradient hero and sign-in panels, and a navy footer. Use the CSS and components from the file exactly.

---

*© 2026 Miyee Tech Labs. Theme version 1.0, from MiyeeSpace.*
