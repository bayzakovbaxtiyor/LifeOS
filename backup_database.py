"""SQLite bazasini zaxiralash va alohida faylga xavfsiz tiklash."""

import argparse
import os
import sqlite3
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

import database

DATABASE_PATH = Path(database.DB_PATH).resolve()
BACKUP_DIR = BASE_DIR / "data" / "backups"
SAQLASH_KUNLARI = 14


class BackupError(Exception):
    """Zaxiralash yoki tiklashdagi tushunarli xato."""


def _vaqtinchalik_fayl_yaratish(papka, prefiks):
    oqim, yol = tempfile.mkstemp(prefix=prefiks, suffix=".tmp", dir=papka)
    os.close(oqim)
    return Path(yol)


def _butunligini_tekshirish(ulanish):
    natija = ulanish.execute("PRAGMA integrity_check").fetchone()
    if natija is None or natija[0] != "ok":
        raise BackupError("Zaxira faylining yaxlitlik tekshiruvi muvaffaqiyatsiz bo'ldi.")


def _eskirgan_nusxalarni_tozalash(papka, bugun):
    saqlash_chegarasi = bugun - timedelta(days=SAQLASH_KUNLARI - 1)
    ochirilganlar = 0
    for nusxa in papka.glob("lifeos_*.db"):
        sana_matni = nusxa.stem.removeprefix("lifeos_")
        try:
            nusxa_sanasi = date.fromisoformat(sana_matni)
        except ValueError:
            continue
        if nusxa_sanasi.isoformat() == sana_matni and nusxa_sanasi < saqlash_chegarasi:
            nusxa.unlink()
            ochirilganlar += 1
    return ochirilganlar


def create_backup(database_path=DATABASE_PATH, backup_dir=BACKUP_DIR, today=None):
    """Bazani barqaror nusxalaydi va 14 kundan eski nusxalarni tozalaydi."""
    source_path = Path(database_path).resolve()
    target_dir = Path(backup_dir).resolve()
    sana = today or date.today()
    target_dir.mkdir(parents=True, exist_ok=True)

    if not source_path.is_file():
        raise BackupError("Asosiy baza fayli topilmadi. Zaxira yaratilmagan.")

    target_path = target_dir / f"lifeos_{sana.isoformat()}.db"
    vaqtinchalik = _vaqtinchalik_fayl_yaratish(target_dir, ".lifeos_zaxira_")
    try:
        manba = sqlite3.connect(source_path, timeout=10)
        try:
            nusxa = sqlite3.connect(vaqtinchalik, timeout=10)
            try:
                manba.backup(nusxa)
                _butunligini_tekshirish(nusxa)
            finally:
                nusxa.close()
        finally:
            manba.close()
        os.replace(vaqtinchalik, target_path)
        ochirilganlar = _eskirgan_nusxalarni_tozalash(target_dir, sana)
        return {"path": target_path, "removed": ochirilganlar}
    except sqlite3.OperationalError as xato:
        raise BackupError(
            "Baza band yoki o'qib bo'lmayapti. Bir ozdan keyin qayta urinib ko'ring."
        ) from xato
    except sqlite3.Error as xato:
        raise BackupError("SQLite zaxira amali muvaffaqiyatsiz bo'ldi.") from xato
    except OSError as xato:
        raise BackupError(
            "Zaxira faylini yozib bo'lmadi. data papkasidagi disk joyi va ruxsatlarni tekshiring."
        ) from xato
    finally:
        if vaqtinchalik.exists():
            vaqtinchalik.unlink()


def restore_backup(backup_path, destination_path):
    """Zaxirani alohida faylga tiklaydi; asosiy bazani almashtirishni rad etadi."""
    source_path = Path(backup_path).resolve()
    target_path = Path(destination_path).resolve()
    if target_path == DATABASE_PATH:
        raise BackupError(
            "Asosiy bazani bevosita almashtirish taqiqlangan. Avval alohida sinov fayliga tiklang."
        )
    if source_path == target_path:
        raise BackupError("Zaxira va tiklash fayli bir xil bo'lmasligi kerak.")
    if not source_path.is_file():
        raise BackupError("Ko'rsatilgan zaxira fayli topilmadi.")

    target_path.parent.mkdir(parents=True, exist_ok=True)
    vaqtinchalik = _vaqtinchalik_fayl_yaratish(target_path.parent, ".lifeos_tiklash_")
    try:
        manba = sqlite3.connect(source_path, timeout=10)
        try:
            tiklangan = sqlite3.connect(vaqtinchalik, timeout=10)
            try:
                manba.backup(tiklangan)
                _butunligini_tekshirish(tiklangan)
            finally:
                tiklangan.close()
        finally:
            manba.close()
        os.replace(vaqtinchalik, target_path)
        return target_path
    except sqlite3.OperationalError as xato:
        raise BackupError("Zaxira faylini o'qib bo'lmadi yoki u shikastlangan.") from xato
    except sqlite3.Error as xato:
        raise BackupError("SQLite tiklash amali muvaffaqiyatsiz bo'ldi.") from xato
    except OSError as xato:
        raise BackupError("Tiklash faylini yozib bo'lmadi. Fayl manzili va ruxsatlarni tekshiring.") from xato
    finally:
        if vaqtinchalik.exists():
            vaqtinchalik.unlink()


def main():
    parser = argparse.ArgumentParser(
        description="LifeOS SQLite bazasini zaxiralash yoki alohida faylga tiklash."
    )
    parser.add_argument("--restore", help="Tiklanadigan zaxira fayli")
    parser.add_argument("--to", help="Tiklash uchun alohida fayl manzili")
    args = parser.parse_args()

    if bool(args.restore) != bool(args.to):
        print("Tiklash uchun --restore va --to qiymatlarini birga kiriting.")
        return 2

    try:
        if args.restore:
            target_path = restore_backup(args.restore, args.to)
            print(f"Zaxira alohida faylga tiklandi: {target_path}")
        else:
            natija = create_backup()
            print(f"Zaxira yaratildi: {natija['path']}")
            print(f"Saqlash muddati: oxirgi {SAQLASH_KUNLARI} kun.")
            print(f"Eskirgan nusxalar soni: {natija['removed']}")
        return 0
    except BackupError as xato:
        print(f"Zaxira amali bajarilmadi: {xato}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
