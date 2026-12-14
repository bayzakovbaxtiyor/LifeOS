import importlib
import sys
from types import SimpleNamespace

import pytest

import database


EGASI_ID = 7331001


def _vosita(bazasi, nom="Sinov vositasi", soha="Dasturlash"):
    return database.add_tool_registry_entry(
        soha,
        nom,
        "https://example.com/project",
        "1.2.3",
        "Windows",
        created_by=EGASI_ID,
        db_path=bazasi,
    )


def test_migratsiya_takror_ishlaganda_reestr_va_holatlar_saqlanadi(sinov_bazasi):
    with database.connection_manager(sinov_bazasi) as conn:
        versions = [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
    assert versions[-1] == 21

    python = _vosita(sinov_bazasi, "Python muhiti")
    python = database.update_tool_registry_state(
        python["id"], "installed", "installed", "Sinov muhiti mavjud", EGASI_ID,
        db_path=sinov_bazasi,
    )
    takror = _vosita(sinov_bazasi, "Python muhiti")
    database.initialize_database(sinov_bazasi)
    qayta = database.get_tool_registry_entry(takror["id"], db_path=sinov_bazasi)

    assert takror["id"] == python["id"]
    assert qayta["installed_status"] == "installed"
    assert qayta["installed_evidence"] == "Sinov muhiti mavjud"
    assert qayta["installed_checked_at"]
    assert len(database.get_tools_registry("Dasturlash", db_path=sinov_bazasi)) == 1


def test_uch_holat_alohida_sana_va_dalil_bilan_yuritiladi(sinov_bazasi):
    tool = _vosita(sinov_bazasi)
    tool = database.update_tool_registry_state(
        tool["id"], "installed", "installed", "Mahalliy paketlar ro'yxatida bor", EGASI_ID,
        db_path=sinov_bazasi,
    )
    tool = database.update_tool_registry_state(
        tool["id"], "windows", "passed", "PowerShell sinovi muvaffaqiyatli", EGASI_ID,
        db_path=sinov_bazasi,
    )
    tool = database.update_tool_registry_state(
        tool["id"], "lifeos", "connected", "LifeOS ichidagi sinov chaqiruvi o'tdi", EGASI_ID,
        db_path=sinov_bazasi,
    )

    assert tool["installed_status"] == "installed"
    assert tool["windows_test_status"] == "passed"
    assert tool["lifeos_connection_status"] == "connected"
    assert tool["installed_checked_at"] and tool["installed_evidence"]
    assert tool["windows_tested_at"] and tool["windows_test_evidence"]
    assert tool["lifeos_connection_checked_at"] and tool["lifeos_connection_evidence"]


def test_versiya_ozgarsa_eski_tekshiruv_dalillari_tozalanadi(sinov_bazasi):
    tool = _vosita(sinov_bazasi)
    database.update_tool_registry_state(
        tool["id"], "windows", "passed", "Oldingi versiyada sinovdan o'tdi", EGASI_ID,
        db_path=sinov_bazasi,
    )
    updated = database.add_tool_registry_entry(
        "Dasturlash", "Sinov vositasi", "https://example.com/project", "2.0.0", "Windows",
        created_by=EGASI_ID, db_path=sinov_bazasi,
    )
    assert updated["windows_test_status"] == "not_tested"
    assert updated["windows_tested_at"] is None
    assert updated["windows_test_evidence"] is None


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/tool",
        "https://user:password@example.com/tool",
        "https://example.com/tool?token=secret",
        "https://example.com/tool#secret",
    ],
)
def test_manba_havolasida_https_va_maxfiy_qism_talab_qilinadi(sinov_bazasi, url):
    with pytest.raises(ValueError):
        database.add_tool_registry_entry(
            "Sinov", "Noto'g'ri manba", url, "aniqlanmagan", "Windows",
            created_by=EGASI_ID, db_path=sinov_bazasi,
        )


def test_tasdiq_qayd_etiladi_amma_hech_qanday_tashqi_amal_bajarilmaydi(sinov_bazasi):
    tool = _vosita(sinov_bazasi)
    request = database.create_tool_action_request(
        tool["id"], "run", "Sinov CLI ni bir marta ishga tushirish", EGASI_ID,
        db_path=sinov_bazasi,
    )
    repeated = database.create_tool_action_request(
        tool["id"], "install", "Boshqa amal", EGASI_ID, db_path=sinov_bazasi
    )
    with pytest.raises(database.DatabaseOperationError):
        database.decide_tool_action_request(
            request["action_id"], 42, True, db_path=sinov_bazasi
        )
    still_pending = database.get_tool_action_request(request["action_id"], db_path=sinov_bazasi)
    approved = database.decide_tool_action_request(
        request["action_id"], EGASI_ID, True, db_path=sinov_bazasi
    )
    statuses = database.get_tool_registry_entry(tool["id"], db_path=sinov_bazasi)

    assert request["status"] == "pending"
    assert repeated["already_pending"] is True
    assert repeated["action_id"] == request["action_id"]
    assert still_pending["status"] == "pending"
    assert approved["status"] == "approved"
    assert approved["decided_at"] and approved["decided_by"] == EGASI_ID
    assert statuses["installed_status"] == "unknown"
    assert statuses["lifeos_connection_status"] == "not_connected"


class _SoxtaBot:
    def __init__(self):
        self.javoblar = []
        self.xabarlar = []
        self.tugma_javoblari = []

    def reply_to(self, message, text, **kwargs):
        self.javoblar.append({"text": text, **kwargs})
        return SimpleNamespace(message_id=len(self.javoblar), chat=message.chat, text=text)

    def send_message(self, chat_id, text, **kwargs):
        self.xabarlar.append({"chat_id": chat_id, "text": text, **kwargs})
        return SimpleNamespace(
            message_id=len(self.xabarlar),
            chat=SimpleNamespace(id=chat_id, type="private"),
            text=text,
        )

    def answer_callback_query(self, callback_id, text="", **kwargs):
        self.tugma_javoblari.append({"id": callback_id, "text": text, **kwargs})

    def edit_message_reply_markup(self, **kwargs):
        return True


@pytest.fixture
def tools_bot(monkeypatch, sinov_bazasi):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:fake")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti_haqiqiy_emas")
    monkeypatch.setenv("ALLOWED_USER_ID", str(EGASI_ID))
    monkeypatch.setenv("ALLOWED_FORUM_CHAT_ID", "-1001234567890")
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    sys.modules.pop("telegram_bot", None)
    modul = importlib.import_module("telegram_bot")
    monkeypatch.setattr(modul.database, "DB_PATH", sinov_bazasi)
    soxta_bot = _SoxtaBot()
    monkeypatch.setattr(modul, "bot", soxta_bot)
    yield modul, soxta_bot
    sys.modules.pop("telegram_bot", None)


def _message(text, user_id=EGASI_ID, chat_id=None, chat_type="private"):
    return SimpleNamespace(
        text=text,
        from_user=SimpleNamespace(id=user_id, first_name="Sinov"),
        chat=SimpleNamespace(id=chat_id if chat_id is not None else user_id, type=chat_type),
    )


def test_tools_buyruqlari_egaga_holatlarni_korsatadi_va_alohida_tasdiq_soraydi(tools_bot, sinov_bazasi):
    modul, bot = tools_bot
    modul.vositani_reestrga_qoshish(_message(
        "/tool_add Sun'iy intellekt | Namuna yordamchi | https://example.com/assistant | 0.4 | Windows"
    ))
    tool = database.get_tools_registry("Sun'iy intellekt", db_path=sinov_bazasi)[0]
    modul.vosita_holatini_qayd_etish(_message(
        f"/tool_state {tool['id']} | o'rnatish | o'rnatilgan | Windows muhitida paket sifatida o'rnatilgan"
    ))
    modul.vosita_holatini_qayd_etish(_message(
        f"/tool_state {tool['id']} | windows | o'tdi | Sinov muhiti orqali chaqirildi"
    ))
    modul.vositalar_reestrini_korsatish(_message("/tools Sun'iy intellekt"))
    shown = bot.javoblar[-1]["text"]
    assert "o'rnatilgan" in shown
    assert "sinovdan o'tgan" in shown
    assert "ulanmagan" in shown
    assert "Sinov muhiti orqali chaqirildi" in shown

    modul.vosita_amali_uchun_tasdiq_sorash(_message(
        f"/tool_request {tool['id']} | ishga_tushirish | Faqat katalog CLI sinovini ishga tushirish"
    ))
    action_id = bot.javoblar[-1]["reply_markup"].keyboard[0][0].callback_data.split("_")[-1]
    request = database.get_tool_action_request(
        action_id,
        db_path=sinov_bazasi,
    )
    assert "https://example.com/assistant" in bot.javoblar[-1]["text"]
    assert "Kutilayotgan o'zgarish" in bot.javoblar[-1]["text"]
    assert "avtomatik bajarilmaydi" in bot.javoblar[-1]["text"]
    begona = SimpleNamespace(
        id="begona-tasdiq",
        data=f"tr_yes_{request['action_id']}",
        from_user=SimpleNamespace(id=42),
        message=SimpleNamespace(chat=SimpleNamespace(id=42, type="private"), message_id=2),
    )
    modul.vosita_tasdiq_tugmasi(begona)
    assert database.get_tool_action_request(action_id, db_path=sinov_bazasi)["status"] == "pending"
    callback = SimpleNamespace(
        id="tasdiq-sinovi",
        data=f"tr_yes_{request['action_id']}",
        from_user=SimpleNamespace(id=EGASI_ID),
        message=SimpleNamespace(chat=SimpleNamespace(id=EGASI_ID, type="private"), message_id=1),
    )
    modul.vosita_tasdiq_tugmasi(callback)
    assert "Tashqi amal ishga tushirilmadi" in bot.xabarlar[-1]["text"]
    current = database.get_tool_registry_entry(tool["id"], db_path=sinov_bazasi)
    assert current["lifeos_connection_status"] == "not_connected"


def test_tools_begona_akkauntga_yoki_guruhga_malumot_bermaydi(tools_bot):
    modul, bot = tools_bot
    before = len(bot.javoblar)
    modul.vositalar_reestrini_korsatish(_message("/tools", user_id=42))
    modul.vositalar_reestrini_korsatish(_message("/tools", chat_id=-1001234567890, chat_type="group"))
    assert len(bot.javoblar) == before + 2
    assert bot.javoblar[-2]["text"] == "Ruxsat yo'q"
    assert "faqat egasining shaxsiy chatida" in bot.javoblar[-1]["text"]
