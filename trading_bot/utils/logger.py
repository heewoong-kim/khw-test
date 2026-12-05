import sys
from loguru import logger
from config.settings import LOG_DIR, LOG_LEVEL


def setup_logger():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger.remove()
    logger.add(sys.stdout, level=LOG_LEVEL,
               format="<green>{time:HH:mm:ss}</green> | <level>{level:<8}</level> | {message}",
               colorize=True)
    logger.add(LOG_DIR / "bot_{time:YYYY-MM-DD}.log", level=LOG_LEVEL,
               format="{time:YYYY-MM-DD HH:mm:ss} | {level:<8} | {message}",
               rotation="1 day", retention="30 days", encoding="utf-8")
