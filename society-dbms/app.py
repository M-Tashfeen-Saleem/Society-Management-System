"""Society Management DBMS
Flask + sqlite3. Run with:  python app.py   then open http://127.0.0.1:5050
"""
import base64
import io
import os
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # draw charts to memory, no window
import matplotlib.pyplot as plt
import pandas as pd
from flask import (Flask, Response, abort, flash, g, redirect, render_template,
                   request, url_for)

DB_PATH = Path(__file__).with_name("society.db")
NOTICE_DAYS = 7  # how far ahead the dashboard looks for duties

app = Flask(__name__)
app.secret_key = "society-desk-lab-project"  # needed for flash messages

SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    name  TEXT NOT NULL,
    post  TEXT NOT NULL,
    phone TEXT
);
CREATE TABLE IF NOT EXISTS duties (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id INTEGER NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    title     TEXT NOT NULL,
    venue     TEXT NOT NULL,
    duty_date TEXT NOT NULL            -- stored as YYYY-MM-DD
);
CREATE TABLE IF NOT EXISTS finance (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_date TEXT NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('income', 'expense')),
    category   TEXT NOT NULL,
    amount     REAL NOT NULL CHECK (amount > 0),
    note       TEXT
);
CREATE TABLE IF NOT EXISTS equipment (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    name   TEXT NOT NULL,
    qty    INTEGER NOT NULL CHECK (qty >= 0),
    status TEXT NOT NULL CHECK (status IN ('available', 'required'))
);
"""

# One entry per section. Each field: (column, label, kind, options)
# kind is one of: text, date, number, int, select
SECTIONS = {
    "members": {
        "title": "Members",
        "singular": "member", "plural": "members",
        "fields": [
            ("name", "Name", "text", None),
            ("post", "Post", "text", None),
            ("phone", "Phone", "text", None),
        ],
        "intro": "Everyone in the society and the post they hold.",
        "blurb": "Who is in the society and what post each person holds.",
        "hints": {"name": "Full name, e.g. Ayesha Siddiqui",
                  "post": "e.g. President, Treasurer, Volunteer",
                  "phone": "e.g. 0300-1234567"},
        "list_sql": """SELECT m.id, m.name, m.post, m.phone,
                       (SELECT COUNT(*) FROM duties d WHERE d.member_id = m.id) AS duties
                       FROM members m ORDER BY m.name""",
        "columns": [("name", "Name"), ("post", "Post"), ("phone", "Phone"),
                    ("duties", "Duties")],
        "empty": "No members yet. Add the first person and the post they hold.",
    },
    "duties": {
        "title": "Duties",
        "singular": "duty", "plural": "duties",
        "fields": [
            ("member_id", "Assigned to", "select", "members"),
            ("title", "Duty", "text", None),
            ("venue", "Report to (venue)", "text", None),
            ("duty_date", "Date", "date", None),
        ],
        "intro": "Who has to be where, and when. Members with a duty in the next "
                 f"{NOTICE_DAYS} days also appear on the Home page.",
        "blurb": "Who has to report where, and on which date.",
        "hints": {"title": "What they have to do, e.g. Registration desk",
                  "venue": "Where they report, e.g. Main Auditorium",
                  "duty_date": "The day of the duty"},
        "list_sql": """SELECT d.id, d.member_id, m.name AS member, d.title, d.venue, d.duty_date
                       FROM duties d JOIN members m ON m.id = d.member_id
                       ORDER BY d.duty_date, m.name""",
        "columns": [("duty_date", "Date"), ("member", "Member"),
                    ("title", "Duty"), ("venue", "Venue")],
        "empty": "No duties here yet. Use Add duty to assign one to a member.",
    },
    "finance": {
        "title": "Finance",
        "singular": "entry", "plural": "entries",
        "fields": [
            ("entry_date", "Date", "date", None),
            ("kind", "Type", "select", ["income", "expense"]),
            ("category", "Category", "text", None),
            ("amount", "Amount (Rs.)", "number", None),
            ("note", "Note", "text", None),
        ],
        "intro": "Money the society has received (income) and spent (expense).",
        "blurb": "Money received and money spent, with the running balance.",
        "hints": {"category": "e.g. Membership fees, Printing, Venue",
                  "amount": "Numbers only, in rupees, e.g. 2500",
                  "note": "Anything worth remembering about this entry"},
        "list_sql": """SELECT id, entry_date, kind, category, amount, note
                       FROM finance ORDER BY entry_date DESC, id DESC""",
        "columns": [("entry_date", "Date"), ("kind", "Type"),
                    ("category", "Category"), ("amount", "Amount"),
                    ("note", "Note")],
        "empty": "No transactions recorded yet.",
    },
    "equipment": {
        "title": "Equipment",
        "singular": "item", "plural": "items",
        "fields": [
            ("name", "Item", "text", None),
            ("qty", "Quantity", "int", None),
            ("status", "Status", "select", ["available", "required"]),
        ],
        "intro": "What the society already owns (available) and what it still needs (required).",
        "blurb": "What the society owns and what it still needs to get.",
        "hints": {"name": "e.g. Wireless microphone",
                  "qty": "How many, as a whole number",
                  "status": "Available = we have it. Required = we still need it."},
        "list_sql": "SELECT id, name, qty, status FROM equipment ORDER BY status, name",
        "columns": [("name", "Item"), ("qty", "Qty"), ("status", "Status")],
        "empty": "No equipment listed. Record what the society owns and what it still needs.",
    },
}
# fields that are optional; every other field is required
OPTIONAL = {"phone", "note"}


# ---------- database helpers ----------
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)
    if db.execute("SELECT COUNT(*) FROM members").fetchone()[0] == 0:
        seed(db)
    db.commit()
    db.close()


def seed(db):
    """Sample data so the first launch is not empty. Delete it freely."""
    today = date.today()

    def d(offset):
        return (today + timedelta(days=offset)).isoformat()

    db.executemany("INSERT INTO members (name, post, phone) VALUES (?,?,?)", [
        ("Ayesha Siddiqui", "President", "0300-1112233"),
        ("Hamza Tariq", "General Secretary", "0321-4455667"),
        ("Sana Malik", "Finance Head", "0333-7788990"),
        ("Bilal Ahmed", "Logistics Lead", "0345-2211009"),
        ("Zainab Rauf", "Event Coordinator", "0312-6677889"),
    ])
    db.executemany(
        "INSERT INTO duties (member_id, title, venue, duty_date) VALUES (?,?,?,?)", [
            (4, "Set up stage and sound", "Main Auditorium", d(0)),
            (5, "Guest registration desk", "Auditorium Foyer", d(1)),
            (2, "Take minutes at general meeting", "Room B-204", d(3)),
            (1, "Welcome address", "Main Auditorium", d(6)),
            (3, "Collect stall fees", "Cafeteria Lawn", d(12)),
            (4, "Pack up equipment", "Main Auditorium", d(-2)),
        ])
    db.executemany(
        "INSERT INTO finance (entry_date, kind, category, amount, note) VALUES (?,?,?,?,?)", [
            (d(-75), "income", "Membership fees", 18000, "Spring intake"),
            (d(-60), "expense", "Printing", 3500, "Posters and flyers"),
            (d(-45), "income", "Sponsorship", 25000, "Local cafe sponsor"),
            (d(-40), "expense", "Venue", 8000, "Hall booking"),
            (d(-20), "income", "Ticket sales", 12500, "Open mic night"),
            (d(-15), "expense", "Refreshments", 6200, ""),
            (d(-5), "expense", "Equipment", 4800, "Extension cords, tape"),
        ])
    db.executemany("INSERT INTO equipment (name, qty, status) VALUES (?,?,?)", [
        ("Wireless microphone", 2, "available"),
        ("Folding tables", 8, "available"),
        ("Portable speaker", 1, "available"),
        ("Projector", 1, "required"),
        ("Banner stands", 4, "required"),
    ])


# ---------- validation ----------
def read_form(section):
    """Return (values, errors) for a submitted form."""
    cfg = SECTIONS[section]
    values, errors = {}, {}
    for col, label, kind, opts in cfg["fields"]:
        raw = request.form.get(col, "").strip()
        values[col] = raw
        if not raw:
            if col not in OPTIONAL:
                errors[col] = f"{label} is required."
            continue
        if kind == "date":
            try:
                datetime.strptime(raw, "%Y-%m-%d")
            except ValueError:
                errors[col] = "Enter a valid date."
        elif kind == "number":
            try:
                if float(raw) <= 0:
                    errors[col] = "Amount must be more than zero."
            except ValueError:
                errors[col] = "Enter a number."
        elif kind == "int":
            if not raw.isdigit():
                errors[col] = "Enter a whole number, 0 or more."
        elif kind == "select":
            if opts == "members":
                ok = get_db().execute("SELECT 1 FROM members WHERE id=?", (raw,)).fetchone()
                if not ok:
                    errors[col] = "Choose a member from the list."
            elif raw not in opts:
                errors[col] = "Choose one of the options."
    return values, errors


def select_options(section):
    """Dropdown choices for each select field of a section."""
    out = {}
    for col, _label, kind, opts in SECTIONS[section]["fields"]:
        if kind != "select":
            continue
        if opts == "members":
            rows = get_db().execute("SELECT id, name, post FROM members ORDER BY name").fetchall()
            out[col] = [(str(r["id"]), f'{r["name"]} ({r["post"]})') for r in rows]
        else:
            out[col] = [(o, o.capitalize()) for o in opts]
    return out


# ---------- routes ----------
@app.route("/")
def dashboard():
    db = get_db()
    today = date.today()
    last = today + timedelta(days=NOTICE_DAYS)
    rows = db.execute(
        """SELECT d.title, d.venue, d.duty_date, m.name, m.post
           FROM duties d JOIN members m ON m.id = d.member_id
           WHERE d.duty_date BETWEEN ? AND ?
           ORDER BY d.duty_date, m.name""",
        (today.isoformat(), last.isoformat())).fetchall()
    upcoming = []
    for r in rows:
        day = datetime.strptime(r["duty_date"], "%Y-%m-%d").date()
        n = (day - today).days
        when = "Today" if n == 0 else "Tomorrow" if n == 1 else f"In {n} days"
        upcoming.append({**dict(r), "day": day, "when": when, "soon": n <= 1})
    counts = {k: db.execute(f"SELECT COUNT(*) FROM {k}").fetchone()[0] for k in SECTIONS}
    needed = db.execute("SELECT COUNT(*) FROM equipment WHERE status='required'").fetchone()[0]
    idle = db.execute("""SELECT COUNT(*) FROM members m
                         WHERE NOT EXISTS (SELECT 1 FROM duties d WHERE d.member_id = m.id)""").fetchone()[0]
    inc = db.execute("SELECT COALESCE(SUM(amount),0) FROM finance WHERE kind='income'").fetchone()[0]
    exp = db.execute("SELECT COALESCE(SUM(amount),0) FROM finance WHERE kind='expense'").fetchone()[0]
    return render_template("dashboard.html", upcoming=upcoming, counts=counts,
                           needed=needed, idle=idle, balance=inc - exp,
                           today=today, days=NOTICE_DAYS)


@app.route("/<section>/")
def listing(section):
    if section not in SECTIONS:
        abort(404)
    rows = get_db().execute(SECTIONS[section]["list_sql"]).fetchall()
    extra = {}
    today = date.today().isoformat()
    if section == "duties":
        # tabs: upcoming (default) / past / all, optionally for one member
        show = request.args.get("show", "upcoming")
        member = request.args.get("member", type=int)
        if member:
            rows = [r for r in rows if r["member_id"] == member]
            who = get_db().execute("SELECT name FROM members WHERE id=?", (member,)).fetchone()
            extra["member_name"] = who["name"] if who else None
        total = len(rows)
        if show == "upcoming":
            rows = [r for r in rows if r["duty_date"] >= today]
        elif show == "past":
            rows = [r for r in rows if r["duty_date"] < today][::-1]
        extra.update(show=show, member=member, total=total)
    if section == "finance":
        extra = finance_summary()
    return render_template("list.html", section=section, cfg=SECTIONS[section],
                           rows=rows, today=today, **extra)


def finance_summary():
    """Load the finance table with pandas, summarise it and draw a chart."""
    df = pd.read_sql("SELECT entry_date, kind, amount FROM finance", get_db())
    income = df.loc[df.kind == "income", "amount"].sum()
    expense = df.loc[df.kind == "expense", "amount"].sum()
    chart = None
    if not df.empty:
        df["month"] = pd.to_datetime(df["entry_date"]).dt.to_period("M").astype(str)
        monthly = df.pivot_table(index="month", columns="kind", values="amount",
                                 aggfunc="sum", fill_value=0)
        for k in ("income", "expense"):
            if k not in monthly:
                monthly[k] = 0
        chart = draw_chart(monthly[["income", "expense"]])
    return {"income": income, "expense": expense, "balance": income - expense,
            "chart": chart}


def draw_chart(monthly):
    ink, green, rust = "#33403b", "#0f6e5a", "#e0765a"
    fig, ax = plt.subplots(figsize=(7.2, 3.1), dpi=130)
    x = range(len(monthly))
    w = 0.38
    ax.bar([i - w / 2 for i in x], monthly["income"], w, color=green, label="Income")
    ax.bar([i + w / 2 for i in x], monthly["expense"], w, color=rust, label="Expense")
    ax.set_xticks(list(x))
    ax.set_xticklabels(monthly.index, fontsize=8, color=ink)
    ax.tick_params(axis="y", labelsize=8, colors=ink, length=0)
    ax.tick_params(axis="x", length=0)
    ax.yaxis.set_major_formatter(lambda v, _p: f"{v:,.0f}")
    ax.grid(axis="y", color="#e5e8ec", linewidth=0.7)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(ink)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    fig.patch.set_alpha(0)
    ax.patch.set_alpha(0)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", transparent=True)
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


def show_form(section, row_id, values, errors):
    cfg = SECTIONS[section]
    return render_template("form.html", section=section, cfg=cfg, row_id=row_id,
                           values=values, errors=errors,
                           options=select_options(section))


@app.route("/<section>/new", methods=["GET", "POST"])
def create(section):
    if section not in SECTIONS:
        abort(404)
    cfg = SECTIONS[section]
    if request.method == "POST":
        values, errors = read_form(section)
        if not errors:
            cols = [f[0] for f in cfg["fields"]]
            get_db().execute(
                f"INSERT INTO {section} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                [values[c] or None for c in cols])
            get_db().commit()
            flash(f"Added {cfg['singular']}.")
            return redirect(url_for("listing", section=section))
        return show_form(section, None, values, errors)
    defaults = {"entry_date": date.today().isoformat(), "duty_date": date.today().isoformat(),
                "member_id": request.args.get("member", "")}
    return show_form(section, None, defaults, {})


@app.route("/<section>/<int:row_id>/edit", methods=["GET", "POST"])
def edit(section, row_id):
    if section not in SECTIONS:
        abort(404)
    cfg = SECTIONS[section]
    row = get_db().execute(f"SELECT * FROM {section} WHERE id=?", (row_id,)).fetchone()
    if row is None:
        abort(404)
    if request.method == "POST":
        values, errors = read_form(section)
        if not errors:
            cols = [f[0] for f in cfg["fields"]]
            get_db().execute(
                f"UPDATE {section} SET {', '.join(c + '=?' for c in cols)} WHERE id=?",
                [values[c] or None for c in cols] + [row_id])
            get_db().commit()
            flash(f"Saved changes to the {cfg['singular']}.")
            return redirect(url_for("listing", section=section))
        return show_form(section, row_id, values, errors)
    return show_form(section, row_id, {k: ("" if row[k] is None else str(row[k])) for k in row.keys()}, {})


@app.route("/<section>/<int:row_id>/delete", methods=["POST"])
def delete(section, row_id):
    if section not in SECTIONS:
        abort(404)
    get_db().execute(f"DELETE FROM {section} WHERE id=?", (row_id,))
    get_db().commit()
    flash(f"Deleted the {SECTIONS[section]['singular']}.")
    return redirect(url_for("listing", section=section))


@app.route("/<section>.csv")
def export(section):
    if section not in SECTIONS:
        abort(404)
    df = pd.read_sql(SECTIONS[section]["list_sql"], get_db()).drop(columns=["id", "member_id"], errors="ignore")
    return Response(df.to_csv(index=False), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={section}.csv"})


@app.context_processor
def inject_nav():
    return {"sections": SECTIONS}


@app.template_filter("initials")
def initials(name):
    parts = name.split()
    return (parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")).upper()


@app.template_filter("tint")
def tint(name):
    return sum(map(ord, name)) % 5  # picks one of 5 avatar colours


@app.template_filter("money")
def money(v):
    return f"{v:,.0f}"


@app.template_filter("nicedate")
def nicedate(s):
    return datetime.strptime(s, "%Y-%m-%d").strftime("%d %b %Y")


if __name__ == "__main__":
    init_db()
    app.run(port=int(os.environ.get("PORT", 5050)), debug=True)
