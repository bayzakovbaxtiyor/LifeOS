import importlib
import io
import json
import sys
import uuid
from types import SimpleNamespace

import pytest
from pypdf import PdfWriter

import ai_planner
import database
import media_ingest


@pytest.fixture
def media_bot(monkeypatch, sinov_bazasi):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:fake")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti")
    monkeypatch.setenv("ALLOWED_USER_ID", "7331001")
    monkeypatch.setenv("ALLOWED_FORUM_CHAT_ID", "-1001234567890")
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    monkeypatch.setenv("LIFEOS_GOOGLE_DOC_ID", "sinov-hujjat")
    database.DB_PATH = sinov_bazasi
    sys.modules.pop("telegram_bot", None)
    modul = importlib.import_module("telegram_bot")
    yield modul
    sys.modules.pop("telegram_bot", None)


class SoxtaBot:
    def __init__(self, media=None):
        self.media = media or {}
        self.xabarlar = []
        self.javoblar = []
        self.tahrirlar = []
        self.tugma_javoblari = []
        self.keyingi_qadam = None

    def send_message(self, chat_id, text, **kwargs):
        self.xabarlar.append({"chat_id": chat_id, "text": text, **kwargs})
        return SimpleNamespace(
            message_id=len(self.xabarlar),
            chat=SimpleNamespace(id=chat_id, type="private"),
            text=text,
        )

    def reply_to(self, message, text, **kwargs):
        self.xabarlar.append({"chat_id": message.chat.id, "text": text, **kwargs})
        return SimpleNamespace(
            message_id=len(self.xabarlar), chat=message.chat, text=text
        )

    def edit_message_text(self, **kwargs):
        self.tahrirlar.append(kwargs)

    def edit_message_reply_markup(self, **kwargs):
        return True

    def answer_callback_query(self, callback_id, text="", **kwargs):
        self.tugma_javoblari.append({"id": callback_id, "text": text, **kwargs})

    def register_next_step_handler(self, message, callback, *args, **kwargs):
        self.keyingi_qadam = (callback, args)

    def get_file(self, file_id):
        return SimpleNamespace(file_path=file_id, file_size=len(self.media[file_id]))

    def download_file(self, file_path):
        return self.media[file_path]


def _ai_natija(source_type, page_count=None):
    extracted = "Mayatnikning davri tebranish vaqtiga bog'liq."
    if source_type == "pdf":
        citation = {"source_reference": "sahifa: 1", "evidence": "Mayatnikning davri"}
    elif source_type == "video":
        citation = {"source_reference": "vaqt: 00:00:10", "evidence": "Mayatnikning davri"}
    else:
        citation = {"source_reference": "rasm", "evidence": "Mayatnikning davri"}
    return {
        "title": "Mayatnik davri",
        "subject": "Fizika",
        "extracted_text": extracted,
        "key_idea": "Mayatnikning davri tebranish vaqtiga bog'liq.",
        "example": "Bir tebranish vaqtini o'lchab davrni topish mumkin.",
        "review_question": "Davr qanday o'lchanadi?",
        "unclear_segments": [],
        "citations": [citation],
        "model": "sinov-modeli",
    }


def _pdf_yaratish(sahifa_soni=2):
    yozuvchi = PdfWriter()
    for _ in range(sahifa_soni):
        yozuvchi.add_blank_page(width=300, height=400)
    oqim = io.BytesIO()
    yozuvchi.write(oqim)
    return oqim.getvalue()


def test_rasm_ikki_sahifali_pdf_va_video_turlari_tekshiriladi(tmp_path):
    rasm = b"\xff\xd8\xff" + b"x" * 200
    assert media_ingest.tekshir_media(rasm, "image", "image/jpeg")["page_count"] is None

    pdf_nati = media_ingest.tekshir_media(
        _pdf_yaratish(2), "pdf", "application/pdf"
    )
    assert pdf_nati["page_count"] == 2

    video = b"\x00\x00\x00\x18ftypisom" + b"x" * 100
    video_nati = media_ingest.tekshir_media(
        video, "video", "video/mp4", duration_seconds=75
    )
    assert video_nati["duration_seconds"] == 75


@pytest.mark.parametrize(
    "source_type,telegram_field,media_bytes,mime_type,extra",
    [
        (
            "image", "photo", b"\xff\xd8\xff" + b"a" * 200, None,
            lambda mid, size: {"photo": [SimpleNamespace(file_id="photo", file_size=size)]},
        ),
        (
            "pdf", "document", None, "application/pdf",
            lambda mid, size: {"document": SimpleNamespace(
                file_id="pdf", file_size=size, file_name="dars.pdf", mime_type="application/pdf"
            )},
        ),
        (
            "video", "video", b"\x00\x00\x00\x18ftypisom" + b"v" * 200, "video/mp4",
            lambda mid, size: {"video": SimpleNamespace(
                file_id="video", file_size=size, duration=75, mime_type="video/mp4"
            )},
        ),
    ],
)
def test_telegram_qoralama_rasm_pdf_va_videoni_manbali_konspektga_ulaydi(
    media_bot, monkeypatch, source_type, telegram_field, media_bytes, mime_type, extra
):
    modul = media_bot
    if source_type == "pdf":
        media_bytes = _pdf_yaratish(2)
    file_id = {"image": "photo", "pdf": "pdf", "video": "video"}[source_type]
    soxta_bot = SoxtaBot({file_id: media_bytes})
    monkeypatch.setattr(modul, "bot", soxta_bot)
    monkeypatch.setattr(
        modul,
        "manbali_media_konspekt_tuzish",
        lambda **kwargs: _ai_natija(source_type, kwargs.get("page_count")),
    )
    modul.AI_OXIRGI_SOROV.clear()
    mid = {"image": 401, "pdf": 402, "video": 403}[source_type]
    fields = extra(mid, len(media_bytes))
    xabar = SimpleNamespace(
        message_id=mid,
        from_user=SimpleNamespace(id=7331001),
        chat=SimpleNamespace(id=7331001, type="private"),
        text=None,
        **fields,
    )

    modul._ingest_yuborilgan_materialni_qabul_qilish(xabar, "O'quv materiallari")

    with database.connection_manager(database.DB_PATH) as conn:
        row = conn.execute(
            "SELECT * FROM media_ingestions WHERE source_message_id = ?", (mid,)
        ).fetchone()
    assert row is not None
    assert row["source_type"] == source_type
    assert row["processing_ms"] >= 0
    assert "Mayatnikning davri" in row["draft_text"]
    if source_type == "pdf":
        assert row["page_count"] == 2
        assert "sahifa: 1" in row["draft_text"]
    if source_type == "video":
        assert row["duration_seconds"] == 75
        assert "AI ishlov vaqti:" in row["draft_text"]
    assert any("Manbadagi dalillar" in item["text"] for item in soxta_bot.xabarlar)


def test_transkript_vaqt_belgisini_tekshiradi_va_noaniq_vaqtni_rad_etadi():
    assert media_ingest.tekshir_transkript("00:00:04 Kuch ta'sir etsa, jism tezlanadi.").startswith("00:00:04")
    with pytest.raises(media_ingest.MediaIngestError, match="vaqt belgisi"):
        media_ingest.tekshir_transkript("Kuch va tezlanish haqida dars.")


def test_ruxsatli_forum_topigidagi_media_qoralamasi_egasining_shaxsiy_chatiga_boradi(
    media_bot, monkeypatch, sinov_bazasi
):
    modul = media_bot
    forum_id = -1001234567890
    database.bind_telegram_topic(
        forum_id, 77, "Matematika", 7331001, db_path=sinov_bazasi
    )
    rasm = b"\xff\xd8\xff" + b"f" * 200
    soxta_bot = SoxtaBot({"photo": rasm})
    monkeypatch.setattr(modul, "bot", soxta_bot)
    monkeypatch.setattr(
        modul,
        "manbali_media_konspekt_tuzish",
        lambda **kwargs: _ai_natija("image"),
    )
    modul.AI_OXIRGI_SOROV.clear()
    xabar = SimpleNamespace(
        message_id=601,
        from_user=SimpleNamespace(id=7331001),
        chat=SimpleNamespace(id=forum_id, type="supergroup", is_forum=True),
        message_thread_id=77,
        text=None,
        photo=[SimpleNamespace(file_id="photo", file_size=len(rasm))],
    )

    modul._ingest_yuborilgan_materialni_qabul_qilish(xabar, "Matematika")

    with database.connection_manager(sinov_bazasi) as conn:
        row = conn.execute(
            "SELECT * FROM media_ingestions WHERE source_message_id = ?", (601,)
        ).fetchone()
    assert row["source_chat_id"] == forum_id
    assert row["subject"] == "Matematika"
    assert any(
        item["chat_id"] == 7331001 and "Manbadagi dalillar" in item["text"]
        for item in soxta_bot.xabarlar
    )
    assert not any(
        item["chat_id"] == forum_id and "Manbadagi dalillar" in item["text"]
        for item in soxta_bot.xabarlar
    )


def test_vaqtinchalik_media_success_va_xatoda_tozalanadi(tmp_path):
    rasm = b"\xff\xd8\xff" + b"z"
    with media_ingest.vaqtincha_media_fayli(rasm, "image", temp_root=tmp_path) as yoli:
        assert yoli.is_file()
        assert yoli.read_bytes() == rasm
    assert list(tmp_path.iterdir()) == []

    with pytest.raises(RuntimeError):
        with media_ingest.vaqtincha_media_fayli(rasm, "image", temp_root=tmp_path):
            raise RuntimeError("sinov")
    assert list(tmp_path.iterdir()) == []


def test_gemini_media_dalilini_aniq_matn_va_sahifa_bilan_tekshiradi(monkeypatch):
    natija = _ai_natija("pdf")
    natija.pop("model")

    class FakePart:
        @staticmethod
        def from_bytes(data, mime_type):
            return SimpleNamespace(data=data, mime_type=mime_type)

    monkeypatch.setattr(ai_planner, "genai", object())
    monkeypatch.setattr(ai_planner, "types", SimpleNamespace(Part=FakePart))
    monkeypatch.setattr(ai_planner, "_geminidan_json_olish", lambda *a, **k: (natija, "sinov-modeli"))
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti")

    tekshirildi = ai_planner.manbali_media_konspekt_tuzish(
        media_bytes=_pdf_yaratish(2),
        mime_type="application/pdf",
        source_type="pdf",
        page_count=2,
    )
    assert tekshirildi["citations"][0]["source_reference"] == "sahifa: 1"
    assert tekshirildi["model"] == "sinov-modeli"

    natija["citations"][0]["source_reference"] = "sahifa: 3"
    with pytest.raises(ai_planner.AIPlannerError, match="sahifa raqami"):
        ai_planner.manbali_media_konspekt_tuzish(
            media_bytes=_pdf_yaratish(2),
            mime_type="application/pdf",
            source_type="pdf",
            page_count=2,
        )


@pytest.mark.parametrize("ai_xatosi", [False, True])
def test_video_gemini_fayli_yuklanib_ishlovdan_song_ochiriladi(monkeypatch, ai_xatosi):
    natija = _ai_natija("video")
    natija.pop("model")
    fayllar = SimpleNamespace(yuklangan=None, ochirishlar=[],
                              upload=None, get=None, delete=None)

    def yuklash(*, file, config=None):
        fayllar.yuklangan = file.read()
        return SimpleNamespace(
            name="files/lifeos-vaktinchalik",
            uri="https://gemini.test/media",
            mime_type="video/mp4",
            state=SimpleNamespace(name="ACTIVE"),
        )

    def ochirish(*, name):
        fayllar.ochirishlar.append(name)

    fayllar.upload = yuklash
    fayllar.delete = ochirish
    client = SimpleNamespace(files=fayllar, yopildi=False)
    client.close = lambda: setattr(client, "yopildi", True)

    class FakePart:
        @staticmethod
        def from_uri(*, file_uri, mime_type=None):
            return SimpleNamespace(file_uri=file_uri, mime_type=mime_type)

        @staticmethod
        def from_bytes(**kwargs):
            return kwargs

    monkeypatch.setattr(
        ai_planner,
        "types",
        SimpleNamespace(
            Part=FakePart,
            UploadFileConfig=lambda **kwargs: kwargs,
            HttpOptions=lambda **kwargs: kwargs,
            HttpRetryOptions=lambda **kwargs: kwargs,
        ),
    )
    monkeypatch.setattr(ai_planner, "genai", SimpleNamespace(Client=lambda **kwargs: client))
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti")
    sorov = {}

    def gemini(*args, **kwargs):
        sorov.update(kwargs)
        if ai_xatosi:
            raise ai_planner.AIPlannerError("Sinovdagi xavfsiz xato.")
        return natija, "sinov-modeli"

    monkeypatch.setattr(ai_planner, "_geminidan_json_olish", gemini)
    media_bytes = b"\x00\x00\x00\x18ftypisom" + b"v" * 120

    if ai_xatosi:
        with pytest.raises(ai_planner.AIPlannerError):
            ai_planner.manbali_media_konspekt_tuzish(
                media_bytes=media_bytes,
                mime_type="video/mp4",
                source_type="video",
                duration_seconds=75,
            )
    else:
        result = ai_planner.manbali_media_konspekt_tuzish(
            media_bytes=media_bytes,
            mime_type="video/mp4",
            source_type="video",
            duration_seconds=75,
        )
        assert result["model"] == "sinov-modeli"
        part = sorov["contents"][1]
        assert part.file_uri == "https://gemini.test/media"
        assert part.mime_type == "video/mp4"

    assert fayllar.yuklangan == media_bytes
    assert fayllar.ochirishlar == ["files/lifeos-vaktinchalik"]
    assert client.yopildi is True


def test_tasdiqdan_oldin_bekor_qilish_hech_qaysi_manzilga_yozmaydi(
    media_bot, monkeypatch, sinov_bazasi, tmp_path
):
    modul = media_bot
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(modul, "bot", soxta_bot)
    ingest_id = uuid.uuid4().hex
    qayd = database.create_media_ingestion(
        {
            "ingest_id": ingest_id,
            "source_chat_id": 7331001,
            "owner_user_id": 7331001,
            "source_message_id": 501,
            "source_type": "image",
            "source_name": "dars.jpg",
            "mime_type": "image/jpeg",
            "source_size": 203,
            "duration_seconds": None,
            "page_count": None,
            "title": "Mayatnik",
            "subject": "Fizika",
            "extracted_text": "Mayatnikning davri.",
            "draft_text": "Asosiy fikr: Mayatnikning davri. Manba dalili: rasm.",
            "evidence": [{"source_reference": "rasm", "evidence": "Mayatnikning davri"}],
            "destinations": ["docs", "brain", "vault"],
            "document_id": "sinov-hujjat",
            "processing_ms": 1250,
        },
        db_path=sinov_bazasi,
    )
    assert qayd["status"] == "draft"
    qoralama_matni = modul._ingest_qoralama_matni(qayd)
    assert "Google Docs manzili: hujjat ID sinov-hujjat" in qoralama_matni
    assert "AI Brain manzili:" in qoralama_matni and "knowledge_nodes jadvali" in qoralama_matni
    assert f"data/brain_vault/{ingest_id}.md" in qoralama_matni

    def taqiqlangan(*args, **kwargs):
        pytest.fail("Bekor qilishda tashqi saqlash manzili chaqirildi")

    monkeypatch.setattr(modul.google_docs_notes, "append_media_ingestion", taqiqlangan)
    monkeypatch.setattr(modul.ai_brain, "save_media_summary", taqiqlangan)
    monkeypatch.setattr(modul, "_ingest_vaultga_yozish", taqiqlangan)
    call = SimpleNamespace(
        id="bekor",
        data=f"mi_cancel_{ingest_id}",
        from_user=SimpleNamespace(id=7331001),
        message=SimpleNamespace(
            chat=SimpleNamespace(id=7331001, type="private"), message_id=7
        ),
    )

    modul.media_ingest_tugmasi(call)

    bekor_qilingan = database.get_media_ingestion(ingest_id, db_path=sinov_bazasi)
    assert bekor_qilingan["status"] == "cancelled"
    assert database.get_knowledge_nodes(db_path=sinov_bazasi) == []
    assert not (tmp_path / "data" / "brain_vault").exists()
    assert "Google Docs, AI Brain va Brain Vault o'zgarmadi" in soxta_bot.xabarlar[-1]["text"]


def test_saqlash_tasdigidan_keyin_barcha_tanlangan_manzilga_bir_marta_yozadi(
    media_bot, monkeypatch, sinov_bazasi, tmp_path
):
    modul = media_bot
    soxta_bot = SoxtaBot()
    monkeypatch.setattr(modul, "bot", soxta_bot)
    monkeypatch.setattr(modul, "BASE_DIR", str(tmp_path))
    docs_yozuvlari = []
    monkeypatch.setattr(
        modul.google_docs_notes,
        "append_media_ingestion",
        lambda ingest_id, content, document_id=None: docs_yozuvlari.append(
            (ingest_id, content, document_id)
        ),
    )
    ingest_id = uuid.uuid4().hex
    database.create_media_ingestion(
        {
            "ingest_id": ingest_id,
            "source_chat_id": 7331001,
            "owner_user_id": 7331001,
            "source_message_id": 502,
            "source_type": "video",
            "source_name": "dars.mp4",
            "mime_type": "video/mp4",
            "source_size": 4000,
            "duration_seconds": 75,
            "page_count": None,
            "title": "Mayatnik",
            "subject": "Fizika",
            "extracted_text": "Mayatnikning davri.",
            "draft_text": "Asosiy fikr: Mayatnikning davri. Manba: vaqt 00:00:10.",
            "evidence": [{"source_reference": "vaqt: 00:00:10", "evidence": "Mayatnikning davri"}],
            "destinations": ["docs", "brain", "vault"],
            "document_id": "sinov-hujjat",
            "processing_ms": 4321,
        },
        db_path=sinov_bazasi,
    )
    call = SimpleNamespace(
        id="saqlash",
        data=f"mi_save_{ingest_id}",
        from_user=SimpleNamespace(id=7331001),
        message=SimpleNamespace(
            chat=SimpleNamespace(id=7331001, type="private"), message_id=8
        ),
    )

    modul.media_ingest_tugmasi(call)

    saved = database.get_media_ingestion(ingest_id, db_path=sinov_bazasi)
    assert saved["status"] == "saved"
    assert set(json.loads(saved["target_status_json"]).values()) == {"saved"}
    assert len(docs_yozuvlari) == 1
    assert database.get_knowledge_nodes(db_path=sinov_bazasi)[0]["name"] == "Mayatnik"
    assert (tmp_path / "data" / "brain_vault" / f"{ingest_id}.md").is_file()

    modul.media_ingest_tugmasi(call)
    assert len(docs_yozuvlari) == 1
    assert len(database.get_knowledge_nodes(db_path=sinov_bazasi)) == 1
