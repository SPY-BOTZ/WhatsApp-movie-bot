from dotenv import load_dotenv
import os

# Load environment variables from the .env file, if present
load_dotenv()

# Telegram API credentials obtained from https://my.telegram.org/auth
API_ID = int(os.getenv("API_ID"))  # Your Telegram API ID
API_HASH = os.getenv("API_HASH")  # Your Telegram API Hash

# List of Telegram bot tokens used for file upload/download operations
BOT_TOKENS = os.getenv("BOT_TOKENS", "").strip(", ").split(",")
BOT_TOKENS = [token.strip() for token in BOT_TOKENS if token.strip() != ""]

# Chat ID of the Telegram storage channel where files will be stored
STORAGE_CHANNEL = int(os.getenv("STORAGE_CHANNEL"))  # Your storage channel's chat ID

# Message ID of a file in the storage channel used for storing database backups
DATABASE_BACKUP_MSG_ID = int(
    os.getenv("DATABASE_BACKUP_MSG_ID")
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

def _clean_env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip().strip('"').strip("'").strip()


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
# Example SHORTENER_URL: https://gplinks.com/api  OR  https://your-shortener.com/api?api={api}&url={url}
SHORTENER_URL = _clean_env("SHORTENER_URL", "")
SHORTENER_API = _clean_env("SHORTENER_API", "")
# Which link to shorten in movie posts: "download" (default, direct download after shortener), "stream", or "both"
SHORTEN_LINK_TYPE = _clean_env("SHORTEN_LINK_TYPE", "download").lower()
if SHORTEN_LINK_TYPE not in ("stream", "download", "both"):
    SHORTEN_LINK_TYPE = "download"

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
_raw_post_channels = _clean_env("POST_CHANNEL", "")
POST_CHANNELS = []
for _ch in _raw_post_channels.replace(" ", "").split(","):
    _ch = _ch.strip().strip('"').strip("'")
    if not _ch:
        continue
    if _ch.startswith(("https://t.me/", "http://t.me/", "t.me/")):
        _slug = _ch.split("t.me/", 1)[1].split("/", 1)[0].split("?", 1)[0].strip()
        if _slug and not _slug.startswith("+") and _slug.lower() != "joinchat":
            POST_CHANNELS.append(f"@{_slug.lstrip('@')}")
        continue
    if _ch.lstrip("-").isdigit():
        POST_CHANNELS.append(int(_ch))
    else:
        POST_CHANNELS.append(_ch if _ch.startswith("@") else f"@{_ch}")

# Optional Telegram channel ID (-100...), @username, or t.me/ link for member comments from /comment
# If empty, comments fall back to the first valid POST_CHANNEL, then STORAGE_CHANNEL.
_raw_comment_ch = _clean_env("COMMENT_CHANNEL", "")
COMMENT_CHANNEL = None
if _raw_comment_ch:
    if _raw_comment_ch.startswith(("https://t.me/", "http://t.me/", "t.me/")):
        _c_slug = _raw_comment_ch.split("t.me/", 1)[1].split("/", 1)[0].split("?", 1)[0].strip()
        if _c_slug and not _c_slug.startswith("+") and _c_slug.lower() != "joinchat":
            COMMENT_CHANNEL = f"@{_c_slug.lstrip('@')}"
    elif _raw_comment_ch.lstrip("-").isdigit():
        COMMENT_CHANNEL = int(_raw_comment_ch)
    else:
        COMMENT_CHANNEL = _raw_comment_ch if _raw_comment_ch.startswith("@") else f"@{_raw_comment_ch}"

# Bulk indexing settings (for /index up to 100,000+ files without crashing or freezing)
try:
    INDEX_BATCH_SIZE = max(50, min(200, int(_clean_env("INDEX_BATCH_SIZE", "200"))))
except ValueError:
    INDEX_BATCH_SIZE = 200

try:
    INDEX_SAVE_INTERVAL = max(100, min(10000, int(_clean_env("INDEX_SAVE_INTERVAL", "1000"))))
except ValueError:
    INDEX_SAVE_INTERVAL = 1000
