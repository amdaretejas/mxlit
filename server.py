from flask import Flask, render_template, request
from mxlit.context import AppContext, set_context
from mxlit.components.base import session_state


app = Flask(__name__)


@app.route("/", methods=["GET", "POST"])
def index():
    ctx = AppContext()
    set_context(ctx)

    # handle state
    if request.method == "POST":
        for k, v in request.form.items():
            session_state[k] = v

    import os

    app_file = os.environ.get("MXLIT_APP", "app.py")

    import importlib.util

    spec = importlib.util.spec_from_file_location("user_app", app_file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return render_template("base.html", components=ctx.components)


if __name__ == "__main__":
    app.run(debug=True)