"""Google Docs ga egasi tasdiqlagan qaydlarni takrorlamasdan qo'shish."""

import logging
import os
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import database

BASE_DIR = Path(__file__).resolve().parent
GOOGLE_DOC_ID = os.getenv("LIFEOS_GOOGLE_DOC_ID", "").strip()
OAUTH_CLIENT_FILE = Path(
    os.getenv("GOOGLE_OAUTH_CLIENT_FILE", str(BASE_DIR / "credentials.json"))
)
OAUTH_TOKEN_FILE = Path(
    os.getenv("GOOGLE_OAUTH_TOKEN_FILE", str(BASE_DIR / ".secrets" / "google_docs_token.json"))
)
DOCS_SCOPE = ("https://www.googleapis.com/auth/documents",)
logger = logging.getLogger("lifeos.google_docs_notes")
_YOZUV_LOCK = threading.RLock()


class GoogleDocsError(Exception):
    """Hujjat amali uchun maxfiy ma'lumotsiz tushunarli xato."""


class GoogleDocsWriteUncertainError(GoogleDocsError):
    """Hujjatga yozuv holatini ulanish xatosi sabab aniqlab bo'lmaganda ishlatiladi."""


class _DocsSorov:
    def __init__(self, sessiya, usul, manzil, body=None):
        self.sessiya = sessiya
        self.usul = usul
        self.manzil = manzil
        self.body = body

    def execute(self):
        javob = self.sessiya.request(
            self.usul, self.manzil, json=self.body, timeout=20
        )
        javob.raise_for_status()
        return javob.json()


class _DocsHujjatlar:
    def __init__(self, sessiya):
        self.sessiya = sessiya

    def get(self, documentId):
        return _DocsSorov(
            self.sessiya,
            "GET",
            f"https://docs.googleapis.com/v1/documents/{quote(documentId, safe='')}",
        )

    def batchUpdate(self, documentId, body):
        return _DocsSorov(
            self.sessiya,
            "POST",
            f"https://docs.googleapis.com/v1/documents/{quote(documentId, safe='')}:batchUpdate",
            body=body,
        )


class _DocsXizmati:
    def __init__(self, sessiya):
        self.sessiya = sessiya

    def documents(self):
        return _DocsHujjatlar(self.sessiya)


def _xatoni_qayd_etish(amal, xato):
    logger.warning("Google Docs amali bajarilmadi: amal=%s, xato_turi=%s", amal, type(xato).__name__)


def _build_docs_service():
    """Mahalliy OAuth tokenidan Google Docs API xizmatini tayyorlaydi."""
    try:
        from google.auth.transport.requests import Request
        from google.auth.transport.requests import AuthorizedSession
        from google.oauth2.credentials import Credentials
    except ImportError as xato:
        raise GoogleDocsError(
            "Google Docs kutubxonalari o'rnatilmagan. requirements.txt ni qayta o'rnating."
        ) from xato

    if not OAUTH_TOKEN_FILE.is_file():
        raise GoogleDocsError(
            "Google hisobi ulanmagan. Google Docs API ni yoqing, credentials.json faylini qo'ying "
            "va python google_docs_auth.py buyrug'ini bir marta bajaring."
        )
    try:
        credentials = Credentials.from_authorized_user_file(str(OAUTH_TOKEN_FILE), DOCS_SCOPE)
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
            OAUTH_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
            OAUTH_TOKEN_FILE.write_text(credentials.to_json(), encoding="utf-8")
        if not credentials.valid:
            raise GoogleDocsError(
                "Google hisobi ruxsati yaroqsiz. python google_docs_auth.py buyrug'ini qayta bajaring."
            )
        return _DocsXizmati(AuthorizedSession(credentials))
    except GoogleDocsError:
        raise
    except Exception as xato:
        _xatoni_qayd_etish("hisobni_tekshirish", xato)
        raise GoogleDocsError(
            "Google hisobini tekshirib bo'lmadi. OAuth fayllari va internetni tekshiring."
        ) from None


def _hujjat_matnini_olish(hujjat):
    """Google Docs javobidagi matn qismlarini ichma-ich tuzilmalardan yig'adi."""
    matnlar = []

    def yur(qiymat):
        if isinstance(qiymat, dict):
            text_run = qiymat.get("textRun")
            if isinstance(text_run, dict) and isinstance(text_run.get("content"), str):
                matnlar.append(text_run["content"])
            for kalit, ichki in qiymat.items():
                if kalit != "textRun":
                    yur(ichki)
        elif isinstance(qiymat, list):
            for ichki in qiymat:
                yur(ichki)

    yur(hujjat.get("body", {}))
    return "".join(matnlar)


def _hujjatni_olish(service, document_id):
    return service.documents().get(documentId=document_id).execute()


def _hujjatga_qayd_qoshish(service, document_id, matn):
    return service.documents().batchUpdate(
        documentId=document_id,
        body={"requests": [{"insertText": {"endOfSegmentLocation": {}, "text": matn}}]},
    ).execute()


def _hujjat_havolasi(document_id):
    return f"https://docs.google.com/document/d/{document_id}/edit"


def _qayd_matnini_tuzish(qayd):
    sana = datetime.now(ZoneInfo("Asia/Tashkent")).strftime("%Y-%m-%d %H:%M")
    manba_turi = "matnli" if qayd["source_type"] == "text" else "ovozli"
    return (
        "\n\n---\n"
        f"LifeOS yozuv raqami: {qayd['entry_id']}\n"
        f"Sana: {sana} (Asia/Tashkent)\n"
        f"Manba: {manba_turi} xabar, ID {qayd['source_message_id']}\n\n"
        f"{qayd['draft_text'].strip()}\n"
    )


def save_approved_note(entry_id, db_path=database.DB_PATH, docs_service=None):
    """Tasdiqlangan qaydni bitta tanlangan hujjat oxiriga idempotent tarzda qo'shadi."""
    with _YOZUV_LOCK:
        qayd = database.get_document_note_entry(entry_id, db_path=db_path)
        if qayd is None:
            raise GoogleDocsError("Qayd topilmadi. Uni qayta yuboring.")
        if qayd["status"] == "saved":
            return qayd
        if qayd["status"] == "cancelled":
            raise GoogleDocsError("Bekor qilingan qaydni saqlab bo'lmaydi.")
        if qayd["status"] == "draft":
            qayd = database.set_document_note_status(entry_id, "saving", db_path=db_path)
        document_id = (qayd.get("document_id") or GOOGLE_DOC_ID).strip()
        if not document_id:
            database.set_document_note_status(entry_id, "draft", db_path=db_path)
            raise GoogleDocsError(
                ".env fayliga LIFEOS_GOOGLE_DOC_ID qiymatini kiriting va botni qayta ishga tushiring."
            )

        try:
            service = docs_service or _build_docs_service()
        except GoogleDocsError:
            database.set_document_note_status(entry_id, "draft", db_path=db_path)
            raise
        marker = f"LifeOS yozuv raqami: {entry_id}"
        document_url = _hujjat_havolasi(document_id)
        try:
            matn = _hujjat_matnini_olish(_hujjatni_olish(service, document_id))
        except Exception as xato:
            database.set_document_note_status(entry_id, "draft", db_path=db_path)
            _xatoni_qayd_etish("hujjatni_tekshirish", xato)
            raise GoogleDocsError(
                "Tanlangan Google hujjatini o'qib bo'lmadi. Hujjat ID si, ruxsat va internetni tekshiring."
            ) from None

        if marker in matn:
            return database.set_document_note_status(
                entry_id, "saved", document_url=document_url, db_path=db_path
            )

        qayd_matni = _qayd_matnini_tuzish(qayd)
        for urinish in range(2):
            try:
                _hujjatga_qayd_qoshish(service, document_id, qayd_matni)
                return database.set_document_note_status(
                    entry_id, "saved", document_url=document_url, db_path=db_path
                )
            except Exception as xato:
                _xatoni_qayd_etish("qaydni_qoshish", xato)
                try:
                    matn = _hujjat_matnini_olish(_hujjatni_olish(service, document_id))
                except Exception as tekshiruv_xatosi:
                    _xatoni_qayd_etish("noaniq_natijani_tekshirish", tekshiruv_xatosi)
                    raise GoogleDocsWriteUncertainError(
                        "Google hujjatiga yozuv natijasi noaniq. Tugmani yana bosing; avval yozuv raqami tekshiriladi."
                    ) from None
                if marker in matn:
                    return database.set_document_note_status(
                        entry_id, "saved", document_url=document_url, db_path=db_path
                    )
                if urinish == 0:
                    time.sleep(0.4)
                    continue
                database.set_document_note_status(entry_id, "draft", db_path=db_path)
                raise GoogleDocsError(
                    "Google hujjatiga yozib bo'lmadi. Internet yoki hujjat ruxsatini tekshirib, yana urinib ko'ring."
                ) from None


def append_media_ingestion(
    ingest_id, content, document_id=None, docs_service=None,
):
    """Manbali media konspektini aniq hujjat oxiriga belgi bilan idempotent qo'shadi."""
    if not isinstance(ingest_id, str) or not re.fullmatch(r"[0-9a-f]{32}", ingest_id):
        raise ValueError("Media yozuv raqami noto'g'ri.")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Google Docs ga yoziladigan konspekt bo'sh.")
    document_id = (document_id or GOOGLE_DOC_ID).strip()
    if not document_id:
        raise GoogleDocsError(
            ".env fayliga LIFEOS_GOOGLE_DOC_ID qiymatini kiriting va botni qayta ishga tushiring."
        )
    with _YOZUV_LOCK:
        try:
            service = docs_service or _build_docs_service()
        except GoogleDocsError:
            raise
        except Exception as xato:
            _xatoni_qayd_etish("media_hujjat_xizmatini_ochish", xato)
            raise GoogleDocsError("Google Docs xizmatini hozir tayyorlab bo'lmadi.") from None

        marker = f"LifeOS media yozuvi raqami: {ingest_id}"
        sana = datetime.now(ZoneInfo("Asia/Tashkent")).strftime("%Y-%m-%d %H:%M")
        matn = (
            "\n\n---\n"
            f"{marker}\n"
            f"Sana: {sana} (Asia/Tashkent)\n\n"
            f"{content.strip()}\n"
        )
        url = _hujjat_havolasi(document_id)
        try:
            avvalgi = _hujjat_matnini_olish(_hujjatni_olish(service, document_id))
        except Exception as xato:
            _xatoni_qayd_etish("media_hujjatini_tekshirish", xato)
            raise GoogleDocsError(
                "Tanlangan Google hujjatini o'qib bo'lmadi. Hujjat ruxsati va internetni tekshiring."
            ) from None
        if marker in avvalgi:
            return {"document_url": url, "already_written": True}

        for urinish in range(2):
            try:
                _hujjatga_qayd_qoshish(service, document_id, matn)
                return {"document_url": url, "already_written": False}
            except Exception as xato:
                _xatoni_qayd_etish("media_konspektini_qoshish", xato)
                try:
                    avvalgi = _hujjat_matnini_olish(_hujjatni_olish(service, document_id))
                except Exception as tekshiruv_xatosi:
                    _xatoni_qayd_etish("media_noaniq_natijani_tekshirish", tekshiruv_xatosi)
                    raise GoogleDocsWriteUncertainError(
                        "Google hujjatiga yozuv holati noaniq. Qayta urinishdan oldin yozuv raqami tekshiriladi."
                    ) from None
                if marker in avvalgi:
                    return {"document_url": url, "already_written": True}
                if urinish == 0:
                    time.sleep(0.4)
                    continue
                raise GoogleDocsError(
                    "Google hujjatiga konspekt yozib bo'lmadi. Internet yoki hujjat ruxsatini tekshiring."
                ) from None
        raise GoogleDocsError("Google hujjati amali yakunlanmadi. Keyinroq qayta urinib ko'ring.")


def bekor_qilish(entry_id, db_path=database.DB_PATH):
    """Tasdiqlanmagan qaydni bekor qiladi; Google hujjatiga murojaat qilmaydi."""
    qayd = database.get_document_note_entry(entry_id, db_path=db_path)
    if qayd is None:
        return None
    if qayd["status"] == "saved":
        return qayd
    if qayd["status"] == "saving":
        raise GoogleDocsError("Qayd saqlanmoqda. Biroz kutib, holatini qayta tekshiring.")
    return database.set_document_note_status(entry_id, "cancelled", db_path=db_path)
