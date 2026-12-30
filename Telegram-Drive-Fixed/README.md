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
DATABASE_BACKUP_TIME=60
SLEEP_THRESHOLD=60
PORT=8000
```

---

## 🤖 All Bot Commands & Examples / Sabhi Bot Commands

### 1. Basic & Help
- `/start` or `/help`
  - Bot ka welcome message, quick navigation buttons, aur Web Drive ka direct link dikhata hai.
  - Agar unauthorized user bheje to unka Telegram User ID dikhata hai taaki aap unhe admin bana sakein.

### 2. Folder Navigation
- `/set_folder`
  - Bot aapse poochega ki agle files kis folder mein save karni hain.
  - Folder ka naam bhejein aur select karein. Sabhi nayi files usi folder mein jaayengi.
- `/current_folder`
  - Dikhata hai ki abhi upload folder kaun sa active hai.

### 3. IMDb Movie Information (New!)
- Automatic on file upload:
  - Jab bhi aap koi video ya movie file (`.mkv`, `.mp4`, etc.) bhejenge, bot automatically title aur year pehchan kar:
    - 🖼 **Official Movie Poster Photo**
    - ⭐ **IMDb Rating** & 🍿 **IMDb Info URL** (caption text ke andar, button nahi!)
    - 📅 **Release Date, Quality, Audio**
    - 🔗 **Shortened Direct Download Links + File Size (MB/GB)** (no buttons, clean text post)
- Manual Command:
  - `/imdb <Movie or Series Name>`
  - *Example:* `/imdb Inception 2010`
  - *Example:* `/imdb Oppenheimer`
  - *Example:* `/imdb Breaking Bad`
  - Kisi bhi movie ka poster, cast aur rating turant search karne ke liye.

### 4. Admin Management (New!)
- `/addadmin <Telegram_User_ID>`
  - Naye user ko bot admin banata hai.
  - *Example:* `/addadmin 987654321`
  - *Alternative:* Kisi bhi user ke message ko reply karke `/addadmin` bhejein.
- `/deladmin <Telegram_User_ID>` (ya `/removeadmin`)
  - Admin ko remove karta hai.
  - *Example:* `/deladmin 987654321`
  - *Alternative:* Admin ke message ko reply karke `/deladmin` bhejein.
- `/admins`
  - Sabhi active admins ki list dikhata hai (Primary Owners + dynamically added admins).

### 5. URL Shortener, Auto-Post & Multi-Quality Movie Posts (New!)
- `/shortener`
  - Dikhata hai ki `WEBSITE_URL`, `SHORTENER_URL`, `SHORTENER_API`, `SHORTEN_LINK_TYPE`, `HOW_TO_DOWNLOAD_URL`, `MOVIE_BATCH_WAIT`, `POST_CHANNEL`, aur bulk index settings configured hain ya nahi (API key kabhi show nahi hoti).
- `/shortener <url>`
  - *Example:* `/shortener https://example.com`
  - Apne shortener ko Telegram se direct test karne ke liye (exact success/error reason dikhata hai).
- **Play + Download Page + Quality Size (MB/GB) + Channel Auto-Post:**
  - Shortener complete hone ke baad link **TG Drive Media Player page** (`/stream?path=...`) kholta hai jahan preview player, **Direct Download** button, aur **Telegram Connect** button milta hai (default `SHORTEN_LINK_TYPE=stream`).
  - Post clean text + poster format me aati hai (koi `#New_File_Added` ya inline buttons nahi; **IMDb Info** seedha caption text me hota hai).
  - Har quality ke side me file ka exact size MB/GB me dikhta hai (jaise `480p (450.20 MB) LINK🎥 👇`).
  - `POST_CHANNEL` set karne par har naya movie/file post automatically Telegram channel par post ho jata hai (bot ko channel me **Admin + Post Messages** permission dein).
  - **Store Channel Auto-Add + Zero Duplicate Posts:** `STORAGE_CHANNEL` ya `EXTRA_STORE_CHANNELS` me directly koi bhi file add/forward karte hi bot use automatically zero-copy se index aur auto-post kar deta hai (bot ko store channel me Admin rakhein). Duplicate files dubara add ya post nahi hoti (restart ke baad bhi safe!).

### 6. Bulk Indexing — 1 Lakh+ Files • Zero Duplicates (New!)
- `/index <start_msg_id> <end_msg_id>`
  - *Example:* `/index 1 100000`
  - Primary `STORAGE_CHANNEL` me pehle se maujood files ko **zero-copy** se fast index karta hai.
- `/index all <start_msg_id> <end_msg_id>`
  - Sabhi configured `STORAGE_CHANNEL` / `EXTRA_STORE_CHANNELS` ko ek sath zero-copy se index karta hai!
- `/index <@channel ya -100id> <start_msg_id> <end_msg_id>`
  - *Example:* `/index -1001234567890 1 50000`
  - Doosre channel se files copy karke `STORAGE_CHANNEL` me index karta hai (duplicate files copy karne se **pehle** hi skip ho jati hain!).
- `/index_status` — Live progress, speed (msg/s), ETA, duplicates & total files dikhata hai.
- `/index_stop` — Chal raha index safely rok kar sara progress save kar deta hai.

### 7. Stats & Member Broadcast (New!)
- `/stats` (ya `/views`)
  - Total Bot Members, Store Channel(s), Total Files, Total Views/Streams, Total Downloads, Most Viewed Files list, aur Recent Member access logs dikhata hai.
- `/broadcast <message>` (ya kisi bhi text/photo/video post ko reply karke `/broadcast`)
  - Sabhi saved bot members ko ek sath message/media broadcast karta hai (FloodWait retry, blocked users auto-cleanup, live progress report).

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
