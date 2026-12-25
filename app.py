"""Pinoy Videoke 3.0 web app. Vercel serves the `app` object below."""

import json
import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)

from videoke import settings as prefs
from videoke.backend import Backend, BackendError

log = logging.getLogger("videoke")
CODE_FORMAT = re.compile(r"[0-9]{6,12}")
REPORT_TYPES = {
    "bug": "Bug or error",
    "suggestion": "Suggestion",
    "playback": "Playback problem",
    "account": "Access code or account",
    "other": "Other",
}
SETTINGS_COOKIE = "videoke_settings"


def create_app(backend: Backend | None = None, secret_key: str | None = None) -> Flask:
    app = Flask(__name__, static_folder="public/static", static_url_path="/static")
    backend = backend or Backend()
    secret_key = secret_key or os.environ.get("SECRET_KEY", "")
    on_vercel = bool(os.environ.get("VERCEL"))
    ready = backend.configured and len(secret_key) >= 16
    app.config.update(
        SECRET_KEY=secret_key or secrets.token_hex(32),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=on_vercel,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        MAX_CONTENT_LENGTH=64 * 1024,
    )

    def client_ip() -> str:
        # Vercel overwrites these headers, so visitors cannot fake them there.
        if on_vercel:
            forwarded = request.headers.get("x-forwarded-for", "")
            return request.headers.get("x-real-ip") or forwarded.split(",")[0].strip() or "unknown"
        return request.remote_addr or "unknown"

    def device_settings() -> dict:
        try:
            return prefs.clean(json.loads(request.cookies.get(SETTINGS_COOKIE, "{}")))
        except ValueError:
            return prefs.clean({})

    def csrf_token() -> str:
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    @app.context_processor
    def template_values():
        return {"prefs": device_settings(), "csrf_token": csrf_token, "user": g.get("user")}

    @app.before_request
    def guard():
        if request.endpoint == "static":
            return None
        if not ready:
            return render_template("message.html", title="Setup needed",
                                   text="Add the environment variables listed in "
                                        ".env.example, then redeploy."), 503
        if request.method == "POST":
            sent = request.form.get("csrf", "")
            if not secrets.compare_digest(sent.encode(), session.get("csrf", "").encode()) or not sent:
                abort(400)
        return None

    @app.after_request
    def security_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            code_id = session.get("code_id")
            # Checked on every page, so turning a code off signs the device out.
            row = backend.get_code(code_id) if code_id else None
            if not row or expired(row):
                session.clear()
                return redirect(url_for("login"))
            g.user = row["label"]
            return view(*args, **kwargs)

        return wrapped

    @app.route("/", methods=["GET", "POST"])
    def login():
        error, status = None, 200
        if request.method == "POST":
            code = request.form.get("code", "").strip()
            if not CODE_FORMAT.fullmatch(code):
                error, status = "Enter your 6 to 12 digit access code.", 400
            elif not backend.allow("login", client_ip(), 10, 300):
                error, status = "Too many attempts. Try again in 10 minutes.", 429
            else:
                row = backend.find_code(code)
                if row and not expired(row):
                    session.clear()
                    session.permanent = True
                    session["code_id"] = row["id"]
                    return redirect(url_for("home"))
                error, status = "Access denied.", 401
        elif session.get("code_id"):
            return redirect(url_for("home"))
        return render_template("login.html", error=error), status

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/home")
    @login_required
    def home():
        return render_template("home.html")

    @app.route("/report", methods=["GET", "POST"])
    @login_required
    def report():
        values = {"type": "bug", "title": "", "description": ""}
        error, status = None, 200
        if request.method == "POST":
            values = {k: request.form.get(k, "").replace("\r\n", "\n").strip() for k in values}
            if values["type"] not in REPORT_TYPES:
                error, status = "Choose a report type.", 400
            elif not 1 <= len(values["title"]) <= 120:
                error, status = "Title must be 1 to 120 characters.", 400
            elif not 1 <= len(values["description"]) <= 5000:
                error, status = "Description must be 1 to 5000 characters.", 400
            elif not backend.allow("feedback", client_ip(), 5, 60):
                error, status = "Too many reports. Please try again later.", 429
            else:
                if backend.save_report(values["type"], values["title"], values["description"]):
                    flash("Report sent to the developer.", "ok")
                else:
                    flash("Report saved, but the email notification failed.", "warn")
                return redirect(url_for("report"))
        return render_template("report.html", types=REPORT_TYPES, values=values,
                               error=error), status

    @app.route("/settings", methods=["GET", "POST"])
    @login_required
    def settings():
        if request.method == "GET":
            return render_template("settings.html", choices=prefs.CHOICES)
        data = prefs.clean({}) if "reset" in request.form else prefs.from_form(request.form)
        flash("Settings restored to defaults." if "reset" in request.form
              else "Settings saved.", "ok")
        response = redirect(url_for("settings"))
        response.set_cookie(SETTINGS_COOKIE, json.dumps(data), max_age=365 * 24 * 3600,
                            httponly=True, samesite="Lax", secure=on_vercel)
        return response

    def message(title, text, status):
        return render_template("message.html", title=title, text=text), status

    @app.errorhandler(400)
    def bad_request(_e):
        return message("Please try again", "This page expired. Go back, reload and resend.", 400)

    @app.errorhandler(404)
    def not_found(_e):
        return message("Page not found", "That page does not exist.", 404)

    @app.errorhandler(413)
    def too_large(_e):
        return message("Too large", "That submission is too large.", 413)

    @app.errorhandler(BackendError)
    def backend_down(e):
        return message("Service unavailable", str(e) + " Please try again.", 503)

    @app.errorhandler(500)
    def crashed(_e):
        return message("Something went wrong",
                       "Please try again. If it keeps happening, send a report.", 500)

    return app


def expired(row: dict) -> bool:
    value = row.get("expires_at")
    if not value:
        return False
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")) <= datetime.now(timezone.utc)
    except (ValueError, TypeError):
        return True


app = create_app()

if __name__ == "__main__":
    app.run(debug=False, port=3000)
