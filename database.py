"""LifeOS uchun SQLite sinov bazasi va xavfsiz vazifa amallari."""

import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEST_DB_PATH = os.path.join(BASE_DIR, "data", "lifeos_test.db")

SXEMA_SOZLAMALARI = (
    """
    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL CHECK (length(trim(title)) > 0),
        domain TEXT NOT NULL DEFAULT 'Umumiy'
            CHECK (length(trim(domain)) > 0),
        status TEXT NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending', 'done')),
        priority INTEGER NOT NULL DEFAULT 2
            CHECK (priority BETWEEN 1 AND 3),
        deadline TEXT
            CHECK (
                deadline IS NULL OR
                deadline GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
            ),
        created_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        completed_at TEXT,
        CHECK (
            (status = 'pending' AND completed_at IS NULL) OR
            (status = 'done' AND completed_at IS NOT NULL)
        )
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_tasks_status_priority
        ON tasks(status, priority, id)
    """,
    """
    CREATE TABLE IF NOT EXISTS daily_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        note_date TEXT NOT NULL UNIQUE
            CHECK (note_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        content TEXT NOT NULL CHECK (length(trim(content)) > 0),
        created_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        updated_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS daily_plans (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        plan_date TEXT NOT NULL UNIQUE
            CHECK (plan_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        content TEXT NOT NULL CHECK (length(trim(content)) > 0),
        model TEXT,
        created_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        updated_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )
    """,
)


@contextmanager
def db_ulaning(db_path=TEST_DB_PATH):
    """Ulanish ochadi va amallarni commit yoki rollback bilan yakunlaydi."""
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def bazani_yaratish(db_path=TEST_DB_PATH):
    """Jadvallar yo'q bo'lsa yaratadi; mavjud yozuvlarni o'zgartirmaydi."""
    with db_ulaning(db_path) as conn:
        for sql in SXEMA_SOZLAMALARI:
            conn.execute(sql)


def _matnni_tekshirish(qiymat, nom):
    if not isinstance(qiymat, str) or not qiymat.strip():
        raise ValueError(f"{nom} bo'sh bo'lmasligi kerak.")
    return qiymat.strip()


def _sanani_tekshirish(qiymat, nom):
    if qiymat is None:
        return None
    if not isinstance(qiymat, str):
        raise ValueError(f"{nom} YYYY-MM-DD shaklida bo'lishi kerak.")
    try:
        sana = date.fromisoformat(qiymat)
    except ValueError as xato:
        raise ValueError(f"{nom} haqiqiy sana bo'lishi kerak.") from xato
    if sana.isoformat() != qiymat:
        raise ValueError(f"{nom} YYYY-MM-DD shaklida bo'lishi kerak.")
    return qiymat


def vazifa_qoshish(title, domain=None, priority=2, deadline=None, db_path=TEST_DB_PATH):
    title = _matnni_tekshirish(title, "Vazifa nomi")
    deadline = _sanani_tekshirish(deadline, "Vazifa muddati")
    if domain is None:
        domain = "Umumiy"
    else:
        domain = _matnni_tekshirish(domain, "Vazifa sohasi")

    with db_ulaning(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO tasks (title, domain, priority, deadline)
            VALUES (?, ?, ?, ?)
            """,
            (title, domain, priority, deadline),
        )
        return cursor.lastrowid


def vazifani_olish(task_id, db_path=TEST_DB_PATH):
    with db_ulaning(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
        return dict(row) if row is not None else None


def vazifani_yangilash(
    task_id,
    title,
    domain,
    status,
    priority,
    deadline=None,
    db_path=TEST_DB_PATH,
):
    title = _matnni_tekshirish(title, "Vazifa nomi")
    domain = _matnni_tekshirish(domain, "Vazifa sohasi")
    deadline = _sanani_tekshirish(deadline, "Vazifa muddati")
    if status not in ("pending", "done"):
        raise ValueError("Holat faqat pending yoki done bo'lishi mumkin.")

    with db_ulaning(db_path) as conn:
        oldingi = conn.execute(
            "SELECT status, completed_at FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
        if oldingi is None:
            return False

        if status == "done":
            if oldingi["status"] == "done" and oldingi["completed_at"]:
                completed_at = oldingi["completed_at"]
            else:
                completed_at = (
                    datetime.now(timezone.utc)
                    .isoformat(timespec="milliseconds")
                    .replace("+00:00", "Z")
                )
        else:
            completed_at = None

        cursor = conn.execute(
            """
            UPDATE tasks
            SET title = ?, domain = ?, status = ?, priority = ?,
                deadline = ?, completed_at = ?
            WHERE id = ?
            """,
            (title, domain, status, priority, deadline, completed_at, task_id),
        )
        return cursor.rowcount == 1


def vazifani_ochirish(task_id, db_path=TEST_DB_PATH):
    with db_ulaning(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM tasks WHERE id = ?",
            (task_id,),
        )
        return cursor.rowcount == 1


if __name__ == "__main__":
    bazani_yaratish()
    print(f"Sinov bazasi tayyor: {TEST_DB_PATH}")
