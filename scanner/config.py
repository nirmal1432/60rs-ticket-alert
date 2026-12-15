import os
from dotenv import load_dotenv

load_dotenv()

SCANNER_INTERVAL = int(os.getenv("SCANNER_INTERVAL", "20"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
