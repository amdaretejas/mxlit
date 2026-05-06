from .base import StatelessWidget


# -----------------------
# TITLE
# -----------------------
class TitleWidget(StatelessWidget):
    def __init__(self, text):
        super().__init__()
        self.text = text

    def build(self, ctx):
        return {
            "type": "title",
            "text": self.text
        }


def title(text):
    TitleWidget(text).mount()


# -----------------------
# TEXT
# -----------------------
class TextWidget(StatelessWidget):
    def __init__(self, text):
        super().__init__()
        self.text = text

    def build(self, ctx):
        return {
            "type": "text",
            "text": self.text
        }


def text(t):
    TextWidget(t).mount()


# -----------------------
# SUCCESS MESSAGE
# -----------------------
class SuccessWidget(StatelessWidget):
    def __init__(self, msg):
        super().__init__()
        self.msg = msg

    def build(self, ctx):
        return {
            "type": "success",
            "msg": self.msg
        }


def success(msg):
    SuccessWidget(msg).mount()