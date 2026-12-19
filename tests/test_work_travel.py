import importlib
import sys
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

import database
import work_travel


EGASI_ID = 7331001


def _band(
    db_path, *, country="DE", program=work_travel.PROGRAM_NAME,
    stage="eligibility_check", requirement="Ishga moslik shartini tekshirish",
    year=2027, created_by=EGASI_ID, visalab_note=None,
    visalab_source_url=None,
):
    return database.add_program_milestone(
        country_code=country,
        program_name=program,
        program_year=year,
        stage=stage,
        requirement=requirement,
        next_action="Manbani topib talabni tekshirish",
        visalab_note=visalab_note,
        visalab_source_url=visalab_source_url,
        created_by=created_by,
        db_path=db_path,
    )


def test_migratsiya_19_milestone_va_xat_jadvallarini_takror_yaratmaydi(sinov_bazasi):
    database.initialize_database(sinov_bazasi)
    database.initialize_database(sinov_bazasi)
    with database.connection_manager(sinov_bazasi) as conn:
        versions = [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN (?, ?)",
                ("program_milestones", "wat_employer_letter_drafts"),
            )
        }
    assert versions[-1] == 28
    assert tables == {"program_milestones", "wat_employer_letter_drafts"}


def test_wat_germaniya_2027_ni_boshqa_davlatdan_ajratadi_va_unverifiedni_yopmaydi(
    sinov_bazasi,
):
    germany = _band(sinov_bazasi)
    _band(
        sinov_bazasi,
        country="US",
        program="AQSH yozgi dasturi",
        requirement="Boshqa davlat namunasi",
    )
    _band(
        sinov_bazasi,
        stage="employer_response",
        requirement="Ish beruvchiga murojaat yuborish",
    )

    next_item = database.get_next_program_milestone(db_path=sinov_bazasi)
    assert next_item["id"] == germany["id"]
    assert next_item["verification_status"] == "needs_check"
    assert next_item["official_source_url"] is None
    with pytest.raises(database.DatabaseOperationError, match="Avval rasmiy manbani tekshirib"):
        database.complete_program_milestone(germany["id"], EGASI_ID, db_path=sinov_bazasi)

    checked_on = datetime.now(ZoneInfo("Asia/Tashkent")).date().isoformat()
    checked = database.verify_program_milestone_source(
        germany["id"], "Rasmiy dastur manbasi", "https://example.gov/program-2027",
        checked_on, EGASI_ID, db_path=sinov_bazasi,
    )
    assert checked["verification_status"] == "owner_checked"
    assert checked["source_checked_by"] == EGASI_ID
    done = database.complete_program_milestone(germany["id"], EGASI_ID, db_path=sinov_bazasi)
    following = database.get_next_program_milestone(db_path=sinov_bazasi)
    assert done["task_status"] == "done"
    assert following["stage"] == "employer_response"
    assert following["requirement"] == "Ish beruvchiga murojaat yuborish"


def test_manzil_https_talab_qilinadi_va_takror_bosqich_dublikat_yaratmaydi(sinov_bazasi):
    first = _band(sinov_bazasi)
    second = _band(sinov_bazasi, requirement=" Ishga moslik  shartini tekshirish ")
    assert second["id"] == first["id"]
    assert second["already_exists"] is True
    with pytest.raises(ValueError, match="HTTPS"):
        database.verify_program_milestone_source(
            first["id"], "Manba", "http://example.gov/path",
            "2026-12-14", EGASI_ID, db_path=sinov_bazasi,
        )
    assert database.get_next_program_milestone(db_path=sinov_bazasi)["verification_status"] == "needs_check"


class _BotStub:
    def __init__(self):
        self.replies = []

    def reply_to(self, message, text, **kwargs):
        self.replies.append(text)
        return SimpleNamespace(message_id=len(self.replies), text=text)


@pytest.fixture
def wat_bot(monkeypatch, sinov_bazasi):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:sinov")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti_haqiqiy_emas")
    monkeypatch.setenv("ALLOWED_USER_ID", str(EGASI_ID))
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    sys.modules.pop("telegram_bot", None)
    module = importlib.import_module("telegram_bot")
    monkeypatch.setattr(module.database, "DB_PATH", sinov_bazasi)
    bot = _BotStub()
    monkeypatch.setattr(module, "bot", bot)
    yield module, bot
    sys.modules.pop("telegram_bot", None)


def _xabar(text, user_id=EGASI_ID, chat_type="private"):
    return SimpleNamespace(
        text=text,
        from_user=SimpleNamespace(id=user_id, first_name="Sinov"),
        chat=SimpleNamespace(id=user_id, type=chat_type),
    )


def test_wat_buyruqlari_manzbani_tasdiqlaydi_keyingi_bandni_chiqaradi_va_xatni_faqat_saqlaydi(
    wat_bot, sinov_bazasi,
):
    module, bot = wat_bot
    first = _band(sinov_bazasi)
    _band(
        sinov_bazasi,
        country="US",
        program="AQSH yozgi dasturi",
        requirement="AQSH namunasi hech qachon Germaniya javobida ko'rinmasin",
    )
    second = _band(
        sinov_bazasi,
        stage="employer_response",
        requirement="Ish beruvchidan javobni kutish",
    )

    module.work_and_travel_2027_ni_korsatish(_xabar("/wat"))
    assert "Tekshirish kerak" in bot.replies[-1]
    assert "AQSH namunasi" not in bot.replies[-1]
    assert "Germaniya Work and Travel 2027" in bot.replies[-1]

    today = datetime.now(ZoneInfo("Asia/Tashkent")).date().isoformat()
    module.work_and_travel_manbasini_tekshirish(
        _xabar(f"/wat_tekshir {first['id']} | Rasmiy sahifa | https://example.gov/info | {today}")
    )
    assert "Bot sahifa mazmunini mustaqil tekshirmadi" in bot.replies[-1]
    module.work_and_travel_bosqichini_yopish(_xabar(f"/wat_yop {first['id']}"))
    assert f"#{first['id']} bosqichi yopildi" in bot.replies[-1]
    assert f"Ochiq band: #{second['id']}" in bot.replies[-1]
    assert "Ish beruvchidan javob" in bot.replies[-1]

    module.work_and_travel_xat_qoralamasini_boshqarish(
        _xabar(f"/wat_xat {second['id']} | hiring@example.com | 2027-yilgi ish | "
               "Assalomu alaykum, ish davri va talablar haqida ma'lumot bersangiz.")
    )
    assert "Holat: qoralama" in bot.replies[-1]
    assert "o'zingiz yuboring" in bot.replies[-1]
    drafts = database.get_wat_employer_letter_drafts(second["id"], db_path=sinov_bazasi)
    assert len(drafts) == 1
    assert drafts[0]["status"] == "draft"
    assert drafts[0]["body"].startswith("Assalomu alaykum")


def test_wat_begona_akkaunt_va_guruhga_malumot_bermaydi(wat_bot):
    module, bot = wat_bot
    module.work_and_travel_2027_ni_korsatish(_xabar("/wat", user_id=42))
    assert bot.replies[-1] == "Ruxsat yo'q"
    module.work_and_travel_2027_ni_korsatish(_xabar("/wat", chat_type="group"))
    assert "faqat" in bot.replies[-1].lower()


def test_wat_add_visalabni_rasmiy_talabdan_alohida_saqlaydi(wat_bot, sinov_bazasi):
    module, bot = wat_bot
    module.work_and_travel_bosqichini_qoshish(
        _xabar(
            "/wat_add imkoniyatni_tekshirish | Dastur shartlarini aniqlash | - | - | - | - | "
            "Rasmiy manbadan shartlarni tekshirish | Visalab qo'shimcha izohi | "
            "https://example.com/visalab"
        )
    )
    milestone = database.get_next_program_milestone(db_path=sinov_bazasi)
    assert "Bosqich qo'shildi" in bot.replies[-1]
    assert milestone["verification_status"] == "needs_check"
    assert milestone["visalab_note"] == "Visalab qo'shimcha izohi"
    assert "Visalab qo'shimcha izohi, rasmiy talab emas" in bot.replies[-1]
