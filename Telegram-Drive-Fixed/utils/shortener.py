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


_PLACEHOLDER_MARKERS = (
    "your_shortener_api_key",
    "your-api-key",
    "your_api_key",
    "your-shortener",
)

_BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
}


def is_placeholder_value(val: str) -> bool:
    low = (val or "").strip().lower()
    if not low:
        return True
    return any(m in low for m in _PLACEHOLDER_MARKERS)


def is_shortener_configured() -> bool:
    raw_url = getattr(config, "SHORTENER_URL", "").strip()
    api_key = getattr(config, "SHORTENER_API", "").strip()
    if not raw_url or not api_key or is_placeholder_value(api_key) or is_placeholder_value(raw_url):
        return False
    check_url = raw_url if raw_url.startswith(("http://", "https://")) else f"https://{raw_url}"
    check_url = check_url.replace("{api}", "key").replace("{url}", "https://example.com")
    return _is_safe_http_url(check_url)


def get_shortener_host() -> str:
    raw_url = getattr(config, "SHORTENER_URL", "").strip()
    if not raw_url:
        return ""
    check_url = raw_url if raw_url.startswith(("http://", "https://")) else f"https://{raw_url}"
    parsed = urllib.parse.urlparse(check_url)
    return parsed.hostname or ""


def _build_api_url(long_url: str, force_text: bool = False) -> Optional[str]:
    raw_url = getattr(config, "SHORTENER_URL", "").strip()
    api_key = getattr(config, "SHORTENER_API", "").strip()
    if not raw_url or not api_key or is_placeholder_value(api_key) or is_placeholder_value(raw_url):
        return None

    if not raw_url.startswith(("http://", "https://")):
        raw_url = f"https://{raw_url}"

    encoded_target = urllib.parse.quote(long_url, safe="")
    encoded_key = urllib.parse.quote(api_key, safe="")

    if "{url}" in raw_url or "{api}" in raw_url:
        candidate = raw_url.replace("{api}", encoded_key).replace("{url}", encoded_target)
        if force_text and "format=" not in candidate.lower():
            sep = "&" if "?" in candidate else "?"
            candidate = f"{candidate}{sep}format=text"
    else:
        parsed = urllib.parse.urlparse(raw_url)
        # If user supplied only domain (e.g. https://arolinks.com or arolinks.com/), auto-append /api
        path_val = parsed.path or ""
        if path_val in ("", "/"):
            parsed = parsed._replace(path="/api")
        query_params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        host_low = (parsed.hostname or "").lower()
        path_low = (parsed.path or "").lower()
        # Shareus easy_api expects key= & link=
        if "shareus" in host_low and "easy_api" in path_low:
            query_params["key"] = [api_key]
            query_params["link"] = [long_url]
        else:
            query_params["api"] = [api_key]
            query_params["url"] = [long_url]
            if force_text:
                query_params["format"] = ["text"]
        new_query = urllib.parse.urlencode(query_params, doseq=True)
        candidate = urllib.parse.urlunparse(parsed._replace(query=new_query))

    if not _is_safe_http_url(candidate):
        logger.warning("Shortener URL failed safety validation; skipping shortening.")
        return None

    return candidate


_SHORT_URL_KEYS = (
    "shortenedUrl",
    "shortUrl",
    "shorturl",
    "short_url",
    "shortLink",
    "short_link",
    "shortlink",
    "link",
    "url",
    "short",
    "result",
    "response",
)


def _extract_short_url(raw_text: str) -> Optional[str]:
    text = (raw_text or "").lstrip("\ufeff").strip()
    if not text:
        return None

    # Try JSON first (standard GPlinks / Droplink / Arolinks / ModijiURL / Shrtfly response)
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            # Direct top-level keys
            for key in _SHORT_URL_KEYS:
                val = data.get(key)
                if isinstance(val, str):
                    clean_val = val.strip()
                    if clean_val.startswith(("http://", "https://")) and " " not in clean_val:
                        return clean_val
            # Nested dict containers (e.g. data.shortenedUrl, result.link)
            for container_key in ("data", "result", "response"):
                nested = data.get(container_key)
                if isinstance(nested, dict):
                    for key in _SHORT_URL_KEYS:
                        val = nested.get(key)
                        if isinstance(val, str):
                            clean_val = val.strip()
                            if clean_val.startswith(("http://", "https://")) and " " not in clean_val:
                                return clean_val
        elif isinstance(data, str):
            clean_val = data.strip()
            if clean_val.startswith(("http://", "https://")) and " " not in clean_val:
                return clean_val
        return None
    except json.JSONDecodeError:
        pass

    # Fallback: plain-text URL response (e.g. Shareus easy_api, format=text)
    if text.startswith(("http://", "https://")) and " " not in text and "\n" not in text and "<" not in text:
        return text

    # Fallback: extract first line if plain text URL followed by newline/whitespace
    first_line = text.splitlines()[0].strip()
    if first_line.startswith(("http://", "https://")) and " " not in first_line and "<" not in first_line:
        return first_line

    return None


def _diagnose_bad_response(raw_text: str, content_type: str, api_key: str) -> str:
    text = (raw_text or "").lstrip("\ufeff").strip()
    if not text:
        return "empty response body"
    low = text[:400].lower()
    if "html" in (content_type or "").lower() or low.startswith(("<!doctype", "<html", "<head", "<body", "<script")):
        if "cloudflare" in low or "cf-browser" in low or "just a moment" in low:
            return "Cloudflare challenge HTML returned"
        return "HTML page returned (ensure SHORTENER_URL ends with /api)"
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            for err_key in ("message", "msg", "error", "status_message", "description"):
                val = parsed.get(err_key)
                if val:
                    if isinstance(val, list):
                        m = ", ".join(str(x) for x in val)
                    elif isinstance(val, dict):
                        m = str(val.get("message") or val.get("error") or list(val.keys()))
                    else:
                        m = str(val)
                    if api_key and api_key in m:
                        m = m.replace(api_key, "***")
                    return m[:100]
            keys = ", ".join(sorted(str(k) for k in parsed.keys())[:6])
            return f"no shortened URL in JSON (keys: {keys})"
    except Exception:
        pass
    return f"unexpected response format ({content_type or 'unknown'})"


def _urllib_fetch(api_url: str) -> tuple[int, Optional[str], str]:
    current = api_url
    for _ in range(4):
        if not _is_safe_http_url(current):
            return 0, None, ""
        req = urllib.request.Request(current, headers=_BROWSER_HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                ctype = resp.headers.get("Content-Type", "")
                return resp.status, resp.read().decode("utf-8", errors="replace"), ctype
        except urllib.error.HTTPError as http_err:
            if http_err.code in (301, 302, 303, 307, 308):
                loc = http_err.headers.get("Location")
                if loc:
                    current = urllib.parse.urljoin(current, loc)
                    continue
            return http_err.code, None, ""
    return 0, None, ""


async def _fetch_shortener_raw(api_url: str) -> tuple[int, Optional[str], str, Optional[str]]:
    """Returns (status_code, raw_body, content_type, error_reason)."""
    if aiohttp:
        current = api_url
        async with aiohttp.ClientSession(headers=_BROWSER_HEADERS) as session:
            for _ in range(4):
                if not _is_safe_http_url(current):
                    return 0, None, "", "redirect target blocked for safety"
                async with session.get(
                    current,
                    timeout=aiohttp.ClientTimeout(total=12),
                    allow_redirects=False,
                ) as response:
                    status_code = response.status
                    ctype = response.headers.get("Content-Type", "")
                    if status_code in (301, 302, 303, 307, 308):
                        loc = response.headers.get("Location")
                        if loc:
                            current = urllib.parse.urljoin(current, loc)
                            continue
                        return status_code, None, ctype, f"HTTP {status_code} redirect without Location"
                    raw_body = await response.text() if 200 <= status_code < 300 else None
                    return status_code, raw_body, ctype, None
        return 0, None, "", "too many redirects"
    status_code, raw_body, ctype = await asyncio.to_thread(_urllib_fetch, api_url)
    return status_code, raw_body, ctype, None


async def shorten_url_with_status(long_url: str) -> tuple[str, bool, str]:
    """
    Converts a long URL using the configured URL shortener API.
    Returns (resulting_url, ok, reason_code). Never logs or returns SHORTENER_API.
    """
    if not long_url or not _is_safe_http_url(long_url):
        return long_url, False, "target URL is invalid or private (check WEBSITE_URL)"

    raw_url = getattr(config, "SHORTENER_URL", "").strip()
    api_key = getattr(config, "SHORTENER_API", "").strip()
    if not raw_url or not api_key:
        return long_url, False, "SHORTENER_URL or SHORTENER_API not set"
    if is_placeholder_value(api_key) or is_placeholder_value(raw_url):
        return long_url, False, "replace placeholder SHORTENER_URL / SHORTENER_API with real values"

    host = get_shortener_host()
    try:
        # Attempt 1: default JSON response; Attempt 2 (fallback): format=text (supported by Arolinks/GPlinks clones)
        attempts = [False]
        if "format=" not in raw_url.lower() and "shareus" not in raw_url.lower():
            attempts.append(True)

        last_err = "no shortened URL in response"
        for use_text_mode in attempts:
            api_url = _build_api_url(long_url, force_text=use_text_mode)
            if not api_url:
                return long_url, False, "invalid SHORTENER_URL"

            status_code, raw_body, ctype, fetch_err = await _fetch_shortener_raw(api_url)
            if fetch_err:
                return long_url, False, fetch_err

            if not (200 <= status_code < 300):
                last_err = f"HTTP {status_code}"
                if not use_text_mode and len(attempts) > 1:
                    continue
                logger.warning(f"Shortener ({host}) returned HTTP {status_code}; using original link.")
                return long_url, False, f"{host} returned HTTP {status_code}"

            short = _extract_short_url(raw_body or "")
            if short and _is_safe_http_url(short):
                return short, True, "ok"

            last_err = _diagnose_bad_response(raw_body or "", ctype, api_key)
            # If the JSON returned a clear API error (like invalid key/alias), no need to retry with format=text
            if "invalid" in last_err.lower() or "unauthorized" in last_err.lower() or "cloudflare" in last_err.lower():
                break

        logger.warning(f"Shortener ({host}) failed: {last_err}")
        return long_url, False, f"{host}: {last_err}"
    except Exception as err:
        logger.warning(f"Shortener ({host}) request failed ({type(err).__name__}); using original link.")
        return long_url, False, f"{host}: {type(err).__name__}"


async def shorten_url(long_url: str) -> str:
    """Backward-compatible wrapper returning the shortened URL (or original URL on fallback)."""
    short, _, _ = await shorten_url_with_status(long_url)
    return short
