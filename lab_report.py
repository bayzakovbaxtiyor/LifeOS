"""Amaliy mashg'ulotlar uchun Word hisobotlarini yaratish."""

import re
import uuid
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from docx import Document
from docx.shared import Cm, Pt


BASE_DIR = Path(__file__).resolve().parent
EXPORT_DIR = BASE_DIR / "data" / "exports"
TOSHKENT = ZoneInfo("Asia/Tashkent")
TALABA_TOLDIRADI = "Talaba to'ldiradi"
MAYDONLAR = (
    ("goal", "Maqsad"),
    ("work_done", "Bajarilgan ish"),
    ("result", "Natijalar"),
    ("code", "Talaba kiritgan kod"),
    ("conclusion", "Xulosa"),
)


def _kerakli_matn(matn, nomi):
    qiymat = str(matn or "").strip()
    if not qiymat:
        raise ValueError(f"{nomi} bo'sh bo'lmasligi kerak.")
    if len(qiymat) > 20000:
        raise ValueError(f"{nomi} 20000 belgidan oshmasligi kerak.")
    return qiymat


def _hujjatni_shakllantirish(fan, mavzu, maydonlar, rasmlar, shablon_yoli=None):
    if shablon_yoli:
        shablon = Path(shablon_yoli).expanduser()
        if not shablon.is_absolute():
            shablon = BASE_DIR / shablon
        shablon = shablon.resolve()
        if not shablon.is_file():
            raise ValueError("OTM Word shabloni topilmadi.")
        hujjat = Document(str(shablon))
        hujjat.add_page_break()
    else:
        hujjat = Document()
        for section in hujjat.sections:
            section.top_margin = Cm(2.5)
            section.bottom_margin = Cm(2.5)
            section.left_margin = Cm(3)
            section.right_margin = Cm(1.5)

    if not shablon_yoli:
        for style_name in ("Normal", "Title", "Heading 1", "Heading 2"):
            style = hujjat.styles[style_name]
            style.font.name = "Times New Roman"
            style.font.size = Pt(14)
            style.paragraph_format.line_spacing = 1.5

    sarlavha = hujjat.add_paragraph()
    sarlavha.alignment = 1
    run = sarlavha.add_run("AMALIY ISH HISOBOTI")
    run.bold = True
    run.font.name = "Times New Roman"
    run.font.size = Pt(14)
    sarlavha.paragraph_format.line_spacing = 1.5

    titul = hujjat.add_paragraph()
    titul.alignment = 1
    titul.add_run(f"Fan: {fan}\nMavzu: {mavzu}\nTalaba: {TALABA_TOLDIRADI}\n"
                  f"Sana: {datetime.now(TOSHKENT):%Y-%m-%d}")

    for kalit, sarlavha_matni in MAYDONLAR:
        hujjat.add_heading(sarlavha_matni, level=1)
        hujjat.add_paragraph(maydonlar.get(kalit) or TALABA_TOLDIRADI)

    hujjat.add_heading("Rasmlar va dalillar", level=1)
    if rasmlar:
        for raqam, baytlar in enumerate(rasmlar, start=1):
            if not isinstance(baytlar, (bytes, bytearray)) or not baytlar:
                hujjat.add_paragraph(f"{raqam}-rasm: {TALABA_TOLDIRADI}")
                continue
            hujjat.add_picture(BytesIO(baytlar), width=Cm(15))
            hujjat.add_paragraph(f"{raqam}-rasm")
    else:
        hujjat.add_paragraph(TALABA_TOLDIRADI)

    return hujjat


def create_lab_report(
    fan,
    mavzu,
    *,
    goal=None,
    work_done=None,
    result=None,
    code=None,
    conclusion=None,
    images=None,
    template_path=None,
    output_dir=None,
):
    """Yangi, takrorlanmaydigan manzilda .docx hisobot yaratadi."""
    fan = _kerakli_matn(fan, "Fan")
    mavzu = _kerakli_matn(mavzu, "Mavzu")
    maydonlar = {
        "goal": str(goal or "").strip(),
        "work_done": str(work_done or "").strip(),
        "result": str(result or "").strip(),
        "code": str(code or "").strip(),
        "conclusion": str(conclusion or "").strip(),
    }
    if any(len(qiymat) > 20000 for qiymat in maydonlar.values()):
        raise ValueError("Hisobot bo'limlaridan biri 20000 belgidan oshmasligi kerak.")
    hujjat = _hujjatni_shakllantirish(fan, mavzu, maydonlar, list(images or []), template_path)

    katalog = Path(output_dir) if output_dir is not None else EXPORT_DIR
    katalog.mkdir(parents=True, exist_ok=True)
    xavfsiz_mavzu = re.sub(r"[^A-Za-z0-9]+", "_", mavzu).strip("_").lower()[:48]
    xavfsiz_mavzu = xavfsiz_mavzu or "hisobot"
    vaqt = datetime.now(TOSHKENT).strftime("%Y%m%d_%H%M%S")
    while True:
        yoli = katalog / f"amaliy_{xavfsiz_mavzu}_{vaqt}_{uuid.uuid4().hex[:10]}.docx"
        try:
            with yoli.open("xb") as oqim:
                hujjat.save(oqim)
            return yoli
        except FileExistsError:
            continue
        except Exception:
            try:
                yoli.unlink(missing_ok=True)
            except OSError:
                pass
            raise
