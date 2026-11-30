
import logging
import time

from app.discovery import init_discovery, run_due_discoveries

POLL_INTERVAL = 60

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)


def run():
    init_discovery()
    logging.info("Acquisition OS discovery worker started.")

    while True:
        run_due_discoveries()
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        logging.info("Discovery worker stopped.")
