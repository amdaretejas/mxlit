from .base import CompositeWidget


# -----------------------
# CONTAINER
# -----------------------
class ContainerWidget(CompositeWidget):

    def __init__(self):
        super().__init__("container")


def container():
    return ContainerWidget()


# -----------------------
# COLUMN (like Flutter Row/Column)
# -----------------------
class ColumnWidget(CompositeWidget):

    def __init__(self):
        super().__init__("column")


def column():
    return ColumnWidget()


# -----------------------
# EXPANDER
# -----------------------
class ExpanderWidget(CompositeWidget):

    def __init__(self, label):
        super().__init__("expander", label=label)


def expander(label):
    return ExpanderWidget(label)