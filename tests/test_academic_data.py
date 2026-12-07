import importlib
import sqlite3
import sys
from datetime import date, datetime
from types import SimpleNamespace

import pytest

import database


def test_migratsiya_qayta_ishlaganda_idlarni_saqlaydi(tmp_path):
    db_path = tmp_path / "eski_lifeos.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                domain TEXT NOT NULL,
                status TEXT NOT NULL,
                priority INTEGER NOT NULL,
                deadline TEXT,
                created_at TEXT NOT NULL,
                completed_at TEXT
            )
            """
        )
        conn.execute(
            """
            INSERT INTO tasks (
                id, title, domain, status, priority, deadline, created_at, completed_at
            ) VALUES (41, 'Eski vazifa', 'Universitet', 'pending', 1, NULL, '2026-01-01T00:00:00Z', NULL)
            """
        )

    database.initialize_database(db_path)
    database.initialize_database(db_path)

    with sqlite3.connect(db_path) as conn:
        task_ids = conn.execute("SELECT id FROM tasks").fetchall()
        migration_count = conn.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version = ?",
            (1,),
        ).fetchone()[0]
        import_migration_count = conn.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version = ?",
            (2,),
        ).fetchone()[0]
        jadval_nomlari = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }

    assert task_ids == [(41,)]
    assert migration_count == 1
    assert import_migration_count == 1
    assert {"class_schedule", "academic_deadlines", "exam_prep_items"} <= jadval_nomlari


def test_ikkinchi_migratsiya_eski_akademik_idlarni_saqlaydi(tmp_path):
    db_path = tmp_path / "w05_v1.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                domain TEXT NOT NULL,
                status TEXT NOT NULL,
                priority INTEGER NOT NULL,
                deadline TEXT,
                created_at TEXT NOT NULL,
                completed_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL DEFAULT '2026-12-01T00:00:00Z'
            )
            """
        )
        conn.execute(
            "INSERT INTO schema_migrations (version, name) VALUES (1, 'universitet_jadvali_va_muddatlar')"
        )
        conn.execute(
            """
            CREATE TABLE class_schedule (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                weekday INTEGER NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                subject TEXT NOT NULL,
                lesson_type TEXT NOT NULL,
                room TEXT,
                valid_from TEXT NOT NULL,
                valid_until TEXT,
                source TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE academic_deadlines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject TEXT NOT NULL,
                title TEXT NOT NULL,
                due_date TEXT NOT NULL,
                due_time TEXT,
                status TEXT NOT NULL,
                source TEXT NOT NULL,
                created_at TEXT NOT NULL,
                completed_at TEXT
            )
            """
        )
        conn.execute(
            """
            INSERT INTO class_schedule (
                id, weekday, start_time, end_time, subject, lesson_type,
                valid_from, source, created_at
            ) VALUES (23, 1, '09:00', '10:20', 'Matematika', 'Ma''ruza',
                      '2026-09-01', 'manual', '2026-09-01T00:00:00Z')
            """
        )
        conn.execute(
            """
            INSERT INTO academic_deadlines (
                id, subject, title, due_date, status, source, created_at
            ) VALUES (31, 'Matematika', '1-amaliy ish', '2026-12-20',
                      'pending', 'manual', '2026-12-01T00:00:00Z')
            """
        )

    database.initialize_database(db_path)

    with sqlite3.connect(db_path) as conn:
        dars_id = conn.execute("SELECT id FROM class_schedule").fetchone()[0]
        muddat_id = conn.execute("SELECT id FROM academic_deadlines").fetchone()[0]
        migratsiya_id = conn.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version = 2"
        ).fetchone()[0]
        dars_ustunlari = {
            qator[1] for qator in conn.execute("PRAGMA table_info(class_schedule)")
        }
    assert dars_id == 23
    assert muddat_id == 31
    assert migratsiya_id == 1
    assert {"source_key", "source_record_key"} <= dars_ustunlari


def test_dushanba_darslari_vaqt_boyicha_chiqadi(sinov_bazasi):
    assert date(2027, 3, 15).isoweekday() == 1
    kechki = database.add_class_schedule(
        1, "11:00", "12:20", "Matematika", "Ma'ruza",
        valid_from="2027-03-15", db_path=sinov_bazasi,
    )
    ertalabki = database.add_class_schedule(
        1, "09:00", "10:20", "Fizika", "Amaliyot",
        valid_from="2027-03-15", db_path=sinov_bazasi,
    )

    darslar = database.get_class_schedule(
        weekday=1, on_date="2027-03-15", db_path=sinov_bazasi
    )

    assert [dars["id"] for dars in darslar] == [ertalabki["id"], kechki["id"]]
    assert [dars["start_time"] for dars in darslar] == ["09:00", "11:00"]


def test_akademik_crud_va_doirniy_idlar(sinov_bazasi):
    dars = database.add_class_schedule(
        1, "09:00", "10:20", "Matematika", "Ma'ruza",
        valid_from="2027-03-15", db_path=sinov_bazasi,
    )
    yangilangan_dars = database.update_class_schedule(
        dars["id"], subject="Oliy matematika", db_path=sinov_bazasi
    )
    assert yangilangan_dars["id"] == dars["id"]
    assert yangilangan_dars["subject"] == "Oliy matematika"
    assert database.delete_class_schedule(dars["id"], sinov_bazasi)["id"] == dars["id"]
    assert database.get_class_schedule_item(dars["id"], sinov_bazasi) is None

    muddat = database.add_academic_deadline(
        "Fizika", "1-amaliy ish", "2027-03-20", "18:00",
        db_path=sinov_bazasi,
    )
    assert database.complete_academic_deadline(
        muddat["id"], sinov_bazasi
    )["status"] == "done"
    muddat = database.update_academic_deadline(
        muddat["id"], title="Yangilangan amaliy ish", db_path=sinov_bazasi
    )
    assert muddat["title"] == "Yangilangan amaliy ish"
    tayyorgarlik = database.add_exam_prep_item(
        "Fizika", "Mexanika", "2027-03-18", 45,
        academic_deadline_id=muddat["id"], db_path=sinov_bazasi,
    )
    assert database.update_exam_prep_item(
        tayyorgarlik["id"], topic="Kinematika", db_path=sinov_bazasi
    )["id"] == tayyorgarlik["id"]
    assert database.complete_exam_prep_item(
        tayyorgarlik["id"], sinov_bazasi
    )["status"] == "done"
    assert database.delete_academic_deadline(
        muddat["id"], sinov_bazasi
    )["id"] == muddat["id"]
    assert database.get_exam_prep_items(
        status=None, db_path=sinov_bazasi
    )[0]["academic_deadline_id"] is None
    assert database.delete_exam_prep_item(
        tayyorgarlik["id"], sinov_bazasi
    )["id"] == tayyorgarlik["id"]


def test_noto_gri_sana_va_vaqt_rad_etiladi(sinov_bazasi):
    with pytest.raises(ValueError):
        database.add_class_schedule(
            1, "10:00", "09:00", "Matematika", "Ma'ruza",
            db_path=sinov_bazasi,
        )
    with pytest.raises(ValueError):
        database.add_class_schedule(
            1, "09:00", "10:00", "Matematika", "Ma'ruza",
            valid_from="2027-02-30", db_path=sinov_bazasi,
        )
    with pytest.raises(ValueError):
        database.add_academic_deadline(
            "Matematika", "Topshiriq", "2027-02-30", db_path=sinov_bazasi
        )
    with pytest.raises(ValueError):
        database.add_academic_deadline(
            "Matematika", "Topshiriq", None, db_path=sinov_bazasi
        )


@pytest.fixture
def bot_moduli(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghi")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti_haqiqiy_emas")
    monkeypatch.setenv("ALLOWED_USER_ID", "7331001")
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    sys.modules.pop("telegram_bot", None)
    module = importlib.import_module("telegram_bot")
    monkeypatch.setattr(module.database, "get_latest_academic_sync", lambda **kwargs: None)
    return module


def _xabar(user_id, chat_turi="private", matn="/schedule"):
    return SimpleNamespace(
        from_user=SimpleNamespace(id=user_id, first_name="Sinovchi"),
        chat=SimpleNamespace(id=user_id, type=chat_turi),
        text=matn,
    )


class SoxtaBot:
    def __init__(self):
        self.javoblar = []
        self.menyular = []
        self.yuklanadigan_baytlar = b""

    def reply_to(self, xabar, matn, **kwargs):
        self.javoblar.append((xabar, matn))

    def send_message(self, chat_id, matn, **kwargs):
        self.javoblar.append((chat_id, matn))

    def set_my_commands(self, buyruqlar, **kwargs):
        self.menyular.append((buyruqlar, kwargs))

    def get_file(self, file_id):
        return SimpleNamespace(file_path="sinov.json")

    def download_file(self, file_path):
        return self.yuklanadigan_baytlar


def test_begona_foydalanuvchi_akademik_jadvalni_ololmaydi(bot_moduli, monkeypatch):
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)
    oqishlar = []
    monkeypatch.setattr(
        bot_moduli.database,
        "get_class_schedule",
        lambda **kwargs: oqishlar.append(kwargs) or [],
    )

    bot_moduli.universitet_jadvalini_korsatish(_xabar(7331002))

    assert oqishlar == []
    assert soxta_bot.javoblar[0][1] == "Ruxsat yo'q"


def test_egasi_shaxsiy_chatda_jadvalni_kora_oladi(bot_moduli, monkeypatch):
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)
    oqishlar = []
    monkeypatch.setattr(
        bot_moduli.database,
        "get_class_schedule",
        lambda **kwargs: oqishlar.append(kwargs) or [],
    )

    bot_moduli.universitet_jadvalini_korsatish(_xabar(7331001))

    assert len(oqishlar) == 1
    assert "Bugungi jadval" in soxta_bot.javoblar[0][1]


def test_reja_buyrugida_foydalanuvchi_vaqt_oraligini_korsata_oladi(bot_moduli):
    assert bot_moduli.vaqt_oraligini_ajratish("08:00-18:00") == (
        "08:00", "18:00", None
    )
    assert bot_moduli.vaqt_oraligini_ajratish("08:00-18:00 180") == (
        "08:00", "18:00", 180
    )
    assert bot_moduli.vaqt_oraligini_ajratish("180") == (
        "08:00", "22:00", 180
    )
    with pytest.raises(ValueError):
        bot_moduli.vaqt_oraligini_ajratish("18:00-08:00")


def test_kritik_muddat_tugmasi_egasiga_tezis_tuzilmasini_yuboradi(
    bot_moduli, sinov_bazasi, monkeypatch
):
    class BelgilanganSana(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 7, 8, 0, tzinfo=tz)

    muddat = database.add_academic_deadline(
        "Matematika", "Mustaqil ish", "2026-12-07", "15:00", db_path=sinov_bazasi
    )
    asl_olish = database.get_academic_deadline
    monkeypatch.setattr(bot_moduli, "datetime", BelgilanganSana)
    monkeypatch.setattr(bot_moduli, "REMINDER_TIMEZONE", "Asia/Tashkent")
    monkeypatch.setattr(
        bot_moduli.database,
        "get_academic_deadline",
        lambda deadline_id: asl_olish(deadline_id, db_path=sinov_bazasi),
    )
    javoblar = []
    yuborilganlar = []
    monkeypatch.setattr(
        bot_moduli,
        "bot",
        SimpleNamespace(
            answer_callback_query=lambda *a, **k: javoblar.append((a, k)),
            send_message=lambda *a, **k: yuborilganlar.append((a, k)),
        ),
    )
    call = SimpleNamespace(
        id="callback-1",
        from_user=SimpleNamespace(id=7331001),
        message=SimpleNamespace(chat=SimpleNamespace(id=7331001, type="private")),
        data=f"th_{muddat['id']}",
    )

    bot_moduli.kritik_muddat_tugmasi_bosilganda(call)

    assert len(yuborilganlar) == 1
    assert "Tezis uchun tezkor tuzilma" in yuborilganlar[0][0][1]


def test_kritik_muddat_tugmasi_bajarilgan_topshiriqni_qayta_tekshiradi(
    bot_moduli, sinov_bazasi, monkeypatch
):
    muddat = database.add_academic_deadline(
        "Fizika", "Laboratoriya", "2026-12-07", "15:00", db_path=sinov_bazasi
    )
    database.complete_academic_deadline(muddat["id"], db_path=sinov_bazasi)
    asl_olish = database.get_academic_deadline
    monkeypatch.setattr(
        bot_moduli.database,
        "get_academic_deadline",
        lambda deadline_id: asl_olish(deadline_id, db_path=sinov_bazasi),
    )
    javoblar = []
    yuborilganlar = []
    monkeypatch.setattr(
        bot_moduli,
        "bot",
        SimpleNamespace(
            answer_callback_query=lambda *a, **k: javoblar.append((a, k)),
            send_message=lambda *a, **k: yuborilganlar.append((a, k)),
        ),
    )
    call = SimpleNamespace(
        id="callback-2",
        from_user=SimpleNamespace(id=7331001),
        message=SimpleNamespace(chat=SimpleNamespace(id=7331001, type="private")),
        data=f"th_{muddat['id']}",
    )

    bot_moduli.kritik_muddat_tugmasi_bosilganda(call)

    assert yuborilganlar == []
    assert "bajarilgan" in javoblar[0][0][1]


def test_kritik_muddat_tugmasi_begona_foydalanuvchiga_yopiq(bot_moduli, monkeypatch):
    javoblar = []
    yuborilganlar = []
    monkeypatch.setattr(
        bot_moduli,
        "bot",
        SimpleNamespace(
            answer_callback_query=lambda *a, **k: javoblar.append((a, k)),
            send_message=lambda *a, **k: yuborilganlar.append((a, k)),
        ),
    )
    monkeypatch.setattr(
        bot_moduli.database,
        "get_academic_deadline",
        lambda _deadline_id: pytest.fail("Begona hisob ma'lumotlar bazasiga murojaat qildi."),
    )
    call = SimpleNamespace(
        id="callback-3",
        from_user=SimpleNamespace(id=7331002),
        message=SimpleNamespace(chat=SimpleNamespace(id=7331002, type="private")),
        data="th_9",
    )

    bot_moduli.kritik_muddat_tugmasi_bosilganda(call)

    assert yuborilganlar == []
    assert javoblar[0][0][1] == "Bu amal faqat egasining shaxsiy chatida ishlaydi."


def test_jadval_oxirgi_import_va_jonli_holatni_korsatadi(bot_moduli, monkeypatch):
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)
    monkeypatch.setattr(bot_moduli.database, "get_class_schedule", lambda **kwargs: [])
    monkeypatch.setattr(
        bot_moduli.database,
        "get_latest_academic_sync",
        lambda **kwargs: {
            "last_success_at": "2026-12-07T05:00:00.000Z",
            "source_name": "Sinov OTM",
            "live_check_status": "not_tested",
        },
    )

    bot_moduli.universitet_jadvalini_korsatish(_xabar(7331001))

    assert "Sinov OTM" in soxta_bot.javoblar[0][1]
    assert "Jonli HEMIS tekshiruvi: o'tkazilmagan." in soxta_bot.javoblar[0][1]


def test_haftalik_jadval_toshkent_sanasidan_yetti_kun_oladi(bot_moduli, monkeypatch):
    class BelgilanganSana(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2027, 3, 15, 8, 0, tzinfo=tz)

    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)
    monkeypatch.setattr(bot_moduli, "datetime", BelgilanganSana)
    oqishlar = []
    monkeypatch.setattr(
        bot_moduli.database,
        "get_class_schedule",
        lambda **kwargs: oqishlar.append(kwargs) or [],
    )

    bot_moduli.universitet_jadvalini_korsatish(
        _xabar(7331001, matn="/schedule hafta")
    )

    assert len(oqishlar) == 7
    assert oqishlar[0] == {"weekday": 1, "on_date": "2027-03-15"}
    assert oqishlar[-1] == {"weekday": 7, "on_date": "2027-03-21"}
    assert "Keyingi 7 kunlik universitet jadvali" in soxta_bot.javoblar[0][1]


def test_deadlines_egaga_korsatiladi_va_begonaga_yopiq(bot_moduli, monkeypatch):
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)
    oqishlar = []
    monkeypatch.setattr(
        bot_moduli.database,
        "get_academic_deadlines",
        lambda **kwargs: oqishlar.append(kwargs) or [
            {
                "id": 8,
                "due_date": "2027-03-15",
                "due_time": "18:00",
                "subject": "Matematika",
                "title": "1-amaliy ish",
                "source": "Sinov jadvali",
            }
        ],
    )

    bot_moduli.akademik_muddatlarni_korsatish(_xabar(7331001, matn="/deadlines"))
    assert "1-amaliy ish" in soxta_bot.javoblar[0][1]
    assert "2027-03-15 18:00" in soxta_bot.javoblar[0][1]

    oqishlar.clear()
    soxta_bot.javoblar.clear()
    bot_moduli.akademik_muddatlarni_korsatish(_xabar(7331002, matn="/deadlines"))
    assert oqishlar == []
    assert soxta_bot.javoblar[0][1] == "Ruxsat yo'q"


def test_akademik_menyu_faqat_egasining_chatiga_beriladi(bot_moduli, monkeypatch):
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)

    bot_moduli._buyruqlar_menyusini_yangilash()

    assert len(soxta_bot.menyular) == 4
    assert all(
        command.command != "schedule"
        for command in soxta_bot.menyular[0][0]
    )
    assert any(
        command.command == "schedule"
        for command in soxta_bot.menyular[2][0]
    )
    assert any(
        command.command == "hemis_sync"
        for command in soxta_bot.menyular[2][0]
    )


def test_hemis_fayl_importi_faqat_egasining_buyrugidan_keyin(bot_moduli, monkeypatch):
    from pathlib import Path

    soxta_bot = SoxtaBot()
    soxta_bot.yuklanadigan_baytlar = (
        Path(__file__).resolve().parents[1]
        .joinpath("data", "samples", "hemis_export_sample.json")
        .read_bytes()
    )
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)
    saqlangan = []
    natija = {
        "schedule_added": 2,
        "schedule_updated": 0,
        "schedule_unchanged": 0,
        "deadlines_added": 2,
        "deadlines_updated": 0,
        "deadlines_unchanged": 0,
    }
    monkeypatch.setattr(
        bot_moduli.hemis_sync,
        "import_payload",
        lambda data: saqlangan.append(data) or natija,
    )

    bot_moduli.hemis_importni_boshlash(_xabar(7331001, matn="/hemis_sync"))
    hujjatli_xabar = _xabar(7331001, matn=None)
    hujjatli_xabar.document = SimpleNamespace(
        file_id="sinov-id",
        file_name="hemis.json",
        file_size=len(soxta_bot.yuklanadigan_baytlar),
    )
    bot_moduli.hemis_json_faylini_import_qilish(hujjatli_xabar)

    assert saqlangan == [soxta_bot.yuklanadigan_baytlar]
    assert "Jadval: qo'shildi 2" in soxta_bot.javoblar[-1][1]
    assert "Jonli HEMIS tekshiruvi: o'tkazilmagan" in soxta_bot.javoblar[-1][1]


def test_begona_hemis_buyrugini_bajara_olmaydi(bot_moduli, monkeypatch):
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)
    yuklashlar = []
    monkeypatch.setattr(
        soxta_bot,
        "get_file",
        lambda file_id: yuklashlar.append(file_id),
    )

    bot_moduli.hemis_importni_boshlash(_xabar(7331002, matn="/hemis_sync"))
    hujjatli_xabar = _xabar(7331002, matn=None)
    hujjatli_xabar.document = SimpleNamespace(
        file_id="begona-id", file_name="hemis.json", file_size=10
    )
    bot_moduli.hemis_json_faylini_import_qilish(hujjatli_xabar)

    assert yuklashlar == []
    assert [javob[1] for javob in soxta_bot.javoblar] == ["Ruxsat yo'q", "Ruxsat yo'q"]
