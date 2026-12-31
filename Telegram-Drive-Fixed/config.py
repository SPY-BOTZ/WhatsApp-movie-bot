from dotenv import load_dotenv
import os
import re

# Load environment variables from the .env file, if present
load_dotenv()

# Telegram API credentials obtained from https://my.telegram.org/auth
API_ID = int(os.getenv("API_ID"))  # Your Telegram API ID
API_HASH = os.getenv("API_HASH")  # Your Telegram API Hash

# List of Telegram bot tokens used for file upload/download operations
BOT_TOKENS = os.getenv("BOT_TOKENS", "").strip(", ").split(",")
BOT_TOKENS = [token.strip() for token in BOT_TOKENS if token.strip() != ""]

def _clean_env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip().strip('"').strip("'").strip()


def _parse_channel_list(raw: str) -> list:
    channels = []
    for _ch in (raw or "").replace(" ", "").split(","):
        _ch = _ch.strip().strip('"').strip("'")
        if not _ch:
            continue
        if _ch.startswith(("https://t.me/", "http://t.me/", "t.me/")):
            _slug = _ch.split("t.me/", 1)[1].split("/", 1)[0].split("?", 1)[0].strip()
            if _slug and not _slug.startswith("+") and _slug.lower() != "joinchat":
                parsed = f"@{_slug.lstrip('@')}"
                if parsed not in channels:
                    channels.append(parsed)
            continue
        if _ch.lstrip("-").isdigit():
            parsed = int(_ch)
        else:
            parsed = _ch if _ch.startswith("@") else f"@{_ch}"
        if parsed not in channels:
            channels.append(parsed)
    return channels


# Chat ID(s) of the Telegram storage channel(s) where files will be stored.
# Supports a single ID (-100...) OR multiple comma-separated IDs (e.g. -100111,-100222).
# Optional EXTRA_STORE_CHANNELS / STORAGE_CHANNELS can also be used to add extra store channels.
STORAGE_CHANNELS = _parse_channel_list(_clean_env("STORAGE_CHANNEL", ""))
for _extra_ch in _parse_channel_list(_clean_env("STORAGE_CHANNELS", "") + "," + _clean_env("EXTRA_STORE_CHANNELS", "")):
    if _extra_ch not in STORAGE_CHANNELS:
        STORAGE_CHANNELS.append(_extra_ch)

if not STORAGE_CHANNELS:
    raise ValueError("STORAGE_CHANNEL environment variable is required.")

# Primary storage channel (backward-compatible single value for uploads/backups)
STORAGE_CHANNEL = STORAGE_CHANNELS[0]

# Message ID of a file in the storage channel used for storing database backups
DATABASE_BACKUP_MSG_ID = int(
    _clean_env("DATABASE_BACKUP_MSG_ID", "0") or "0"
)  # Message ID for database backup

# Password used to access the website's admin panel
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin")  # Default to "admin" if not set

# Maximum file size (in bytes) allowed for uploading via Telegram Bot API
MAX_FILE_SIZE = 1.98 * 1024 * 1024 * 1024  # 2 GB in bytes

# Database backup interval in seconds. Backups will be sent to the storage channel at this interval
DATABASE_BACKUP_TIME = int(
    os.getenv("DATABASE_BACKUP_TIME", 60)
)  # Default to 60 seconds

# Time delay in seconds before retrying after a Telegram API floodwait error
SLEEP_THRESHOLD = int(os.getenv("SLEEP_THRESHOLD", 60))  # Default to 60 seconds

# Domain to auto-ping and keep the website active
WEBSITE_URL = _clean_env("WEBSITE_URL", "") or None


# For Using TG Drive's Bot Mode

# Main Bot Token for TG Drive's Bot Mode
MAIN_BOT_TOKEN = _clean_env("MAIN_BOT_TOKEN", "")
if MAIN_BOT_TOKEN == "":
    MAIN_BOT_TOKEN = None

# List of Telegram User IDs who have admin access to the bot mode
_raw_admin_ids = _clean_env("TELEGRAM_ADMIN_IDS", "")
TELEGRAM_ADMIN_IDS = []
for _aid in _raw_admin_ids.replace(" ", "").split(","):
    if _aid.isdigit():
        TELEGRAM_ADMIN_IDS.append(int(_aid))

# IMDb / OMDb API Key for automatic Movie & Series posters, ratings and synopsis
# Get a free key at: https://www.omdbapi.com/apikey.aspx
IMDB_API_KEY = _clean_env("IMDB_API_KEY", _clean_env("OMDB_API_KEY", ""))
ENABLE_IMDB = _clean_env("ENABLE_IMDB", "True").lower() in ("true", "1", "yes")

# URL Shortener Configuration (supports GPlinks, Droplink, Arolinks, ModijiURL, Shareus, etc.)
# Example SHORTENER_URL: https://arolinks.com/api  OR  https://your-shortener.com/api?api={api}&url={url}
SHORTENER_URL = _clean_env("SHORTENER_URL", "")
SHORTENER_API = _clean_env("SHORTENER_API", "")
# Which link to shorten in movie posts: "stream" (default — Play + Download page after shortener), "download", or "both"
SHORTEN_LINK_TYPE = _clean_env("SHORTEN_LINK_TYPE", "stream").lower()
if SHORTEN_LINK_TYPE not in ("stream", "download", "both"):
    SHORTEN_LINK_TYPE = "stream"

# Initial view count for newly uploaded/indexed files (default ~40; real visits increment normally)
try:
    INITIAL_FILE_VIEWS = max(0, min(10000, int(_clean_env("INITIAL_FILE_VIEWS", "40"))))
except ValueError:
    INITIAL_FILE_VIEWS = 40

# Link or tutorial URL shown at the bottom of movie posts ("How to Download")
HOW_TO_DOWNLOAD_URL = _clean_env("HOW_TO_DOWNLOAD_URL", "")

# Seconds to wait after a movie upload to group multiple qualities (480p, 720p, 1080p) into one post
try:
    MOVIE_BATCH_WAIT = max(1, min(30, int(_clean_env("MOVIE_BATCH_WAIT", "5"))))
except ValueError:
    MOVIE_BATCH_WAIT = 5

# Auto-post channel(s) where movie/file posts are sent automatically after upload.
# Supports a single or comma-separated list of channel IDs (-100...), @usernames, or https://t.me/username.
# Bot must be an Admin with "Post Messages" permission in each channel.
POST_CHANNELS = _parse_channel_list(_clean_env("POST_CHANNEL", ""))

# Optional Telegram channel ID (-100...), @username, or t.me/ link for member comments from /comment
# If empty, comments fall back to the first valid POST_CHANNEL, then STORAGE_CHANNEL.
_comment_list = _parse_channel_list(_clean_env("COMMENT_CHANNEL", ""))
COMMENT_CHANNEL = _comment_list[0] if _comment_list else None

# Bulk indexing settings (for /index up to 100,000+ files without crashing or freezing)
try:
    INDEX_BATCH_SIZE = max(50, min(200, int(_clean_env("INDEX_BATCH_SIZE", "200"))))
except ValueError:
    INDEX_BATCH_SIZE = 200

try:
    INDEX_SAVE_INTERVAL = max(100, min(10000, int(_clean_env("INDEX_SAVE_INTERVAL", "1000"))))
except ValueError:
    INDEX_SAVE_INTERVAL = 1000

# Auto-delete timer (seconds) for files sent to members via Telegram Bot Download (/start file_<id>)
# Default: 600 seconds (10 minutes). Set to 0 to disable auto-deletion.
try:
    AUTO_DELETE_SECONDS = max(0, min(86400, int(_clean_env("AUTO_DELETE_SECONDS", "600"))))
except ValueError:
    AUTO_DELETE_SECONDS = 600


def _parse_year_filter(raw: str) -> set:
    """Parses comma/space-separated 4-digit years like '2026' or '2025, 2026'. Empty set = allow all years."""
    years = set()
    clean = str(raw or "").strip()
    if clean.lower() in ("", "all", "off", "none", "clear", "empty"):
        return years
    for tok in re.split(r"[\s,;/]+", clean):
        if len(tok) == 4 and tok.isdigit() and tok.startswith(("19", "20")):
            years.add(tok)
    return years


# Optional year filter for /index, store channel auto-add, and uploads (e.g. "2026" or "2025,2026")
INDEX_YEAR_FILTER = ",".join(sorted(_parse_year_filter(_clean_env("INDEX_YEAR_FILTER", ""))))
ALLOWED_INDEX_YEARS = _parse_year_filter(INDEX_YEAR_FILTER)

# Live runtime setting support (configurable from Telegram bot via /settings, /set, /unset)
SECRET_SETTING_KEYS = ("SHORTENER_API", "IMDB_API_KEY", "ADMIN_PASSWORD")
EDITABLE_SETTING_KEYS = (
    "WEBSITE_URL",
    "SHORTENER_URL",
    "SHORTENER_API",
    "SHORTEN_LINK_TYPE",
    "IMDB_API_KEY",
    "ENABLE_IMDB",
    "HOW_TO_DOWNLOAD_URL",
    "MOVIE_BATCH_WAIT",
    "POST_CHANNEL",
    "COMMENT_CHANNEL",
    "EXTRA_STORE_CHANNELS",
    "INDEX_YEAR_FILTER",
    "AUTO_DELETE_SECONDS",
    "INITIAL_FILE_VIEWS",
    "INDEX_BATCH_SIZE",
    "INDEX_SAVE_INTERVAL",
    "ADMIN_PASSWORD",
    "STREAM_CONCURRENT_FETCHES",
    "STREAM_PREFETCH_QUEUE",
    "STREAM_MAX_CLIENT_FETCHES",
)

_ENV_DEFAULTS = {
    "WEBSITE_URL": WEBSITE_URL,
    "SHORTENER_URL": SHORTENER_URL,
    "SHORTENER_API": SHORTENER_API,
    "SHORTEN_LINK_TYPE": SHORTEN_LINK_TYPE,
    "IMDB_API_KEY": IMDB_API_KEY,
    "ENABLE_IMDB": "True" if ENABLE_IMDB else "False",
    "HOW_TO_DOWNLOAD_URL": HOW_TO_DOWNLOAD_URL,
    "MOVIE_BATCH_WAIT": str(MOVIE_BATCH_WAIT),
    "POST_CHANNEL": _clean_env("POST_CHANNEL", ""),
    "COMMENT_CHANNEL": _clean_env("COMMENT_CHANNEL", ""),
    "EXTRA_STORE_CHANNELS": _clean_env("EXTRA_STORE_CHANNELS", _clean_env("STORAGE_CHANNELS", "")),
    "INDEX_YEAR_FILTER": INDEX_YEAR_FILTER,
    "AUTO_DELETE_SECONDS": str(AUTO_DELETE_SECONDS),
    "INITIAL_FILE_VIEWS": str(INITIAL_FILE_VIEWS),
    "INDEX_BATCH_SIZE": str(INDEX_BATCH_SIZE),
    "INDEX_SAVE_INTERVAL": str(INDEX_SAVE_INTERVAL),
    "ADMIN_PASSWORD": ADMIN_PASSWORD,
    "STREAM_CONCURRENT_FETCHES": _clean_env("STREAM_CONCURRENT_FETCHES", "8"),
    "STREAM_PREFETCH_QUEUE": _clean_env("STREAM_PREFETCH_QUEUE", "16"),
    "STREAM_MAX_CLIENT_FETCHES": _clean_env("STREAM_MAX_CLIENT_FETCHES", "12"),
}


def apply_runtime_setting(key: str, raw_value: str) -> tuple[bool, str]:
    """Validates and applies a runtime config override immediately. Returns (ok, normalized_or_error)."""
    global WEBSITE_URL, SHORTENER_URL, SHORTENER_API, SHORTEN_LINK_TYPE
    global IMDB_API_KEY, ENABLE_IMDB, HOW_TO_DOWNLOAD_URL, MOVIE_BATCH_WAIT
    global POST_CHANNELS, COMMENT_CHANNEL, STORAGE_CHANNELS, AUTO_DELETE_SECONDS
    global INITIAL_FILE_VIEWS, INDEX_BATCH_SIZE, INDEX_SAVE_INTERVAL, ADMIN_PASSWORD
    global INDEX_YEAR_FILTER, ALLOWED_INDEX_YEARS

    k = str(key or "").upper().strip()
    if k not in EDITABLE_SETTING_KEYS:
        return False, f"Unknown setting `{k}`. Run /settings to view valid keys."

    v = str(raw_value if raw_value is not None else "").strip().strip('"').strip("'")
    if v.lower() in ("off", "none", "clear", "empty"):
        v = ""

    if k == "WEBSITE_URL":
        if v and not v.startswith(("http://", "https://")):
            v = f"https://{v}"
        v = v.rstrip("/")
        WEBSITE_URL = v
        return True, v
    if k == "SHORTENER_URL":
        if v and not v.startswith(("http://", "https://")):
            v = f"https://{v}"
        SHORTENER_URL = v
        return True, v
    if k == "SHORTENER_API":
        SHORTENER_API = v
        return True, v
    if k == "SHORTEN_LINK_TYPE":
        lv = v.lower()
        if lv not in ("stream", "download", "both"):
            return False, "Value must be `stream`, `download`, or `both`."
        SHORTEN_LINK_TYPE = lv
        return True, lv
    if k == "IMDB_API_KEY":
        IMDB_API_KEY = v
        return True, v
    if k == "ENABLE_IMDB":
        b = v.lower() in ("true", "1", "yes", "on")
        ENABLE_IMDB = b
        return True, "True" if b else "False"
    if k == "HOW_TO_DOWNLOAD_URL":
        if v and not v.startswith(("http://", "https://")):
            return False, "URL must start with `http://` or `https://` (or use `off`)."
        HOW_TO_DOWNLOAD_URL = v
        return True, v
    if k == "MOVIE_BATCH_WAIT":
        try:
            n = max(1, min(30, int(v)))
        except ValueError:
            return False, "Must be a number between 1 and 30."
        MOVIE_BATCH_WAIT = n
        return True, str(n)
    if k == "POST_CHANNEL":
        POST_CHANNELS = _parse_channel_list(v)
        return True, v
    if k == "COMMENT_CHANNEL":
        cl = _parse_channel_list(v)
        COMMENT_CHANNEL = cl[0] if cl else None
        return True, v
    if k == "EXTRA_STORE_CHANNELS":
        extras = _parse_channel_list(v)
        combined = [STORAGE_CHANNEL]
        for ch in extras:
            if str(ch).lower() not in [str(x).lower() for x in combined]:
                combined.append(ch)
        STORAGE_CHANNELS = combined
        return True, v
    if k == "INDEX_YEAR_FILTER":
        parsed = _parse_year_filter(v)
        if v and not parsed:
            return False, "Enter 4-digit year(s) like `2026` or `2025,2026` (or `off` / `all`)."
        ALLOWED_INDEX_YEARS = parsed
        INDEX_YEAR_FILTER = ",".join(sorted(parsed))
        return True, INDEX_YEAR_FILTER
    if k == "AUTO_DELETE_SECONDS":
        try:
            n = max(0, min(86400, int(v)))
        except ValueError:
            return False, "Must be seconds between 0 and 86400 (600 = 10 min, 0 = off)."
        AUTO_DELETE_SECONDS = n
        return True, str(n)
    if k == "INITIAL_FILE_VIEWS":
        try:
            n = max(0, min(10000, int(v)))
        except ValueError:
            return False, "Must be a number between 0 and 10000."
        INITIAL_FILE_VIEWS = n
        return True, str(n)
    if k == "INDEX_BATCH_SIZE":
        try:
            n = max(50, min(200, int(v)))
        except ValueError:
            return False, "Must be a number between 50 and 200."
        INDEX_BATCH_SIZE = n
        return True, str(n)
    if k == "INDEX_SAVE_INTERVAL":
        try:
            n = max(100, min(10000, int(v)))
        except ValueError:
            return False, "Must be a number between 100 and 10000."
        INDEX_SAVE_INTERVAL = n
        return True, str(n)
    if k == "ADMIN_PASSWORD":
        if not v:
            return False, "ADMIN_PASSWORD cannot be empty."
        ADMIN_PASSWORD = v
        return True, v
    if k in ("STREAM_CONCURRENT_FETCHES", "STREAM_PREFETCH_QUEUE", "STREAM_MAX_CLIENT_FETCHES"):
        bounds = {
            "STREAM_CONCURRENT_FETCHES": (2, 16),
            "STREAM_PREFETCH_QUEUE": (4, 32),
            "STREAM_MAX_CLIENT_FETCHES": (4, 24),
        }
        lo, hi = bounds[k]
        try:
            n = max(lo, min(hi, int(v)))
        except ValueError:
            return False, f"Must be a number between {lo} and {hi}."
        try:
            from utils.streamer import custom_dl
            if k == "STREAM_CONCURRENT_FETCHES":
                custom_dl.CONCURRENT_FETCHES = n
            elif k == "STREAM_PREFETCH_QUEUE":
                custom_dl.PREFETCH_QUEUE_SIZE = n
            else:
                custom_dl.MAX_CLIENT_FETCHES = n
        except Exception:
            pass
        return True, str(n)
    return False, "Unhandled setting."


def reset_runtime_setting(key: str) -> tuple[bool, str]:
    k = str(key or "").upper().strip()
    if k not in _ENV_DEFAULTS:
        return False, f"Unknown setting `{k}`."
    return apply_runtime_setting(k, _ENV_DEFAULTS[k])

