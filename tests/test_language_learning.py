import importlib
import sys
from datetime import date
from types import SimpleNamespace

import pytest

import database
import language_learning


EGASI_ID = 7331001
SOURCE_URL = "https://example.com/articles/learning"


def _kartalar():
    return [
        {"word": "deliberate", "meaning": "maqsadli"},
        {"word": "evidence", "meaning": "dalil"},
        {"word": "sustain", "meaning": "davom ettirmoq"},
        {"word": "insight", "meaning": "teran tushuncha"},
        {"word": "allocate", "meaning": "taqsimlamoq"},
    ]


def test_migratsiya_takror_ishlaganda_til_jadvallari_saqlanadi(sinov_bazasi):
    database.initialize_database(sinov_bazasi)
    database.initialize_database(sinov_bazasi)
    with database.connection_manager(sinov_bazasi) as conn:
        versions = [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN (?, ?)",
                ("language_tracker", "vocab_cards"),
            )
        }
    assert versions[-1] == 28
    assert tables == {"language_tracker", "vocab_cards"}


def test_ruxsatli_maqoladan_beshta_noyob_karta_saqlanib_takror_import_dublikat_qilmaydi(
    sinov_bazasi,
):
    args = {
        "language": "en",
        "source_title": "Learning through practice",
        "source_url": SOURCE_URL,
        "permission_evidence": "Maqoladan foydalanish sharti egasi tomonidan tekshirildi",
        "cards": _kartalar(),
        "today": date(2026, 12, 14),
        "db_path": sinov_bazasi,
    }
    first = database.add_vocab_cards_from_article(**args)
    second = database.add_vocab_cards_from_article(**args)
    saved = database.get_vocab_cards("en", db_path=sinov_bazasi)
    changed_selection = _kartalar()
    changed_selection[0] = {"word": "different", "meaning": "boshqa"}

    assert first["inserted_count"] == 5
    assert len({card["word_key"] for card in first["cards"]}) == 5
    assert second["inserted_count"] == 0
    assert second["existing_count"] == 5
    assert len(saved) == 5
    assert {card["next_review_date"] for card in saved} == {"2026-12-15"}
    assert all(card["source_url"] == SOURCE_URL for card in saved)
    assert all(card["permission_evidence"] for card in saved)
    with pytest.raises(database.DatabaseConstraintError, match="boshqa beshta so'z"):
        database.add_vocab_cards_from_article(**{**args, "cards": changed_selection})
    assert len(database.get_vocab_cards("en", db_path=sinov_bazasi)) == 5


def test_noto_gri_havola_besh_songa_yetmagan_yoki_takror_so_z_yozuvni_saqlamaydi(
    sinov_bazasi,
):
    args = {
        "language": "en",
        "source_title": "Maqola",
        "source_url": SOURCE_URL,
        "permission_evidence": "Muallif ruxsati qayd etildi",
        "cards": _kartalar(),
        "db_path": sinov_bazasi,
    }
    with pytest.raises(ValueError, match="HTTPS"):
        database.add_vocab_cards_from_article(**{**args, "source_url": "http://example.com/article"})
    with pytest.raises(ValueError, match="aynan beshta"):
        database.add_vocab_cards_from_article(**{**args, "cards": _kartalar()[:4]})
    duplicated = _kartalar()
    duplicated[-1] = {"word": "DELIBERATE", "meaning": "takror"}
    with pytest.raises(ValueError, match="takrorlanmasligi"):
        database.add_vocab_cards_from_article(**{**args, "cards": duplicated})
    assert database.get_vocab_cards("en", db_path=sinov_bazasi) == []


def test_ielts_ai_bahosi_va_rasmiy_natija_alohida_turda_saqlanadi(sinov_bazasi):
    ai = database.record_ielts_ai_practice(
        skill="yozish",
        score=6.5,
        source_note="AI bergan yozish mashqi bahosi",
        details="Task 2 mashqi",
        practice_date="2026-12-13",
        db_path=sinov_bazasi,
    )
    official = database.record_official_ielts_result(
        exam_date="2026-12-10",
        overall=7.0,
        listening=7.5,
        reading=7.0,
        writing=6.5,
        speaking=7.0,
        source_note="Rasmiy IELTS sertifikati",
        db_path=sinov_bazasi,
    )
    ai_rows = database.get_language_tracker_entries(
        "en", activity_type="ielts_ai_practice", db_path=sinov_bazasi
    )
    official_rows = database.get_language_tracker_entries(
        "en", activity_type="ielts_official_result", db_path=sinov_bazasi
    )

    assert ai["activity_type"] == "ielts_ai_practice"
    assert ai["score_source"] == "ai"
    assert official["activity_type"] == "ielts_official_result"
    assert official["score_source"] == "official"
    assert ai_rows[0]["score"] == 6.5
    assert official_rows[0]["score"] == 7.0
    assert ai_rows[0]["id"] != official_rows[0]["id"]
    with pytest.raises(ValueError, match="yarim band"):
        database.record_ielts_ai_practice(
            skill="yozish", score=6.3, source_note="AI javobi", db_path=sinov_bazasi
        )


def test_tillar_hisoboti_boshqa_tilning_mashqini_olmaydi(sinov_bazasi):
    database.record_language_practice(
        language="de", skill="gapirish", duration_minutes=25,
        details="Perfekt bilan tanishuv", practice_date="2026-12-14", db_path=sinov_bazasi,
    )
    database.record_language_practice(
        language="en", skill="yozish", duration_minutes=35,
        details="Essay mashqi", practice_date="2026-12-14", db_path=sinov_bazasi,
    )
    de_entries = database.get_language_tracker_entries("de", db_path=sinov_bazasi)
    en_entries = database.get_language_tracker_entries("en", db_path=sinov_bazasi)
    de_report = language_learning.til_hisobotini_formatlash("de", de_entries, [])
    en_report = language_learning.til_hisobotini_formatlash("en", en_entries, [])

    assert "Perfekt bilan tanishuv" in de_report
    assert "Essay mashqi" not in de_report
    assert "Essay mashqi" in en_report
    assert "Perfekt bilan tanishuv" not in en_report
    assert "IELTS AI mashq baholari" in en_report
    assert "IELTS rasmiy natijalari" in en_report


class _BotStub:
    def __init__(self):
        self.replies = []

    def reply_to(self, message, text, **kwargs):
        self.replies.append(text)
        return SimpleNamespace(message_id=len(self.replies), text=text)


@pytest.fixture
def til_boti(monkeypatch, sinov_bazasi):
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


def test_lang_buyruqlari_beshta_kartani_ielts_turlarini_va_til_filtrini_boshqaradi(
    til_boti, sinov_bazasi,
):
    module, bot = til_boti
    module.til_modulini_boshqarish(
        _xabar("/lang kartalar en | Learning article | https://example.com/articles/learning | "
               "Ruxsat sharti egasi tomonidan tekshirildi | "
               "deliberate=maqsadli;evidence=dalil;sustain=davom ettirmoq;"
               "insight=teran tushuncha;allocate=taqsimlamoq")
    )
    assert "Yangi: 5" in bot.replies[-1]
    module.til_modulini_boshqarish(_xabar("/lang mashq de | gapirish | 25 | Perfekt haqida"))
    assert "Nemis tili mashqi saqlandi" in bot.replies[-1]
    module.til_modulini_boshqarish(_xabar("/lang ielts_ai | yozish | 6,5 | Gemini qaydi"))
    assert "rasmiy IELTS natijasiga qo'shilmaydi" in bot.replies[-1]
    module.til_modulini_boshqarish(
        _xabar("/lang ielts_rasmiy | 2026-12-10 | 7,0 | 7,5 | 7,0 | 6,5 | 7,0 | Sertifikat")
    )
    assert "Rasmiy IELTS natijasi alohida qayd etildi" in bot.replies[-1]

    module.til_modulini_boshqarish(_xabar("/lang en"))
    assert "AI mashq baholari" in bot.replies[-1]
    assert "IELTS rasmiy maqsadi: umumiy 7,0 yoki undan yuqori" in bot.replies[-1]
    assert "IELTS rasmiy natijalari" in bot.replies[-1]
    assert "So'nggi rasmiy umumiy natija: maqsadga yetdi" in bot.replies[-1]
    assert "Gemini qaydi" in bot.replies[-1]
    module.til_modulini_boshqarish(_xabar("/lang de"))
    assert "Perfekt haqida" in bot.replies[-1]
    assert "Gemini qaydi" not in bot.replies[-1]
    assert len(database.get_vocab_cards("en", db_path=sinov_bazasi)) == 5


def test_lang_faqat_egasining_shaxsiy_chatida_ishlaydi(til_boti):
    module, bot = til_boti
    module.til_modulini_boshqarish(_xabar("/lang de", user_id=42))
    assert bot.replies[-1] == "Ruxsat yo'q"
    module.til_modulini_boshqarish(_xabar("/lang de", chat_type="group"))
    assert "faqat" in bot.replies[-1].lower()
