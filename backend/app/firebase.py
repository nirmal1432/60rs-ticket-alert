import os
from pathlib import Path

import firebase_admin
from firebase_admin import credentials


def initialize_firebase():
    try:
        return firebase_admin.get_app()
    except ValueError:
        pass

    project_root = Path(__file__).resolve().parents[2]

    credentials_path = Path(
        os.getenv(
            "FIREBASE_CREDENTIALS_PATH",
            "secrets/firebase-service-account.json"
        )
    )

    if not credentials_path.is_absolute():
        credentials_path = project_root / credentials_path

    if not credentials_path.is_file():
        raise FileNotFoundError(
            f"Firebase credentials not found: {credentials_path}"
        )

    credential = credentials.Certificate(str(credentials_path))
    return firebase_admin.initialize_app(credential)
