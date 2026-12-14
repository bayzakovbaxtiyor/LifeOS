import json
import importlib
import sys
from types import SimpleNamespace

import pytest

import ai_router
import database
import source_digest


def _item(external_id, item_type, title, reason):
    return {
        "external_id": external_id,
        "item_type": item_type,
        "title": title,
        "original_url": f"https://example.org/{external_id}",
        "published_date": "2026-12-11" if item_type == "grant" else None,
        "deadline": None,
        "importance_reason": reason,
        "summary": "Bu faqat avtomatik sinov uchun yaratilgan sun'iy yozuv.",
    }


def _payload(items=None, cursor="sinov-belgisi"):
    return {
        "schema_version": 1,
        "source": {
            "source_key": "sinov-mahalliy-manba",
            "source_kind": "owner_file",
            "publisher": "LifeOS sinov namunasi",
            "original_url": None,
            "platform_permission_status": "not_applicable",
            "platform_permission_source": "mahalliy fayl; platforma sharti qo'llanilmaydi",
            "content_permission_status": "approved",
            "content_permission_source": "LifeOS tomonidan yaratilgan sinov mazmuni",
            "acquisition_method": "owner_provided_file",
            "cursor": cursor,
        },
        "items": items if items is not None else [
            _item("grant-01", "grant", "Sinov granti", "Talaba uchun grant filtri tekshiriladi."),
            _item("ad-01", "ad", "Sinov reklamasi", "Reklama filtri tekshiriladi."),
        ],
    }


def _import(payload, db_path, owner=123456):
    return source_digest.json_faylni_import_qilish(
        json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        confirmed_by=owner,
        db_path=db_path,
    )


class _SoxtaBot:
    def __init__(self):
        self.javoblar = []
        self.xabarlar = []
        self.fayl_baytlari = b""

    def reply_to(self, message, text, **kwargs):
        self.javoblar.append(text)
        return SimpleNamespace(message_id=len(self.javoblar), chat=message.chat, text=text)

    def send_message(self, chat_id, text, **kwargs):
        self.xabarlar.append((chat_id, text))
        return SimpleNamespace(message_id=len(self.xabarlar), chat=SimpleNamespace(id=chat_id), text=text)

    def get_file(self, file_id):
        return SimpleNamespace(file_path="sinov/dayjest.json")

    def download_file(self, file_path):
        return self.fayl_baytlari


@pytest.fixture
def manba_bot(monkeypatch, sinov_bazasi):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:fake")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti_haqiqiy_emas")
    monkeypatch.setenv("ALLOWED_USER_ID", "7331001")
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    monkeypatch.setenv("LIFEOS_DB_PATH", str(sinov_bazasi))
    sys.modules.pop("telegram_bot", None)
    modul = importlib.import_module("telegram_bot")
    modul.bot = _SoxtaBot()
    monkeypatch.setattr(
        modul.source_digest,
        "manbalarni_korish",
        lambda: database.get_channels_registry(sinov_bazasi),
    )
    monkeypatch.setattr(
        modul.source_digest,
        "dayjestni_korish",
        lambda item_type="grant", limit=50: database.get_digest_items(
            item_type=item_type, limit=limit, db_path=sinov_bazasi
        ),
    )
    monkeypatch.setattr(database, "DB_PATH", sinov_bazasi)
    yield modul
    sys.modules.pop("telegram_bot", None)


def _telegram_xabari(text, user_id=7331001, chat_type="private"):
    return SimpleNamespace(
        from_user=SimpleNamespace(id=user_id, first_name="Sinov"),
        chat=SimpleNamespace(id=user_id if chat_type == "private" else -100123, type=chat_type),
        text=text,
    )


def test_blueprint_reestri_18_ta_noyob_kod_bilan_faqat_katalog(sinov_bazasi):
    database.initialize_database(sinov_bazasi)
    rows = database.get_channels_registry(sinov_bazasi)
    assert len(rows) == 18
    assert len({row["source_code"] for row in rows}) == 18
    assert [row["source_code"] for row in rows] == [f"SRC-{n:02d}" for n in range(1, 19)]
    assert all(row["status"] == "catalog_only" for row in rows)
    assert all(row["url_status"] == "unresolved" for row in rows)
    assert all(row["original_url"] is None for row in rows)
    assert all(row["platform_permission_status"] == "unknown" for row in rows)
    assert all(row["content_permission_status"] == "unknown" for row in rows)
    assert rows[0]["name"] == "SkillSwap (Asosiy kanal)"
    assert rows[5]["monitoring_mode"] == "MONITOR_NEWS"


def test_src_kodi_boyicha_qayta_import_dublikat_yaratmaydi(sinov_bazasi):
    rows = [
        {
            "source_code": code,
            "name": name,
            "area": area,
            "monitoring_mode": mode,
            "goal_rule": rule,
            "original_url": None,
        }
        for code, name, area, mode, rule in database.TELEGRAM_MANBALAR_BLUEPRINTI
    ]
    assert database.upsert_channel_registry(rows, sinov_bazasi) == 18
    assert database.upsert_channel_registry(rows, sinov_bazasi) == 18
    assert len(database.get_channels_registry(sinov_bazasi)) == 18

    rows[0]["original_url"] = "https://t.me/skillswap"
    database.upsert_channel_registry(rows[:1], sinov_bazasi)
    database.upsert_channel_registry([dict(rows[0], original_url=None)], sinov_bazasi)
    saved = database.get_channels_registry(sinov_bazasi)[0]
    assert saved["original_url"] == "https://t.me/skillswap"
    assert saved["url_status"] == "provided"
    assert saved["status"] == "catalog_only"


def test_dayjest_takror_import_va_grant_filtri(sinov_bazasi, monkeypatch):
    ai_calls = []
    monkeypatch.setattr(ai_router, "route_request", lambda request: ai_calls.append(request))
    payload = _payload()
    first = _import(payload, sinov_bazasi)
    second = _import(payload, sinov_bazasi)

    assert first["added"] == 2
    assert second["added"] == 0
    assert second["updated"] == 0
    assert second["unchanged"] == 2
    assert len(database.get_digest_items("grant", db_path=sinov_bazasi)) == 1
    assert len(database.get_digest_items("ad", db_path=sinov_bazasi)) == 1
    assert database.get_digest_items("grant", db_path=sinov_bazasi)[0]["title"] == "Sinov granti"
    assert ai_calls == []


def test_ruxsatsiz_material_import_qilinmaydi_va_ai_ga_bormaydi(sinov_bazasi, monkeypatch):
    ai_calls = []
    monkeypatch.setattr(ai_router, "route_request", lambda request: ai_calls.append(request))
    payload = _payload()
    payload["source"]["content_permission_status"] = "unknown"

    with pytest.raises(source_digest.SourceDigestError, match="ruxsati"):
        _import(payload, sinov_bazasi)

    assert database.get_digest_sources(sinov_bazasi) == []
    assert database.get_digest_items(db_path=sinov_bazasi) == []
    assert ai_calls == []


def test_telegram_havolali_dayjest_materiali_rad_etiladi(sinov_bazasi):
    payload = _payload()
    payload["items"][0]["original_url"] = "https://t.me/public_channel/123"
    with pytest.raises(source_digest.SourceDigestError, match="Telegram postlari"):
        _import(payload, sinov_bazasi)
    assert database.get_digest_sources(sinov_bazasi) == []


def test_import_xatosida_oldingi_dayjest_va_cursor_ozgarmaydi(sinov_bazasi):
    first_item = _item("grant-01", "grant", "Avvalgi sarlavha", "Oldingi holat.")
    _import(_payload([first_item], cursor="oldingi-cursor"), sinov_bazasi)
    with database.connection_manager(sinov_bazasi) as conn:
        conn.execute(
            """
            CREATE TRIGGER test_dayjest_ataylab_xato
            BEFORE INSERT ON digest_items
            WHEN NEW.external_id = 'ad-01'
            BEGIN
                SELECT RAISE(ABORT, 'sinov xatosi');
            END
            """
        )

    changed_item = _item("grant-01", "grant", "Yangi sarlavha", "Yangi ma'lumot.")
    payload = _payload(
        [changed_item, _item("ad-01", "ad", "Sinov reklamasi", "Reklama sababi.")],
        cursor="yangi-cursor",
    )
    with pytest.raises(source_digest.SourceDigestError):
        _import(payload, sinov_bazasi)

    source = database.get_digest_sources(sinov_bazasi)[0]
    item = database.get_digest_items("grant", db_path=sinov_bazasi)[0]
    assert source["last_success_cursor"] == "oldingi-cursor"
    assert item["title"] == "Avvalgi sarlavha"
    assert len(database.get_digest_items(db_path=sinov_bazasi)) == 1


def test_sources_faqat_egaga_ochiladi_va_18_manbani_korsatadi(manba_bot):
    manba_bot.telegram_manbalarini_korsatish(_telegram_xabari("/sources", user_id=7000))
    assert manba_bot.bot.javoblar == ["Ruxsat yo'q"]

    manba_bot.telegram_manbalarini_korsatish(_telegram_xabari("/sources"))
    matn = "\n".join(manba_bot.bot.javoblar + [qator[1] for qator in manba_bot.bot.xabarlar])
    assert "SRC-01 — SkillSwap (Asosiy kanal)" in matn
    assert "SRC-18 — Najot Ta'lim (by SkillSwap)" in matn
    assert matn.count("Asl havola: aniqlanmagan") == 18
    assert "faqat katalog" in matn


def test_digest_bot_grant_filtrini_korsatadi(manba_bot, sinov_bazasi):
    _import(_payload(), sinov_bazasi)
    manba_bot.dayjestni_korsatish(_telegram_xabari("/digest grant"))
    matn = "\n".join(manba_bot.bot.javoblar)
    assert "Sinov granti" in matn
    assert "Sinov reklamasi" not in matn
    assert "Muddat: ko‘rsatilmagan" in matn

    manba_bot.bot.javoblar.clear()
    manba_bot.dayjestni_korsatish(_telegram_xabari("/digest barchasi"))
    matn = "\n".join(manba_bot.bot.javoblar)
    assert "Sinov granti" in matn
    assert "Sinov reklamasi" in matn


def test_digest_import_buyrugida_alohida_rozilik_soraydi(manba_bot):
    manba_bot.dayjest_importini_boshlash(_telegram_xabari("/digest_import"))
    assert " /digest_import ruxsat " in f" {manba_bot.bot.javoblar[-1]} "
    assert not manba_bot.PENDING_SOURCE_IMPORTS

    manba_bot.dayjest_importini_boshlash(_telegram_xabari("/digest_import ruxsat"))
    assert (7331001, 7331001) in manba_bot.PENDING_SOURCE_IMPORTS


def test_telegram_json_importi_rozilikdan_keyin_bazaga_yetib_boradi(manba_bot, sinov_bazasi):
    fayl_baytlari = json.dumps(_payload(), ensure_ascii=False).encode("utf-8")
    manba_bot.bot.fayl_baytlari = fayl_baytlari
    manba_bot.dayjest_importini_boshlash(_telegram_xabari("/digest_import ruxsat"))
    hujjat = SimpleNamespace(file_id="file-sinov", file_name="dayjest.json", file_size=len(fayl_baytlari))
    xabar = _telegram_xabari("", user_id=7331001)
    xabar.document = hujjat

    manba_bot.hemis_json_faylini_import_qilish(xabar)

    assert not manba_bot.PENDING_SOURCE_IMPORTS
    assert len(database.get_digest_items(db_path=sinov_bazasi)) == 2
    assert "Ruxsatli dayjest import qilindi" in manba_bot.bot.javoblar[-1]
