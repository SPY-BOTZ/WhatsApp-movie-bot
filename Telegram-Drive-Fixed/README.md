# 🚀 TG Drive - High-Speed Telegram Cloud Drive & Streaming Suite

> **A Complete Google Drive & Streaming Web Platform powered by Telegram Storage, FastAPI, Multi-Bot Engine, Auto IMDb Movie Poster/Rating Integration, Dynamic Admin Management, and Real-Time View Analytics.**

---

## 🌟 Key Features / Mukhy Khasiyat

1. 📂 **Google Drive Clone Web UI:**
   - Full-featured web interface to browse folders, view files, upload, rename, move, delete, and manage trash/bin.
   - Beautiful dark mode modern dashboard.

2. 🎬 **Direct Online Streaming & Fast Download Links:**
   - Instant HTML5 video/audio player (`/stream?path=...`) with seek support, range requests, and high throughput.
   - High-speed direct download link (`/file?path=...`) for any file format.

3. 🤖 **Interactive Telegram Bot Mode:**
   - Send or forward any video, document, photo, or audio directly to your Telegram bot.
   - Bot automatically saves the file to your TG Drive web folder and immediately replies with **Direct Download Link**, **Online Streaming Link**, and **Web Folder Location**!

4. 🍿 **Automatic IMDb Poster & Metadata Fetcher:**
   - When you upload any movie or web series file, the bot automatically cleans the filename, extracts the title & year, and fetches:
     - 🌟 **Official Poster** (sent directly as photo preview)
     - ⭐ **IMDb Rating** (e.g. `8.8/10`)
     - 🎭 **Genres** (Action, Sci-Fi, Drama)
     - ⏳ **Runtime & Duration**
     - 🗣 **Languages & Country**
     - 🎬 **Director & Top Cast**
     - 📖 **Storyline / Plot Synopsis**
     - 🍿 **IMDb.com Direct Web Link Button**
   - Supports both `IMDB_API_KEY` (OMDb API) and free fallback so it always displays rich metadata!
   - Manual `/imdb <title>` command to search any movie anytime.

5. 🛡 **Dynamic Multi-Admin Management System:**
   - Add or remove admins directly via Telegram without restarting your server or editing environment variables!
   - `/addadmin <user_id>`: Add a new admin (or reply to a user's message with `/addadmin`).
   - `/deladmin <user_id>`: Remove an admin (or reply with `/deladmin`).
   - `/admins`: View all Primary Owners (from `TELEGRAM_ADMIN_IDS`) and dynamic bot admins.
   - Admins are persistently saved in `cache/admins.json`.

6. 📊 **Member View Tracking & Real-Time Analytics:**
   - Track how many members viewed/streamed or downloaded each file!
   - View total view counts, top-viewed files, and recent stream access logs (including timestamp, file name, and IP address).
   - Check analytics via Telegram bot (`/stats` or `/views`) or in the Web Dashboard.

7. ⚡ **Multi-Bot Worker Pooling:**
   - Add multiple bot tokens in `BOT_TOKENS` to distribute streaming traffic across multiple worker bots (prevents Telegram rate limits).

8. 🔄 **Automated Telegram Database Backup:**
   - Automatically serializes and backs up your drive metadata to your Telegram storage channel at configurable intervals (`DATABASE_BACKUP_TIME`).
   - Auto-recovers on server restarts.

---

## ⚙️ Environment Variables Guide / Sabhi Settings

Sabhi environment variables ko `.env` file mein ya Koyeb / Heroku / VPS ke Environment Settings mein set karein:

| Variable Name | Required? | Default / Example Value | Description (English & Hindi) |
|---|---|---|---|
| `API_ID` | **Yes** | `12345678` | Telegram API ID from [my.telegram.org](https://my.telegram.org) |
| `API_HASH` | **Yes** | `a1b2c3d4e5f6g7h8...` | Telegram API Hash from [my.telegram.org](https://my.telegram.org) |
| `MAIN_BOT_TOKEN` | **Yes** | `6789012345:AA...` | Bot token for the main interactive Bot Mode (from [@BotFather](https://t.me/BotFather)) |
| `BOT_TOKENS` | **Yes** | `6789012345:AA...,6789012346:BB...` | Comma-separated bot tokens used as download/stream workers |
| `STORAGE_CHANNEL` | **Yes** | `-1001234567890,-1009876543210` | Primary Telegram Store Channel ID(s) — single ya comma-separated multiple IDs supported! (Optional: `EXTRA_STORE_CHANNELS` bhi add kar sakte hain) |
| `EXTRA_STORE_CHANNELS` | Optional | `-1009876543210` | Extra comma-separated store channel IDs for multi-channel `/index all` (zero-copy) |
| `DATABASE_BACKUP_MSG_ID` | **Yes** | `2` | Message ID of the `drive.data` backup document in primary `STORAGE_CHANNEL` (check startup log if changing) |
| `WEBSITE_URL` | **Yes** | `https://your-app.koyeb.app` | Public URL of your deployed website (Play, Direct Download & Comment links isi URL par bante hain) |
| `TELEGRAM_ADMIN_IDS` | Recommended | `123456789,987654321` | Comma-separated Telegram User IDs of Primary Owners who have access to the bot |
| `ADMIN_PASSWORD` | Optional | `admin` | Password for web drive admin panel (default: `admin`) |
| `IMDB_API_KEY` | Recommended | `1a2b3c4d` | OMDb / IMDb API Key for movie posters, ratings & release dates (alias: `OMDB_API_KEY`). Get free at [omdbapi.com](https://www.omdbapi.com/apikey.aspx) |
| `ENABLE_IMDB` | Optional | `True` | `True` to enable automatic IMDb poster & details on video upload, `False` to disable |
| `SHORTENER_URL` | Optional | `https://arolinks.com/api` | URL Shortener API endpoint (supports Arolinks, GPlinks, Droplink, ModijiURL, Shareus, etc. — `/api` auto-appends if omitted) |
| `SHORTENER_API` | Optional | `your_shortener_api_key` | API key/token for your URL shortener service (never share publicly) |
| `SHORTEN_LINK_TYPE` | Optional | `stream` | Which link to shorten in movie posts: `stream` (default — Play + Download page `/stream` after shortener), `download`, or `both` |
| `INITIAL_FILE_VIEWS` | Optional | `40` | Starting view count around ~40 (`36–44`) for newly uploaded/indexed files; real member visits increment normally |
| `HOW_TO_DOWNLOAD_URL` | Optional | `https://t.me/yourchannel/10` | Tutorial/guide link shown at the bottom of movie posts under **How to Download** |
| `MOVIE_BATCH_WAIT` | Optional | `5` | Seconds (1–30) to wait so multiple qualities (`480p`, `720p`, `1080p`) uploaded together are grouped into ONE poster post |
| `POST_CHANNEL` | Optional | `-1001234567890` | Channel ID(s) or `@username` (comma-separated) where every new movie/file post is auto-posted (Bot must be Admin with Post Messages permission!) |
| `COMMENT_CHANNEL` | Optional | `-1001234567890` | Channel ID / `@username` where member comments from `/comment` are delivered (default: falls back to `POST_CHANNEL`, then `STORAGE_CHANNEL`) |
| `INDEX_BATCH_SIZE` | Optional | `200` | Messages fetched per batch during `/index` (50–200, default: `200`) |
| `INDEX_SAVE_INTERVAL` | Optional | `1000` | Atomic `drive.data` save frequency during `/index` (default: every `1000` new files — safe for 100,000+ files) |
| `INDEX_YEAR_FILTER` | Optional | `` (blank = all years) | Optional year filter for `/index`, Store Channel auto-add, and uploads (e.g. `2026` or `2025,2026`). Live-editable via `/year`! |
| `AUTO_DELETE_SECONDS` | Optional | `600` | Auto-delete timer in seconds for files sent via Telegram Bot Download (`/start file_<id>`). `600` = 10 min, `0` = off |
| `STREAM_CONCURRENT_FETCHES` | Optional | `8` | Parallel MTProto chunks fetched per stream/download (2–16) |
| `STREAM_PREFETCH_QUEUE` | Optional | `16` | Prefetch queue size for smoother seeking & faster downloads (4–32) |
| `STREAM_MAX_CLIENT_FETCHES` | Optional | `12` | Max concurrent fetches per worker bot client (4–24) |
| `DATABASE_BACKUP_TIME` | Optional | `60` | Backup interval in seconds (default: `60`) |
| `SLEEP_THRESHOLD` | Optional | `60` | Delay in seconds before retrying Telegram FloodWait (default: `60`) |
| `PORT` | Optional | `8000` | Web server port used by `start_main.py` (default: `8000`) |

### Copy-Paste Ready Koyeb Environment Block
> ⚠️ **Important:** Niche diye gaye example values (`your-app.koyeb.app`, `-1001234567890`, `your_shortener_api_key`, `https://t.me/yourchannel/10`) ko apni **asli values** se replace karein!

```env
API_ID=12345678
API_HASH=your_api_hash_here
MAIN_BOT_TOKEN=your_main_bot_token
BOT_TOKENS=your_worker_bot_token_1,your_worker_bot_token_2
STORAGE_CHANNEL=-1001234567890
EXTRA_STORE_CHANNELS=
DATABASE_BACKUP_MSG_ID=2
WEBSITE_URL=https://your-real-app.koyeb.app
TELEGRAM_ADMIN_IDS=123456789
ADMIN_PASSWORD=admin
ENABLE_IMDB=True
IMDB_API_KEY=your_omdb_api_key
SHORTENER_URL=https://arolinks.com/api
SHORTENER_API=your_shortener_api_key
SHORTEN_LINK_TYPE=stream
INITIAL_FILE_VIEWS=40
HOW_TO_DOWNLOAD_URL=https://t.me/yourchannel/10
MOVIE_BATCH_WAIT=5
POST_CHANNEL=-1001234567890
COMMENT_CHANNEL=-1001234567890
INDEX_BATCH_SIZE=200
INDEX_SAVE_INTERVAL=1000
INDEX_YEAR_FILTER=
AUTO_DELETE_SECONDS=600
STREAM_CONCURRENT_FETCHES=8
STREAM_PREFETCH_QUEUE=16
STREAM_MAX_CLIENT_FETCHES=12
DATABASE_BACKUP_TIME=60
SLEEP_THRESHOLD=60
PORT=8000
```

---

## 🤖 All Bot Commands A to Z / Sabhi Bot Commands

> **Quick Tip:** Bot par `/start` ya `/help` bhejte hi yeh poori **A to Z** command list turant dikh jati hai!

| Command | Alias | Example | Kya Karta Hai |
|---|---|---|---|
| `/addadmin <user_id>` | — | `/addadmin 987654321` | Naye user ko bot admin banata hai (ya user ke msg ko reply karein) |
| `/admins` | — | `/admins` | Sabhi Primary Owners aur dynamic bot admins dikhata hai |
| `/broadcast <text>` | `/bcast` | `/broadcast New movie added!` | Sabhi bot members ko msg/photo/video broadcast karta hai (reply bhi supported) |
| `/current_folder` | — | `/current_folder` | Abhi active upload/index folder dikhata hai |
| `/deladmin <user_id>` | `/removeadmin` | `/deladmin 987654321` | Bot admin ko remove karta hai (ya msg ko reply karein) |
| `/delete <id/path/name>` | — | `/delete abc123` | Drive se **ek single file** delete karta hai |
| `/deleteall CONFIRM` | — | `/deleteall CONFIRM` | Drive se **SAARI files** ek sath delete karta hai |
| `/find <name>` | — | `/find Maatrubhumi` | Files search karke unka naam, size, path aur Delete ID dikhata hai |
| `/help` | `/start` | `/help` | Full A-to-Z command list aur Web Drive link dikhata hai |
| `/imdb <movie name>` | — | `/imdb Inception 2010` | Kisi bhi movie ka official poster, rating aur IMDb info search karta hai |
| `/index <start> <end>` | — | `/index 1 100000` | Primary `STORAGE_CHANNEL` me **zero-copy** bulk indexing (1 lakh+ files safe!) |
| `/index all <start> <end>` | — | `/index all 1 100000` | Sabhi configured `STORAGE_CHANNEL`s ko ek sath zero-copy index karta hai |
| `/index <@ch/-100id> <start> <end>` | — | `/index -1001234567890 1 50000` | Kisi bhi channel se **zero-copy** index karta hai (store channel me copy/send OFF, duplicates auto-skip!) |
| `/index_status` | — | `/index_status` | Live bulk index progress, speed, ETA, duplicates & year-filter skips dikhata hai |
| `/index_stop` | — | `/index_stop` | Chal raha `/index` safely rok kar progress save kar deta hai |
| `/postall [year] [count\|all]` | — | `/postall 20` / `/postall 2026 50` | Already-indexed Drive movies ko safely (6s delay, grouped single poster, zero duplicates) `POST_CHANNEL` par post karta hai |
| `/post_status` | — | `/post_status` | Live `/postall` channel posting progress, duplicates & ETA dikhata hai |
| `/post_stop` | — | `/post_stop` | Chal raha `/postall` queue safely rok kar progress save kar deta hai |
| `/set <KEY> <VALUE>` | — | `/set POST_CHANNEL -1001234567890` | Koyeb env settings ko **bot se live** update karta hai (permanently saved, no redeploy!) |
| `/set_folder` | — | `/set_folder` | Nayi uploads/indexing ke liye target folder choose karta hai |
| `/settings` | `/config` | `/settings` | Sabhi live bot & Koyeb environment settings dikhata hai (secrets hidden) |
| `/shortener [url]` | — | `/shortener https://example.com` | Shortener/auto-post status dikhata hai ya live URL shorten test karta hai |
| `/start` | `/help` | `/start` | Welcome message, full A-to-Z command list & Web Drive link (deep-link `/start file_<id>` 10-min auto-delete ke sath file bhejta hai) |
| `/stats` | `/views` | `/stats` | Total members, files, views, downloads, top files & recent access logs |
| `/unset <KEY>` | `/reset` | `/unset INDEX_YEAR_FILTER` | Bot override hata kar Koyeb env default value par reset karta hai |
| `/year [arg]` | — | `/year 2026` / `/year 2025,2026` / `/year off` | Sirf selected sal(on) ki files hi add/index/auto-post hoti hain; baaki sal skip ho jate hain |

### 🎬 Automatic Movie Post, Zero-Duplicate & Year Filter Highlights
- **Tight Crisp Quality Labels:** Har movie post me tight bold HTML `🍿 480p (491.40 MB) 🎥 👇`, `🍿 720p (1.13 GB) 🎥 👇`, `🍿 1080p (2.40 GB) 🎥 👇` aata hai (koi extra character gap nahi!).
- **Auto Resolution Detection:** Agar filename me `480p/720p/1080p` nahi likha ho, tab bhi bot video height ya file size se automatically `480p`, `720p` ya `1080p` detect karke `HD #1/#2/#3` ki jagah crisp labels banata hai.
- **Single Best Link Per Quality:** Har movie post me sirf **1 best `480p`**, **1 best `720p`**, aur **1 best `1080p`** link hi rakha jata hai — koi duplicate `#1/#2` links nahi.
- **Movie-Level Duplicate Post Block:** Ek hi movie (`imdb_id` ya `title|year`) dubara `POST_CHANNEL` par post nahi hoti (restart ke baad bhi safe!).
- **Year Filter (`/year`):** Example `/year 2026` set karte hi bulk `/index`, Store Channel auto-add, aur bot uploads me sirf `2026` wali files hi add & post hongi (resolution jaise `1920x1080` ko galat year `1920` nahi mana jata).
- **10-Min Auto-Delete Delivery:** `✈️ Telegram Bot Download` se file bhejne par notice dikhta hai aur `AUTO_DELETE_SECONDS` (default `600s` = 10 min) baad file automatically delete ho jati hai.
- **Shortener + Player Page:** `SHORTEN_LINK_TYPE=stream` (default) se shortener verify hone ke baad seedha **SPYBOTZ Media Player page** khulta hai (large `Website Direct Download` + `Telegram Bot Download` buttons aur Privacy Policy / Terms / `Copyright© SPYBOTZ 2026` footer ke sath).
- **Live Bot Settings (`/set` & `/unset`):** `WEBSITE_URL`, `SHORTENER_URL`, `SHORTENER_API`, `SHORTEN_LINK_TYPE`, `IMDB_API_KEY`, `ENABLE_IMDB`, `HOW_TO_DOWNLOAD_URL`, `MOVIE_BATCH_WAIT`, `POST_CHANNEL`, `COMMENT_CHANNEL`, `EXTRA_STORE_CHANNELS`, `INDEX_YEAR_FILTER`, `AUTO_DELETE_SECONDS`, `INITIAL_FILE_VIEWS`, `INDEX_BATCH_SIZE`, `INDEX_SAVE_INTERVAL`, `ADMIN_PASSWORD`, `STREAM_CONCURRENT_FETCHES`, `STREAM_PREFETCH_QUEUE`, `STREAM_MAX_CLIENT_FETCHES` sabhi bot se bina Koyeb redeploy ke change ho sakte hain (secret keys message send hote hi auto-delete ho jati hain!).


---

## 🔑 How to Get a Free IMDb / OMDb API Key

1. Go to [https://www.omdbapi.com/apikey.aspx](https://www.omdbapi.com/apikey.aspx)
2. Select **FREE (1,000 daily requests)**.
3. Enter your email and name, then click **Submit**.
4. Check your email inbox to verify the key.
5. Add the key in your Koyeb environment variables:
   ```env
   IMDB_API_KEY=your_key_here
   ```
*(Note: Agar aap key nahi bhi daalte hain, tab bhi bot ke paas free fallback system hai jo title, year, poster aur IMDb web link automatically dikhayega!)*

---

## 🚀 Deployment Guide / Kaise Deploy Karein

### Option 1: Koyeb (Recommended)

1. Fork ya Push karein ye repo apne GitHub par (`SPY-BOTZ/Praivet-stream-11`).
2. [Koyeb.com](https://app.koyeb.com/) par login karein.
3. **Create Service** par click karein -> **GitHub**.
4. Apni repository select karein.
5. Builder: **Dockerfile** (Root directory wala `Dockerfile` auto-detect hoga).
6. **Environment Variables** add karein:
   - **Required:**
     - `API_ID`
     - `API_HASH`
     - `MAIN_BOT_TOKEN`
     - `BOT_TOKENS`
     - `STORAGE_CHANNEL`
     - `DATABASE_BACKUP_MSG_ID`
     - `WEBSITE_URL` (Jaise: `https://your-app.koyeb.app`)
   - **Recommended / Optional:**
     - `TELEGRAM_ADMIN_IDS` (Aapka Telegram ID)
     - `ADMIN_PASSWORD` (default: `admin`)
     - `ENABLE_IMDB` (default: `True`)
     - `IMDB_API_KEY` (OMDb API Key — movie poster, rating & release date ke liye)
     - `SHORTENER_URL` (e.g. `https://gplinks.com/api`)
     - `SHORTENER_API` (Aapka shortener API key)
     - `SHORTEN_LINK_TYPE` (`stream` / `download` / `both`, default: `stream` — opens Play + Download page)
     - `HOW_TO_DOWNLOAD_URL` (Post ke niche dikhne wala How to Download link)
     - `MOVIE_BATCH_WAIT` (default: `5` seconds)
     - `POST_CHANNEL` (Auto-post channel ID `-100...` ya `@username`, comma-separated)
     - `INDEX_BATCH_SIZE` (default: `200`)
     - `INDEX_SAVE_INTERVAL` (default: `1000`)
     - `INDEX_YEAR_FILTER` (optional, e.g. `2026` ya `2025,2026` — ya `/year` se set karein)
     - `AUTO_DELETE_SECONDS` (default: `600` = 10 min, `0` = off)
     - `STREAM_CONCURRENT_FETCHES` (default: `8`)
     - `STREAM_PREFETCH_QUEUE` (default: `16`)
     - `STREAM_MAX_CLIENT_FETCHES` (default: `12`)
     - `DATABASE_BACKUP_TIME` (default: `60`)
     - `SLEEP_THRESHOLD` (default: `60`)
     - `PORT` (default: `8000`)
7. **Deploy** par click karein! Koyeb automatically build karke live kar dega.

### Option 2: Docker / VPS

```bash
# Clone the repository
git clone https://github.com/SPY-BOTZ/Praivet-stream-11.git
cd Praivet-stream-11

# Copy sample env and edit credentials
cp sample.env .env
nano .env

# Build and run Docker container
docker build -t tgdrive .
docker run -d -p 8000:8000 --name tgdrive-app tgdrive
```

---

## 📁 Project Architecture / Files Structure

```
├── Dockerfile                  # Production Docker container definition
├── requirements.txt            # Python dependencies (FastAPI, Pyrogram, Uvicorn, aiohttp)
├── config.py                   # Global configuration & environment variable parser
├── main.py                     # FastAPI web server, streaming routes, analytics endpoints
├── sample.env                  # Example environment file with full comments
├── utils/
│   ├── bot_mode.py             # Interactive Telegram bot handler, commands & file upload
│   ├── admin_manager.py        # Dynamic persistent admin management (/addadmin, /deladmin)
│   ├── imdb_helper.py          # Automatic movie title cleaning & IMDb poster/rating fetcher
│   ├── directoryHandler.py     # Drive hierarchy, file indexing & Telegram cloud backup
│   ├── clients.py              # Multi-bot worker initialization & pooling
│   └── streamer/               # Custom streaming engine with video byte-range support
└── website/                    # Web drive frontend assets (HTML, CSS, JS)
```

---

## 🤝 Support & Contribution

Agar koi issue aaye ya new feature chahiye to issue create karein.
Full support for Python 3.10+, Pyrogram (Kurigram), FastAPI, and Uvicorn.
