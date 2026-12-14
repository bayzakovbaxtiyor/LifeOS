"""Mahalliy va ruxsati qayd etilgan kurs materiallari katalogi."""

import hashlib
import json
import os
from pathlib import Path, PurePosixPath

import database


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
COURSE_VAULT_DIR = os.path.join(BASE_DIR, "data", "course_vault")
COURSE_MANIFEST_PATH = os.path.join(COURSE_VAULT_DIR, "manifest.json")
ENG_KATTA_MANIFEST = 2 * 1024 * 1024
ENG_KATTA_FAYL = 2 * 1024 * 1024 * 1024

_TURLAR_VA_KENGAYTMALAR = {
    "pdf": {".pdf"},
    "slayd": {".ppt", ".pptx", ".odp"},
    "video": {".mp4", ".mkv", ".webm"},
    "audio": {".mp3", ".wav", ".m4a", ".ogg"},
    "matn": {".txt", ".md", ".rtf"},
    "hujjat": {".doc", ".docx", ".odt"},
    "rasm": {".jpg", ".jpeg", ".png", ".webp"},
    "boshqa": None,
}
_OLISH_USULLARI = {"owner_provided_file", "course_owner_export", "licensed_download"}


class CourseCatalogError(Exception):
    """Kurs manifesti, mahalliy fayl yoki ruxsat metama'lumoti xatosi."""


def _matn(qiymat, nom, chegara):
    if not isinstance(qiymat, str) or not qiymat.strip():
        raise CourseCatalogError(f"{nom} bo'sh bo'lmasligi kerak.")
    qiymat = qiymat.strip()
    if len(qiymat) > chegara:
        raise CourseCatalogError(f"{nom} {chegara} belgidan oshmasligi kerak.")
    return qiymat


def _papka_ichidagi_yol(root, relative_path, nom):
    if not isinstance(relative_path, str) or not relative_path.strip():
        raise CourseCatalogError(f"{nom} nisbiy fayl yo'li bo'lishi kerak.")
    normalized = relative_path.strip().replace("\\", "/")
    pure = PurePosixPath(normalized)
    if pure.is_absolute() or any(part in {"", ".", ".."} for part in pure.parts):
        raise CourseCatalogError(f"{nom} kurs papkasidan tashqariga chiqmasligi kerak.")
    try:
        absolute = (root / Path(*pure.parts)).resolve(strict=True)
        common = os.path.commonpath((str(root), str(absolute)))
    except (OSError, ValueError) as xato:
        raise CourseCatalogError(f"{nom} mavjud mahalliy faylga olib bormadi.") from xato
    if os.path.normcase(common) != os.path.normcase(str(root)):
        raise CourseCatalogError(f"{nom} kurs papkasidan tashqariga olib chiqdi.")
    if not absolute.is_file():
        raise CourseCatalogError(f"{nom} oddiy mahalliy fayl bo'lishi kerak.")
    info = absolute.stat()
    if info.st_size > ENG_KATTA_FAYL:
        raise CourseCatalogError("Kurs fayli 2 gigabaytdan katta bo'lmasligi kerak.")
    return absolute, pure.as_posix(), info


def _lesson_key(source_code, course_name, module_name, lesson_number):
    raw = "\0".join((
        "lifeos-course-lesson-v1",
        source_code,
        course_name.casefold(),
        module_name.casefold(),
        str(lesson_number),
    ))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def prepare_channel_draft(
    source_code,
    *,
    created_by,
    course_name=None,
    manifest_path=COURSE_MANIFEST_PATH,
    vault_dir=COURSE_VAULT_DIR,
    db_path=database.DB_PATH,
):
    """Manifestdagi mahalliy materiallardan tasdiqlanadigan tartibli mundarija tuzadi."""
    if not isinstance(source_code, str) or not source_code.strip():
        raise CourseCatalogError("SRC kodini kiriting. Misol: /ingest_channel SRC-16")
    source_code = source_code.strip().upper()
    if source_code not in {f"SRC-{number:02d}" for number in range(1, 19)}:
        raise CourseCatalogError("SRC kodi SRC-01 dan SRC-18 gacha bo'lishi kerak.")
    if isinstance(created_by, bool) or not isinstance(created_by, int) or created_by < 1:
        raise CourseCatalogError("Egasining Telegram ID si noto'g'ri.")

    root_path = Path(vault_dir).resolve()
    manifest_file = Path(manifest_path)
    try:
        manifest_file = manifest_file.resolve(strict=True)
        if os.path.normcase(os.path.commonpath((str(root_path), str(manifest_file)))) != os.path.normcase(str(root_path)):
            raise CourseCatalogError("Manifest faqat data/course_vault ichida bo'lishi mumkin.")
        raw = manifest_file.read_bytes()
    except CourseCatalogError:
        raise
    except (OSError, ValueError) as xato:
        raise CourseCatalogError(
            "Kurs manifesti topilmadi. docs/samples/course_materials.example.json namunasidan "
            "data/course_vault/manifest.json tayyorlang."
        ) from xato
    if not 1 <= len(raw) <= ENG_KATTA_MANIFEST:
        raise CourseCatalogError("Kurs manifesti 1 baytdan 2 megabaytgacha bo'lishi kerak.")
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as xato:
        raise CourseCatalogError("Kurs manifesti UTF-8 kodlangan to'g'ri JSON bo'lishi kerak.") from xato
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise CourseCatalogError("Kurs manifestida schema_version: 1 bo'lishi kerak.")
    records = payload.get("materials")
    if not isinstance(records, list) or not 1 <= len(records) <= 500:
        raise CourseCatalogError("Manifestda 1 dan 500 tagacha material bo'lishi kerak.")

    matched = [record for record in records if isinstance(record, dict) and record.get("source_code") == source_code]
    if not matched:
        raise CourseCatalogError(f"Manifestda {source_code} ga bog'langan mahalliy kurs materiali yo'q.")

    normalized = []
    seen_ids = set()
    lesson_shapes = {}
    for record in matched:
        material_id = _matn(record.get("material_id"), "Material ID si", 100)
        if material_id in seen_ids:
            raise CourseCatalogError("Manifestda takroriy material ID si bor.")
        seen_ids.add(material_id)
        course = _matn(record.get("course_name"), "Kurs nomi", 200)
        module = _matn(record.get("module_name"), "Modul nomi", 200)
        title = _matn(record.get("lesson_title"), "Dars nomi", 300)
        number = record.get("lesson_number")
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise CourseCatalogError("Dars tartib raqami musbat butun son bo'lishi kerak.")
        summary = record.get("lesson_summary", "")
        if not isinstance(summary, str) or len(summary) > 4000:
            raise CourseCatalogError("Dars izohi 4000 belgidan oshmasligi kerak.")
        lesson_key = _lesson_key(source_code, course, module, number)
        shape = (course, module, number, title, summary.strip())
        if lesson_key in lesson_shapes and lesson_shapes[lesson_key] != shape:
            raise CourseCatalogError("Bir darsga tegishli materiallarda dars nomi yoki izohi bir xil emas.")
        lesson_shapes[lesson_key] = shape

        material_type = record.get("material_type")
        if material_type not in _TURLAR_VA_KENGAYTMALAR:
            raise CourseCatalogError("Material turi pdf, slayd, video, audio, matn, hujjat, rasm yoki boshqa bo'lishi kerak.")
        file_path, relative_path, stat = _papka_ichidagi_yol(
            root_path, record.get("local_path"), "Mahalliy material yo'li"
        )
        allowed_extensions = _TURLAR_VA_KENGAYTMALAR[material_type]
        if allowed_extensions is not None and file_path.suffix.lower() not in allowed_extensions:
            raise CourseCatalogError(f"Fayl kengaytmasi {material_type} turiga mos kelmaydi.")
        original_source = _matn(record.get("original_source"), "Asl fayl manbasi", 1000)
        permission_status = record.get("permission_status", "unknown")
        if permission_status not in {"unknown", "approved", "denied"}:
            raise CourseCatalogError("Ruxsat holati unknown, approved yoki denied bo'lishi kerak.")
        permission_source = record.get("permission_source")
        acquisition = record.get("acquisition_method")
        if permission_status == "approved":
            permission_source = _matn(permission_source, "Ruxsat dalili manbasi", 1000)
            if acquisition not in _OLISH_USULLARI:
                raise CourseCatalogError("Tasdiqlangan faylning olish usuli qayd etilishi kerak.")
        elif acquisition is not None and acquisition not in _OLISH_USULLARI:
            raise CourseCatalogError("Materialni olish usuli noto'g'ri.")

        normalized.append({
            "material_id": material_id,
            "source_code": source_code,
            "lesson_key": lesson_key,
            "course_name": course,
            "module_name": module,
            "lesson_number": number,
            "lesson_title": title,
            "lesson_summary": summary.strip(),
            "material_type": material_type,
            "local_path": relative_path,
            "original_source": original_source,
            "file_size_bytes": stat.st_size,
            "file_modified_ns": stat.st_mtime_ns,
            "permission_status": permission_status,
            "permission_source": permission_source,
            "acquisition_method": acquisition,
        })

    database.upsert_course_catalog(source_code, normalized, imported_by=created_by, db_path=db_path)
    rows = database.get_course_materials(source_code, db_path=db_path)
    courses = sorted({row["course_name"] for row in rows}, key=str.casefold)
    if course_name is None and len(courses) > 1:
        return {"draft": None, "courses": courses, "excluded_material_count": sum(row["permission_status"] != "approved" for row in rows)}
    if course_name is not None:
        course_key = course_name.strip().casefold()
        selected_course = next((name for name in courses if name.casefold() == course_key), None)
        if selected_course is None:
            raise CourseCatalogError("So'ralgan kurs bu SRC kodi uchun topilmadi.")
    elif courses:
        selected_course = courses[0]
    else:
        raise CourseCatalogError("Manbalar reestrida bu SRC kodi uchun kurs nomi topilmadi.")

    selected = [row for row in rows if row["course_name"] == selected_course]
    excluded_count = sum(row["permission_status"] != "approved" for row in selected)
    grouped = {}
    for row in selected:
        if row["permission_status"] != "approved" or not row["permission_source"] or not row["acquisition_method"]:
            continue
        entry = grouped.setdefault(row["lesson_key"], {
            "lesson_key": row["lesson_key"],
            "course_name": row["course_name"],
            "module_name": row["module_name"],
            "lesson_number": row["lesson_number"],
            "lesson_title": row["lesson_title"],
            "lesson_summary": row["lesson_summary"],
            "materials": [],
        })
        entry["materials"].append({
            "material_id": row["material_id"],
            "material_type": row["material_type"],
            "local_path": row["local_path"],
            "original_source": row["original_source"],
            "permission_source": row["permission_source"],
            "acquisition_method": row["acquisition_method"],
            "file_size_bytes": row["file_size_bytes"],
            "file_modified_ns": row["file_modified_ns"],
        })
    lessons = sorted(grouped.values(), key=lambda item: (item["module_name"].casefold(), item["lesson_number"]))
    if not lessons:
        return {
            "draft": None,
            "course_name": selected_course,
            "courses": courses,
            "excluded_material_count": excluded_count,
        }
    draft = database.create_course_ingest_draft(
        source_code,
        selected_course,
        lessons,
        excluded_material_count=excluded_count,
        created_by=created_by,
        db_path=db_path,
    )
    return {"draft": draft, "courses": courses, "excluded_material_count": excluded_count}


def validate_draft_files(draft_id, *, db_path=database.DB_PATH, vault_dir=COURSE_VAULT_DIR):
    """Tasdiqdan oldin qoralamadagi fayllar joyida va o'zgarmaganini tekshiradi."""
    draft = database.get_course_ingest_draft(draft_id, db_path=db_path)
    if draft is None:
        raise CourseCatalogError("Kurs mundarijasi qoralamasi topilmadi.")
    if draft["status"] == "confirmed":
        return draft
    if draft["status"] != "draft":
        raise CourseCatalogError("Bekor qilingan qoralamani tasdiqlab bo'lmaydi.")
    root = Path(vault_dir).resolve()
    lessons = json.loads(draft["lesson_payload_json"])
    for lesson in lessons:
        for material in lesson.get("materials", []):
            absolute, relative, stat = _papka_ichidagi_yol(root, material["local_path"], "Kurs fayli")
            if (
                relative != material["local_path"]
                or stat.st_size != material["file_size_bytes"]
                or stat.st_mtime_ns != material["file_modified_ns"]
            ):
                raise CourseCatalogError("Qoralama tuzilgandan keyin fayl o'zgargan. Buyruqni qayta yuboring.")
    return draft


def confirm_draft(draft_id, confirmed_by, *, db_path=database.DB_PATH, vault_dir=COURSE_VAULT_DIR):
    """Mahalliy fayllarni qayta tekshirib, tasdiqni ma'lumotlar qatlamiga uzatadi."""
    validate_draft_files(draft_id, db_path=db_path, vault_dir=vault_dir)
    try:
        return database.confirm_course_ingest_draft(
            draft_id, confirmed_by=confirmed_by, db_path=db_path
        )
    except (database.DatabaseError, ValueError) as xato:
        raise CourseCatalogError(str(xato)) from xato
