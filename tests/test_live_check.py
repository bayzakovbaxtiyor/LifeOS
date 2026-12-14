import importlib
import sys
from datetime import date
from types import SimpleNamespace

import pytest

import database
import live_check


EGASI_ID = 7331001


def _config(**values):
    config = {
        "strategy_document_source": "data/strategy_notes.docx",
        "min_backtest_count": 2,
        "min_demo_period_days": 7,
        "min_demo_profit_factor": 1.5,
        "min_risk_compliance_percent": 95,
        "min_discipline_percent": 75,
        "observation_window_days": 30,
    }
    config.update(values)
    return config


def _entry(entry_id, mode, local_day, result_r, risk=True, discipline=True):
    return {
        "id": entry_id,
        "mode": mode,
        "created_at": f"{local_day}T10:00:00+05:00",
        "result_r": result_r,
        "risk_rules_followed": risk,
        "discipline": int(discipline),
    }


def _yaxshi_yozuvlar():
    return [
        _entry(1, "backtest", "2026-12-05", 1),
        _entry(2, "backtest", "2026-12-06", -1),
        _entry(3, "demo", "2026-12-01", 2),
        _entry(4, "demo", "2026-12-07", -1, discipline=False),
    ]


def test_besh_mezon_chegaraga_yetganda_manba_va_kuzatilgan_qiymatni_beradi():
    report = live_check.hisobla_live_check(
        _yaxshi_yozuvlar(), _config(), today=date(2026, 12, 14)
    )

    assert [item["status"] for item in report["criteria"]] == ["met"] * 5
    assert report["met_count"] == 5
    assert report["criteria"][1]["observed_value"] == 2
    assert report["criteria"][2]["observed_value"] == {
        "observed_period_days": 7,
        "profit_factor": 2.0,
    }
    assert report["criteria"][3]["observed_value"]["percent"] == 100.0
    assert report["criteria"][4]["observed_value"]["percent"] == 75.0
    assert "#3" in report["criteria"][2]["source"]
    rendered = live_check.format_live_check_report(report)
    assert "Chegara:" in rendered
    assert "Kuzatilgan qiymat:" in rendered
    assert "Manba:" in rendered
    assert "savdo ruxsati bermaydi" in rendered


def test_chegaradan_past_qiymatlar_bajarildi_deb_korsatilmaydi():
    config = _config(
        min_backtest_count=3,
        min_demo_period_days=8,
        min_demo_profit_factor=2.5,
        min_risk_compliance_percent=100,
        min_discipline_percent=100,
    )
    report = live_check.hisobla_live_check(
        _yaxshi_yozuvlar(), config, today=date(2026, 12, 14)
    )
    assert [item["status"] for item in report["criteria"]] == [
        "met", "below_threshold", "below_threshold", "met", "below_threshold"
    ]


def test_yetishmayotgan_risk_va_foyda_omili_ma_lumoti_insufficient_data_boladi():
    entries = [
        _entry(1, "demo", "2026-12-10", 1, risk=None),
        _entry(2, "backtest", "2026-12-11", -1),
    ]
    report = live_check.hisobla_live_check(entries, _config(), today=date(2026, 12, 14))
    by_key = {item["key"]: item for item in report["criteria"]}

    assert by_key["strategy_document"]["status"] == "met"
    assert by_key["backtest_count"]["status"] == "below_threshold"
    assert by_key["demo_period_and_profit_factor"]["status"] == "insufficient_data"
    assert by_key["risk_rule_compliance"]["status"] == "insufficient_data"
    assert "1 ta yozuvda" in by_key["risk_rule_compliance"]["explanation"]


def test_chegarasi_kiritilmagan_mezon_bajarilgan_deb_belgilanmaydi():
    config = _config(
        min_backtest_count=None,
        min_risk_compliance_percent=None,
        min_discipline_percent=None,
    )
    report = live_check.hisobla_live_check(
        _yaxshi_yozuvlar(), config, today=date(2026, 12, 14)
    )
    by_key = {item["key"]: item for item in report["criteria"]}
    assert by_key["backtest_count"]["status"] == "not_configured"
    assert by_key["risk_rule_compliance"]["status"] == "not_configured"
    assert by_key["discipline_score"]["status"] == "not_configured"
    assert report["met_count"] == 2


def test_toshkent_sanasi_boyicha_kuzatuv_oynasi_hisoblanadi():
    entries = [
        {
            "id": 1,
            "mode": "backtest",
            "created_at": "2026-12-13T19:30:00Z",
            "result_r": 1,
            "risk_rules_followed": True,
            "discipline": 1,
        },
        {
            "id": 2,
            "mode": "backtest",
            "created_at": "2026-12-13T18:30:00Z",
            "result_r": 1,
            "risk_rules_followed": True,
            "discipline": 1,
        },
    ]
    report = live_check.hisobla_live_check(
        entries, _config(observation_window_days=1), today=date(2026, 12, 14)
    )
    assert report["window_start"] == "2026-12-14"
    assert report["criteria"][1]["observed_value"] == 1


def test_mezon_qoralamasini_faqat_egasi_tasdiqlaydi_va_hisobot_saqlanadi(sinov_bazasi):
    draft = database.create_live_check_draft(_config(), EGASI_ID, db_path=sinov_bazasi)
    with pytest.raises(database.DatabaseOperationError, match="faqat qoralamani yaratgan ega"):
        database.confirm_live_check_draft(draft["draft_id"], 42, db_path=sinov_bazasi)
    confirmed = database.confirm_live_check_draft(
        draft["draft_id"], EGASI_ID, db_path=sinov_bazasi
    )
    assert confirmed["status"] == "confirmed"
    assert database.get_live_check_settings(db_path=sinov_bazasi)["draft_id"] == draft["draft_id"]

    report = live_check.hisobla_live_check([], confirmed["config"], today=date(2026, 12, 14))
    saved = database.save_live_check_report(
        report,
        confirmed["config"],
        created_by=EGASI_ID,
        settings_id=confirmed["id"],
        db_path=sinov_bazasi,
    )
    loaded = database.get_live_check_reports(db_path=sinov_bazasi)
    assert saved["report"]["report_type"] == "training_only"
    assert len(loaded) == 1
    assert loaded[0]["report"]["criteria"][1]["status"] == "below_threshold"


class _BotStub:
    def __init__(self):
        self.replies = []
        self.edits = []
        self.answers = []

    def reply_to(self, message, text, **kwargs):
        reply = SimpleNamespace(
            message_id=len(self.replies) + 1,
            chat=message.chat,
            text=text,
            reply_markup=kwargs.get("reply_markup"),
        )
        self.replies.append(reply)
        return reply

    def edit_message_text(self, text, chat_id, message_id):
        self.edits.append((text, chat_id, message_id))
        return True

    def answer_callback_query(self, callback_id, text=None, **kwargs):
        self.answers.append((callback_id, text, kwargs))
        return True


@pytest.fixture
def live_check_bot(monkeypatch, sinov_bazasi):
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


def _message(text, user_id=EGASI_ID, chat_type="private"):
    return SimpleNamespace(
        text=text,
        from_user=SimpleNamespace(id=user_id, first_name="Sinov"),
        chat=SimpleNamespace(id=user_id, type=chat_type),
    )


def test_live_check_buyrug_i_tasdiqni_soraydi_hisobotni_saqlaydi_va_begonani_rad_etadi(
    live_check_bot, sinov_bazasi,
):
    module, bot = live_check_bot
    module.demo_backtest_oquv_baholash(_message(
        "/live_check sozla | - | - | - | - | - | - | 30"
    ))
    draft_message = bot.replies[-1]
    assert "Chegara belgilanmagan" not in draft_message.text
    assert draft_message.reply_markup.keyboard[0][0].text == "Mezonlarni tasdiqlash"
    draft = database.get_live_check_settings("draft", db_path=sinov_bazasi)
    callback = SimpleNamespace(
        id="live-check-confirm",
        data=f"lc_yes_{draft['draft_id']}",
        from_user=SimpleNamespace(id=EGASI_ID),
        message=SimpleNamespace(
            chat=SimpleNamespace(id=EGASI_ID, type="private"),
            message_id=draft_message.message_id,
        ),
    )
    stranger_callback = SimpleNamespace(
        id="live-check-stranger",
        data=callback.data,
        from_user=SimpleNamespace(id=42),
        message=SimpleNamespace(
            chat=SimpleNamespace(id=42, type="private"),
            message_id=draft_message.message_id,
        ),
    )
    module.live_check_mezon_tasdigini_boshqarish(stranger_callback)
    assert bot.answers[-1][1] == "Ruxsat yo'q"
    assert database.get_live_check_draft(draft["draft_id"], db_path=sinov_bazasi)["status"] == "draft"
    module.live_check_mezon_tasdigini_boshqarish(callback)
    assert database.get_live_check_settings(db_path=sinov_bazasi)["status"] == "confirmed"

    module.demo_backtest_oquv_baholash(_message("/live_check"))
    result = bot.replies[-1].text
    assert "Besh mezon" not in result
    assert "Chegara belgilanmagan" in result
    assert "savdo ruxsati bermaydi" in result
    assert len(database.get_live_check_reports(db_path=sinov_bazasi)) == 1

    prior = len(bot.replies)
    module.demo_backtest_oquv_baholash(_message("/live_check", user_id=42))
    assert bot.replies[-1].text == "Ruxsat yo'q"
    assert len(bot.replies) == prior + 1
