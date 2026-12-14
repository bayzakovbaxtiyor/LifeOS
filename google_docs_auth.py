"""Google Docs uchun bir martalik mahalliy OAuth ruxsatini tayyorlaydi."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

MIJOZ_FAYLI = Path(
    os.getenv("GOOGLE_OAUTH_CLIENT_FILE", str(BASE_DIR / "credentials.json"))
)
TOKEN_FAYLI = Path(
    os.getenv("GOOGLE_OAUTH_TOKEN_FILE", str(BASE_DIR / ".secrets" / "google_docs_token.json"))
)
DOCS_RUXSATI = ["https://www.googleapis.com/auth/documents"]


def main():
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        print("Google Docs kutubxonalari yo'q. Avval pip install -r requirements.txt ni bajaring.")
        return 1
    if not MIJOZ_FAYLI.is_file():
        print(
            "Google Cloud loyihasida Docs API ni yoqing, Desktop ilova OAuth mijozini yarating "
            "va yuklangan faylni credentials.json nomi bilan loyiha papkasiga joylang."
        )
        return 1

    try:
        flow = InstalledAppFlow.from_client_secrets_file(str(MIJOZ_FAYLI), DOCS_RUXSATI)
        credentials = flow.run_local_server(port=0, access_type="offline", prompt="consent")
        TOKEN_FAYLI.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_FAYLI.write_text(credentials.to_json(), encoding="utf-8")
    except Exception as xato:
        print(f"Google hisobini ulab bo'lmadi: {type(xato).__name__}. Sozlamalarni tekshiring.")
        return 1

    print("Google Docs ruxsati mahalliy qurilmada saqlandi.")
    print("Token fayli maxfiy va GitHub ga yuborilmaydi.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
