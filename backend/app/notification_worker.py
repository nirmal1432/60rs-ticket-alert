import logging
import os
import time

from backend.app.notification_dispatcher import (
    dispatch_pending_notifications,
)

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

logger = logging.getLogger("notification_worker")

WORKER_INTERVAL = max(
    1,
    int(os.getenv("NOTIFICATION_WORKER_INTERVAL", "5"))
)

BATCH_SIZE = max(
    1,
    int(os.getenv("NOTIFICATION_BATCH_SIZE", "50"))
)


def main():
    logger.info("Notification worker started")
    logger.info(
        "Interval: %s seconds | Batch size: %s",
        WORKER_INTERVAL,
        BATCH_SIZE,
    )

    while True:
        try:
            result = dispatch_pending_notifications(
                batch_size=BATCH_SIZE
            )

            if result["processed"]:
                logger.info("Dispatch result: %s", result)

        except Exception:
            logger.exception("Notification dispatch cycle failed")

        time.sleep(WORKER_INTERVAL)


if __name__ == "__main__":
    main()
