from flask import Flask, render_template, request, redirect, url_for, flash, abort
import sqlite3
from decimal import Decimal, InvalidOperation
from pathlib import Path

app = Flask(__name__)
app.secret_key = "replace-this-with-a-private-secret-before-deployment"
DB_PATH = Path(__file__).with_name("trip_splitter.db")


def get_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db():
    with get_db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS trips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS participants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
            name TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            amount_paise INTEGER NOT NULL CHECK(amount_paise > 0),
            paid_by INTEGER NOT NULL REFERENCES participants(id),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS expense_shares (
            expense_id INTEGER NOT NULL REFERENCES expenses(id) ON DELETE CASCADE,
            participant_id INTEGER NOT NULL REFERENCES participants(id),
            share_paise INTEGER NOT NULL,
            PRIMARY KEY (expense_id, participant_id)
        );
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
            payer_id INTEGER NOT NULL REFERENCES participants(id),
            receiver_id INTEGER NOT NULL REFERENCES participants(id),
            amount_paise INTEGER NOT NULL CHECK(amount_paise > 0),
            note TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """)
        db.commit()


def to_paise(value):
    amount = Decimal(str(value)).quantize(Decimal("0.01"))
    paise = int(amount * 100)
    if paise <= 0:
        raise ValueError("Amount must be greater than zero.")
    return paise


def rupees(paise):
    return f"{paise / 100:.2f}"


def minimum_transfers(balances, people):
    """Find a minimum-transfer settlement by recursively matching opposite balances."""
    entries = [[person["id"], person["name"], balances[person["id"]]]
               for person in people if balances[person["id"]] != 0]
    entries.sort(key=lambda item: item[2])

    best = None

    def search(start, transfers):
        nonlocal best
        while start < len(entries) and entries[start][2] == 0:
            start += 1
        if start == len(entries):
            if best is None or len(transfers) < len(best):
                best = transfers[:]
            return

        if best is not None and len(transfers) >= len(best):
            return

        # Pair the first unsettled person with someone of the opposite sign.
        first = entries[start]
        used_amounts = set()
        for index in range(start + 1, len(entries)):
            other = entries[index]
            if first[2] * other[2] >= 0 or other[2] in used_amounts:
                continue
            used_amounts.add(other[2])

            old_first, old_other = first[2], other[2]
            amount = min(abs(old_first), abs(old_other))
            if old_first < 0:
                transfer = (first[1], other[1], amount)
            else:
                transfer = (other[1], first[1], amount)

            first[2] += amount if first[2] < 0 else -amount
            other[2] += amount if other[2] < 0 else -amount
            search(start + 1, transfers + [transfer])
            first[2], other[2] = old_first, old_other

            # If this pair settles both people exactly, other equivalent
            # pairings cannot improve this branch.
            if old_first + old_other == 0:
                break

    search(0, [])
    return best or []


def trip_summary(db, trip_id):
    people = db.execute(
        "SELECT id, name FROM participants WHERE trip_id=? ORDER BY id", (trip_id,)
    ).fetchall()
    expenses = db.execute(
        "SELECT * FROM expenses WHERE trip_id=? ORDER BY id DESC", (trip_id,)
    ).fetchall()
    payments = db.execute(
        "SELECT * FROM payments WHERE trip_id=? ORDER BY id DESC", (trip_id,)
    ).fetchall()

    paid = {p["id"]: 0 for p in people}
    shares = {p["id"]: 0 for p in people}
    balances = {p["id"]: 0 for p in people}
    total = 0
    expense_history = []

    for expense in expenses:
        total += expense["amount_paise"]
        paid[expense["paid_by"]] += expense["amount_paise"]
        rows = db.execute("""
            SELECT es.share_paise, p.name
            FROM expense_shares es JOIN participants p ON p.id=es.participant_id
            WHERE es.expense_id=? ORDER BY p.id
        """, (expense["id"],)).fetchall()
        for row in rows:
            person = next(p for p in people if p["name"] == row["name"])
            shares[person["id"]] += row["share_paise"]
        payer_name = next(p["name"] for p in people if p["id"] == expense["paid_by"])
        expense_history.append({
            "title": expense["title"], "amount": rupees(expense["amount_paise"]),
            "paid_by": payer_name, "created_at": expense["created_at"],
            "shares": [(row["name"], rupees(row["share_paise"])) for row in rows]
        })

    for person in people:
        balances[person["id"]] = paid[person["id"]] - shares[person["id"]]

    # A recorded repayment reduces the payer's debt and the receiver's credit.
    payment_history = []
    for payment in payments:
        balances[payment["payer_id"]] += payment["amount_paise"]
        balances[payment["receiver_id"]] -= payment["amount_paise"]
        payer = next(p["name"] for p in people if p["id"] == payment["payer_id"])
        receiver = next(p["name"] for p in people if p["id"] == payment["receiver_id"])
        payment_history.append({
            "payer": payer, "receiver": receiver,
            "amount": rupees(payment["amount_paise"]),
            "note": payment["note"], "created_at": payment["created_at"]
        })

    summary = []
    for person in people:
        net = balances[person["id"]]
        summary.append({
            "id": person["id"], "name": person["name"],
            "paid": rupees(paid[person["id"]]),
            "share": rupees(shares[person["id"]]),
            "net": rupees(abs(net)), "net_paise": net,
            "status": "Gets back" if net > 0 else ("Owes" if net < 0 else "Settled")
        })

    transfers = minimum_transfers(balances, people)
    settlement_rows = [
        {"payer": payer, "receiver": receiver, "amount": rupees(amount)}
        for payer, receiver, amount in transfers
    ]

    return {
        "total": rupees(total), "people": people, "summary": summary,
        "expenses": expense_history, "payments": payment_history,
        "settlements": settlement_rows
    }


@app.route("/")
def home():
    with get_db() as db:
        trips = db.execute("SELECT * FROM trips ORDER BY id DESC").fetchall()
    return render_template("index.html", trips=trips)


@app.post("/trips/create")
def create_trip():
    name = request.form.get("name", "").strip()
    names = []
    for value in request.form.get("participants", "").split(","):
        value = value.strip()
        if value and value.lower() not in [item.lower() for item in names]:
            names.append(value)
    if not name or len(names) < 2:
        flash("Enter a trip name and at least two different friends.", "error")
        return redirect(url_for("home"))
    with get_db() as db:
        cursor = db.execute("INSERT INTO trips(name) VALUES(?)", (name,))
        trip_id = cursor.lastrowid
        db.executemany("INSERT INTO participants(trip_id,name) VALUES(?,?)",
                       [(trip_id, person) for person in names])
        db.commit()
    return redirect(url_for("trip_page", trip_id=trip_id))


@app.route("/trips/<int:trip_id>")
def trip_page(trip_id):
    with get_db() as db:
        trip = db.execute("SELECT * FROM trips WHERE id=?", (trip_id,)).fetchone()
        if trip is None:
            abort(404)
        data = trip_summary(db, trip_id)
    return render_template("trip.html", trip=trip, data=data)


@app.post("/trips/<int:trip_id>/expenses")
def add_expense(trip_id):
    title = request.form.get("title", "").strip()
    payer_raw = request.form.get("paid_by", "")
    selected = request.form.getlist("participants")
    try:
        amount = to_paise(request.form.get("amount", "0"))
        payer_id = int(payer_raw)
        participant_ids = list(dict.fromkeys(int(value) for value in selected))
    except (ValueError, InvalidOperation):
        flash("Please enter a valid amount, payer and participants.", "error")
        return redirect(url_for("trip_page", trip_id=trip_id))

    with get_db() as db:
        valid = {row["id"] for row in db.execute(
            "SELECT id FROM participants WHERE trip_id=?", (trip_id,)).fetchall()}
        if not title or payer_id not in valid or not participant_ids or not set(participant_ids).issubset(valid):
            flash("Check the expense name, payer and selected friends.", "error")
            return redirect(url_for("trip_page", trip_id=trip_id))

        # Integer division keeps all calculations exact to the paise.
        base, remainder = divmod(amount, len(participant_ids))
        cursor = db.execute(
            "INSERT INTO expenses(trip_id,title,amount_paise,paid_by) VALUES(?,?,?,?)",
            (trip_id, title, amount, payer_id))
        expense_id = cursor.lastrowid
        rows = []
        for index, person_id in enumerate(participant_ids):
            share = base + (1 if index < remainder else 0)
            rows.append((expense_id, person_id, share))
        db.executemany(
            "INSERT INTO expense_shares(expense_id,participant_id,share_paise) VALUES(?,?,?)",
            rows)
        db.commit()
    flash("Expense added.", "success")
    return redirect(url_for("trip_page", trip_id=trip_id))


@app.post("/trips/<int:trip_id>/payments")
def add_payment(trip_id):
    try:
        payer_id = int(request.form.get("payer_id", ""))
        receiver_id = int(request.form.get("receiver_id", ""))
        amount = to_paise(request.form.get("amount", "0"))
    except (ValueError, InvalidOperation):
        flash("Enter a valid payment amount and select both friends.", "error")
        return redirect(url_for("trip_page", trip_id=trip_id))

    if payer_id == receiver_id:
        flash("A friend cannot record a payment to themselves.", "error")
        return redirect(url_for("trip_page", trip_id=trip_id))

    with get_db() as db:
        trip = db.execute("SELECT id FROM trips WHERE id=?", (trip_id,)).fetchone()
        if trip is None:
            abort(404)
        people = db.execute("SELECT id FROM participants WHERE trip_id=?", (trip_id,)).fetchall()
        valid = {p["id"] for p in people}
        if payer_id not in valid or receiver_id not in valid:
            flash("Both friends must belong to this trip.", "error")
            return redirect(url_for("trip_page", trip_id=trip_id))

        data = trip_summary(db, trip_id)
        balance_by_id = {item["id"]: item["net_paise"] for item in data["summary"]}
        # Only accept a repayment from someone who currently owes money
        # to someone who currently should receive money.
        if balance_by_id[payer_id] >= 0 or balance_by_id[receiver_id] <= 0:
            flash("Choose a friend who owes money and a friend who should receive money.", "error")
            return redirect(url_for("trip_page", trip_id=trip_id))
        if amount > min(-balance_by_id[payer_id], balance_by_id[receiver_id]):
            flash("That payment is larger than the current outstanding amount for this pair.", "error")
            return redirect(url_for("trip_page", trip_id=trip_id))

        db.execute("""INSERT INTO payments(trip_id,payer_id,receiver_id,amount_paise,note)
                      VALUES(?,?,?,?,?)""",
                   (trip_id, payer_id, receiver_id, amount,
                    request.form.get("note", "").strip()))
        db.commit()
    flash("Repayment recorded.", "success")
    return redirect(url_for("trip_page", trip_id=trip_id))


@app.errorhandler(404)
def not_found(_error):
    return render_template("404.html"), 404


# Create database tables when the application starts
init_db()

if __name__ == "__main__":
    app.run(debug=True)
