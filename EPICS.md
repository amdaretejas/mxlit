# mxlit OOP Refactor — Epics

**Project:** mxlit OOP Refactor  
**Reference:** [`docs/DESIGN.md`](./DESIGN.md) · [`docs/PRD.md`](./PRD.md)

> **Effort scale**  
> 🟢 Small (< 1 day) · 🟡 Medium (1–3 days) · 🔴 Large (3–5 days)  
> Estimates assume a single engineer familiar with the codebase.

---

## Epic 1 — Core Framework (`components/base.py`)

**DESIGN.md reference:** §2, §2.1, §2.2, §2.3, §2.4, §2.5 | **Migration step:** 1

### Description

Introduce the new class hierarchy that all other epics depend on. This epic
creates `src/mxlit/components/base.py` from scratch and defines:

- `Widget` (ABC) — root interface with `build(context)`, `mount()`, `_base_attrs()`, `_resolve_child()`, `_resolve_children()`, and the four HTML keyword-only constructor parameters (`id`, `classes`, `styles`, `html_attributes`).
- `StatelessWidget` (ABC) — thin subclass of `Widget` with a no-op `mount()` that registers via `AppContext`.
- `State` (ABC) — lifecycle base for stateful components; defines `initState()`.
- `StatefulWidget` (ABC) — paired with `State`; `mount()` initialises state and returns the current typed value.
- `CompositeWidget` (ABC) — adds `__enter__` / `__exit__` to redirect `AppContext.current_target` for imperative composition.

No existing files are modified; this epic is purely additive.

**Effort:** 🔴 Large  
**Complexity:** High — all downstream epics depend on these contracts being correct. The `State` lifecycle, `_resolve_child` recursion, and the `CompositeWidget` context-manager mechanics require careful design and thorough unit testing before any migration begins.

**Dependencies:** None — this is the foundation.

---

## Epic 2 — Stateless Widget Migration

**DESIGN.md reference:** §2.1, §3 | **Migration steps:** 2, 3, 4, 5, 6

### Description

Migrate every **output-only** component to the new `StatelessWidget` pattern.
Each module receives `XxxWidget(StatelessWidget)` classes, and each public
function body is replaced with a one-liner that instantiates the widget and
calls `.mount()`.

Modules in scope (in recommended order):

| Step | Module | New classes |
|------|--------|-------------|
| 2 | `components/text.py` | `WriteWidget`, `TitleWidget`, `HeaderWidget`, `SubheaderWidget`, `TextWidget`, `MarkdownWidget`, `CodeWidget`, `HtmlWidget`, `LatexWidget`, `BadgeWidget`, `WriteStreamWidget`, `NerTextWidget` |
| 3 | `components/data.py` | `DataFrameWidget`, `TableWidget`, `JsonWidget`, `MetricWidget` |
| 4 | `components/media.py` | `ImageWidget`, `AudioWidget`, `VideoWidget`, `LogoWidget` |
| 5 | `components/status.py` | `StatusWidget` (parametrised; replaces five individual functions) |
| 6 | `components/charts.py` | `ChartWidget` (parametrised by chart type); key generation moves into the class |

Each step is independently deployable; the corresponding public `mt.*`
functions continue to work throughout.

**Effort:** 🟡 Medium per module, 🔴 Large in aggregate  
**Complexity:** Low per widget (mechanical translation), but moderate in aggregate due to the volume (≈ 22 widget classes across 5 files). The `StatusWidget` consolidation and the `ChartWidget` key-generation refactor carry slightly higher risk.

**Dependencies:** Epic 1 must be complete.

---

## Epic 3 — Stateful Widget Migration (`components/widgets.py`)

**DESIGN.md reference:** §2.3, §3, §5 (step 7) | **Migration step:** 7

### Description

Migrate all 11 **interactive** widgets to `StatefulWidget` + `State` pairs.
This is the most mechanically intensive epic: each widget requires a dedicated
`XxxState(State)` class whose `initState()` encapsulates the `session_state`
read/reset logic currently scattered across each procedural function.

| Widget | State class responsibility |
|--------|---------------------------|
| `ButtonWidget` | Read `"true"/"false"` flag; immediately reset to `"false"` |
| `TextInputWidget` | Read string; fall back to constructor default |
| `CheckboxWidget` | Decode `"true"/"false"` → `bool`; fall back to default |
| `SliderWidget` | Cast to `int`; apply `min_value` as fallback |
| `NumberInputWidget` | Detect `int` vs `float` from constructor params; cast accordingly |
| `TextAreaWidget` | Read string; fall back to default |
| `RadioWidget` | Resolve selected option; fall back to `options[index]` |
| `SelectboxWidget` | Same as `RadioWidget` |
| `ToggleWidget` | Same decoding as `CheckboxWidget` |
| `ColorPickerWidget` | Read hex string; fall back to `"#000000"` |
| `DateInputWidget` | Read date string; fall back to empty string |

The module-level `_generate_key` helper is deleted; key generation moves into
`StatefulWidget._generate_key()`.

**Effort:** 🔴 Large  
**Complexity:** High — the `session_state` decoding logic for each widget type differs (strings vs bools vs ints vs floats), the button reset pattern is unique, and each `mount()` override must return the correct Python type. Risk of regressions if state decoding is mis-translated.

**Dependencies:** Epic 1.

---

## Epic 4 — Layout & Composition System (`components/layout.py` + `components/composite.py`)

**DESIGN.md reference:** §2.4, §2.5, §4 | **Migration steps:** 8, 9

### Description

Replace the ad-hoc `ContainerContextManager` and `Sidebar` classes with
proper `CompositeWidget` subclasses, and introduce the new direct-composition
module.

**Step 8 — Imperative layout (`components/layout.py`):**  
`SidebarWidget`, `ColumnWidget`, `TabWidget`, `ExpanderWidget`, `ContainerWidget` all subclass `CompositeWidget`. The `columns()` factory returns `list[ColumnWidget]`; `tabs()` returns `list[TabWidget]`.

**Step 9 — Direct composition (`components/composite.py`, new file):**  
`CardWidget(StatelessWidget)` is the reference implementation. It accepts `child: Widget | None` and an optional `title: str`, calls `_resolve_child(self._child, context)` in `build()`, and embeds the result as a nested dict. Future structural wrappers (e.g., `DialogWidget`, `DrawerWidget`) follow the same pattern.

**Effort:** 🔴 Large  
**Complexity:** High — the `CompositeWidget` context-manager mechanics must correctly handle nested `with` blocks and properly restore `AppContext.current_target` on exit. The "critical constraint" (no mixing of direct and imperative composition in one widget) must be enforced and documented at call sites.

**Dependencies:** Epic 1. Epic 3 is recommended (so `ButtonWidget` etc. can be passed as `child` arguments in tests).

---

## Epic 5 — Public API & HTML Attribute Propagation (`__init__.py`)

**DESIGN.md reference:** §2.1.1, §5 (step 10) | **Migration step:** 10

### Description

Update every public wrapper in `src/mxlit/__init__.py` to:

1. Accept `id`, `classes`, `styles`, and `html_attributes` as **keyword-only** trailing parameters.
2. Forward all four to the underlying `Widget` constructor.
3. Accept `child: Widget | None` on composition wrappers (e.g., `mt.card()`).

No existing positional signatures change. This epic is the "last mile" that
exposes the new OOP capabilities to application developers.

**Effort:** 🟢 Small  
**Complexity:** Low — purely additive parameter forwarding. The main risk is accidentally making a previously positional parameter keyword-only, breaking existing call sites; this must be guarded by running the full sample suite after each wrapper is updated.

**Dependencies:** Epics 1–4 must be complete so the Widget classes exist to receive the forwarded arguments.

---

## Epic 6 — Template Layer (`templates/components.html`)

**DESIGN.md reference:** §6 | **Migration step:** 12

### Description

Update `src/mxlit/templates/components.html` to render the four new HTML
attribute keys produced by `_base_attrs()`:

1. Implement the `base_attrs(component)` Jinja2 macro (DESIGN.md §6.1) that renders `id`, `class`, `style`, and any `html_attributes` key-value pairs, all escaped via `| e`.
2. Add `{{ base_attrs(component) }}` to the root element of each existing component block (DESIGN.md §6.2).
3. Implement a recursive `render_component` macro that can walk the `child` / `children` nested dict produced by direct-composition widgets.

Existing component blocks require no structural changes — only a single macro
call is inserted per block.

**Effort:** 🟡 Medium  
**Complexity:** Medium — the `base_attrs` macro itself is straightforward. The recursive `render_component` macro requires care to avoid infinite loops and to correctly handle both leaf (non-container) and composite component types. All attribute rendering must be verified against the escaping policy (DESIGN.md §6.3).

**Dependencies:** Epic 1 (so the dict keys exist to render). Can be developed in parallel with Epics 2–5 once the `base_attrs` contract is fixed.

---

## Summary

| Epic | Title | Steps | Effort | Complexity | Depends on |
|------|-------|-------|--------|------------|------------|
| **1** | Core Framework | 1 | 🔴 Large | High | — |
| **2** | Stateless Widget Migration | 2–6 | 🔴 Large | Low–Medium | Epic 1 |
| **3** | Stateful Widget Migration | 7 | 🔴 Large | High | Epic 1 |
| **4** | Layout & Composition System | 8–9 | 🔴 Large | High | Epics 1, (3) |
| **5** | Public API & HTML Attr Propagation | 10 | 🟢 Small | Low | Epics 1–4 |
| **6** | Template Layer | 12 | 🟡 Medium | Medium | Epic 1 |

**Recommended delivery order:** 1 → 2 & 6 (parallel) → 3 → 4 → 5
