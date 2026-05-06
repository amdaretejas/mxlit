# mxlit OOP Refactor — Technical Design Document
## (Flutter/Dart-Inspired Architecture)

---

## 1. Current Architecture Analysis

The `mxlit` component system is entirely **procedural**. Each component file
(`text.py`, `widgets.py`, `layout.py`, etc.) exposes plain functions that follow
an identical boilerplate pattern:

```python
def button(label, key=None):
    ctx = get_context()
    widget_key = key or _generate_key(label, "button")
    clicked = session_state.get(widget_key, "false") == "true"
    if widget_key in session_state:
        session_state[widget_key] = "false"
    if ctx:
        ctx.add_component({"type": "button", "label": label, "key": widget_key})
    return clicked
```

**Identified problems with the current design:**

- **Code duplication** — `get_context()`, `_generate_key()`, and
  `session_state.get()` are copy-pasted in every stateful widget
  (11 functions × ~6 repeated lines ≈ 66 lines of boilerplate).
- **No shared contract** — There is no interface enforcing that every component
  can produce its output. Adding a new component type requires knowing the
  ad-hoc dict-key convention by inspection.
- **Tangled concerns** — A single function mixes configuration (label, bounds),
  state I/O (reading / resetting `session_state`), and rendering (building the
  dict). These have different reasons to change and should be separated.
- **`ContainerContextManager` is not a Widget** — Layout containers manipulate
  raw dicts and `current_target` lists but share no base class with the leaf
  components they contain, making it impossible to treat them uniformly.
- **Duplicated key generation** — `_generate_key` is defined independently in
  both `widgets.py` and `charts.py`.

---

## 2. Proposed Class Hierarchy

All base classes live in `src/mxlit/components/base.py`.
Concrete widgets live in their existing module files (`text.py`, `widgets.py`,
`layout.py`, etc.) and import from `base`.

```
Widget  (ABC)
├── StatelessWidget  (ABC)
│   ├── WriteWidget, TitleWidget, HeaderWidget, SubheaderWidget
│   ├── TextWidget, MarkdownWidget, CodeWidget, HtmlWidget
│   ├── LatexWidget, BadgeWidget, WriteStreamWidget, NerTextWidget
│   ├── ImageWidget, AudioWidget, VideoWidget, LogoWidget
│   ├── DataFrameWidget, TableWidget, JsonWidget, MetricWidget
│   ├── StatusWidget
│   ├── ChartWidget
│   └── CardWidget  ←  direct-composition example (child: Widget)
├── StatefulWidget  (ABC)  ←  paired with a State subclass
│   ├── ButtonWidget       (+ ButtonState)
│   ├── TextInputWidget    (+ TextInputState)
│   ├── CheckboxWidget     (+ CheckboxState)
│   ├── SliderWidget       (+ SliderState)
│   ├── NumberInputWidget  (+ NumberInputState)
│   ├── TextAreaWidget     (+ TextAreaState)
│   ├── RadioWidget        (+ RadioState)
│   ├── SelectboxWidget    (+ SelectboxState)
│   ├── ToggleWidget       (+ ToggleState)
│   ├── ColorPickerWidget  (+ ColorPickerState)
│   └── DateInputWidget    (+ DateInputState)
└── CompositeWidget  (Composite pattern + context manager)    ←  imperative composition
    ├── SidebarWidget
    ├── ColumnWidget
    ├── TabWidget
    ├── ExpanderWidget
    └── ContainerWidget
```

> **Two composition models** — `CompositeWidget` subclasses use the **imperative**
> `with`-block model where children are discovered at runtime through
> `AppContext.current_target`. `CardWidget` (and any similar structural wrapper)
> uses the **declarative** model where a `child` or `children` `Widget` instance
> is passed at construction time and resolved recursively inside `build()`. See
> Sections 2.1.2 and 2.5 for a full comparison.

---

### 2.1 `Widget` (ABC) — Root Interface

The root base class defines a **single rendering contract** and a shared
`mount()` lifecycle hook. The method previously called `render()` is replaced
by `build(context)`, which accepts the active `AppContext` explicitly. This
makes every component call traceable to the application state that was live
when the component was built, aligning with the Flutter convention of passing
build context down the tree.

The `Widget.__init__` also accepts four optional keyword-only parameters that
map directly to standard HTML concepts: `id`, `classes`, `styles`, and
`html_attributes`. Every concrete subclass calls `super().__init__(**kwargs)`
to propagate these through the hierarchy without repeating parameter
declarations.

```python
class Widget(ABC):

    def __init__(
        self,
        *,
        id: str | None = None,
        classes: list[str] | str | None = None,
        styles: dict[str, str] | str | None = None,
        html_attributes: dict[str, str] | None = None,
    ) -> None:
        self._id = id
        self._classes = classes
        self._styles = styles
        # Stores arbitrary HTML attributes and event handlers, e.g.:
        #   {"onclick": "console.log('clicked')", "hx-get": "/endpoint"}
        self._html_attributes: dict[str, str] = html_attributes or {}

    def _base_attrs(self) -> dict:
        """
        Return a dict of resolved HTML attribute entries to be merged into
        every component dict produced by build().

        All four keys are always present (possibly None/empty) so that Jinja2
        templates can test for their existence without special-casing absent
        keys. Concrete build() implementations spread this dict into their
        return value:

            return {"type": "button", "label": self._label,
                    "key": self._key, **self._base_attrs()}
        """
        return {
            "id":               self._id,
            "classes":          self._classes,
            "styles":           self._styles,
            "html_attributes":  self._html_attributes,
        }

    # ── Child resolution helpers ───────────────────────────────────────────

    @staticmethod
    def _resolve_child(child: "Widget | None", context: "AppContext") -> "dict | None":
        """
        Recursively resolve a single optional child Widget to a component dict.

        Call this inside build() for any ``child: Widget | None`` field.
        Returns ``None`` unchanged so templates can test for its absence.

            "child": self._resolve_child(self._child, context)
        """
        return child.build(context) if child is not None else None

    @staticmethod
    def _resolve_children(
        children: "list[Widget]", context: "AppContext"
    ) -> "list[dict]":
        """
        Recursively resolve a list of child Widgets to a list of component dicts.

        Call this inside build() for any ``children: list[Widget]`` field.
        Preserves order; empty list returns [].

            "children": self._resolve_children(self._children, context)
        """
        return [child.build(context) for child in children]

    # ── Rendering contract ─────────────────────────────────────────────────

    @abstractmethod
    def build(self, context: AppContext) -> dict:
        """
        Return the component dict consumed by the Jinja2 template engine.

        Parameters
        ----------
        context : AppContext
            The active application context for the current script run.
            Passed explicitly so that every build call is traceable to its
            originating context rather than resolved through a global lookup.

        Contract
        --------
        1. Spread ``self._base_attrs()`` so that ``id``, ``classes``,
           ``styles``, and ``html_attributes`` are always present:

               return {"type": "...", ..., **self._base_attrs()}

        2. For every field that holds a ``Widget`` instance, call
           ``_resolve_child`` / ``_resolve_children`` so the returned dict
           contains only plain Python objects (dicts, lists, strings) — never
           live ``Widget`` objects.  The Jinja2 template engine must receive a
           fully resolved, serialisable tree:

               "child":    self._resolve_child(self._child, context),
               "children": self._resolve_children(self._children, context),

        3. Never call ``mount()`` on a child Widget from inside ``build()``.
           ``mount()`` registers a component with ``AppContext``; calling it
           from a parent's ``build()`` would add the child to the top-level
           component list independently, duplicating it in the rendered output.
           Child Widgets in the direct-composition model are built in-place and
           embedded as nested dicts, not registered separately.
        """

    def mount(self) -> None:
        """
        Resolve the widget lifecycle and register the result with AppContext.

        Default implementation (used by StatelessWidget and CompositeWidget):
            ctx = get_context()
            ctx.add_component(self.build(ctx))

        StatefulWidget subclasses override this method to additionally return
        the widget's current value (e.g. bool for ButtonWidget).
        """
        ctx = get_context()
        if ctx:
            ctx.add_component(self.build(ctx))
```

---

### 2.1.1 HTML Attribute Dictionary

The four base properties cover the most common HTML customisation surface:

| Parameter | Python type | Rendered as |
|---|---|---|
| `id` | `str \| None` | `id="…"` on the root element |
| `classes` | `list[str] \| str \| None` | `class="…"` (list is space-joined) |
| `styles` | `dict[str, str] \| str \| None` | `style="…"` (dict is semicolon-joined) |
| `html_attributes` | `dict[str, str]` | any remaining key/value pairs spread verbatim |

`html_attributes` is the **open-ended escape hatch**. It accepts:

- **Standard event handlers**: `onclick`, `onchange`, `onmouseover`, `oninput`, …
- **HTMX directives**: `hx-get`, `hx-post`, `hx-target`, `hx-confirm`, …
- **ARIA attributes**: `aria-label`, `aria-expanded`, `role`, …
- **Data attributes**: `data-tooltip`, `data-testid`, …
- Any other valid HTML attribute not covered by the typed fields above.

Because `html_attributes` is a plain `dict[str, str]`, adding support for a
new attribute requires no changes to the Python class hierarchy — callers simply
pass the key/value pair and the template layer renders it verbatim.

> **Security note** — `html_attributes` values are rendered with Jinja2's
> `| e` (escape) filter. This prevents HTML injection while still permitting
> valid JavaScript strings in event handler values. Callers are responsible for
> ensuring that any JavaScript passed via `onclick` etc. is trusted code.

---

### 2.1.2 Widget Composition Pattern

The architecture supports two distinct ways to compose widgets. Choosing the
right model for a given widget depends on whether children are **structurally
fixed** or **dynamically determined at runtime**.

#### Composition Model Comparison

| Dimension | Direct Composition | Context Manager (`with`) |
|---|---|---|
| When children are known | At construction time | At script-execution time |
| Child discovery | Constructor argument | `AppContext.current_target` redirection |
| Child resolution | `_resolve_child` / `_resolve_children` inside `build()` | `mount()` called on each nested widget |
| `AppContext` registration | Parent dict only; children are **embedded** | Each child is registered independently |
| Hierarchy in component dict | Nested dicts (`child: {...}`) | Flat `children: [...]` list on parent |
| Base class | `StatelessWidget` (or `StatefulWidget`) | `CompositeWidget` |
| Flutter analogy | `child:` / `children:` properties | `Builder` widget |
| React analogy | `props.children` passed explicitly | `{children}` slot populated by JSX consumers |

#### Typing convention

Child slots use a typed annotation so that both `Widget` instances and
pre-resolved dicts can be accepted by public API wrappers:

```python
# Type alias used throughout the codebase for any child-accepting field.
WidgetOrDict = Widget | dict
```

Public API wrappers (see Section 4) may receive either a live `Widget`
instance or a pre-built dict; the convention for resolving the ambiguity is:

```python
@staticmethod
def _coerce_child(child: "Widget | dict | None",
                  context: "AppContext") -> "dict | None":
    """Resolve a child that may already be a dict (e.g. from an API wrapper)."""
    if child is None:
        return None
    return child.build(context) if isinstance(child, Widget) else child
```

This helper lives on `Widget` alongside `_resolve_child` and
`_resolve_children`, allowing concrete classes to be agnostic about whether
their children arrive as live objects or pre-rendered dicts.

#### Recursive build invariant

The invariant that `build()` must produce a **fully resolved dict tree** means:

- No `Widget` object may appear as a value anywhere in the returned dict.
- The resolution is depth-first: a parent calls `build(context)` on each
  direct child, and each child recursively calls `build(context)` on its own
  children before returning.
- The same `AppContext` instance is threaded through every recursive call so
  all nodes in the tree are built against a consistent application state.
- Cycles are not possible because `Widget` objects are immutable value objects
  constructed fresh per script run; they form a DAG, not a graph.

---

### 2.2 `StatelessWidget` (ABC)

Display-only widgets carry no `session_state` interaction. They only need to
implement `build(context)` to return their component dict. The fallback
no-context `print` path stays inside the thin public API wrapper functions,
keeping these classes pure.

```python
class StatelessWidget(Widget, ABC):
    """Base for display-only components. Subclasses implement build(context)."""
```

**Example concrete subclass:**

```python
class TitleWidget(StatelessWidget):
    def __init__(self, text: str, **kwargs) -> None:
        super().__init__(**kwargs)   # propagates id, classes, styles, html_attributes
        self._text = text

    def build(self, context: AppContext) -> dict:
        return {"type": "title", "content": self._text, **self._base_attrs()}
```

The public API wrapper delegates to `mount()`:

```python
def title(text: str, **kwargs) -> None:
    ctx = get_context()
    if ctx:
        TitleWidget(text, **kwargs).mount()
    else:
        print(f"# {text}")
```

---

### 2.3 `State` (ABC) — Mutable Logic Companion

Inspired directly by Flutter's `State<T>`, this class holds **all mutable
logic** for a `StatefulWidget`. It is created fresh on every mxlit script run
and is never cached across requests, ensuring state is always derived from the
canonical `session_state` store.

```python
class State(ABC):

    def __init__(self) -> None:
        self._widget: StatefulWidget | None = None

    @property
    def widget(self) -> StatefulWidget:
        """Back-reference to the immutable widget configuration."""
        return self._widget

    @widget.setter
    def widget(self, w: StatefulWidget) -> None:
        self._widget = w

    # ── Lifecycle ──────────────────────────────────────────────────────────

    def initState(self) -> None:
        """
        Perform one-time initialisation before build() is called.

        Override to read from session_state, compute defaults, or reset
        ephemeral flags (e.g. clearing a button's clicked state after reading
        it). The default implementation is a deliberate no-op.
        """

    @abstractmethod
    def build(self, context: AppContext) -> dict:
        """Return the component dict for the Jinja2 template."""

    # ── session_state helpers ──────────────────────────────────────────────

    def get_state(self, default=None):
        """Read this widget's current value from session_state."""
        return session_state.get(self.widget._key, default)

    def set_state(self, value) -> None:
        """Write this widget's current value to session_state."""
        session_state[self.widget._key] = value
```

`get_state` and `set_state` use `self.widget._key` so the State never needs to
know the key directly — it is always derived from the owning Widget.

---

### 2.4 `StatefulWidget` (ABC) — Immutable Configuration

The Widget half of the pair holds **only immutable configuration**: label,
default value, bounds, and the derived session-state key. All mutable logic
lives in the paired `State` subclass.

`createState()` is the Flutter-style factory method. It is called at the start
of every `build()` invocation so the State is always freshly initialised from
`session_state` — never cached between requests.

`_active_state` is written by `build()` and read by `mount()` overrides, so
the concrete widget only runs the lifecycle once per render even though it
needs both the component dict (to register) and the current value (to return).

```python
class StatefulWidget(Widget, ABC):

    _component_type: str = ""   # set by every concrete subclass

    def __init__(
        self,
        label: str,
        key: str | None = None,
        **kwargs,          # forwards id, classes, styles, html_attributes to Widget
    ) -> None:
        super().__init__(**kwargs)
        self._label = label
        self._key = key or self._generate_key()
        # Written by build(); read by mount() overrides after build() runs.
        self._active_state: State | None = None

    def _generate_key(self) -> str:
        """Stable, deterministic key from component type + label (MD5)."""
        return hashlib.md5(
            f"{self._component_type}-{self._label}".encode()
        ).hexdigest()

    @abstractmethod
    def createState(self) -> State:
        """
        Factory method — return a fresh, uninitialised State instance.

        Implementations must return a new object on every call. The caller
        (build) is responsible for wiring the widget reference and calling
        initState() before build() on the returned State.
        """

    def build(self, context: AppContext) -> dict:
        """
        Orchestrate the full Flutter-style lifecycle.

        Sequence
        --------
        1. createState()       — fresh State object from the factory
        2. state.widget = self — wire the immutable config back-reference
        3. state.initState()   — sync with session_state / compute defaults
        4. state.build(ctx)    — produce the component dict

        The active State is cached in self._active_state so that mount()
        overrides can read computed values (e.g. _clicked) without running
        the lifecycle a second time.
        """
        self._active_state = self.createState()
        self._active_state.widget = self
        self._active_state.initState()
        return self._active_state.build(context)

    def mount(self) -> None:
        """Register with AppContext. Concrete widgets override to return a value."""
        ctx = get_context()
        if ctx:
            ctx.add_component(self.build(ctx))
```

**Example Widget / State pair (Button):**

`ButtonState.build()` spreads `self.widget._base_attrs()` into the returned
dict so that `id`, `classes`, `styles`, and `html_attributes` are included
alongside the component-specific keys. The template layer can then render them
as HTML attributes without any knowledge of individual widget types.

```python
class ButtonState(State):
    def initState(self) -> None:
        # Read ephemeral click flag then immediately reset it so it is True
        # only for the single request in which the button was clicked.
        self._clicked = self.get_state("false") == "true"
        if self.widget._key in session_state:
            self.set_state("false")

    def build(self, context: AppContext) -> dict:
        return {
            "type":  "button",
            "label": self.widget._label,
            "key":   self.widget._key,
            **self.widget._base_attrs(),   # ← merges id/classes/styles/html_attributes
        }


class ButtonWidget(StatefulWidget):
    _component_type = "button"

    def __init__(
        self,
        label: str,
        key: str | None = None,
        **kwargs,   # id, classes, styles, html_attributes flow up to Widget
    ) -> None:
        super().__init__(label, key, **kwargs)

    def createState(self) -> ButtonState:
        return ButtonState()

    def mount(self) -> bool:            # ← overrides Widget.mount()
        ctx = get_context()
        if ctx:
            ctx.add_component(self.build(ctx))  # build() sets _active_state
            return self._active_state._clicked
        return False
```

**Caller example — custom styling and a JS alert handler:**

```python
mt.button(
    "Click Me",
    classes="btn-primary",
    styles={"margin-top": "10px"},
    html_attributes={"onclick": "console.log('clicked')"},
)
```

The same pattern applies to any other widget. For example, adding an HTMX
directive to a text input requires no changes to the widget class itself:

```python
mt.text_input(
    "Search",
    html_attributes={"hx-get": "/search", "hx-trigger": "keyup changed delay:300ms",
                     "hx-target": "#results"},
)
```


---

### 2.5 `CompositeWidget` — Imperative Composition via Context Manager

`CompositeWidget` is the base class for **layout containers** that collect an
open-ended set of children at script-execution time. It implements both the
Composite design-pattern interface (`add` / `remove`) and the Python
context-manager protocol (`__enter__` / `__exit__`) so child widgets are
captured imperatively via the familiar `with` block.

This is distinct from the **direct (declarative) composition** model described
in Section 2.1.2. The table below clarifies when to reach for each:

| Question | Context Manager (`CompositeWidget`) | Direct Composition (`CardWidget`-style) |
|---|---|---|
| Are children fixed at widget construction? | No — determined by runtime script flow | Yes — passed as `child` / `children` args |
| Is the number of children bounded? | Unbounded | Typically 1 (`child`) or a fixed list |
| Do children register with `AppContext`? | Yes — each child calls `mount()` | No — embedded as nested dicts |
| Jinja2 template shape | `component.children` list | `component.child` single dict |

> **Critical constraint** — In the Context Manager model, `_children` is a
> `list[dict]` populated by each nested widget's `mount()` call. In the Direct
> Composition model, `_resolve_child` / `_resolve_children` are called inside
> `build()` and the results are embedded in the parent dict. **Never mix the
> two models in the same widget**: do not call `mount()` on a direct child, and
> do not use `_resolve_child` to build children that are expected to register
> with `AppContext` independently.

```python
class CompositeWidget(Widget):

    # Base Widget kwargs (id, classes, styles, html_attributes) are extracted
    # by name and forwarded to super().__init__(); everything else is treated
    # as a container-specific prop stored in self._props.
    _BASE_KWARG_NAMES = frozenset({"id", "classes", "styles", "html_attributes"})

    def __init__(self, container_type: str, **props) -> None:
        base_kwargs = {k: props.pop(k) for k in list(props) if k in self._BASE_KWARG_NAMES}
        super().__init__(**base_kwargs)
        self._container_type = container_type
        self._props = props
        self._children: list[dict] = []   # rendered dicts, not Widget objects
        self._parent_target: list | None = None
        self._added_to_parent: bool = False

    # ── Composite interface ────────────────────────────────────────────────

    def add(self, component: dict) -> None:
        """Explicitly add a rendered component dict to this container."""
        self._children.append(component)

    def remove(self, component: dict) -> None:
        """Remove a rendered component dict from this container."""
        self._children.remove(component)

    # ── Widget interface ───────────────────────────────────────────────────

    def build(self, context: AppContext) -> dict:
        return {"type": self._container_type,
                "children": self._children,
                **self._props,
                **self._base_attrs()}   # ← merges id/classes/styles/html_attributes

    def mount(self) -> None:
        ctx = get_context()
        if ctx:
            ctx.add_component(self.build(ctx))

    # ── Context manager interface ──────────────────────────────────────────

    def __enter__(self) -> "CompositeWidget":
        ctx = get_context()
        if ctx:
            self._parent_target = ctx.current_target
            # Redirect nested mount() calls to populate _children directly.
            ctx.current_target = self._children
        return self

    def __exit__(self, *_) -> None:
        ctx = get_context()
        if ctx:
            ctx.current_target = self._parent_target
            if not self._added_to_parent:
                ctx.add_component(self.build(ctx))
                self._added_to_parent = True
```

> **Design note — why `_children` stores dicts, not Widget objects**
>
> `AppContext.current_target` has always been a `list[dict]`. Every
> `Widget.mount()` call ends by calling `ctx.add_component(dict)`, which
> appends to `current_target`. By making `_children` the same type, any widget
> nested inside a `with` block simply calls its normal `mount()` path and the
> resulting dict lands in `_children` transparently — no special-casing needed.
> Neither `server.py` nor any Jinja2 template requires any modification.

**Concrete layout subclasses** are thin — they only set the container type and
any fixed props in `__init__`:

```python
class SidebarWidget(CompositeWidget):
    def __init__(self) -> None:
        super().__init__("sidebar")

    def __enter__(self) -> "SidebarWidget":
        # Reset for a fresh `with` block on every script run.
        self._children, self._added_to_parent, self._parent_target = [], False, None
        return super().__enter__()

class ColumnWidget(CompositeWidget):
    def __init__(self, weight: int = 1) -> None:
        super().__init__("column", weight=weight)

class TabWidget(CompositeWidget):
    def __init__(self, label: str) -> None:
        super().__init__("tab", label=label)

class ExpanderWidget(CompositeWidget):
    def __init__(self, label: str, icon: str | None = None) -> None:
        super().__init__("expander", label=label, icon=icon)

class ContainerWidget(CompositeWidget):
    def __init__(self, horizontal: bool = False) -> None:
        super().__init__("container", horizontal=horizontal)
```

### 2.5.1 Direct Composition — `CardWidget` Example

`CardWidget` illustrates the declarative model. It inherits from
`StatelessWidget` (not `CompositeWidget`) because its single child is a
**fixed structural slot** known at construction time — not an open-ended list
accumulated at runtime.

```python
class CardWidget(StatelessWidget):
    """
    A structural wrapper that renders a titled card around exactly one child
    widget.  Uses direct composition: the child is built recursively inside
    build() rather than collected via a with block.
    """

    def __init__(
        self,
        child: Widget,
        title: str | None = None,
        **kwargs,   # id, classes, styles, html_attributes forwarded to Widget
    ) -> None:
        super().__init__(**kwargs)
        self._child = child
        self._title = title

    def build(self, context: AppContext) -> dict:
        return {
            "type":  "card",
            "title": self._title,
            # _resolve_child calls self._child.build(context) recursively,
            # ensuring the Jinja2 template receives a plain dict, not a Widget.
            "child": self._resolve_child(self._child, context),
            **self._base_attrs(),
        }
```

**Usage — passing a Widget instance at construction time:**

```python
# Direct Widget construction (library-internal or advanced usage):
CardWidget(
    child=ButtonWidget("Click Me", classes="btn-primary"),
    title="My Card",
    styles={"border": "1px solid #ccc"},
).mount()
```

**Usage — via the public API wrapper:**

```python
# mt.card() accepts either a live Widget or the return value of a widget call.
# Passing a Widget instance is the preferred form for structural composition.
mt.card(
    title="My Card",
    child=ButtonWidget("Click Me"),
)
```

**Multi-child variant** — when a card needs an ordered list of children,
replace `child: Widget` with `children: list[Widget]` and use
`_resolve_children`:

```python
class CardWidget(StatelessWidget):
    def __init__(
        self, children: list[Widget], title: str | None = None, **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        self._children_widgets = children
        self._title = title

    def build(self, context: AppContext) -> dict:
        return {
            "type":     "card",
            "title":    self._title,
            "children": self._resolve_children(self._children_widgets, context),
            **self._base_attrs(),
        }
```

> **Design note — direct children bypass `AppContext`**
>
> Because `_resolve_child` calls `child.build(context)` directly (never
> `child.mount()`), the child dict is **embedded** inside the parent's
> component dict. It is **not** added to `AppContext.current_target`
> independently. This means the Jinja2 template must recurse into
> `component.child` to render it, rather than finding it as a sibling in the
> top-level component list.  Template authors should use a recursive
> `render_component` macro (see Section 6) to handle both flat and nested
> component dicts uniformly.

---

## 3. Lifecycle Orchestration

The table below maps each branch of the hierarchy to its exact `mount()` path:

| Branch | `mount()` sequence |
|---|---|
| `StatelessWidget` | `ctx = get_context()` → `self.build(ctx)` → `ctx.add_component(dict)` |
| `StatefulWidget` | `ctx = get_context()` → `self.build(ctx)` [which runs `createState()` → `state.widget=self` → `state.initState()` → `state.build(ctx)`] → `ctx.add_component(dict)` → **return value** |
| `CompositeWidget` | `__enter__`: redirect `ctx.current_target` to `_children`. `__exit__`: restore target, call `self.build(ctx)` → `ctx.add_component(dict)` |
| Direct-composition widget | `self.build(ctx)` calls `_resolve_child` / `_resolve_children` recursively; children are **embedded** in the returned dict, not registered separately |

### Why `build(context)` instead of `build()`?

Passing `context` explicitly rather than resolving it via `get_context()`
inside `build()` provides three concrete benefits:

1. **Traceability** — every call site shows which context the component was
   built against, making debugging and testing straightforward.
2. **Testability** — unit tests can pass a mock `AppContext` directly to
   `build()` without patching a global `ContextVar`.
3. **Flutter alignment** — mirrors Flutter's `build(BuildContext context)`
   signature, making the architecture immediately recognisable to developers
   who know the Flutter model.

---

## 4. API Compatibility Strategy

Existing public functions in `__init__.py` keep their current positional
signatures. Each wrapper gains an optional `**kwargs` tail that is forwarded
transparently to the underlying `Widget.__init__`. Callers who never pass
`id`, `classes`, `styles`, or `html_attributes` see no difference — existing
call sites remain valid without any changes.

```python
# widgets.py  (after refactor)
def button(
    label: str,
    key: str | None = None,
    *,
    classes: list[str] | str | None = None,
    styles: dict[str, str] | str | None = None,
    html_attributes: dict[str, str] | None = None,
    id: str | None = None,
) -> bool:
    return ButtonWidget(
        label, key,
        id=id, classes=classes, styles=styles,
        html_attributes=html_attributes,
    ).mount()


def text_input(
    label: str,
    value: str = "",
    key: str | None = None,
    *,
    classes: list[str] | str | None = None,
    styles: dict[str, str] | str | None = None,
    html_attributes: dict[str, str] | None = None,
    id: str | None = None,
) -> str:
    return TextInputWidget(
        label, value, key,
        id=id, classes=classes, styles=styles,
        html_attributes=html_attributes,
    ).mount()


def slider(
    label: str,
    min_value: int = 0,
    max_value: int = 100,
    value: int | None = None,
    key: str | None = None,
    *,
    classes: list[str] | str | None = None,
    styles: dict[str, str] | str | None = None,
    html_attributes: dict[str, str] | None = None,
    id: str | None = None,
) -> int:
    return SliderWidget(
        label, min_value, max_value, value, key,
        id=id, classes=classes, styles=styles,
        html_attributes=html_attributes,
    ).mount()
```

The four new keyword-only parameters (`id`, `classes`, `styles`,
`html_attributes`) are **always keyword-only** (placed after the `*` separator)
so they cannot displace existing positional arguments. This preserves full
backwards compatibility with every existing call site.

`mount()` is overridden in each concrete `StatefulWidget` to return the
appropriate typed value after registering the component dict. Stateless
component wrappers remain identical to the current implementation — the only
change is that the dict is now produced by `build(ctx)` on a class instance
rather than built inline.

### 4.1 Direct-Composition Widget Wrappers

Public API wrappers for direct-composition widgets accept a `child` (or
`children`) parameter typed as `Widget`. The wrapper's only job is to
construct the underlying widget class and call `mount()`; no child resolution
happens in the wrapper — that is deferred to `build()`.

```python
# layout.py  (after refactor) — wrapper for a direct-composition widget
def card(
    child: Widget,
    title: str | None = None,
    *,
    id: str | None = None,
    classes: list[str] | str | None = None,
    styles: dict[str, str] | str | None = None,
    html_attributes: dict[str, str] | None = None,
) -> None:
    """
    Render a titled card around a single child widget.

    Parameters
    ----------
    child : Widget
        The widget to embed inside the card.  Pass a live Widget instance
        (e.g. ButtonWidget("Click Me")) rather than the result of calling
        mt.button(), which would register the button independently and return
        a plain bool — not a Widget.
    title : str | None
        Optional heading rendered above the child.
    """
    CardWidget(
        child, title,
        id=id, classes=classes, styles=styles,
        html_attributes=html_attributes,
    ).mount()
```

> **Caller guidance** — when passing a widget to a `child` parameter, always
> pass the **Widget constructor directly**, not the result of calling the
> public API wrapper.  Public API wrappers call `mount()`, which registers the
> component and returns a value (e.g. `bool` for `button`), not a `Widget`.
>
> ```python
> # ✓ Correct — ButtonWidget is a Widget instance; build() can be called on it.
> mt.card(title="Actions", child=ButtonWidget("Save"))
>
> # ✗ Wrong — mt.button() returns bool, not a Widget; card() cannot build it.
> mt.card(title="Actions", child=mt.button("Save"))
> ```

Backwards compatibility is guaranteed by five properties:

1. `AppContext.current_target` still receives `list[dict]` — Widget objects
   are never stored there, only rendered dicts produced by `build(ctx)`.
2. Every `build(ctx)` returns a dict with the same component-specific keys as
   before plus the four new base keys; templates ignore unknown keys so no
   template changes are required for existing components.
3. All existing public function call sites continue to work unchanged.
4. The four new parameters are keyword-only and default to `None`/empty, so
   omitting them produces the same dict as before.
5. `server.py`, `context.py`, `state.py`, and all template files remain
   untouched for the core refactor; see Section 6 for optional template
   enhancements to render the new attributes.

---

## 5. Step-by-Step Migration Plan

| Step | File | Action |
|------|------|--------|
| **1** | `components/base.py` *(new)* | Implement `Widget` (with `_resolve_child`, `_resolve_children`, `_coerce_child`, `_base_attrs`), `StatelessWidget`, `State`, `StatefulWidget`, `CompositeWidget` |
| **2** | `components/text.py` | Add `XxxWidget(StatelessWidget)` for each text component; replace each function body with `XxxWidget(...).mount()` |
| **3** | `components/data.py` | Same pattern: `DataFrameWidget`, `TableWidget`, `JsonWidget`, `MetricWidget` |
| **4** | `components/media.py` | Same pattern: `ImageWidget`, `AudioWidget`, `VideoWidget`, `LogoWidget` |
| **5** | `components/status.py` | Introduce `StatusWidget(StatelessWidget)` parametrised by `status_type`; five public functions delegate to it |
| **6** | `components/charts.py` | Introduce `ChartWidget(StatelessWidget)`; key generation moves into the class; consolidate `_format_chart_data` as a module-level helper |
| **7** | `components/widgets.py` | For each interactive widget: add `XxxState(State)` + `XxxWidget(StatefulWidget)` pair; `mount()` returns the typed current value; delete module-level `_generate_key` |
| **8** | `components/layout.py` | Replace `ContainerContextManager` and `Sidebar` with `CompositeWidget` subclasses; `columns()` returns `list[ColumnWidget]`; `tabs()` returns `list[TabWidget]` |
| **9** | `components/composite.py` *(new)* | Implement direct-composition widgets (`CardWidget` and any future structural wrappers); each accepts `child: Widget` or `children: list[Widget]` and resolves them in `build()` using `_resolve_child` / `_resolve_children` |
| **10** | `__init__.py` | Add `id`, `classes`, `styles`, `html_attributes` keyword-only params to each public wrapper; add `child: Widget` param to composition wrappers (e.g. `card()`); forward all to widget constructor |
| **11** | `context.py`, `state.py`, `server.py` | **No changes required** |
| **12** | `templates/components.html` | Add attribute-rendering macros and a recursive `render_component` macro to handle nested `child` / `children` dicts (see Section 6); existing component blocks remain structurally unchanged |
| **13** | `static/` *(new files)* | **OAT UI asset installation** — download `oat.css` and `oat.js` bundles from `github.com/knadh/oat` (latest release) into `src/mxlit/static/`. Reference both files in the base HTML layout template (`<link>` + `<script defer>`). No CDN; assets are vendored. |
| **14** | `components/registry.py` *(new)* | **`TemplateRegistry` implementation** — implement `TemplateRegistry` (see Section 8.3): `register()`, `build_master_template()`, `write_template()`. Add `@register_widget` decorator. Wire `Widget.__init_subclass__` to auto-register any subclass that defines both `_component_type` and `template_fragment()`. Add `templates/macros.html` with the shared `base_attrs`, `render_component`, and `render_children` macros. |
| **15** | all `components/*.py` | **Per-widget `template_fragment()` migration** — add `@register_widget` decorator and `template_fragment() -> str` classmethod to every concrete widget class, following the OAT HTML mapping in Section 8.4 and the reference examples in Section 8.5. Once all widgets are migrated, call `TemplateRegistry.write_template("src/mxlit/templates/components.html")` at app startup (in `server.py`) to replace the static hand-maintained template with the generated one. |

### Per-widget State class responsibilities

Each `XxxState.initState()` is responsible for the specific session_state
operations that were previously scattered across the procedural functions:

| Widget | `initState()` responsibility |
|--------|------------------------------|
| `ButtonState` | Read `"true"/"false"` flag → `_clicked`; immediately reset flag to `"false"` |
| `TextInputState` | Read current string from `session_state`, fall back to constructor default |
| `CheckboxState` | Decode `"true"/"false"` string → `bool`; fall back to constructor default |
| `SliderState` | Cast `session_state` value to `int`; apply `min_value` as fallback default |
| `NumberInputState` | Detect `int` vs `float` from constructor params; cast accordingly |
| `TextAreaState` | Read current string; fall back to constructor default |
| `RadioState` | Resolve selected option string; fall back to `options[index]` |
| `SelectboxState` | Same as `RadioState` |
| `ToggleState` | Same decoding as `CheckboxState` |
| `ColorPickerState` | Read hex string; fall back to `"#000000"` |
| `DateInputState` | Read date string; fall back to empty string |


---

## 6. Template Considerations — Rendering HTML Attributes

Every component dict now carries four additional keys beside its existing
component-specific fields:

| Key | Python type | Expected HTML output |
|---|---|---|
| `id` | `str \| None` | `id="value"` |
| `classes` | `list[str] \| str \| None` | `class="a b c"` |
| `styles` | `dict[str, str] \| str \| None` | `style="margin-top: 10px; color: red"` |
| `html_attributes` | `dict[str, str]` | one `key="value"` pair per entry |

### 6.1 Recommended Jinja2 Macro

A single reusable macro in `components.html` (or a shared `macros.html`
partial) handles all four keys, keeping individual component blocks clean:

```jinja2
{# ── Reusable attribute-rendering macro ──────────────────────────── #}
{% macro base_attrs(component) %}
  {%- if component.id %} id="{{ component.id | e }}"{% endif %}
  {%- if component.classes %}
    {%- if component.classes is string %}
      class="{{ component.classes | e }}"
    {%- else %}
      class="{{ component.classes | join(' ') | e }}"
    {%- endif %}
  {%- endif %}
  {%- if component.styles %}
    {%- if component.styles is string %}
      style="{{ component.styles | e }}"
    {%- else %}
      style="{{ component.styles.items() | map('join', ': ') | join('; ') | e }}"
    {%- endif %}
  {%- endif %}
  {%- for attr, val in (component.html_attributes or {}).items() %}
    {{ attr | e }}="{{ val | e }}"
  {%- endfor %}
{% endmacro %}
```

### 6.2 Usage in Component Blocks

Each component block calls `base_attrs(component)` inside its root element tag.
No other changes to the block's structure are required:

```jinja2
{# Before #}
{% elif component.type == "button" %}
  <button name="{{ component.key }}" ...>{{ component.label }}</button>

{# After — add base_attrs() call inside the opening tag #}
{% elif component.type == "button" %}
  <button name="{{ component.key }}" {{ base_attrs(component) }} ...>
    {{ component.label }}
  </button>
```

### 6.3 Security and Escaping Policy

- All values are passed through Jinja2's `| e` (auto-escape) filter.
- **Attribute names** in `html_attributes` are also escaped. Callers are
  expected to supply valid HTML attribute names; the template does not validate
  name syntax.
- JavaScript values in event handlers (e.g., `onclick`) are HTML-escaped but
  **not** JavaScript-sanitised. Callers are responsible for ensuring that
  event handler strings are trusted, application-controlled code — never
  user-supplied data passed verbatim.
- HTMX and `data-*` attributes are rendered identically to event handlers; no
  special handling is required.

### 6.4 Rendering Precedence

Because `html_attributes` is spread last in the dict (see `_base_attrs()`),
any key that conflicts with a component-specific attribute (e.g., setting a
second `name` attribute via `html_attributes={"name": "..."}`) will appear as
a duplicate HTML attribute. Browsers silently use the first occurrence. This
is an intentional constraint: component-specific keys always win, and callers
should not attempt to override them via `html_attributes`.




---

## 7. Widget API Reference & Usage Examples

This section provides realistic, runnable usage examples for every `mt.*`
function.  All snippets reflect the **new OOP design** — positional arguments
are unchanged from the current API; the new keyword-only parameters (`id`,
`classes`, `styles`, `html_attributes`) appear in examples that demonstrate
styling or event-handler attachment.

```python
import mxlit as mt          # public API wrappers
# Widget classes are available from the components package for direct
# instantiation (e.g. when passing a child to a composition widget):
from mxlit.components.base import (
    ButtonWidget, TextInputWidget, CheckboxWidget, SliderWidget,
    NumberInputWidget, TextAreaWidget, RadioWidget, SelectboxWidget,
    ToggleWidget, ColorPickerWidget, DateInputWidget,
    TitleWidget, WriteWidget, MarkdownWidget, MetricWidget,
)
from mxlit.components.composite import CardWidget
```

---

### 7.1 Text & Content

Stateless widgets — they write to the page and return `None`.

#### Headings

```python
mt.title("Inventory Dashboard")        # <h1>
mt.header("Stock Overview")            # <h2>
mt.subheader("Low-stock Alerts")       # <h3>
```

#### `mt.write` — multi-value output

`write` accepts any number of arguments, converting each to `str`.

```python
mt.write("Current user:", mt.session_state.get("username", "guest"))
mt.write("Items in cart:", 3, "| Total: $47.99")
```

#### `mt.text` — fixed-width line

```python
mt.text("Request ID: a3f9-11ec-8d21-0242ac130003")
```

#### `mt.markdown` — rich formatted content

```python
mt.markdown("""
## Model Evaluation

| Metric    | Score |
|-----------|-------|
| Accuracy  | 94.2% |
| Precision | 91.8% |
| Recall    | 96.1% |

> Results measured on the **held-out test set** (n = 10,000).
""")
```

#### `mt.code` — verbatim code block

```python
mt.code("""
def predict(model, X):
    probs = model.predict_proba(X)
    return probs.argmax(axis=1)
""")
```

#### `mt.html` — raw HTML injection

```python
mt.html("""
<div style="padding:.75rem 1rem;background:#fff3cd;border-left:4px solid #ffc107;
            border-radius:4px;">
  <strong>Maintenance window:</strong> tonight 23:00–01:00 UTC.
</div>
""")
```

#### `mt.latex` — mathematical expressions

```python
mt.latex(r"E = mc^2")
mt.latex(r"\hat{y} = \sigma\!\left(\mathbf{w}^\top \mathbf{x} + b\right)")
mt.latex(r"\frac{\partial \mathcal{L}}{\partial \mathbf{w}} = -\frac{1}{N}\sum_{i=1}^{N}(y_i - \hat{y}_i)\mathbf{x}_i")
```

#### `mt.badge` — inline status chip

```python
mt.write("Pipeline status:")
mt.badge("Passing")
mt.badge("v3.2.1")
mt.badge("Beta")
```

#### `mt.ner_text` — named-entity highlights

```python
text = "Barack Obama served as the 44th President of the United States from 2009 to 2017."
entities = [
    {"start": 0,  "end": 12, "label": "PERSON"},
    {"start": 49, "end": 62, "label": "GPE"},
    {"start": 68, "end": 72, "label": "DATE"},
    {"start": 76, "end": 80, "label": "DATE"},
]
mt.ner_text(text, entities)
```

#### `mt.write_stream` — real-time streaming output

```python
def token_stream():
    import time
    tokens = "Mxlit streams responses token by token using server-sent events.".split()
    for tok in tokens:
        time.sleep(0.06)
        yield tok + " "

if mt.button("Stream output"):
    mt.write_stream(token_stream())
```

---

### 7.2 Input Widgets

Stateful widgets — they persist their value in `session_state` and return
their current value on every script run.

#### `mt.button` — ephemeral click signal

`button` returns `True` only on the run triggered by the click; it resets to
`False` immediately afterwards.

```python
# Basic usage
if mt.button("Refresh data"):
    mt.session_state["data"] = fetch_data()

# Styled button using new design kwargs
if mt.button(
    "Download CSV",
    classes="btn btn-primary",
    styles={"min-width": "160px"},
    html_attributes={"onclick": "this.innerText='Downloading…'"},
):
    mt.success("CSV exported.")

# Two-step confirmation pattern
if "pending_delete" not in mt.session_state:
    mt.session_state["pending_delete"] = False

if mt.button("Delete project"):
    mt.session_state["pending_delete"] = True

if mt.session_state["pending_delete"]:
    mt.warning("This will permanently delete the project and all its data.")
    col_yes, col_no = mt.columns(2)
    with col_yes:
        if mt.button("Confirm delete", key="del_yes"):
            mt.session_state["pending_delete"] = False
            mt.error("Project deleted.")
    with col_no:
        if mt.button("Cancel", key="del_no"):
            mt.session_state["pending_delete"] = False
```

#### `mt.text_input` — single-line text field

```python
query    = mt.text_input("Search", value="")
api_key  = mt.text_input("API key", id="api-key-field", classes="input-secret")

if not api_key:
    mt.warning("An API key is required to run searches.")
elif query:
    mt.write(f"Searching for: **{query}**")
```

#### `mt.checkbox` — boolean toggle

```python
show_raw   = mt.checkbox("Show raw data",        value=False)
auto_save  = mt.checkbox("Auto-save on change",  value=True)
agree      = mt.checkbox("I accept the terms of service")

if not agree:
    mt.info("Please accept the terms to continue.")
```

#### `mt.slider` — numeric range

```python
top_k  = mt.slider("Results to show",   min_value=5,  max_value=100, value=20)
thresh = mt.slider("Confidence cutoff", min_value=0,  max_value=100, value=75)

mt.write(f"Top {top_k} results with ≥{thresh}% confidence.")
```


#### `mt.number_input` — integer or float entry

The return type matches the input types: pass any `float` argument to get a
`float` back; otherwise returns `int`.

```python
quantity = mt.number_input("Quantity",   min_value=1,   max_value=999,  value=1)
unit_price = mt.number_input("Unit price ($)", min_value=0.0, value=9.99)
discount   = mt.number_input("Discount (%)",   min_value=0.0, max_value=100.0, value=0.0)

subtotal = quantity * unit_price * (1 - discount / 100)
mt.metric("Order subtotal", f"${subtotal:.2f}")
```

#### `mt.text_area` — multi-line text entry

```python
prompt = mt.text_area(
    "System prompt",
    value="You are a helpful assistant.",
    classes="font-mono",
    styles={"min-height": "120px"},
)
mt.write(f"{len(prompt)} characters")

if mt.button("Save prompt"):
    mt.session_state["system_prompt"] = prompt
    mt.success("Prompt saved.")
```

#### `mt.radio` — mutually exclusive options

```python
plan = mt.radio(
    "Subscription tier",
    options=["Starter — free", "Pro — $29/mo", "Enterprise — contact us"],
    index=0,
)

feature_map = {
    "Starter — free":          ("100 req/day",   "Community support"),
    "Pro — $29/mo":            ("10,000 req/day", "Email support"),
    "Enterprise — contact us": ("Unlimited",      "Dedicated SLA"),
}
quota, support = feature_map[plan]
mt.write(f"**Quota:** {quota}  |  **Support:** {support}")
```

#### `mt.selectbox` — dropdown selector

```python
region   = mt.selectbox("AWS region",
                        options=["us-east-1", "eu-west-1", "ap-southeast-1"])
instance = mt.selectbox("Instance type",
                        options=["t3.micro", "t3.medium", "c5.large", "c5.xlarge"],
                        index=1)
mt.write(f"Deploying on **{instance}** in **{region}**.")
```

#### `mt.toggle` — on/off switch

```python
live_mode    = mt.toggle("Live data",        value=True)
dark_ui      = mt.toggle("Dark mode",        value=False)
beta_preview = mt.toggle("Beta features")

if beta_preview:
    mt.warning("Beta features may change without notice.")
if live_mode:
    mt.badge("LIVE")
```

#### `mt.color_picker` — hex colour selector

```python
accent = mt.color_picker("Accent colour",     value="#4f86c6")
bg     = mt.color_picker("Background colour", value="#f8f9fa")

mt.html(f"""
<div style="padding:1rem;background:{bg};border-top:4px solid {accent};
            border-radius:6px;margin-top:.5rem;">
  <strong style="color:{accent};">Theme preview</strong>
  <p style="margin:.25rem 0 0;">This is how your accent colour looks on the background.</p>
</div>
""")
```

#### `mt.date_input` — native date picker

```python
from_date = mt.date_input("From", value="2024-01-01")
to_date   = mt.date_input("To",   value="2024-12-31")

if from_date and to_date:
    if from_date > to_date:
        mt.error("'From' must be on or before 'To'.")
    else:
        mt.write(f"Reporting window: **{from_date}** → **{to_date}**")
        if mt.button("Run report"):
            mt.session_state["report_range"] = (from_date, to_date)
            mt.success("Report queued.")
```

---

### 7.3 Data Display

#### `mt.dataframe` — interactive HTML table from a pandas DataFrame

```python
import pandas as pd

df = pd.DataFrame({
    "Model":     ["ResNet-50", "EfficientNet-B3", "ViT-B/16"],
    "Accuracy":  [92.3, 94.1, 95.8],
    "Latency ms": [12, 18, 45],
    "Parameters": ["25M", "12M", "86M"],
})
mt.subheader("Model comparison")
mt.dataframe(df)
```

#### `mt.table` — static (non-interactive) table

```python
summary = {"Epoch": [1, 2, 3], "Loss": [0.82, 0.54, 0.31], "Val loss": [0.91, 0.63, 0.40]}
mt.subheader("Training log")
mt.table(summary)
```

#### `mt.json` — pretty-printed JSON viewer

```python
mt.subheader("API response")
mt.json({
    "status":  "success",
    "version": "2.1.0",
    "results": [
        {"id": 1, "score": 0.97, "label": "cat"},
        {"id": 2, "score": 0.88, "label": "dog"},
    ],
})
```

#### `mt.metric` — KPI card with optional delta

```python
col1, col2, col3, col4 = mt.columns(4)
with col1:
    mt.metric("Revenue",       "$1,284,300", "+8.3%")
with col2:
    mt.metric("Active users",  "42,190",     "+1,204")
with col3:
    mt.metric("Churn rate",    "2.1%",       "-0.4%")
with col4:
    mt.metric("Avg session",   "4m 32s",     "+12s")
```

---

### 7.4 Media

#### `mt.image` — URL or file-path image

```python
mt.image("https://picsum.photos/seed/mxlit/800/300", width=700)

# Responsive thumbnail grid using columns
thumbs = [
    ("https://picsum.photos/seed/a/200", "Alps"),
    ("https://picsum.photos/seed/b/200", "Beach"),
    ("https://picsum.photos/seed/c/200", "City"),
]
cols = mt.columns(len(thumbs))
for col, (url, caption) in zip(cols, thumbs):
    with col:
        mt.image(url, width=200)
        mt.text(caption)
```

#### `mt.audio` — inline audio player

```python
mt.subheader("Podcast episode")
mt.audio("https://www.soundhelix.com/examples/mp3/SoundHelix-Song-1.mp3")
```

#### `mt.video` — inline video player

```python
mt.subheader("Product demo")
mt.video("https://www.w3schools.com/html/mov_bbb.mp4")
```

#### `mt.logo` — brand logo at the top of the page

```python
mt.logo("https://www.python.org/static/community_logos/python-logo-master-v3-TM.png")
```

---

### 7.5 Status & Feedback

Each status function wraps its message in a coloured callout banner.

```python
# Informational banner before a heavy operation
mt.info("This query may take up to 30 seconds on large datasets.")

# Validation feedback
if not api_key:
    mt.warning("No API key provided — results will use cached data.")

# Successful outcome
if mt.button("Run pipeline"):
    mt.success("Pipeline completed in 4.2 s — 1,204 records processed.")

# Hard error with context
mt.error("Connection to database timed out after 10 s. Check VPN connectivity.")

# Unhandled exceptions — display traceback without crashing the app
try:
    result = int("not-a-number")
except ValueError as exc:
    mt.exception(exc)
```


---

### 7.6 Charts

All four chart functions accept a `data` argument (list or dict) and optional
Chart.js `kwargs` forwarded to the `options` object.

#### `mt.line_chart` — time-series or sequential data

```python
# Simple list → auto-labelled 0, 1, 2 …
mt.line_chart([42, 58, 73, 61, 89, 95, 102])

# Dict → keys become x-axis labels
mt.line_chart({
    "Jan": 1_200, "Feb": 1_450, "Mar": 1_820,
    "Apr": 1_690, "May": 2_100, "Jun": 2_340,
})
```

#### `mt.bar_chart` — categorical comparisons

```python
mt.bar_chart({
    "Python":     72,
    "JavaScript": 65,
    "TypeScript": 48,
    "Rust":       34,
    "Go":         29,
})
```

#### `mt.area_chart` — cumulative or filled trend

```python
# Shows filled area under the curve — same API as line_chart
mt.area_chart({
    "Q1": 12_300,
    "Q2": 18_750,
    "Q3": 21_900,
    "Q4": 29_100,
})
```

#### `mt.scatter_chart` — correlation / bivariate distribution

```python
import random
random.seed(42)
xs = [random.gauss(0, 1) for _ in range(80)]
ys = [x * 0.7 + random.gauss(0, 0.5) for x in xs]

mt.scatter_chart({"x": xs, "y": ys})
```

#### Combined dashboard example

```python
mt.title("Sales Analytics")

tab_trend, tab_breakdown, tab_raw = mt.tabs(["Trend", "Breakdown", "Raw data"])

with tab_trend:
    mt.subheader("Monthly revenue (area chart)")
    mt.area_chart({"Jan": 9_200, "Feb": 11_400, "Mar": 13_100,
                   "Apr": 12_700, "May": 15_300, "Jun": 17_800})

with tab_breakdown:
    mt.subheader("Revenue by region (bar chart)")
    mt.bar_chart({"EMEA": 42_300, "APAC": 38_700, "AMER": 61_200})

with tab_raw:
    import pandas as pd
    mt.dataframe(pd.DataFrame({
        "Month":   ["Jan", "Feb", "Mar", "Apr", "May", "Jun"],
        "Revenue": [9_200, 11_400, 13_100, 12_700, 15_300, 17_800],
    }))
```

---

### 7.7 Layout & Composition

#### `mt.sidebar` — persistent side panel (context manager)

`sidebar` is a singleton — there is only one sidebar per page.

```python
with mt.sidebar:
    mt.header("⚙ Settings")
    theme   = mt.selectbox("Theme",   options=["Light", "Dark", "System"])
    lang    = mt.selectbox("Language", options=["English", "French", "Japanese"])
    verbose = mt.toggle("Verbose output", value=False)

mt.title("Main content area")
mt.write(f"Running in **{theme}** theme, language **{lang}**.")
if verbose:
    mt.info("Verbose mode is on — extra diagnostics will be shown.")
```

#### `mt.columns` — horizontal grid of panels

Pass an integer for equal widths, or a list of relative weights.

```python
# Equal-width columns
col1, col2, col3 = mt.columns(3)
with col1:
    mt.metric("Revenue",  "$1.28 M", "+8%")
with col2:
    mt.metric("Sessions", "42,190",  "+5%")
with col3:
    mt.metric("Bounce",   "34.1%",   "-2%")

# Weighted layout — left panel twice as wide as right
left, right = mt.columns([2, 1])
with left:
    mt.subheader("Main chart")
    mt.line_chart([10, 25, 18, 42, 37, 60])
with right:
    mt.subheader("Filters")
    mt.slider("Min value", min_value=0, max_value=100, value=10)
    mt.date_input("Since", value="2024-01-01")
```

#### `mt.tabs` — tabbed content panels

```python
overview_tab, settings_tab, logs_tab = mt.tabs(["Overview", "Settings", "Logs"])

with overview_tab:
    mt.bar_chart({"EMEA": 42, "APAC": 38, "AMER": 61})

with settings_tab:
    mt.text_input("API base URL", value="https://api.example.com")
    mt.number_input("Timeout (s)", min_value=5, max_value=120, value=30)
    if mt.button("Save settings"):
        mt.success("Settings saved.")

with logs_tab:
    mt.code("[2024-06-01 12:04:31] INFO  Pipeline started\n"
            "[2024-06-01 12:04:45] INFO  1,204 records processed\n"
            "[2024-06-01 12:04:46] INFO  Pipeline completed in 4.2 s")
```

#### `mt.expander` — collapsible section

```python
with mt.expander("Advanced options"):
    mt.checkbox("Enable caching",   value=True)
    mt.checkbox("Dry run",          value=False)
    mt.number_input("Batch size",   min_value=1, max_value=1024, value=32)
    mt.number_input("Max retries",  min_value=0, max_value=10,   value=3)

with mt.expander("Raw JSON payload"):
    mt.json({"model": "gpt-4o", "temperature": 0.7, "max_tokens": 1024})
```

#### `mt.container` — generic wrapper

```python
# Vertical container (default)
with mt.container():
    mt.write("These widgets are logically grouped.")
    mt.checkbox("Option A")
    mt.checkbox("Option B")

# Horizontal container — renders children side by side
with mt.container(horizontal=True):
    mt.badge("v2.1.0")
    mt.badge("Stable")
    mt.badge("MIT")
```

#### Widget Composition — `CardWidget` with a child widget

The `CardWidget` accepts another widget instance as its `child`.  The parent
calls `child.build(context)` recursively during its own `build()` call.

```python
from mxlit.components.base import ButtonWidget
from mxlit.components.composite import CardWidget

# Direct composition: pass a Widget instance as child
save_card = CardWidget(
    title="Save changes",
    child=ButtonWidget("Save", key="save_btn", classes="btn btn-success"),
)
save_card.mount()

# Equivalent via public API wrapper
mt.card(
    title="Save changes",
    child=ButtonWidget("Save", key="save_btn", classes="btn btn-success"),
)
```


---

### 7.8 HTML Attributes & HTMX Integration

The keyword-only parameters `id`, `classes`, `styles`, and `html_attributes`
are available on **every** `mt.*` call.  They are spread into the rendered HTML
element by the `base_attrs` Jinja2 macro (see Section 6.1).

#### Styling a button with custom classes and inline styles

```python
if mt.button(
    "Export PDF",
    id="export-btn",
    classes="btn btn-outline-primary btn-lg",
    styles={"letter-spacing": "0.05em", "min-width": "140px"},
):
    mt.success("PDF generated.")
```

#### Attaching a client-side event handler

```python
# Show a browser confirm dialog before an HTMX-triggered delete
if mt.button(
    "Delete record",
    classes="btn btn-danger",
    html_attributes={
        "onclick": "return confirm('Are you sure you want to delete this record?')",
    },
):
    mt.error("Record deleted.")
```

#### HTMX directives — partial page updates without writing JavaScript

```python
# This button sends a POST to /api/refresh and swaps #data-panel's innerHTML
# with the response — all without a full page reload.
mt.button(
    "Refresh panel",
    html_attributes={
        "hx-post":    "/api/refresh",
        "hx-target":  "#data-panel",
        "hx-swap":    "innerHTML",
        "hx-trigger": "click",
    },
)

# Container whose content is loaded lazily on first view
with mt.container(
    id="data-panel",
    html_attributes={
        "hx-get":     "/api/panel-content",
        "hx-trigger": "load",
        "hx-swap":    "outerHTML",
    },
):
    mt.write("Loading…")
```

#### ARIA attributes for accessibility

```python
mt.text_input(
    "Search products",
    id="product-search",
    html_attributes={
        "aria-label":       "Search products",
        "aria-autocomplete": "list",
        "aria-controls":    "search-results",
        "autocomplete":     "off",
    },
)
```

#### Data attributes for JavaScript interoperability

```python
mt.button(
    "Load more",
    id="load-more-btn",
    html_attributes={
        "data-page":     "2",
        "data-per-page": "25",
        "data-endpoint": "/api/items",
    },
)
```

---

### 7.9 Common `session_state` Patterns

`mt.session_state` is a dict-like object that persists across script re-runs
within the same browser session.

#### Pattern 1 — Initialise-once defaults

```python
if "settings" not in mt.session_state:
    mt.session_state["settings"] = {
        "theme":    "Light",
        "language": "English",
        "per_page": 25,
    }
```

#### Pattern 2 — Counter / accumulator

```python
if "clicks" not in mt.session_state:
    mt.session_state["clicks"] = 0

if mt.button("Increment"):
    mt.session_state["clicks"] += 1

mt.metric("Total clicks", mt.session_state["clicks"])
```

#### Pattern 3 — Multi-step wizard

```python
STEPS = ["Configure", "Preview", "Submit"]

if "wizard_step" not in mt.session_state:
    mt.session_state["wizard_step"] = 0

step = mt.session_state["wizard_step"]
mt.subheader(f"Step {step + 1} of {len(STEPS)}: {STEPS[step]}")

if step == 0:
    mt.session_state["name"]  = mt.text_input("Project name")
    mt.session_state["owner"] = mt.text_input("Owner email")
    if mt.button("Next →"):
        mt.session_state["wizard_step"] = 1

elif step == 1:
    mt.write(f"**Name:** {mt.session_state.get('name', '—')}")
    mt.write(f"**Owner:** {mt.session_state.get('owner', '—')}")
    col_back, col_submit = mt.columns([1, 1])
    with col_back:
        if mt.button("← Back"):
            mt.session_state["wizard_step"] = 0
    with col_submit:
        if mt.button("Submit"):
            mt.session_state["wizard_step"] = 2

elif step == 2:
    mt.success(f"Project **{mt.session_state.get('name')}** created!")
    if mt.button("Start over"):
        mt.session_state["wizard_step"] = 0
```

#### Pattern 4 — Cached computation

```python
import hashlib

query = mt.text_input("SQL query")

if mt.button("Run query") and query:
    cache_key = "result_" + hashlib.md5(query.encode()).hexdigest()
    if cache_key not in mt.session_state:
        # Expensive computation runs only once per unique query
        mt.session_state[cache_key] = execute_query(query)
    mt.dataframe(mt.session_state[cache_key])
```

---

### 7.10 Full Real-World App Example

The following is a complete, self-contained mxlit application demonstrating
sidebar settings, tabbed layout, charts, a data table, input-driven filtering,
and status feedback — all wired through `session_state`.

```python
import mxlit as mt
import pandas as pd
import random, datetime

# ── Data ──────────────────────────────────────────────────────────────────────
random.seed(0)
REGIONS  = ["EMEA", "APAC", "AMER", "LATAM"]
PRODUCTS = ["Widget Pro", "Widget Lite", "Widget Enterprise"]
N        = 200

raw = pd.DataFrame({
    "date":    [
        (datetime.date(2024, 1, 1) + datetime.timedelta(days=random.randint(0, 180))).isoformat()
        for _ in range(N)
    ],
    "region":  [random.choice(REGIONS)  for _ in range(N)],
    "product": [random.choice(PRODUCTS) for _ in range(N)],
    "revenue": [round(random.uniform(500, 8000), 2) for _ in range(N)],
    "units":   [random.randint(1, 50) for _ in range(N)],
})

# ── Sidebar ───────────────────────────────────────────────────────────────────
with mt.sidebar:
    mt.header("🔍 Filters")
    region  = mt.selectbox("Region",  options=["All"] + REGIONS)
    product = mt.selectbox("Product", options=["All"] + PRODUCTS)
    min_rev = mt.slider("Min revenue ($)", min_value=0, max_value=8000, value=0)
    mt.write("---")
    mt.logo("https://www.python.org/static/community_logos/python-logo-master-v3-TM.png")

# ── Apply filters ─────────────────────────────────────────────────────────────
df = raw.copy()
if region  != "All":  df = df[df["region"]  == region]
if product != "All":  df = df[df["product"] == product]
df = df[df["revenue"] >= min_rev]

# ── Header KPIs ───────────────────────────────────────────────────────────────
mt.title("📊 Sales Dashboard")

if df.empty:
    mt.warning("No records match the current filters.")
else:
    k1, k2, k3, k4 = mt.columns(4)
    with k1:
        mt.metric("Total revenue",  f"${df['revenue'].sum():,.0f}")
    with k2:
        mt.metric("Total units",    f"{df['units'].sum():,}")
    with k3:
        mt.metric("Avg deal size",  f"${df['revenue'].mean():,.0f}")
    with k4:
        mt.metric("Records",        str(len(df)))

    # ── Tabs ──────────────────────────────────────────────────────────────────
    tab_charts, tab_table, tab_export = mt.tabs(["Charts", "Data table", "Export"])

    with tab_charts:
        rev_by_region  = df.groupby("region")["revenue"].sum().to_dict()
        rev_by_product = df.groupby("product")["revenue"].sum().to_dict()

        left, right = mt.columns(2)
        with left:
            mt.subheader("Revenue by region")
            mt.bar_chart(rev_by_region)
        with right:
            mt.subheader("Revenue by product")
            mt.bar_chart(rev_by_product)

        mt.subheader("Daily revenue trend")
        daily = df.groupby("date")["revenue"].sum().sort_index().to_dict()
        mt.area_chart(daily)

    with tab_table:
        mt.subheader(f"Showing {len(df)} records")
        show_raw = mt.checkbox("Show all columns", value=False)
        cols_to_show = list(df.columns) if show_raw else ["date", "region", "product", "revenue"]
        mt.dataframe(df[cols_to_show].sort_values("date", ascending=False))

    with tab_export:
        mt.subheader("Export filtered data")

        with mt.expander("Preview first 5 rows"):
            mt.json(df.head(5).to_dict(orient="records"))

        if mt.button(
            "⬇ Download CSV",
            classes="btn btn-primary",
            styles={"min-width": "160px"},
            html_attributes={"onclick": "this.innerText='Preparing…'"},
        ):
            mt.session_state["export_ready"] = df.to_csv(index=False)
            mt.success(f"CSV ready — {len(df)} rows, {len(df.columns)} columns.")

        if mt.session_state.get("export_ready"):
            mt.code(mt.session_state["export_ready"][:500] + "\n… (truncated)")
```


---

## 8. OAT UI Integration — Semantic Template Generation

### 8.1 What is OAT UI?

[OAT UI](https://oat.ink) (`github.com/knadh/oat`) is an ultra-lightweight
(~8 KB CSS + JS, minified and gzipped), zero-dependency, semantic HTML UI
component library. Its core philosophy is that **standard HTML elements and
ARIA attributes are styled contextually without class pollution**:

| HTML element / attribute | OAT renders it as |
|---|---|
| `<button>` | default button |
| `<button data-variant="danger">` | red destructive button |
| `<article class="card">` | card with header / footer slots |
| `<details>` / `<summary>` | accordion (collapsible section) |
| `<div role="alert" data-variant="success">` | green success banner |
| `<div role="alert" data-variant="warning">` | amber warning banner |
| `<label data-field>` + `<input>` | labelled form field with hint support |
| `<input type="checkbox" role="switch">` | toggle switch |
| `<ot-tabs>` WebComponent | accessible tab interface |
| `<span class="badge" data-variant="success">` | coloured badge chip |
| `<div aria-busy="true">` | spinner overlay |
| `<table>` inside `.table` container | responsive, styled data table |

This semantic approach aligns naturally with the mxlit `Widget` model:
because every widget already produces a **typed component dict** with
well-defined keys, each dict maps to a single canonical OAT HTML structure
with no ambiguity.

### 8.2 Integration Architecture

#### Current (static template) flow

```
Python script
  └─ mt.button("Save")
       └─ ButtonWidget("Save").mount()
            └─ ButtonState.build(ctx) → {"type": "button", "label": "Save", ...}
                 └─ AppContext.add_component(dict)
                      └─ server passes components list to Jinja2
                           └─ components.html: {% elif comp.type == "button" %} → HTML
```

The `components.html` file is the single point of truth for *all* component
HTML. Adding widget type "X" requires a manual `{% elif comp.type == "X" %}`
block. Styling is ad-hoc; visual consistency depends entirely on discipline.

#### Proposed (OAT UI template generation) flow

```
Python script
  └─ mt.button("Save")
       └─ ButtonWidget("Save").mount()
            └─ ButtonState.build(ctx) → {"type": "button", "label": "Save", ...}
                 └─ AppContext.add_component(dict)
                      └─ server passes components list to Jinja2
                           └─ TemplateRegistry-generated template → OAT HTML
```

The key change is at the **bottom** of the pipeline. Instead of one monolithic
hand-maintained `{% elif %}` chain, the server renders against a template
assembled by `TemplateRegistry` from per-widget Jinja2 fragments. Each
fragment is a `@classmethod` on the widget's Python class — co-located with
the widget logic — and emits OAT-compatible semantic HTML.

#### Two-layer separation of concerns

| Layer | Responsibility | Changed by |
|---|---|---|
| **Python layer** (`build()`) | Produces a typed component dict with all data needed for rendering. No HTML knowledge. | Widget author |
| **Template layer** (`template_fragment()`) | Maps the component dict to OAT HTML using Jinja2. No Python logic. | Widget author (same class) |

The `AppContext`, `session_state`, and `server.py` layers are **untouched**.
The Jinja2 engine remains the renderer. Only the *content* of what Jinja2
renders changes: from ad-hoc HTML to OAT semantic HTML.



### 8.3 Template Fragment Contract

#### The `template_fragment()` classmethod

Every concrete `Widget` subclass adds one new classmethod:

```python
@classmethod
def template_fragment(cls) -> str:
    """
    Return the Jinja2 template string for rendering this widget's component
    dict as OAT-compatible semantic HTML.

    The template receives one variable:
        comp — the dict produced by build(context)

    Available macros (imported from the shared macro file):
        base_attrs(comp) — renders id, class, style, and html_attributes
                           onto the root element of the OAT HTML fragment.
        render_component(comp) — recursively renders a child component dict.
        render_children(children) — renders a list of child component dicts.

    Contract:
        1. The root HTML element MUST call {{ base_attrs(comp) }} so that
           HTMX directives and custom CSS classes propagate correctly.
        2. The fragment MUST NOT include a wrapping <div> not part of the
           OAT component — all OAT styling is on the semantic root element.
        3. data-variant values used here MUST be listed in this docstring.
    """
    raise NotImplementedError(
        f"{cls.__name__} must implement template_fragment()"
    )
```

#### Auto-registration with `@register_widget`

A class decorator wires `template_fragment()` into the `TemplateRegistry`
at class-definition time. No startup initialisation code is required.

```python
def register_widget(cls):
    """
    Class decorator that registers a Widget subclass with the TemplateRegistry.

    Usage:
        @register_widget
        class ButtonWidget(StatefulWidget):
            _component_type = "button"
            ...
    """
    if hasattr(cls, "_component_type") and cls._component_type:
        TemplateRegistry.register(cls._component_type, cls.template_fragment())
    return cls
```

Alternatively, `Widget.__init_subclass__` can perform the same registration
automatically for every subclass that defines `_component_type`, without
requiring the explicit decorator:

```python
class Widget(ABC):
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        component_type = getattr(cls, "_component_type", "")
        if component_type and "template_fragment" in cls.__dict__:
            # Only register if this subclass defines its own fragment.
            TemplateRegistry.register(component_type, cls.template_fragment())
```

The `"template_fragment" in cls.__dict__` guard prevents abstract
intermediate classes (e.g., `StatefulWidget`) from attempting to register.

#### `TemplateRegistry`

```python
class TemplateRegistry:
    """
    Singleton registry: component_type → Jinja2 fragment string.
    Assembled into a master template on demand.
    """

    _registry: dict[str, str] = {}

    # Preamble shared by every assembled template — imports macros.
    _PREAMBLE = (
        "{%- from 'macros.html' import base_attrs, render_component,"
        " render_children -%}\n"
    )

    @classmethod
    def register(cls, component_type: str, fragment: str) -> None:
        """Register or replace a widget's Jinja2 template fragment."""
        cls._registry[component_type] = fragment

    @classmethod
    def build_master_template(cls) -> str:
        """
        Assemble all registered fragments into a single Jinja2 template.

        The resulting template is equivalent to the current components.html
        but is generated entirely from per-widget Python definitions.

        The template wraps the dispatch inside a top-level loop:

            {% for comp in components %}
              {% if comp.type == "button" %}…
              {% elif comp.type == "title" %}…
              …
              {% else %}<!-- unknown: {{ comp.type }} -->{% endif %}
            {% endfor %}
        """
        if not cls._registry:
            return ""
        types = list(cls._registry.items())
        branches = []
        for i, (ctype, fragment) in enumerate(types):
            kw = "if" if i == 0 else "elif"
            branches.append(
                f"{{% {kw} comp.type == '{ctype}' %}}\n{fragment.strip()}"
            )
        body = "\n".join(branches) + "\n{% else %}<!-- unknown: {{ comp.type }} -->{% endif %}"
        loop = (
            "{% for comp in components %}\n"
            + body
            + "\n{% endfor %}"
        )
        return cls._PREAMBLE + loop

    @classmethod
    def write_template(cls, path: str) -> None:
        """
        Write the assembled master template to disk.

        Call this at application startup (or during development hot-reload)
        to materialise the generated template so Jinja2's FileSystemLoader
        can find it at the expected path.
        """
        content = cls.build_master_template()
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
```



### 8.4 Widget → OAT UI HTML Mapping

The table below defines the canonical OAT HTML structure for every mxlit
widget type. Each row maps directly to the root element of `template_fragment()`.

| `_component_type` | Widget class | OAT root element | Key OAT attributes |
|---|---|---|---|
| `title` | `TitleWidget` | `<h1>` | — |
| `header` | `HeaderWidget` | `<h2>` | — |
| `subheader` | `SubheaderWidget` | `<h3>` | — |
| `write` | `WriteWidget` | `<p>` | — |
| `text` | `TextWidget` | `<code>` inside `<pre>` | — |
| `markdown` | `MarkdownWidget` | `<div>` (rendered Markdown HTML inside) | — |
| `code` | `CodeWidget` | `<pre><code>` | — |
| `html` | `HtmlWidget` | raw HTML passthrough | — |
| `latex` | `LatexWidget` | `<div class="latex">` | — |
| `badge` | `BadgeWidget` | `<span class="badge">` | `data-variant` |
| `ner_text` | `NerTextWidget` | `<p>` with inline `<mark>` spans | — |
| `button` | `ButtonWidget` | `<button>` | `data-variant` (`primary`, `danger`, `secondary`, `outline`, `ghost`) |
| `text_input` | `TextInputWidget` | `<label data-field>` + `<input type="text">` | `aria-describedby` for hints |
| `checkbox` | `CheckboxWidget` | `<label data-field>` + `<input type="checkbox">` | — |
| `slider` | `SliderWidget` | `<label data-field>` + `<input type="range">` | `min`, `max`, `value` |
| `number_input` | `NumberInputWidget` | `<label data-field>` + `<input type="number">` | `min`, `max`, `step` |
| `text_area` | `TextAreaWidget` | `<label data-field>` + `<textarea>` | — |
| `radio` | `RadioWidget` | `<fieldset class="hstack">` + `<legend>` + `<label><input type="radio">` per option | — |
| `selectbox` | `SelectboxWidget` | `<div data-field>` + `<label>` + `<select>` | — |
| `toggle` | `ToggleWidget` | `<label>` + `<input type="checkbox" role="switch">` | — |
| `color_picker` | `ColorPickerWidget` | `<label data-field>` + `<input type="color">` | — |
| `date_input` | `DateInputWidget` | `<label data-field>` + `<input type="date">` | — |
| `dataframe` | `DataFrameWidget` | `<div class="table">` + `<table>` | — |
| `table` | `TableWidget` | `<div class="table">` + `<table>` | — |
| `json` | `JsonWidget` | `<pre><code>` | — |
| `metric` | `MetricWidget` | `<figure>` + `<figcaption>` + `<data>` | — |
| `image` | `ImageWidget` | `<figure>` + `<img>` | `width` attr |
| `audio` | `AudioWidget` | `<audio controls>` | — |
| `video` | `VideoWidget` | `<video controls>` | — |
| `logo` | `LogoWidget` | `<figure data-variant="avatar">` + `<img>` | — |
| `error` | `StatusWidget` | `<div role="alert" data-variant="error">` | — |
| `warning` | `StatusWidget` | `<div role="alert" data-variant="warning">` | — |
| `info` | `StatusWidget` | `<div role="alert">` (default) | — |
| `success` | `StatusWidget` | `<div role="alert" data-variant="success">` | — |
| `chart` | `ChartWidget` | `<figure>` + `<canvas>` (Chart.js) | — |
| `card` | `CardWidget` | `<article class="card">` | optional `<header>` |
| `sidebar` | `SidebarWidget` | `<aside data-sidebar>` | — |
| `column` | `ColumnWidget` | `<div class="col-{n}">` (12-col grid) | `weight` → `col-*` class |
| `tab` | `TabWidget` | `<button role="tab">` + `<div role="tabpanel">` inside `<ot-tabs>` | — |
| `expander` | `ExpanderWidget` | `<details>` + `<summary>` | — |
| `container` | `ContainerWidget` | `<div class="vstack">` or `<div class="hstack">` | `horizontal` prop |

### 8.5 Concrete `template_fragment()` Examples

The following are reference implementations illustrating the OAT HTML conventions and the `base_attrs` contract.

#### `ButtonWidget`

```python
@register_widget
class ButtonWidget(StatefulWidget):
    _component_type = "button"

    @classmethod
    def template_fragment(cls) -> str:
        """
        OAT root: <button>
        data-variant values: primary (default), secondary, danger, outline, ghost.
        Pass via html_attributes={"data-variant": "danger"}.
        """
        return """\
<button name="{{ comp.key | e }}" {{ base_attrs(comp) }}>
  {{ comp.label | e }}
</button>"""
```

#### `StatusWidget` (parametrised — one class, four `_component_type` registrations)

```python
_STATUS_VARIANTS = {
    "error":   "error",
    "warning": "warning",
    "success": "success",
    "info":    "",          # OAT default alert has no extra variant
}

class StatusWidget(StatelessWidget):

    @classmethod
    def template_fragment(cls) -> str:
        """
        OAT root: <div role="alert">
        data-variant values: error, warning, success, (empty = info/default).
        """
        return """\
<div role="alert"{% if comp.status_type and comp.status_type != "info" %} \
data-variant="{{ comp.status_type | e }}"{% endif %} {{ base_attrs(comp) }}>
  {{ comp.message | e }}
</div>"""

# Register each status variant individually.
for _status_type in _STATUS_VARIANTS:
    TemplateRegistry.register(_status_type, StatusWidget.template_fragment())
```

#### `ExpanderWidget`

```python
@register_widget
class ExpanderWidget(CompositeWidget):
    _component_type = "expander"

    @classmethod
    def template_fragment(cls) -> str:
        """OAT root: <details> / <summary> — OAT accordion pattern."""
        return """\
<details {{ base_attrs(comp) }}>
  <summary>{{ comp.label | e }}{% if comp.icon %} {{ comp.icon | e }}{% endif %}</summary>
  {{ render_children(comp.children) }}
</details>"""
```

#### `TabWidget` (inside `<ot-tabs>` WebComponent — assembled by `TabGroupWidget`)

```python
# TabWidget generates the button + panel pair consumed by the ot-tabs loop.
# The containing ot-tabs element is emitted by a TabGroupWidget wrapper
# (or the columns/tabs factory) that holds a list[TabWidget].

@register_widget
class TabWidget(CompositeWidget):
    _component_type = "tab"

    @classmethod
    def template_fragment(cls) -> str:
        """OAT root: <ot-tabs> WebComponent wrapping role=tablist + role=tabpanel pairs."""
        return """\
<ot-tabs {{ base_attrs(comp) }}>
  <div role="tablist">
    {%- for tab in comp.children %}
    <button role="tab">{{ tab.label | e }}</button>
    {%- endfor %}
  </div>
  {%- for tab in comp.children %}
  <div role="tabpanel">{{ render_children(tab.children) }}</div>
  {%- endfor %}
</ot-tabs>"""
```

#### `CardWidget`

```python
@register_widget
class CardWidget(StatelessWidget):
    _component_type = "card"

    @classmethod
    def template_fragment(cls) -> str:
        """OAT root: <article class="card"> with optional <header> and recursive child."""
        return """\
<article class="card" {{ base_attrs(comp) }}>
  {%- if comp.title %}
  <header><h3>{{ comp.title | e }}</h3></header>
  {%- endif %}
  {{ render_component(comp.child) }}
</article>"""
```

#### `TextInputWidget`

```python
@register_widget
class TextInputWidget(StatefulWidget):
    _component_type = "text_input"

    @classmethod
    def template_fragment(cls) -> str:
        """OAT root: <label data-field> wrapping <input type="text">."""
        return """\
<label data-field {{ base_attrs(comp) }}>
  {{ comp.label | e }}
  <input type="text" name="{{ comp.key | e }}" value="{{ comp.value | e }}"
         placeholder="{{ comp.placeholder | default('', true) | e }}" />
</label>"""
```



---

### 8.6 OAT UI and HTMX Integration

OAT UI and HTMX are architecturally complementary:

- **OAT UI** governs *structure and style* — it determines which semantic HTML
  elements and `data-variant` attributes are emitted for each widget type.
- **HTMX** governs *behaviour* — it attaches to those elements via `hx-*`
  attributes and performs partial page updates without page reloads.
- **`html_attributes`** is the bridge — any caller can inject HTMX directives
  onto any OAT element without touching Python widget logic or Jinja2 templates.

Because `base_attrs(comp)` renders `html_attributes` verbatim on the root OAT
element (never on a wrapper), HTMX listeners always attach to the element OAT
styles — there is no mismatch between the styled node and the interactive node.

#### Pattern 1 — Live search with HTMX + OAT text input

```python
# Python (mxlit script)
mt.text_input(
    "Search products",
    id="product-search",
    html_attributes={
        "hx-get":     "/api/search",
        "hx-trigger": "keyup changed delay:300ms",
        "hx-target":  "#search-results",
        "hx-swap":    "innerHTML",
    },
)

# OAT HTML emitted by TextInputWidget.template_fragment():
# <label data-field id="product-search">
#   Search products
#   <input type="text" name="..." hx-get="/api/search"
#          hx-trigger="keyup changed delay:300ms"
#          hx-target="#search-results" hx-swap="innerHTML" />
# </label>
```

The `/api/search` endpoint returns an OAT HTML snippet (e.g., a `<div class="table">`) that HTMX swaps into `#search-results` without a full page reload.

#### Pattern 2 — OAT loading spinner as HTMX indicator

OAT's `aria-busy="true"` attribute triggers a built-in spinner. HTMX's
`hx-indicator` points to the element that should show the spinner while a
request is in flight:

```python
# The results container shows OAT's spinner while the request runs.
with mt.container(
    id="search-results",
    html_attributes={"aria-busy": "false"},   # OAT hides spinner when false
):
    mt.write("Enter a search term above.")

mt.text_input(
    "Search",
    html_attributes={
        "hx-get":      "/api/search",
        "hx-trigger":  "keyup changed delay:300ms",
        "hx-target":   "#search-results",
        "hx-swap":     "innerHTML",
        "hx-indicator": "#search-results",    # HTMX sets aria-busy=true during fetch
    },
)

# HTMX automatically toggles aria-busy on #search-results,
# which OAT reads to show/hide the spinner — zero custom JS.
```

#### Pattern 3 — OAT danger button with HTMX confirm + delete

```python
mt.button(
    "Delete record",
    id="delete-btn",
    html_attributes={
        "data-variant":  "danger",
        "hx-delete":     f"/api/records/{record_id}",
        "hx-target":     "#record-panel",
        "hx-swap":       "outerHTML",
        "hx-confirm":    "Are you sure you want to permanently delete this record?",
    },
)

# OAT HTML emitted:
# <button name="..." data-variant="danger" id="delete-btn"
#         hx-delete="/api/records/42" hx-target="#record-panel"
#         hx-swap="outerHTML"
#         hx-confirm="Are you sure…">
#   Delete record
# </button>
```

OAT styles the button red (danger variant); HTMX shows the native browser
confirm dialog before sending the `DELETE` request; the server returns an
updated OAT HTML fragment that replaces `#record-panel` in the DOM.

#### Pattern 4 — Lazy-loaded OAT card with HTMX

```python
mt.card(
    title="Analytics summary",
    child=WriteWidget("Loading…"),
    id="analytics-card",
    html_attributes={
        "hx-get":     "/api/analytics-summary",
        "hx-trigger": "load",          # fires once when the card enters the DOM
        "hx-swap":    "innerHTML",
        "hx-target":  "#analytics-card",
    },
)

# OAT HTML:
# <article class="card" id="analytics-card"
#          hx-get="/api/analytics-summary" hx-trigger="load"
#          hx-swap="innerHTML" hx-target="#analytics-card">
#   <header><h3>Analytics summary</h3></header>
#   <p>Loading…</p>
# </article>
```

The server endpoint returns an OAT HTML fragment (a `<div>` with metric
figures, a `<div class="table">` for the breakdown, etc.) that HTMX swaps
into the card's innerHTML on first render — no JavaScript required.

#### `html_attributes` propagation guarantee

The full propagation chain for any HTMX directive is:

```
mt.button("Save", html_attributes={"hx-post": "/save"})
  → ButtonWidget._html_attributes = {"hx-post": "/save"}
    → ButtonWidget._base_attrs() returns {"html_attributes": {"hx-post": "/save"}, ...}
      → ButtonState.build() spreads _base_attrs() into the component dict
        → TemplateRegistry fragment: {{ base_attrs(comp) }} on <button>
          → macros.html base_attrs macro: hx-post="{{ val | e }}"
            → rendered HTML: <button ... hx-post="/save">
```

At no point does any intermediate layer inspect or transform the `hx-*` keys.
The value passes verbatim from Python dict to rendered HTML attribute — the
only transformation applied is Jinja2's HTML-escaping of the *value* string
(the attribute name itself is also escaped but `hx-post` contains no special
HTML characters, so it is rendered unchanged).

#### OAT WebComponent compatibility with HTMX

OAT UI's `<ot-tabs>` and `<ot-dropdown>` are native Web Components. HTMX can
target elements *inside* them via standard CSS selectors; the WebComponent
boundary does not block HTMX attribute scanning. The recommended pattern for
HTMX-driven tab content updates is to place `hx-*` attributes on the
individual `role="tabpanel"` divs (not on `<ot-tabs>` itself), so each panel
loads its content independently:

```jinja2
{# TabWidget.template_fragment() — HTMX-aware variant #}
<ot-tabs {{ base_attrs(comp) }}>
  <div role="tablist">
    {%- for tab in comp.children %}
    <button role="tab">{{ tab.label | e }}</button>
    {%- endfor %}
  </div>
  {%- for tab in comp.children %}
  <div role="tabpanel"
       {%- if tab.hx_endpoint %}
       hx-get="{{ tab.hx_endpoint | e }}"
       hx-trigger="show"
       hx-swap="innerHTML"
       {%- endif %}>
    {{ render_children(tab.children) }}
  </div>
  {%- endfor %}
</ot-tabs>
```

The `hx_endpoint` field would be an optional key in the `TabWidget` component
dict, populated when the caller passes it through `html_attributes`.

