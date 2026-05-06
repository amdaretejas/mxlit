from .base import StatefulWidget, State
from mxlit.context import get_context


# =========================
# BUTTON STATE
# =========================
class ButtonState(State):

    def initState(self):
        self.clicked = self.get_state("false") == "true"

        # reset after click
        if self.widget._key:
            self.set_state("false")

    def build(self, context):
        return {
            "type": "button",
            "label": self.widget._label,
            "key": self.widget._key
        }


# =========================
# BUTTON WIDGET
# =========================
class ButtonWidget(StatefulWidget):

    def __init__(self, label, key=None):
        super().__init__(label, key)

    def createState(self):
        return ButtonState()

    def mount(self):
        ctx = get_context()
        if ctx:
            ctx.add_component(self.build(ctx))
            return self._state.clicked
        return False


def button(label, key=None):
    return ButtonWidget(label, key).mount()


# =========================
# TEXT INPUT STATE
# =========================
class TextInputState(State):

    def initState(self):
        self.value = self.get_state("")

    def build(self, context):
        return {
            "type": "input",
            "label": self.widget._label,
            "key": self.widget._key,
            "value": self.value
        }


# =========================
# TEXT INPUT WIDGET
# =========================
class TextInputWidget(StatefulWidget):

    def __init__(self, label, key=None):
        super().__init__(label, key)

    def createState(self):
        return TextInputState()

    def mount(self):
        ctx = get_context()
        if ctx:
            ctx.add_component(self.build(ctx))
            return self._state.value
        return ""


def text_input(label, key=None):
    return TextInputWidget(label, key).mount()