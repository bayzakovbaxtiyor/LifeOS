"""Mavjud tasks.json ma'lumotlarini lifeos.db ga xavfsiz ko'chiradi."""

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import database

BASE_DIR = Path(__file__).resolve().parent
JSON_PATH = BASE_DIR / "data" / "tasks.json"
BACKUP_PATH = BASE_DIR / "data" / "backups" / "tasks_pre_migration.json"
DB_PATH = BASE_DIR / "data" / "lifeos.db"
SOURCE_KEY = "data/tasks.json"


class MigratsiyaXatosi(Exception):
    """Migratsiya xavfsizlik tekshiruvidan o'tmagan holat."""


def _utc_vaqt():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _zaxirani_yaratish(asl_bytes):
    BACKUP_PATH.parent.mkdir(parents=True, exist_ok=True)
    if BACKUP_PATH.exists():
        if BACKUP_PATH.read_bytes() != asl_bytes:
            raise MigratsiyaXatosi(
                "Zaxira nusxasi mavjud, ammo u joriy JSON bilan farq qiladi. "
                "Mavjud nusxa saqlandi; uni tekshirmasdan almashtirmang."
            )
        return

    vaqtinchalik = BACKUP_PATH.with_name(BACKUP_PATH.name + ".tmp")
    try:
        with vaqtinchalik.open("wb") as fayl:
            fayl.write(asl_bytes)
            fayl.flush()
            os.fsync(fayl.fileno())
        os.replace(vaqtinchalik, BACKUP_PATH)
    finally:
        if vaqtinchalik.exists():
            vaqtinchalik.unlink()

    if BACKUP_PATH.read_bytes() != asl_bytes:
        raise MigratsiyaXatosi("Zaxira nusxasini tekshirish muvaffaqiyatsiz bo'ldi.")


def _json_vazifalarini_tekshirish(asl_bytes):
    try:
        vazifalar = json.loads(asl_bytes.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as xato:
        raise MigratsiyaXatosi("tasks.json faylini UTF-8 JSON sifatida o'qib bo'lmadi.") from xato

    if not isinstance(vazifalar, list):
        raise MigratsiyaXatosi("tasks.json ichida vazifalar ro'yxati bo'lishi kerak.")

    hozir = _utc_vaqt()
    tayyor_vazifalar = []
    for tartib, vazifa in enumerate(vazifalar, start=1):
        if not isinstance(vazifa, dict):
            raise MigratsiyaXatosi(f"{tartib}-vazifa obyekt ko'rinishida emas.")

        nom = vazifa.get("nom")
        if not isinstance(nom, str) or not nom.strip():
            raise MigratsiyaXatosi(f"{tartib}-vazifaning nomi bo'sh yoki noto'g'ri.")

        soha = vazifa.get("soha", "Umumiy")
        if soha is None:
            soha = "Umumiy"
        if not isinstance(soha, str):
            raise MigratsiyaXatosi(f"{tartib}-vazifaning sohasi matn bo'lishi kerak.")
        soha = soha.strip() or "Umumiy"

        bajarildi = vazifa.get("bajarildi", False)
        if not isinstance(bajarildi, bool):
            raise MigratsiyaXatosi(f"{tartib}-vazifaning bajarildi qiymati rost yoki yolg'on bo'lishi kerak.")

        holat = "done" if bajarildi else "pending"
        tayyor_vazifalar.append(
            {
                "title": nom.strip(),
                "domain": soha,
                "status": holat,
                "priority": 2,
                "deadline": None,
                "created_at": hozir,
                "completed_at": hozir if bajarildi else None,
            }
        )
    return tayyor_vazifalar


def migratsiya_qilish():
    if not JSON_PATH.is_file():
        raise MigratsiyaXatosi("data/tasks.json fayli topilmadi.")

    asl_bytes = JSON_PATH.read_bytes()
    _zaxirani_yaratish(asl_bytes)
    vazifalar = _json_vazifalarini_tekshirish(asl_bytes)
    source_sha256 = hashlib.sha256(asl_bytes).hexdigest()

    natija = database.import_tasks_from_json(
        vazifalar,
        SOURCE_KEY,
        source_sha256,
        db_path=str(DB_PATH),
    )
    if hashlib.sha256(JSON_PATH.read_bytes()).hexdigest() != source_sha256:
        raise MigratsiyaXatosi("JSON fayli tekshiruv paytida o'zgardi; u o'chirilmadi.")
    natija["json_hash"] = source_sha256
    return natija


def main():
    try:
        natija = migratsiya_qilish()
    except MigratsiyaXatosi as xato:
        print(f"Migratsiya to'xtatildi: {xato}")
        print("Asl data/tasks.json fayli saqlanib qoldi.")
        return 1
    except (OSError, database.DatabaseError) as xato:
        print(f"Migratsiya texnik xato sababli to'xtadi: {type(xato).__name__}.")
        print("Asl data/tasks.json fayli saqlanib qoldi.")
        return 1
    except Exception as xato:
        print(f"Migratsiya kutilmagan xato sababli to'xtadi: {type(xato).__name__}.")
        print("Asl data/tasks.json fayli saqlanib qoldi.")
        return 1

    if natija["already_done"]:
        print("Bu JSON fayli avval ko'chirilgan; yangi nusxalar qo'shilmadi.")
    else:
        print("Migratsiya muvaffaqiyatli yakunlandi.")
    print(f"JSON dagi vazifalar: {natija['count']}")
    print(f"Migratsiya qilingan SQLite vazifalari: {natija['count']}")
    print("Nom, soha va bajarilganlik holati: 100% mos.")
    print(f"JSON SHA256: {natija['json_hash']}")
    print(f"Asosiy JSON fayli o'chirilmadi: {JSON_PATH}")
    print(f"Zaxira nusxasi: {BACKUP_PATH}")
    print(f"SQLite bazasi: {DB_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
