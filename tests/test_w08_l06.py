import importlib
import sys
from types import SimpleNamespace

import pytest

import ai_planner
import database


EGASI_ID = 7331001
SANA = "2026-12-14"


def test_21_migratsiya_mutolaa_va_salomatlik_jadvallarini_idempotent_yaratadi(sinov_bazasi):
    database.initialize_database(sinov_bazasi)
    database.initialize_database(sinov_bazasi)

    with database.connection_manager(sinov_bazasi) as conn:
        versions = [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN (?, ?)",
                ("reading_log", "wellness_log"),
            )
        }

    assert versions[-1] == 28
    assert tables == {"reading_log", "wellness_log"}


def test_haftalik_mutolaa_20_sahifa_sport_30_daqiqa_va_ekran_kiritilmagan(sinov_bazasi):
    database.record_reading_entry("Atom odatlar", "sahifa", 12, EGASI_ID, SANA, sinov_bazasi)
    database.record_reading_entry("Odatlar kuchi", "sahifa", 8, EGASI_ID, SANA, sinov_bazasi)
    database.record_wellness_log(
        30, 4, None, SANA, EGASI_ID, sinov_bazasi
    )
    database.save_daily_note(
        "Xulosa: bugun yaxshi o'tdi.\nJismoniy tiklanish qaydi:\n"
        "Sport: 30 daqiqa.\nFoydalanuvchi kiritgan charchoq: 4/5.\nEkran vaqti: kiritilmagan.",
        note_date=SANA,
        db_path=sinov_bazasi,
    )

    facts = database.get_weekly_review_data(end_date=SANA, days=7, db_path=sinov_bazasi)

    assert facts["reading_summary"] == {"pages": 20, "minutes": 0, "entries_count": 2}
    assert facts["wellness_summary"]["sport_minutes"] == 30
    assert facts["wellness_summary"]["screen_minutes"] is None
    ai_facts = ai_planner._haftalik_ai_uchun_faktlar(facts)
    assert ai_facts["reading_summary"]["pages"] == 20
    assert ai_facts["wellness_summary"] == {"sport_minutes": 30, "sport_days_count": 1}
    assert "reading_logs" not in ai_facts
    assert "wellness_logs" not in ai_facts
    assert "Jismoniy tiklanish qaydi" not in ai_facts["daily_notes"][0]["content"]
    assert "charchoq" not in ai_facts["daily_notes"][0]["content"]
    report = ai_planner._haftalik_hisobot_matnini_tuzish(
        facts,
        {
            "facts_summary": "Bazada ikki mutolaa qaydi bor.",
            "answers_summary": "Foydalanuvchi javoblari qayd qilindi.",
            "next_week_suggestions": ["Birinchi taklif", "Ikkinchi taklif", "Uchinchi taklif"],
        },
    )
    assert "O'qilgan sahifalar: 20 sahifa" in report
    assert "Sport: 30 daqiqa" in report
    assert "Ekran vaqti: kiritilmagan." in report


def test_haftalik_ekran_vaqtiga_faqat_kiritilgan_qaydlar_qoshiladi(sinov_bazasi):
    database.record_wellness_log(20, 2, None, "2026-12-09", EGASI_ID, sinov_bazasi)
    database.record_wellness_log(10, 3, 45, "2026-12-11", EGASI_ID, sinov_bazasi)
    database.record_wellness_log(0, 2, None, "2026-12-12", EGASI_ID, sinov_bazasi)

    facts = database.get_weekly_review_data(end_date=SANA, days=7, db_path=sinov_bazasi)

    assert facts["wellness_summary"]["sport_minutes"] == 30
    assert facts["wellness_summary"]["screen_minutes"] == 45
    assert facts["wellness_summary"]["screen_entries_count"] == 1


def test_sayrni_rad_etish_qaydni_saqlaydi_va_qayta_bosish_yangi_vazifa_ochmaydi(sinov_bazasi):
    database.record_wellness_log(30, 5, None, SANA, EGASI_ID, sinov_bazasi)
    original_note = database.save_daily_note("Xulosa: bugungi qayd", note_date=SANA, db_path=sinov_bazasi)

    result = database.respond_to_walk_suggestion(SANA, "rejected", EGASI_ID, sinov_bazasi)
    second = database.respond_to_walk_suggestion(SANA, "accepted", EGASI_ID, sinov_bazasi)

    assert result["walk_suggestion_status"] == "rejected"
    assert result["already_decided"] is False
    assert second["already_decided"] is True
    assert second["walk_suggestion_status"] == "rejected"
    assert database.get_daily_note(SANA, sinov_bazasi)["content"] == original_note["content"]
    assert database.get_tasks(db_path=sinov_bazasi) == []


def test_sayrni_qabul_qilish_bitta_vazifa_yaratadi(sinov_bazasi):
    database.record_wellness_log(15, 4, None, SANA, EGASI_ID, sinov_bazasi)

    result = database.respond_to_walk_suggestion(SANA, "accepted", EGASI_ID, sinov_bazasi)
    second = database.respond_to_walk_suggestion(SANA, "accepted", EGASI_ID, sinov_bazasi)

    tasks = database.get_tasks(db_path=sinov_bazasi)
    assert result["walk_task_id"] == tasks[0]["id"]
    assert second["already_decided"] is True
    assert len(tasks) == 1
    assert tasks[0]["title"] == f"Kechki sayr {SANA}"


@pytest.fixture
def bot_moduli(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:sinov")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti_haqiqiy_emas")
    monkeypatch.setenv("ALLOWED_USER_ID", str(EGASI_ID))
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    sys.modules.pop("telegram_bot", None)
    module = importlib.import_module("telegram_bot")
    yield module
    sys.modules.pop("telegram_bot", None)


class SoxtaBot:
    def __init__(self):
        self.xabarlar = []
        self.javoblar = []
        self.son = 1

    def _xabar(self, chat_id, matn, tugmalar=None):
        xabar = SimpleNamespace(
            message_id=self.son,
            chat=SimpleNamespace(id=chat_id, type="private"),
            text=matn,
            reply_markup=tugmalar,
        )
        self.son += 1
        self.xabarlar.append(xabar)
        return xabar

    def reply_to(self, message, matn, **kwargs):
        return self._xabar(message.chat.id, matn, kwargs.get("reply_markup"))

    def send_message(self, chat_id, matn, **kwargs):
        return self._xabar(chat_id, matn, kwargs.get("reply_markup"))

    def answer_callback_query(self, callback_id, matn="", **kwargs):
        self.javoblar.append((callback_id, matn))

    def register_next_step_handler(self, message, handler, *args, **kwargs):
        self.javoblar.append(("next_step", handler, args, kwargs))


def _xabar(matn):
    return SimpleNamespace(
        from_user=SimpleNamespace(id=EGASI_ID, first_name="Sinovchi"),
        chat=SimpleNamespace(id=EGASI_ID, type="private"),
        text=matn,
    )


def test_mutolaa_va_salomatlik_buyruqlari_egasining_mahalliy_bazasiga_yozadi(
    bot_moduli, monkeypatch, sinov_bazasi
):
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)
    monkeypatch.setattr(bot_moduli.database, "DB_PATH", sinov_bazasi)

    bot_moduli.mutolaa_qaydini_boshqarish(
        _xabar(f"/mutolaa Atom odatlar | sahifa | 12 | {SANA}")
    )
    bot_moduli.sport_qaydini_boshqarish(
        _xabar(f"/salomatlik 30 | 4 | - | {SANA}")
    )

    assert "12 sahifa" in soxta_bot.xabarlar[0].text
    assert "sport 30 daqiqa" in soxta_bot.xabarlar[1].text
    assert "ekran vaqti kiritilmagan" in soxta_bot.xabarlar[1].text
    assert database.get_reading_logs(db_path=sinov_bazasi)[0]["book_title"] == "Atom odatlar"
    wellness = database.get_wellness_log(SANA, sinov_bazasi)
    assert wellness["sport_minutes"] == 30
    assert wellness["fatigue_rating"] == 4
    assert wellness["screen_minutes"] is None


def test_mutolaa_va_salomatlik_buyruqlari_begona_foydalanuvchiga_yopiq(
    bot_moduli, monkeypatch
):
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)
    begona = SimpleNamespace(
        from_user=SimpleNamespace(id=EGASI_ID + 1, first_name="Sinovchi"),
        chat=SimpleNamespace(id=EGASI_ID + 1, type="private"),
        text="/salomatlik",
    )

    bot_moduli.sport_qaydini_boshqarish(begona)

    assert soxta_bot.xabarlar[-1].text == "Ruxsat yo'q"


def test_note_yuqori_charchoqda_avval_saqlaydi_va_rad_etish_qaydga_tasir_qilmaydi(
    bot_moduli, monkeypatch, sinov_bazasi
):
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)
    monkeypatch.setattr(bot_moduli.database, "DB_PATH", sinov_bazasi)
    monkeypatch.setattr(bot_moduli, "_kun_sanasini_olish", lambda: SANA)

    asl_wellness = database.get_wellness_log
    asl_save_note = database.save_daily_note
    asl_tasks = database.get_tasks
    asl_progress = database.get_task_progress
    asl_plan = database.get_daily_plan
    monkeypatch.setattr(
        bot_moduli.database,
        "get_wellness_log",
        lambda log_date=None, **kwargs: asl_wellness(log_date, db_path=sinov_bazasi),
    )
    monkeypatch.setattr(
        bot_moduli.database,
        "save_daily_note",
        lambda content, note_date=None, **kwargs: asl_save_note(content, note_date, sinov_bazasi),
    )
    monkeypatch.setattr(bot_moduli.database, "get_tasks", lambda **kwargs: asl_tasks(db_path=sinov_bazasi))
    monkeypatch.setattr(
        bot_moduli.database,
        "get_task_progress",
        lambda **kwargs: asl_progress(db_path=sinov_bazasi),
    )
    monkeypatch.setattr(
        bot_moduli.database,
        "get_daily_plan",
        lambda note_date=None, **kwargs: asl_plan(note_date, sinov_bazasi),
    )
    database.record_wellness_log(30, 4, None, SANA, EGASI_ID, sinov_bazasi)

    bot_moduli.kun_yakuni_qaydini_saqlash(_xabar("Xulosa: yaxshi kun"))

    saved = database.get_daily_note(SANA, sinov_bazasi)
    assert "Sport: 30 daqiqa." in saved["content"]
    assert "Ekran vaqti: kiritilmagan." in saved["content"]
    assert "ixtiyoriy" in soxta_bot.xabarlar[-1].text
    markup = soxta_bot.xabarlar[-1].reply_markup
    assert {button.callback_data for row in markup.keyboard for button in row} == {
        f"wl_yes_{SANA}", f"wl_no_{SANA}"
    }

    callback = SimpleNamespace(
        id="sinov-callback",
        data=f"wl_no_{SANA}",
        from_user=SimpleNamespace(id=EGASI_ID),
        message=SimpleNamespace(chat=SimpleNamespace(id=EGASI_ID, type="private")),
    )
    bot_moduli.tugma_bosilganda(callback)
    assert database.get_daily_note(SANA, sinov_bazasi)["content"] == saved["content"]
    assert asl_wellness(SANA, db_path=sinov_bazasi)["walk_suggestion_status"] == "rejected"
    assert asl_tasks(db_path=sinov_bazasi) == []


def test_review_boshlanishida_mutolaa_sport_va_kiritilmagan_ekran_vaqtini_chiqaradi(
    bot_moduli, monkeypatch, sinov_bazasi
):
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)
    database.record_reading_entry("Atom odatlar", "pages", 12, EGASI_ID, SANA, sinov_bazasi)
    database.record_reading_entry("Odatlar kuchi", "pages", 8, EGASI_ID, SANA, sinov_bazasi)
    database.record_wellness_log(30, 3, None, SANA, EGASI_ID, sinov_bazasi)
    asl_facts = database.get_weekly_review_data
    asl_review = database.get_weekly_review
    monkeypatch.setattr(
        bot_moduli.database,
        "get_weekly_review_data",
        lambda **kwargs: asl_facts(**kwargs, db_path=sinov_bazasi),
    )
    monkeypatch.setattr(
        bot_moduli.database,
        "get_weekly_review",
        lambda week_start, week_end: asl_review(week_start, week_end, db_path=sinov_bazasi),
    )

    bot_moduli.haftalik_tahlilni_boshlash(_xabar("/review"))

    text = soxta_bot.xabarlar[-1].text
    assert "Mutolaa: 20 sahifa" in text
    assert "Sport: 30 daqiqa" in text
    assert "Ekran vaqti: kiritilmagan." in text
