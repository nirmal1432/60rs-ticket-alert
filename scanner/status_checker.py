import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

STATUS_MAPPING = {
    "AVAILABLE": "AVAILABLE",
    "FAST FILLING": "FAST_FILLING",
    "FILLING FAST": "FAST_FILLING",
    "FAST_FILLING": "FAST_FILLING",
    "ALMOST FULL": "ALMOST_FULL",
    "ALMOST_FULL": "ALMOST_FULL",
    "SOLD OUT": "SOLD_OUT",
    "SOLD_OUT": "SOLD_OUT",
    "NOT OPENED": "NOT_OPENED",
    "NOT_OPENED": "NOT_OPENED",
    "UNKNOWN": "UNKNOWN",
}

MOCK_STATUS_FILE = Path(__file__).with_name("mock_status.json")


def normalize_status(raw_status):
    if not raw_status:
        return None

    value = " ".join(str(raw_status).upper().strip().split())
    return STATUS_MAPPING.get(value)


def check_show_status(show):
    """Read test status from the local mock provider."""
    try:
        with MOCK_STATUS_FILE.open("r", encoding="utf-8") as file:
            statuses = json.load(file)

        raw_status = statuses.get(str(show["id"]))

        if raw_status is None:
            return None

        status = normalize_status(raw_status)

        if status is None:
            logger.warning("Invalid mock status for show %s", show["id"])
            return None

        return status

    except FileNotFoundError:
        logger.warning("Mock status file not found")
        return None
    except (json.JSONDecodeError, OSError):
        logger.exception("Unable to read mock status file")
        return None
