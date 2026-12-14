import importlib
import sys
from types import SimpleNamespace

import pytest

import database
import logistics_yhq


EGASI_ID = 7331001


def test_migratsiya_20_logistika_va_o_n_savolli_manbali_bankni_takror_kiritmaydi(
    sinov_bazasi,
):
    database.initialize_database(sinov_bazasi)
    database.initialize_database(sinov_bazasi)
    with database.connection_manager(sinov_bazasi) as conn:
        versions = [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
        count = conn.execute("SELECT COUNT(*) FROM yhq_questions WHERE status = 'verified'").fetchone()[0]
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN (?, ?, ?, ?)",
                ("logistics_modules", "logistics_vocab_links", "yhq_quiz_attempts", "yhq_quiz_items"),
            )
        }
    assert versions[-1] == 21
    assert count == 10
    assert tables == {"logistics_modules", "logistics_vocab_links", "yhq_quiz_attempts", "yhq_quiz_items"}
    assert database.get_yhq_question_count(db_path=sinov_bazasi) == 10


def test_logistika_ikki_modul_progressi_bitta_tugagach_bir_ikkiga_teng(sinov_bazasi):
    first = database.add_logistics_module(
        "Yuk hujjatlari", "2027-02-01", "SRC-13 egasi taqdim etgan modul", EGASI_ID,
        db_path=sinov_bazasi,
    )
    duplicate = database.add_logistics_module(
        "  yuk   hujjatlari ", "2027-02-01", "Manba", EGASI_ID, db_path=sinov_bazasi
    )
    second = database.add_logistics_module(
        "Dispetcherlik asoslari", "2027-03-01", "SRC-13 egasi taqdim etgan modul", EGASI_ID,
        db_path=sinov_bazasi,
    )

    assert duplicate["id"] == first["id"]
    assert duplicate["already_exists"] is True
    assert database.get_logistics_progress(db_path=sinov_bazasi) == {"done": 0, "total": 2}
    done = database.complete_logistics_module(first["id"], EGASI_ID, db_path=sinov_bazasi)
    assert done["status"] == "done"
    assert database.get_logistics_progress(db_path=sinov_bazasi) == {"done": 1, "total": 2}
    assert [row["id"] for row in database.get_logistics_modules(db_path=sinov_bazasi)] == [
        first["id"], second["id"]
    ]
    with pytest.raises(database.DatabaseOperationError, match="ikki modul"):
        database.add_logistics_module(
            "Uchinchi modul", "2027-04-01", "Manba", EGASI_ID, db_path=sinov_bazasi
        )


def test_logistika_moduliga_w08_l03_inglizcha_termin_kartalari_bog_lanadi(sinov_bazasi):
    module = database.add_logistics_module(
        "Yuk hujjatlari", "2027-02-01", "SRC-13 mahalliy modul", EGASI_ID,
        db_path=sinov_bazasi,
    )
    result = database.add_vocab_cards_from_article(
        language="en",
        source_title="Logistika asoslari",
        source_url="https://example.org/logistics",
        permission_evidence="O'quv kursi egasi taqdim etgan material",
        cards=[
            {"word": f"term{i}", "meaning": f"ma'no {i}"}
            for i in range(1, 6)
        ],
        db_path=sinov_bazasi,
    )
    card_ids = [card["id"] for card in result["cards"]]
    linked = database.link_logistics_vocab_cards(
        module["id"], card_ids, "en", EGASI_ID, db_path=sinov_bazasi
    )
    repeated = database.link_logistics_vocab_cards(
        module["id"], card_ids, "en", EGASI_ID, db_path=sinov_bazasi
    )
    modules = database.get_logistics_modules(db_path=sinov_bazasi)
    report = logistics_yhq.logistika_hisobotini_formatlash(
        modules, database.get_logistics_progress(db_path=sinov_bazasi)
    )

    assert len(linked) == 5
    assert len(repeated) == 5
    assert len(modules[0]["vocab_cards"]) == 5
    assert "Progress: 0/2" not in report
    assert "0/2" in report
    assert "term1" in report
    with pytest.raises(database.DatabaseOperationError, match="tilga tegishli"):
        database.link_logistics_vocab_cards(
            module["id"], card_ids, "de", EGASI_ID, db_path=sinov_bazasi
        )


def test_yhq_o_n_savolda_sakkiz_tog_ri_va_ikki_xato_manbasi_bilan_hisoblanadi(sinov_bazasi):
    state = database.start_yhq_quiz(EGASI_ID, 10, db_path=sinov_bazasi)
    attempt_id = state["attempt"]["id"]
    first_wrong_answer = None
    answered = 0

    while state["current_question"] is not None:
        question = state["current_question"]
        if answered < 2:
            selected = next(option for option in ("A", "B", "C") if option != question["correct_choice"])
        else:
            selected = question["correct_choice"]
        result = database.submit_yhq_answer(
            attempt_id, question["sequence_no"], selected, EGASI_ID, db_path=sinov_bazasi
        )
        if answered < 2:
            assert result["answer"]["is_correct"] == 0
            feedback = logistics_yhq.yhq_javobini_formatlash(result["answer"])
            assert "Xato javob" in feedback
            assert "Izoh:" in feedback
            assert result["answer"]["rule_reference"] in feedback
            assert result["answer"]["source_url"] in feedback
            first_wrong_answer = first_wrong_answer or result["answer"]
        answered += 1
        state = result["state"]

    assert answered == 10
    assert state["attempt"]["status"] == "completed"
    assert state["attempt"]["correct_count"] == 8
    assert logistics_yhq.yhq_natijasini_formatlash(state["attempt"]).endswith("8/10 ta to'g'ri javob.")
    duplicate = database.submit_yhq_answer(
        attempt_id, 1, "A", EGASI_ID, db_path=sinov_bazasi
    )
    assert duplicate["already_answered"] is True
    assert duplicate["attempt"]["correct_count"] == 8
    assert first_wrong_answer["verified_on"] == "2026-12-14"


def test_yhq_savol_miqdori_ondan_oshmasin_va_urinish_egaga_bogliq(sinov_bazasi):
    with pytest.raises(ValueError, match="1 dan 10"):
        database.start_yhq_quiz(EGASI_ID, 11, db_path=sinov_bazasi)
    state = database.start_yhq_quiz(EGASI_ID, 7, db_path=sinov_bazasi)
    resumed = database.start_yhq_quiz(EGASI_ID, 10, db_path=sinov_bazasi)
    assert resumed["attempt"]["id"] == state["attempt"]["id"]
    assert resumed["attempt"]["question_count"] == 7
    assert database.get_yhq_quiz_state(state["attempt"]["id"], 42, db_path=sinov_bazasi) is None


class _BotFake:
    def __init__(self):
        self.replies = []
        self.sent = []
        self.callback_answers = []

    def reply_to(self, message, text, **kwargs):
        self.replies.append(text)
        return SimpleNamespace(message_id=len(self.replies), text=text)

    def send_message(self, chat_id, text, **kwargs):
        self.sent.append((chat_id, text, kwargs))
        return SimpleNamespace(message_id=len(self.sent), text=text)

    def answer_callback_query(self, callback_id, text="", **kwargs):
        self.callback_answers.append((callback_id, text, kwargs))


@pytest.fixture
def logistics_bot(monkeypatch, sinov_bazasi):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:sinov")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti_haqiqiy_emas")
    monkeypatch.setenv("ALLOWED_USER_ID", str(EGASI_ID))
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    sys.modules.pop("telegram_bot", None)
    module = importlib.import_module("telegram_bot")
    monkeypatch.setattr(module.database, "DB_PATH", sinov_bazasi)
    bot = _BotFake()
    monkeypatch.setattr(module, "bot", bot)
    yield module, bot
    sys.modules.pop("telegram_bot", None)


def _xabar(text, user_id=EGASI_ID, chat_type="private"):
    return SimpleNamespace(
        text=text,
        from_user=SimpleNamespace(id=user_id, first_name="Sinov"),
        chat=SimpleNamespace(id=user_id, type=chat_type),
    )


def test_telegram_logistika_buyruqlari_yhq_sinovini_boshlaydi_va_xato_manbasini_yuboradi(
    logistics_bot, sinov_bazasi,
):
    module, bot = logistics_bot
    module.logistika_modulini_qoshish(_xabar("/logistics_add Yuk hujjatlari | 2027-02-01 | SRC-13"))
    first_id = database.get_logistics_modules(db_path=sinov_bazasi)[0]["id"]
    module.logistika_modulini_qoshish(_xabar("/logistics_add Dispetcherlik asoslari | 2027-03-01 | SRC-13"))
    module.logistika_modullarini_korsatish(_xabar("/logistics"))
    assert "0/2" in bot.replies[-1]
    module.logistika_modulini_tugatish(_xabar(f"/logistics_done {first_id}"))
    assert "1/2" in bot.replies[-1]

    module.yhq_sinovini_boshlash(_xabar("/yhq_quiz 2"))
    state = database.start_yhq_quiz(EGASI_ID, 2, db_path=sinov_bazasi)
    question = state["current_question"]
    wrong = next(choice for choice in ("A", "B", "C") if choice != question["correct_choice"])
    callback = SimpleNamespace(
        id="callback1",
        from_user=SimpleNamespace(id=EGASI_ID),
        message=SimpleNamespace(chat=SimpleNamespace(id=EGASI_ID, type="private")),
        data=f"yhq_ans_{state['attempt']['id']}_{question['sequence_no']}_{wrong}",
    )
    module._yhq_javob_tugmasi_bosilganda(callback)
    assert any("Izoh:" in text and "lex.uz" in text for _, text, _ in bot.sent)
    assert any("YHQ sinovi | 2/2" in text for _, text, _ in bot.sent)


def test_yhq_tugmasi_begona_foydalanuvchi_va_guruhda_ishlamaydi(logistics_bot):
    module, bot = logistics_bot
    callback = SimpleNamespace(
        id="callback2",
        from_user=SimpleNamespace(id=42),
        message=SimpleNamespace(chat=SimpleNamespace(id=42, type="private")),
        data="yhq_ans_1_1_A",
    )
    module._yhq_javob_tugmasi_bosilganda(callback)
    assert bot.callback_answers[-1][1] == "Bu sinov faqat egasining shaxsiy chatida ishlaydi."
