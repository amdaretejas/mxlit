# mxlit — Product Requirements Document

**Project:** mxlit OOP Refactor
**Version:** 1.0
**Status:** In Progress
**Reference:** [`docs/DESIGN.md`](./DESIGN.md)

---

## 1. Executive Summary

`mxlit` is a Python library for building interactive, server-rendered web
applications. Its current architecture is entirely **procedural**: every
component is a plain function that mixes configuration, state I/O, and
rendering into a single call. This approach has produced significant
code duplication, no shared rendering contract, and no ability to compose
components hierarchically.

This document defines the requirements for refactoring `mxlit` into a
**Flutter/Dart-inspired, object-oriented architecture** built around a
`Widget` base class. The refactor must be strictly **backwards-compatible** —
all existing `mt.*` call sites continue to work unchanged.

---

## 2. Goals

| # | Goal |
|---|------|
| G-1 | Replace ad-hoc procedural functions with a unified `Widget` class hierarchy that enforces a single rendering contract via `build(context)`. |
| G-2 | Eliminate duplicated boilerplate (≈ 66+ repeated lines across 11 stateful widgets) by centralising `session_state` access, key generation, and `AppContext` registration in base classes. |
| G-3 | Support standard HTML customisation (`id`, `class`, `style`, arbitrary attributes) on every widget without breaking existing positional call signatures. |
| G-4 | Enable first-class HTMX integration through the `html_attributes` escape hatch, allowing directives such as `hx-get`, `hx-post`, and `hx-trigger` to be attached to any widget. |
| G-5 | Introduce two composable widget patterns — **Direct (declarative)** and **Imperative (context-manager)** — that mirror Flutter's widget-tree model. |
| G-6 | Preserve 100% backwards compatibility: existing scripts must run without modification after the refactor. |

---

## 3. Non-Goals

- Rewriting the HTTP server layer (`server.py`) or the SSE streaming mechanism.
- Changing the `AppContext` dict-based component protocol consumed by Jinja2.
- Introducing a new template engine (Jinja2 remains the renderer throughout).
- Adding new widget types not already present in the current API.
- Changing the *structure* of the CSS/JS asset pipeline beyond adding the two OAT UI bundle files.

---

## 4. User Stories

### 4.1 Application Developer

| ID | As a developer, I want to… | So that… |
|----|---------------------------|----------|
| US-1 | call `mt.button("Save")` exactly as before | my existing code requires zero changes. |
| US-2 | pass `classes="btn-primary"` to any `mt.*` call | I can apply CSS framework classes without writing `mt.html()`. |
| US-3 | pass `styles={"margin-top": "1rem"}` to any widget | I can apply inline styles declaratively. |
| US-4 | pass `html_attributes={"hx-get": "/api/data", "hx-trigger": "click"}` | I can use HTMX for partial page updates without JavaScript. |
| US-5 | nest a `ButtonWidget` inside a `CardWidget` as a `child` argument | I can compose structural layouts declaratively. |
| US-6 | use `with mt.expander("Details"):` and add widgets inside | I can group content imperatively using the context-manager style. |

### 4.2 Library Contributor

| ID | As a contributor, I want to… | So that… |
|----|------------------------------|----------|
| US-7 | subclass `StatelessWidget` and implement only `build()` | I can add a new display widget with minimal boilerplate. |
| US-8 | subclass `StatefulWidget` and pair it with a `State` class | I can add a new interactive widget with clean state encapsulation. |
| US-9 | rely on `_base_attrs()` to propagate HTML parameters | I never need to re-declare `id`, `classes`, `styles`, or `html_attributes`. |

---

## 5. Functional Requirements

### 5.1 Widget Base Class (`Widget` ABC)

- **FR-1** `Widget.__init__` MUST accept keyword-only parameters `id: str | None`, `classes: list[str] | str | None`, `styles: dict[str, str] | str | None`, and `html_attributes: dict[str, str] | None`.
- **FR-2** `Widget` MUST expose `_base_attrs() -> dict` returning the four HTML parameters, always present (possibly `None`/empty), for spreading into every `build()` return value.
- **FR-3** `Widget` MUST expose static helpers `_resolve_child(child, ctx)` and `_resolve_children(children, ctx)` for recursive widget-tree resolution.
- **FR-4** `Widget.mount()` MUST call `build(ctx)` and register the result with `AppContext` via `ctx.add_component(...)`.
- **FR-5** `build(context)` MUST be `@abstractmethod`; all concrete subclasses MUST implement it and spread `**self._base_attrs()` into the returned dict.

### 5.2 StatelessWidget

- **FR-6** `StatelessWidget` subclasses MUST NOT read or write `session_state`.
- **FR-7** `StatelessWidget.mount()` MUST return `None`.

### 5.3 StatefulWidget & State

- **FR-8** Every `StatefulWidget` MUST be paired with a corresponding `XxxState(State)` class.
- **FR-9** `State.initState()` MUST encapsulate all `session_state` reads and resets that were previously in the procedural function body.
- **FR-10** `StatefulWidget.mount()` MUST return the widget's current typed value (e.g. `bool` for `ButtonWidget`, `str` for `TextInputWidget`).

### 5.4 CompositeWidget (Imperative Composition)

- **FR-11** `CompositeWidget` subclasses MUST operate as context managers (`__enter__` / `__exit__`), redirecting `AppContext.current_target` on entry and restoring it on exit.
- **FR-12** A widget MUST NOT mix Direct and Imperative composition simultaneously (see DESIGN.md §2.5).

### 5.5 Direct Composition

- **FR-13** Composite widgets using direct composition (e.g., `CardWidget`) MUST accept `child: Widget | None` and/or `children: list[Widget]` constructor arguments.
- **FR-14** `build()` MUST call `_resolve_child` / `_resolve_children` and embed the resulting dicts — never live `Widget` objects — in the returned component dict.
- **FR-15** Callers MUST pass `Widget` constructor instances (e.g. `ButtonWidget("Save")`), not the result of `mt.*` API wrappers (which call `mount()` and return values, not `Widget` objects).

### 5.6 Public API Wrappers

- **FR-16** Every `mt.*` function MUST retain its existing positional signature unchanged.
- **FR-17** Every `mt.*` function MUST accept `id`, `classes`, `styles`, and `html_attributes` as **keyword-only** parameters and forward them to the underlying `Widget` constructor.
- **FR-18** `mt.*` wrappers MUST return the same type as before (e.g. `bool` for `mt.button`, `str` for `mt.text_input`, `None` for `mt.write`).

### 5.7 Template Layer

- **FR-19** `components.html` MUST implement the `base_attrs(component)` Jinja2 macro (see DESIGN.md §6.1) to render `id`, `class`, `style`, and arbitrary `html_attributes`.
- **FR-20** Existing component blocks MUST remain structurally unchanged; only the opening element tag of each block gains a `{{ base_attrs(component) }}` call.
- **FR-21** All attribute values MUST be passed through Jinja2's `| e` escape filter. Attribute names in `html_attributes` MUST also be escaped.

---

## 6. Non-Functional Requirements

| ID | Requirement |
|----|-------------|
| NFR-1 | **Backwards Compatibility** — All existing `mt.*` call sites MUST produce identical rendered output when no new keyword-only args are supplied. |
| NFR-2 | **No New Runtime Dependencies** — The refactor MUST NOT introduce packages beyond what is already in `requirements.txt`. |
| NFR-3 | **Incremental Migration** — Each step in the migration plan (DESIGN.md §5) MUST be independently deployable without breaking the running application. |
| NFR-4 | **Security** — `html_attributes` values MUST be HTML-escaped before rendering. Event-handler content is the caller's responsibility and MUST NOT be sourced from user input. |
| NFR-5 | **Deterministic Keys** — Widget keys generated via MD5 from `component_type + label` MUST remain identical to the keys produced by the current procedural `_generate_key` helper, ensuring `session_state` continuity across the migration. |

---

## 7. Acceptance Criteria

1. All existing sample scripts in `samples/` run without modification and produce identical HTML output.
2. Passing `classes`, `styles`, or `html_attributes` to any `mt.*` call results in those attributes appearing on the correct root element in the rendered page.
3. An HTMX directive passed via `html_attributes` (e.g., `hx-get`) appears verbatim in the rendered HTML without double-escaping.
4. A `CardWidget` wrapping a `ButtonWidget` renders correctly as a nested component dict and produces valid HTML.
5. No changes are required to `server.py`, `context.py`, or `state.py`.


---

## 8. OAT UI Integration

### 8.1 Background

The existing `src/mxlit/templates/components.html` is a single, hand-maintained
Jinja2 file containing one `{% elif comp.type == "…" %}` block per widget.
Every new widget type, new HTML attribute, or visual update requires a manual
edit to this file — and every block must be written from scratch with no
structural guidance, making styling inconsistent across components.

**OAT UI** (`oat.ink`) is an ultra-lightweight (~8 KB minified CSS + JS),
zero-dependency, semantic HTML UI library. Its central design principle is that
standard HTML elements and ARIA attributes are styled contextually out of the
box: `<button>` is a button, `<article class="card">` is a card, `<details>` is
an accordion, and `<div role="alert" data-variant="success">` is a success
banner — without any additional class soup. A small set of WebComponents
(`<ot-tabs>`, `<ot-dropdown>`) handle interactive composition.

Integrating OAT UI achieves two complementary goals:

1. **Consistent, zero-maintenance visual style** — mxlit components render
   OAT-compatible semantic HTML and automatically receive OAT's styling without
   bespoke CSS.
2. **Template generation from Python definitions** — each `Widget` subclass
   declares its own Jinja2 template fragment (using OAT HTML), which is
   registered automatically when the class is imported. A `TemplateRegistry`
   assembles these per-widget fragments into the master template, eliminating
   the manually-maintained `{% elif %}` chain.

### 8.2 Goals

| # | Goal |
|---|------|
| G-7 | Replace the monolithic hand-maintained `components.html` `{% elif %}` chain with automatically registered, per-widget Jinja2 template fragments. |
| G-8 | Each `Widget` subclass MUST own its OAT-compatible HTML template fragment as a Python classmethod, co-located with the widget logic. |
| G-9 | A `TemplateRegistry` singleton assembles registered fragments into the complete Jinja2 template at application startup, requiring no manual template edits when new widget types are added. |
| G-10 | OAT UI CSS and JS bundles MUST be the sole styling dependency; all widget-specific inline styles and ad-hoc CSS classes MUST be removed from the template layer. |
| G-11 | HTMX directives propagated through `html_attributes` MUST render correctly on OAT UI-generated HTML elements, enabling partial page updates without JavaScript. |

### 8.3 User Stories

| ID | As a… | I want to… | So that… |
|----|-------|-----------|----------|
| US-10 | library contributor | define a new widget's visual appearance entirely in Python via `template_fragment()` | I never have to touch `components.html` when adding a widget. |
| US-11 | application developer | have all components use a consistent, accessible visual style out of the box | I do not need to write or import any CSS myself. |
| US-12 | application developer | pass `html_attributes={"hx-get": "/api/data", "hx-target": "#panel"}` to any widget | HTMX partial updates work on OAT-rendered elements without any extra glue code. |
| US-13 | library contributor | add `data-variant="danger"` support to any widget via `html_attributes` | I can drive OAT's colour variants from Python without changing templates. |

### 8.4 Functional Requirements — OAT UI Integration

- **FR-22** Every concrete `Widget` subclass MUST implement `template_fragment() -> str` as a `@classmethod` returning a Jinja2 template string that renders the component dict (available as `comp` inside the template) as OAT-compatible semantic HTML.
- **FR-23** `template_fragment()` MUST call the `base_attrs(comp)` macro within the root element tag, ensuring `id`, `class`, `style`, and all `html_attributes` (including HTMX directives) are rendered verbatim.
- **FR-24** Widget classes MUST register their `_component_type` and `template_fragment()` with the `TemplateRegistry` automatically at class-definition time, using a provided `@register_widget` decorator or the `__init_subclass__` hook on `Widget`.
- **FR-25** `TemplateRegistry.build_master_template()` MUST produce a valid, complete Jinja2 template string equivalent in behaviour to the current `components.html`, by assembling the registered per-widget fragments into an `{% if %}…{% elif %}…{% endif %}` dispatch chain.
- **FR-26** OAT UI CSS (`oat.css`) and JS (`oat.js`) MUST be loaded from `src/mxlit/static/` and referenced in the base HTML layout template. No CDN dependency is introduced.
- **FR-27** OAT UI WebComponents (`<ot-tabs>`, `<ot-dropdown>`) MUST be used for the `TabWidget` and any future dropdown widgets, replacing any hand-written JavaScript tab-switching logic.
- **FR-28** The `TemplateRegistry` MUST support hot-reloading: calling `build_master_template()` at any point returns the current state of registered fragments, allowing development servers to regenerate templates without restart.
- **FR-29** All OAT UI `data-variant` values used in template fragments MUST be documented in the widget's `template_fragment()` docstring, listing the supported variant strings.

### 8.5 OAT UI and HTMX Integration

OAT UI and HTMX are complementary: OAT renders semantic HTML elements that
HTMX can target and swap without any JavaScript. The integration pattern is:

1. **Widget emits OAT HTML** — `template_fragment()` produces a semantic element
   (e.g. `<button>`, `<div role="alert">`).
2. **HTMX directives ride in `html_attributes`** — the caller passes
   `html_attributes={"hx-get": "/endpoint", "hx-target": "#panel"}`, which
   `base_attrs(comp)` renders verbatim onto the root OAT element.
3. **OAT handles visual feedback** — `aria-busy="true"` (OAT's spinner trigger)
   can be toggled on the HTMX target via `hx-indicator`, so loading states are
   automatically styled by OAT.
4. **Partial responses return OAT HTML fragments** — server endpoints return
   OAT-compatible HTML snippets (not full pages), enabling seamless swapping
   into the live DOM.

**Requirements for this sub-integration:**

- **FR-30** `html_attributes` values MUST be rendered on the root element of the OAT fragment — never on a wrapper div — so HTMX listeners attach to the correct DOM node.
- **FR-31** Template fragments for container widgets (`SidebarWidget`, `ColumnWidget`, `TabWidget`, `ExpanderWidget`, `ContainerWidget`) MUST include an `id` attribute on their root element when `comp.id` is set, providing stable HTMX `hx-target` selectors.
- **FR-32** The `base_attrs(comp)` macro MUST render `hx-*` attributes without modification (no escaping of the hyphen, no reordering) so HTMX's attribute scanner recognises them correctly.

### 8.6 Non-Goals for OAT UI Integration

- Wrapping OAT UI's JavaScript API (e.g. `ot.toast()`) in Python — callers use `mt.html()` or `html_attributes={"onclick": "ot.toast(...)"}`.
- Supporting OAT UI's theming CSS variables through Python — callers override via a custom stylesheet or `mt.html()`.
- Replacing the `AppContext` dict protocol — `build()` continues to return plain dicts; the template layer is the only consumer of OAT HTML conventions.

### 8.7 Updated Acceptance Criteria

The following criteria extend the list in Section 7:

6. Running `TemplateRegistry.build_master_template()` after importing all widget modules produces a valid Jinja2 template that renders every component type identically to the previous `components.html`.
7. Adding a new widget subclass with `template_fragment()` defined causes that widget to appear in the assembled master template without any manual edits to any file.
8. A `<button>` rendered by `ButtonWidget.template_fragment()` receives OAT's default button styling with no additional CSS.
9. A button with `html_attributes={"hx-post": "/submit", "hx-target": "#result"}` renders `hx-post` and `hx-target` verbatim on the `<button>` element (not on a wrapper), and HTMX intercepts the click correctly.
10. The OAT UI `<ot-tabs>` WebComponent renders the `TabWidget` correctly and keyboard navigation between tabs works without additional JavaScript.
