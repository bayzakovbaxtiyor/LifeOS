"""LifeOS SQLite ulanishlari va barcha vazifa ma'lumotlari amallari."""

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_SOZLANGAN_BAZA_YOLI = os.getenv("LIFEOS_DB_PATH", "").strip()
DB_PATH = (
    os.path.abspath(os.path.join(BASE_DIR, _SOZLANGAN_BAZA_YOLI))
    if _SOZLANGAN_BAZA_YOLI
    else os.path.join(BASE_DIR, "data", "lifeos.db")
)
TEST_DB_PATH = os.path.join(BASE_DIR, "data", "lifeos_test.db")
ULANISH_VAQTI = 5.0
KUTISH_VAQTI_MS = 5000
_UNSET = object()


class DatabaseError(Exception):
    """Ma'lumotlar bazasi amallarining umumiy, tushunarli xatosi."""


class DatabaseLockedError(DatabaseError):
    """Baza boshqa amal bilan band bo'lganda qaytariladi."""


class DatabasePathError(DatabaseError):
    """Baza faylini ochish yoki yozishda manzil xatosi bo'lganda qaytariladi."""


class DatabaseConstraintError(DatabaseError):
    """Ma'lumotlar jadval qoidalariga mos bo'lmaganda qaytariladi."""


class DatabaseOperationError(DatabaseError):
    """SQLite amali kutilmagan xato bilan tugaganda qaytariladi."""


class MigrationConflictError(DatabaseError):
    """Migratsiya manbasi yoki avvalgi natijasi mos kelmaganda qaytariladi."""


class ScheduleConflictError(DatabaseError):
    """Vaqt bloki dars yoki boshqa band vaqt bilan kesishganda qaytariladi."""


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
    """
    CREATE TABLE IF NOT EXISTS weekly_reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        week_start TEXT NOT NULL
            CHECK (week_start GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        week_end TEXT NOT NULL
            CHECK (week_end GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        answers_json TEXT NOT NULL,
        ai_summary TEXT NOT NULL CHECK (length(trim(ai_summary)) > 0),
        status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'confirmed')),
        created_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        updated_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        CHECK (week_start <= week_end),
        UNIQUE (week_start, week_end)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reminder_settings (
        user_id INTEGER PRIMARY KEY CHECK (user_id > 0),
        enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
        updated_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reminder_log (
        user_id INTEGER NOT NULL CHECK (user_id > 0),
        reminder_date TEXT NOT NULL
            CHECK (reminder_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
        status TEXT NOT NULL CHECK (status IN ('sending', 'sent', 'failed')),
        attempted_at TEXT NOT NULL DEFAULT
            (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        finished_at TEXT,
        error_type TEXT,
        PRIMARY KEY (user_id, reminder_date)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS migration_log (
        source_path TEXT PRIMARY KEY,
        source_sha256 TEXT NOT NULL,
        imported_count INTEGER NOT NULL CHECK (imported_count >= 0),
        task_ids_json TEXT NOT NULL,
        migrated_at TEXT NOT NULL
    )
    """,
)


MIGRATSIYA_JADVALI_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
)
"""

AKADEMIK_MIGRATSIYALAR = (
    (
        1,
        "universitet_jadvali_va_muddatlar",
        (
            """
            CREATE TABLE IF NOT EXISTS class_schedule (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                weekday INTEGER NOT NULL CHECK (weekday BETWEEN 1 AND 7),
                start_time TEXT NOT NULL CHECK (
                    start_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    start_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                end_time TEXT NOT NULL CHECK (
                    end_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    end_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                subject TEXT NOT NULL CHECK (length(trim(subject)) > 0),
                lesson_type TEXT NOT NULL CHECK (length(trim(lesson_type)) > 0),
                room TEXT,
                valid_from TEXT NOT NULL
                    CHECK (valid_from GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
                valid_until TEXT
                    CHECK (valid_until IS NULL OR valid_until GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
                source TEXT NOT NULL DEFAULT 'manual' CHECK (length(trim(source)) > 0),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                CHECK (start_time < end_time),
                CHECK (valid_until IS NULL OR valid_from <= valid_until)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_class_schedule_day_time ON class_schedule(weekday, start_time, id)",
            """
            CREATE TABLE IF NOT EXISTS academic_deadlines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject TEXT NOT NULL CHECK (length(trim(subject)) > 0),
                title TEXT NOT NULL CHECK (length(trim(title)) > 0),
                due_date TEXT NOT NULL
                    CHECK (due_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
                due_time TEXT CHECK (
                    due_time IS NULL OR
                    due_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    due_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done')),
                source TEXT NOT NULL DEFAULT 'manual' CHECK (length(trim(source)) > 0),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                completed_at TEXT,
                CHECK (
                    (status = 'pending' AND completed_at IS NULL) OR
                    (status = 'done' AND completed_at IS NOT NULL)
                )
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_academic_deadlines_status_date ON academic_deadlines(status, due_date, due_time, id)",
            """
            CREATE TABLE IF NOT EXISTS exam_prep_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject TEXT NOT NULL CHECK (length(trim(subject)) > 0),
                topic TEXT NOT NULL CHECK (length(trim(topic)) > 0),
                target_date TEXT CHECK (
                    target_date IS NULL OR target_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                ),
                planned_minutes INTEGER NOT NULL DEFAULT 30 CHECK (planned_minutes BETWEEN 1 AND 1440),
                academic_deadline_id INTEGER REFERENCES academic_deadlines(id) ON DELETE SET NULL,
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done')),
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                completed_at TEXT,
                CHECK (
                    (status = 'pending' AND completed_at IS NULL) OR
                    (status = 'done' AND completed_at IS NOT NULL)
                )
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_exam_prep_status_date ON exam_prep_items(status, target_date, id)",
        ),
    ),
    (
        2,
        "hemis_manbali_va_sinxron_holati",
        (
            "ALTER TABLE class_schedule ADD COLUMN source_key TEXT",
            "ALTER TABLE class_schedule ADD COLUMN source_record_key TEXT",
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_class_schedule_source_identity
            ON class_schedule(source_key, source_record_key)
            WHERE source_key IS NOT NULL AND source_record_key IS NOT NULL
            """,
            "ALTER TABLE academic_deadlines ADD COLUMN source_key TEXT",
            "ALTER TABLE academic_deadlines ADD COLUMN source_record_key TEXT",
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_academic_deadline_source_identity
            ON academic_deadlines(source_key, source_record_key)
            WHERE source_key IS NOT NULL AND source_record_key IS NOT NULL
            """,
            """
            CREATE TABLE IF NOT EXISTS academic_sync_state (
                source_key TEXT PRIMARY KEY,
                source_name TEXT NOT NULL CHECK (length(trim(source_name)) > 0),
                source_format TEXT NOT NULL CHECK (length(trim(source_format)) > 0),
                live_check_status TEXT NOT NULL DEFAULT 'not_tested'
                    CHECK (live_check_status IN ('not_tested', 'verified', 'failed')),
                last_success_at TEXT NOT NULL,
                schedule_added INTEGER NOT NULL DEFAULT 0 CHECK (schedule_added >= 0),
                schedule_updated INTEGER NOT NULL DEFAULT 0 CHECK (schedule_updated >= 0),
                schedule_unchanged INTEGER NOT NULL DEFAULT 0 CHECK (schedule_unchanged >= 0),
                deadlines_added INTEGER NOT NULL DEFAULT 0 CHECK (deadlines_added >= 0),
                deadlines_updated INTEGER NOT NULL DEFAULT 0 CHECK (deadlines_updated >= 0),
                deadlines_unchanged INTEGER NOT NULL DEFAULT 0 CHECK (deadlines_unchanged >= 0)
            )
            """,
        ),
    ),
    (
        3,
        "vaqt_bloklari_va_band_vaqtlar",
        (
            """
            CREATE TABLE IF NOT EXISTS busy_intervals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                busy_date TEXT NOT NULL
                    CHECK (busy_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
                start_time TEXT NOT NULL CHECK (
                    start_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    start_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                end_time TEXT NOT NULL CHECK (
                    end_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    end_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                title TEXT NOT NULL CHECK (length(trim(title)) > 0),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                CHECK (start_time < end_time)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_busy_intervals_date_time ON busy_intervals(busy_date, start_time, end_time)",
            """
            CREATE TABLE IF NOT EXISTS daily_plan_blocks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                daily_plan_id INTEGER NOT NULL REFERENCES daily_plans(id) ON DELETE CASCADE,
                task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
                task_title TEXT NOT NULL CHECK (length(trim(task_title)) > 0),
                start_time TEXT NOT NULL CHECK (
                    start_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    start_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                end_time TEXT NOT NULL CHECK (
                    end_time GLOB '[0-1][0-9]:[0-5][0-9]' OR
                    end_time GLOB '2[0-3]:[0-5][0-9]'
                ),
                duration_minutes INTEGER NOT NULL CHECK (duration_minutes BETWEEN 1 AND 1440),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                CHECK (start_time < end_time)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_daily_plan_blocks_plan_time ON daily_plan_blocks(daily_plan_id, start_time, end_time)",
        ),
    ),
    (
        4,
        "imtihon_baholari_va_ai_togaragi_qaydlar",
        (
            """
            CREATE TABLE IF NOT EXISTS exam_prep_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject TEXT NOT NULL CHECK (length(trim(subject)) > 0),
                topic TEXT NOT NULL CHECK (length(trim(topic)) > 0),
                target_date TEXT,
                planned_minutes INTEGER NOT NULL DEFAULT 30 CHECK (planned_minutes BETWEEN 1 AND 1440),
                academic_deadline_id INTEGER REFERENCES academic_deadlines(id) ON DELETE SET NULL,
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'done')),
                notes TEXT,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
                completed_at TEXT
            )
            """,
            "ALTER TABLE exam_prep_items ADD COLUMN exam_date TEXT CHECK (exam_date IS NULL OR exam_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]')",
            "ALTER TABLE exam_prep_items ADD COLUMN mastery_score INTEGER NOT NULL DEFAULT 0 CHECK (mastery_score BETWEEN 0 AND 100)",
            "UPDATE exam_prep_items SET exam_date = target_date WHERE exam_date IS NULL",
            "CREATE INDEX IF NOT EXISTS idx_exam_prep_exam_date ON exam_prep_items(exam_date, status, id)",
            """
            CREATE TABLE IF NOT EXISTS ai_club_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL CHECK (length(trim(topic)) > 0),
                content TEXT NOT NULL CHECK (length(trim(content)) > 0),
                created_at TEXT NOT NULL DEFAULT
                    (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_ai_club_notes_created ON ai_club_notes(created_at, id)",
        ),
    ),
)


def _sqlite_xatosini_tarjima_qilish(xato):
    matn = str(xato).lower()
    if "locked" in matn or "busy" in matn:
        raise DatabaseLockedError(
            "Ma'lumotlar bazasi hozir band. Bir necha soniyadan keyin qayta urinib ko'ring."
        ) from xato
    if any(ibora in matn for ibora in ("unable to open database file", "readonly", "permission denied")):
        raise DatabasePathError(
            "Baza faylini ochib yoki yozib bo'lmadi. data papkasi va disk ruxsatini tekshiring."
        ) from xato
    if isinstance(xato, sqlite3.IntegrityError):
        raise DatabaseConstraintError(
            "Kiritilgan ma'lumotlar jadval qoidalariga mos kelmadi. Qiymatlarni tekshiring."
        ) from xato
    raise DatabaseOperationError(
        "Ma'lumotlar bazasi amalini bajarib bo'lmadi. Qayta urinib ko'ring."
    ) from xato


@contextmanager
def connection_manager(db_path=DB_PATH):
    """Ulanishni ochadi, tranzaksiyani yakunlaydi va ulanishni yopadi."""
    conn = None
    try:
        db_path = os.fspath(db_path)
        papka = os.path.dirname(os.path.abspath(db_path))
        os.makedirs(papka, exist_ok=True)
        conn = sqlite3.connect(db_path, timeout=ULANISH_VAQTI)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(f"PRAGMA busy_timeout = {KUTISH_VAQTI_MS}")
        try:
            with conn:
                yield conn
        except sqlite3.Error as xato:
            _sqlite_xatosini_tarjima_qilish(xato)
    except DatabaseError:
        raise
    except (OSError, TypeError, ValueError) as xato:
        raise DatabasePathError(
            "Baza fayli manziliga kira olmadim. data papkasi va disk ruxsatini tekshiring."
        ) from xato
    except sqlite3.Error as xato:
        _sqlite_xatosini_tarjima_qilish(xato)
    finally:
        if conn is not None:
            conn.close()


def initialize_database(db_path=DB_PATH):
    """Bazaviy sxemani va versiyalangan, takror bajariladigan migratsiyalarni qo'llaydi."""
    with connection_manager(db_path) as conn:
        for sql in SXEMA_SOZLAMALARI:
            conn.execute(sql)
        conn.execute(MIGRATSIYA_JADVALI_SQL)
        conn.commit()
        for version, nom, sql_bolaklari in AKADEMIK_MIGRATSIYALAR:
            bor = conn.execute(
                "SELECT 1 FROM schema_migrations WHERE version = ?",
                (version,),
            ).fetchone()
            if bor is not None:
                continue
            conn.execute("BEGIN IMMEDIATE")
            bor = conn.execute(
                "SELECT 1 FROM schema_migrations WHERE version = ?",
                (version,),
            ).fetchone()
            if bor is not None:
                continue
            for sql in sql_bolaklari:
                conn.execute(sql)
            conn.execute(
                "INSERT INTO schema_migrations (version, name) VALUES (?, ?)",
                (version, nom),
            )
            conn.commit()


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


def _ustuvorlikni_tekshirish(priority):
    if isinstance(priority, bool) or not isinstance(priority, int) or priority not in (1, 2, 3):
        raise ValueError("Ustuvorlik 1, 2 yoki 3 bo'lishi kerak.")
    return priority


def _holatni_tekshirish(status):
    if status not in ("pending", "done"):
        raise ValueError("Holat faqat pending yoki done bo'lishi mumkin.")
    return status


def _imtihon_bahosini_tekshirish(baho):
    if isinstance(baho, bool) or not isinstance(baho, int) or not 0 <= baho <= 100:
        raise ValueError("O'zlashtirish bahosi 0 dan 100 gacha butun son bo'lishi kerak.")
    return baho


def _normallashtirish(matn):
    return " ".join(matn.casefold().split())


def _takror_vazifani_topish(conn, title, domain, bundan_tashqari_id=None):
    qatorlar = conn.execute(
        "SELECT id, title, domain FROM tasks WHERE status = ?",
        ("pending",),
    ).fetchall()
    title_key = _normallashtirish(title)
    domain_key = _normallashtirish(domain)
    for qator in qatorlar:
        if bundan_tashqari_id is not None and qator["id"] == bundan_tashqari_id:
            continue
        if (
            _normallashtirish(qator["title"]) == title_key
            and _normallashtirish(qator["domain"]) == domain_key
        ):
            return qator
    return None


def add_task(title, domain="Umumiy", priority=2, deadline=None, db_path=DB_PATH):
    initialize_database(db_path)
    title = _matnni_tekshirish(title, "Vazifa nomi")
    domain = "Umumiy" if domain is None else _matnni_tekshirish(domain, "Vazifa sohasi")
    priority = _ustuvorlikni_tekshirish(priority)
    deadline = _sanani_tekshirish(deadline, "Vazifa muddati")

    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        if _takror_vazifani_topish(conn, title, domain):
            raise DatabaseConstraintError(
                "Shu nom va sohada bajarilmagan vazifa bor. Avval mavjud vazifani tekshiring."
            )
        cursor = conn.execute(
            "INSERT INTO tasks (title, domain, priority, deadline) VALUES (?, ?, ?, ?)",
            (title, domain, priority, deadline),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return dict(row)


def get_tasks(status=None, db_path=DB_PATH, domain=None):
    initialize_database(db_path)
    shartlar = []
    qiymatlar = []
    if status is not None:
        _holatni_tekshirish(status)
        shartlar.append("status = ?")
        qiymatlar.append(status)
    if domain is not None:
        domain = _matnni_tekshirish(domain, "Vazifa sohasi")
        shartlar.append("lower(trim(domain)) = lower(?)")
        qiymatlar.append(domain)
    sql = "SELECT * FROM tasks"
    if shartlar:
        sql += " WHERE " + " AND ".join(shartlar)
    sql += " ORDER BY id"
    with connection_manager(db_path) as conn:
        return [dict(row) for row in conn.execute(sql, tuple(qiymatlar)).fetchall()]


def get_task_progress(db_path=DB_PATH):
    """Vazifalarning umumiy, bajarilgan va bajarilmagan sonini qaytaradi."""
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                count(*) AS total,
                coalesce(sum(CASE WHEN status = 'done' THEN 1 ELSE 0 END), 0) AS done
            FROM tasks
            """
        ).fetchone()

    total = int(row["total"])
    done = int(row["done"])
    pending = total - done
    percent = round(done / total * 100, 1) if total else 0.0
    return {
        "total": total,
        "done": done,
        "pending": pending,
        "percent": percent,
    }


def get_task(task_id, db_path=DB_PATH):
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row) if row is not None else None


def complete_task(task_id, db_path=DB_PATH):
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        oldingi = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if oldingi is None:
            return None
        if oldingi["status"] == "done":
            return dict(oldingi)
        completed_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        conn.execute(
            "UPDATE tasks SET status = ?, completed_at = ? WHERE id = ?",
            ("done", completed_at, task_id),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row)


def toggle_task_status(task_id, db_path=DB_PATH):
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        oldingi = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if oldingi is None:
            return None
        if oldingi["status"] == "done":
            yangi_holat = "pending"
            completed_at = None
        else:
            yangi_holat = "done"
            completed_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        conn.execute(
            "UPDATE tasks SET status = ?, completed_at = ? WHERE id = ?",
            (yangi_holat, completed_at, task_id),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row)


def update_task(
    task_id,
    title=None,
    domain=None,
    status=None,
    priority=None,
    deadline=_UNSET,
    db_path=DB_PATH,
):
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        oldingi = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if oldingi is None:
            return None

        yangi_title = oldingi["title"] if title is None else _matnni_tekshirish(title, "Vazifa nomi")
        yangi_domain = oldingi["domain"] if domain is None else _matnni_tekshirish(domain, "Vazifa sohasi")
        yangi_status = oldingi["status"] if status is None else _holatni_tekshirish(status)
        yangi_priority = oldingi["priority"] if priority is None else _ustuvorlikni_tekshirish(priority)
        yangi_deadline = oldingi["deadline"] if deadline is _UNSET else _sanani_tekshirish(deadline, "Vazifa muddati")

        if yangi_status == "pending" and _takror_vazifani_topish(
            conn, yangi_title, yangi_domain, bundan_tashqari_id=task_id
        ):
            raise DatabaseConstraintError(
                "Shu nom va sohada bajarilmagan vazifa bor. Avval mavjud vazifani tekshiring."
            )

        if yangi_status == "done":
            completed_at = oldingi["completed_at"] or datetime.now(timezone.utc).isoformat(
                timespec="milliseconds"
            ).replace("+00:00", "Z")
        else:
            completed_at = None

        conn.execute(
            """
            UPDATE tasks
            SET title = ?, domain = ?, status = ?, priority = ?,
                deadline = ?, completed_at = ?
            WHERE id = ?
            """,
            (yangi_title, yangi_domain, yangi_status, yangi_priority, yangi_deadline, completed_at, task_id),
        )
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row)


def delete_task(task_id, db_path=DB_PATH):
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return dict(row)


_AKADEMIK_VAQT_SHAKLI = re.compile(r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")


def _akademik_idni_tekshirish(yozuv_id, nom="ID"):
    if isinstance(yozuv_id, bool) or not isinstance(yozuv_id, int) or yozuv_id < 1:
        raise ValueError(f"{nom} musbat butun son bo'lishi kerak.")
    return yozuv_id


def _akademik_vaqtni_tekshirish(qiymat, nom, ixtiyoriy=False):
    if qiymat is None and ixtiyoriy:
        return None
    if not isinstance(qiymat, str) or not _AKADEMIK_VAQT_SHAKLI.fullmatch(qiymat):
        raise ValueError(f"{nom} HH:MM shaklida bo'lishi kerak.")
    return qiymat


def _ixtiyoriy_matnni_tekshirish(qiymat, nom):
    if qiymat is None:
        return None
    if not isinstance(qiymat, str):
        raise ValueError(f"{nom} matn bo'lishi kerak.")
    qiymat = qiymat.strip()
    return qiymat or None


def _akademik_holatni_tekshirish(holat):
    if holat not in ("pending", "done"):
        raise ValueError("Holat pending yoki done bo'lishi kerak.")
    return holat


def add_class_schedule(
    weekday,
    start_time,
    end_time,
    subject,
    lesson_type,
    room=None,
    valid_from=None,
    valid_until=None,
    source="manual",
    db_path=DB_PATH,
):
    """Hafta kunidagi darsni qo'shadi; hafta kuni 1 dushanbadan boshlanadi."""
    if isinstance(weekday, bool) or not isinstance(weekday, int) or not 1 <= weekday <= 7:
        raise ValueError("Hafta kuni 1 dan 7 gacha bo'lishi kerak; 1 dushanba.")
    start_time = _akademik_vaqtni_tekshirish(start_time, "Boshlanish vaqti")
    end_time = _akademik_vaqtni_tekshirish(end_time, "Tugash vaqti")
    if start_time >= end_time:
        raise ValueError("Dars tugash vaqti boshlanish vaqtidan keyin bo'lishi kerak.")
    subject = _matnni_tekshirish(subject, "Fan nomi")
    lesson_type = _matnni_tekshirish(lesson_type, "Dars turi")
    room = _ixtiyoriy_matnni_tekshirish(room, "Xona")
    valid_from = _sanani_tekshirish(valid_from or _bugungi_sana_toshkent(), "Amal qilish boshlanish sanasi")
    valid_until = _sanani_tekshirish(valid_until, "Amal qilish tugash sanasi")
    if valid_until and valid_from > valid_until:
        raise ValueError("Amal qilish tugash sanasi boshlanish sanasidan oldin bo'lmasligi kerak.")
    source = _matnni_tekshirish(source, "Manba")

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            """
            INSERT INTO class_schedule (
                weekday, start_time, end_time, subject, lesson_type, room,
                valid_from, valid_until, source
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (weekday, start_time, end_time, subject, lesson_type, room,
             valid_from, valid_until, source),
        )
        row = conn.execute(
            "SELECT * FROM class_schedule WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return dict(row)


def get_class_schedule(weekday=None, on_date=None, db_path=DB_PATH):
    """Berilgan mahalliy sana uchun darslarni boshlanish vaqtida tartiblaydi."""
    on_date = _sanani_tekshirish(on_date or _bugungi_sana_toshkent(), "Jadval sanasi")
    sana_kuni = date.fromisoformat(on_date).isoweekday()
    if weekday is None:
        weekday = sana_kuni
    elif isinstance(weekday, bool) or not isinstance(weekday, int) or not 1 <= weekday <= 7:
        raise ValueError("Hafta kuni 1 dan 7 gacha bo'lishi kerak; 1 dushanba.")
    elif weekday != sana_kuni:
        raise ValueError("Hafta kuni ko'rsatilgan sanaga mos kelishi kerak.")

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM class_schedule
            WHERE weekday = ? AND valid_from <= ?
              AND (valid_until IS NULL OR valid_until >= ?)
            ORDER BY start_time, end_time, id
            """,
            (weekday, on_date, on_date),
        ).fetchall()
        return [dict(row) for row in rows]


def get_class_schedule_item(class_id, db_path=DB_PATH):
    class_id = _akademik_idni_tekshirish(class_id, "Dars ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute("SELECT * FROM class_schedule WHERE id = ?", (class_id,)).fetchone()
        return dict(row) if row is not None else None


def update_class_schedule(
    class_id,
    weekday=_UNSET,
    start_time=_UNSET,
    end_time=_UNSET,
    subject=_UNSET,
    lesson_type=_UNSET,
    room=_UNSET,
    valid_from=_UNSET,
    valid_until=_UNSET,
    source=_UNSET,
    db_path=DB_PATH,
):
    class_id = _akademik_idni_tekshirish(class_id, "Dars ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT * FROM class_schedule WHERE id = ?", (class_id,)).fetchone()
        if old is None:
            return None
        weekday = old["weekday"] if weekday is _UNSET else weekday
        start_time = old["start_time"] if start_time is _UNSET else start_time
        end_time = old["end_time"] if end_time is _UNSET else end_time
        subject = old["subject"] if subject is _UNSET else _matnni_tekshirish(subject, "Fan nomi")
        lesson_type = old["lesson_type"] if lesson_type is _UNSET else _matnni_tekshirish(lesson_type, "Dars turi")
        room = old["room"] if room is _UNSET else _ixtiyoriy_matnni_tekshirish(room, "Xona")
        valid_from = old["valid_from"] if valid_from is _UNSET else valid_from
        valid_until = old["valid_until"] if valid_until is _UNSET else valid_until
        source = old["source"] if source is _UNSET else _matnni_tekshirish(source, "Manba")
        if isinstance(weekday, bool) or not isinstance(weekday, int) or not 1 <= weekday <= 7:
            raise ValueError("Hafta kuni 1 dan 7 gacha bo'lishi kerak; 1 dushanba.")
        start_time = _akademik_vaqtni_tekshirish(start_time, "Boshlanish vaqti")
        end_time = _akademik_vaqtni_tekshirish(end_time, "Tugash vaqti")
        if start_time >= end_time:
            raise ValueError("Dars tugash vaqti boshlanish vaqtidan keyin bo'lishi kerak.")
        valid_from = _sanani_tekshirish(valid_from, "Amal qilish boshlanish sanasi")
        if valid_from is None:
            raise ValueError("Amal qilish boshlanish sanasi bo'sh bo'lmasligi kerak.")
        valid_until = _sanani_tekshirish(valid_until, "Amal qilish tugash sanasi")
        if valid_until and valid_from > valid_until:
            raise ValueError("Amal qilish tugash sanasi boshlanish sanasidan oldin bo'lmasligi kerak.")
        conn.execute(
            """
            UPDATE class_schedule SET weekday = ?, start_time = ?, end_time = ?,
                subject = ?, lesson_type = ?, room = ?, valid_from = ?,
                valid_until = ?, source = ? WHERE id = ?
            """,
            (weekday, start_time, end_time, subject, lesson_type, room,
             valid_from, valid_until, source, class_id),
        )
        row = conn.execute("SELECT * FROM class_schedule WHERE id = ?", (class_id,)).fetchone()
        return dict(row)


def delete_class_schedule(class_id, db_path=DB_PATH):
    class_id = _akademik_idni_tekshirish(class_id, "Dars ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM class_schedule WHERE id = ?", (class_id,)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM class_schedule WHERE id = ?", (class_id,))
        return dict(row)


def import_academic_records(
    source_key,
    source_name,
    source_format,
    schedule,
    deadlines,
    db_path=DB_PATH,
):
    """Barcha tekshirilgan import qatorlarini bitta tranzaksiyada yangilaydi."""
    source_key = _matnni_tekshirish(source_key, "Manba kaliti")
    source_name = _matnni_tekshirish(source_name, "Manba nomi")
    source_format = _matnni_tekshirish(source_format, "Manba formati")
    schedule = list(schedule)
    deadlines = list(deadlines)

    for dars in schedule:
        dars["weekday"] = dars.get("weekday")
        if isinstance(dars["weekday"], bool) or not isinstance(dars["weekday"], int) or not 1 <= dars["weekday"] <= 7:
            raise ValueError("Importdagi hafta kuni 1 dan 7 gacha bo'lishi kerak.")
        dars["start_time"] = _akademik_vaqtni_tekshirish(dars.get("start_time"), "Boshlanish vaqti")
        dars["end_time"] = _akademik_vaqtni_tekshirish(dars.get("end_time"), "Tugash vaqti")
        if dars["start_time"] >= dars["end_time"]:
            raise ValueError("Importdagi dars tugash vaqti boshlanish vaqtidan keyin bo'lishi kerak.")
        dars["subject"] = _matnni_tekshirish(dars.get("subject"), "Fan nomi")
        dars["lesson_type"] = _matnni_tekshirish(dars.get("lesson_type"), "Dars turi")
        dars["room"] = _ixtiyoriy_matnni_tekshirish(dars.get("room"), "Xona")
        dars["valid_from"] = _sanani_tekshirish(dars.get("valid_from"), "Amal qilish boshlanish sanasi")
        dars["valid_until"] = _sanani_tekshirish(dars.get("valid_until"), "Amal qilish tugash sanasi")
        if dars["valid_from"] is None:
            raise ValueError("Importdagi amal qilish boshlanish sanasi bo'sh bo'lmasligi kerak.")
        if dars["valid_until"] and dars["valid_from"] > dars["valid_until"]:
            raise ValueError("Importdagi amal qilish sanalari mos emas.")
        dars["source_record_key"] = _matnni_tekshirish(dars.get("source_record_key"), "Manba yozuvi kaliti")

    for muddat in deadlines:
        muddat["subject"] = _matnni_tekshirish(muddat.get("subject"), "Fan nomi")
        muddat["title"] = _matnni_tekshirish(muddat.get("title"), "Topshiriq nomi")
        muddat["due_date"] = _sanani_tekshirish(muddat.get("due_date"), "Muddat sanasi")
        if muddat["due_date"] is None:
            raise ValueError("Importdagi topshiriq sanasi bo'sh bo'lmasligi kerak.")
        muddat["due_time"] = _akademik_vaqtni_tekshirish(
            muddat.get("due_time"), "Muddat vaqti", ixtiyoriy=True
        )
        muddat["source_record_key"] = _matnni_tekshirish(
            muddat.get("source_record_key"), "Manba yozuvi kaliti"
        )

    kalitlar = [
        ("dars", qator["source_record_key"]) for qator in schedule
    ] + [
        ("muddat", qator["source_record_key"]) for qator in deadlines
    ]
    if len(kalitlar) != len(set(kalitlar)):
        raise ValueError("Import ichida takrorlangan manba yozuvi kaliti bor.")

    natija = {
        "schedule_added": 0,
        "schedule_updated": 0,
        "schedule_unchanged": 0,
        "deadlines_added": 0,
        "deadlines_updated": 0,
        "deadlines_unchanged": 0,
    }
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        for dars in schedule:
            manba_qatori = conn.execute(
                """
                SELECT * FROM class_schedule
                WHERE source_key = ? AND source_record_key = ?
                """,
                (source_key, dars["source_record_key"]),
            ).fetchone()
            maydonlar = (
                dars["weekday"], dars["start_time"], dars["end_time"],
                dars["subject"], dars["lesson_type"], dars["room"],
                dars["valid_from"], dars["valid_until"], source_name,
            )
            if manba_qatori is None:
                conn.execute(
                    """
                    INSERT INTO class_schedule (
                        weekday, start_time, end_time, subject, lesson_type, room,
                        valid_from, valid_until, source, source_key, source_record_key
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*maydonlar, source_key, dars["source_record_key"]),
                )
                natija["schedule_added"] += 1
            elif maydonlar == tuple(
                manba_qatori[k] for k in (
                    "weekday", "start_time", "end_time", "subject", "lesson_type",
                    "room", "valid_from", "valid_until", "source",
                )
            ):
                natija["schedule_unchanged"] += 1
            else:
                conn.execute(
                    """
                    UPDATE class_schedule SET weekday = ?, start_time = ?,
                        end_time = ?, subject = ?, lesson_type = ?, room = ?,
                        valid_from = ?, valid_until = ?, source = ?
                    WHERE id = ?
                    """,
                    (*maydonlar, manba_qatori["id"]),
                )
                natija["schedule_updated"] += 1

        for muddat in deadlines:
            manba_qatori = conn.execute(
                """
                SELECT * FROM academic_deadlines
                WHERE source_key = ? AND source_record_key = ?
                """,
                (source_key, muddat["source_record_key"]),
            ).fetchone()
            maydonlar = (
                muddat["subject"], muddat["title"], muddat["due_date"],
                muddat["due_time"], source_name,
            )
            if manba_qatori is None:
                conn.execute(
                    """
                    INSERT INTO academic_deadlines (
                        subject, title, due_date, due_time, source,
                        source_key, source_record_key
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*maydonlar, source_key, muddat["source_record_key"]),
                )
                natija["deadlines_added"] += 1
            elif maydonlar == tuple(
                manba_qatori[k] for k in (
                    "subject", "title", "due_date", "due_time", "source",
                )
            ):
                natija["deadlines_unchanged"] += 1
            else:
                conn.execute(
                    """
                    UPDATE academic_deadlines SET subject = ?, title = ?,
                        due_date = ?, due_time = ?, source = ?
                    WHERE id = ?
                    """,
                    (*maydonlar, manba_qatori["id"]),
                )
                natija["deadlines_updated"] += 1

        oxirgi_sync = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        conn.execute(
            """
            INSERT INTO academic_sync_state (
                source_key, source_name, source_format, last_success_at,
                schedule_added, schedule_updated, schedule_unchanged,
                deadlines_added, deadlines_updated, deadlines_unchanged
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_key) DO UPDATE SET
                source_name = excluded.source_name,
                source_format = excluded.source_format,
                last_success_at = excluded.last_success_at,
                schedule_added = excluded.schedule_added,
                schedule_updated = excluded.schedule_updated,
                schedule_unchanged = excluded.schedule_unchanged,
                deadlines_added = excluded.deadlines_added,
                deadlines_updated = excluded.deadlines_updated,
                deadlines_unchanged = excluded.deadlines_unchanged
            """,
            (
                source_key, source_name, source_format, oxirgi_sync,
                natija["schedule_added"], natija["schedule_updated"],
                natija["schedule_unchanged"], natija["deadlines_added"],
                natija["deadlines_updated"], natija["deadlines_unchanged"],
            ),
        )
        natija["source_key"] = source_key
        natija["source_name"] = source_name
        natija["source_format"] = source_format
        natija["last_success_at"] = oxirgi_sync
        natija["live_check_status"] = "not_tested"
        return natija


def get_latest_academic_sync(db_path=DB_PATH):
    """Eng oxirgi muvaffaqiyatli akademik import holatini oladi."""
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        qator = conn.execute(
            """
            SELECT * FROM academic_sync_state
            ORDER BY last_success_at DESC, source_key
            LIMIT 1
            """
        ).fetchone()
        return dict(qator) if qator is not None else None


def set_academic_live_check_status(source_key, status, db_path=DB_PATH):
    """Saqlangan jadval manbasining jonli ulanish holatini yangilaydi."""
    source_key = _matnni_tekshirish(source_key, "Manba kaliti")
    if status not in {"not_tested", "verified", "failed"}:
        raise ValueError("Jonli tekshiruv holati not_tested, verified yoki failed bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            "UPDATE academic_sync_state SET live_check_status = ? WHERE source_key = ?",
            (status, source_key),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT * FROM academic_sync_state WHERE source_key = ?", (source_key,)
        ).fetchone()
        return dict(row)


def add_academic_deadline(
    subject, title, due_date, due_time=None, source="manual", db_path=DB_PATH
):
    subject = _matnni_tekshirish(subject, "Fan nomi")
    title = _matnni_tekshirish(title, "Topshiriq nomi")
    due_date = _sanani_tekshirish(due_date, "Muddat sanasi")
    if due_date is None:
        raise ValueError("Muddat sanasi bo'sh bo'lmasligi kerak.")
    due_time = _akademik_vaqtni_tekshirish(due_time, "Muddat vaqti", ixtiyoriy=True)
    source = _matnni_tekshirish(source, "Manba")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            """
            INSERT INTO academic_deadlines (subject, title, due_date, due_time, source)
            VALUES (?, ?, ?, ?, ?)
            """,
            (subject, title, due_date, due_time, source),
        )
        row = conn.execute(
            "SELECT * FROM academic_deadlines WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return dict(row)


def get_academic_deadlines(status="pending", start_date=None, end_date=None, db_path=DB_PATH):
    if status is not None:
        _akademik_holatni_tekshirish(status)
    start_date = _sanani_tekshirish(start_date, "Boshlanish sanasi")
    end_date = _sanani_tekshirish(end_date, "Tugash sanasi")
    if start_date and end_date and start_date > end_date:
        raise ValueError("Boshlanish sanasi tugash sanasidan keyin bo'lmasligi kerak.")
    filters = []
    values = []
    if status is not None:
        filters.append("status = ?")
        values.append(status)
    if start_date:
        filters.append("due_date >= ?")
        values.append(start_date)
    if end_date:
        filters.append("due_date <= ?")
        values.append(end_date)
    sql = "SELECT * FROM academic_deadlines"
    if filters:
        sql += " WHERE " + " AND ".join(filters)
    sql += " ORDER BY due_date, CASE WHEN due_time IS NULL THEN 1 ELSE 0 END, due_time, id"
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        return [dict(row) for row in conn.execute(sql, tuple(values)).fetchall()]


def get_academic_deadline(deadline_id, db_path=DB_PATH):
    deadline_id = _akademik_idni_tekshirish(deadline_id, "Muddat ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute("SELECT * FROM academic_deadlines WHERE id = ?", (deadline_id,)).fetchone()
        return dict(row) if row is not None else None


def update_academic_deadline(
    deadline_id,
    subject=_UNSET,
    title=_UNSET,
    due_date=_UNSET,
    due_time=_UNSET,
    source=_UNSET,
    status=_UNSET,
    db_path=DB_PATH,
):
    deadline_id = _akademik_idni_tekshirish(deadline_id, "Muddat ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT * FROM academic_deadlines WHERE id = ?", (deadline_id,)).fetchone()
        if old is None:
            return None
        subject = old["subject"] if subject is _UNSET else _matnni_tekshirish(subject, "Fan nomi")
        title = old["title"] if title is _UNSET else _matnni_tekshirish(title, "Topshiriq nomi")
        due_date = old["due_date"] if due_date is _UNSET else _sanani_tekshirish(due_date, "Muddat sanasi")
        if due_date is None:
            raise ValueError("Muddat sanasi bo'sh bo'lmasligi kerak.")
        due_time = old["due_time"] if due_time is _UNSET else _akademik_vaqtni_tekshirish(due_time, "Muddat vaqti", ixtiyoriy=True)
        source = old["source"] if source is _UNSET else _matnni_tekshirish(source, "Manba")
        status = old["status"] if status is _UNSET else _akademik_holatni_tekshirish(status)
        completed_at = old["completed_at"]
        if status == "done" and completed_at is None:
            completed_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        elif status == "pending":
            completed_at = None
        conn.execute(
            """
            UPDATE academic_deadlines SET subject = ?, title = ?, due_date = ?,
                due_time = ?, source = ?, status = ?, completed_at = ? WHERE id = ?
            """,
            (subject, title, due_date, due_time, source, status, completed_at, deadline_id),
        )
        row = conn.execute("SELECT * FROM academic_deadlines WHERE id = ?", (deadline_id,)).fetchone()
        return dict(row)


def complete_academic_deadline(deadline_id, db_path=DB_PATH):
    deadline_id = _akademik_idni_tekshirish(deadline_id, "Muddat ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT * FROM academic_deadlines WHERE id = ?", (deadline_id,)).fetchone()
        if old is None:
            return None
        if old["status"] == "pending":
            conn.execute(
                "UPDATE academic_deadlines SET status = 'done', completed_at = ? WHERE id = ?",
                (datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"), deadline_id),
            )
        row = conn.execute("SELECT * FROM academic_deadlines WHERE id = ?", (deadline_id,)).fetchone()
        return dict(row)


def delete_academic_deadline(deadline_id, db_path=DB_PATH):
    deadline_id = _akademik_idni_tekshirish(deadline_id, "Muddat ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM academic_deadlines WHERE id = ?", (deadline_id,)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM academic_deadlines WHERE id = ?", (deadline_id,))
        return dict(row)


def add_exam_prep_item(
    subject, topic, target_date=None, planned_minutes=30,
    academic_deadline_id=None, notes=None, db_path=DB_PATH,
    mastery_score=0, exam_date=None,
):
    subject = _matnni_tekshirish(subject, "Fan nomi")
    topic = _matnni_tekshirish(topic, "Tayyorlanish mavzusi")
    exam_date = _sanani_tekshirish(exam_date if exam_date is not None else target_date, "Imtihon sanasi")
    mastery_score = _imtihon_bahosini_tekshirish(mastery_score)
    if isinstance(planned_minutes, bool) or not isinstance(planned_minutes, int) or not 1 <= planned_minutes <= 1440:
        raise ValueError("Tayyorlanish vaqti 1 dan 1440 daqiqagacha butun son bo'lishi kerak.")
    if academic_deadline_id is not None:
        academic_deadline_id = _akademik_idni_tekshirish(academic_deadline_id, "Muddat ID raqami")
    notes = _ixtiyoriy_matnni_tekshirish(notes, "Izoh")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            """
            INSERT INTO exam_prep_items (
                subject, topic, target_date, exam_date, mastery_score,
                planned_minutes, academic_deadline_id, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (subject, topic, exam_date, exam_date, mastery_score,
             planned_minutes, academic_deadline_id, notes),
        )
        row = conn.execute("SELECT * FROM exam_prep_items WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return dict(row)


def get_exam_prep_items(status="pending", db_path=DB_PATH):
    if status is not None:
        _akademik_holatni_tekshirish(status)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        if status is None:
            rows = conn.execute(
                "SELECT * FROM exam_prep_items ORDER BY exam_date, id"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM exam_prep_items WHERE status = ? ORDER BY exam_date, id",
                (status,),
            ).fetchall()
        return [dict(row) for row in rows]


def update_exam_prep_item(
    item_id,
    subject=_UNSET,
    topic=_UNSET,
    target_date=_UNSET,
    planned_minutes=_UNSET,
    academic_deadline_id=_UNSET,
    notes=_UNSET,
    status=_UNSET,
    db_path=DB_PATH,
    mastery_score=_UNSET,
    exam_date=_UNSET,
):
    item_id = _akademik_idni_tekshirish(item_id, "Tayyorlanish ID raqami")
    if mastery_score is not _UNSET:
        mastery_score = _imtihon_bahosini_tekshirish(mastery_score)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT * FROM exam_prep_items WHERE id = ?", (item_id,)).fetchone()
        if old is None:
            return None
        subject = old["subject"] if subject is _UNSET else _matnni_tekshirish(subject, "Fan nomi")
        topic = old["topic"] if topic is _UNSET else _matnni_tekshirish(topic, "Tayyorlanish mavzusi")
        if exam_date is not _UNSET:
            exam_date = _sanani_tekshirish(exam_date, "Imtihon sanasi")
        elif target_date is not _UNSET:
            exam_date = _sanani_tekshirish(target_date, "Imtihon sanasi")
        else:
            exam_date = old["exam_date"] or old["target_date"]
        target_date = exam_date
        mastery_score = old["mastery_score"] if mastery_score is _UNSET else mastery_score
        planned_minutes = old["planned_minutes"] if planned_minutes is _UNSET else planned_minutes
        if isinstance(planned_minutes, bool) or not isinstance(planned_minutes, int) or not 1 <= planned_minutes <= 1440:
            raise ValueError("Tayyorlanish vaqti 1 dan 1440 daqiqagacha butun son bo'lishi kerak.")
        academic_deadline_id = old["academic_deadline_id"] if academic_deadline_id is _UNSET else academic_deadline_id
        if academic_deadline_id is not None:
            academic_deadline_id = _akademik_idni_tekshirish(academic_deadline_id, "Muddat ID raqami")
        notes = old["notes"] if notes is _UNSET else _ixtiyoriy_matnni_tekshirish(notes, "Izoh")
        status = old["status"] if status is _UNSET else _akademik_holatni_tekshirish(status)
        completed_at = old["completed_at"]
        if status == "done" and completed_at is None:
            completed_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        elif status == "pending":
            completed_at = None
        conn.execute(
            """
            UPDATE exam_prep_items SET subject = ?, topic = ?, target_date = ?,
                exam_date = ?, mastery_score = ?,
                planned_minutes = ?, academic_deadline_id = ?, notes = ?,
                status = ?, completed_at = ? WHERE id = ?
            """,
            (subject, topic, target_date, exam_date, mastery_score, planned_minutes, academic_deadline_id,
             notes, status, completed_at, item_id),
        )
        row = conn.execute("SELECT * FROM exam_prep_items WHERE id = ?", (item_id,)).fetchone()
        return dict(row)


def complete_exam_prep_item(item_id, db_path=DB_PATH):
    item_id = _akademik_idni_tekshirish(item_id, "Tayyorlanish ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT * FROM exam_prep_items WHERE id = ?", (item_id,)).fetchone()
        if old is None:
            return None
        if old["status"] == "pending":
            conn.execute(
                "UPDATE exam_prep_items SET status = 'done', completed_at = ? WHERE id = ?",
                (datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"), item_id),
            )
        row = conn.execute("SELECT * FROM exam_prep_items WHERE id = ?", (item_id,)).fetchone()
        return dict(row)


def delete_exam_prep_item(item_id, db_path=DB_PATH):
    item_id = _akademik_idni_tekshirish(item_id, "Tayyorlanish ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM exam_prep_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM exam_prep_items WHERE id = ?", (item_id,))
        return dict(row)


def add_ai_club_note(topic, content, db_path=DB_PATH):
    """Foydalanuvchi tasdiqlagan AI to'garagi konspektini yangi yozuv qilib saqlaydi."""
    topic = _matnni_tekshirish(topic, "Konspekt mavzusi")
    content = _matnni_tekshirish(content, "Konspekt matni")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            "INSERT INTO ai_club_notes (topic, content) VALUES (?, ?)",
            (topic, content),
        )
        row = conn.execute(
            "SELECT * FROM ai_club_notes WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        return dict(row)


def get_ai_club_notes(limit=20, db_path=DB_PATH):
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("Konspektlar soni 1 dan 100 gacha bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM ai_club_notes ORDER BY created_at DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]


def _bugungi_sana_toshkent():
    toshkent_vaqti = timezone(timedelta(hours=5))
    return datetime.now(timezone.utc).astimezone(toshkent_vaqti).date().isoformat()


def get_daily_note(note_date=None, db_path=DB_PATH):
    """Berilgan Toshkent sanasidagi kun yakuni qaydini oladi."""
    note_date = _sanani_tekshirish(note_date or _bugungi_sana_toshkent(), "Qayd sanasi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM daily_notes WHERE note_date = ?",
            (note_date,),
        ).fetchone()
        return dict(row) if row is not None else None


def get_daily_notes(start_date=None, end_date=None, db_path=DB_PATH):
    """Haftalik yoki berilgan sana oralig'idagi kunlik qaydlarni oladi."""
    start_date = _sanani_tekshirish(start_date, "Boshlanish sanasi")
    end_date = _sanani_tekshirish(end_date, "Tugash sanasi")
    if start_date and end_date and start_date > end_date:
        raise ValueError("Boshlanish sanasi tugash sanasidan keyin bo'lmasligi kerak.")

    shartlar = []
    qiymatlar = []
    if start_date:
        shartlar.append("note_date >= ?")
        qiymatlar.append(start_date)
    if end_date:
        shartlar.append("note_date <= ?")
        qiymatlar.append(end_date)
    sql = "SELECT * FROM daily_notes"
    if shartlar:
        sql += " WHERE " + " AND ".join(shartlar)
    sql += " ORDER BY note_date"

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        return [dict(row) for row in conn.execute(sql, tuple(qiymatlar)).fetchall()]


def save_daily_note(content, note_date=None, db_path=DB_PATH):
    """Kun yakuni qaydini saqlaydi yoki shu sanada mavjud qaydni yangilaydi."""
    content = _matnni_tekshirish(content, "Kun yakuni qaydi")
    note_date = _sanani_tekshirish(note_date or _bugungi_sana_toshkent(), "Qayd sanasi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO daily_notes (note_date, content)
            VALUES (?, ?)
            ON CONFLICT(note_date) DO UPDATE SET
                content = excluded.content,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (note_date, content),
        )
        row = conn.execute(
            "SELECT * FROM daily_notes WHERE note_date = ?",
            (note_date,),
        ).fetchone()
        return dict(row)



def _hafta_sanasini_tekshirish(sana, nom):
    sana = _sanani_tekshirish(sana, nom)
    if sana is None:
        raise ValueError(f"{nom} bo'sh bo'lmasligi kerak.")
    return sana


def _haftalik_oraliqni_tekshirish(week_start, week_end):
    week_start = _hafta_sanasini_tekshirish(week_start, "Hafta boshlanish sanasi")
    week_end = _hafta_sanasini_tekshirish(week_end, "Hafta tugash sanasi")
    if week_start > week_end:
        raise ValueError("Hafta boshlanish sanasi tugash sanasidan keyin bo'lmasligi kerak.")
    return week_start, week_end


def get_weekly_review_data(end_date=None, days=7, db_path=DB_PATH):
    """Toshkent sanalari bo'yicha haftalik vazifa, reja, qayd va progress faktlarini yig'adi."""
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 366:
        raise ValueError("Haftalik tahlil kunlari 1 dan 366 gacha butun son bo'lishi kerak.")
    week_end = _hafta_sanasini_tekshirish(
        end_date or _bugungi_sana_toshkent(), "Hafta tugash sanasi"
    )
    week_start = (date.fromisoformat(week_end) - timedelta(days=days - 1)).isoformat()
    mahalliy_hudud = timezone(timedelta(hours=5))

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN")
        bajarilgan_qatorlar = conn.execute(
            "SELECT * FROM tasks WHERE status = 'done' AND completed_at IS NOT NULL"
        ).fetchall()
        bajarilganlar = []
        sana_noto_gri_son = 0
        for qator in bajarilgan_qatorlar:
            vazifa = dict(qator)
            try:
                tugagan_vaqt = datetime.fromisoformat(
                    vazifa["completed_at"].replace("Z", "+00:00")
                )
                if tugagan_vaqt.tzinfo is None:
                    tugagan_vaqt = tugagan_vaqt.replace(tzinfo=timezone.utc)
                tugagan_sana = tugagan_vaqt.astimezone(mahalliy_hudud).date().isoformat()
            except (AttributeError, TypeError, ValueError):
                sana_noto_gri_son += 1
                continue
            if week_start <= tugagan_sana <= week_end:
                vazifa["completed_local_date"] = tugagan_sana
                bajarilganlar.append(vazifa)

        bajarilganlar.sort(key=lambda vazifa: (vazifa["completed_local_date"], vazifa["id"]))
        bajarilmaganlar = [
            dict(qator)
            for qator in conn.execute(
                "SELECT * FROM tasks WHERE status = 'pending' ORDER BY id"
            ).fetchall()
        ]
        rejalar = [
            dict(qator)
            for qator in conn.execute(
                "SELECT * FROM daily_plans WHERE plan_date BETWEEN ? AND ? ORDER BY plan_date",
                (week_start, week_end),
            ).fetchall()
        ]
        qaydlar = [
            dict(qator)
            for qator in conn.execute(
                "SELECT * FROM daily_notes WHERE note_date BETWEEN ? AND ? ORDER BY note_date",
                (week_start, week_end),
            ).fetchall()
        ]
        progress_qatori = conn.execute(
            """
            SELECT count(*) AS total,
                coalesce(sum(CASE WHEN status = 'done' THEN 1 ELSE 0 END), 0) AS done
            FROM tasks
            """
        ).fetchone()

    jami = int(progress_qatori["total"])
    bajarilgan_jami = int(progress_qatori["done"])
    progress = {
        "total": jami,
        "done": bajarilgan_jami,
        "pending": jami - bajarilgan_jami,
        "percent": round(bajarilgan_jami / jami * 100, 1) if jami else 0.0,
    }
    return {
        "week_start": week_start,
        "week_end": week_end,
        "days": days,
        "completed_tasks": bajarilganlar,
        "completed_count": len(bajarilganlar),
        "pending_tasks": bajarilmaganlar,
        "pending_count": len(bajarilmaganlar),
        "daily_plans": rejalar,
        "daily_plans_count": len(rejalar),
        "daily_notes": qaydlar,
        "daily_notes_count": len(qaydlar),
        "progress": progress,
        "invalid_completion_dates_count": sana_noto_gri_son,
    }


def _haftalik_javoblarni_tekshirish(answers):
    if not isinstance(answers, dict) or set(answers) != {"1", "2", "3", "4", "5"}:
        raise ValueError("Haftalik tahlil uchun besh savolning javobi kerak.")
    tekshirilgan = {}
    for raqam in ("1", "2", "3", "4", "5"):
        javob = answers[raqam]
        if not isinstance(javob, str) or not javob.strip() or len(javob.strip()) > 2000:
            raise ValueError(f"{raqam}-savol javobi bo'sh yoki juda uzun.")
        tekshirilgan[raqam] = javob.strip()
    return tekshirilgan



def get_weekly_review(week_start, week_end, db_path=DB_PATH):
    """Aniq sana oralig'i uchun saqlangan haftalik tahlilni oladi."""
    week_start, week_end = _haftalik_oraliqni_tekshirish(week_start, week_end)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM weekly_reviews WHERE week_start = ? AND week_end = ?",
            (week_start, week_end),
        ).fetchone()
        return dict(row) if row is not None else None


def save_weekly_review_draft(week_start, week_end, answers, ai_summary, db_path=DB_PATH):
    """Haftalik tahlilni tasdiqlanmagan qoralama sifatida saqlaydi yoki yangilaydi."""
    week_start, week_end = _haftalik_oraliqni_tekshirish(week_start, week_end)
    answers = _haftalik_javoblarni_tekshirish(answers)
    ai_summary = _matnni_tekshirish(ai_summary, "Haftalik tahlil")
    answers_json = json.dumps(answers, ensure_ascii=False, separators=(",", ":"))

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        avvalgi = conn.execute(
            "SELECT id, status FROM weekly_reviews WHERE week_start = ? AND week_end = ?",
            (week_start, week_end),
        ).fetchone()
        if avvalgi and avvalgi["status"] == "confirmed":
            raise DatabaseConstraintError(
                "Bu hafta uchun haftalik tahlil avval tasdiqlangan. Uni qayta yozib bo'lmaydi."
            )
        conn.execute(
            """
            INSERT INTO weekly_reviews (week_start, week_end, answers_json, ai_summary, status)
            VALUES (?, ?, ?, ?, 'draft')
            ON CONFLICT(week_start, week_end) DO UPDATE SET
                answers_json = excluded.answers_json,
                ai_summary = excluded.ai_summary,
                status = 'draft',
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (week_start, week_end, answers_json, ai_summary),
        )
        row = conn.execute(
            "SELECT * FROM weekly_reviews WHERE week_start = ? AND week_end = ?",
            (week_start, week_end),
        ).fetchone()
        return dict(row)


def confirm_weekly_review(review_id, db_path=DB_PATH):
    """Tasdiqlanmagan haftalik tahlilni yakuniy deb belgilaydi."""
    if isinstance(review_id, bool) or not isinstance(review_id, int) or review_id < 1:
        raise ValueError("Haftalik tahlil ID raqami musbat butun son bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            UPDATE weekly_reviews
            SET status = 'confirmed', updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            WHERE id = ? AND status = 'draft'
            """,
            (review_id,),
        )
        row = conn.execute("SELECT * FROM weekly_reviews WHERE id = ?", (review_id,)).fetchone()
        return dict(row) if row is not None else None


def delete_weekly_review_draft(review_id, db_path=DB_PATH):
    """Faqat tasdiqlanmagan haftalik tahlil qoralamasini o'chiradi."""
    if isinstance(review_id, bool) or not isinstance(review_id, int) or review_id < 1:
        raise ValueError("Haftalik tahlil ID raqami musbat butun son bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            "DELETE FROM weekly_reviews WHERE id = ? AND status = 'draft'",
            (review_id,),
        )
        return cursor.rowcount == 1


def get_daily_plan(plan_date=None, db_path=DB_PATH):
    """Berilgan Toshkent sanasidagi tasdiqlangan kunlik rejani oladi."""
    plan_date = _sanani_tekshirish(plan_date or _bugungi_sana_toshkent(), "Reja sanasi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM daily_plans WHERE plan_date = ?",
            (plan_date,),
        ).fetchone()
        return dict(row) if row is not None else None


def save_daily_plan(content, model=None, plan_date=None, db_path=DB_PATH):
    """Foydalanuvchi tasdiqlagan rejani kunlik reja sifatida saqlaydi."""
    content = _matnni_tekshirish(content, "Kunlik reja")
    if model is not None:
        model = _matnni_tekshirish(model, "Model nomi")
    plan_date = _sanani_tekshirish(plan_date or _bugungi_sana_toshkent(), "Reja sanasi")

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO daily_plans (plan_date, content, model)
            VALUES (?, ?, ?)
            ON CONFLICT(plan_date) DO UPDATE SET
                content = excluded.content,
                model = excluded.model,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (plan_date, content, model),
        )
        row = conn.execute(
            "SELECT * FROM daily_plans WHERE plan_date = ?",
            (plan_date,),
        ).fetchone()
        return dict(row)


def _reja_bloklarini_tekshirish(blocks):
    if not isinstance(blocks, (list, tuple)) or not blocks:
        raise ValueError("Kunlik rejada kamida bitta vaqt bloki bo'lishi kerak.")
    tekshirilgan = []
    for blok in blocks:
        if not isinstance(blok, dict):
            raise ValueError("Vaqt bloki lug'at ko'rinishida bo'lishi kerak.")
        task_id = blok.get("task_id")
        if task_id is not None:
            task_id = _akademik_idni_tekshirish(task_id, "Vazifa ID raqami")
        task_title = _matnni_tekshirish(blok.get("task_title"), "Vazifa nomi")
        start_time = _akademik_vaqtni_tekshirish(blok.get("start_time"), "Boshlanish vaqti")
        end_time = _akademik_vaqtni_tekshirish(blok.get("end_time"), "Tugash vaqti")
        if start_time >= end_time:
            raise ValueError("Vaqt bloki tugashi boshlanishidan keyin bo'lishi kerak.")
        duration = blok.get("duration_minutes")
        if isinstance(duration, bool) or not isinstance(duration, int) or duration < 1:
            raise ValueError("Vaqt bloki davomiyligi musbat butun daqiqa bo'lishi kerak.")
        start = int(start_time[:2]) * 60 + int(start_time[3:])
        end = int(end_time[:2]) * 60 + int(end_time[3:])
        if end - start != duration:
            raise ValueError("Vaqt bloki davomiyligi boshlanish va tugash vaqtiga mos emas.")
        tekshirilgan.append({
            "task_id": task_id,
            "task_title": task_title,
            "start_time": start_time,
            "end_time": end_time,
            "duration_minutes": duration,
        })
    tekshirilgan.sort(key=lambda item: item["start_time"])
    for oldingi, keyingi in zip(tekshirilgan, tekshirilgan[1:]):
        if oldingi["end_time"] > keyingi["start_time"]:
            raise ScheduleConflictError(
                f"#{oldingi['task_id']} va #{keyingi['task_id']} vazifalarining vaqt bloklari o'zaro kesishdi."
            )
    return tekshirilgan


def _sanadagi_jadval_va_band_vaqtlar(conn, plan_date):
    weekday = date.fromisoformat(plan_date).isoweekday()
    classes = conn.execute(
        """
        SELECT start_time, end_time, subject AS title, id, 'class' AS busy_type
        FROM class_schedule
        WHERE weekday = ? AND valid_from <= ?
          AND (valid_until IS NULL OR valid_until >= ?)
        """,
        (weekday, plan_date, plan_date),
    ).fetchall()
    manual = conn.execute(
        """
        SELECT start_time, end_time, title, id, 'busy' AS busy_type
        FROM busy_intervals WHERE busy_date = ?
        """,
        (plan_date,),
    ).fetchall()
    blocks = conn.execute(
        """
        SELECT b.start_time, b.end_time, b.task_title AS title, b.id, 'plan' AS busy_type
        FROM daily_plan_blocks AS b
        JOIN daily_plans AS p ON p.id = b.daily_plan_id
        WHERE p.plan_date = ?
        """,
        (plan_date,),
    ).fetchall()
    return [dict(row) for row in (*classes, *manual, *blocks)]


def _kesishuvni_tekshirish(blocks, band_vaqtlar):
    for blok in blocks:
        for band in band_vaqtlar:
            if blok["start_time"] < band["end_time"] and blok["end_time"] > band["start_time"]:
                if band["busy_type"] == "class":
                    sabab = f"{band['title']} darsi ({band['start_time']}-{band['end_time']})"
                else:
                    sabab = f"{band['title']} band vaqti ({band['start_time']}-{band['end_time']})"
                raise ScheduleConflictError(
                    f"{blok['task_title']} vazifasi {sabab} bilan kesishdi. Jadvalni yangilab, rejani qayta ko'rib chiqing."
                )


def get_daily_plan_blocks(plan_date=None, db_path=DB_PATH):
    """Toshkent sanasiga tasdiqlangan vaqt bloklarini tartiblab qaytaradi."""
    plan_date = _sanani_tekshirish(plan_date or _bugungi_sana_toshkent(), "Reja sanasi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        rows = conn.execute(
            """
            SELECT b.* FROM daily_plan_blocks AS b
            JOIN daily_plans AS p ON p.id = b.daily_plan_id
            WHERE p.plan_date = ? ORDER BY b.start_time, b.id
            """,
            (plan_date,),
        ).fetchall()
        return [dict(row) for row in rows]


def get_busy_intervals(busy_date=None, db_path=DB_PATH):
    """Mahalliy sana uchun qo'lda kiritilgan va tasdiqlangan band vaqtlarni beradi."""
    busy_date = _sanani_tekshirish(busy_date or _bugungi_sana_toshkent(), "Band vaqt sanasi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        return _sanadagi_jadval_va_band_vaqtlar(conn, busy_date)


def add_busy_interval(busy_date, start_time, end_time, title, db_path=DB_PATH):
    """Darsdan tashqari band vaqtni kesishuvsiz saqlaydi."""
    busy_date = _sanani_tekshirish(busy_date, "Band vaqt sanasi")
    start_time = _akademik_vaqtni_tekshirish(start_time, "Boshlanish vaqti")
    end_time = _akademik_vaqtni_tekshirish(end_time, "Tugash vaqti")
    if start_time >= end_time:
        raise ValueError("Band vaqt tugashi boshlanishidan keyin bo'lishi kerak.")
    title = _matnni_tekshirish(title, "Band vaqt nomi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        yangi = {"start_time": start_time, "end_time": end_time, "task_title": title}
        _kesishuvni_tekshirish([yangi], _sanadagi_jadval_va_band_vaqtlar(conn, busy_date))
        cursor = conn.execute(
            "INSERT INTO busy_intervals (busy_date, start_time, end_time, title) VALUES (?, ?, ?, ?)",
            (busy_date, start_time, end_time, title),
        )
        row = conn.execute("SELECT * FROM busy_intervals WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return dict(row)


def delete_busy_interval(interval_id, db_path=DB_PATH):
    """Band vaqtni o'zgarmas ID raqami bilan o'chiradi."""
    interval_id = _akademik_idni_tekshirish(interval_id, "Band vaqt ID raqami")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM busy_intervals WHERE id = ?", (interval_id,)).fetchone()
        if row is None:
            return None
        conn.execute("DELETE FROM busy_intervals WHERE id = ?", (interval_id,))
        return dict(row)


def save_daily_plan_with_blocks(content, model, plan_date, blocks, db_path=DB_PATH):
    """Jadvalni qayta tekshirib, reja va uning vaqt bloklarini bitta tranzaksiyada saqlaydi."""
    content = _matnni_tekshirish(content, "Kunlik reja")
    if model is not None:
        model = _matnni_tekshirish(model, "Model nomi")
    plan_date = _sanani_tekshirish(plan_date, "Reja sanasi")
    blocks = _reja_bloklarini_tekshirish(blocks)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        _kesishuvni_tekshirish(blocks, _sanadagi_jadval_va_band_vaqtlar(conn, plan_date))
        mavjud = conn.execute(
            "SELECT id, content FROM daily_plans WHERE plan_date = ?", (plan_date,)
        ).fetchone()
        if mavjud is None:
            cursor = conn.execute(
                "INSERT INTO daily_plans (plan_date, content, model) VALUES (?, ?, ?)",
                (plan_date, content, model),
            )
            plan_id = cursor.lastrowid
        else:
            plan_id = mavjud["id"]
            yangi_matn = mavjud["content"].rstrip() + "\n\n" + content
            conn.execute(
                """UPDATE daily_plans SET content = ?, model = ?,
                   updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = ?""",
                (yangi_matn, model, plan_id),
            )
        for blok in blocks:
            conn.execute(
                """
                INSERT INTO daily_plan_blocks (
                    daily_plan_id, task_id, task_title, start_time, end_time, duration_minutes
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (plan_id, blok["task_id"], blok["task_title"], blok["start_time"],
                 blok["end_time"], blok["duration_minutes"]),
            )
        row = conn.execute("SELECT * FROM daily_plans WHERE id = ?", (plan_id,)).fetchone()
        return dict(row)


def _telegram_user_idni_tekshirish(user_id):
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id < 1:
        raise ValueError("Telegram foydalanuvchi ID raqami musbat butun son bo'lishi kerak.")
    return user_id


def set_reminder_enabled(user_id, enabled, db_path=DB_PATH):
    """Egasining eslatma sozlamasini saqlaydi."""
    user_id = _telegram_user_idni_tekshirish(user_id)
    if not isinstance(enabled, bool):
        raise ValueError("Eslatma holati yoqilgan yoki o'chirilgan bo'lishi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute(
            """
            INSERT INTO reminder_settings (user_id, enabled)
            VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                enabled = excluded.enabled,
                updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
            """,
            (user_id, int(enabled)),
        )
        row = conn.execute(
            "SELECT user_id, enabled, updated_at FROM reminder_settings WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return dict(row)


def is_reminder_enabled(user_id, db_path=DB_PATH):
    user_id = _telegram_user_idni_tekshirish(user_id)
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT enabled FROM reminder_settings WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return bool(row["enabled"]) if row is not None else False


def reserve_daily_reminder(user_id, reminder_date, db_path=DB_PATH):
    """Bir foydalanuvchi va sana uchun yuborish urinishini atomar belgilaydi."""
    user_id = _telegram_user_idni_tekshirish(user_id)
    reminder_date = _sanani_tekshirish(reminder_date, "Eslatma sanasi")
    if reminder_date is None:
        raise ValueError("Eslatma sanasi bo'sh bo'lmasligi kerak.")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            """
            INSERT INTO reminder_log (user_id, reminder_date, status)
            VALUES (?, ?, 'sending')
            ON CONFLICT(user_id, reminder_date) DO NOTHING
            """,
            (user_id, reminder_date),
        )
        return cursor.rowcount == 1


def finish_daily_reminder(user_id, reminder_date, status, error_type=None, db_path=DB_PATH):
    """Yuborish urinishini yakunlaydi; xato matnini yoki tokenni saqlamaydi."""
    user_id = _telegram_user_idni_tekshirish(user_id)
    reminder_date = _sanani_tekshirish(reminder_date, "Eslatma sanasi")
    if reminder_date is None:
        raise ValueError("Eslatma sanasi bo'sh bo'lmasligi kerak.")
    if status not in ("sent", "failed"):
        raise ValueError("Eslatma yakuniy holati sent yoki failed bo'lishi kerak.")
    if error_type is not None:
        if not isinstance(error_type, str) or not error_type.isascii() or not error_type.replace("_", "").isalnum():
            error_type = "Noma'lumXato"
        error_type = error_type[:80]

    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        cursor = conn.execute(
            """
            UPDATE reminder_log
            SET status = ?, finished_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now'),
                error_type = ?
            WHERE user_id = ? AND reminder_date = ? AND status = 'sending'
            """,
            (status, error_type, user_id, reminder_date),
        )
        return cursor.rowcount == 1


def get_daily_reminder_log(user_id, reminder_date, db_path=DB_PATH):
    user_id = _telegram_user_idni_tekshirish(user_id)
    reminder_date = _sanani_tekshirish(reminder_date, "Eslatma sanasi")
    initialize_database(db_path)
    with connection_manager(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM reminder_log WHERE user_id = ? AND reminder_date = ?",
            (user_id, reminder_date),
        ).fetchone()
        return dict(row) if row is not None else None


def import_tasks_from_json(vazifalar, source_path, source_sha256, db_path=DB_PATH):
    """Migratsiya yozuvlarini parametrli so'rovlar bilan bir tranzaksiyada ko'chiradi."""
    initialize_database(db_path)
    task_ids = []
    oldin_bajarilgan = False

    with connection_manager(db_path) as conn:
        qayd = conn.execute(
            "SELECT source_sha256, imported_count, task_ids_json "
            "FROM migration_log WHERE source_path = ?",
            (source_path,),
        ).fetchone()

        if qayd is not None:
            if qayd["source_sha256"] != source_sha256:
                raise MigrationConflictError(
                    "JSON migratsiyadan keyin o'zgargan. Takror yozuvlarning oldini olish uchun import to'xtatildi."
                )
            if qayd["imported_count"] != len(vazifalar):
                raise MigrationConflictError("Migratsiya qaydidagi vazifalar soni mos emas.")
            try:
                task_ids = json.loads(qayd["task_ids_json"])
            except json.JSONDecodeError as xato:
                raise MigrationConflictError("Migratsiya qaydini o'qib bo'lmadi.") from xato
            _migratsiya_mosligini_tekshirish(conn, vazifalar, task_ids)
            oldin_bajarilgan = True
        else:
            mavjud_soni = conn.execute("SELECT count(*) FROM tasks").fetchone()[0]
            if mavjud_soni:
                raise MigrationConflictError(
                    "lifeos.db ichida vazifalar bor, lekin manba uchun migratsiya qaydi yo'q. "
                    "Takror yozuvlarning oldini olish uchun import qilinmadi."
                )
            for vazifa in vazifalar:
                cursor = conn.execute(
                    """
                    INSERT INTO tasks (
                        title, domain, status, priority, deadline,
                        created_at, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        vazifa["title"],
                        vazifa["domain"],
                        vazifa["status"],
                        vazifa["priority"],
                        vazifa["deadline"],
                        vazifa["created_at"],
                        vazifa["completed_at"],
                    ),
                )
                task_ids.append(cursor.lastrowid)
            _migratsiya_mosligini_tekshirish(conn, vazifalar, task_ids)
            conn.execute(
                """
                INSERT INTO migration_log (
                    source_path, source_sha256, imported_count,
                    task_ids_json, migrated_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    source_path,
                    source_sha256,
                    len(vazifalar),
                    json.dumps(task_ids),
                    datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                ),
            )

        umumiy_soni = conn.execute("SELECT count(*) FROM tasks").fetchone()[0]
        if not oldin_bajarilgan and umumiy_soni != len(vazifalar):
            raise MigrationConflictError("Ko'chirilgandan keyingi vazifalar soni JSON bilan mos emas.")

    if oldin_bajarilgan:
        task_ids = json.loads(qayd["task_ids_json"])
    with connection_manager(db_path) as conn:
        _migratsiya_mosligini_tekshirish(conn, vazifalar, task_ids)
        umumiy_soni = conn.execute("SELECT count(*) FROM tasks").fetchone()[0]
    return {"count": len(vazifalar), "already_done": oldin_bajarilgan, "db_count": umumiy_soni}


def _migratsiya_mosligini_tekshirish(conn, vazifalar, task_ids):
    if len(vazifalar) != len(task_ids) or len(set(task_ids)) != len(task_ids):
        raise MigrationConflictError("JSON va migratsiya qaydlaridagi vazifalar soni mos emas.")
    for tartib, (kutilgan, task_id) in enumerate(zip(vazifalar, task_ids), start=1):
        qator = conn.execute(
            "SELECT title, domain, status FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
        if qator is None or (
            qator["title"] != kutilgan["title"]
            or qator["domain"] != kutilgan["domain"]
            or qator["status"] != kutilgan["status"]
        ):
            raise MigrationConflictError(f"{tartib}-vazifa migratsiya yozuvi bilan mos emas.")


# Oldingi darslardagi nomlar saqlanadi; ular ham shu moduldagi ulanishdan foydalanadi.
def db_ulaning(db_path=DB_PATH):
    return connection_manager(db_path)


def bazani_yaratish(db_path=DB_PATH):
    return initialize_database(db_path)


def sinov_bazasini_yaratish(db_path=TEST_DB_PATH):
    return initialize_database(db_path)


def vazifa_qoshish(title, domain="Umumiy", priority=2, deadline=None, db_path=DB_PATH):
    return add_task(title, domain, priority, deadline, db_path)["id"]


def vazifalarni_yuklash(db_path=DB_PATH):
    return get_tasks(db_path=db_path)


def vazifani_olish(task_id, db_path=DB_PATH):
    return get_task(task_id, db_path)


def vazifani_bajarildi_deb_belgilash(task_id, db_path=DB_PATH):
    return complete_task(task_id, db_path)


def vazifa_holatini_almashtirish(task_id, db_path=DB_PATH):
    return toggle_task_status(task_id, db_path)


def vazifani_tahrirlash(task_id, title=None, domain=None, db_path=DB_PATH):
    return update_task(task_id, title=title, domain=domain, db_path=db_path)


def vazifani_ochirish(task_id, db_path=DB_PATH):
    return delete_task(task_id, db_path)


if __name__ == "__main__":
    initialize_database()
    print(f"LifeOS bazasi tayyor: {DB_PATH}")
