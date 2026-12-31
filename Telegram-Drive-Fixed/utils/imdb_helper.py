import html
import re
import urllib.parse
import urllib.request
import json
import asyncio
from typing import Optional, Dict, Any
import config
from utils.logger import Logger

logger = Logger(__name__)

# Try importing aiohttp, fallback to urllib if not installed
try:
    import aiohttp
except ImportError:
    aiohttp = None

# Common video file extensions
VIDEO_EXTENSIONS = {
    ".mp4", ".mkv", ".webm", ".mov", ".avi", ".flv", ".wmv", ".m4v", ".ts", ".3gp", ".ogv"
}

_CHANNEL_JUNK_RE = re.compile(
    r'\b('
    r'movietimecinema|mkvcinemas|vegamovies|filmyzilla|filmywap|cinevood|bolly4u|'
    r'hdhub4u|katmoviehd|olamovies|tamilrockers|tamilblasters|tamilmv|isaimini|'
    r'moviesda|kuttymovies|jiorockers|sdmoviespoint|9xmovies|pagalmovies|worldfree4u|'
    r'yts|rarbg|psa|pahe|tgx|galaxy|eztv|ettv|aac5|dd5|esubs|msubs|hcsub|'
    r'1xbet|telegram|join|channel|fullmovie|movie|series|complete|repack|remux|'
    r'proper|unrated|extended|uncut|dubbed|org|original|amzn|nf|dsnp|hotstar|zee5|'
    r'sonyliv|jiocinema|mxplayer|voot|altbalaji|ullu|aha|sunnxt|erosnow|hoichoi'
    r')\b',
    flags=re.IGNORECASE,
)


def extract_episode_info(raw_name: str) -> tuple[str, int]:
    """
    Detects season/episode marker (e.g. S06E13, E13, EP13, Episode 13) for series batching & sorting.
    Returns (label, sort_order).
    """
    name = (raw_name or "")
    for ext in VIDEO_EXTENSIONS:
        if name.lower().endswith(ext):
            name = name[:-len(ext)]
            break
    se = re.search(r'\b[sS](\d{1,2})[\s._-]*[eE][pP]?[\s._-]*(\d{1,3})\b', name)
    if se:
        s_num, e_num = int(se.group(1)), int(se.group(2))
        return f"S{s_num:02d}E{e_num:02d}", s_num * 10000 + e_num
    ep = re.search(r'\b(?:ep(?:isode)?[\s._-]*|e)(\d{1,3})\b', name, flags=re.IGNORECASE)
    if ep:
        e_num = int(ep.group(1))
        if 0 < e_num < 999:
            return f"E{e_num:02d}", e_num
    return "", 0


def clean_movie_title(raw_name: str) -> tuple[str, Optional[str]]:
    """
    Cleans messy video/series filenames like:
    'Inception.2010.1080p.BluRay.x264.AAC5.1-[YTS.MX].mp4' -> ('Inception', '2010')
    'Htgawm E13 MovieTimeCinema.mkv' -> ('Htgawm', None)
    """
    name = raw_name or ""
    for ext in VIDEO_EXTENSIONS:
        if name.lower().endswith(ext):
            name = name[:-len(ext)]
            break

    # Remove @usernames and URLs first
    name = re.sub(r'https?://\S+|www\.\S+', ' ', name, flags=re.IGNORECASE)
    name = re.sub(r'@[\w_]+', ' ', name)

    # Remove bracketed tags like [YTS.MX], (MovieTimeCinema), empty ()
    name = re.sub(r'\[.*?\]', ' ', name)
    name = re.sub(r'\(\s*\)', ' ', name)

    # Replace dots, underscores, plus, pipes, slashes with spaces
    name = re.sub(r'[\._\+|/]+', ' ', name)

    # Extract 4-digit year (1920-2099)
    year = None
    year_match = re.search(r'\b(19\d{2}|20\d{2})\b', name)
    if year_match:
        year = year_match.group(1)
        # Keep text before year when it's meaningful
        before = name[:year_match.start()].strip()
        if len(before) >= 2:
            name = before

    # If a season/episode marker appears (e.g. S06E13, E13, EP 13, Season 6), cut trailing junk after it
    se_match = re.search(
        r'\b(?:s\d{1,2}[\s-]*e[p]?\s*\d{1,3}|season\s*\d{1,2}|ep(?:isode)?\s*\d{1,3}|e\d{1,3})\b',
        name,
        flags=re.IGNORECASE,
    )
    if se_match:
        before_se = name[:se_match.start()].strip()
        if len(before_se) >= 2:
            name = before_se

    # Remove quality, codecs, resolutions, release groups and languages
    junk_patterns = [
        r'\b(2160p|1440p|1080p|720p|480p|360p|4k|uhd|fhd|hd|sd|cam|camrip|hdrip|web-dl|webrip|web|bluray|brrip|dvdrip|hdtv|hdtc|hdts|predvd)\b',
        r'\b(x264|x265|hevc|h264|h265|10bit|8bit|aac|ac3|eac3|dts|ddp5|ddp|atmos|mp3|av1|vp9|xvid)\b',
        r'\b(hindi|english|tamil|telugu|malayalam|kannada|bengali|punjabi|marathi|spanish|korean|japanese|dual audio|multi audio|multi|dual|sub|esub|hin|eng|tam|tel|mal|kan)\b',
        r'\(.*?\)',
        r'\b(s\d{1,2}e\d{1,2}|s\d{1,2}|ep?\s*\d{1,3}|season\s*\d+|episode\s*\d+|part\s*\d+|vol\s*\d+)\b',
    ]

    for pattern in junk_patterns:
        name = re.sub(pattern, ' ', name, flags=re.IGNORECASE)

    # Remove common channel / release site names
    name = _CHANNEL_JUNK_RE.sub(' ', name)

    # Clean whitespace and trailing symbols
    name = re.sub(r'[^a-zA-Z0-9\s\'-]', ' ', name)
    name = re.sub(r'\s*-\s*$', '', name)
    name = ' '.join(name.split()).strip(" -'")

    return name, year


def get_batch_match_key(raw_name: str) -> str:
    """Normalized base key so qualities (480p/720p/1080p) and episodes (E12/E13/E14) group into ONE post."""
    clean_title, _ = clean_movie_title(raw_name)
    base = (clean_title or raw_name or "").lower()
    base = re.sub(r'[^a-z0-9\s]', ' ', base)
    tokens = [t for t in base.split() if t and len(t) > 0]
    if not tokens:
        return "untitled"
    # Keep first 3 meaningful tokens to tolerate trailing site/rip tags
    return " ".join(tokens[:3])

def _urllib_get_json(url: str, headers: dict = None) -> Optional[dict]:
    """Helper for synchronous HTTP GET using urllib"""
    try:
        req = urllib.request.Request(url, headers=headers or {"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as response:
            if response.status == 200:
                return json.loads(response.read().decode("utf-8"))
    except Exception as e:
        logger.warning(f"urllib request failed for {url}: {e}")
    return None

async def fetch_omdb_details(title: str, year: Optional[str] = None, api_key: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Fetches full movie metadata from OMDb API using API Key"""
    if not api_key:
        return None

    url = f"https://www.omdbapi.com/?apikey={api_key}&t={urllib.parse.quote(title)}"
    if year:
        url += f"&y={year}"

    try:
        if aiohttp:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=8)) as response:
                    if response.status == 200:
                        data = await response.json()
                        if data.get("Response") == "True":
                            return data
                        elif year:
                            # Retry without year
                            url_no_year = f"https://www.omdbapi.com/?apikey={api_key}&t={urllib.parse.quote(title)}"
                            async with session.get(url_no_year, timeout=aiohttp.ClientTimeout(total=8)) as retry_resp:
                                if retry_resp.status == 200:
                                    retry_data = await retry_resp.json()
                                    if retry_data.get("Response") == "True":
                                        return retry_data
        else:
            data = await asyncio.to_thread(_urllib_get_json, url)
            if data and data.get("Response") == "True":
                return data
            elif year:
                url_no_year = f"https://www.omdbapi.com/?apikey={api_key}&t={urllib.parse.quote(title)}"
                retry_data = await asyncio.to_thread(_urllib_get_json, url_no_year)
                if retry_data and retry_data.get("Response") == "True":
                    return retry_data
    except Exception as e:
        logger.error(f"Error fetching from OMDb: {e}")
    return None

async def fetch_imdb_public_suggestion(title: str) -> Optional[Dict[str, Any]]:
    """
    Fallback: Uses IMDb's official public suggestion API (no API key needed!)
    Returns basic title, year, actors, and official IMDb poster.
    """
    try:
        clean_q = re.sub(r'[^a-zA-Z0-9]', '_', title.lower().strip())
        if not clean_q:
            return None
        url = f"https://v3.sg.media-imdb.com/suggestion/x/{clean_q}.json"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36"
        }

        if aiohttp:
            async with aiohttp.ClientSession(headers=headers) as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=6)) as response:
                    if response.status == 200:
                        data = await response.json()
                        results = data.get("d", [])
                        if results:
                            item = results[0]
                            poster_url = item.get("i", {}).get("imageUrl") if isinstance(item.get("i"), dict) else None
                            return {
                                "Title": item.get("l", title),
                                "Year": str(item.get("y", "")),
                                "Actors": item.get("s", "N/A"),
                                "imdbID": item.get("id", ""),
                                "Poster": poster_url if poster_url else "N/A",
                                "Type": item.get("qid", "movie"),
                                "fallback": True
                            }
        else:
            data = await asyncio.to_thread(_urllib_get_json, url, headers)
            if data:
                results = data.get("d", [])
                if results:
                    item = results[0]
                    poster_url = item.get("i", {}).get("imageUrl") if isinstance(item.get("i"), dict) else None
                    return {
                        "Title": item.get("l", title),
                        "Year": str(item.get("y", "")),
                        "Actors": item.get("s", "N/A"),
                        "imdbID": item.get("id", ""),
                        "Poster": poster_url if poster_url else "N/A",
                        "Type": item.get("qid", "movie"),
                        "fallback": True
                    }
    except Exception as e:
        logger.warning(f"IMDb public suggestion fallback failed: {e}")
    return None

async def get_imdb_info(file_name: str, caption_hint: str = "") -> Optional[Dict[str, Any]]:
    """
    Main function to get IMDb information for a given filename (with optional caption fallback).
    Tries cleaned filename, caption first line, and shorter word prefixes so posters are found reliably.
    """
    candidates = []
    clean_title, year = clean_movie_title(file_name)
    if clean_title and len(clean_title) >= 2:
        candidates.append((clean_title, year))
        words = clean_title.split()
        if len(words) > 3:
            candidates.append((" ".join(words[:3]), year))
        if len(words) > 2:
            candidates.append((" ".join(words[:2]), year))

    if caption_hint:
        first_line = (caption_hint.strip().splitlines()[0] if caption_hint.strip() else "").strip()
        if first_line:
            cap_title, cap_year = clean_movie_title(first_line)
            if cap_title and len(cap_title) >= 2 and all(c[0].lower() != cap_title.lower() for c in candidates):
                candidates.append((cap_title, cap_year or year))

    if not candidates:
        return None

    api_key = getattr(config, "IMDB_API_KEY", "") or getattr(config, "OMDB_API_KEY", "")
    data = None
    best_title = candidates[0][0]
    best_year = candidates[0][1]

    for q_title, q_year in candidates:
        if api_key:
            data = await fetch_omdb_details(q_title, q_year, api_key)
        if not data:
            data = await fetch_imdb_public_suggestion(q_title)
        if data:
            best_title, best_year = q_title, q_year
            break

    if not data:
        return None

    clean_title, year = best_title, best_year

    poster = data.get("Poster")
    if poster in ("N/A", None, ""):
        poster = None

    imdb_id = data.get("imdbID")
    imdb_url = f"https://www.imdb.com/title/{imdb_id}/" if imdb_id else None

    return {
        "title": data.get("Title", clean_title),
        "year": data.get("Year", year or "N/A"),
        "released": data.get("Released", "N/A"),
        "rating": data.get("imdbRating", "N/A"),
        "genre": data.get("Genre", "N/A"),
        "runtime": data.get("Runtime", "N/A"),
        "language": data.get("Language", "N/A"),
        "director": data.get("Director", "N/A"),
        "actors": data.get("Actors", "N/A"),
        "plot": data.get("Plot", "N/A"),
        "poster": poster,
        "imdb_id": imdb_id,
        "imdb_url": imdb_url,
        "is_fallback": data.get("fallback", False),
    }


def extract_media_details(file_name: str, imdb_info: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Detects resolution (480p/720p/1080p/4K), source quality (HDRip/WEB-DL/BluRay/HQ-HDTC),
    and audio language(s) from a movie filename.
    """
    lower = (file_name or "").lower()

    # 1. Resolution detection & sort order
    res_rules = [
        (r'\b(2160p|4k|uhd)\b', "2160p", 2160),
        (r'\b1440p\b', "1440p", 1440),
        (r'\b(1080p|fhd)\b', "1080p", 1080),
        (r'\b720p\b', "720p", 720),
        (r'\b480p\b', "480p", 480),
        (r'\b360p\b', "360p", 360),
    ]
    resolution = "HD"
    resolution_order = 9999
    for pattern, label, order in res_rules:
        if re.search(pattern, lower):
            resolution = label
            resolution_order = order
            break

    # 2. Source / Rip quality detection
    quality_rules = [
        (r'\bhq[\s._-]*hdtc\b', "HQ-HDTC"),
        (r'\bpre[\s._-]*dvd\b', "PreDVD"),
        (r'\bweb[\s._-]*dl\b', "WEB-DL"),
        (r'\bweb[\s._-]*rip\b', "WEBRip"),
        (r'\bblu[\s._-]*ray\b', "BluRay"),
        (r'\bbr[\s._-]*rip\b', "BRRip"),
        (r'\bhd[\s._-]*rip\b', "HDRip"),
        (r'\bdvd[\s._-]*rip\b', "DVDRip"),
        (r'\bhd[\s._-]*tc\b', "HDTC"),
        (r'\bhd[\s._-]*ts\b', "HDTS"),
        (r'\bhd[\s._-]*tv\b', "HDTV"),
        (r'\bcam[\s._-]*rip\b|\bcam\b', "CAMRip"),
    ]
    source_quality = ""
    for pattern, label in quality_rules:
        if re.search(pattern, lower):
            source_quality = label
            break

    # 3. Audio / Language detection
    lang_map = [
        (r'\bmulti[\s._-]*audio\b', "Multi Audio"),
        (r'\bdual[\s._-]*audio\b', "Dual Audio"),
        (r'\bhindi\b|\bhin\b', "Hindi"),
        (r'\benglish\b|\beng\b', "English"),
        (r'\btamil\b|\btam\b', "Tamil"),
        (r'\btelugu\b|\btel\b', "Telugu"),
        (r'\bmalayalam\b|\bmal\b', "Malayalam"),
        (r'\bkannada\b|\bkan\b', "Kannada"),
        (r'\bbengali\b|\bben\b', "Bengali"),
        (r'\bpunjabi\b|\bpun\b', "Punjabi"),
        (r'\bmarathi\b|\bmar\b', "Marathi"),
        (r'\bspanish\b|\bspa\b', "Spanish"),
        (r'\bkorean\b|\bkor\b', "Korean"),
        (r'\bjapanese\b|\bjap\b|\bjpn\b', "Japanese"),
    ]
    detected_langs = []
    for pattern, label in lang_map:
        if re.search(pattern, lower) and label not in detected_langs:
            detected_langs.append(label)

    if detected_langs:
        audio = " + ".join(detected_langs)
    elif imdb_info and imdb_info.get("language") and imdb_info.get("language") != "N/A":
        audio = str(imdb_info["language"])
    else:
        audio = "Original"

    ep_label, ep_order = extract_episode_info(file_name)

    return {
        "resolution": resolution,
        "resolution_order": resolution_order,
        "source_quality": source_quality or "HDRip",
        "audio": audio,
        "episode": ep_label,
        "episode_order": ep_order,
    }


_YEAR_TOKEN_RE = re.compile(r"(?<!\d)(19\d{2}|20\d{2})(?!\d|x|X)")


def extract_years_from_text(text: str) -> set:
    if not text:
        return set()
    return set(_YEAR_TOKEN_RE.findall(str(text)))


def matches_year_filter(file_name: str, caption: str = "", allowed_years=None) -> bool:
    """Returns True if allowed_years is empty OR filename/caption contains at least one allowed 4-digit year."""
    if not allowed_years:
        return True
    allowed = {str(y).strip() for y in allowed_years if str(y).strip()}
    if not allowed:
        return True
    found = extract_years_from_text(file_name)
    if found & allowed:
        return True
    if caption:
        found_cap = extract_years_from_text(caption)
        if found_cap & allowed:
            return True
    return False


def infer_movie_resolution(current_res: str, file_size: int = 0, video_height: int = 0) -> tuple[str, int]:
    """Infers crisp 480p/720p/1080p label from video height or file size when filename omits resolution."""
    res = str(current_res or "").strip()
    if res and res.upper() != "HD":
        order_map = {"360p": 360, "480p": 480, "720p": 720, "1080p": 1080, "2160p": 2160, "4K": 2160}
        return res, order_map.get(res, 999)
    try:
        h = int(video_height or 0)
    except (TypeError, ValueError):
        h = 0
    if h >= 900:
        return "1080p", 1080
    if h >= 600:
        return "720p", 720
    if h >= 360:
        return "480p", 480
    try:
        sz = int(file_size or 0)
    except (TypeError, ValueError):
        sz = 0
    if sz > 0:
        mb = sz / (1024 * 1024)
        if mb >= 1800:
            return "1080p", 1080
        if mb >= 750:
            return "720p", 720
        return "480p", 480
    return "HD", 999


def _to_bold_display(text: str) -> str:
    """Keeps tight natural character spacing (no ugly full-width gaps) while preserving clean uppercase labels."""
    return str(text or "").strip()


def _format_quality_size_display(label: str, size_str: str) -> str:
    clean_label = _to_bold_display(label)
    if size_str:
        return f"🍿 **{clean_label} ({size_str})** 🎥 👇"
    return f"🍿 **{clean_label}** 🎥 👇"


def _format_quality_size_display_html(escaped_label: str, escaped_size: str) -> str:
    clean_label = _to_bold_display(escaped_label)
    if escaped_size:
        return f"🍿 <b>{clean_label} ({escaped_size})</b> 🎥 👇"
    return f"🍿 <b>{clean_label}</b> 🎥 👇"


def format_movie_batch_caption(
    title: str,
    release_date: str,
    quality: str,
    audio: str,
    entries: list,
    how_to_download_url: str = "",
    rating: str = "",
    imdb_url: str = "",
    comment_url: str = "",
    shorten_link_type: str = "stream",
    include_header: bool = True,
    include_links: bool = True,
) -> str:
    """
    Formats a clean movie post with NO #New_File_Added header and NO inline buttons.
    IMDb rating and IMDb Info link are shown cleanly inside the caption text.
    """
    lines = []

    if include_header:
        lines.append(f"👷 **Name:** {title}")
        if release_date and release_date != "N/A":
            lines.append(f"📅 **Release Date:** {release_date}")
        if quality:
            lines.append(f"🌳 **Quality:** {quality}")
        if audio:
            lines.append(f"🍁 **Audio:** {audio}")
        if rating and rating != "N/A":
            lines.append(f"⭐ **IMDb Rating:** {rating}/10")
        if imdb_url and imdb_url.startswith(("http://", "https://")):
            lines.append(f"🍿 **IMDb Info:** {imdb_url}")

    if include_links:
        if lines:
            lines.append("")
        lines.append("🔰 **All Available Links** 👇")
        lines.append("")

        for item in entries:
            label = item.get("quality_label") or item.get("resolution") or "HD"
            size_str = (item.get("size_str") or "").strip()
            lines.append(_format_quality_size_display(label, size_str))

            if shorten_link_type == "both":
                if item.get("short_stream_url"):
                    lines.append(f"🎬 **Play / Download:** {item['short_stream_url']}")
                if item.get("short_download_url"):
                    lines.append(f"📥 **Direct Download:** {item['short_download_url']}")
            elif shorten_link_type == "download":
                lines.append(item.get("short_download_url") or item.get("short_stream_url") or "")
            else:
                lines.append(item.get("short_stream_url") or item.get("short_download_url") or "")

            lines.append("")

        clean_howto = (how_to_download_url or "").strip()
        is_placeholder_howto = "yourchannel" in clean_howto.lower()
        clean_comment = (comment_url or "").strip()
        is_placeholder_comment = "your-app.koyeb.app" in clean_comment.lower() or "your-real-app.koyeb.app" in clean_comment.lower()

        show_howto = bool(clean_howto and not is_placeholder_howto and clean_howto.startswith(("http://", "https://")))
        show_comment = bool(clean_comment and not is_placeholder_comment and clean_comment.startswith(("http://", "https://")))

        if show_howto or show_comment:
            lines.append("━━━━━━━━━━━━━━")
        if show_howto:
            lines.append("❓ **How to Download** 👇")
            lines.append(clean_howto)
        if show_comment:
            if show_howto:
                lines.append("")
            lines.append("💬 **Comment / Request:**")
            lines.append(clean_comment)

    return "\n".join(lines).strip()


def format_movie_batch_caption_html(
    title: str,
    release_date: str,
    quality: str,
    audio: str,
    entries: list,
    how_to_download_url: str = "",
    rating: str = "",
    imdb_url: str = "",
    comment_url: str = "",
    shorten_link_type: str = "stream",
    include_header: bool = True,
    include_links: bool = True,
) -> str:
    """
    HTML version of the clean movie post (ParseMode.HTML) so bold quality labels
    like <b>720p (1.30 GB) LINK</b> render crisply in every Telegram client and
    movie titles containing '_', '*', '[', ']' never break formatting.
    """
    lines = []

    def _safe_url(u: str) -> str:
        clean = (u or "").strip()
        if not clean.startswith(("http://", "https://")):
            return ""
        return html.escape(clean, quote=True)

    if include_header:
        lines.append(f"👷 <b>Name:</b> <b>{html.escape(str(title))}</b>")
        if release_date and release_date != "N/A":
            lines.append(f"📅 <b>Release Date:</b> {html.escape(str(release_date))}")
        if quality:
            lines.append(f"🌳 <b>Quality:</b> {html.escape(str(quality))}")
        if audio:
            lines.append(f"🍁 <b>Audio:</b> {html.escape(str(audio))}")
        if rating and rating != "N/A":
            lines.append(f"⭐ <b>IMDb Rating:</b> {html.escape(str(rating))}/10")
        safe_imdb = _safe_url(imdb_url)
        if safe_imdb:
            lines.append(f"🍿 <b>IMDb Info:</b> {safe_imdb}")

    if include_links:
        if lines:
            lines.append("")
        lines.append("🔰 <b>All Available Links</b> 👇")
        lines.append("")

        for item in entries:
            label = html.escape(str(item.get("quality_label") or item.get("resolution") or "HD"))
            size_str = html.escape(str(item.get("size_str") or "").strip())
            lines.append(_format_quality_size_display_html(label, size_str))

            if shorten_link_type == "both":
                s_u = _safe_url(item.get("short_stream_url", ""))
                d_u = _safe_url(item.get("short_download_url", ""))
                if s_u:
                    lines.append(f"🎬 <b>Play / Download:</b> {s_u}")
                if d_u:
                    lines.append(f"📥 <b>Direct Download:</b> {d_u}")
            elif shorten_link_type == "download":
                u = _safe_url(item.get("short_download_url") or item.get("short_stream_url") or "")
                if u:
                    lines.append(u)
            else:
                u = _safe_url(item.get("short_stream_url") or item.get("short_download_url") or "")
                if u:
                    lines.append(u)

            lines.append("")

        clean_howto = (how_to_download_url or "").strip()
        is_placeholder_howto = "yourchannel" in clean_howto.lower()
        clean_comment = (comment_url or "").strip()
        is_placeholder_comment = "your-app.koyeb.app" in clean_comment.lower() or "your-real-app.koyeb.app" in clean_comment.lower()

        safe_howto = _safe_url(clean_howto) if (clean_howto and not is_placeholder_howto) else ""
        safe_comment = _safe_url(clean_comment) if (clean_comment and not is_placeholder_comment) else ""

        if safe_howto or safe_comment:
            lines.append("━━━━━━━━━━━━━━")
        if safe_howto:
            lines.append("❓ <b>How to Download</b> 👇")
            lines.append(safe_howto)
        if safe_comment:
            if safe_howto:
                lines.append("")
            lines.append("💬 <b>Comment / Request:</b>")
            lines.append(safe_comment)

    return "\n".join(lines).strip()


def format_imdb_caption(imdb_info: Dict[str, Any], file_name: str, file_size_str: str, 
                        download_url: str = "", stream_url: str = "", folder_name: str = "") -> str:
    """Formats a beautiful Telegram caption with IMDb and file details."""
    title = imdb_info.get("title")
    year = imdb_info.get("year", "")
    year_str = f" ({year})" if year and year != "N/A" else ""
    rating = imdb_info.get("rating", "N/A")
    genre = imdb_info.get("genre", "N/A")
    runtime = imdb_info.get("runtime", "N/A")
    actors = imdb_info.get("actors", "N/A")
    plot = imdb_info.get("plot", "N/A")
    director = imdb_info.get("director", "N/A")
    language = imdb_info.get("language", "N/A")

    lines = [
        f"🎬 **{title}{year_str}**",
        "━━━━━━━━━━━━━━━━━━━━━━",
    ]

    if rating != "N/A":
        lines.append(f"⭐ **IMDb Rating:** `{rating}/10`")
    if genre != "N/A":
        lines.append(f"🎭 **Genre:** `{genre}`")
    if runtime != "N/A":
        lines.append(f"⏳ **Runtime:** `{runtime}`")
    if language != "N/A":
        lines.append(f"🗣 **Language:** `{language}`")
    if director != "N/A":
        lines.append(f"🎬 **Director:** `{director}`")
    if actors != "N/A":
        lines.append(f"🌟 **Cast:** `{actors[:60]}`")

    if plot != "N/A" and len(plot) > 10:
        short_plot = (plot[:137] + "...") if len(plot) > 140 else plot
        lines.append(f"\n📖 **Plot:** _{short_plot}_")

    lines.append("\n📁 **File Details:**")
    lines.append(f"📄 **Name:** `{file_name}`")
    lines.append(f"💾 **Size:** `{file_size_str}`")
    if folder_name:
        lines.append(f"📂 **Folder:** `{folder_name}`")

    if download_url:
        lines.append(f"\n⚡ **Direct Download Link:**\n`{download_url}`")
    if stream_url:
        lines.append(f"\n🎬 **Online Stream Link:**\n`{stream_url}`")

    return "\n".join(lines)
