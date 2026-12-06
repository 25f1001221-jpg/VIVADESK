import re

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import helpers as h
from db import get_db

bp = Blueprint("auth", __name__)
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@bp.route("/")
def home():
    u = h.current_user()
    if u:
        return redirect(url_for(u["role"] + ".dashboard"))
    return redirect(url_for("auth.login"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        pw = request.form.get("password", "")
        u = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if u is None or not check_password_hash(u["password_hash"], pw):
            flash("Email or password is incorrect.", "danger")
        elif u["status"] == "pending":
            flash("Your examiner account is waiting for admin approval.", "info")
        elif u["status"] == "deactivated":
            flash("This account has been deactivated. Please contact the exam office.", "danger")
        else:
            keep = session.get("csrf")
            session.clear()
            session["csrf"] = keep
            session["uid"] = u["id"]
            return redirect(url_for(u["role"] + ".dashboard"))
    return render_template("auth/login.html")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = request.form
        name, email = f.get("name", "").strip(), f.get("email", "").strip().lower()
        role = f.get("role")
        pw = f.get("password", "")
        problems = []
        if len(name) < 2:
            problems.append("Please enter your full name.")
        if not EMAIL.match(email):
            problems.append("That email address doesn't look right.")
        if role not in ("student", "examiner"):
            problems.append("Choose whether you are a student or an examiner.")
        if len(pw) < 6:
            problems.append("Password needs at least 6 characters.")
        if pw != f.get("confirm"):
            problems.append("The two passwords don't match.")
        db = get_db()
        if not problems and db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            problems.append("An account with this email already exists.")
        if problems:
            for p in problems:
                flash(p, "danger")
            return render_template("auth/register.html", form=f)
        status = "pending" if role == "examiner" else "active"
        db.execute(
            "INSERT INTO users(role,name,email,password_hash,phone,department,status) VALUES(?,?,?,?,?,?,?)",
            (role, name, email, generate_password_hash(pw), f.get("phone", "").strip(),
             f.get("department", "").strip(), status),
        )
        flash("Registered! Wait for admin approval before signing in." if role == "examiner"
              else "Registered! You can sign in now.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/register.html", form={})


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Signed out.", "info")
    return redirect(url_for("auth.login"))


@bp.route("/profile", methods=["GET", "POST"])
def profile():
    u = h.current_user()
    if u is None:
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        f = request.form
        name = f.get("name", "").strip()
        if len(name) < 2:
            flash("Name can't be empty.", "danger")
            return redirect(url_for("auth.profile"))
        db = get_db()
        new_pw = f.get("new_password", "")
        if new_pw:
            if not check_password_hash(u["password_hash"], f.get("current_password", "")):
                flash("Current password is wrong, nothing was changed.", "danger")
                return redirect(url_for("auth.profile"))
            if len(new_pw) < 6:
                flash("New password needs at least 6 characters.", "danger")
                return redirect(url_for("auth.profile"))
            db.execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(new_pw), u["id"]))
        db.execute("UPDATE users SET name=?, phone=?, department=? WHERE id=?",
                   (name, f.get("phone", "").strip(), f.get("department", "").strip(), u["id"]))
        flash("Profile updated.", "success")
        return redirect(url_for("auth.profile"))
    return render_template("auth/profile.html")
