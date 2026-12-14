import importlib
import sys
from datetime import date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

import ai_planner
import database


@pytest.fixture
def bot_moduli(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:fake")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti_haqiqiy_emas")
    monkeypatch.setenv("ALLOWED_USER_ID", "7331001")
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    sys.modules.pop("telegram_bot", None)
    modul = importlib.import_module("telegram_bot")
    yield modul
    sys.modules.pop("telegram_bot", None)


class SinovBot:
    def __init__(self):
        self.xabarlar = []
        self.tasdiqlar = []
        self.keyingi_id = 1

    def _yangi_xabar(self, chat_id, text, reply_markup=None):
        xabar = SimpleNamespace(
            message_id=self.keyingi_id,
            chat=SimpleNamespace(id=chat_id, type="private"),
            text=text,
            reply_markup=reply_markup,
        )
        self.keyingi_id += 1
        self.xabarlar.append(xabar)
        return xabar

    def reply_to(self, message, text, **kwargs):
        return self._yangi_xabar(message.chat.id, text, kwargs.get("reply_markup"))

    def send_message(self, chat_id, text, **kwargs):
        return self._yangi_xabar(chat_id, text, kwargs.get("reply_markup"))

    def edit_message_text(self, chat_id, message_id, text, **kwargs):
        for xabar in self.xabarlar:
            if xabar.message_id == message_id:
                xabar.text = text
                xabar.reply_markup = kwargs.get("reply_markup")
                return xabar
        return self._yangi_xabar(chat_id, text, kwargs.get("reply_markup"))

    def edit_message_reply_markup(self, **kwargs):
        self.tasdiqlar.append(kwargs)

    def answer_callback_query(self, callback_id, text="", **kwargs):
        self.tasdiqlar.append((callback_id, text))


def _foydalanuvchi_xabari(matn):
    return SimpleNamespace(
        from_user=SimpleNamespace(id=7331001, first_name="Sinovchi"),
        chat=SimpleNamespace(id=7331001, type="private"),
        text=matn,
    )


def test_jadval_reja_tasdiq_bugungi_reja_oqimi(bot_moduli, sinov_bazasi, monkeypatch):
    bugun = datetime.now(ZoneInfo("Asia/Tashkent")).date()
    sana = bugun.isoformat()
    dars = database.add_class_schedule(
        bugun.isoweekday(), "09:00", "10:20", "Oliy matematika", "Ma'ruza",
        valid_from=sana, db_path=sinov_bazasi,
    )
    database.add_academic_deadline(
        "Oliy matematika", "1-amaliy ish", "2026-12-20", "18:00",
        db_path=sinov_bazasi,
    )
    vazifa = database.add_task("Hisobot tayyorlash", "Universitet", db_path=sinov_bazasi)

    for nom in (
        "get_class_schedule", "get_academic_deadlines", "get_latest_academic_sync",
        "get_busy_intervals", "get_daily_plan_blocks", "get_tasks", "get_task_progress",
        "get_daily_plan", "save_daily_plan_with_blocks",
    ):
        asl_funksiyasi = getattr(database, nom)

        def vaqtinchalik_bazaga_yollash(*args, _asl=asl_funksiyasi, **kwargs):
            kwargs["db_path"] = sinov_bazasi
            return _asl(*args, **kwargs)

        monkeypatch.setattr(database, nom, vaqtinchalik_bazaga_yollash)

    monkeypatch.setattr(bot_moduli, "_kun_sanasini_olish", lambda: sana)
    monkeypatch.setattr(ai_planner, "_bugungi_sana", lambda _zona: date.fromisoformat(sana))
    monkeypatch.setattr(ai_planner, "_profilni_oqish", lambda: {})
    monkeypatch.setattr(
        ai_planner,
        "_geminidan_json_olish",
        lambda *_args, **_kwargs: ({
            "tasks": [{"task_id": vazifa["id"], "duration_minutes": 90, "reason": "Muhim ish"}],
            "total_minutes": 90,
            "summary": "Sinov rejasi",
        }, "sinov-model"),
    )
    asl_reja = ai_planner.reja_taklifini_tuzish
    asl_qayta_hisob = ai_planner.reja_vaqtlarini_qayta_hisoblash
    monkeypatch.setattr(
        bot_moduli, "reja_taklifini_tuzish",
        lambda **kwargs: asl_reja(db_path=sinov_bazasi, **kwargs),
    )
    monkeypatch.setattr(
        bot_moduli, "reja_vaqtlarini_qayta_hisoblash",
        lambda taklif: asl_qayta_hisob(taklif, db_path=sinov_bazasi),
    )
    monkeypatch.setattr(bot_moduli, "ai_sorovga_ruxsat_olish", lambda _user: (True, 0))
    monkeypatch.setattr(bot_moduli, "ai_sorov_yakunlandi", lambda _user: None)

    soxta_bot = SinovBot()
    monkeypatch.setattr(bot_moduli, "bot", soxta_bot)

    bot_moduli.universitet_jadvalini_korsatish(_foydalanuvchi_xabari("/schedule"))
    assert "09:00" in soxta_bot.xabarlar[-1].text
    assert "10:20" in soxta_bot.xabarlar[-1].text
    assert "Oliy matematika" in soxta_bot.xabarlar[-1].text

    bot_moduli.akademik_muddatlarni_korsatish(_foydalanuvchi_xabari("/deadlines"))
    assert "1-amaliy ish" in soxta_bot.xabarlar[-1].text

    bot_moduli.ai_reja_tg(_foydalanuvchi_xabari("/plan 09:00-12:00"))
    pending_key = (7331001, 7331001)
    pending = bot_moduli.PENDING_PLANS[pending_key]
    assert pending["taklif"].task_blocks[0]["start_time"] == "10:20"
    assert pending["taklif"].task_blocks[0]["end_time"] == "11:50"
    assert database.get_daily_plan(sana, db_path=sinov_bazasi) is None

    callback = SimpleNamespace(
        id="sinov-tasdiq",
        data=f"pc_{pending['token']}",
        from_user=SimpleNamespace(id=7331001),
        message=SimpleNamespace(
            message_id=soxta_bot.xabarlar[-1].message_id,
            chat=SimpleNamespace(id=7331001, type="private"),
        ),
    )
    bot_moduli.reja_tugmasi_bosilganda(callback)

    bot_moduli.bugungi_rejani_korsatish(_foydalanuvchi_xabari("/today"))
    tasdiqlangan = database.get_daily_plan(sana, db_path=sinov_bazasi)
    bloklar = database.get_daily_plan_blocks(sana, db_path=sinov_bazasi)
    assert tasdiqlangan is not None
    assert "10:20-11:50" in soxta_bot.xabarlar[-1].text
    assert [(b["start_time"], b["end_time"]) for b in bloklar] == [("10:20", "11:50")]
    assert all(
        blok["end_time"] <= dars["start_time"] or blok["start_time"] >= dars["end_time"]
        for blok in bloklar
    )
