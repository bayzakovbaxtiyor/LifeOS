import importlib
import json
import sys
from types import SimpleNamespace

import pytest

import ai_brain
import course_catalog
import database


EGASI_ID = 7331001


def _materiallar(vault, *, ruxsat_holati="approved"):
    records = []
    for number, title, filename in (
        (1, "Ethernet tarmoq asoslari", "dars-01.txt"),
        (2, "IP manzillash", "dars-02.txt"),
    ):
        local_path = f"SRC-16/sinov/modul-01/{filename}"
        file_path = vault / local_path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text("Sinov uchun sun'iy matn.", encoding="utf-8")
        records.append({
            "material_id": f"src16-sinov-{number}",
            "source_code": "SRC-16",
            "course_name": "Tarmoq asoslari sinov kursi",
            "module_name": "Birinchi modul",
            "lesson_number": number,
            "lesson_title": title,
            "lesson_summary": f"{title} bo'yicha egasi bergan qisqa izoh.",
            "material_type": "matn",
            "local_path": local_path,
            "original_source": f"Kurs egasi taqdim etgan {filename} sinov fayli",
            "permission_status": ruxsat_holati,
            "permission_source": "Kurs egasining yozma ruxsati, sinov qaydi 1",
            "acquisition_method": "owner_provided_file",
        })
    return records


def _manifestni_yoz(vault, records):
    vault.mkdir(parents=True, exist_ok=True)
    path = vault / "manifest.json"
    path.write_text(
        json.dumps({"schema_version": 1, "materials": records}, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def _tayyorla(vault, bazasi, records):
    manifest = _manifestni_yoz(vault, records)
    return course_catalog.prepare_channel_draft(
        "SRC-16",
        created_by=EGASI_ID,
        course_name="Tarmoq asoslari sinov kursi",
        manifest_path=manifest,
        vault_dir=vault,
        db_path=bazasi,
    )


def test_ikki_ruxsatli_dars_mundarijasi_brain_manbalari_va_qayta_import(
    tmp_path, sinov_bazasi
):
    vault = tmp_path / "data" / "course_vault"
    records = _materiallar(vault)
    unknown = dict(records[1])
    unknown.update({
        "material_id": "src16-sinov-aniqlanmagan",
        "lesson_number": 3,
        "lesson_title": "Ruxsati aniqlanmagan dars",
        "local_path": "SRC-16/sinov/modul-01/dars-03.txt",
        "permission_status": "unknown",
        "permission_source": "",
        "acquisition_method": None,
    })
    file_path = vault / unknown["local_path"]
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text("Katalogda qoladigan sinov fayli.", encoding="utf-8")
    records.append(unknown)

    prepared = _tayyorla(vault, sinov_bazasi, records)
    draft = prepared["draft"]
    lessons = json.loads(draft["lesson_payload_json"])
    assert [item["lesson_number"] for item in lessons] == [1, 2]
    assert draft["excluded_material_count"] == 1
    assert all(item["materials"][0]["original_source"] for item in lessons)

    confirmed = course_catalog.confirm_draft(
        draft["draft_id"], EGASI_ID, db_path=sinov_bazasi, vault_dir=vault
    )
    assert [item["name"] for item in confirmed["nodes"]] == [
        "Ethernet tarmoq asoslari", "IP manzillash"
    ]
    found = ai_brain.search_knowledge("ethernet", db_path=sinov_bazasi)
    assert found[0]["name"] == "Ethernet tarmoq asoslari"
    assert found[0]["course_sources"][0]["source_code"] == "SRC-16"
    assert found[0]["course_sources"][0]["material_type"] == "matn"
    assert found[0]["course_sources"][0]["original_source"].endswith("dars-01.txt sinov fayli")

    takror = _tayyorla(vault, sinov_bazasi, records)
    takror_tasdiq = course_catalog.confirm_draft(
        takror["draft"]["draft_id"], EGASI_ID, db_path=sinov_bazasi, vault_dir=vault
    )
    avvalgi_ids = [item["id"] for item in confirmed["nodes"]]
    assert [item["id"] for item in takror_tasdiq["nodes"]] == avvalgi_ids
    assert database.search_knowledge_nodes("ethernet", db_path=sinov_bazasi)[0]["id"] == avvalgi_ids[0]
    assert len(database.get_course_materials("SRC-16", db_path=sinov_bazasi)) == 3


@pytest.mark.parametrize("ruxsat_holati", ["unknown", "denied"])
def test_ruxsatsiz_material_katalogda_qoladi_brain_ga_kirmaydi(
    tmp_path, sinov_bazasi, ruxsat_holati
):
    vault = tmp_path / "data" / "course_vault"
    result = _tayyorla(vault, sinov_bazasi, _materiallar(vault, ruxsat_holati=ruxsat_holati))
    assert result["draft"] is None
    assert result["excluded_material_count"] == 2
    assert len(database.get_course_materials("SRC-16", db_path=sinov_bazasi)) == 2
    assert database.search_knowledge_nodes("ethernet", db_path=sinov_bazasi) == []


def test_kurs_papkasidan_chiqadigan_yol_rad_etiladi(tmp_path, sinov_bazasi):
    vault = tmp_path / "data" / "course_vault"
    records = _materiallar(vault)
    records[0]["local_path"] = "../tashqi.txt"
    _manifestni_yoz(vault, records)
    with pytest.raises(course_catalog.CourseCatalogError, match="tashqariga"):
        course_catalog.prepare_channel_draft(
            "SRC-16",
            created_by=EGASI_ID,
            course_name="Tarmoq asoslari sinov kursi",
            manifest_path=vault / "manifest.json",
            vault_dir=vault,
            db_path=sinov_bazasi,
        )


def test_eski_qoralama_kurs_tahrirlangach_tasdiqlanmaydi(tmp_path, sinov_bazasi):
    vault = tmp_path / "data" / "course_vault"
    records = _materiallar(vault)
    old = _tayyorla(vault, sinov_bazasi, records)["draft"]
    records[0]["lesson_title"] = "Ethernet tarmoqning yangi sarlavhasi"
    _tayyorla(vault, sinov_bazasi, records)
    with pytest.raises(course_catalog.CourseCatalogError, match="o'zgargan"):
        course_catalog.confirm_draft(
            old["draft_id"], EGASI_ID, db_path=sinov_bazasi, vault_dir=vault
        )
    assert database.search_knowledge_nodes("ethernet", db_path=sinov_bazasi) == []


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


def test_telegram_ingest_tasdiq_va_brain_qidiruvi(
    tmp_path, sinov_bazasi, monkeypatch
):
    vault = tmp_path / "data" / "course_vault"
    _manifestni_yoz(vault, _materiallar(vault))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:fake")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti_haqiqiy_emas")
    monkeypatch.setenv("ALLOWED_USER_ID", str(EGASI_ID))
    monkeypatch.setenv("ALLOWED_FORUM_CHAT_ID", "-1001234567890")
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    sys.modules.pop("telegram_bot", None)
    bot_mod = importlib.import_module("telegram_bot")
    soxta_bot = _SoxtaBot()
    monkeypatch.setattr(bot_mod, "bot", soxta_bot)
    monkeypatch.setattr(bot_mod.database, "DB_PATH", sinov_bazasi)

    asl_tayyorlash = bot_mod.course_catalog.prepare_channel_draft
    asl_tasdiqlash = bot_mod.course_catalog.confirm_draft

    def tayyorlash(src, **kwargs):
        kwargs.update({"manifest_path": vault / "manifest.json", "vault_dir": vault, "db_path": sinov_bazasi})
        return asl_tayyorlash(src, **kwargs)

    def tasdiqlash(draft_id, confirmed_by, **kwargs):
        kwargs.update({"vault_dir": vault, "db_path": sinov_bazasi})
        return asl_tasdiqlash(draft_id, confirmed_by, **kwargs)

    monkeypatch.setattr(bot_mod.course_catalog, "prepare_channel_draft", tayyorlash)
    monkeypatch.setattr(bot_mod.course_catalog, "confirm_draft", tasdiqlash)
    asl_qidirish = bot_mod.ai_brain.search_knowledge

    def qidirish(*args, **kwargs):
        kwargs["db_path"] = sinov_bazasi
        return asl_qidirish(*args, **kwargs)

    monkeypatch.setattr(bot_mod.ai_brain, "search_knowledge", qidirish)

    xabar = SimpleNamespace(
        text="/ingest_channel SRC-16 | Tarmoq asoslari sinov kursi",
        from_user=SimpleNamespace(id=EGASI_ID),
        chat=SimpleNamespace(id=EGASI_ID, type="private"),
    )
    bot_mod.kurs_mundarijasini_boshlash(xabar)
    assert "Ethernet tarmoq asoslari" in soxta_bot.xabarlar[0]["text"]
    assert "IP manzillash" in soxta_bot.xabarlar[0]["text"]
    with database.connection_manager(sinov_bazasi) as conn:
        draft_id = conn.execute("SELECT draft_id FROM course_ingest_drafts").fetchone()[0]

    callback = SimpleNamespace(
        id="sinov-callback",
        data=f"ci_confirm_{draft_id}",
        from_user=SimpleNamespace(id=EGASI_ID),
        message=SimpleNamespace(chat=SimpleNamespace(id=EGASI_ID, type="private"), message_id=1),
    )
    bot_mod.kurs_mundarijasi_tugmasi_bosilganda(callback)
    assert "2 ta dars AI Brain ga" in soxta_bot.xabarlar[-1]["text"]
    bot_mod.ai_brain_qidirish(SimpleNamespace(
        text="/brain ethernet",
        from_user=SimpleNamespace(id=EGASI_ID),
        chat=SimpleNamespace(id=EGASI_ID, type="private"),
    ))
    assert "Kursning asl manbalari" in soxta_bot.javoblar[-1]["text"]
    assert "SRC-16" in soxta_bot.javoblar[-1]["text"]
    assert "data/course_vault/SRC-16/sinov/modul-01/dars-01.txt" in soxta_bot.javoblar[-1]["text"]
    sys.modules.pop("telegram_bot", None)
