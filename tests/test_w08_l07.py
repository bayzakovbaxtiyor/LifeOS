import importlib
import sys
from types import SimpleNamespace

import ai_planner
import database
import pytest
import work_travel


EGASI_ID = 7331001
SANA = "2026-12-14"


class SinovBot:
    def __init__(self):
        self.javoblar = []
        self.xabarlar = []
        self.keyingi_qadamlar = []

    def reply_to(self, message, text, **kwargs):
        result = SimpleNamespace(
            message_id=len(self.xabarlar) + 1,
            chat=message.chat,
            text=text,
            reply_markup=kwargs.get("reply_markup"),
        )
        self.xabarlar.append(result)
        self.javoblar.append(text)
        return result

    def send_message(self, chat_id, text, **kwargs):
        result = SimpleNamespace(
            message_id=len(self.xabarlar) + 1,
            chat=SimpleNamespace(id=chat_id, type="private"),
            text=text,
            reply_markup=kwargs.get("reply_markup"),
        )
        self.xabarlar.append(result)
        self.javoblar.append(text)
        return result

    def register_next_step_handler(self, message, handler, *args, **kwargs):
        self.keyingi_qadamlar.append((message, handler, args, kwargs))


@pytest.fixture
def bot_moduli(monkeypatch, sinov_bazasi):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:sinov")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti_haqiqiy_emas")
    monkeypatch.setenv("ALLOWED_USER_ID", str(EGASI_ID))
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    sys.modules.pop("telegram_bot", None)
    module = importlib.import_module("telegram_bot")
    monkeypatch.setattr(module.database, "DB_PATH", sinov_bazasi)
    bot = SinovBot()
    monkeypatch.setattr(module, "bot", bot)
    yield module, bot
    sys.modules.pop("telegram_bot", None)


def _xabar(matn):
    return SimpleNamespace(
        text=matn,
        from_user=SimpleNamespace(id=EGASI_ID, first_name="Sinovchi"),
        chat=SimpleNamespace(id=EGASI_ID, type="private"),
    )


def _shaxsiy_soha_namunasini_yaratish(sinov_bazasi, tilni_qosh=True):
    database.add_trade_journal_entry(
        mode="demo",
        instrument="Sinov instrumenti",
        session="Osiyo",
        method="Hajm tahlili",
        entry_reason="Sinov uchun qoida asosidagi kirish",
        planned_risk_pct=0.5,
        planned_rr=2,
        result_r=2,
        discipline=True,
        risk_rules_followed=True,
        db_path=sinov_bazasi,
    )
    if tilni_qosh:
        database.record_language_practice(
            language="en",
            skill="yozish",
            duration_minutes=25,
            details="Sinov yozuv mashqi",
            practice_date=SANA,
            db_path=sinov_bazasi,
        )
        database.record_language_practice(
            language="de",
            skill="oqish",
            duration_minutes=40,
            practice_date="2026-12-07",
            db_path=sinov_bazasi,
        )
    milestone = database.add_program_milestone(
        country_code="DE",
        program_name=work_travel.PROGRAM_NAME,
        program_year=2027,
        stage="eligibility_check",
        requirement="Dasturga moslikni tekshirish",
        next_action="Rasmiy talabni ko'rib chiqish",
        created_by=EGASI_ID,
        db_path=sinov_bazasi,
    )
    with database.connection_manager(sinov_bazasi) as conn:
        conn.execute(
            "UPDATE program_milestones SET created_at = ? WHERE id = ?",
            ("2026-12-14T05:00:00Z", milestone["id"]),
        )
    database.add_program_milestone(
        country_code="DE",
        program_name=work_travel.PROGRAM_NAME,
        program_year=2027,
        stage="employer_response",
        requirement="Boshqa foydalanuvchi yozuvi",
        next_action="Sinovda egaga ko'rinmasin",
        created_by=42,
        db_path=sinov_bazasi,
    )

    state = database.start_yhq_quiz(EGASI_ID, 2, db_path=sinov_bazasi)
    first_question = state["current_question"]
    first = database.submit_yhq_answer(
        state["attempt"]["id"],
        first_question["sequence_no"],
        first_question["correct_choice"],
        EGASI_ID,
        db_path=sinov_bazasi,
    )
    second_question = first["state"]["current_question"]
    wrong_choice = next(
        choice for choice in ("A", "B", "C") if choice != second_question["correct_choice"]
    )
    database.submit_yhq_answer(
        state["attempt"]["id"],
        second_question["sequence_no"],
        wrong_choice,
        EGASI_ID,
        db_path=sinov_bazasi,
    )
    with database.connection_manager(sinov_bazasi) as conn:
        conn.execute(
            "UPDATE yhq_quiz_attempts SET created_at = ? WHERE id = ?",
            ("2026-12-14T05:00:00Z", state["attempt"]["id"]),
        )
        conn.execute(
            "UPDATE yhq_quiz_items SET answered_at = ? WHERE attempt_id = ?",
            ("2026-12-14T06:00:00Z", state["attempt"]["id"]),
        )
    stranger_state = database.start_yhq_quiz(42, 1, db_path=sinov_bazasi)
    stranger_question = stranger_state["current_question"]
    database.submit_yhq_answer(
        stranger_state["attempt"]["id"],
        stranger_question["sequence_no"],
        stranger_question["correct_choice"],
        42,
        db_path=sinov_bazasi,
    )
    with database.connection_manager(sinov_bazasi) as conn:
        conn.execute(
            "UPDATE yhq_quiz_attempts SET created_at = ? WHERE id = ?",
            ("2026-12-14T05:00:00Z", stranger_state["attempt"]["id"]),
        )
        conn.execute(
            "UPDATE yhq_quiz_items SET answered_at = ? WHERE attempt_id = ?",
            ("2026-12-14T06:00:00Z", stranger_state["attempt"]["id"]),
        )
    database.record_wellness_log(30, 3, None, SANA, EGASI_ID, sinov_bazasi)


def test_w08_l07_besh_soha_buyruqlari_haftalik_faktlar_va_qolda_hisoblangan_natijalar(
    bot_moduli, sinov_bazasi, monkeypatch
):
    module, bot = bot_moduli
    _shaxsiy_soha_namunasini_yaratish(sinov_bazasi)
    savdo_sanasi = "2026-12-14T05:00:00Z"
    with database.connection_manager(sinov_bazasi) as conn:
        conn.execute("UPDATE trade_journal SET created_at = ?", (savdo_sanasi,))

    config = {
        "strategy_document_source": None,
        "min_backtest_count": None,
        "min_demo_period_days": 1,
        "min_demo_profit_factor": 0.5,
        "min_risk_compliance_percent": None,
        "min_discipline_percent": None,
        "observation_window_days": 7,
    }
    draft = database.create_live_check_draft(config, EGASI_ID, db_path=sinov_bazasi)
    database.confirm_live_check_draft(draft["draft_id"], EGASI_ID, db_path=sinov_bazasi)

    module.savdo_jurnali_statistikasini_korsatish(_xabar("/trade_stats demo"))
    assert "Yutuqlar ulushi: 100,0%" in bot.javoblar[-1]
    assert "Foydali R yig'indisi: 2" in bot.javoblar[-1]

    module.demo_backtest_oquv_baholash(_xabar("/live_check"))
    assert "Ma'lumot yetarli emas" in bot.javoblar[-1]
    assert "trade_journal demo" in bot.javoblar[-1]

    module.til_modulini_boshqarish(_xabar("/lang en"))
    assert "25 daqiqa" in bot.javoblar[-1]
    module.work_and_travel_2027_ni_korsatish(_xabar("/wat"))
    assert "Germaniya Work and Travel 2027" in bot.javoblar[-1]

    asl_fakt_olish = database.get_weekly_review_data
    def haftalik_fakt_olish(**kwargs):
        kwargs.setdefault("end_date", SANA)
        kwargs.setdefault("db_path", sinov_bazasi)
        return asl_fakt_olish(**kwargs)

    monkeypatch.setattr(
        module.database,
        "get_weekly_review_data",
        haftalik_fakt_olish,
    )
    module.haftalik_tahlilni_boshlash(_xabar("/review"))
    review_facts = module.PENDING_REVIEWS[(EGASI_ID, EGASI_ID)]["faktlar"]
    assert review_facts["trade_summary"] == {
        "entries_count": 1,
        "demo_count": 1,
        "backtest_count": 0,
        "wins": 1,
        "losses": 0,
        "breakeven": 0,
        "net_result_r": 2.0,
        "gross_profit_r": 2.0,
        "gross_loss_r": 0,
        "profit_factor": None,
        "average_planned_rr": 2.0,
    }
    assert review_facts["language_summary"] == {
        "en": {"entries_count": 1, "minutes": 25},
        "de": {"entries_count": 0, "minutes": 0},
        "ru": {"entries_count": 0, "minutes": 0},
    }
    assert review_facts["wat_summary"] == {
        "entries_count": 1,
        "created_count": 1,
        "open_count": 1,
        "completed_count": 0,
    }
    assert review_facts["yhq_summary"] == {
        "attempts_started_count": 1,
        "answers_count": 2,
        "correct_count": 1,
        "incorrect_count": 1,
    }
    assert review_facts["wellness_summary"]["sport_minutes"] == 30
    assert "en 1 ta/25 daqiqa" in bot.javoblar[-1]
    assert "de: qayd yo'q" in bot.javoblar[-1]
    assert "Germaniya Work and Travel 2027: 1 ta band" in bot.javoblar[-1]
    assert "YHQ javoblari: 2 ta, to'g'ri 1, xato 1" in bot.javoblar[-1]
    module.yhq_sinovini_boshlash(_xabar("/yhq_quiz 2"))
    assert any("YHQ sinovi boshlandi" in xabar for xabar in bot.javoblar)

    checked = ai_planner._haftalik_faktlarni_tekshirish(review_facts)
    ai_facts = ai_planner._haftalik_ai_uchun_faktlar(checked)
    assert ai_facts["trade_summary"]["net_result_r"] == 2.0
    assert ai_facts["language_summary"]["en"]["minutes"] == 25
    assert ai_facts["wat_summary"]["entries_count"] == 1
    assert ai_facts["yhq_summary"]["correct_count"] == 1
    assert not {"trade_logs", "language_logs", "wat_logs", "yhq_answers"} & ai_facts.keys()
    report = ai_planner._haftalik_hisobot_matnini_tuzish(
        checked,
        {
            "facts_summary": "Bazada bir demo mashqi va ikki YHQ javobi bor.",
            "answers_summary": "Javoblar test mazmuni.",
            "next_week_suggestions": ["Birinchi taklif", "Ikkinchi taklif", "Uchinchi taklif"],
        },
    )
    assert "sof natija 2,0 R" in report
    assert "Ingliz tili: 1 mashq, 25 daqiqa" in report
    assert "Nemis tili: qayd yo'q" in report
    assert "Rus tili: qayd yo'q" in report
    assert "Germaniya Work and Travel 2027: 1 band, 1 ta ochiq" in report
    assert "YHQ javoblari: 2 ta, to'g'ri 1, xato 1" in report
    assert "Sport: 30 daqiqa" in report


def test_w08_l07_bitta_til_sohasi_boshqa_natijalarga_tasir_qilmaydi(sinov_bazasi):
    _shaxsiy_soha_namunasini_yaratish(sinov_bazasi, tilni_qosh=False)
    with database.connection_manager(sinov_bazasi) as conn:
        conn.execute("UPDATE trade_journal SET created_at = ?", ("2026-12-14T05:00:00Z",))

    facts = database.get_weekly_review_data(
        end_date=SANA, days=7, db_path=sinov_bazasi, owner_id=EGASI_ID
    )
    report = ai_planner._haftalik_hisobot_matnini_tuzish(
        facts,
        {
            "facts_summary": "Faqat bor yozuvlar kiritildi.",
            "answers_summary": "Javoblar qayd qilindi.",
            "next_week_suggestions": ["Birinchi taklif", "Ikkinchi taklif", "Uchinchi taklif"],
        },
    )

    assert facts["trade_summary"]["entries_count"] == 1
    assert facts["wat_summary"]["entries_count"] == 1
    assert facts["yhq_summary"]["answers_count"] == 2
    assert facts["wellness_summary"]["sport_minutes"] == 30
    assert facts["language_summary"]["en"] == {"entries_count": 0, "minutes": 0}
    assert "Ingliz tili: qayd yo'q" in report
    assert "Germaniya Work and Travel 2027: 1 band" in report
    assert "YHQ javoblari: 2 ta, to'g'ri 1, xato 1" in report


def test_tasdiqlangan_haftalik_hisobot_review_buyrugi_bilan_qayta_ochiladi(
    bot_moduli, sinov_bazasi, monkeypatch
):
    module, bot = bot_moduli
    summary = "Tasdiqlangan sinov hisoboti.\nSavdo o'quv jurnali: qayd yo'q."
    draft = database.save_weekly_review_draft(
        "2026-12-08", SANA, {str(index): f"Sinov javobi {index}" for index in range(1, 6)},
        summary, db_path=sinov_bazasi,
    )
    database.confirm_weekly_review(draft["id"], db_path=sinov_bazasi)

    asl_fakt_olish = database.get_weekly_review_data
    def haftalik_fakt_olish(**kwargs):
        kwargs.setdefault("end_date", SANA)
        kwargs.setdefault("db_path", sinov_bazasi)
        return asl_fakt_olish(**kwargs)

    monkeypatch.setattr(
        module.database,
        "get_weekly_review_data",
        haftalik_fakt_olish,
    )
    asl_review_olish = database.get_weekly_review
    monkeypatch.setattr(
        module.database,
        "get_weekly_review",
        lambda week_start, week_end: asl_review_olish(
            week_start, week_end, db_path=sinov_bazasi
        ),
    )
    module.haftalik_tahlilni_boshlash(_xabar(f"/review {SANA}"))

    assert "Saqlangan tasdiqlangan haftalik tahlil" in bot.javoblar[-1]
    assert summary in bot.javoblar[-1]
    assert bot.keyingi_qadamlar == []
