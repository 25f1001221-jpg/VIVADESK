import os
import secrets

from flask import Flask, abort, render_template, request, session
from markupsafe import Markup

import db
import helpers as h


def _secret(app):
    env = os.environ.get("VIVADESK_SECRET")
    if env:
        return env
    path = os.path.join(app.instance_path, "secret.key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().strip()


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


def create_app(test_config=None):
    app = Flask(__name__)
    os.makedirs(app.instance_path, exist_ok=True)
    app.config["DATABASE"] = os.path.join(app.instance_path, "vivadesk.db")
    app.config["SECRET_KEY"] = _secret(app)
    if test_config:
        app.config.update(test_config)
    db.init_app(app)

    from routes import admin, api, auth, examiner, student
    for mod in (auth, admin, examiner, student, api):
        app.register_blueprint(mod.bp)

    @app.before_request
    def csrf_guard():
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token")
            if not sent or sent != session.get("csrf"):
                abort(400, "Your form expired - please go back and try again.")

    @app.context_processor
    def inject():
        return dict(
            me=h.current_user(),
            today=h.today(),
            kinds=h.KINDS,
            stages=h.STAGES,
            stage_label=h.STAGE_LABEL,
            slot_state=h.slot_state,
            csrf_field=lambda: Markup('<input type="hidden" name="_csrf" value="%s">' % csrf_token()),
        )

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    def oops(e):
        return render_template("error.html", e=e), e.code

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
