"""Kunlik zaxira vazifasi uchun yashirin ishga tushirgich."""

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ZAXIRA_PAPKASI = BASE_DIR / "data" / "backups"
JURNAL_YOLI = ZAXIRA_PAPKASI / "backup.log"


def main():
    ZAXIRA_PAPKASI.mkdir(parents=True, exist_ok=True)
    with JURNAL_YOLI.open("a", encoding="utf-8") as jurnal:
        jurnal.write(f"\nBoshlanish vaqti: {datetime.now().isoformat(timespec='seconds')}\n")
        try:
            from backup_database import main as zaxira_yaratish

            with redirect_stdout(jurnal), redirect_stderr(jurnal):
                natija = zaxira_yaratish()
            jurnal.write(f"Yakunlanish kodi: {natija}\n")
            return natija
        except Exception as xato:
            jurnal.write(f"Zaxira ishga tushmadi: xato turi {type(xato).__name__}.\n")
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
