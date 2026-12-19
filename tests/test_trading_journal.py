import importlib
import sys
from types import SimpleNamespace

import pytest

import ai_planner
import database
import trade_analytics


def _mashq(db_path, mode="demo", result_r=0, taglar=None, risk_rules_followed=None):
    return database.add_trade_journal_entry(
        mode=mode,
        instrument="ES",
        session="Nyu-York",
        method="Order Flow",
        entry_reason="Hajm tasdig'i",
        planned_risk_pct=0.5,
        planned_rr=2,
        result_r=result_r,
        discipline=True,
        mistake_tags=taglar or [],
        risk_rules_followed=risk_rules_followed,
        db_path=db_path,
    )


def test_migratsiya_takror_ishlaganda_jurnal_jadvali_bitta_qoladi(sinov_bazasi):
    database.initialize_database(sinov_bazasi)
    database.initialize_database(sinov_bazasi)
    with database.connection_manager(sinov_bazasi) as conn:
        versions = [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
        table_count = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name = ?",
            ("trade_journal",),
        ).fetchone()[0]
    assert versions[-1] == 28
    assert table_count == 1


def test_demo_va_backtest_filtrlari_hamda_asosiy_statistika(sinov_bazasi):
    _mashq(sinov_bazasi, "demo", 2, ["kech kirish"])
    _mashq(sinov_bazasi, "demo", -1, ["shoshilish"])
    _mashq(sinov_bazasi, "demo", -1)
    _mashq(sinov_bazasi, "backtest", 4)

    demo = database.get_trade_journal_entries("demo", db_path=sinov_bazasi)
    stats = trade_analytics.hisobla_trade_stats(demo, mode="demo")
    backtest = database.get_trade_journal_entries("backtest", db_path=sinov_bazasi)

    assert len(demo) == 3
    assert len(backtest) == 1
    assert stats["win_rate_percent"] == 33.3
    assert stats["average_planned_rr"] == 2.0
    assert stats["profit_factor"] == 1.0
    assert stats["longest_losing_streak"] == 2
    assert stats["mistake_tag_counts"] == {"kech kirish": 1, "shoshilish": 1}
    assert "33,3%" in trade_analytics.format_trade_stats(stats)


def test_bosh_jurnal_va_zarar_yog_holatlari_sababni_korsatadi():
    empty = trade_analytics.hisobla_trade_stats([])
    assert empty["profit_factor"] is None
    assert "Jurnal bo'sh" in empty["unavailable_reasons"]["win_rate_percent"]
    formatted_empty = trade_analytics.format_trade_stats(empty)
    assert "Jurnal bo'sh" in formatted_empty
    assert "Foyda omili: hisoblanmaydi" in formatted_empty

    no_losses = trade_analytics.hisobla_trade_stats([
        {"mode": "demo", "result_r": 2, "planned_rr": 1.5, "mistake_tags": []},
        {"mode": "demo", "result_r": 0, "planned_rr": 2.5, "mistake_tags": []},
    ])
    assert no_losses["profit_factor"] is None
    assert no_losses["longest_losing_streak"] == 0
    assert "Zararli R" in no_losses["unavailable_reasons"]["profit_factor"]
    assert "Zararli R yig'indisi nol" in trade_analytics.format_trade_stats(no_losses)


def test_real_savdo_turi_va_noto_gri_filtr_rad_etiladi(sinov_bazasi):
    with pytest.raises(ValueError, match="faqat demo yoki backtest"):
        _mashq(sinov_bazasi, "real")
    with pytest.raises(ValueError, match="Filtr all"):
        database.get_trade_journal_entries("real", db_path=sinov_bazasi)


def test_risk_qoidasi_belgisi_yangi_jurnal_qaydlari_uchun_saqlanadi(sinov_bazasi):
    legacy = _mashq(sinov_bazasi, "demo", 1)
    recorded = _mashq(sinov_bazasi, "demo", 1, risk_rules_followed=True)
    assert legacy["risk_rules_followed"] is None
    assert recorded["risk_rules_followed"] == 1


def test_ai_izohi_faqat_yig_malar_va_aniq_xato_teglari_bilan_yaratiladi(monkeypatch):
    stats = trade_analytics.hisobla_trade_stats([
        {"mode": "demo", "result_r": 2, "planned_rr": 2, "mistake_tags": ["kech kirish"]},
        {"mode": "demo", "result_r": -1, "planned_rr": 2, "mistake_tags": ["shoshilish"]},
    ])
    captured = {}

    def fake_json(prompt, **kwargs):
        captured["prompt"] = prompt
        captured.update(kwargs)
        return {"summary": "Ijobiy va salbiy natijalar mavjud.", "mistake_tags": ["kech kirish"]}, "sinov-model"

    monkeypatch.setattr(ai_planner, "_geminidan_json_olish", fake_json)
    result = ai_planner.savdo_jurnali_izohini_tuzish(stats)

    assert captured["data_classification"] == "sensitive"
    assert captured["secondary_consent"] is False
    assert captured["task_type"] == "trade_journal_commentary"
    assert "kech kirish" in captured["prompt"]
    assert "Hajm tasdig'i" not in captured["prompt"]
    assert "ES" not in captured["prompt"]
    assert result["mistake_tags"] == ["kech kirish"]


def test_ai_izohi_tasdiqlanmagan_xato_yorligini_va_raqamni_rad_etadi(monkeypatch):
    stats = trade_analytics.hisobla_trade_stats([
        {"mode": "demo", "result_r": 1, "planned_rr": 2, "mistake_tags": ["kech kirish"]},
    ])
    monkeypatch.setattr(
        ai_planner, "_geminidan_json_olish",
        lambda *args, **kwargs: ({"summary": "1 ta g'alaba bor.", "mistake_tags": ["soxta belgi"]}, "sinov-model"),
    )
    with pytest.raises(ai_planner.AIPlannerError):
        ai_planner.savdo_jurnali_izohini_tuzish(stats)


@pytest.fixture
def savdo_bot(monkeypatch, sinov_bazasi):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:sinov")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti_haqiqiy_emas")
    monkeypatch.setenv("ALLOWED_USER_ID", "7331001")
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    sys.modules.pop("telegram_bot", None)
    module = importlib.import_module("telegram_bot")
    monkeypatch.setattr(module.database, "DB_PATH", sinov_bazasi)
    replies = []
    monkeypatch.setattr(module.bot, "reply_to", lambda message, text, **kwargs: replies.append(text))
    yield module, replies
    sys.modules.pop("telegram_bot", None)


def _xabar(text, user_id=7331001, chat_type="private"):
    return SimpleNamespace(
        text=text,
        from_user=SimpleNamespace(id=user_id, first_name="Sinov"),
        chat=SimpleNamespace(id=user_id, type=chat_type),
    )


def test_buyruqlar_egani_shaxsiy_chatda_qabul_qilib_begonani_rad_etadi(
    savdo_bot, monkeypatch, sinov_bazasi,
):
    module, replies = savdo_bot
    module.savdo_mashqini_jurnalga_kiritish(_xabar(
        "/trade_log demo | ES | Nyu-York | Order Flow | Hajm tasdig'i | 0,5 | 2 | +2 | ha | kech kirish"
    ))
    assert "jurnalga saqlandi" in replies[-1]
    module.savdo_jurnali_statistikasini_korsatish(_xabar("/trade_stats demo"))
    assert "100,0%" in replies[-1]

    monkeypatch.setattr(module, "ai_sorovga_ruxsat_olish", lambda user_id: (True, 0))
    monkeypatch.setattr(module, "ai_sorov_yakunlandi", lambda user_id: None)
    monkeypatch.setattr(
        ai_planner,
        "savdo_jurnali_izohini_tuzish",
        lambda stats: {"summary": "Jurnal kuzatuvi tayyor.", "mistake_tags": ["kech kirish"]},
    )
    module.savdo_jurnali_statistikasini_korsatish(_xabar("/trade_stats demo izoh"))
    assert "AI kuzatuvi: Jurnal kuzatuvi tayyor." in replies[-1]
    assert "Egasi belgilagan xatolar: kech kirish" in replies[-1]

    module.savdo_mashqini_jurnalga_kiritish(_xabar(
        "/trade_log backtest | NQ | London | Hajm | Sinov sababi | 0,5 | 2 | -1 | ha | yoq | yo'q"
    ))
    backtest = database.get_trade_journal_entries("backtest", db_path=sinov_bazasi)
    assert backtest[0]["risk_rules_followed"] == 0

    reply_count = len(replies)
    module.savdo_jurnali_statistikasini_korsatish(_xabar("/trade_stats demo", user_id=42))
    assert replies[-1] == "Ruxsat yo'q"
    assert len(replies) == reply_count + 1

    module.savdo_mashqini_jurnalga_kiritish(_xabar("/trade_log demo", chat_type="group"))
    assert "shaxsiy chatida" in replies[-1]

    module.savdo_mashqini_jurnalga_kiritish(_xabar(
        "/trade_log demo | ES | Nyu-York | Order Flow | Hajm tasdig'i | 0,5 | 2 | +2 | ha | yo'q",
        user_id=42,
    ))
    assert replies[-1] == "Ruxsat yo'q"
