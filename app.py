from mxlit.components.text import title, text
from mxlit.components.widgets import button, text_input
from mxlit.components.layout import container, column, expander

title("🔥 CompositeWidget Demo")

name = text_input("Enter Name", "name")

with container():
    text("Inside Container")

    if button("Click Me", "btn1"):
        text("Button Clicked!")

    with column():
        text("Column 1")
        text("Column 2")

with expander("More Info"):
    text("Hidden content here")