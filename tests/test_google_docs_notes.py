import importlib
import sys
from types import SimpleNamespace
import uuid

import pytest

import database
import google_docs_notes


class _Sorov:
    def __init__(self, amal):
        self._amal = amal

    def execute(self):
        return self._amal()


class _Hujjatlar:
    def __init__(self, xizmat):
        self.xizmat = xizmat

    def get(self, documentId):
        assert documentId == self.xizmat.document_id
        self.xizmat.get_urinishlar += 1

        def oqish():
            if self.xizmat.get_urinishlar == self.xizmat.get_xatosi_raqami:
                raise TimeoutError("sinov o'qish xatosi")
            return {
                "body": {
                    "content": [
                        {
                            "paragraph": {
                                "elements": [
                                    {"textRun": {"content": self.xizmat.matn}}
                                ]
                            }
                        }
                    ]
                }
            }
        return _Sorov(oqish)

    def batchUpdate(self, documentId, body):
        assert documentId == self.xizmat.document_id
        self.xizmat.urinishlar += 1
        kiritiladigan = body["requests"][0]["insertText"]["text"]

        def bajarish():
            if self.xizmat.batch_xatosi:
                xato = self.xizmat.batch_xatosi.pop(0)
                if xato == "yozgach":
                    self.xizmat.matn = self.xizmat.matn.rstrip("\n") + kiritiladigan + "\n"
                    if self.xizmat.get_xatosi_soni:
                        self.xizmat.get_xatosi_soni -= 1
                    raise TimeoutError("sinov ulanish xatosi")
                if xato == "yozmasdan":
                    raise TimeoutError("sinov ulanish xatosi")
            self.xizmat.matn = self.xizmat.matn.rstrip("\n") + kiritiladigan + "\n"
            return {"documentId": documentId}

        return _Sorov(bajarish)


class _SoxtaGoogleDocs:
    def __init__(
        self,
        matn="Eski qayd matni.\n",
        batch_xatosi=None,
        get_xatosi_raqami=None,
    ):
        self.document_id = "sinov-hujjat"
        self.matn = matn
        self.batch_xatosi = list(batch_xatosi or [])
        self.get_xatosi_raqami = get_xatosi_raqami
        self.get_urinishlar = 0
        self.urinishlar = 0

    def documents(self):
        return _Hujjatlar(self)


def _qayd_yaratish(bazasi, message_id=42, source_type="text", text="Bugungi qaydim."):
    return database.create_document_note_entry(
        entry_id=uuid.uuid4().hex,
        source_chat_id=7331001,
        source_message_id=message_id,
        source_type=source_type,
        source_text=text,
        draft_text=text,
        document_id="sinov-hujjat",
        db_path=bazasi,
    )


def test_migratsiya_qayta_yurganda_qayta_qoshilmaydi(sinov_bazasi):
    database.initialize_database(sinov_bazasi)
    with database.connection_manager(sinov_bazasi) as conn:
        soni = conn.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version = ?", (8,)
        ).fetchone()[0]
        jadval_bor = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = ? AND name = ?",
            ("table", "document_note_entries"),
        ).fetchone()

    assert soni == 1
    assert jadval_bor is not None


def test_bekor_qilish_hujjatga_tegmaydi_va_manba_xabari_eslab_qolinadi(sinov_bazasi):
    qayd = _qayd_yaratish(sinov_bazasi)
    hujjat = _SoxtaGoogleDocs()

    bekor_qilingan = google_docs_notes.bekor_qilish(
        qayd["entry_id"], db_path=sinov_bazasi
    )

    assert bekor_qilingan["status"] == "cancelled"
    assert bekor_qilingan["source_message_id"] == 42
    assert hujjat.matn == "Eski qayd matni.\n"
    assert hujjat.urinishlar == 0


def test_tasdiq_qayta_bosilganda_bitta_qayd_qoshilib_eski_matn_saqlanadi(sinov_bazasi):
    qayd = _qayd_yaratish(sinov_bazasi, text="Yangi tasdiqlangan fikr.")
    hujjat = _SoxtaGoogleDocs()

    birinchi = google_docs_notes.save_approved_note(
        qayd["entry_id"], db_path=sinov_bazasi, docs_service=hujjat
    )
    ikkinchi = google_docs_notes.save_approved_note(
        qayd["entry_id"], db_path=sinov_bazasi, docs_service=hujjat
    )

    assert birinchi["status"] == ikkinchi["status"] == "saved"
    assert hujjat.matn.startswith("Eski qayd matni.")
    assert hujjat.matn.count(f"LifeOS yozuv raqami: {qayd['entry_id']}") == 1
    assert "Sana: 20" in hujjat.matn
    assert "Manba: matnli xabar, ID 42" in hujjat.matn
    assert "Yangi tasdiqlangan fikr." in hujjat.matn
    assert hujjat.urinishlar == 1


def test_google_yozgach_vaqt_uzilsa_raqam_boyicha_topilib_qayta_yozilmaydi(sinov_bazasi):
    qayd = _qayd_yaratish(sinov_bazasi)
    hujjat = _SoxtaGoogleDocs(batch_xatosi=["yozgach"])

    natija = google_docs_notes.save_approved_note(
        qayd["entry_id"], db_path=sinov_bazasi, docs_service=hujjat
    )

    assert natija["status"] == "saved"
    assert hujjat.urinishlar == 1
    assert hujjat.matn.count(f"LifeOS yozuv raqami: {qayd['entry_id']}") == 1


def test_google_yozuvni_qabul_qilmasa_avval_tekshiradi_keyin_chegaralangan_qayta_urinadi(
    sinov_bazasi,
):
    qayd = _qayd_yaratish(sinov_bazasi)
    hujjat = _SoxtaGoogleDocs(batch_xatosi=["yozmasdan"])

    natija = google_docs_notes.save_approved_note(
        qayd["entry_id"], db_path=sinov_bazasi, docs_service=hujjat
    )

    assert natija["status"] == "saved"
    assert hujjat.urinishlar == 2
    assert hujjat.matn.count(f"LifeOS yozuv raqami: {qayd['entry_id']}") == 1


def test_google_hujjatida_yozuv_borligini_tekshira_olmasa_keyingi_bosishda_topadi(
    sinov_bazasi,
):
    qayd = _qayd_yaratish(sinov_bazasi)
    hujjat = _SoxtaGoogleDocs(batch_xatosi=["yozgach"], get_xatosi_raqami=2)
    with pytest.raises(google_docs_notes.GoogleDocsWriteUncertainError):
        google_docs_notes.save_approved_note(
            qayd["entry_id"], db_path=sinov_bazasi, docs_service=hujjat
        )
    assert database.get_document_note_entry(
        qayd["entry_id"], db_path=sinov_bazasi
    )["status"] == "saving"

    natija = google_docs_notes.save_approved_note(
        qayd["entry_id"], db_path=sinov_bazasi, docs_service=hujjat
    )

    assert natija["status"] == "saved"
    assert hujjat.urinishlar == 1
    assert hujjat.matn.count(f"LifeOS yozuv raqami: {qayd['entry_id']}") == 1


class _SinovBot:
    def __init__(self, audio_bytes=b"sinov ovoz"):
        self.javoblar = []
        self.xabarlar = []
        self.callback_javoblari = []
        self.keyingi_qadam = None
        self.audio_bytes = audio_bytes

    def reply_to(self, message, text, **kwargs):
        javob = SimpleNamespace(
            message_id=len(self.javoblar) + 1,
            chat=message.chat,
            text=text,
        )
        self.javoblar.append({"message": javob, "text": text, **kwargs})
        return javob

    def send_message(self, chat_id, text, **kwargs):
        javob = SimpleNamespace(
            message_id=len(self.xabarlar) + 1,
            chat=SimpleNamespace(id=chat_id, type="private"),
            text=text,
        )
        self.xabarlar.append({"message": javob, "text": text, **kwargs})
        return javob

    def register_next_step_handler(self, message, callback, *args, **kwargs):
        self.keyingi_qadam = (callback, args)

    def edit_message_reply_markup(self, **kwargs):
        return True

    def answer_callback_query(self, callback_id, text="", **kwargs):
        self.callback_javoblari.append({"id": callback_id, "text": text, **kwargs})

    def get_file(self, file_id):
        return SimpleNamespace(file_path="ovoz.oga", file_size=len(self.audio_bytes))

    def download_file(self, file_path):
        return self.audio_bytes


@pytest.fixture
def bot_moduli(monkeypatch, sinov_bazasi):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:fake")
    monkeypatch.setenv("LLM_API_KEY", "sinov_kaliti")
    monkeypatch.setenv("ALLOWED_USER_ID", "7331001")
    monkeypatch.setenv("BOT_ACCESS_MODE", "public")
    database.DB_PATH = sinov_bazasi
    sys.modules.pop("telegram_bot", None)
    modul = importlib.import_module("telegram_bot")
    modul.google_docs_notes.GOOGLE_DOC_ID = "sinov-hujjat"
    yield modul
    sys.modules.pop("telegram_bot", None)


def _xabar(message_id, text=None, user_id=7331001, voice=None):
    return SimpleNamespace(
        message_id=message_id,
        from_user=SimpleNamespace(id=user_id, first_name="Sinov"),
        chat=SimpleNamespace(id=user_id, type="private"),
        text=text,
        voice=voice,
    )


def _tugma(modul, amal, entry_id, message_id=1):
    return SimpleNamespace(
        id=f"callback-{amal}-{entry_id}",
        data=f"dn_{amal}_{entry_id}",
        from_user=SimpleNamespace(id=7331001),
        message=SimpleNamespace(
            chat=SimpleNamespace(id=7331001, type="private"),
            message_id=message_id,
        ),
    )


def test_matn_qoralamasi_bekor_qilinganda_hujjat_ozgarmaydi(
    bot_moduli, monkeypatch
):
    modul = bot_moduli
    soxta_bot = _SinovBot()
    monkeypatch.setattr(modul, "bot", soxta_bot)
    modul.google_docs_matnli_qaydni_qabul_qilish(
        _xabar(71, "Matnli shaxsiy qayd.")
    )
    qoralama = database.get_document_note_entry(
        database.get_latest_open_document_note(
            7331001, db_path=database.DB_PATH
        )["entry_id"],
        db_path=database.DB_PATH,
    )
    hujjat = _SoxtaGoogleDocs()
    monkeypatch.setattr(
        modul.google_docs_notes,
        "_build_docs_service",
        lambda: hujjat,
    )

    modul.google_docs_qoralama_tugmasi(
        _tugma(modul, "cancel", qoralama["entry_id"])
    )

    assert hujjat.matn == "Eski qayd matni.\n"
    assert database.get_document_note_entry(
        qoralama["entry_id"], db_path=database.DB_PATH
    )["status"] == "cancelled"


def test_begona_foydalanuvchi_google_docs_qoralamasini_yaratolmaydi(
    bot_moduli, monkeypatch
):
    modul = bot_moduli
    soxta_bot = _SinovBot()
    monkeypatch.setattr(modul, "bot", soxta_bot)

    modul.google_docs_matnli_qaydni_qabul_qilish(
        _xabar(72, "Boshqa foydalanuvchining maxfiy matni.", user_id=9002002)
    )

    assert database.get_latest_open_document_note(
        9002002, db_path=database.DB_PATH
    ) is None
    assert soxta_bot.javoblar[-1]["text"] == "Ruxsat yo'q"


def test_ovoz_transkripti_tahrirlanib_ikki_marta_tasdiqlansa_bitta_yozuv_qoshiladi(
    bot_moduli, monkeypatch
):
    modul = bot_moduli
    soxta_bot = _SinovBot()
    monkeypatch.setattr(modul, "bot", soxta_bot)
    monkeypatch.setattr(
        modul,
        "ovozli_qaydni_transkripsiya_qilish",
        lambda *_args: {
            "transcript": "Bugun fizika darsida mayatnikni o'rgandim.",
            "unclear_segments": ["darsdan keyingi qisqa jumla"],
        },
    )
    modul.google_docs_ovozli_qaydni_qabul_qilish(
        _xabar(
            81,
            voice=SimpleNamespace(
                file_id="ovoz-fayl", duration=18, file_size=100, mime_type="audio/ogg"
            ),
        )
    )
    qayd = database.get_document_note_entry(
        database.get_latest_open_document_note(
            7331001, db_path=database.DB_PATH
        )["entry_id"],
        db_path=database.DB_PATH,
    )
    assert qayd["source_message_id"] == 81
    assert qayd["source_type"] == "voice"
    assert "darsdan keyingi qisqa jumla" in qayd["unclear_segments_json"]
    assert "Noaniq" in soxta_bot.javoblar[-1]["text"]

    modul.google_docs_qoralama_tugmasi(
        _tugma(modul, "edit", qayd["entry_id"])
    )
    callback, args = soxta_bot.keyingi_qadam
    callback(_xabar(82, "Tahrirlangan ovoz qaydi."), *args)

    hujjat = _SoxtaGoogleDocs()
    monkeypatch.setattr(
        modul.google_docs_notes, "_build_docs_service", lambda: hujjat
    )
    modul.google_docs_qoralama_tugmasi(
        _tugma(modul, "save", qayd["entry_id"])
    )
    modul.google_docs_qoralama_tugmasi(
        _tugma(modul, "save", qayd["entry_id"])
    )

    assert hujjat.matn.startswith("Eski qayd matni.")
    assert hujjat.matn.count(f"LifeOS yozuv raqami: {qayd['entry_id']}") == 1
    assert "Tahrirlangan ovoz qaydi." in hujjat.matn
    assert hujjat.urinishlar == 1
    assert database.get_document_note_entry(
        qayd["entry_id"], db_path=database.DB_PATH
    )["status"] == "saved"


def test_media_konspekti_google_docs_ga_belgi_bilan_bir_marta_qoshiladi():
    hujjat = _SoxtaGoogleDocs()
    ingest_id = uuid.uuid4().hex

    birinchi = google_docs_notes.append_media_ingestion(
        ingest_id,
        "Manbali fizika konspekti.",
        document_id="sinov-hujjat",
        docs_service=hujjat,
    )
    ikkinchi = google_docs_notes.append_media_ingestion(
        ingest_id,
        "Manbali fizika konspekti.",
        document_id="sinov-hujjat",
        docs_service=hujjat,
    )

    marker = f"LifeOS media yozuvi raqami: {ingest_id}"
    assert hujjat.matn.startswith("Eski qayd matni.")
    assert hujjat.matn.count(marker) == 1
    assert "Manbali fizika konspekti." in hujjat.matn
    assert birinchi["already_written"] is False
    assert ikkinchi["already_written"] is True
    assert hujjat.urinishlar == 1


def test_media_konspekti_hujjatga_yozilgach_uzilish_bolsa_dublikat_yaratmaydi():
    hujjat = _SoxtaGoogleDocs(batch_xatosi=["yozgach"])
    ingest_id = uuid.uuid4().hex

    natija = google_docs_notes.append_media_ingestion(
        ingest_id,
        "Video dars konspekti.",
        document_id="sinov-hujjat",
        docs_service=hujjat,
    )

    marker = f"LifeOS media yozuvi raqami: {ingest_id}"
    assert natija["already_written"] is True
    assert hujjat.matn.count(marker) == 1
    assert hujjat.urinishlar == 1
