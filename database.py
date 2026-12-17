import sqlite3
from pathlib import Path
from datetime import datetime, timedelta, timezone

DB_PATH = Path(__file__).with_name("money_tracker.db")


def get_connection():
    db = sqlite3.connect(DB_PATH, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db():
    with get_connection() as db:
        db.execute("PRAGMA journal_mode = WAL")

        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                plan TEXT NOT NULL DEFAULT 'free',
                plan_expires_at TEXT
            )
        """)

        user_columns = {
            row["name"] for row in db.execute("PRAGMA table_info(users)")
        }

        if "plan" not in user_columns:
            db.execute(
                "ALTER TABLE users ADD COLUMN plan TEXT NOT NULL DEFAULT 'free'"
            )

        if "plan_expires_at" not in user_columns:
            db.execute(
                "ALTER TABLE users ADD COLUMN plan_expires_at TEXT"
            )

        db.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL CHECK(amount > 0),
                category TEXT NOT NULL,
                kind TEXT NOT NULL CHECK(kind IN ('income', 'expense')),
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(user_id)
            )
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_transactions_user_date
            ON transactions(user_id, created_at)
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS payment_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                plan TEXT NOT NULL CHECK(plan IN ('premium', 'pro')),
                amount INTEGER NOT NULL,
                receipt_file_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending', 'approved', 'rejected')),
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                reviewed_at TEXT,
                FOREIGN KEY(user_id) REFERENCES users(user_id)
            )
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_payment_user_status
            ON payment_requests(user_id, status)
        """)


def register_user(user_id: int):
    with get_connection() as db:
        db.execute(
            "INSERT OR IGNORE INTO users (user_id) VALUES (?)",
            (user_id,)
        )


def add_transaction(user_id: int, amount: float, category: str, kind: str):
    if kind not in ("income", "expense"):
        raise ValueError("Tranzaksiya turi noto‘g‘ri.")

    if amount <= 0:
        raise ValueError("Summa noldan katta bo‘lishi kerak.")

    register_user(user_id)

    with get_connection() as db:
        db.execute("""
            INSERT INTO transactions (user_id, amount, category, kind)
            VALUES (?, ?, ?, ?)
        """, (user_id, amount, category, kind))


def get_balance(user_id: int):
    register_user(user_id)

    with get_connection() as db:
        row = db.execute("""
            SELECT
                COALESCE(SUM(
                    CASE WHEN kind='income' THEN amount ELSE 0 END
                ), 0) AS income,
                COALESCE(SUM(
                    CASE WHEN kind='expense' THEN amount ELSE 0 END
                ), 0) AS expense
            FROM transactions
            WHERE user_id = ?
        """, (user_id,)).fetchone()

    income = float(row["income"])
    expense = float(row["expense"])

    return income, expense, income - expense


def get_monthly_summary(user_id: int, year: int, month: int):
    start = f"{year:04d}-{month:02d}-01"

    if month == 12:
        end = f"{year + 1:04d}-01-01"
    else:
        end = f"{year:04d}-{month + 1:02d}-01"

    with get_connection() as db:
        row = db.execute("""
            SELECT
                COALESCE(SUM(
                    CASE WHEN kind='income' THEN amount ELSE 0 END
                ), 0) AS income,
                COALESCE(SUM(
                    CASE WHEN kind='expense' THEN amount ELSE 0 END
                ), 0) AS expense,
                COUNT(*) AS count
            FROM transactions
            WHERE user_id = ?
              AND created_at >= ?
              AND created_at < ?
        """, (user_id, start, end)).fetchone()

        categories = db.execute("""
            SELECT category, SUM(amount) AS total
            FROM transactions
            WHERE user_id = ?
              AND kind = 'expense'
              AND created_at >= ?
              AND created_at < ?
            GROUP BY category
            ORDER BY total DESC
            LIMIT 10
        """, (user_id, start, end)).fetchall()

    return (
        float(row["income"]),
        float(row["expense"]),
        int(row["count"]),
        [(item["category"], float(item["total"])) for item in categories]
    )


def get_transactions(user_id: int, limit: int = 10000):
    with get_connection() as db:
        rows = db.execute("""
            SELECT id, amount, category, kind, created_at
            FROM transactions
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
        """, (user_id, limit)).fetchall()

    return [dict(row) for row in rows]


def get_user_plan(user_id: int):
    register_user(user_id)

    with get_connection() as db:
        row = db.execute("""
            SELECT plan, plan_expires_at
            FROM users
            WHERE user_id = ?
        """, (user_id,)).fetchone()

    plan = row["plan"] or "free"
    expiry = row["plan_expires_at"]

    if plan != "free" and expiry:
        try:
            expires = datetime.fromisoformat(expiry)

            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)

            if expires <= datetime.now(timezone.utc):
                set_user_plan(user_id, "free", None)
                return "free", None

        except ValueError:
            set_user_plan(user_id, "free", None)
            return "free", None

    return plan, expiry


def set_user_plan(user_id: int, plan: str, days: int | None):
    if plan not in {"free", "premium", "pro"}:
        raise ValueError("Noto‘g‘ri tarif.")

    expiry = None

    if plan != "free":
        if days is None or days <= 0:
            raise ValueError("Tarif muddati musbat kun bo‘lishi kerak.")

        expiry = (
            datetime.now(timezone.utc) + timedelta(days=days)
        ).isoformat(timespec="seconds")

    with get_connection() as db:
        db.execute("""
            INSERT INTO users (user_id, plan, plan_expires_at)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                plan = excluded.plan,
                plan_expires_at = excluded.plan_expires_at
        """, (user_id, plan, expiry))


# ==================================
# TO‘LOV SO‘ROVLARI
# ==================================

def create_payment_request(
    user_id: int,
    plan: str,
    amount: int,
    receipt_file_id: str
):
    if plan not in ("premium", "pro"):
        raise ValueError("Tarif noto‘g‘ri.")

    register_user(user_id)

    with get_connection() as db:
        existing = db.execute("""
            SELECT id
            FROM payment_requests
            WHERE user_id = ?
              AND status = 'pending'
            ORDER BY id DESC
            LIMIT 1
        """, (user_id,)).fetchone()

        if existing:
            return {
                "created": False,
                "payment_id": int(existing["id"])
            }

        cursor = db.execute("""
            INSERT INTO payment_requests
                (user_id, plan, amount, receipt_file_id)
            VALUES (?, ?, ?, ?)
        """, (user_id, plan, amount, receipt_file_id))

        return {
            "created": True,
            "payment_id": int(cursor.lastrowid)
        }


def get_payment_request(payment_id: int):
    with get_connection() as db:
        row = db.execute("""
            SELECT *
            FROM payment_requests
            WHERE id = ?
        """, (payment_id,)).fetchone()

    return dict(row) if row else None


def delete_pending_payment(payment_id: int):
    with get_connection() as db:
        db.execute("""
            DELETE FROM payment_requests
            WHERE id = ?
              AND status = 'pending'
        """, (payment_id,))


def review_payment_request(
    payment_id: int,
    decision: str,
    days: int = 30
):
    if decision not in ("approved", "rejected"):
        raise ValueError("Qaror noto‘g‘ri.")

    with get_connection() as db:
        db.execute("BEGIN IMMEDIATE")

        row = db.execute("""
            SELECT *
            FROM payment_requests
            WHERE id = ?
        """, (payment_id,)).fetchone()

        if not row or row["status"] != "pending":
            return None

        payment = dict(row)

        if decision == "approved":
            expiry = (
                datetime.now(timezone.utc) + timedelta(days=days)
            ).isoformat(timespec="seconds")

            db.execute("""
                INSERT INTO users (user_id, plan, plan_expires_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    plan = excluded.plan,
                    plan_expires_at = excluded.plan_expires_at
            """, (
                payment["user_id"],
                payment["plan"],
                expiry
            ))

        db.execute("""
            UPDATE payment_requests
            SET status = ?,
                reviewed_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND status = 'pending'
        """, (decision, payment_id))

        payment["status"] = decision

        return payment