"""LifeOS SQLite ulanishlari va barcha vazifa ma'lumotlari amallari."""

import json
import os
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
