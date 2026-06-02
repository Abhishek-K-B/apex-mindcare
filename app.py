import os
from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
from datetime import datetime
from pathlib import Path

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "fallback-secret-key")
DB_PATH = Path(__file__).parent / "instance" / "mindcare.db"


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'student',
            created_at TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS moods (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            mood TEXT NOT NULL,
            note TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS journals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS counselor_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            reason TEXT NOT NULL,
            urgency TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending',
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)
    conn.commit()

    admin = cur.execute("SELECT id FROM users WHERE email=?", ("admin@mindcare.com",)).fetchone()
    if not admin:
        cur.execute(
            "INSERT INTO users (name, email, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
            ("Admin", "admin@mindcare.com", generate_password_hash("admin123"), "admin", datetime.now().strftime("%Y-%m-%d %H:%M")),
        )
        conn.commit()
    conn.close()


@app.before_request
def setup():
    init_db()


def login_required():
    return "user_id" in session


def is_admin():
    return session.get("role") == "admin"


@app.route("/")
def home():
    return render_template("home.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or not password:
            flash("Please fill all fields.", "error")
            return redirect(url_for("register"))
        try:
            conn = get_db()
            conn.execute(
                "INSERT INTO users (name, email, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
                (name, email, generate_password_hash(password), "student", datetime.now().strftime("%Y-%m-%d %H:%M")),
            )
            conn.commit()
            conn.close()
            flash("Account created. Please login.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Email already registered.", "error")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        conn.close()
        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]
            flash("Logged in successfully.", "success")
            return redirect(url_for("admin_dashboard" if user["role"] == "admin" else "dashboard"))
        flash("Invalid email or password.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully.", "success")
    return redirect(url_for("home"))


@app.route("/dashboard")
def dashboard():
    if not login_required():
        return redirect(url_for("login"))
    conn = get_db()
    moods = conn.execute("SELECT * FROM moods WHERE user_id=? ORDER BY id DESC LIMIT 5", (session["user_id"],)).fetchall()
    journals = conn.execute("SELECT * FROM journals WHERE user_id=? ORDER BY id DESC LIMIT 5", (session["user_id"],)).fetchall()
    requests = conn.execute("SELECT * FROM counselor_requests WHERE user_id=? ORDER BY id DESC LIMIT 3", (session["user_id"],)).fetchall()
    conn.close()
    return render_template("dashboard.html", moods=moods, journals=journals, requests=requests)


@app.route("/mood", methods=["GET", "POST"])
def mood():
    if not login_required():
        return redirect(url_for("login"))
    if request.method == "POST":
        mood_value = request.form.get("mood")
        note = request.form.get("note", "")
        conn = get_db()
        conn.execute("INSERT INTO moods (user_id, mood, note, created_at) VALUES (?, ?, ?, ?)",
                     (session["user_id"], mood_value, note, datetime.now().strftime("%Y-%m-%d %H:%M")))
        conn.commit()
        conn.close()
        flash("Mood saved successfully.", "success")
        return redirect(url_for("dashboard"))
    return render_template("mood.html")


@app.route("/journal", methods=["GET", "POST"])
def journal():
    if not login_required():
        return redirect(url_for("login"))
    conn = get_db()
    if request.method == "POST":
        title = request.form.get("title", "Untitled").strip()
        content = request.form.get("content", "").strip()
        if content:
            conn.execute("INSERT INTO journals (user_id, title, content, created_at) VALUES (?, ?, ?, ?)",
                         (session["user_id"], title, content, datetime.now().strftime("%Y-%m-%d %H:%M")))
            conn.commit()
            flash("Journal entry saved privately.", "success")
        return redirect(url_for("journal"))
    entries = conn.execute("SELECT * FROM journals WHERE user_id=? ORDER BY id DESC", (session["user_id"],)).fetchall()
    conn.close()
    return render_template("journal.html", entries=entries)


@app.route("/tips")
def tips():
    return render_template("tips.html")


@app.route("/request-counselor", methods=["GET", "POST"])
def counselor_request():
    if not login_required():
        return redirect(url_for("login"))
    if request.method == "POST":
        reason = request.form.get("reason", "").strip()
        urgency = request.form.get("urgency", "Normal")
        conn = get_db()
        conn.execute("INSERT INTO counselor_requests (user_id, reason, urgency, status, created_at) VALUES (?, ?, ?, ?, ?)",
                     (session["user_id"], reason, urgency, "Pending", datetime.now().strftime("%Y-%m-%d %H:%M")))
        conn.commit()
        conn.close()
        flash("Counselor request submitted.", "success")
        return redirect(url_for("dashboard"))
    return render_template("request_counselor.html")


@app.route("/emergency")
def emergency():
    return render_template("emergency.html")


@app.route("/admin")
def admin_dashboard():
    if not login_required() or not is_admin():
        return redirect(url_for("login"))
    conn = get_db()
    mood_stats = conn.execute("SELECT mood, COUNT(*) as total FROM moods GROUP BY mood").fetchall()
    requests = conn.execute("""
        SELECT counselor_requests.*, users.name, users.email
        FROM counselor_requests
        JOIN users ON users.id = counselor_requests.user_id
        ORDER BY counselor_requests.id DESC
    """).fetchall()
    user_count = conn.execute("SELECT COUNT(*) as total FROM users WHERE role='student'").fetchone()["total"]
    conn.close()
    return render_template("admin.html", mood_stats=mood_stats, requests=requests, user_count=user_count)


@app.route("/admin/request/<int:req_id>/<status>")
def update_request(req_id, status):
    if not login_required() or not is_admin():
        return redirect(url_for("login"))
    if status not in ["Pending", "Reviewed", "Closed"]:
        status = "Pending"
    conn = get_db()
    conn.execute("UPDATE counselor_requests SET status=? WHERE id=?", (status, req_id))
    conn.commit()
    conn.close()
    flash("Request status updated.", "success")
    return redirect(url_for("admin_dashboard"))


if __name__ == "__main__":
    app.run(debug=True)
