import asyncio
import html
import os
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import quote
from pyrogram import Client, filters
from pyrogram.enums import ParseMode
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.errors import FloodWait, UserIsBlocked, InputUserDeactivated
import config
from utils.logger import Logger
from utils.directoryHandler import ensure_drive_data
from utils.streamer.file_properties import get_name, get_media_from_message

logger = Logger(__name__)

# Resilient imports so bot never crashes on startup if files are added sequentially on GitHub
try:
    from utils.shortener import shorten_url, shorten_url_with_status, is_shortener_configured, get_shortener_host, _is_safe_http_url
except ImportError:
    logger.warning("utils.shortener not found. Using pass-through URL handler.")
    async def shorten_url(long_url: str) -> str:
        return long_url
    async def shorten_url_with_status(long_url: str):
        return long_url, False, "shortener module missing"
    def is_shortener_configured() -> bool:
        return False
    def get_shortener_host() -> str:
        return ""
    def _is_safe_http_url(url: str) -> bool:
        return bool(url and url.startswith(("http://", "https://")))

try:
    from utils.admin_manager import admin_manager
except ImportError:
    logger.warning("utils.admin_manager not found. Using in-memory fallback admin manager.")
    class _FallbackAdminManager:
        def is_admin(self, user_id: int) -> bool:
            if not getattr(config, "TELEGRAM_ADMIN_IDS", None):
                return True
            return user_id in config.TELEGRAM_ADMIN_IDS
        def add_admin(self, user_id: int, added_by: int = 0):
            if not hasattr(config, "TELEGRAM_ADMIN_IDS"):
                config.TELEGRAM_ADMIN_IDS = []
            if user_id not in config.TELEGRAM_ADMIN_IDS:
                config.TELEGRAM_ADMIN_IDS.append(user_id)
            return True, "Added as admin (in-memory mode)"
        def remove_admin(self, user_id: int, removed_by: int = 0):
            if user_id in getattr(config, "TELEGRAM_ADMIN_IDS", []):
                config.TELEGRAM_ADMIN_IDS.remove(user_id)
                return True, "Removed from admins (in-memory mode)"
            return False, "User is not an admin"
        def get_all_admins(self):
            return list(getattr(config, "TELEGRAM_ADMIN_IDS", []))
    admin_manager = _FallbackAdminManager()

try:
    from utils.imdb_helper import (
        get_imdb_info,
        format_imdb_caption,
        clean_movie_title,
        get_batch_match_key,
        extract_media_details,
        matches_year_filter,
        infer_movie_resolution,
        format_movie_batch_caption,
        format_movie_batch_caption_html,
    )
except ImportError:
    logger.warning("utils.imdb_helper not found. Using fallback metadata handler.")
    def clean_movie_title(raw_name: str):
        name = raw_name
        for ext in ('.mp4', '.mkv', '.webm', '.mov', '.avi'):
            if name.lower().endswith(ext):
                name = name[:-len(ext)]
        name = name.replace('.', ' ').replace('_', ' ').replace('-', ' ').strip()
        return name, ""

    def get_batch_match_key(raw_name: str) -> str:
        t, _ = clean_movie_title(raw_name)
        return " ".join((t or raw_name or "untitled").lower().split()[:3])

    async def get_imdb_info(query: str, caption_hint: str = ""):
        return None

    def extract_media_details(file_name: str, imdb_info=None):
        return {"resolution": "HD", "resolution_order": 9999, "source_quality": "HDRip", "audio": "Original", "episode": "", "episode_order": 0}

    def matches_year_filter(file_name: str, caption: str = "", allowed_years=None) -> bool:
        if not allowed_years:
            return True
        hay = f"{file_name or ''} {caption or ''}"
        return any(str(y) in hay for y in allowed_years)

    def infer_movie_resolution(current_res: str, file_size: int = 0, video_height: int = 0) -> tuple[str, int]:
        res = str(current_res or "").strip()
        if res and res.upper() != "HD":
            return res, {"360p": 360, "480p": 480, "720p": 720, "1080p": 1080, "2160p": 2160}.get(res, 999)
        if (video_height or 0) >= 900:
            return "1080p", 1080
        if (video_height or 0) >= 600:
            return "720p", 720
        if (video_height or 0) >= 360:
            return "480p", 480
        if (file_size or 0) > 0:
            mb = file_size / (1024 * 1024)
            if mb >= 1800:
                return "1080p", 1080
            if mb >= 750:
                return "720p", 720
            return "480p", 480
        return "HD", 999

    def format_movie_batch_caption(title, release_date, quality, audio, entries, how_to_download_url="", rating="", imdb_url="", comment_url="", shorten_link_type="stream", include_header=True, include_links=True):
        lines = [f"👷 **Name:** {title}"]
        if imdb_url:
            lines.append(f"🍿 **IMDb Info:** {imdb_url}")
        for item in entries:
            size_str = (item.get("size_str") or "").strip()
            sz = f" ({size_str})" if size_str else ""
            u = item.get("short_stream_url") or item.get("short_download_url") or ""
            lines.append(f"**{item.get('quality_label', 'HD')}{sz} LINK** 🎥 👇\n{u}")
        if how_to_download_url and "yourchannel" not in how_to_download_url.lower():
            lines.append(f"\n❓ **How to Download** 👇\n{how_to_download_url}")
        if comment_url and "your-app.koyeb.app" not in comment_url.lower():
            lines.append(f"\n💬 **Comment / Request:**\n{comment_url}")
        return "\n".join(lines)

    def format_movie_batch_caption_html(title, release_date, quality, audio, entries, how_to_download_url="", rating="", imdb_url="", comment_url="", shorten_link_type="stream", include_header=True, include_links=True):
        lines = [f"👷 <b>Name:</b> <b>{html.escape(str(title))}</b>"]
        if imdb_url:
            lines.append(f"🍿 <b>IMDb Info:</b> {html.escape(str(imdb_url), quote=True)}")
        for item in entries:
            size_str = html.escape(str(item.get("size_str") or "").strip())
            sz = f" ({size_str})" if size_str else ""
            u = html.escape(str(item.get("short_stream_url") or item.get("short_download_url") or ""), quote=True)
            lines.append(f"🍿 <b>{html.escape(str(item.get('quality_label', 'HD')))}{sz}</b> 🎥 👇\n{u}")
        if how_to_download_url and "yourchannel" not in how_to_download_url.lower():
            lines.append(f"\n❓ <b>How to Download</b> 👇\n{html.escape(how_to_download_url, quote=True)}")
        if comment_url and "your-app.koyeb.app" not in comment_url.lower():
            lines.append(f"\n💬 <b>Comment / Request:</b>\n{html.escape(comment_url, quote=True)}")
        return "\n".join(lines)

    def format_imdb_caption(info, dl_url, stream_url=None, folder_url=None, file_size="", file_name=""):
        return f"📄 `{file_name}`\n💾 Size: `{file_size}`\n⚡ Download: {dl_url}"

START_CMD = """🚀 **Welcome to SPYBOTZ / TG Drive Bot Mode**

All commands (A to Z) are listed below:

**A – C:**
• /addadmin `<user_id>` — Add a new bot admin (or reply to user)
• /admins — List all Primary Owners & bot admins
• /broadcast `<text>` (alias: /bcast) — Send/copy message to all bot members
• /current_folder — Show active upload/index folder

**D – H:**
• /deladmin `<user_id>` (alias: /removeadmin) — Remove a bot admin
• /delete `<id / path / name>` — Delete a single file from Drive
• /deleteall `CONFIRM` — Delete ALL files from Drive
• /find `<name>` — Search files and get their Delete ID
• /help — Show this full A-to-Z command list

**I – S:**
• /imdb `<movie name>` — Search IMDb poster, rating & info
• /index `<start_id> <end_id>` — Zero-copy bulk index primary Storage Channel
• /index `all <start_id> <end_id>` — Bulk index ALL Storage Channels
• /index `<@ch or -100id> <start> <end>` — Copy & index another channel
• /index_status — Check live bulk index progress, duplicates & year skips
• /index_stop — Safely stop & save running bulk index
• /postall `[year] [count|all]` — Post indexed Drive movies to `POST_CHANNEL`
• /post_status — Check live channel auto-post progress
• /post_stop — Safely stop running `/postall` queue
• /set `<KEY> <VALUE>` — Change any Koyeb env setting live (saved permanently)
• /set_folder — Choose target folder for new uploads/indexing
• /settings (alias: /config) — View all live bot & Koyeb settings
• /shortener `[url]` — Check shortener status or test shortening a URL
• /start — Welcome screen, full command list & Web Drive link
• /stats (alias: /views) — Total members, files, views, downloads & logs

**U – Y:**
• /unset `<KEY>` (alias: /reset) — Reset a setting back to Koyeb env default
• /year `[2026 | 2025,2026 | off]` — Filter which year(s) get indexed/added

✨ *Auto Features:* Tight `🍿 480p / 720p / 1080p` single-best-per-quality posts, zero duplicate movie posts, Store Channel auto-add, 10-min auto-delete on bot deliveries.
"""

SET_FOLDER_PATH_CACHE = {}  # Cache to store folder paths for callback selection
PENDING_MOVIE_BATCHES = {}  # (user_id, batch_key) -> {"items": [...], "task": Task, ...}
_ACTIVE_UPLOADS = {}  # user_id/chat_id -> count of in-flight copy/index operations
_IN_FLIGHT_FILES = set()  # active unique_id/sig/msg keys to prevent private+channel race duplicates
_IN_FLIGHT_LOCK = asyncio.Lock()
_BATCH_LOCK = asyncio.Lock()
_POST_CHANNEL_LOCK = asyncio.Lock()
_MOVIE_POST_LOCK = asyncio.Lock()
_COPY_SEMAPHORE = asyncio.Semaphore(4)
_DEBOUNCE_SAVE_TASK = None
_AUTO_DELETE_TASKS = set()
_BROADCAST_RUNNING = False
_INDEX_STATE = {
    "running": False,
    "stop_requested": False,
    "source_chat": None,
    "start_id": 0,
    "end_id": 0,
    "total": 0,
    "processed": 0,
    "indexed": 0,
    "skipped_dup": 0,
    "skipped_year": 0,
    "skipped_empty": 0,
    "failed": 0,
    "started_at": 0.0,
    "finished_at": 0.0,
    "same_channel": True,
    "status": "idle",
}
_POSTALL_STATE = {
    "running": False,
    "stop_requested": False,
    "year_filter": "",
    "total": 0,
    "processed": 0,
    "posted": 0,
    "skipped_dup": 0,
    "failed": 0,
    "started_at": 0.0,
    "finished_at": 0.0,
    "status": "idle",
}
DRIVE_DATA = None
BOT_MODE = None

session_cache_path = Path("./cache")
session_cache_path.parent.mkdir(parents=True, exist_ok=True)

main_bot = Client(
    name="main_bot",
    api_id=config.API_ID,
    api_hash=config.API_HASH,
    bot_token=config.MAIN_BOT_TOKEN,
    sleep_threshold=config.SLEEP_THRESHOLD,
    workdir=session_cache_path,
)

def format_bytes(size: int) -> str:
    if not size or size <= 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    unit_index = 0
    size_float = float(size)
    while size_float >= 1024.0 and unit_index < len(units) - 1:
        size_float /= 1024.0
        unit_index += 1
    return f"{size_float:.2f} {units[unit_index]}"

def get_base_url() -> str:
    if config.WEBSITE_URL:
        url = config.WEBSITE_URL.strip().rstrip("/")
        if not (url.startswith("http://") or url.startswith("https://")):
            url = f"https://{url}"
        return url
    return ""

def is_admin(user_id: int) -> bool:
    return admin_manager.is_admin(user_id)


def _tg_caption_len(text: str) -> int:
    """Returns caption length in UTF-16 code units (matching Telegram's 1024-unit caption limit)."""
    return len(str(text or "").encode("utf-16-le")) // 2


def _schedule_auto_delete(messages: list, delay_seconds: int) -> None:
    """Deletes delivered bot file(s) and notice message(s) after delay_seconds in the background."""
    if delay_seconds <= 0:
        return
    valid_msgs = [m for m in (messages or []) if m is not None]
    if not valid_msgs:
        return

    async def _delete_later():
        try:
            await asyncio.sleep(delay_seconds)
            for m in valid_msgs:
                try:
                    await _run_with_floodwait(lambda msg=m: msg.delete())
                except Exception:
                    pass
        except asyncio.CancelledError:
            pass

    task = asyncio.create_task(_delete_later())
    _AUTO_DELETE_TASKS.add(task)
    task.add_done_callback(_AUTO_DELETE_TASKS.discard)

async def safe_reply_text(message: Message, text: str, reply_markup=None, parse_mode=None) -> Message:
    """Safely replies without crashing on Pyrogram link preview parameter differences"""
    kwargs = {"reply_markup": reply_markup}
    if parse_mode is not None:
        kwargs["parse_mode"] = parse_mode
    try:
        from pyrogram.types import LinkPreviewOptions
        return await message.reply_text(
            text,
            link_preview_options=LinkPreviewOptions(is_disabled=True),
            **kwargs,
        )
    except Exception:
        try:
            return await message.reply_text(text, **kwargs)
        except Exception as e:
            logger.error(f"Failed to safe_reply_text: {e}")
            raise

async def safe_edit_text(message: Message, text: str, reply_markup=None, parse_mode=None) -> Message:
    """Safely edits message text without crashing on disable_web_page_preview or link_preview_options"""
    kwargs = {"reply_markup": reply_markup}
    if parse_mode is not None:
        kwargs["parse_mode"] = parse_mode
    try:
        from pyrogram.types import LinkPreviewOptions
        return await message.edit_text(
            text,
            link_preview_options=LinkPreviewOptions(is_disabled=True),
            **kwargs,
        )
    except Exception:
        try:
            return await message.edit_text(text, **kwargs)
        except Exception as e:
            logger.error(f"Failed to safe_edit_text: {e}")
            raise


def _format_eta(seconds: float) -> str:
    if seconds <= 0 or seconds == float("inf"):
        return "calculating..."
    secs = int(seconds)
    if secs < 60:
        return f"{secs}s"
    mins, secs = divmod(secs, 60)
    if mins < 60:
        return f"{mins}m {secs}s"
    hrs, mins = divmod(mins, 60)
    return f"{hrs}h {mins}m"


def _parse_chat_target(raw: str):
    val = (raw or "").strip()
    if val.lstrip("-").isdigit():
        return int(val)
    return val if val.startswith("@") else f"@{val}"


async def _run_with_floodwait(coro_factory, max_retries: int = 5):
    """Executes an async Telegram API call with automatic FloodWait sleep & retry."""
    for attempt in range(max_retries):
        try:
            return await coro_factory()
        except FloodWait as fw:
            wait_s = int(getattr(fw, "value", 5) or 5) + 1
            logger.warning(f"Telegram FloodWait ({wait_s}s) on attempt {attempt + 1}/{max_retries}")
            if attempt == max_retries - 1:
                raise
            await asyncio.sleep(wait_s)
        except Exception as e:
            msg = str(e)
            if "FLOOD_WAIT" in msg.upper() and attempt < max_retries - 1:
                wait_s = int(getattr(e, "value", 10) or 10) + 1
                logger.warning(f"FloodWait fallback ({wait_s}s): {e}")
                await asyncio.sleep(wait_s)
                continue
            raise


async def _copy_with_retry(message: Message, dest_chat_id: int, max_retries: int = 5):
    """Copies a message to STORAGE_CHANNEL safely under bounded concurrency + FloodWait retry."""
    async with _COPY_SEMAPHORE:
        return await _run_with_floodwait(
            lambda: message.copy(dest_chat_id),
            max_retries=max_retries,
        )


def _schedule_debounced_save(delay: float = 3.0):
    """Coalesces bursts of file uploads into a single atomic background disk save."""
    global _DEBOUNCE_SAVE_TASK
    if _DEBOUNCE_SAVE_TASK and not _DEBOUNCE_SAVE_TASK.done():
        return

    async def _do_save():
        try:
            await asyncio.sleep(delay)
            drive = ensure_drive_data()
            await drive.save_async(quiet=True)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Debounced save failed: {e}")

    _DEBOUNCE_SAVE_TASK = asyncio.create_task(_do_save())


def _get_store_channels() -> list:
    chs = list(getattr(config, "STORAGE_CHANNELS", None) or [])
    if not chs and getattr(config, "STORAGE_CHANNEL", None) is not None:
        chs = [config.STORAGE_CHANNEL]
    return chs


def _make_inflight_keys(unique_id=None, name: str = "", size: int = 0, chat_id=None, msg_id=None) -> set:
    keys = set()
    if unique_id:
        keys.add(f"uid:{str(unique_id).strip()}")
    clean_name = (name or "").strip().lower()
    clean_size = int(size or 0)
    if clean_name and clean_size > 0:
        keys.add(f"sig:{clean_name}|{clean_size}")
    if chat_id is not None and msg_id is not None:
        keys.add(f"msg:{chat_id}:{int(msg_id)}")
    return keys


async def _try_claim_inflight(keys: set) -> bool:
    if not keys:
        return True
    async with _IN_FLIGHT_LOCK:
        if any(k in _IN_FLIGHT_FILES for k in keys):
            return False
        _IN_FLIGHT_FILES.update(keys)
        return True


async def _release_inflight(keys: set) -> None:
    if not keys:
        return
    async with _IN_FLIGHT_LOCK:
        _IN_FLIGHT_FILES.difference_update(keys)


def _is_configured_store_channel(chat) -> bool:
    if chat is None:
        return False
    candidates = set()
    if hasattr(chat, "id") or hasattr(chat, "username"):
        cid = getattr(chat, "id", None)
        if cid is not None:
            candidates.add(str(cid).strip().lower())
        uname = getattr(chat, "username", None)
        if uname:
            u_clean = str(uname).strip().lower().lstrip("@")
            candidates.add(u_clean)
            candidates.add(f"@{u_clean}")
    else:
        raw = str(chat).strip().lower()
        if raw:
            candidates.add(raw)
            candidates.add(raw.lstrip("@"))
            candidates.add(f"@{raw.lstrip('@')}")
    for ch in _get_store_channels():
        ch_s = str(ch).strip().lower()
        if ch_s in candidates or ch_s.lstrip("@") in candidates:
            return True
    return False


async def _send_text_to_chat(chat_id, text: str, reply_markup=None, parse_mode=None):
    kwargs = {"chat_id": chat_id, "text": text, "reply_markup": reply_markup}
    if parse_mode is not None:
        kwargs["parse_mode"] = parse_mode
    try:
        from pyrogram.types import LinkPreviewOptions
        return await _run_with_floodwait(
            lambda: main_bot.send_message(
                link_preview_options=LinkPreviewOptions(is_disabled=True),
                **kwargs,
            )
        )
    except Exception:
        return await _run_with_floodwait(
            lambda: main_bot.send_message(**kwargs)
        )


async def _post_to_channels(
    poster: str = None,
    full_caption: str = "",
    header_caption: str = "",
    links_text: str = "",
    reply_markup=None,
    parse_mode=None,
) -> tuple[int, list]:
    """
    Auto-posts movie/file updates to all configured POST_CHANNELS.
    Serialized via lock with polite pacing and FloodWait retry so bulk uploads never fail.
    Returns (posted_count, failed_channels).
    """
    channels = list(getattr(config, "POST_CHANNELS", []) or [])
    if not channels:
        return 0, []

    posted = 0
    failed = []
    async with _POST_CHANNEL_LOCK:
        for ch in channels:
            if str(ch) == "-1001234567890":
                failed.append(f"{ch} (replace placeholder POST_CHANNEL with your real channel ID)")
                continue
            try:
                # Warm peer cache safely if needed
                try:
                    await main_bot.get_chat(ch)
                except Exception:
                    pass

                sent = False
                if poster:
                    try:
                        photo_kwargs = {"reply_markup": reply_markup}
                        header_kwargs = {}
                        if parse_mode is not None:
                            photo_kwargs["parse_mode"] = parse_mode
                            header_kwargs["parse_mode"] = parse_mode
                        if _tg_caption_len(full_caption) <= 1024:
                            await _run_with_floodwait(
                                lambda c=ch: main_bot.send_photo(
                                    chat_id=c,
                                    photo=poster,
                                    caption=full_caption,
                                    **photo_kwargs,
                                )
                            )
                        else:
                            await _run_with_floodwait(
                                lambda c=ch: main_bot.send_photo(
                                    chat_id=c,
                                    photo=poster,
                                    caption=(header_caption or full_caption)[:1024],
                                    **header_kwargs,
                                )
                            )
                            await _send_text_to_chat(ch, links_text or full_caption, reply_markup=reply_markup, parse_mode=parse_mode)
                        sent = True
                    except Exception as photo_err:
                        logger.warning(f"Auto-post photo failed for {ch}, falling back to text: {photo_err}")

                if not sent:
                    await _send_text_to_chat(ch, full_caption, reply_markup=reply_markup, parse_mode=parse_mode)
                posted += 1
                await asyncio.sleep(1.5)
            except Exception as e:
                err_name = type(e).__name__
                logger.error(f"Auto-post failed for channel {ch}: {err_name}: {e}")
                failed.append(f"{ch} ({err_name})")

    return posted, failed


@main_bot.on_message(filters.private, group=-1)
async def track_bot_member(client: Client, message: Message):
    """Records every private user who interacts with the bot so /stats and /broadcast work for all members."""
    try:
        user = getattr(message, "from_user", None)
        if user and not getattr(user, "is_bot", False) and getattr(user, "id", 0):
            drive = ensure_drive_data()
            if drive.register_user(user.id):
                _schedule_debounced_save(delay=5.0)
    except Exception:
        pass
    message.continue_propagation()

@main_bot.on_message(filters.command(["start", "help"]) & filters.private)
async def start_handler(client: Client, message: Message):
    user_id = message.from_user.id if message.from_user else 0
    cmd_args = getattr(message, "command", None) or []

    # Deep-link from VideoPlayer.html "Telegram Bot Download" button: /start file_<id>
    if len(cmd_args) >= 2 and str(cmd_args[1]).startswith("file_"):
        import re as _re
        req_id = str(cmd_args[1])[5:].strip()
        if not _re.fullmatch(r"[A-Za-z0-9_-]{1,64}", req_id):
            await safe_reply_text(message, "❌ Invalid file link.")
            return
        drive = ensure_drive_data()
        target_file = drive.find_file_by_id(req_id)
        if not target_file:
            await safe_reply_text(message, "❌ File not found or may have been removed.")
            return
        file_chat_id = getattr(target_file, "chat_id", None) or config.STORAGE_CHANNEL
        file_msg_id = getattr(target_file, "file_id", None)
        if not file_msg_id:
            await safe_reply_text(message, "❌ File is unavailable.")
            return
        try:
            sent_file = await _run_with_floodwait(
                lambda: client.copy_message(
                    chat_id=message.chat.id,
                    from_chat_id=file_chat_id,
                    message_id=file_msg_id,
                )
            )
            auto_del_sec = int(getattr(config, "AUTO_DELETE_SECONDS", 600) or 0)
            if auto_del_sec > 0:
                mins_text = f"{auto_del_sec // 60} minute(s)" if auto_del_sec >= 60 and auto_del_sec % 60 == 0 else f"{auto_del_sec} second(s)"
                notice_text = (
                    f"⚠️ <b>Important Notice</b>\n\n"
                    f"⏳ Ye file <b>{mins_text}</b> baad automatically delete ho jayegi.\n"
                    f"📩 Kripya is file ko apne <b>Saved Messages</b> ya kisi personal chat me <b>Forward</b> kar lein!"
                )
                notice_msg = None
                try:
                    notice_msg = await safe_reply_text(sent_file, notice_text, parse_mode=ParseMode.HTML)
                except Exception:
                    try:
                        notice_msg = await _send_text_to_chat(message.chat.id, notice_text, parse_mode=ParseMode.HTML)
                    except Exception:
                        pass
                _schedule_auto_delete([sent_file, notice_msg], auto_del_sec)
            try:
                target_file.record_access(client_ip=f"tg:{user_id}", user_agent="TelegramBot", is_download=True)
                drive.isUpdated = True
                _schedule_debounced_save(delay=5.0)
            except Exception:
                pass
        except Exception as send_err:
            logger.error(f"Bot deep-link delivery failed for {req_id}: {send_err}")
            await safe_reply_text(message, "❌ Could not send file right now. Please try again in a moment.")
        return

    if not is_admin(user_id):
        unauth_text = (
            f"👋 **Hello {message.from_user.first_name if message.from_user else 'User'}!**\n\n"
            f"Your Telegram User ID is: `{user_id}`\n\n"
            "⚠️ **Access Restricted:**\n"
            f"To enable file uploads and manage this bot, please add your ID `{user_id}` to the `TELEGRAM_ADMIN_IDS` environment variable in Koyeb/hosting settings."
        )
        await safe_reply_text(message, unauth_text)
        return

    base_url = get_base_url()
    buttons = []
    if base_url:
        buttons.append([InlineKeyboardButton("🌐 Open Web Drive", url=f"{base_url}/")])
    buttons.append([InlineKeyboardButton("📊 View Analytics", callback_data="btn_stats")])

    reply_markup = InlineKeyboardMarkup(buttons) if buttons else None
    await safe_reply_text(message, START_CMD, reply_markup=reply_markup)

@main_bot.on_message(filters.command("set_folder") & filters.private)
async def set_folder_handler(client: Client, message: Message):
    global SET_FOLDER_PATH_CACHE, DRIVE_DATA
    user_id = message.from_user.id if message.from_user else 0
    if not is_admin(user_id):
        await safe_reply_text(message, f"❌ Access denied. Your User ID is `{user_id}`.")
        return

    while True:
        try:
            folder_name = await message.ask(
                "📁 Send the name of the folder where you want to upload files:\n\nSend /cancel to cancel.",
                timeout=60,
                filters=filters.text,
            )
        except asyncio.TimeoutError:
            await safe_reply_text(message, "⏱ Request timed out. Use /set_folder to try again.")
            return

        if folder_name.text.lower() == "/cancel":
            await safe_reply_text(message, "❌ Action cancelled.")
            return

        folder_name_clean = folder_name.text.strip()
        drive = ensure_drive_data()
        search_result = drive.search_file_folder(folder_name_clean)
        
        # Filter folders from search result
        folders = {item.id: item for item in search_result.values() if getattr(item, "type", "") == "folder"}

        if len(folders) == 0:
            await safe_reply_text(
                message,
                f"⚠️ No folder found with name: **{folder_name_clean}**\nPlease try another name or send /cancel."
            )
        else:
            break

    buttons = []
    folder_cache = {}
    folder_cache_id = len(SET_FOLDER_PATH_CACHE) + 1
    for folder in folders.values():
        path = folder.path.strip("/")
        folder_path = "/" + ("/" + path + "/" + folder.id).strip("/")
        folder_cache[folder.id] = (folder_path, folder.name)
        buttons.append(
            [
                InlineKeyboardButton(
                    f"📁 {folder.name}",
                    callback_data=f"set_folder_{folder_cache_id}_{folder.id}",
                )
            ]
        )

    SET_FOLDER_PATH_CACHE[folder_cache_id] = folder_cache
    await safe_reply_text(
        message,
        "📂 **Select destination folder:**",
        reply_markup=InlineKeyboardMarkup(buttons),
    )

@main_bot.on_callback_query(filters.regex(r"set_folder_"))
async def set_folder_callback(client: Client, callback_query):
    global SET_FOLDER_PATH_CACHE, BOT_MODE
    user_id = callback_query.from_user.id if callback_query.from_user else 0
    if not is_admin(user_id):
        await callback_query.answer("❌ Access denied", show_alert=True)
        return

    try:
        parts = callback_query.data.split("_")[2:]
        folder_cache_id, folder_id = parts[0], parts[1]
        folder_path_cache = SET_FOLDER_PATH_CACHE.get(int(folder_cache_id))
        
        if folder_path_cache is None:
            await callback_query.answer("⚠️ Session expired. Please send /set_folder again.", show_alert=True)
            await callback_query.message.delete()
            return

        folder_path, name = folder_path_cache.get(folder_id)
        del SET_FOLDER_PATH_CACHE[int(folder_cache_id)]
        BOT_MODE.set_folder(folder_path, name)
        
        await callback_query.answer(f"✅ Folder set to: {name}")
        await callback_query.message.edit(
            f"✅ **Upload folder set to:** `{name}`\n\nAll forwarded/sent files will now be saved in this directory."
        )
    except Exception as e:
        logger.error(f"Error in set_folder_callback: {e}")

@main_bot.on_callback_query(filters.regex(r"^btn_stats$"))
async def stats_callback(client: Client, callback_query):
    drive = ensure_drive_data()
    analytics = drive.get_analytics_summary()
    total_members = analytics.get("total_members", 0)
    total_views = analytics.get("total_views", 0)
    total_downloads = analytics.get("total_downloads", 0)
    total_files = analytics.get("total_files", 0)
    text = (
        f"📊 TG Drive Stats Summary\n\n"
        f"👥 Bot Members: {total_members}\n"
        f"📂 Total Files: {total_files}\n"
        f"👁 Total Views / Streams: {total_views}\n"
        f"📥 Total Downloads: {total_downloads}"
    )
    await callback_query.answer(text, show_alert=True)

@main_bot.on_message(filters.command("current_folder") & filters.private)
async def current_folder_handler(client: Client, message: Message):
    global BOT_MODE
    user_id = message.from_user.id if message.from_user else 0
    if not is_admin(user_id):
        await safe_reply_text(message, f"❌ Access denied. Your User ID is `{user_id}`.")
        return

    folder_name = getattr(BOT_MODE, "current_folder_name", "/ (root directory)")
    folder_path = getattr(BOT_MODE, "current_folder", "/")
    await safe_reply_text(
        message,
        f"📁 **Current Upload Folder:** `{folder_name}`\n"
        f"📍 **Internal Path:** `{folder_path}`"
    )

@main_bot.on_message(filters.command(["stats", "views"]) & filters.private)
async def stats_handler(client: Client, message: Message):
    user_id = message.from_user.id if message.from_user else 0
    if not is_admin(user_id):
        await safe_reply_text(message, f"❌ Access denied. Your User ID is `{user_id}`.")
        return

    drive = ensure_drive_data()
    analytics = drive.get_analytics_summary()
    total_members = analytics.get("total_members", 0)
    total_files = analytics.get("total_files", 0)
    total_views = analytics.get("total_views", 0)
    total_downloads = analytics.get("total_downloads", 0)
    top_files = analytics.get("top_files", [])
    recent_activity = analytics.get("recent_activity", [])
    store_channels = _get_store_channels()

    text = (
        f"📊 **TG Drive Analytics & Member Stats**\n\n"
        f"👥 **Total Bot Members:** `{total_members:,}`\n"
        f"🗄 **Store Channel(s):** `{len(store_channels)}`\n"
        f"📁 **Total Files in Drive:** `{total_files:,}`\n"
        f"👁 **Total Views / Streams:** `{total_views:,}`\n"
        f"📥 **Total Downloads:** `{total_downloads:,}`\n\n"
    )

    if top_files:
        text += "🏆 **Most Viewed & Downloaded Files:**\n"
        for idx, f in enumerate(top_files[:7], 1):
            text += f"{idx}. **{f['name']}**\n   👁 `{f['views']} views` | 📥 `{f['downloads']} downloads`\n"
    else:
        text += "No files indexed yet.\n"

    if recent_activity:
        text += "\n🕒 **Recent Member Access Activity:**\n"
        for act in recent_activity[:4]:
            t_type = "🎬 Stream" if act.get("type") == "stream" else "📥 Download"
            text += f"• `{act.get('time', '')}` - {t_type} on `{act.get('file_name', '')[:25]}` (IP: `{act.get('ip', 'N/A')}`)\n"

    base_url = get_base_url()
    buttons = []
    if base_url:
        buttons.append([InlineKeyboardButton("🌐 Open Web Drive Analytics", url=f"{base_url}/")])

    reply_markup = InlineKeyboardMarkup(buttons) if buttons else None
    await safe_reply_text(message, text, reply_markup=reply_markup)


@main_bot.on_message(filters.command(["broadcast", "bcast"]) & filters.private)
async def broadcast_handler(client: Client, message: Message):
    global _BROADCAST_RUNNING
    caller_id = message.from_user.id if message.from_user else 0
    if not is_admin(caller_id):
        await safe_reply_text(message, "❌ Access denied. Only admins can broadcast.")
        return

    if _BROADCAST_RUNNING:
        await safe_reply_text(message, "⚠️ A broadcast is already running. Please wait for it to finish.")
        return

    reply_msg = message.reply_to_message
    parts = (message.text or "").split(maxsplit=1)
    broadcast_text = parts[1].strip() if len(parts) > 1 else ""

    if not reply_msg and not broadcast_text:
        drive = ensure_drive_data()
        total_members = len(drive.get_bot_users())
        await safe_reply_text(
            message,
            "📢 **Broadcast Usage (All Members):**\n\n"
            "• **Send Text Broadcast:**\n"
            "  `/broadcast <your message here>`\n\n"
            "• **Send Media / Poster / Video / Forwarded Post:**\n"
            "  Reply to any message with `/broadcast`\n\n"
            f"👥 **Saved Bot Members:** `{total_members:,}`"
        )
        return

    drive = ensure_drive_data()
    users = drive.get_bot_users()
    if not users:
        await safe_reply_text(message, "ℹ️ No bot members saved yet. Members are recorded automatically when they message the bot.")
        return

    _BROADCAST_RUNNING = True
    status_msg = await safe_reply_text(message, f"📢 Starting broadcast to `{len(users):,}` member(s)...")

    sent = 0
    blocked = 0
    failed = 0
    last_edit = time.time()

    try:
        for idx, uid in enumerate(users, 1):
            try:
                if reply_msg:
                    await _run_with_floodwait(lambda target=uid: reply_msg.copy(target), max_retries=4)
                else:
                    await _send_text_to_chat(uid, broadcast_text)
                sent += 1
            except (UserIsBlocked, InputUserDeactivated):
                blocked += 1
                drive.remove_user(uid)
            except Exception as err:
                err_low = str(err).lower()
                if "blocked" in err_low or "deactivated" in err_low or "user_is_blocked" in err_low:
                    blocked += 1
                    drive.remove_user(uid)
                else:
                    failed += 1
                    logger.warning(f"Broadcast failed for {uid}: {type(err).__name__}: {err}")

            now = time.time()
            if (now - last_edit) >= 5.0:
                last_edit = now
                try:
                    await safe_edit_text(
                        status_msg,
                        f"📢 **Broadcasting...**\n"
                        f"• Progress: `{idx:,} / {len(users):,}`\n"
                        f"• ✅ Sent: `{sent:,}`\n"
                        f"• 🚫 Blocked/Removed: `{blocked:,}`\n"
                        f"• ❌ Failed: `{failed:,}`"
                    )
                except Exception:
                    pass
            await asyncio.sleep(0.05)

        if blocked > 0:
            await drive.save_async(quiet=True)

        await safe_edit_text(
            status_msg,
            f"✅ **Broadcast Completed!**\n"
            f"━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• 👥 Total Targeted: `{len(users):,}`\n"
            f"• ✅ Delivered: `{sent:,}`\n"
            f"• 🚫 Blocked/Removed: `{blocked:,}`\n"
            f"• ❌ Failed: `{failed:,}`"
        )
    finally:
        _BROADCAST_RUNNING = False

# Admin Management Commands
@main_bot.on_message(filters.command(["addadmin", "add_admin"]) & filters.private)
async def add_admin_handler(client: Client, message: Message):
    caller_id = message.from_user.id if message.from_user else 0
    if not is_admin(caller_id):
        await safe_reply_text(message, "❌ Access denied. Only admins can add other admins.")
        return

    target_id = None
    if message.reply_to_message and message.reply_to_message.from_user:
        target_id = message.reply_to_message.from_user.id
    else:
        parts = message.text.split()
        if len(parts) > 1 and parts[1].strip().lstrip("-").isdigit():
            target_id = int(parts[1].strip())

    if not target_id:
        await safe_reply_text(
            message,
            "ℹ️ **How to Add an Admin:**\n\n"
            "• Option 1: Send `/addadmin <Telegram_User_ID>`\n"
            "  *Example:* `/addadmin 1234567890`\n\n"
            "• Option 2: Forward/Reply to any user's message with `/addadmin`"
        )
        return

    success, msg = admin_manager.add_admin(target_id, added_by=caller_id)
    await safe_reply_text(message, msg)

@main_bot.on_message(filters.command(["deladmin", "removeadmin", "remove_admin", "del_admin"]) & filters.private)
async def remove_admin_handler(client: Client, message: Message):
    caller_id = message.from_user.id if message.from_user else 0
    if not is_admin(caller_id):
        await safe_reply_text(message, "❌ Access denied. Only admins can remove admins.")
        return

    target_id = None
    if message.reply_to_message and message.reply_to_message.from_user:
        target_id = message.reply_to_message.from_user.id
    else:
        parts = message.text.split()
        if len(parts) > 1 and parts[1].strip().lstrip("-").isdigit():
            target_id = int(parts[1].strip())

    if not target_id:
        await safe_reply_text(
            message,
            "ℹ️ **How to Remove an Admin:**\n\n"
            "• Option 1: Send `/deladmin <Telegram_User_ID>`\n"
            "  *Example:* `/deladmin 1234567890`\n\n"
            "• Option 2: Reply to the admin's message with `/deladmin`"
        )
        return

    success, msg = admin_manager.remove_admin(target_id)
    await safe_reply_text(message, msg)

@main_bot.on_message(filters.command(["admins", "adminlist"]) & filters.private)
async def list_admins_handler(client: Client, message: Message):
    caller_id = message.from_user.id if message.from_user else 0
    if not is_admin(caller_id):
        await safe_reply_text(message, "❌ Access denied. Only admins can view the admin list.")
        return

    summary = admin_manager.get_all_admins_summary()
    owners = summary.get("primary_owners", [])
    dynamic = summary.get("dynamic_admins", [])

    text = "🛡 **TG Drive Bot Admins**\n━━━━━━━━━━━━━━━━━━━━━━\n\n"
    text += "👑 **Primary Owner(s) (Environment):**\n"
    if owners:
        for oid in owners:
            text += f"• `{oid}` (Super Admin)\n"
    else:
        text += "• *(None in TELEGRAM_ADMIN_IDS)*\n"

    text += "\n👥 **Additional Admins (Added via Bot):**\n"
    if dynamic:
        for idx, adm in enumerate(dynamic, 1):
            uid = adm.get("user_id")
            by = adm.get("added_by", "Owner")
            at = adm.get("added_at", "")
            text += f"{idx}. `{uid}` (Added by `{by}` on `{at}`)\n"
    else:
        text += "• *No additional admins added yet. Use /addadmin <id> to add.*\n"

    text += f"\n📊 **Total Active Admins:** `{summary.get('total_count', 0)}`\n"
    text += "\n💡 *Use /addadmin <id> to add or /deladmin <id> to remove.*"
    await safe_reply_text(message, text)

# Manual IMDb search command
@main_bot.on_message(filters.command("imdb") & filters.private)
async def imdb_search_handler(client: Client, message: Message):
    caller_id = message.from_user.id if message.from_user else 0
    if not is_admin(caller_id):
        await safe_reply_text(message, "❌ Access denied.")
        return

    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await safe_reply_text(message, "ℹ️ **Usage:** `/imdb <Movie or Series Name>`\n*Example:* `/imdb Inception 2010`")
        return

    query = parts[1].strip()
    status_msg = await safe_reply_text(message, f"🔍 Searching IMDb for `{query}`...")

    imdb_info = await get_imdb_info(query)
    if not imdb_info:
        await safe_edit_text(status_msg, f"❌ No IMDb results found for `{query}`.")
        return

    caption = (
        f"🎬 **{imdb_info.get('title')} ({imdb_info.get('year')})**\n"
        f"━━━━━━━━━━━━━━━━━━━━━━\n"
        f"⭐ **IMDb Rating:** `{imdb_info.get('rating', 'N/A')}/10`\n"
        f"🎭 **Genre:** `{imdb_info.get('genre', 'N/A')}`\n"
        f"⏳ **Runtime:** `{imdb_info.get('runtime', 'N/A')}`\n"
        f"🗣 **Language:** `{imdb_info.get('language', 'N/A')}`\n"
        f"🎬 **Director:** `{imdb_info.get('director', 'N/A')}`\n"
        f"🌟 **Cast:** `{imdb_info.get('actors', 'N/A')}`\n\n"
        f"📖 **Plot:** _{imdb_info.get('plot', 'N/A')}_\n"
    )

    buttons = []
    if imdb_info.get("imdb_url"):
        buttons.append([InlineKeyboardButton("🍿 View on IMDb", url=imdb_info["imdb_url"])])
    markup = InlineKeyboardMarkup(buttons) if buttons else None

    if imdb_info.get("poster"):
        try:
            await message.reply_photo(photo=imdb_info["poster"], caption=caption, reply_markup=markup)
            await status_msg.delete()
            return
        except Exception as e:
            logger.warning(f"Could not send IMDb photo: {e}")

    await safe_edit_text(status_msg, caption, reply_markup=markup)

# URL Shortener status & test command
@main_bot.on_message(filters.command("shortener") & filters.private)
async def shortener_handler(client: Client, message: Message):
    caller_id = message.from_user.id if message.from_user else 0
    if not is_admin(caller_id):
        await safe_reply_text(message, "❌ Access denied.")
        return

    parts = message.text.split(maxsplit=1)
    if len(parts) > 1 and parts[1].strip().startswith(("http://", "https://")):
        test_url = parts[1].strip()
        if not is_shortener_configured():
            await safe_reply_text(
                message,
                "⚠️ Shortener is not configured yet.\nSet `SHORTENER_URL` and `SHORTENER_API` in your environment variables."
            )
            return
        msg = await safe_reply_text(message, "⏳ Testing URL shortener...")
        short, ok, reason = await shorten_url_with_status(test_url)
        status_line = "✅ Success" if ok else f"❌ Failed ({reason})"
        await safe_edit_text(
            msg,
            f"🔗 **Shortener Test Result**\n\n"
            f"• **Status:** {status_line}\n"
            f"• **Provider:** `{get_shortener_host() or 'Unknown'}`\n"
            f"• **Result URL:** `{short}`"
        )
        return

    configured = is_shortener_configured()
    host = get_shortener_host()
    how_to = getattr(config, "HOW_TO_DOWNLOAD_URL", "").strip()
    link_type = getattr(config, "SHORTEN_LINK_TYPE", "stream")
    wait_sec = getattr(config, "MOVIE_BATCH_WAIT", 5)
    base_url = get_base_url()
    post_channels = getattr(config, "POST_CHANNELS", []) or []
    post_ch_text = ", ".join(str(c) for c in post_channels) if post_channels else "Not set (set POST_CHANNEL)"
    store_channels = _get_store_channels()
    store_ch_text = ", ".join(str(c) for c in store_channels)
    comment_ch = getattr(config, "COMMENT_CHANNEL", None)
    comment_ch_text = str(comment_ch) if comment_ch else "Auto (POST_CHANNEL / STORAGE_CHANNEL)"
    comment_url_text = f"{base_url}/comment" if base_url else "Set WEBSITE_URL"
    idx_batch = getattr(config, "INDEX_BATCH_SIZE", 200)
    idx_save = getattr(config, "INDEX_SAVE_INTERVAL", 1000)
    init_views = getattr(config, "INITIAL_FILE_VIEWS", 40)
    member_count = len(ensure_drive_data().get_bot_users())

    warnings = []
    if base_url and "your-app.koyeb.app" in base_url.lower():
        warnings.append("⚠️ `WEBSITE_URL` is still placeholder `your-app.koyeb.app` — set your real Koyeb URL!")
    if how_to and "yourchannel" in how_to.lower():
        warnings.append("⚠️ `HOW_TO_DOWNLOAD_URL` is still placeholder `yourchannel` — replace or remove it!")
    if any(str(c) == "-1001234567890" for c in post_channels):
        warnings.append("⚠️ `POST_CHANNEL` is still placeholder `-1001234567890` — set your real channel ID!")
    if link_type == "download":
        warnings.append("⚠️ `SHORTEN_LINK_TYPE=download` is active on Koyeb — links will direct-download! Set `SHORTEN_LINK_TYPE=stream` (or delete it) and redeploy so shortener opens the Play + Download page.")

    text = (
        "🔗 **Shortener, Store Channels & Bot Settings**\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"• **Website URL:** `{base_url or 'Not set'}`\n"
        f"• **Comment Box URL:** `{comment_url_text}`\n"
        f"• **Comment Channel:** `{comment_ch_text}`\n"
        f"• **Store Channel(s):** `{store_ch_text}`\n"
        f"• **Saved Bot Members:** `{member_count:,}`\n"
        f"• **Initial File Views:** `~{init_views}` (`INITIAL_FILE_VIEWS`)\n"
        f"• **Shortener Status:** {'✅ Configured' if configured else '⚠️ Not configured / placeholder'}\n"
        f"• **Provider Host:** `{host or 'Not set (set SHORTENER_URL)'}`\n"
        f"• **API Key:** `{'Set' if getattr(config, 'SHORTENER_API', '') else 'Not set (set SHORTENER_API)'}`\n"
        f"• **Link Mode:** `{link_type}` (`stream` = Play + Download page after shortener)\n"
        f"• **How to Download URL:** `{how_to or 'Not set'}`\n"
        f"• **Multi-Quality Group Wait:** `{wait_sec}s` (`MOVIE_BATCH_WAIT`)\n"
        f"• **Auto-Post Channel(s):** `{post_ch_text}`\n"
        f"• **Store Auto-Add & Anti-Duplicate:** `✅ Active (Zero-Copy + No Duplicate Posts)`\n"
        f"• **Bulk Index Batch / Save:** `{idx_batch}` msgs / every `{idx_save}` files\n"
    )
    if warnings:
        text += "\n" + "\n".join(warnings) + "\n"
    text += "\n💡 Send `/shortener https://example.com` to test your shortener!"
    await safe_reply_text(message, text)


def _download_poster_bytes_sync(url: str, max_bytes: int = 10 * 1024 * 1024) -> tuple[bytes, str]:
    """Safely downloads an image poster from a public http/https URL (max 10 MB)."""
    if not url or not _is_safe_http_url(url):
        return b"", ""
    current = url.strip()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    for _ in range(4):
        if not _is_safe_http_url(current):
            return b"", ""
        req = urllib.request.Request(current, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                if not (200 <= resp.status < 300):
                    return b"", ""
                ctype = (resp.headers.get("Content-Type") or "").lower()
                data = resp.read(max_bytes + 1)
                if not data or len(data) > max_bytes:
                    return b"", ""
                # Verify real image content (header or magic bytes)
                is_img = (
                    ctype.startswith("image/")
                    or data[:3] == b"\xff\xd8\xff"  # JPEG
                    or data[:8] == b"\x89PNG\r\n\x1a\n"  # PNG
                    or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")  # WEBP
                )
                if not is_img:
                    return b"", ""
                ext = ".png" if data[:8] == b"\x89PNG\r\n\x1a\n" else (".webp" if data[:4] == b"RIFF" else ".jpg")
                return data, ext
        except urllib.error.HTTPError as he:
            if he.code in (301, 302, 303, 307, 308):
                loc = he.headers.get("Location")
                if loc:
                    from urllib.parse import urljoin
                    current = urljoin(current, loc)
                    continue
            return b"", ""
        except Exception:
            return b"", ""
    return b"", ""


async def _resolve_batch_poster(imdb_poster_url: str, source_messages: list) -> tuple[str, str]:
    """
    3-tier reliable poster resolver:
    1. Downloads IMDb/OMDb poster URL locally so Telegram never rejects/times out on Amazon CDN hotlinks.
    2. Falls back to the video/document's own built-in Telegram thumbnail (e.g. cover art shown in Telegram).
    3. Falls back to the remote IMDb URL string if local download failed.
    Returns (poster_arg_for_telegram, temp_file_path_to_cleanup).
    """
    # Tier 1: Download IMDb/OMDb poster to local temp file
    if imdb_poster_url and _is_safe_http_url(imdb_poster_url):
        try:
            img_bytes, ext = await asyncio.to_thread(_download_poster_bytes_sync, imdb_poster_url)
            if img_bytes:
                with tempfile.NamedTemporaryFile(delete=False, suffix=ext, prefix="tg_poster_") as tmp:
                    tmp.write(img_bytes)
                    return tmp.name, tmp.name
        except Exception as dl_err:
            logger.warning(f"Poster download failed ({dl_err}); checking Telegram thumbnail fallback.")

    # Tier 2: Built-in Telegram video/document thumbnail (largest size)
    for src_msg in (source_messages or []):
        try:
            media = get_media_from_message(src_msg)
            thumbs = getattr(media, "thumbs", None) if media else None
            if thumbs:
                best_thumb = max(
                    thumbs,
                    key=lambda t: (getattr(t, "width", 0) or 0) * (getattr(t, "height", 0) or 0),
                )
                thumb_fid = getattr(best_thumb, "file_id", None)
                if thumb_fid:
                    with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg", prefix="tg_thumb_") as tmp:
                        tmp_path = tmp.name
                    dl_res = await _run_with_floodwait(
                        lambda fid=thumb_fid, p=tmp_path: main_bot.download_media(fid, file_name=p),
                        max_retries=2,
                    )
                    if dl_res and os.path.exists(dl_res) and os.path.getsize(dl_res) > 512:
                        return dl_res, dl_res
                    if os.path.exists(tmp_path):
                        os.unlink(tmp_path)
        except Exception as thumb_err:
            logger.debug(f"Could not extract Telegram thumbnail: {thumb_err}")

    # Tier 3: Remote URL fallback
    if imdb_poster_url and _is_safe_http_url(imdb_poster_url):
        return imdb_poster_url, ""
    return "", ""


def _get_forward_chat_id(message: Message):
    fwd = getattr(message, "forward_from_chat", None)
    if fwd and getattr(fwd, "id", None):
        return fwd.id
    origin = getattr(message, "forward_origin", None)
    chat = getattr(origin, "chat", None) if origin else None
    if chat and getattr(chat, "id", None):
        return chat.id
    return None


async def _flush_movie_batch(batch_key: tuple):
    """Waits for debounce window + any in-flight copies, then publishes ONE combined poster post with all qualities/episodes."""
    user_id = batch_key[0]
    async with _BATCH_LOCK:
        batch = PENDING_MOVIE_BATCHES.get(batch_key)
    if not batch:
        return

    wait_sec = getattr(config, "MOVIE_BATCH_WAIT", 5)
    try:
        await asyncio.sleep(wait_sec)
        # Wait politely for any sibling files from the same user still copying to STORAGE_CHANNEL
        extra_waits = 0
        while _ACTIVE_UPLOADS.get(user_id, 0) > 0 and extra_waits < 45:
            await asyncio.sleep(1.0)
            extra_waits += 1
        # Give a brief 1.5s grace window after the last copy completes to catch any late batch merge
        if extra_waits > 0:
            await asyncio.sleep(1.5)
    except asyncio.CancelledError:
        return

    async with _BATCH_LOCK:
        batch = PENDING_MOVIE_BATCHES.pop(batch_key, None)
    if not batch or not batch.get("items"):
        return

    anchor_msg: Message = batch["anchor_message"]
    status_msg: Message = batch.get("status_message")
    is_channel_source: bool = bool(batch.get("is_channel_source", False))
    notify_admin_id = batch.get("notify_admin_id")
    drive = ensure_drive_data()

    # Filter out any items that were already posted (persists across restarts)
    raw_items: list = batch["items"]
    items = [
        it for it in raw_items
        if not drive.is_file_posted(
            msg_id=it.get("msg_id"),
            chat_id=it.get("chat_id"),
            unique_id=it.get("unique_id"),
            name=it.get("file_name"),
            size=it.get("file_size"),
        )
    ]
    if not items:
        if status_msg is not None:
            try:
                await safe_edit_text(status_msg, "⏭️ Already posted — skipped duplicate post.")
            except Exception:
                pass
        return

    source_messages: list = batch.get("source_messages") or [anchor_msg]
    base_url = get_base_url()
    how_to_url = getattr(config, "HOW_TO_DOWNLOAD_URL", "").strip()
    shorten_type = getattr(config, "SHORTEN_LINK_TYPE", "stream")
    temp_poster_path = ""

    try:
        if status_msg is not None:
            await safe_edit_text(
                status_msg,
                f"⏳ Preparing movie poster & shortening {len(items)} link(s)..."
            )

        # Fetch IMDb info once using the first file's name (+ caption fallback hint)
        imdb_info = None
        if getattr(config, "ENABLE_IMDB", True):
            try:
                caption_hint = getattr(anchor_msg, "caption", "") or ""
                imdb_info = await get_imdb_info(items[0]["file_name"], caption_hint=caption_hint)
            except Exception as e:
                logger.warning(f"Error fetching IMDb info for batch: {e}")

        # Parse resolution, episode, quality, audio for each uploaded file
        for item in items:
            details = extract_media_details(item["file_name"], imdb_info)
            res_label, res_order = infer_movie_resolution(
                details["resolution"],
                item.get("file_size", 0),
                item.get("video_height", 0),
            )
            item["resolution"] = res_label
            item["resolution_order"] = res_order
            item["source_quality"] = details["source_quality"]
            item["audio"] = details["audio"]
            item["episode"] = details.get("episode", "")
            item["episode_order"] = details.get("episode_order", 0)

        # For movie batches (no episode numbers), keep ONLY ONE best file each for 480p, 720p, 1080p
        is_episode_batch = any(it.get("episode") for it in items)
        if not is_episode_batch:
            allowed_order = ("480p", "720p", "1080p")
            best_by_res = {}
            for it in items:
                res = str(it.get("resolution") or "").lower().strip()
                if res in allowed_order:
                    prev = best_by_res.get(res)
                    if prev is None or (it.get("file_size") or 0) > (prev.get("file_size") or 0):
                        best_by_res[res] = it
            if best_by_res:
                items = [best_by_res[r] for r in allowed_order if r in best_by_res]
            else:
                # Fallback if none matched 480p/720p/1080p (e.g. single 2160p or untagged HD file)
                items = [max(items, key=lambda x: x.get("file_size", 0))]

        # Sort episodes in order (E12, E13, E14) and movie qualities lowest -> highest (480p, 720p, 1080p)
        items.sort(key=lambda x: (x.get("episode_order", 0), x.get("resolution_order", 9999), x.get("file_size", 0)))

        # Build clean labels (movies: "480p", "720p", "1080p" — NO #1/#2 duplicates)
        if not is_episode_batch:
            for item in items:
                item["quality_label"] = item["resolution"] or "HD"
        else:
            label_counts = {}
            for item in items:
                ep = item.get("episode") or ""
                res = item["resolution"]
                if ep and res != "HD":
                    base_lbl = f"{ep} • {res}"
                elif ep:
                    base_lbl = ep
                else:
                    base_lbl = res
                item["_base_label"] = base_lbl
                label_counts[base_lbl] = label_counts.get(base_lbl, 0) + 1

            seen_counts = {}
            for item in items:
                bl = item["_base_label"]
                if label_counts[bl] > 1:
                    seen_counts[bl] = seen_counts.get(bl, 0) + 1
                    item["quality_label"] = f"{bl} #{seen_counts[bl]}"
                else:
                    item["quality_label"] = bl

        # Concurrently shorten URLs for all items (bounded to avoid shortener rate limits)
        shortener_sem = asyncio.Semaphore(4)
        shorten_errors = []

        async def _shorten_item(it: dict):
            if not base_url:
                it["short_stream_url"] = ""
                it["short_download_url"] = ""
                return
            async with shortener_sem:
                if shorten_type == "both":
                    (s_url, s_ok, s_err), (d_url, d_ok, d_err) = await asyncio.gather(
                        shorten_url_with_status(it["stream_url"]),
                        shorten_url_with_status(it["download_url"]),
                    )
                    it["short_stream_url"] = s_url
                    it["short_download_url"] = d_url
                    if not d_ok and d_err not in shorten_errors:
                        shorten_errors.append(d_err)
                    if not s_ok and s_err not in shorten_errors:
                        shorten_errors.append(s_err)
                elif shorten_type == "stream":
                    s_url, s_ok, s_err = await shorten_url_with_status(it["stream_url"])
                    it["short_stream_url"] = s_url
                    it["short_download_url"] = it["download_url"]
                    if not s_ok and s_err not in shorten_errors:
                        shorten_errors.append(s_err)
                else:
                    d_url, d_ok, d_err = await shorten_url_with_status(it["download_url"])
                    it["short_download_url"] = d_url
                    it["short_stream_url"] = it["stream_url"]
                    if not d_ok and d_err not in shorten_errors:
                        shorten_errors.append(d_err)

        await asyncio.gather(*[_shorten_item(it) for it in items])

        # Build movie display title, release date, quality, audio & IMDb info URL
        clean_title, parsed_year = clean_movie_title(items[0]["file_name"])
        imdb_url = ""
        if imdb_info:
            display_title = imdb_info.get("title") or clean_title
            year_val = imdb_info.get("year") or parsed_year or ""
            if year_val and year_val != "N/A" and str(year_val) not in display_title:
                display_title = f"{display_title} ({year_val})"
            released = imdb_info.get("released")
            release_date = released if released and released != "N/A" else (year_val if year_val and year_val != "N/A" else "")
            rating = imdb_info.get("rating", "")
            imdb_url = imdb_info.get("imdb_url") or ""
        else:
            display_title = f"{clean_title} ({parsed_year})" if parsed_year else (clean_title or items[0]["file_name"])
            release_date = parsed_year or ""
            rating = ""

        # Compute stable movie-level duplicate key (IMDb ID preferred, else title|year)
        movie_key = ""
        if not is_episode_batch:
            raw_imdb_id = (imdb_info.get("imdb_id") or "").strip().lower() if imdb_info else ""
            if raw_imdb_id:
                movie_key = f"imdb:{raw_imdb_id}"
            elif clean_title:
                yk = (imdb_info.get("year") if imdb_info else "") or parsed_year or ""
                if str(yk).upper() == "N/A":
                    yk = ""
                movie_key = f"title:{clean_title.lower().strip()}|{str(yk).strip()}"

        # Aggregate unique source quality & audio values across all uploaded files
        qualities = []
        audios = []
        for it in items:
            if it["source_quality"] and it["source_quality"] not in qualities:
                qualities.append(it["source_quality"])
            if it["audio"] and it["audio"] not in audios:
                audios.append(it["audio"])

        quality_text = " / ".join(qualities) if qualities else "HDRip"
        audio_text = " / ".join(audios) if audios else "Original"

        # If WEBSITE_URL isn't configured, notify admin clearly
        if not base_url:
            lines = [
                f"✅ **{len(items)} File(s) Uploaded Successfully!**",
                f"🎬 **Movie:** `{display_title}`",
                "",
                "⚠️ Set `WEBSITE_URL` in your Koyeb environment variables (your real app URL, NOT `your-app.koyeb.app`) to generate shortened direct download links!",
            ]
            for it in items:
                lines.append(f"• **{it['quality_label']} ({it['size_str']})** — `{it['file_path']}`")
            await safe_edit_text(status_msg, "\n".join(lines))
            return

        # Clean post with NO inline buttons — IMDb Info & Comment URL are inside the caption text itself
        comment_url = f"{base_url}/comment" if base_url else ""

        full_caption = format_movie_batch_caption_html(
            title=display_title,
            release_date=release_date,
            quality=quality_text,
            audio=audio_text,
            entries=items,
            how_to_download_url=how_to_url,
            rating=rating,
            imdb_url=imdb_url,
            comment_url=comment_url,
            shorten_link_type=shorten_type,
            include_header=True,
            include_links=True,
        )
        header_caption = format_movie_batch_caption_html(
            title=display_title,
            release_date=release_date,
            quality=quality_text,
            audio=audio_text,
            entries=items,
            how_to_download_url=how_to_url,
            rating=rating,
            imdb_url=imdb_url,
            comment_url=comment_url,
            shorten_link_type=shorten_type,
            include_header=True,
            include_links=False,
        )
        links_text = format_movie_batch_caption_html(
            title=display_title,
            release_date=release_date,
            quality=quality_text,
            audio=audio_text,
            entries=items,
            how_to_download_url=how_to_url,
            rating=rating,
            imdb_url=imdb_url,
            comment_url=comment_url,
            shorten_link_type=shorten_type,
            include_header=False,
            include_links=True,
        )

        # Resolve reliable poster: 1) downloaded IMDb poster, 2) Telegram video thumbnail, 3) remote URL
        imdb_poster_url = imdb_info.get("poster") if imdb_info else ""
        poster, temp_poster_path = await _resolve_batch_poster(imdb_poster_url, source_messages)

        sent_photo = False
        sent_to_bot = False
        posted_count, failed_channels = 0, []
        async with _MOVIE_POST_LOCK:
            if not is_episode_batch and movie_key and drive.is_movie_key_posted(movie_key):
                logger.info(f"Skipped duplicate movie post for movie_key={movie_key}")
                if status_msg is not None:
                    try:
                        await safe_edit_text(status_msg, "⏭️ Movie already posted — skipped duplicate.")
                    except Exception:
                        pass
                return

            if not is_channel_source:
                if poster:
                    try:
                        if _tg_caption_len(full_caption) <= 1024:
                            await _run_with_floodwait(
                                lambda: anchor_msg.reply_photo(
                                    photo=poster,
                                    caption=full_caption,
                                    parse_mode=ParseMode.HTML,
                                )
                            )
                        else:
                            await _run_with_floodwait(
                                lambda: anchor_msg.reply_photo(
                                    photo=poster,
                                    caption=header_caption[:1024],
                                    parse_mode=ParseMode.HTML,
                                )
                            )
                            await safe_reply_text(anchor_msg, links_text, parse_mode=ParseMode.HTML)
                        sent_photo = True
                        sent_to_bot = True
                    except Exception as e:
                        logger.warning(f"Could not reply with movie poster photo: {e}")

                if not sent_photo and status_msg is not None:
                    await safe_edit_text(status_msg, full_caption, parse_mode=ParseMode.HTML)
                    sent_to_bot = True
            elif notify_admin_id:
                # Store channel auto-add: never clutter STORAGE_CHANNEL; send a copy privately to primary admin
                try:
                    if poster:
                        if _tg_caption_len(full_caption) <= 1024:
                            await _run_with_floodwait(
                                lambda: main_bot.send_photo(
                                    chat_id=notify_admin_id,
                                    photo=poster,
                                    caption=full_caption,
                                    parse_mode=ParseMode.HTML,
                                )
                            )
                        else:
                            await _run_with_floodwait(
                                lambda: main_bot.send_photo(
                                    chat_id=notify_admin_id,
                                    photo=poster,
                                    caption=header_caption[:1024],
                                    parse_mode=ParseMode.HTML,
                                )
                            )
                            await _send_text_to_chat(notify_admin_id, links_text, parse_mode=ParseMode.HTML)
                        sent_photo = True
                    else:
                        await _send_text_to_chat(notify_admin_id, full_caption, parse_mode=ParseMode.HTML)
                    sent_to_bot = True
                except Exception as notify_err:
                    logger.warning(f"Could not send store-channel post copy to admin {notify_admin_id}: {notify_err}")

            # Auto-post to configured Telegram channel(s) using the SAME reliable poster & ALL qualities together
            posted_count, failed_channels = await _post_to_channels(
                poster=poster or None,
                full_caption=full_caption,
                header_caption=header_caption,
                links_text=links_text,
                reply_markup=None,
                parse_mode=ParseMode.HTML,
            )

            # Persist posted fingerprints & movie-level key so the same movie never posts twice
            if sent_to_bot or posted_count > 0:
                if not is_episode_batch and movie_key:
                    drive.mark_movie_key_posted(movie_key)
                for it in raw_items:
                    drive.mark_file_posted(
                        msg_id=it.get("msg_id"),
                        chat_id=it.get("chat_id"),
                        unique_id=it.get("unique_id"),
                        name=it.get("file_name"),
                        size=it.get("file_size"),
                    )
                _schedule_debounced_save(delay=2.0)

        # Build concise admin-only diagnostics (never added to the channel post)
        diag_notes = []
        if is_channel_source:
            diag_notes.append(f"📥 Auto-added **{len(items)}** new file(s) from Store Channel (zero-copy).")
        if "your-app.koyeb.app" in base_url.lower():
            diag_notes.append("⚠️ `WEBSITE_URL` is still placeholder `your-app.koyeb.app` — set your real Koyeb URL.")
        if shorten_errors:
            diag_notes.append(f"⚠️ Shortener fallback used ({shorten_errors[0]}). Test with `/shortener https://example.com`.")
        if not getattr(config, "POST_CHANNELS", None):
            diag_notes.append("ℹ️ Auto-post skipped: `POST_CHANNEL` is not set in Koyeb env.")
        elif posted_count > 0 or failed_channels:
            ch_note = f"📢 Auto-posted **{len(items)} link(s)** to **{posted_count}** channel(s)."
            if failed_channels:
                ch_note += f"\n❌ Failed: `{'; '.join(failed_channels)}` (make bot Admin with Post Messages permission)."
            diag_notes.append(ch_note)

        if diag_notes:
            diag_text = "\n".join(diag_notes)
            if is_channel_source:
                if notify_admin_id:
                    try:
                        await _send_text_to_chat(notify_admin_id, diag_text)
                    except Exception:
                        pass
            elif sent_photo and status_msg is not None:
                try:
                    await safe_edit_text(status_msg, diag_text)
                except Exception:
                    pass
            elif anchor_msg is not None:
                try:
                    await safe_reply_text(anchor_msg, diag_text)
                except Exception:
                    pass
        elif sent_photo and status_msg is not None:
            try:
                await status_msg.delete()
            except Exception:
                pass

    except Exception as e:
        logger.error(f"Error flushing movie batch: {e}")
        if status_msg is not None:
            try:
                await safe_edit_text(status_msg, f"❌ **Post Generation Failed:** `{str(e)}`")
            except Exception:
                pass
    finally:
        if temp_poster_path and os.path.exists(temp_poster_path):
            try:
                os.unlink(temp_poster_path)
            except OSError:
                pass


# Bulk Channel Indexing Commands (supports 100,000+ files error-free)
@main_bot.on_message(filters.command("index_status") & filters.private)
async def index_status_handler(client: Client, message: Message):
    caller_id = message.from_user.id if message.from_user else 0
    if not is_admin(caller_id):
        await safe_reply_text(message, "❌ Access denied.")
        return

    drive = ensure_drive_data()
    total_in_drive = drive.get_file_count()
    st = _INDEX_STATE
    elapsed = (time.time() - st["started_at"]) if st["running"] and st["started_at"] else (st["finished_at"] - st["started_at"] if st["finished_at"] and st["started_at"] else 0)
    speed = (st["processed"] / elapsed) if elapsed > 0 else 0.0
    remaining = max(0, st["total"] - st["processed"])
    eta = _format_eta(remaining / speed) if st["running"] and speed > 0 else "N/A"
    pct = (st["processed"] / st["total"] * 100) if st["total"] > 0 else 0.0

    year_lbl = getattr(config, "INDEX_YEAR_FILTER", "") or "All years"
    text = (
        "📦 **Bulk Index Status**\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"• **State:** `{st['status']}`\n"
        f"• **Source Chat:** `{st['source_chat'] or 'None'}` ({'Direct Zero-Copy' if st['same_channel'] else 'Copy + Index'})\n"
        f"• **Year Filter:** `{year_lbl}`\n"
        f"• **Range:** `{st['start_id']} → {st['end_id']}`\n"
        f"• **Progress:** `{st['processed']:,} / {st['total']:,}` (`{pct:.1f}%`)\n"
        f"• **Newly Indexed:** `{st['indexed']:,}`\n"
        f"• **Skipped (Duplicate):** `{st['skipped_dup']:,}`\n"
        f"• **Skipped (Year Filter):** `{st.get('skipped_year', 0):,}`\n"
        f"• **Skipped (Empty/Non-Media):** `{st['skipped_empty']:,}`\n"
        f"• **Failed:** `{st['failed']:,}`\n"
        f"• **Speed:** `{speed:.1f} msg/s` | **ETA:** `{eta}`\n\n"
        f"🗄 **Total Files in Drive:** `{total_in_drive:,}`"
    )
    await safe_reply_text(message, text)


@main_bot.on_message(filters.command("index_stop") & filters.private)
async def index_stop_handler(client: Client, message: Message):
    caller_id = message.from_user.id if message.from_user else 0
    if not is_admin(caller_id):
        await safe_reply_text(message, "❌ Access denied.")
        return

    if not _INDEX_STATE["running"]:
        await safe_reply_text(message, "ℹ️ No bulk indexing job is currently running.")
        return

    _INDEX_STATE["stop_requested"] = True
    await safe_reply_text(message, "🛑 Stop requested! Current batch will finish and all indexed files will be saved safely.")


async def _run_bulk_index(
    client: Client,
    status_msg: Message,
    source_chats: list,
    start_id: int,
    end_id: int,
    target_folder: str,
    target_folder_name: str,
):
    drive = ensure_drive_data()
    batch_size = getattr(config, "INDEX_BATCH_SIZE", 200)
    save_interval = getattr(config, "INDEX_SAVE_INTERVAL", 1000)
    per_chat_total = end_id - start_id + 1
    total = per_chat_total * len(source_chats)
    first_chat = source_chats[0]
    first_same = _is_configured_store_channel(first_chat)

    _INDEX_STATE.update({
        "running": True,
        "stop_requested": False,
        "source_chat": first_chat if len(source_chats) == 1 else f"{len(source_chats)} store channels",
        "start_id": start_id,
        "end_id": end_id,
        "total": total,
        "processed": 0,
        "indexed": 0,
        "skipped_dup": 0,
        "skipped_year": 0,
        "skipped_empty": 0,
        "failed": 0,
        "started_at": time.time(),
        "finished_at": 0.0,
        "same_channel": first_same,
        "status": "running",
    })

    unsaved_new = 0
    last_ui_update = 0.0

    async def _update_progress(force: bool = False, final_label: str = ""):
        nonlocal last_ui_update
        now = time.time()
        if not force and (now - last_ui_update) < 10.0:
            return
        last_ui_update = now
        elapsed = max(0.1, now - _INDEX_STATE["started_at"])
        proc = _INDEX_STATE["processed"]
        speed = proc / elapsed
        eta = _format_eta(max(0, total - proc) / speed) if speed > 0 and not final_label else "Done"
        pct = (proc / total * 100) if total > 0 else 100.0
        header = final_label or "⏳ **Bulk Indexing Running...**"
        mode_lbl = "Zero-Copy" if _INDEX_STATE["same_channel"] else "Copy + Index"
        year_lbl = getattr(config, "INDEX_YEAR_FILTER", "") or "All years"
        text = (
            f"{header}\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"• **Source:** `{_INDEX_STATE['source_chat']}` ({mode_lbl})\n"
            f"• **Folder:** `{target_folder_name}`\n"
            f"• **Year Filter:** `{year_lbl}`\n"
            f"• **Range:** `{start_id:,} → {end_id:,}`\n"
            f"• **Progress:** `{proc:,} / {total:,}` (`{pct:.1f}%`)\n"
            f"• **Indexed:** `{_INDEX_STATE['indexed']:,}`\n"
            f"• **Duplicates Skipped:** `{_INDEX_STATE['skipped_dup']:,}`\n"
            f"• **Year Filter Skipped:** `{_INDEX_STATE['skipped_year']:,}`\n"
            f"• **Empty/Non-Media:** `{_INDEX_STATE['skipped_empty']:,}`\n"
            f"• **Failed:** `{_INDEX_STATE['failed']:,}`\n"
            f"• **Speed:** `{speed:.1f} msg/s` | **ETA:** `{eta}`\n"
            f"\n💡 Use /index_stop anytime to stop safely."
        )
        try:
            await safe_edit_text(status_msg, text)
        except Exception:
            pass

    try:
        for source_chat in source_chats:
            if _INDEX_STATE["stop_requested"]:
                break
            same_channel = _is_configured_store_channel(source_chat)
            _INDEX_STATE["source_chat"] = source_chat
            _INDEX_STATE["same_channel"] = same_channel

            for chunk_start in range(start_id, end_id + 1, batch_size):
                if _INDEX_STATE["stop_requested"]:
                    break

                chunk_end = min(chunk_start + batch_size - 1, end_id)
                id_batch = list(range(chunk_start, chunk_end + 1))

                try:
                    messages = await _run_with_floodwait(
                        lambda c=source_chat, ids=id_batch: client.get_messages(c, ids),
                        max_retries=5,
                    )
                except Exception as batch_err:
                    logger.error(f"Bulk index batch {source_chat} {chunk_start}-{chunk_end} failed: {batch_err}")
                    _INDEX_STATE["failed"] += len(id_batch)
                    _INDEX_STATE["processed"] += len(id_batch)
                    await _update_progress()
                    await asyncio.sleep(2.0)
                    continue

                if not isinstance(messages, list):
                    messages = [messages] if messages else []

                for msg in messages:
                    if _INDEX_STATE["stop_requested"]:
                        break

                    _INDEX_STATE["processed"] += 1
                    if msg is None or getattr(msg, "empty", False) or getattr(msg, "service", False):
                        _INDEX_STATE["skipped_empty"] += 1
                        continue

                    try:
                        media = get_media_from_message(msg)
                        if not media:
                            _INDEX_STATE["skipped_empty"] += 1
                            continue

                        src_name = get_name(msg)
                        src_size = getattr(media, "file_size", 0) or 0
                        src_uid = getattr(media, "file_unique_id", None)

                        # Year filter check (configured via /year or INDEX_YEAR_FILTER env)
                        allowed_years = getattr(config, "ALLOWED_INDEX_YEARS", None)
                        if allowed_years and not matches_year_filter(src_name, getattr(msg, "caption", "") or "", allowed_years):
                            _INDEX_STATE["skipped_year"] += 1
                            continue

                        # Strict duplicate check BEFORE copying or adding (catches msg_id, file_unique_id, and name+size!)
                        if drive.has_duplicate_file(
                            msg_id=msg.id if same_channel else None,
                            chat_id=source_chat if same_channel else None,
                            unique_id=src_uid,
                            name=src_name,
                            size=src_size,
                        ):
                            _INDEX_STATE["skipped_dup"] += 1
                            continue

                        if same_channel:
                            drive.new_file(
                                target_folder,
                                src_name,
                                msg.id,
                                src_size,
                                save_now=False,
                                chat_id=source_chat,
                                unique_id=src_uid,
                            )
                        else:
                            copied = await _copy_with_retry(msg, config.STORAGE_CHANNEL, max_retries=5)
                            copied_media = get_media_from_message(copied)
                            if not copied_media:
                                _INDEX_STATE["skipped_empty"] += 1
                                continue
                            copied_name = get_name(copied)
                            copied_size = getattr(copied_media, "file_size", 0) or 0
                            copied_uid = getattr(copied_media, "file_unique_id", None) or src_uid
                            if drive.has_duplicate_file(
                                msg_id=copied.id,
                                chat_id=config.STORAGE_CHANNEL,
                                unique_id=copied_uid,
                                name=copied_name,
                                size=copied_size,
                            ):
                                _INDEX_STATE["skipped_dup"] += 1
                                continue
                            drive.new_file(
                                target_folder,
                                copied_name,
                                copied.id,
                                copied_size,
                                save_now=False,
                                chat_id=config.STORAGE_CHANNEL,
                                unique_id=copied_uid,
                            )
                            await asyncio.sleep(0.25)

                        _INDEX_STATE["indexed"] += 1
                        unsaved_new += 1

                        if unsaved_new >= save_interval:
                            await drive.save_async(quiet=True)
                            unsaved_new = 0
                    except Exception as item_err:
                        logger.warning(f"Bulk index skipped msg {getattr(msg, 'id', '?')}: {item_err}")
                        _INDEX_STATE["failed"] += 1

                await _update_progress()
                await asyncio.sleep(0.2 if same_channel else 0.5)

        if unsaved_new > 0 or getattr(drive, "_dirty_on_disk", False):
            await drive.save_async(quiet=True)

        _INDEX_STATE["finished_at"] = time.time()
        stopped = _INDEX_STATE["stop_requested"]
        _INDEX_STATE["status"] = "stopped" if stopped else "completed"
        label = "🛑 **Bulk Indexing Stopped (Progress Saved)**" if stopped else "✅ **Bulk Indexing Completed!**"
        await _update_progress(force=True, final_label=label)
        # Send a fresh notification message (editing the old message won't notify on Telegram)
        try:
            year_lbl = getattr(config, "INDEX_YEAR_FILTER", "") or "All years"
            post_hint = (
                "\n\n📢 **Next step:** Bulk `/index` only adds files to Drive (it does not auto-post to avoid FloodWait).\n"
                "To publish these indexed movies to your `POST_CHANNEL`, run:\n"
                "• `/postall 20` (posts 20 movies safely)\n"
                "• `/postall 100` or `/postall all`"
                if getattr(config, "POST_CHANNELS", None)
                else "\n\nℹ️ Set `POST_CHANNEL` first (`/set POST_CHANNEL -100...`), then run `/postall 20` to post them."
            )
            await safe_reply_text(
                status_msg,
                f"{label}\n"
                f"• **Newly Indexed:** `{_INDEX_STATE['indexed']:,}`\n"
                f"• **Duplicates Skipped:** `{_INDEX_STATE['skipped_dup']:,}`\n"
                f"• **Year Filter (`{year_lbl}`) Skipped:** `{_INDEX_STATE['skipped_year']:,}`\n"
                f"• **Failed:** `{_INDEX_STATE['failed']:,}`\n"
                f"• **Total Files in Drive:** `{drive.get_file_count():,}`"
                f"{post_hint}"
            )
        except Exception:
            pass
        logger.info(
            f"Bulk index {_INDEX_STATE['status']}: indexed={_INDEX_STATE['indexed']}, "
            f"dup={_INDEX_STATE['skipped_dup']}, year_skip={_INDEX_STATE['skipped_year']}, "
            f"empty={_INDEX_STATE['skipped_empty']}, failed={_INDEX_STATE['failed']}"
        )
    except Exception as fatal_err:
        logger.error(f"Bulk index fatal error: {fatal_err}")
        _INDEX_STATE["status"] = f"error: {fatal_err}"
        _INDEX_STATE["finished_at"] = time.time()
        try:
            await drive.save_async(quiet=True)
        except Exception:
            pass
        await _update_progress(force=True, final_label=f"❌ **Bulk Indexing Error (Saved Progress):** `{fatal_err}`")
    finally:
        _INDEX_STATE["running"] = False


@main_bot.on_message(filters.command("index") & filters.private)
async def index_handler(client: Client, message: Message):
    caller_id = message.from_user.id if message.from_user else 0
    if not is_admin(caller_id):
        await safe_reply_text(message, "❌ Access denied.")
        return

    if _INDEX_STATE["running"]:
        await safe_reply_text(message, "⚠️ A bulk indexing job is already running! Use /index_status or /index_stop.")
        return

    parts = message.text.split()
    if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
        source_chats = [config.STORAGE_CHANNEL]
        start_id, end_id = int(parts[1]), int(parts[2])
    elif len(parts) == 4 and parts[1].lower() == "all" and parts[2].isdigit() and parts[3].isdigit():
        source_chats = _get_store_channels()
        start_id, end_id = int(parts[2]), int(parts[3])
    elif len(parts) == 4 and parts[2].isdigit() and parts[3].isdigit():
        source_chats = [_parse_chat_target(parts[1])]
        start_id, end_id = int(parts[2]), int(parts[3])
    else:
        store_count = len(_get_store_channels())
        await safe_reply_text(
            message,
            "📦 **Bulk Index Usage (Up to 100,000+ Files • Zero Duplicates):**\n\n"
            "• **Primary Storage Channel (Zero-Copy):**\n"
            "  `/index <start_msg_id> <end_msg_id>`\n"
            "  *Example:* `/index 1 100000`\n\n"
            f"• **All Configured Store Channels ({store_count} configured):**\n"
            "  `/index all <start_msg_id> <end_msg_id>`\n\n"
            "• **Specific Channel (Zero-Copy if in STORAGE_CHANNEL, else Copy + Index):**\n"
            "  `/index <@channel or -100id> <start_msg_id> <end_msg_id>`\n"
            "  *Example:* `/index -1001234567890 1 50000`\n\n"
            "💡 Duplicate files are automatically skipped by message ID, Telegram unique ID, and filename+size.\n"
            "• Check progress: `/index_status`\n"
            "• Stop safely anytime: `/index_stop`"
        )
        return

    if start_id < 1 or end_id < start_id:
        await safe_reply_text(message, "⚠️ Invalid message ID range. Ensure `1 <= start_id <= end_id`.")
        return

    target_folder = getattr(BOT_MODE, "current_folder", "/") if BOT_MODE else "/"
    target_folder_name = getattr(BOT_MODE, "current_folder_name", "/ (root directory)") if BOT_MODE else "/ (root directory)"
    src_label = ", ".join(str(c) for c in source_chats)

    status_msg = await safe_reply_text(
        message,
        f"🚀 Starting bulk index of `{(end_id - start_id + 1) * len(source_chats):,}` messages from `{src_label}` into `{target_folder_name}`..."
    )
    asyncio.create_task(
        _run_bulk_index(client, status_msg, source_chats, start_id, end_id, target_folder, target_folder_name)
    )


# File handler for all Telegram media types
@main_bot.on_message(
    filters.private
    & (
        filters.document
        | filters.video
        | filters.audio
        | filters.photo
        | filters.sticker
        | filters.voice
        | filters.video_note
        | filters.animation
    )
)
async def file_handler(client: Client, message: Message):
    """
    Receives file(s) in bot mode, stores in Telegram channel, registers in TG Drive.
    - Video/movie files sent together (or as a media group) are automatically grouped
      into ONE post with IMDb poster, name, release date, quality + file size (MB/GB),
      audio, shortened direct download links, 'How to Download', and auto-posted to POST_CHANNEL.
    - Other files reply immediately with shortened direct download link & auto-post.
    - Debounced atomic saving & FloodWait retry handle large upload bursts error-free.
    """
    global BOT_MODE
    user_id = message.from_user.id if message.from_user else 0
    if not is_admin(user_id):
        await safe_reply_text(
            message,
            f"❌ **Upload Access Denied**\n\nYour Telegram User ID is `{user_id}`.\nAsk an admin to run `/addadmin {user_id}` or add your ID to `TELEGRAM_ADMIN_IDS` in environment variables."
        )
        return

    _ACTIVE_UPLOADS[user_id] = _ACTIVE_UPLOADS.get(user_id, 0) + 1
    in_flight_keys = set()
    try:
        drive = ensure_drive_data()
        src_media = get_media_from_message(message)
        src_name = get_name(message) if src_media else ""
        src_size = getattr(src_media, "file_size", 0) or 0
        src_uid = getattr(src_media, "file_unique_id", None)

        current_folder = getattr(BOT_MODE, "current_folder", "/") if BOT_MODE else "/"
        current_folder_name = getattr(BOT_MODE, "current_folder_name", "/ (root directory)") if BOT_MODE else "/ (root directory)"

        if not src_media:
            await safe_reply_text(message, "❌ Could not read media from message.")
            return

        # Year filter check (configured via /year or INDEX_YEAR_FILTER env)
        allowed_years = getattr(config, "ALLOWED_INDEX_YEARS", None)
        if allowed_years and not matches_year_filter(src_name, getattr(message, "caption", "") or "", allowed_years):
            await safe_reply_text(
                message,
                f"⏭️ **Skipped (Year Filter):** Only `{getattr(config, 'INDEX_YEAR_FILTER', '')}` files are allowed.\nUse `/year off` to allow all years."
            )
            return

        # Strict anti-duplicate: never add OR re-post a file that already exists
        existing_path = drive.find_duplicate_path(unique_id=src_uid, name=src_name, size=src_size)
        if existing_path or drive.is_file_posted(unique_id=src_uid, name=src_name, size=src_size):
            await safe_reply_text(
                message,
                f"⏭️ **Already added — skipped (no duplicate add/post):**\n`{src_name}`"
            )
            return

        # Acquire in-flight lock BEFORE copying so store_channel_auto_handler never double-adds/posts
        in_flight_keys = _make_inflight_keys(unique_id=src_uid, name=src_name, size=src_size)
        claimed = await _try_claim_inflight(in_flight_keys)
        if not claimed:
            await safe_reply_text(
                message,
                f"⏳ **Already processing — skipped duplicate:**\n`{src_name}`"
            )
            return

        # Re-check after claiming lock to close any race window
        if drive.find_duplicate_path(unique_id=src_uid, name=src_name, size=src_size):
            await safe_reply_text(
                message,
                f"⏭️ **Already added — skipped (no duplicate add/post):**\n`{src_name}`"
            )
            return

        # Copy file to storage channel safely with FloodWait retry & bounded concurrency
        copied_message = await _copy_with_retry(message, config.STORAGE_CHANNEL, max_retries=5)
        media = get_media_from_message(copied_message)

        if not media:
            await safe_reply_text(message, "❌ Could not read media from message.")
            return

        file_name = get_name(copied_message)
        file_size = getattr(media, "file_size", 0) or 0
        unique_id = getattr(media, "file_unique_id", None) or src_uid
        formatted_size = format_bytes(file_size)

        new_file_item = drive.new_file(
            current_folder,
            file_name,
            copied_message.id,
            file_size,
            save_now=False,
            chat_id=config.STORAGE_CHANNEL,
            unique_id=unique_id,
        )
        _schedule_debounced_save(delay=3.0)

        file_id = new_file_item.id if new_file_item else getattr(new_file_item, "id", None)
        raw_folder = current_folder.strip("/")
        file_path = "/" + (raw_folder + "/" + file_id if raw_folder else file_id)

        base_url = get_base_url()
        video_exts = (".mp4", ".mkv", ".webm", ".mov", ".avi", ".ts", ".ogv", ".m4v", ".flv", ".wmv")
        audio_exts = (".mp3", ".m4a", ".wav", ".ogg", ".flac")
        lower_name = file_name.lower()
        doc_mime = (getattr(getattr(message, "document", None), "mime_type", "") or "").lower()
        is_video = lower_name.endswith(video_exts) or bool(getattr(message, "video", None)) or doc_mime.startswith("video/")
        is_streamable = is_video or lower_name.endswith(audio_exts) or doc_mime.startswith("audio/")

        # &download=1 forces Content-Disposition: attachment so download starts directly when requested
        download_url = f"{base_url}/file?path={file_path}&download=1" if base_url else ""
        stream_url = f"{base_url}/stream?path={file_path}" if base_url else ""
        folder_url = f"{base_url}/?path={current_folder}" if base_url else ""

        # Group video/movie/episode uploads together so ALL qualities & episodes sit under ONE poster
        if is_video:
            clean_title, _ = clean_movie_title(file_name)
            match_key = get_batch_match_key(file_name)
            first_token = match_key.split()[0] if match_key else ""
            fwd_chat_id = _get_forward_chat_id(message)
            mg_id = getattr(message, "media_group_id", None)
            batch_id = f"mg:{mg_id}" if mg_id else f"title:{match_key}"
            batch_key = (user_id, batch_id)

            item_entry = {
                "file_name": file_name,
                "file_size": file_size,
                "size_str": formatted_size,
                "file_path": file_path,
                "folder_name": current_folder_name,
                "download_url": download_url,
                "stream_url": stream_url,
                "folder_url": folder_url,
                "chat_id": config.STORAGE_CHANNEL,
                "msg_id": copied_message.id,
                "unique_id": unique_id,
                "video_height": getattr(getattr(message, "video", None), "height", 0) or 0,
            }

            wait_sec = getattr(config, "MOVIE_BATCH_WAIT", 5)
            async with _BATCH_LOCK:
                existing = PENDING_MOVIE_BATCHES.get(batch_key)
                # Smart merge: match active batch for same user when base title token matches (e.g. Htgawm E12/E13/E14)
                if not existing and not mg_id:
                    for bk, bv in PENDING_MOVIE_BATCHES.items():
                        if bk[0] != user_id:
                            continue
                        b_first = bv.get("first_token", "")
                        b_fwd = bv.get("fwd_chat_id")
                        same_token = bool(first_token and len(first_token) >= 3 and first_token == b_first)
                        same_fwd_prefix = bool(fwd_chat_id and b_fwd == fwd_chat_id and first_token and b_first and first_token[:3] == b_first[:3])
                        if same_token or same_fwd_prefix:
                            batch_key = bk
                            existing = bv
                            break

                if existing:
                    old_task = existing.get("task")
                    if old_task and not old_task.done():
                        old_task.cancel()
                    # Avoid duplicate link entries inside the same combined post
                    if all(it.get("file_path") != file_path for it in existing["items"]):
                        existing["items"].append(item_entry)
                    existing.setdefault("source_messages", []).append(message)
                    count = len(existing["items"])
                    status_to_edit = existing.get("status_message")
                    if status_to_edit is not None:
                        existing["task"] = asyncio.create_task(_flush_movie_batch(batch_key))
                    is_new_batch = False
                else:
                    is_new_batch = True
                    status_to_edit = None
                    batch_data = {
                        "anchor_message": message,
                        "status_message": None,
                        "items": [item_entry],
                        "source_messages": [message],
                        "first_token": first_token,
                        "fwd_chat_id": fwd_chat_id,
                        "task": None,
                    }
                    PENDING_MOVIE_BATCHES[batch_key] = batch_data

            if is_new_batch:
                status_msg = await safe_reply_text(
                    message,
                    f"⏳ Added **1** quality/episode ({formatted_size}) for `{clean_title or file_name}`... waiting {wait_sec}s to group all qualities under ONE poster!"
                )
                async with _BATCH_LOCK:
                    if batch_key in PENDING_MOVIE_BATCHES:
                        b = PENDING_MOVIE_BATCHES[batch_key]
                        b["status_message"] = status_msg
                        old_task = b.get("task")
                        if old_task and not old_task.done():
                            old_task.cancel()
                        b["task"] = asyncio.create_task(_flush_movie_batch(batch_key))
            elif status_to_edit is not None:
                try:
                    await safe_edit_text(
                        status_to_edit,
                        f"⏳ Added **{count}** quality/episode file(s) for `{clean_title or file_name}`... grouping all under ONE poster!"
                    )
                except Exception:
                    pass
            return

        # Non-video files: respond immediately (with shortened direct download link & auto-post)
        status_msg = await safe_reply_text(message, "⏳ Processing and indexing your file...")

        if base_url:
            shorten_type = getattr(config, "SHORTEN_LINK_TYPE", "stream")
            shorten_err = ""
            if shorten_type == "both" and is_streamable:
                (short_dl, d_ok, d_err), (short_stream, s_ok, s_err) = await asyncio.gather(
                    shorten_url_with_status(download_url),
                    shorten_url_with_status(stream_url),
                )
                shorten_err = "" if (d_ok and s_ok) else (d_err or s_err)
            elif shorten_type == "download":
                short_dl, d_ok, d_err = await shorten_url_with_status(download_url)
                short_stream = stream_url if is_streamable else ""
                shorten_err = "" if d_ok else d_err
            elif is_streamable:
                short_stream, s_ok, s_err = await shorten_url_with_status(stream_url)
                short_dl = download_url
                shorten_err = "" if s_ok else s_err
            else:
                short_dl, d_ok, d_err = await shorten_url_with_status(download_url)
                short_stream = ""
                shorten_err = "" if d_ok else d_err

            how_to_url = getattr(config, "HOW_TO_DOWNLOAD_URL", "").strip()
            valid_howto = bool(how_to_url and "yourchannel" not in how_to_url.lower() and how_to_url.startswith(("http://", "https://")))

            safe_fname = html.escape(file_name)
            safe_folder = html.escape(current_folder_name)
            reply_lines = [
                f"📄 <b>File Name:</b> <code>{safe_fname}</code>",
                f"💾 <b>File Size:</b> <b>{html.escape(formatted_size)}</b>",
                f"📁 <b>Folder:</b> <code>{safe_folder}</code>",
                "",
            ]
            if is_streamable and shorten_type == "stream":
                reply_lines.append(f"🎬 <b>Play &amp; Download Link:</b>\n{html.escape(short_stream, quote=True)}")
            elif is_streamable and shorten_type == "both":
                reply_lines.append(f"🎬 <b>Play &amp; Download Link:</b>\n{html.escape(short_stream, quote=True)}")
                reply_lines.append(f"\n⚡ <b>Direct Download Link:</b>\n{html.escape(short_dl, quote=True)}")
            else:
                reply_lines.append(f"⚡ <b>Direct Download Link:</b>\n{html.escape(short_dl, quote=True)}")
            if valid_howto:
                reply_lines.append(f"\n❓ <b>How to Download:</b>\n{html.escape(how_to_url, quote=True)}")
            if "your-app.koyeb.app" not in base_url.lower():
                reply_lines.append(f"\n💬 <b>Comment / Request:</b>\n{html.escape(base_url + '/comment', quote=True)}")
            reply_text = "\n".join(reply_lines)

            # No inline buttons — clean bold HTML text links only
            await safe_edit_text(status_msg, reply_text, parse_mode=ParseMode.HTML)

            # Auto-post non-video file to configured POST_CHANNEL(s) without buttons (skip if already posted)
            posted_count, failed_channels = 0, []
            if not drive.is_file_posted(msg_id=copied_message.id, chat_id=config.STORAGE_CHANNEL, unique_id=unique_id, name=file_name, size=file_size):
                posted_count, failed_channels = await _post_to_channels(full_caption=reply_text, reply_markup=None, parse_mode=ParseMode.HTML)
                drive.mark_file_posted(msg_id=copied_message.id, chat_id=config.STORAGE_CHANNEL, unique_id=unique_id, name=file_name, size=file_size)
                _schedule_debounced_save(delay=2.0)
            diag_notes = []
            if "your-app.koyeb.app" in base_url.lower():
                diag_notes.append("⚠️ `WEBSITE_URL` is still placeholder `your-app.koyeb.app` — set your real Koyeb URL.")
            if shorten_err:
                diag_notes.append(f"⚠️ Shortener fallback used ({shorten_err}).")
            if failed_channels:
                diag_notes.append(f"❌ Auto-post failed: `{'; '.join(failed_channels)}`")
            elif posted_count > 0:
                diag_notes.append(f"📢 Auto-posted to **{posted_count}** channel(s).")
            if diag_notes:
                await safe_reply_text(message, "\n".join(diag_notes))
        else:
            reply_text = (
                f"✅ **File Uploaded Successfully!**\n\n"
                f"📄 **File Name:** `{file_name}`\n"
                f"💾 **File Size:** `{formatted_size}`\n"
                f"📁 **Folder:** `{current_folder_name}`\n"
                f"📍 **File Path:** `{file_path}`\n\n"
                f"⚠️ *Set `WEBSITE_URL` in your Koyeb environment variables to generate clickable links!*"
            )
            await safe_edit_text(status_msg, reply_text)

    except Exception as e:
        logger.error(f"Error handling file upload in bot mode: {e}")
        await safe_reply_text(message, f"❌ **Upload Failed:** `{str(e)}`")
    finally:
        await _release_inflight(in_flight_keys)
        rem = _ACTIVE_UPLOADS.get(user_id, 1) - 1
        if rem <= 0:
            _ACTIVE_UPLOADS.pop(user_id, None)
        else:
            _ACTIVE_UPLOADS[user_id] = rem


@main_bot.on_message(
    filters.channel
    & (
        filters.document
        | filters.video
        | filters.audio
        | filters.photo
        | filters.sticker
        | filters.voice
        | filters.video_note
        | filters.animation
    )
)
async def store_channel_auto_handler(client: Client, message: Message):
    """
    Automatically indexes (zero-copy) & auto-posts any new media added directly
    to STORAGE_CHANNEL or EXTRA_STORE_CHANNELS, with strict zero-duplicate protection.
    """
    global BOT_MODE
    if not message.chat or not _is_configured_store_channel(message.chat):
        return
    # Skip bot's own copies / outgoing messages to prevent loops & double posts
    if getattr(message, "outgoing", False):
        return
    if getattr(message, "from_user", None) and getattr(message.from_user, "is_self", False):
        return

    src_media = get_media_from_message(message)
    if not src_media:
        return

    src_name = get_name(message) or f"file_{message.id}"
    src_size = getattr(src_media, "file_size", 0) or 0
    src_uid = getattr(src_media, "file_unique_id", None)
    chat_id = message.chat.id
    msg_id = message.id

    drive = ensure_drive_data()
    # Year filter check (configured via /year or INDEX_YEAR_FILTER env)
    allowed_years = getattr(config, "ALLOWED_INDEX_YEARS", None)
    if allowed_years and not matches_year_filter(src_name, getattr(message, "caption", "") or "", allowed_years):
        return

    # Skip duplicates silently (never re-add or re-post)
    if drive.has_duplicate_file(msg_id=msg_id, chat_id=chat_id, unique_id=src_uid, name=src_name, size=src_size):
        return
    if drive.is_file_posted(msg_id=msg_id, chat_id=chat_id, unique_id=src_uid, name=src_name, size=src_size):
        return

    # Guard against race with private bot file_handler copying to STORAGE_CHANNEL
    in_flight_keys = _make_inflight_keys(
        unique_id=src_uid, name=src_name, size=src_size, chat_id=chat_id, msg_id=msg_id
    )
    if not await _try_claim_inflight(in_flight_keys):
        return

    owner_key = int(chat_id)  # Negative channel ID so it never collides with private user_id
    _ACTIVE_UPLOADS[owner_key] = _ACTIVE_UPLOADS.get(owner_key, 0) + 1
    try:
        # Re-check after acquiring lock
        if drive.has_duplicate_file(msg_id=msg_id, chat_id=chat_id, unique_id=src_uid, name=src_name, size=src_size):
            return

        current_folder = getattr(BOT_MODE, "current_folder", "/") if BOT_MODE else "/"
        current_folder_name = getattr(BOT_MODE, "current_folder_name", "/ (root directory)") if BOT_MODE else "/ (root directory)"
        notify_admin_id = config.TELEGRAM_ADMIN_IDS[0] if getattr(config, "TELEGRAM_ADMIN_IDS", None) else None

        new_file_item = drive.new_file(
            current_folder,
            src_name,
            msg_id,
            src_size,
            save_now=False,
            chat_id=chat_id,
            unique_id=src_uid,
        )
        _schedule_debounced_save(delay=3.0)

        file_id = new_file_item.id if new_file_item else getattr(new_file_item, "id", None)
        raw_folder = current_folder.strip("/")
        file_path = "/" + (raw_folder + "/" + file_id if raw_folder else file_id)
        formatted_size = format_bytes(src_size)
        base_url = get_base_url()

        video_exts = (".mp4", ".mkv", ".webm", ".mov", ".avi", ".ts", ".ogv", ".m4v", ".flv", ".wmv")
        audio_exts = (".mp3", ".m4a", ".wav", ".ogg", ".flac")
        lower_name = src_name.lower()
        doc_mime = (getattr(getattr(message, "document", None), "mime_type", "") or "").lower()
        is_video = lower_name.endswith(video_exts) or bool(getattr(message, "video", None)) or doc_mime.startswith("video/")
        is_streamable = is_video or lower_name.endswith(audio_exts) or doc_mime.startswith("audio/")

        download_url = f"{base_url}/file?path={file_path}&download=1" if base_url else ""
        stream_url = f"{base_url}/stream?path={file_path}" if base_url else ""
        folder_url = f"{base_url}/?path={current_folder}" if base_url else ""

        if is_video:
            match_key = get_batch_match_key(src_name)
            first_token = match_key.split()[0] if match_key else ""
            fwd_chat_id = _get_forward_chat_id(message)
            mg_id = getattr(message, "media_group_id", None)
            batch_id = f"mg:{mg_id}" if mg_id else f"title:{match_key}"
            batch_key = (owner_key, batch_id)

            item_entry = {
                "file_name": src_name,
                "file_size": src_size,
                "size_str": formatted_size,
                "file_path": file_path,
                "folder_name": current_folder_name,
                "download_url": download_url,
                "stream_url": stream_url,
                "folder_url": folder_url,
                "chat_id": chat_id,
                "msg_id": msg_id,
                "unique_id": src_uid,
                "video_height": getattr(getattr(message, "video", None), "height", 0) or 0,
            }

            async with _BATCH_LOCK:
                existing = PENDING_MOVIE_BATCHES.get(batch_key)
                if not existing and not mg_id:
                    for bk, bv in PENDING_MOVIE_BATCHES.items():
                        if bk[0] != owner_key:
                            continue
                        b_first = bv.get("first_token", "")
                        b_fwd = bv.get("fwd_chat_id")
                        same_token = bool(first_token and len(first_token) >= 3 and first_token == b_first)
                        same_fwd_prefix = bool(fwd_chat_id and b_fwd == fwd_chat_id and first_token and b_first and first_token[:3] == b_first[:3])
                        if same_token or same_fwd_prefix:
                            batch_key = bk
                            existing = bv
                            break

                if existing:
                    old_task = existing.get("task")
                    if old_task and not old_task.done():
                        old_task.cancel()
                    if all(it.get("file_path") != file_path for it in existing["items"]):
                        existing["items"].append(item_entry)
                    existing.setdefault("source_messages", []).append(message)
                    existing["task"] = asyncio.create_task(_flush_movie_batch(batch_key))
                else:
                    batch_data = {
                        "anchor_message": message,
                        "status_message": None,
                        "is_channel_source": True,
                        "notify_admin_id": notify_admin_id,
                        "items": [item_entry],
                        "source_messages": [message],
                        "first_token": first_token,
                        "fwd_chat_id": fwd_chat_id,
                        "task": None,
                    }
                    PENDING_MOVIE_BATCHES[batch_key] = batch_data
                    batch_data["task"] = asyncio.create_task(_flush_movie_batch(batch_key))
            return

        # Non-video files added directly to store channel: shorten, auto-post & notify admin
        if not base_url or drive.is_file_posted(msg_id=msg_id, chat_id=chat_id, unique_id=src_uid, name=src_name, size=src_size):
            return

        shorten_type = getattr(config, "SHORTEN_LINK_TYPE", "stream")
        if shorten_type == "both" and is_streamable:
            (short_dl, _, _), (short_stream, _, _) = await asyncio.gather(
                shorten_url_with_status(download_url),
                shorten_url_with_status(stream_url),
            )
        elif shorten_type == "download":
            short_dl, _, _ = await shorten_url_with_status(download_url)
            short_stream = stream_url if is_streamable else ""
        elif is_streamable:
            short_stream, _, _ = await shorten_url_with_status(stream_url)
            short_dl = download_url
        else:
            short_dl, _, _ = await shorten_url_with_status(download_url)
            short_stream = ""

        how_to_url = getattr(config, "HOW_TO_DOWNLOAD_URL", "").strip()
        valid_howto = bool(how_to_url and "yourchannel" not in how_to_url.lower() and how_to_url.startswith(("http://", "https://")))

        reply_lines = [
            f"📄 <b>File Name:</b> <code>{html.escape(src_name)}</code>",
            f"💾 <b>File Size:</b> <b>{html.escape(formatted_size)}</b>",
            f"📁 <b>Folder:</b> <code>{html.escape(current_folder_name)}</code>",
            "",
        ]
        if is_streamable and shorten_type == "stream":
            reply_lines.append(f"🎬 <b>Play &amp; Download Link:</b>\n{html.escape(short_stream, quote=True)}")
        elif is_streamable and shorten_type == "both":
            reply_lines.append(f"🎬 <b>Play &amp; Download Link:</b>\n{html.escape(short_stream, quote=True)}")
            reply_lines.append(f"\n⚡ <b>Direct Download Link:</b>\n{html.escape(short_dl, quote=True)}")
        else:
            reply_lines.append(f"⚡ <b>Direct Download Link:</b>\n{html.escape(short_dl, quote=True)}")
        if valid_howto:
            reply_lines.append(f"\n❓ <b>How to Download:</b>\n{html.escape(how_to_url, quote=True)}")
        if "your-app.koyeb.app" not in base_url.lower():
            reply_lines.append(f"\n💬 <b>Comment / Request:</b>\n{html.escape(base_url + '/comment', quote=True)}")
        reply_text = "\n".join(reply_lines)

        posted_count, _ = await _post_to_channels(full_caption=reply_text, reply_markup=None, parse_mode=ParseMode.HTML)
        sent_admin = False
        if notify_admin_id:
            try:
                await _send_text_to_chat(notify_admin_id, reply_text, parse_mode=ParseMode.HTML)
                sent_admin = True
            except Exception as notify_err:
                logger.warning(f"Could not notify admin of store-channel file: {notify_err}")
        if posted_count > 0 or sent_admin:
            drive.mark_file_posted(msg_id=msg_id, chat_id=chat_id, unique_id=src_uid, name=src_name, size=src_size)
            _schedule_debounced_save(delay=2.0)

    except Exception as e:
        logger.error(f"Store channel auto-handler error: {e}")
    finally:
        await _release_inflight(in_flight_keys)
        rem = _ACTIVE_UPLOADS.get(owner_key, 1) - 1
        if rem <= 0:
            _ACTIVE_UPLOADS.pop(owner_key, None)
        else:
            _ACTIVE_UPLOADS[owner_key] = rem


@main_bot.on_message(filters.command(["find", "search"]) & filters.private)
async def find_file_handler(client: Client, message: Message):
    user_id = message.from_user.id if message.from_user else 0
    if not is_admin(user_id):
        await safe_reply_text(message, f"❌ Access denied. Your User ID is `{user_id}`.")
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await safe_reply_text(message, "🔍 Usage: `/find <movie or file name>`")
        return
    query = parts[1].strip()
    drive = ensure_drive_data()
    results = drive.search_file_folder(query)
    files = [v for v in results.values() if getattr(v, "type", "") == "file"]
    if not files:
        await safe_reply_text(message, f"❌ No files found matching `{query}`.")
        return
    lines = [f"🔍 **Found {len(files)} file(s) matching `{query}`:**\n"]
    for f_obj in files[:15]:
        sz = format_bytes(getattr(f_obj, "size", 0) or 0)
        lines.append(f"• `{f_obj.name}` ({sz})\n  Delete: `/delete {f_obj.id}`")
    if len(files) > 15:
        lines.append(f"\n*...and {len(files) - 15} more. Refine your search query.*")
    await safe_reply_text(message, "\n".join(lines))


@main_bot.on_message(filters.command(["delete", "del"]) & filters.private)
async def delete_file_handler(client: Client, message: Message):
    user_id = message.from_user.id if message.from_user else 0
    if not is_admin(user_id):
        await safe_reply_text(message, f"❌ Access denied. Your User ID is `{user_id}`.")
        return
    drive = ensure_drive_data()
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await safe_reply_text(
            message,
            "🗑️ **Delete File Usage:**\n\n"
            "• Delete 1 file by ID:\n  `/delete <file_id>`\n"
            "• Search & delete by name:\n  `/delete <movie name>`\n"
            "• Find IDs first:\n  `/find <movie name>`\n"
            "• Delete ALL files:\n  `/deleteall`"
        )
        return

    arg = parts[1].strip()
    # 1. Exact path match
    if arg.startswith("/"):
        try:
            f_obj = drive.get_file(arg)
            fname = getattr(f_obj, "name", arg)
            drive.delete_file_folder(arg)
            await safe_reply_text(message, f"✅ **Deleted file:**\n`{fname}`")
            return
        except Exception:
            pass

    # 2. Exact Drive ID match
    f_obj, f_path = drive.find_file_with_path_by_id(arg)
    if f_obj and f_path:
        drive.delete_file_folder(f_path)
        await safe_reply_text(message, f"✅ **Deleted file:**\n`{f_obj.name}`\nID: `{arg}`")
        return

    # 3. Search by name
    results = drive.search_file_folder(arg)
    matches = [v for v in results.values() if getattr(v, "type", "") == "file"]
    if not matches:
        await safe_reply_text(message, f"❌ No file found matching `{arg}`.")
        return
    if len(matches) == 1:
        only = matches[0]
        _, only_path = drive.find_file_with_path_by_id(only.id)
        if only_path:
            drive.delete_file_folder(only_path)
            await safe_reply_text(message, f"✅ **Deleted file:**\n`{only.name}`\nID: `{only.id}`")
            return

    lines = [f"⚠️ Found **{len(matches)}** matching files. Reply with exact ID to delete:\n"]
    for m in matches[:12]:
        sz = format_bytes(getattr(m, "size", 0) or 0)
        lines.append(f"• `{m.name}` ({sz})\n  `/delete {m.id}`")
    await safe_reply_text(message, "\n".join(lines))


@main_bot.on_message(filters.command(["deleteall", "clearall"]) & filters.private)
async def delete_all_handler(client: Client, message: Message):
    user_id = message.from_user.id if message.from_user else 0
    if not is_admin(user_id):
        await safe_reply_text(message, f"❌ Access denied. Your User ID is `{user_id}`.")
        return
    drive = ensure_drive_data()
    total = drive.get_file_count()
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or parts[1].strip().upper() != "CONFIRM":
        await safe_reply_text(
            message,
            f"⚠️ **Warning: Delete ALL Files?**\n\n"
            f"This will delete **{total:,}** file(s) & all folders from TG Drive (your bot members & settings stay safe).\n\n"
            f"To confirm, send:\n`/deleteall CONFIRM`"
        )
        return
    removed = drive.delete_all_files()
    await safe_reply_text(
        message,
        f"✅ **Deleted ALL files from TG Drive!**\n\n"
        f"• Removed: **{removed:,}** file(s)\n"
        f"• Bot members & settings: **Kept safe**\n"
        f"• You can now re-add or `/index` fresh anytime."
    )


def _format_setting_value(key: str, overrides: dict) -> str:
    secrets = getattr(config, "SECRET_SETTING_KEYS", ("SHORTENER_API", "IMDB_API_KEY", "ADMIN_PASSWORD"))
    if key in secrets:
        val = getattr(config, key, "")
        shown = "***set***" if val else "(empty)"
    elif key == "POST_CHANNEL":
        chs = getattr(config, "POST_CHANNELS", []) or []
        shown = ", ".join(str(c) for c in chs) if chs else "(not set)"
    elif key == "EXTRA_STORE_CHANNELS":
        all_chs = _get_store_channels()
        primary = str(getattr(config, "STORAGE_CHANNEL", ""))
        extras = [str(c) for c in all_chs if str(c) != primary]
        shown = ", ".join(extras) if extras else "(none)"
    elif key == "STREAM_CONCURRENT_FETCHES":
        from utils.streamer import custom_dl
        shown = str(getattr(custom_dl, "CONCURRENT_FETCHES", 8))
    elif key == "STREAM_PREFETCH_QUEUE":
        from utils.streamer import custom_dl
        shown = str(getattr(custom_dl, "PREFETCH_QUEUE_SIZE", 16))
    elif key == "STREAM_MAX_CLIENT_FETCHES":
        from utils.streamer import custom_dl
        shown = str(getattr(custom_dl, "MAX_CLIENT_FETCHES", 12))
    else:
        val = getattr(config, key, "")
        shown = str(val) if val not in (None, "") else "(not set)"
    src = "bot" if key in overrides else "env"
    return f"• `{key}` = `{shown}` ({src})"


@main_bot.on_message(filters.command(["settings", "config"]) & filters.private)
async def settings_handler(client: Client, message: Message):
    user_id = message.from_user.id if message.from_user else 0
    if not is_admin(user_id):
        await safe_reply_text(message, f"❌ Access denied. Your User ID is `{user_id}`.")
        return
    drive = ensure_drive_data()
    overrides = drive.get_runtime_settings()
    keys = getattr(config, "EDITABLE_SETTING_KEYS", ())
    lines = ["⚙️ **All Bot & Koyeb Settings**\n"]
    for k in keys:
        lines.append(_format_setting_value(k, overrides))
    lines.append(
        "\n**How to update from bot (no redeploy needed):**\n"
        "`/set SHORTEN_LINK_TYPE stream`\n"
        "`/set POST_CHANNEL -1001234567890`\n"
        "`/set INDEX_YEAR_FILTER 2026`\n"
        "`/set AUTO_DELETE_SECONDS 600`\n"
        "`/set HOW_TO_DOWNLOAD_URL off`\n"
        "Reset to Koyeb env: `/unset <KEY>`"
    )
    await safe_reply_text(message, "\n".join(lines))


@main_bot.on_message(filters.command("set") & filters.private)
async def set_setting_handler(client: Client, message: Message):
    user_id = message.from_user.id if message.from_user else 0
    if not is_admin(user_id):
        await safe_reply_text(message, f"❌ Access denied. Your User ID is `{user_id}`.")
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 3:
        await safe_reply_text(
            message,
            "⚙️ Usage: `/set <KEY> <VALUE>`\n"
            "Example: `/set POST_CHANNEL -1001234567890`\n"
            "Use `off` to clear optional URLs/channels. See all keys: `/settings`"
        )
        return
    key = parts[1].strip().upper()
    raw_val = parts[2].strip()
    ok, result = config.apply_runtime_setting(key, raw_val)
    if not ok:
        await safe_reply_text(message, f"❌ {result}")
        return
    drive = ensure_drive_data()
    drive.set_runtime_setting(key, result)

    secrets = getattr(config, "SECRET_SETTING_KEYS", ("SHORTENER_API", "IMDB_API_KEY", "ADMIN_PASSWORD"))
    if key in secrets:
        try:
            await message.delete()
        except Exception:
            pass
        display_val = "***saved (hidden for security)***"
    else:
        display_val = f"`{result}`" if result else "`(cleared)`"
    await safe_reply_text(
        message,
        f"✅ **Setting updated & saved permanently!**\n\n• `{key}` = {display_val}\n• Takes effect immediately (no Koyeb redeploy needed)."
    )


@main_bot.on_message(filters.command(["unset", "reset"]) & filters.private)
async def unset_setting_handler(client: Client, message: Message):
    user_id = message.from_user.id if message.from_user else 0
    if not is_admin(user_id):
        await safe_reply_text(message, f"❌ Access denied. Your User ID is `{user_id}`.")
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await safe_reply_text(message, "⚙️ Usage: `/unset <KEY>` (reverts back to Koyeb env value)")
        return
    key = parts[1].strip().upper()
    ok, result = config.reset_runtime_setting(key)
    if not ok:
        await safe_reply_text(message, f"❌ {result}")
        return
    drive = ensure_drive_data()
    drive.unset_runtime_setting(key)
    secrets = getattr(config, "SECRET_SETTING_KEYS", ("SHORTENER_API", "IMDB_API_KEY", "ADMIN_PASSWORD"))
    shown = "***reset to env***" if key in secrets else (f"`{result}`" if result else "`(not set)`")
    await safe_reply_text(message, f"↩️ **`{key}` reset to Koyeb env default:** {shown}")


@main_bot.on_message(filters.command("year") & filters.private)
async def year_filter_handler(client: Client, message: Message):
    user_id = message.from_user.id if message.from_user else 0
    if not is_admin(user_id):
        await safe_reply_text(message, f"❌ Access denied. Your User ID is `{user_id}`.")
        return

    parts = (message.text or "").split(maxsplit=1)
    current = getattr(config, "INDEX_YEAR_FILTER", "") or ""
    if len(parts) < 2 or not parts[1].strip():
        status_lbl = f"`{current}`" if current else "`All years (filter OFF)`"
        await safe_reply_text(
            message,
            f"📅 **Active Year Filter:** {status_lbl}\n\n"
            "**Usage:**\n"
            "• `/year 2026` — Only add/index/post 2026 files\n"
            "• `/year 2025,2026` — Allow multiple years\n"
            "• `/year off` — Disable filter (allow all years)"
        )
        return

    raw_arg = parts[1].strip()
    ok, result = config.apply_runtime_setting("INDEX_YEAR_FILTER", raw_arg)
    if not ok:
        await safe_reply_text(message, f"❌ {result}")
        return

    drive = ensure_drive_data()
    drive.set_runtime_setting("INDEX_YEAR_FILTER", result)
    if result:
        await safe_reply_text(
            message,
            f"✅ **Year Filter Updated:** Only `{result}` files will be added, indexed & auto-posted!\n"
            "All other years will be skipped. Turn off anytime with `/year off`."
        )
    else:
        await safe_reply_text(
            message,
            "✅ **Year Filter Turned OFF:** All years are now allowed for indexing, store auto-add & uploads."
        )


@main_bot.on_message(filters.command("post_status") & filters.private)
async def post_status_handler(client: Client, message: Message):
    user_id = message.from_user.id if message.from_user else 0
    if not is_admin(user_id):
        await safe_reply_text(message, f"❌ Access denied. Your User ID is `{user_id}`.")
        return
    st = _POSTALL_STATE
    elapsed = (time.time() - st["started_at"]) if st["running"] and st["started_at"] else (
        st["finished_at"] - st["started_at"] if st["finished_at"] and st["started_at"] else 0
    )
    speed = (st["processed"] / elapsed) if elapsed > 0 else 0.0
    eta = _format_eta(max(0, st["total"] - st["processed"]) / speed) if st["running"] and speed > 0 else "N/A"
    await safe_reply_text(
        message,
        "📢 **Channel Auto-Post Status (`/postall`)**\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"• **State:** `{st['status']}`\n"
        f"• **Year Filter:** `{st['year_filter'] or 'All years'}`\n"
        f"• **Progress:** `{st['processed']:,} / {st['total']:,}` movie(s)\n"
        f"• **Posted:** `{st['posted']:,}`\n"
        f"• **Skipped (Already Posted):** `{st['skipped_dup']:,}`\n"
        f"• **Failed:** `{st['failed']:,}`\n"
        f"• **ETA:** `{eta}`"
    )


@main_bot.on_message(filters.command("post_stop") & filters.private)
async def post_stop_handler(client: Client, message: Message):
    user_id = message.from_user.id if message.from_user else 0
    if not is_admin(user_id):
        await safe_reply_text(message, f"❌ Access denied. Your User ID is `{user_id}`.")
        return
    if not _POSTALL_STATE["running"]:
        await safe_reply_text(message, "ℹ️ No `/postall` job is currently running.")
        return
    _POSTALL_STATE["stop_requested"] = True
    await safe_reply_text(message, "🛑 Stop requested! Current post will finish and progress will be saved safely.")


async def _run_postall_job(status_msg: Message, groups: list, allowed_year_label: str):
    drive = ensure_drive_data()
    base_url = get_base_url()
    how_to_url = getattr(config, "HOW_TO_DOWNLOAD_URL", "").strip()
    shorten_type = getattr(config, "SHORTEN_LINK_TYPE", "stream")
    comment_url = f"{base_url}/comment" if base_url else ""

    _POSTALL_STATE.update({
        "running": True,
        "stop_requested": False,
        "year_filter": allowed_year_label,
        "total": len(groups),
        "processed": 0,
        "posted": 0,
        "skipped_dup": 0,
        "failed": 0,
        "started_at": time.time(),
        "finished_at": 0.0,
        "status": "running",
    })

    last_ui = 0.0

    async def _refresh_ui(force: bool = False, header: str = ""):
        nonlocal last_ui
        now = time.time()
        if not force and (now - last_ui) < 10.0:
            return
        last_ui = now
        st = _POSTALL_STATE
        elapsed = max(0.1, now - st["started_at"])
        speed = st["processed"] / elapsed
        eta = _format_eta(max(0, st["total"] - st["processed"]) / speed) if speed > 0 and not header else "Done"
        title = header or "⏳ **Posting Indexed Movies to Channel...**"
        try:
            await safe_edit_text(
                status_msg,
                f"{title}\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                f"• **Year Filter:** `{allowed_year_label or 'All years'}`\n"
                f"• **Progress:** `{st['processed']:,} / {st['total']:,}` movie(s)\n"
                f"• **Posted:** `{st['posted']:,}`\n"
                f"• **Skipped (Duplicate):** `{st['skipped_dup']:,}`\n"
                f"• **Failed:** `{st['failed']:,}`\n"
                f"• **ETA:** `{eta}`\n\n"
                "💡 Use `/post_stop` anytime to stop safely."
            )
        except Exception:
            pass

    try:
        for grp in groups:
            if _POSTALL_STATE["stop_requested"]:
                break
            _POSTALL_STATE["processed"] += 1
            temp_poster_path = ""
            try:
                raw_items = grp["items"]
                items = [
                    it for it in raw_items
                    if not drive.is_file_posted(
                        msg_id=it.get("msg_id"),
                        chat_id=it.get("chat_id"),
                        unique_id=it.get("unique_id"),
                        name=it.get("file_name"),
                        size=it.get("file_size"),
                    )
                ]
                if not items:
                    _POSTALL_STATE["skipped_dup"] += 1
                    await _refresh_ui()
                    continue

                imdb_info = None
                if getattr(config, "ENABLE_IMDB", True):
                    try:
                        imdb_info = await get_imdb_info(items[0]["file_name"])
                    except Exception as imdb_err:
                        logger.debug(f"/postall IMDb fetch skipped: {imdb_err}")

                for item in items:
                    details = extract_media_details(item["file_name"], imdb_info)
                    res_label, res_order = infer_movie_resolution(details["resolution"], item.get("file_size", 0), 0)
                    item["resolution"] = res_label
                    item["resolution_order"] = res_order
                    item["source_quality"] = details["source_quality"]
                    item["audio"] = details["audio"]
                    item["episode"] = details.get("episode", "")
                    item["episode_order"] = details.get("episode_order", 0)

                is_episode_batch = any(it.get("episode") for it in items)
                if not is_episode_batch:
                    allowed_order = ("480p", "720p", "1080p")
                    best_by_res = {}
                    for it in items:
                        res = str(it.get("resolution") or "").lower().strip()
                        if res in allowed_order:
                            prev = best_by_res.get(res)
                            if prev is None or (it.get("file_size") or 0) > (prev.get("file_size") or 0):
                                best_by_res[res] = it
                    items = (
                        [best_by_res[r] for r in allowed_order if r in best_by_res]
                        if best_by_res
                        else [max(items, key=lambda x: x.get("file_size", 0))]
                    )

                items.sort(key=lambda x: (x.get("episode_order", 0), x.get("resolution_order", 9999), x.get("file_size", 0)))
                for item in items:
                    if not is_episode_batch:
                        item["quality_label"] = item["resolution"] or "HD"
                    else:
                        ep = item.get("episode") or ""
                        res = item["resolution"]
                        item["quality_label"] = f"{ep} • {res}" if (ep and res != "HD") else (ep or res)

                clean_title, parsed_year = clean_movie_title(items[0]["file_name"])
                movie_key = ""
                if not is_episode_batch:
                    raw_imdb_id = (imdb_info.get("imdb_id") or "").strip().lower() if imdb_info else ""
                    if raw_imdb_id:
                        movie_key = f"imdb:{raw_imdb_id}"
                    elif clean_title:
                        yk = (imdb_info.get("year") if imdb_info else "") or parsed_year or ""
                        if str(yk).upper() == "N/A":
                            yk = ""
                        movie_key = f"title:{clean_title.lower().strip()}|{str(yk).strip()}"

                async with _MOVIE_POST_LOCK:
                    if not is_episode_batch and movie_key and drive.is_movie_key_posted(movie_key):
                        _POSTALL_STATE["skipped_dup"] += 1
                        await _refresh_ui()
                        continue

                    for it in items:
                        if shorten_type == "both":
                            s_url, _, _ = await shorten_url_with_status(it["stream_url"])
                            d_url, _, _ = await shorten_url_with_status(it["download_url"])
                            it["short_stream_url"] = s_url
                            it["short_download_url"] = d_url
                        elif shorten_type == "download":
                            d_url, _, _ = await shorten_url_with_status(it["download_url"])
                            it["short_download_url"] = d_url
                            it["short_stream_url"] = it["stream_url"]
                        else:
                            s_url, _, _ = await shorten_url_with_status(it["stream_url"])
                            it["short_stream_url"] = s_url
                            it["short_download_url"] = it["download_url"]

                    imdb_url = ""
                    if imdb_info:
                        display_title = imdb_info.get("title") or clean_title
                        year_val = imdb_info.get("year") or parsed_year or ""
                        if year_val and year_val != "N/A" and str(year_val) not in display_title:
                            display_title = f"{display_title} ({year_val})"
                        released = imdb_info.get("released")
                        release_date = released if released and released != "N/A" else (year_val if year_val and year_val != "N/A" else "")
                        rating = imdb_info.get("rating", "")
                        imdb_url = imdb_info.get("imdb_url") or ""
                    else:
                        display_title = f"{clean_title} ({parsed_year})" if parsed_year else (clean_title or items[0]["file_name"])
                        release_date = parsed_year or ""
                        rating = ""

                    qualities, audios = [], []
                    for it in items:
                        if it["source_quality"] and it["source_quality"] not in qualities:
                            qualities.append(it["source_quality"])
                        if it["audio"] and it["audio"] not in audios:
                            audios.append(it["audio"])

                    quality_text = " / ".join(qualities) if qualities else "HDRip"
                    audio_text = " / ".join(audios) if audios else "Original"

                    full_caption = format_movie_batch_caption_html(
                        title=display_title,
                        release_date=release_date,
                        quality=quality_text,
                        audio=audio_text,
                        entries=items,
                        how_to_download_url=how_to_url,
                        rating=rating,
                        imdb_url=imdb_url,
                        comment_url=comment_url,
                        shorten_link_type=shorten_type,
                        include_header=True,
                        include_links=True,
                    )
                    header_caption = format_movie_batch_caption_html(
                        title=display_title,
                        release_date=release_date,
                        quality=quality_text,
                        audio=audio_text,
                        entries=items,
                        how_to_download_url=how_to_url,
                        rating=rating,
                        imdb_url=imdb_url,
                        comment_url=comment_url,
                        shorten_link_type=shorten_type,
                        include_header=True,
                        include_links=False,
                    )
                    links_text = format_movie_batch_caption_html(
                        title=display_title,
                        release_date=release_date,
                        quality=quality_text,
                        audio=audio_text,
                        entries=items,
                        how_to_download_url=how_to_url,
                        rating=rating,
                        imdb_url=imdb_url,
                        comment_url=comment_url,
                        shorten_link_type=shorten_type,
                        include_header=False,
                        include_links=True,
                    )

                    imdb_poster_url = imdb_info.get("poster") if imdb_info else ""
                    src_msgs = []
                    if not imdb_poster_url:
                        try:
                            first_cid = items[0].get("chat_id") or config.STORAGE_CHANNEL
                            first_mid = items[0].get("msg_id")
                            if first_mid:
                                fetched_msg = await _run_with_floodwait(
                                    lambda c=first_cid, m=first_mid: main_bot.get_messages(c, m),
                                    max_retries=2,
                                )
                                if fetched_msg:
                                    src_msgs.append(fetched_msg)
                        except Exception:
                            pass
                    poster, temp_poster_path = await _resolve_batch_poster(imdb_poster_url, src_msgs)

                    posted_count, _ = await _post_to_channels(
                        poster=poster or None,
                        full_caption=full_caption,
                        header_caption=header_caption,
                        links_text=links_text,
                        reply_markup=None,
                        parse_mode=ParseMode.HTML,
                    )
                    if posted_count > 0:
                        if not is_episode_batch and movie_key:
                            drive.mark_movie_key_posted(movie_key)
                        for it in raw_items:
                            drive.mark_file_posted(
                                msg_id=it.get("msg_id"),
                                chat_id=it.get("chat_id"),
                                unique_id=it.get("unique_id"),
                                name=it.get("file_name"),
                                size=it.get("file_size"),
                            )
                        _POSTALL_STATE["posted"] += 1
                        if _POSTALL_STATE["posted"] % 10 == 0:
                            await drive.save_async(quiet=True)
                    else:
                        _POSTALL_STATE["failed"] += 1
            except Exception as post_err:
                logger.warning(f"/postall error on group: {post_err}")
                _POSTALL_STATE["failed"] += 1
            finally:
                if temp_poster_path and os.path.exists(temp_poster_path):
                    try:
                        os.unlink(temp_poster_path)
                    except OSError:
                        pass

            await _refresh_ui()
            await asyncio.sleep(6.0)

        await drive.save_async(quiet=True)
        _POSTALL_STATE["finished_at"] = time.time()
        stopped = _POSTALL_STATE["stop_requested"]
        _POSTALL_STATE["status"] = "stopped" if stopped else "completed"
        hdr = "🛑 **Channel Auto-Post Stopped**" if stopped else "✅ **Channel Auto-Post Completed!**"
        await _refresh_ui(force=True, header=hdr)
        try:
            await safe_reply_text(
                status_msg,
                f"{hdr}\n• **Posted:** `{_POSTALL_STATE['posted']:,}`\n"
                f"• **Skipped (Duplicate):** `{_POSTALL_STATE['skipped_dup']:,}`\n"
                f"• **Failed:** `{_POSTALL_STATE['failed']:,}`"
            )
        except Exception:
            pass
    except Exception as fatal_err:
        logger.error(f"/postall fatal error: {fatal_err}")
        _POSTALL_STATE["status"] = f"error: {fatal_err}"
        _POSTALL_STATE["finished_at"] = time.time()
        try:
            await drive.save_async(quiet=True)
        except Exception:
            pass
        await _refresh_ui(force=True, header=f"❌ **Channel Auto-Post Error:** `{fatal_err}`")
    finally:
        _POSTALL_STATE["running"] = False


@main_bot.on_message(filters.command("postall") & filters.private)
async def postall_handler(client: Client, message: Message):
    user_id = message.from_user.id if message.from_user else 0
    if not is_admin(user_id):
        await safe_reply_text(message, f"❌ Access denied. Your User ID is `{user_id}`.")
        return

    if _POSTALL_STATE["running"]:
        await safe_reply_text(message, "⏳ A `/postall` job is already running! Check `/post_status` or stop with `/post_stop`.")
        return

    if not getattr(config, "POST_CHANNELS", None):
        await safe_reply_text(message, "❌ `POST_CHANNEL` is not configured! Set it first:\n`/set POST_CHANNEL -1001234567890`")
        return

    base_url = get_base_url()
    if not base_url:
        await safe_reply_text(message, "❌ `WEBSITE_URL` is not configured! Set your real Koyeb URL first with `/set WEBSITE_URL https://...`.")
        return

    parts = (message.text or "").split()[1:]
    year_arg = None
    limit = 50
    for tok in parts:
        tl = tok.lower().strip()
        if tl == "all":
            limit = 0
        elif len(tl) == 4 and tl.isdigit() and tl.startswith(("19", "20")) and year_arg is None:
            year_arg = {tl}
        elif tl.isdigit():
            limit = max(1, min(5000, int(tl)))

    allowed_years = year_arg if year_arg is not None else getattr(config, "ALLOWED_INDEX_YEARS", None)
    year_label = ",".join(sorted(allowed_years)) if allowed_years else ""

    drive = ensure_drive_data()
    video_exts = (".mp4", ".mkv", ".webm", ".mov", ".avi", ".ts", ".ogv", ".m4v", ".flv", ".wmv")
    grouped = {}
    for file_path, fobj in drive.iter_all_files():
        fname = getattr(fobj, "name", "") or ""
        if not fname.lower().endswith(video_exts):
            continue
        fsize = getattr(fobj, "size", 0) or 0
        fchat = getattr(fobj, "chat_id", None) or config.STORAGE_CHANNEL
        fmid = getattr(fobj, "file_id", 0)
        fuid = getattr(fobj, "unique_id", None)
        if allowed_years and not matches_year_filter(fname, "", allowed_years):
            continue
        if drive.is_file_posted(msg_id=fmid, chat_id=fchat, unique_id=fuid, name=fname, size=fsize):
            continue
        mkey = get_batch_match_key(fname)
        entry = {
            "file_name": fname,
            "file_size": fsize,
            "size_str": format_bytes(fsize),
            "file_path": file_path,
            "download_url": f"{base_url}/file?path={file_path}&download=1",
            "stream_url": f"{base_url}/stream?path={file_path}",
            "chat_id": fchat,
            "msg_id": fmid,
            "unique_id": fuid,
        }
        grouped.setdefault(mkey, {"items": []})["items"].append(entry)

    groups = list(grouped.values())
    if not groups:
        await safe_reply_text(
            message,
            f"ℹ️ No unposted indexed video movies found for year filter `{year_label or 'All years'}`."
        )
        return

    total_available = len(groups)
    if limit > 0:
        groups = groups[:limit]

    status_msg = await safe_reply_text(
        message,
        f"⏳ **Starting Channel Auto-Post...**\n"
        f"• **Matching Unposted Movies:** `{total_available:,}`\n"
        f"• **Queued This Run:** `{len(groups):,}`\n"
        f"• **Year Filter:** `{year_label or 'All years'}`\n"
        f"• **Delay:** `6s / post` (safe against FloodWait)\n\n"
        "Use `/post_status` to check progress or `/post_stop` to stop anytime."
    )
    asyncio.create_task(_run_postall_job(status_msg, groups, year_label))


async def start_bot_mode(d, b):
    global DRIVE_DATA, BOT_MODE
    DRIVE_DATA = d
    BOT_MODE = b
    # Restore any runtime setting overrides configured from bot commands
    try:
        saved_settings = d.get_runtime_settings() if hasattr(d, "get_runtime_settings") else {}
        if saved_settings and hasattr(config, "apply_runtime_setting"):
            for sk, sv in saved_settings.items():
                ok, _ = config.apply_runtime_setting(sk, sv)
                if ok:
                    logger.info(f"Restored runtime setting from drive.data: {sk}")
    except Exception as rs_err:
        logger.warning(f"Failed restoring runtime settings: {rs_err}")
    logger.info("Starting Main Bot (Bot Mode)")
    if not getattr(main_bot, "is_connected", False):
        await main_bot.start()
    try:
        await main_bot.send_message(
            config.STORAGE_CHANNEL, "🚀 Main Bot Started -> TG Drive Bot Mode Enabled"
        )
    except Exception as e:
        logger.warning(f"Could not send bot start notification to channel: {e}")
    logger.info("Main Bot Started successfully with multi-quality movie posts & URL shortener support.")
