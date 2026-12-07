# app.py
import json
import os
from pathlib import Path

import pandas as pd
from flask import Flask, flash, redirect, render_template, request, send_from_directory, url_for
from flask_login import LoginManager, current_user, login_required, login_user, logout_user

from analysis import run_full_pipeline
from forms import LoginForm, PipelineFilterForm, RegistrationForm
from models import User, db

BASE_DIR = Path(__file__).resolve().parent

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET_KEY", "dev-only-change-in-production")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    "DATABASE_URL", f"sqlite:///{BASE_DIR / 'aim02_accounts.db'}"
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"
login_manager.login_message = "Please sign in to access the protected AIM-02 research workspace."
login_manager.login_message_category = "warning"


@login_manager.user_loader
def load_user(user_id: str):
    return db.session.get(User, int(user_id))


with app.app_context():
    db.create_all()


def _load_latest_report() -> dict | None:
    report_path = BASE_DIR / "outputs" / "tables" / "aim02_analysis_summary.json"
    if not report_path.exists():
        return None
    try:
        data = json.loads(report_path.read_text(encoding="utf-8"))
        cleaned_path = Path(data.get("cleaned_csv", ""))
        if cleaned_path.exists():
            preview_df = pd.read_csv(cleaned_path).head(15)
            data["preview_columns"] = list(preview_df.columns)
            data["preview_rows"] = preview_df.to_dict(orient="records")
        else:
            data.setdefault("preview_columns", [])
            data.setdefault("preview_rows", [])
        return data
    except Exception:
        return None


def _attach_preview(report: dict) -> dict:
    cleaned_path = Path(report.get("cleaned_csv", ""))
    if cleaned_path.exists():
        preview_df = pd.read_csv(cleaned_path).head(15)
        report["preview_columns"] = list(preview_df.columns)
        report["preview_rows"] = preview_df.to_dict(orient="records")
    else:
        rows = report.get("preview_rows") or []
        report["preview_columns"] = list(rows[0].keys()) if rows else []
        report["preview_rows"] = rows
    return report


@app.route("/")
def home():
    return render_template(
        "home.html",
        topic_id="AIM-02",
        topic_title="Acoustic Anomaly Detection in Industrial Machinery",
        dataset_url="https://www.kaggle.com/datasets/daisukelab/dc2020task2",
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    form = RegistrationForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        if User.query.filter_by(email=email).first():
            flash("An account with that email already exists.", "danger")
            return render_template("register.html", form=form)

        user = User(full_name=form.full_name.data.strip(), email=email)
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()
        flash("Account created! Please sign in to view the research dashboard.", "success")
        return redirect(url_for("login"))

    return render_template("register.html", form=form)


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(form.password.data):
            login_user(user)
            flash(f"Welcome back, {user.full_name}.", "success")
            next_page = request.args.get("next")
            if next_page and next_page.startswith("/"):
                return redirect(next_page)
            return redirect(url_for("dashboard"))
        flash("Invalid email or password.", "danger")

    return render_template("login.html", form=form)


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    return render_template("logout.html")


@app.route("/dashboard", methods=["GET", "POST"])
@login_required
def dashboard():
    form = PipelineFilterForm()
    report = _load_latest_report()

    if form.validate_on_submit():
        try:
            raw_report = run_full_pipeline(
                base_dir=BASE_DIR,
                machine_type=form.machine_type.data,
                split=form.split.data,
                force_reextract=False,
            )
            report = _attach_preview(raw_report)
            flash("Pipeline completed and dashboard outputs updated.", "success")
        except Exception as exc:
            flash(f"Pipeline error: {exc}", "danger")

    return render_template("dashboard.html", form=form, report=report)


@app.route("/dataset")
@login_required
def dataset_view():
    report = _load_latest_report()
    return render_template("dataset.html", report=report)


@app.route("/methodology")
@login_required
def methodology_view():
    return render_template(
        "methodology.html",
        dataset_url="https://www.kaggle.com/datasets/daisukelab/dc2020task2",
    )


@app.route("/protected-outputs/static/<path:filename>")
@login_required
def serve_static_output(filename: str):
    return send_from_directory(BASE_DIR / "outputs" / "static", filename)


@app.route("/protected-outputs/animations/<path:filename>")
@login_required
def serve_animation_output(filename: str):
    return send_from_directory(BASE_DIR / "outputs" / "animations", filename)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)