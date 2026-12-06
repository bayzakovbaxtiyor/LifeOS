"""LifeOS SQLite ulanishlari va barcha vazifa ma'lumotlari amallari."""

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone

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
    CREATE TABLE IF NOT EXISTS migration_log (
        source_path TEXT PRIMARY KEY,
        source_sha256 TEXT NOT NULL,
        imported_count INTEGER NOT NULL CHECK (imported_count >= 0),
        task_ids_json TEXT NOT NULL,
        migrated_at TEXT NOT NULL
    )
    """,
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
    """Jadvallar yo'q bo'lsa yaratadi; mavjud yozuvlarni o'zgartirmaydi."""
    with connection_manager(db_path) as conn:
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


def _ustuvorlikni_tekshirish(priority):
    if isinstance(priority, bool) or not isinstance(priority, int) or priority not in (1, 2, 3):
        raise ValueError("Ustuvorlik 1, 2 yoki 3 bo'lishi kerak.")
    return priority


def _holatni_tekshirish(status):
    if status not in ("pending", "done"):
        raise ValueError("Holat faqat pending yoki done bo'lishi mumkin.")
    return status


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


def get_tasks(status=None, db_path=DB_PATH):
    initialize_database(db_path)
    if status is None:
        sql = "SELECT * FROM tasks ORDER BY id"
        qiymatlar = ()
    else:
        _holatni_tekshirish(status)
        sql = "SELECT * FROM tasks WHERE status = ? ORDER BY id"
        qiymatlar = (status,)
    with connection_manager(db_path) as conn:
        return [dict(row) for row in conn.execute(sql, qiymatlar).fetchall()]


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
