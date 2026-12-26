"""Environment variables, logging setup, and OS-level configuration."""

import logging
import os
import socket
import time

import ua_generator
from dotenv import load_dotenv
from ua_generator.options import Options

############################ Switching between DEV and PROD ############################
LOCAL_MACHINE_NAME = "mato"
if LOCAL_MACHINE_NAME in socket.gethostname():
    load_dotenv()
    ENV_DISCORD_TOKEN = os.getenv("DISCORD_TOKEN_DEV")
else:
    ENV_DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")


############################ Logging Configuration ############################
class _WarningCooldownFilter(logging.Filter):
    """Suppress repeated identical WARNING logs within the cooldown window."""

    def __init__(self, cooldown_seconds: float = 3600) -> None:
        super().__init__()
        self._cooldown = cooldown_seconds
        self._last_logged: dict[str, float] = {}

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno != logging.WARNING:
            return True

        key = record.getMessage()
        now = time.monotonic()
        if now - self._last_logged.get(key, -self._cooldown) < self._cooldown:
            return False

        if len(self._last_logged) >= 500:
            self._last_logged.clear()
        self._last_logged[key] = now
        return True


console_handler = logging.StreamHandler()
console_handler.setLevel(logging.DEBUG)
console_handler.addFilter(_WarningCooldownFilter(cooldown_seconds=3600))

formatter = logging.Formatter(
    "%(asctime)s - %(levelname)s - %(message)s", datefmt="%d/%m/%y %H:%M:%S"
)
console_handler.setFormatter(formatter)

logger = logging.getLogger()
logger.setLevel(logging.INFO)

if logger.hasHandlers():
    logger.handlers.clear()

logger.addHandler(console_handler)

logging.getLogger("aiohttp").setLevel(logging.CRITICAL)
logging.getLogger("aiohttp.client").setLevel(logging.CRITICAL)
logging.getLogger("sonolink").setLevel(logging.CRITICAL)
logging.getLogger("discord.client").setLevel(logging.WARNING)
logging.getLogger("discord.gateway").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)

############################ MongoDB Configuration ############################
ENV_API_DB = (
    f"mongodb+srv://{os.getenv('MONGO_KEY')}"
    f"@cluster0.exygx.mongodb.net/?retryWrites=true&w=majority&appName=Cluster0"
)

############################# User Agent Configuration ############################
USER_AGENT: str = ua_generator.generate(
    device="desktop",
    browser=("chrome", "edge", "firefox"),
    options=Options(latest_versions=True),
).text

############################## Joke APIs Configuration ############################
_humor_api_tokens = os.getenv("HUMOR_API_TOKENS", "")
ENV_HUMOR_KEY = [token for token in _humor_api_tokens.split(":") if token]

############################# Wordnik API Configuration ############################
API_WORDNIK = f"https://api.wordnik.com/v4/words.json/wordOfTheDay?api_key={os.getenv('WORDNIK_API_KEY')}"

############################## Lavalink Configuration ############################
LAVALINK_PASSWORD = os.getenv("LAVALINK_PASSWORD") or os.getenv(
    "LAVALINK_SERVER_PASSWORD"
)
