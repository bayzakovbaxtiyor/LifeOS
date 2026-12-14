"""Ruxsatli o'quv mediani tekshirish, ko'rsatish va vaqtincha qayta ishlash."""

from contextlib import contextmanager
from pathlib import Path
import tempfile

try:
    from pypdf import PdfReader
except ImportError:  # Ishga tushirishda bog'liqlik yo'q bo'lsa tushunarli xabar beriladi.
    PdfReader = None


RASMLAR_ENG_KATTA_HAJM = 10 * 1024 * 1024
PDF_ENG_KATTA_HAJM = 20 * 1024 * 1024
VIDEO_ENG_KATTA_HAJM = 20 * 1024 * 1024
PDF_ENG_KOP_SAHIFA = 30
VIDEO_ENG_KOP_SONIYA = 600
MATN_ENG_KATTA_UZUNLIK = 12000
MANBA_MATNI_ENG_KATTA_UZUNLIK = 10000
KONSPEKT_ENG_KATTA_UZUNLIK = 8000


class MediaIngestError(Exception):
    """O'quv manbasi yaroqsiz yoki qo'llab-quvvatlanmaganda ishlatiladi."""


def _pdfni_oqish(media_bytes):
    if PdfReader is None:
        raise MediaIngestError(
            "PDF tekshiruvi uchun pypdf kutubxonasi yo'q. requirements.txt ni qayta o'rnating."
        )
    try:
        import io

        reader = PdfReader(io.BytesIO(media_bytes), strict=False)
        if reader.is_encrypted:
            raise MediaIngestError("Parol bilan himoyalangan PDF ni ochib bo'lmaydi.")
        page_count = len(reader.pages)
        if not 1 <= page_count <= PDF_ENG_KOP_SAHIFA:
            raise MediaIngestError(
                f"PDF 1 dan {PDF_ENG_KOP_SAHIFA} sahifagacha bo'lishi kerak."
            )
        sahifalar = []
        qolgan = MANBA_MATNI_ENG_KATTA_UZUNLIK
        for raqam, sahifa in enumerate(reader.pages, start=1):
            if qolgan <= 0:
                break
            matn = (sahifa.extract_text() or "").strip()
            if matn:
                bo_lak = matn[:qolgan]
                sahifalar.append(f"[Sahifa {raqam}]\n{bo_lak}")
                qolgan -= len(bo_lak)
        return page_count, "\n\n".join(sahifalar)
    except MediaIngestError:
        raise
    except Exception as xato:
        raise MediaIngestError("PDF fayli buzilgan yoki sahifalarini o'qib bo'lmadi.") from xato


def tekshir_media(media_bytes, source_type, mime_type=None, duration_seconds=None):
    """Fayl turi, imzosi, hajmi va kerak bo'lsa davomiylik yoki sahifasini tekshiradi."""
    if not isinstance(media_bytes, bytes) or not media_bytes:
        raise MediaIngestError("Yuborilgan o'quv fayli bo'sh.")
    if source_type == "image":
        if len(media_bytes) > RASMLAR_ENG_KATTA_HAJM:
            raise MediaIngestError("Rasm hajmi 10 megabaytdan oshmasligi kerak.")
        image_signatures = (
            media_bytes.startswith(b"\xff\xd8\xff"),
            media_bytes.startswith(b"\x89PNG\r\n\x1a\n"),
            len(media_bytes) >= 12 and media_bytes[:4] == b"RIFF" and media_bytes[8:12] == b"WEBP",
        )
        if not any(image_signatures) or mime_type not in {"image/jpeg", "image/png", "image/webp"}:
            raise MediaIngestError("Faqat JPEG, PNG yoki WebP rasm qabul qilinadi.")
        return {"page_count": None, "source_text": "", "duration_seconds": None}
    if source_type == "pdf":
        if len(media_bytes) > PDF_ENG_KATTA_HAJM:
            raise MediaIngestError("PDF hajmi 20 megabaytdan oshmasligi kerak.")
        if mime_type != "application/pdf" or not media_bytes.startswith(b"%PDF-"):
            raise MediaIngestError("Faqat haqiqiy PDF fayl qabul qilinadi.")
        page_count, source_text = _pdfni_oqish(media_bytes)
        return {"page_count": page_count, "source_text": source_text, "duration_seconds": None}
    if source_type == "video":
        if len(media_bytes) > VIDEO_ENG_KATTA_HAJM:
            raise MediaIngestError("Video hajmi 20 megabaytdan oshmasligi kerak.")
        if mime_type != "video/mp4" or len(media_bytes) < 12 or media_bytes[4:8] != b"ftyp":
            raise MediaIngestError("Hozircha faqat MP4 video qabul qilinadi.")
        if (
            isinstance(duration_seconds, bool)
            or not isinstance(duration_seconds, (int, float))
            or not 0 < duration_seconds <= VIDEO_ENG_KOP_SONIYA
        ):
            raise MediaIngestError("MP4 video davomiyligi 10 daqiqadan oshmasligi kerak.")
        return {"page_count": None, "source_text": "", "duration_seconds": duration_seconds}
    raise MediaIngestError("Bu fayl turi qo'llab-quvvatlanmaydi.")


def tekshir_transkript(text):
    """Transkript matni va undagi vaqt belgilarini tekshiradi."""
    import re

    if not isinstance(text, str) or not text.strip() or len(text.strip()) > MATN_ENG_KATTA_UZUNLIK:
        raise MediaIngestError("Transkript 1 dan 12000 belgigacha bo'lishi kerak.")
    belgilar = re.findall(r"(?<!\d)(\d{2}):(\d{2}):(\d{2})(?!\d)", text)
    if not belgilar:
        raise MediaIngestError(
            "Transkriptda HH:MM:SS vaqt belgisi bo'lishi kerak. Misol: 00:01:25 Matn."
        )
    if any(int(d) > 59 or int(s) > 59 for _, d, s in belgilar):
        raise MediaIngestError("Transkriptdagi vaqt belgisi HH:MM:SS shaklida bo'lishi kerak.")
    return text.strip()


@contextmanager
def vaqtincha_media_fayli(media_bytes, source_type, temp_root=None):
    """Media faylini vaqtinchalik papkaga yozib, chiqishda har doim o'chiradi."""
    kengaytma = {"image": ".img", "pdf": ".pdf", "video": ".mp4"}.get(source_type)
    if kengaytma is None:
        raise MediaIngestError("Vaqtinchalik fayl turi noto'g'ri.")
    with tempfile.TemporaryDirectory(prefix="lifeos_media_", dir=temp_root) as papka:
        yoli = Path(papka) / f"manba{kengaytma}"
        yoli.write_bytes(media_bytes)
        try:
            yield yoli
        finally:
            # TemporaryDirectory papka va faylni xato bo'lsa ham tozalaydi.
            pass


def konspektni_formatlash(
    result, *, source_name, source_type, page_count=None,
    duration_seconds=None, processing_ms=0,
):
    """Ko'rish va tahrirlash uchun manba, dalil va konspektni yagona matnga yig'adi."""
    nomlar = {
        "image": "rasm",
        "transcript": "foydalanuvchi bergan vaqt belgili transkript",
    }
    if source_type == "pdf":
        nomlar["pdf"] = f"PDF, {page_count} sahifa"
    elif source_type == "video":
        nomlar["video"] = f"MP4 video, {int(duration_seconds)} soniya"
    satrlar = [
        f"Sarlavha: {result['title'].strip()}",
        f"Fan yoki topik: {result['subject'].strip()}",
        f"Manba: {source_name} ({nomlar[source_type]})",
    ]
    if source_type == "video":
        satrlar.append(f"AI ishlov vaqti: {processing_ms / 1000:.2f} soniya")
    satrlar.extend([
        "",
        "Asosiy fikr:",
        result["key_idea"].strip(),
        "",
        "Misol:",
        result["example"].strip(),
        "",
        "Manbadagi dalillar:",
    ])
    for dalil in result["citations"]:
        satrlar.append(
            f"- {dalil['source_reference']}: «{dalil['evidence'].strip()}»"
        )
    satrlar.extend(["", "Takrorlash savoli:", result["review_question"].strip()])
    o_qilgan = result["extracted_text"].strip()
    if len(o_qilgan) > 4500:
        o_qilgan = o_qilgan[:4500].rstrip() + "\n[O'qilgan matn qisqartirildi.]"
    satrlar.extend(["", "O'qilgan matn:", o_qilgan])
    noaniqlar = result.get("unclear_segments") or []
    satrlar.extend(["", "Noaniq yoki o'qilmagan bo'laklar:"])
    if noaniqlar:
        satrlar.extend(f"- {qism}" for qism in noaniqlar)
    else:
        satrlar.append("Aniqlanmadi.")
    matn = "\n".join(satrlar)
    if len(matn) > KONSPEKT_ENG_KATTA_UZUNLIK:
        raise MediaIngestError("Konspekt Telegram va saqlash manzillari uchun juda uzun bo'ldi.")
    return matn
