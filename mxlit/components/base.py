from abc import ABC, abstractmethod
from mxlit.context import get_context

# global state (temporary for demo)
session_state = {}


# -------------------------------
# ROOT WIDGET
# -------------------------------
class Widget(ABC):

    @abstractmethod
    def build(self, context):
        pass

    def mount(self):
        ctx = get_context()
        if ctx:
            ctx.add_component(self.build(ctx))


# -------------------------------
# STATE CLASS (Flutter style)
# -------------------------------
class State(ABC):

    def __init__(self):
        self.widget = None

    def initState(self):
        pass

    @abstractmethod
    def build(self, context):
        pass

    def get_state(self, default=None):
        return session_state.get(self.widget._key, default)

    def set_state(self, value):
        session_state[self.widget._key] = value


# -------------------------------
# STATEFUL WIDGET
# -------------------------------
class StatefulWidget(Widget, ABC):

    def __init__(self, label, key=None):
        self._label = label
        self._key = key or label

    @abstractmethod
    def createState(self):
        pass

    def build(self, context):
        state = self.createState()
        state.widget = self
        state.initState()
        self._state = state
        return state.build(context)
    
from mxlit.context import get_context


class CompositeWidget(Widget):

    def __init__(self, widget_type, **props):
        self._type = widget_type
        self._props = props
        self._children = []

        self._parent_target = None
        self._added = False

    # -----------------------
    # BUILD
    # -----------------------
    def build(self, context):
        return {
            "type": self._type,
            "children": self._children,
            **self._props
        }

    # -----------------------
    # MOUNT
    # -----------------------
    def mount(self):
        ctx = get_context()
        if ctx:
            ctx.add_component(self.build(ctx))

    # -----------------------
    # CONTEXT MANAGER
    # -----------------------
    def __enter__(self):
        ctx = get_context()

        if ctx:
            # save parent
            self._parent_target = ctx.current_target

            # redirect children collection
            ctx.current_target = self._children

        return self

    def __exit__(self, *args):
        ctx = get_context()

        if ctx:
            # restore parent
            ctx.current_target = self._parent_target

            # add container once
            if not self._added:
                ctx.add_component(self.build(ctx))
                self._added = True

class StatelessWidget(Widget):
    """
    Display-only widget (no state)
    """

    def mount(self):
        ctx = get_context()
        if ctx:
            ctx.add_component(self.build(ctx))