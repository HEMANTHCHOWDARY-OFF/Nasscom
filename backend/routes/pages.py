"""HTML page routes for landing, authentication, and the authenticated study workspace."""

from __future__ import annotations

from flask import Blueprint, redirect, render_template, request, url_for

from backend.auth.decorators import current_user, login_required

pages_bp = Blueprint("pages", __name__)


@pages_bp.get("/")
def landing():
    return render_template("landing.html", active_nav="landing")


@pages_bp.get("/login")
def login_page():
    if current_user():
        return redirect(url_for("pages.dashboard"))
    next_url = request.args.get("next", "/dashboard")
    if not next_url.startswith("/") or next_url.startswith("//"):
        next_url = "/dashboard"
    return render_template("auth.html", mode="login", next_url=next_url)


@pages_bp.get("/register")
def register_page():
    if current_user():
        return redirect(url_for("pages.dashboard"))
    return render_template("auth.html", mode="register", next_url="/dashboard")


@pages_bp.get("/dashboard")
@login_required
def dashboard():
    return render_template("pages/library.html", active_nav="library", page_title="Your Study Library")


@pages_bp.get("/study/<material_id>")
@login_required
def study_workspace(material_id: str):
    from flask import current_app
    from backend.storage.supabase_store import SchemaNotReadyError

    user = current_user()
    svc = current_app.extensions["cadence"]["materials"]
    try:
        material = svc.get_material_detail(user["id"], material_id, access_token=user["access_token"])
    except SchemaNotReadyError:
        return redirect(url_for("pages.dashboard"))
    if not material:
        return redirect(url_for("pages.dashboard"))
    initial_tab = request.args.get("tab", "summary").strip().lower()
    if initial_tab not in {"summary", "flashcards", "quizzes", "schedule", "analytics"}:
        initial_tab = "summary"
    return render_template(
        "pages/workspace.html",
        active_nav="workspace",
        page_title=material.get("title", "Study Workspace"),
        material=material,
        initial_tab=initial_tab,
    )


@pages_bp.get("/materials")
@login_required
def materials():
    return redirect(url_for("pages.dashboard"))


@pages_bp.get("/studio")
@login_required
def studio():
    return redirect(url_for("pages.dashboard"))


@pages_bp.get("/quizzes")
@login_required
def quizzes():
    return redirect(url_for("pages.dashboard"))


@pages_bp.get("/schedule")
@login_required
def schedule():
    return redirect(url_for("pages.dashboard"))


@pages_bp.get("/analytics")
@login_required
def analytics():
    return redirect(url_for("pages.dashboard"))
