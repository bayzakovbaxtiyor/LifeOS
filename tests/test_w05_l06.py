import importlib
import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

import ai_planner
import database
import hemis_sync


def test_imtihon_bahosi_65_saqlanadi_va_101_rad_etiladi(sinov_bazasi):
    yozuv = database.add_exam_prep_item(
        "Fizika", "Mexanika", exam_date="2027-03-15", mastery_score=65,
        db_path=sinov_bazasi,
    )
    database.update_exam_prep_item(yozuv["id"], status="done", db_path=sinov_bazasi)
    qayta_ochilgan = database.update_exam_prep_item(
        yozuv["id"], status="pending", db_path=sinov_bazasi
    )

    assert qayta_ochilgan["mastery_score"] == 65
    assert qayta_ochilgan["exam_date"] == "2027-03-15"
    with pytest.raises(ValueError, match="0 dan 100 gacha"):
        database.add_exam_prep_item(
            "Fizika", "Mexanika", exam_date="2027-03-15", mastery_score=101,
            db_path=sinov_bazasi,
        )
    with pytest.raises(ValueError, match="0 dan 100 gacha"):
        database.update_exam_prep_item(
            yozuv["id"], mastery_score=101, db_path=sinov_bazasi
        )


def test_ai_togaragi_filtri_faqat_belgilangan_sohani_qaytaradi(sinov_bazasi):
    ai_vazifa = database.add_task("Modelni o'rganish", "AI_Togaragi", db_path=sinov_bazasi)
    database.add_task("Ingliz tili", "IELTS", db_path=sinov_bazasi)

    filtrlangan = database.get_tasks(domain="AI_Togaragi", db_path=sinov_bazasi)

    assert [v["id"] for v in filtrlangan] == [ai_vazifa["id"]]


def test_hemis_portali_uzilganda_mahalliy_jadval_va_reja_ishlaydi(sinov_bazasi, monkeypatch):
    namunaviy_fayl = Path(__file__).resolve().parents[1] / "data" / "samples" / "hemis_export_sample.json"
    hemis_sync.import_file(namunaviy_fayl, db_path=sinov_bazasi)
    database.set_academic_live_check_status("demo-otm", "failed", db_path=sinov_bazasi)

    def portal_uzildi(*_args, **_kwargs):
        raise hemis_sync.HemisImportError("Sinovda HEMIS portali uzildi.")

    monkeypatch.setattr(hemis_sync, "import_payload", portal_uzildi)
    with pytest.raises(hemis_sync.HemisImportError):
        hemis_sync.import_payload(b"sinov")

    darslar = database.get_class_schedule(on_date="2026-12-07", db_path=sinov_bazasi)
    muddatlar = database.get_academic_deadlines(db_path=sinov_bazasi)
    assert darslar[0]["subject"] == "Oliy matematika"
    assert muddatlar[0]["title"] == "1-amaliy ish"
    assert database.get_latest_academic_sync(sinov_bazasi)["live_check_status"] == "failed"

    vazifa = database.add_task("Mahalliy reja vazifasi", "Umumiy", db_path=sinov_bazasi)
    monkeypatch.setattr(ai_planner, "_bugungi_sana", lambda _zona: date(2026, 12, 7))
    monkeypatch.setattr(ai_planner, "_profilni_oqish", lambda: {})
    monkeypatch.setattr(
        ai_planner,
        "_geminidan_json_olish",
        lambda *_args, **_kwargs: ({
            "tasks": [{"task_id": vazifa["id"], "duration_minutes": 30, "reason": "Tayyorgarlik"}],
            "total_minutes": 30,
            "summary": "Mahalliy jadvaldan tuzilgan reja",
        }, "sinov-model"),
    )
    taklif = ai_planner.reja_taklifini_tuzish(
        available_minutes=90,
        db_path=sinov_bazasi,
        available_from="08:00",
        available_until="12:00",
    )
    assert taklif.task_blocks[0]["start_time"] == "08:00"
    assert taklif.task_blocks[0]["end_time"] == "08:30"


@pytest.fixture
def bot_moduli(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghi")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti_haqiqiy_emas")
    monkeypatch.setenv("ALLOWED_USER_ID", "7331001")
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    sys.modules.pop("telegram_bot", None)
    return importlib.import_module("telegram_bot")


class SoxtaBot:
    def __init__(self):
        self.xabarlar = []
        self.javoblar = []
        self.son = 1

    def _xabar(self, chat_id, matn, tugmalar=None):
        natija = SimpleNamespace(
            message_id=self.son,
            chat=SimpleNamespace(id=chat_id, type="private"),
            text=matn,
            reply_markup=tugmalar,
        )
        self.son += 1
        self.xabarlar.append(natija)
        return natija

    def reply_to(self, message, matn, **kwargs):
        return self._xabar(message.chat.id, matn, kwargs.get("reply_markup"))

    def send_message(self, chat_id, matn, **kwargs):
        return self._xabar(chat_id, matn, kwargs.get("reply_markup"))

    def edit_message_text(self, chat_id, message_id, text, **kwargs):
        for xabar in self.xabarlar:
            if xabar.message_id == message_id:
                xabar.text = text
                xabar.reply_markup = kwargs.get("reply_markup")
                return xabar
        return self._xabar(chat_id, text, kwargs.get("reply_markup"))

    def edit_message_reply_markup(self, **kwargs):
        self.javoblar.append(("tugmalar", kwargs))

    def answer_callback_query(self, callback_id, matn="", **kwargs):
        self.javoblar.append((callback_id, matn))


def _xabar(user_id, matn):
    return SimpleNamespace(
        from_user=SimpleNamespace(id=user_id, first_name="Sinovchi"),
        chat=SimpleNamespace(id=user_id, type="private"),
        text=matn,
    )


def _callback(user_id, amal, token, message_id):
    return SimpleNamespace(
        id="sinov-callback",
        data=f"ac_{amal}_{token}",
        from_user=SimpleNamespace(id=user_id),
        message=SimpleNamespace(
            message_id=message_id,
            chat=SimpleNamespace(id=user_id, type="private"),
        ),
    )


def test_addexam_va_exams_65_foizni_korsatadi(bot_moduli, monkeypatch, sinov_bazasi):
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)
    asl_qoshish = database.add_exam_prep_item
    asl_olish = database.get_exam_prep_items
    monkeypatch.setattr(
        bot_moduli.database, "add_exam_prep_item",
        lambda *args, **kwargs: asl_qoshish(*args, db_path=sinov_bazasi, **kwargs),
    )
    monkeypatch.setattr(
        bot_moduli.database, "get_exam_prep_items",
        lambda *args, **kwargs: asl_olish(*args, db_path=sinov_bazasi, **kwargs),
    )

    bot_moduli.imtihon_mavzusi_qoshish(_xabar(7331001, "/addexam Fizika | 2027-03-15 | Mexanika | 65"))
    bot_moduli.imtihonga_tayyorgarlikni_korsatish(_xabar(7331001, "/exams"))

    assert "O'zlashtirish: 65 foiz" in soxta_bot.xabarlar[0].text
    assert "Mexanika | 65 foiz" in soxta_bot.xabarlar[1].text
    bot_moduli.imtihon_mavzusi_qoshish(_xabar(7331001, "/addexam Fizika | 2027-03-15 | Mexanika | 101"))
    assert "0 dan 100 gacha" in soxta_bot.xabarlar[-1].text
    assert len(asl_olish(status=None, db_path=sinov_bazasi)) == 1


def test_ai_togaragi_konspekti_faqat_tasdiqlanganda_saqlanadi(bot_moduli, monkeypatch, sinov_bazasi):
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)
    monkeypatch.setattr(bot_moduli, "ai_sorovga_ruxsat_olish", lambda _user: (True, 0))
    monkeypatch.setattr(bot_moduli, "ai_sorov_yakunlandi", lambda _user: None)
    monkeypatch.setattr(
        bot_moduli,
        "ai_togaragi_konspektini_tuzish",
        lambda _mavzu: "AI to'garagi konspekti\nAsosiy tushunchalar: sinov.",
    )
    asl_qoshish = database.add_ai_club_note
    asl_olish = database.get_ai_club_notes
    monkeypatch.setattr(
        bot_moduli.database, "add_ai_club_note",
        lambda mavzu, matn: asl_qoshish(mavzu, matn, db_path=sinov_bazasi),
    )
    monkeypatch.setattr(
        bot_moduli.database, "get_ai_club_notes",
        lambda *args, **kwargs: asl_olish(*args, db_path=sinov_bazasi, **kwargs),
    )

    bot_moduli.ai_togaragi_boshqarish(_xabar(7331001, "/aitogaragi Neyron tarmog'i"))
    pending_key = (7331001, 7331001)
    token = bot_moduli.PENDING_AI_CLUB_NOTES[pending_key]["token"]
    assert asl_olish(db_path=sinov_bazasi) == []

    bot_moduli.tugma_bosilganda(_callback(7331001, "save", token, soxta_bot.xabarlar[-1].message_id))
    saqlangan = asl_olish(db_path=sinov_bazasi)
    assert len(saqlangan) == 1
    assert saqlangan[0]["topic"] == "Neyron tarmog'i"
    assert pending_key not in bot_moduli.PENDING_AI_CLUB_NOTES


def test_ai_togaragi_vazifa_filtri_botda_ishlaydi(bot_moduli, monkeypatch, sinov_bazasi):
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)
    ai_vazifa = database.add_task("LLM mavzusi", "AI_Togaragi", db_path=sinov_bazasi)
    database.add_task("Reading", "IELTS", db_path=sinov_bazasi)
    asl_olish = database.get_tasks
    monkeypatch.setattr(
        bot_moduli.database, "get_tasks",
        lambda *args, **kwargs: asl_olish(*args, db_path=sinov_bazasi, **kwargs),
    )

    bot_moduli.vazifalar_royxati(_xabar(7331001, "/tasks AI_Togaragi"))

    assert f"#{ai_vazifa['id']}" in soxta_bot.xabarlar[-1].text
    assert "LLM mavzusi" in soxta_bot.xabarlar[-1].text
    assert "Reading" not in soxta_bot.xabarlar[-1].text


def test_bot_uzilishda_jadval_muddat_va_reja_manbasini_korsatadi(
    bot_moduli, sinov_bazasi, monkeypatch
):
    namunaviy_fayl = Path(__file__).resolve().parents[1] / "data" / "samples" / "hemis_export_sample.json"
    hemis_sync.import_file(namunaviy_fayl, db_path=sinov_bazasi)
    database.set_academic_live_check_status("demo-otm", "failed", db_path=sinov_bazasi)
    vazifa = database.add_task("Offline reja sinovi", "Universitet", db_path=sinov_bazasi)

    class BelgilanganSana(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 7, 12, 0, tzinfo=tz)

    monkeypatch.setattr(bot_moduli, "datetime", BelgilanganSana)
    monkeypatch.setattr(bot_moduli, "_kun_sanasini_olish", lambda: "2026-12-07")
    asl_jadval = database.get_class_schedule
    asl_muddatlar = database.get_academic_deadlines
    asl_sinxron = database.get_latest_academic_sync
    monkeypatch.setattr(
        bot_moduli.database, "get_class_schedule",
        lambda **kwargs: asl_jadval(
            weekday=kwargs.get("weekday"), on_date=kwargs.get("on_date"),
            db_path=kwargs.get("db_path", sinov_bazasi),
        ),
    )
    monkeypatch.setattr(
        bot_moduli.database, "get_academic_deadlines",
        lambda **kwargs: asl_muddatlar(
            status=kwargs.get("status", "pending"),
            start_date=kwargs.get("start_date"), end_date=kwargs.get("end_date"),
            db_path=kwargs.get("db_path", sinov_bazasi),
        ),
    )
    monkeypatch.setattr(
        bot_moduli.database, "get_latest_academic_sync",
        lambda **_kwargs: asl_sinxron(db_path=sinov_bazasi),
    )
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)

    bot_moduli.universitet_jadvalini_korsatish(_xabar(7331001, "/schedule"))
    bot_moduli.akademik_muddatlarni_korsatish(_xabar(7331001, "/deadlines"))
    assert "Oliy matematika" in soxta_bot.xabarlar[-2].text
    assert "uzilgan; mahalliy nusxa ishlatilmoqda" in soxta_bot.xabarlar[-2].text
    assert "1-amaliy ish" in soxta_bot.xabarlar[-1].text
    assert "Oxirgi HEMIS importi: " in soxta_bot.xabarlar[-1].text
    assert "Toshkent vaqti" in soxta_bot.xabarlar[-1].text

    monkeypatch.setattr(ai_planner, "_bugungi_sana", lambda _zona: date(2026, 12, 7))
    monkeypatch.setattr(ai_planner, "_profilni_oqish", lambda: {})
    monkeypatch.setattr(
        ai_planner,
        "_geminidan_json_olish",
        lambda *_args, **_kwargs: ({
            "tasks": [{"task_id": vazifa["id"], "duration_minutes": 30, "reason": "Mahalliy yozuv"}],
            "total_minutes": 30,
            "summary": "Mahalliy jadvalga moslandi",
        }, "sinov-model"),
    )
    asl_reja = ai_planner.reja_taklifini_tuzish
    monkeypatch.setattr(
        bot_moduli, "reja_taklifini_tuzish",
        lambda **kwargs: asl_reja(db_path=sinov_bazasi, **kwargs),
    )
    monkeypatch.setattr(bot_moduli, "ai_sorovga_ruxsat_olish", lambda _user: (True, 0))
    monkeypatch.setattr(bot_moduli, "ai_sorov_yakunlandi", lambda _user: None)
    bot_moduli.ai_reja_tg(_xabar(7331001, "/plan 08:00-12:00"))

    reja_matni = "\n".join(xabar.text for xabar in soxta_bot.xabarlar)
    assert "08:00-08:30" in reja_matni
    assert "Oxirgi HEMIS importi" in reja_matni
    assert "Jonli HEMIS tekshiruvi: uzilgan" in reja_matni
