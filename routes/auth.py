"""Authentication routes (login and logout)."""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from services.auth_service import (
    authenticate_user,
    check_rate_limit,
    get_csrf_token,
)

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("dashboard.overview"))

    error = ""
    if request.method == "POST":
        client_ip = request.remote_addr or "unknown"
        if not check_rate_limit(f"login:{client_ip}", max_requests=10, window_seconds=60):
            return render_template("login.html", error="Too many login attempts. Try again in a minute."), 429

        username = request.form.get("username", "")
        password = request.form.get("password", "")
        user = authenticate_user(username, password)
        if not user:
            error = "Invalid username or password."
            return render_template("login.html", error=error), 401

        session.clear()
        session.permanent = True
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["role"] = user["role"]
        get_csrf_token()

        next_url = request.args.get("next", "")
        if next_url and next_url.startswith("/") and not next_url.startswith("//"):
            return redirect(next_url)
        return redirect(url_for("dashboard.overview"))

    get_csrf_token()
    return render_template("login.html", error=error)


@auth_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
