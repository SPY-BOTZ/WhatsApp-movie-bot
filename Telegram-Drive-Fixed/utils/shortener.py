import asyncio
import ipaddress
import json
import urllib.parse
import urllib.request
from typing import Optional
import config
from utils.logger import Logger

logger = Logger(__name__)

try:
    import aiohttp
except ImportError:
    aiohttp = None


def _is_safe_http_url(url: str) -> bool:
    """Allow only public http/https URLs and block loopback/private/link-local hosts."""
    if not url:
        return False
    try:
        parsed = urllib.parse.urlparse(url.strip())
    except Exception:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    host = parsed.hostname.lower().strip("[]")
    if host in ("localhost", "127.0.0.1", "0.0.0.0", "::1"):
        return False
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    except ValueError:
        # Hostname (not an IP literal); disallow common internal suffixes
        if host.endswith(".local") or host.endswith(".internal"):
            return False
    return True


def is_shortener_configured() -> bool:
    raw_url = getattr(config, "SHORTENER_URL", "").strip()
    api_key = getattr(config, "SHORTENER_API", "").strip()
    if not raw_url or not api_key:
        return False
    # Normalize check if user passed domain without scheme
    check_url = raw_url if raw_url.startswith(("http://", "https://")) else f"https://{raw_url}"
    # Replace placeholders temporarily for URL validation
    check_url = check_url.replace("{api}", "key").replace("{url}", "https://example.com")
    return _is_safe_http_url(check_url)


def get_shortener_host() -> str:
    raw_url = getattr(config, "SHORTENER_URL", "").strip()
    if not raw_url:
        return ""
    check_url = raw_url if raw_url.startswith(("http://", "https://")) else f"https://{raw_url}"
    parsed = urllib.parse.urlparse(check_url)
    return parsed.hostname or ""


def _build_api_url(long_url: str) -> Optional[str]:
    raw_url = getattr(config, "SHORTENER_URL", "").strip()
    api_key = getattr(config, "SHORTENER_API", "").strip()
    if not raw_url or not api_key:
        return None

    if not raw_url.startswith(("http://", "https://")):
        raw_url = f"https://{raw_url}"

    encoded_target = urllib.parse.quote(long_url, safe="")
    encoded_key = urllib.parse.quote(api_key, safe="")

    if "{url}" in raw_url or "{api}" in raw_url:
        candidate = raw_url.replace("{api}", encoded_key).replace("{url}", encoded_target)
    else:
        parsed = urllib.parse.urlparse(raw_url)
        query_params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        query_params["api"] = [api_key]
        query_params["url"] = [long_url]
        new_query = urllib.parse.urlencode(query_params, doseq=True)
        candidate = urllib.parse.urlunparse(parsed._replace(query=new_query))

    if not _is_safe_http_url(candidate):
        logger.warning("Shortener URL failed safety validation; skipping shortening.")
        return None

    return candidate


def _extract_short_url(raw_text: str) -> Optional[str]:
    text = (raw_text or "").strip()
    if not text:
        return None

    # Try JSON first (standard GPlinks / Droplink / Arolinks / ModijiURL / Shrtfly response)
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            for key in ("shortenedUrl", "shorturl", "short_url", "shortLink", "short_link", "link", "url"):
                val = data.get(key)
                if isinstance(val, str) and val.strip().startswith(("http://", "https://")):
                    return val.strip()
            # Some APIs nest inside "data"
            nested = data.get("data")
            if isinstance(nested, dict):
                for key in ("shortenedUrl", "shorturl", "short_url", "link", "url"):
                    val = nested.get(key)
                    if isinstance(val, str) and val.strip().startswith(("http://", "https://")):
                        return val.strip()
        return None
    except json.JSONDecodeError:
        pass

    # Fallback: plain-text URL response (e.g. Shareus easy API)
    if text.startswith(("http://", "https://")) and " " not in text and "\n" not in text:
        return text

    return None


def _urllib_fetch(api_url: str) -> Optional[str]:
    req = urllib.request.Request(
        api_url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; TGDriveBot/1.0)"},
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        if 200 <= resp.status < 300:
            return resp.read().decode("utf-8", errors="replace")
    return None


async def shorten_url(long_url: str) -> str:
    """
    Converts a long URL using the configured URL shortener API.
    Always falls back cleanly to the original URL if not configured or on error.
    Never logs SHORTENER_API.
    """
    if not long_url or not _is_safe_http_url(long_url):
        return long_url

    api_url = _build_api_url(long_url)
    if not api_url:
        return long_url

    host = get_shortener_host()
    try:
        raw_body = None
        if aiohttp:
            async with aiohttp.ClientSession(
                headers={"User-Agent": "Mozilla/5.0 (compatible; TGDriveBot/1.0)"}
            ) as session:
                async with session.get(
                    api_url,
                    timeout=aiohttp.ClientTimeout(total=8),
                    allow_redirects=False,
                ) as response:
                    if 200 <= response.status < 300:
                        raw_body = await response.text()
                    else:
                        logger.warning(f"Shortener ({host}) returned HTTP {response.status}; using original link.")
                        return long_url
        else:
            raw_body = await asyncio.to_thread(_urllib_fetch, api_url)

        short = _extract_short_url(raw_body or "")
        if short and _is_safe_http_url(short):
            return short

        logger.warning(f"Shortener ({host}) response did not include a valid shortened URL; using original link.")
        return long_url
    except Exception as err:
        # Log error type and host only to avoid leaking API query credentials
        logger.warning(f"Shortener ({host}) request failed ({type(err).__name__}); using original link.")
        return long_url
