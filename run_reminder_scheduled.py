"""Windows rejalashtirilgan tonggi eslatma vazifasi uchun yashirin ishga tushirgich."""

from datetime import datetime
import logging
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_PAPKASI = BASE_DIR / "data"
JURNAL_YOLI = DATA_PAPKASI / "reminder_scheduler.log"


def main():
    logging.disable(logging.CRITICAL)
    DATA_PAPKASI.mkdir(parents=True, exist_ok=True)
    with JURNAL_YOLI.open("a", encoding="utf-8") as jurnal:
        jurnal.write(f"\nBoshlanish vaqti: {datetime.now().isoformat(timespec='seconds')}\n")
        try:
            from daily_reminder import ReminderConfigurationError, eslatmani_yuborish

            natija = eslatmani_yuborish()
            jurnal.write(f"Natija: {natija}\n")
            return 1 if natija == "yuborilmadi" else 0
        except ReminderConfigurationError as xato:
            jurnal.write(f"Eslatma sozlamasi xato: {xato}\n")
            return 1
        except Exception as xato:
            jurnal.write(f"Eslatma ishga tushmadi: xato_turi={type(xato).__name__}\n")
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
