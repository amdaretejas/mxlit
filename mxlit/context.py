from contextvars import ContextVar

_current_context = ContextVar("current_context", default=None)


class AppContext:
    def __init__(self):
        self.components = []
        self.current_target = self.components

    def add_component(self, comp):
        self.current_target.append(comp)


def get_context():
    return _current_context.get()


def set_context(ctx):
    _current_context.set(ctx)