from pathlib import Path
import sys
import config, dill
from pyrogram.types import InputMediaDocument, Message
import os, random, string, asyncio, tempfile, threading
from utils.logger import Logger
from datetime import datetime, timezone
import signal

logger = Logger(__name__)

cache_dir = Path("./cache")
cache_dir.mkdir(parents=True, exist_ok=True)
drive_cache_path = cache_dir / "drive.data"

_ID_ALPHABET = string.ascii_uppercase + string.digits
_SAVE_THREAD_LOCK = threading.Lock()


def getRandomID():
    global DRIVE_DATA
    if not DRIVE_DATA:
        return "".join(random.choices(_ID_ALPHABET, k=6))
    used_set = DRIVE_DATA._ensure_id_set()
    key_len = 8 if len(used_set) >= 50000 else 6
    while True:
        new_id = "".join(random.choices(_ID_ALPHABET, k=key_len))
        if new_id not in used_set:
            used_set.add(new_id)
            DRIVE_DATA.used_ids.append(new_id)
            return new_id


def get_current_utc_time():
    return datetime.now(timezone.utc).strftime("Date - %Y-%m-%d | Time - %H:%M:%S")


class Folder:
    def __init__(self, name: str, path: str) -> None:
        self.name = name
        self.contents = {}
        if name == "/":
            self.id = "root"
        else:
            self.id = getRandomID()
        self.type = "folder"
        self.trash = False
        self.path = ("/" + path.strip("/") + "/").replace("//", "/")
        self.upload_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.auth_hashes = []


def _initial_views_count() -> int:
    base = int(getattr(config, "INITIAL_FILE_VIEWS", 40) or 0)
    if base >= 10:
        return random.randint(max(1, base - 4), base + 4)
    return max(0, base)


class File:
    def __init__(
        self,
        name: str,
        file_id: int,
        size: int,
        path: str,
        chat_id=None,
        unique_id: str = None,
    ) -> None:
        self.name = name
        self.file_id = file_id
        self.chat_id = chat_id
        self.unique_id = unique_id
        self.id = getRandomID()
        self.size = size
        self.type = "file"
        self.trash = False
        self.path = path[:-1] if path[-1] == "/" else path
        self.upload_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.views_count = _initial_views_count()
        self.downloads_count = 0
        self.last_viewed = None
        self.view_logs = []

    def record_access(self, client_ip: str = "Unknown", user_agent: str = "Unknown", is_download: bool = False):
        self.views_count = getattr(self, "views_count", 0) + 1
        if is_download:
            self.downloads_count = getattr(self, "downloads_count", 0) + 1
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.last_viewed = now_str
        logs = getattr(self, "view_logs", None)
        if logs is None:
            logs = []
            self.view_logs = logs
        logs.append({
            "timestamp": now_str,
            "ip": client_ip,
            "agent": user_agent[:70] if user_agent else "Browser",
            "type": "download" if is_download else "stream",
        })
        if len(logs) > 30:
            del logs[0]


def _make_file_sig(name: str, size: int):
    clean_name = (name or "").strip().lower()
    clean_size = int(size or 0)
    if not clean_name or clean_size <= 0:
        return None
    return (clean_name, clean_size)


def _make_chat_msg_key(chat_id, msg_id: int):
    cid = str(chat_id) if chat_id is not None else str(config.STORAGE_CHANNEL)
    return (cid, int(msg_id))


class NewDriveData:
    def __init__(self, contents: dict, used_ids: list) -> None:
        self.contents = contents
        self.used_ids = used_ids
        self.bot_users = set()
        self.posted_msg_keys = set()
        self.posted_unique_ids = set()
        self.posted_file_sigs = set()
        self.posted_movie_keys = set()
        self.runtime_settings = {}
        self.isUpdated = False
        self._used_ids_set = set(used_ids) if used_ids else set()
        self._indexed_msg_ids = set()
        self._indexed_unique_ids = {}
        self._indexed_file_sigs = {}
        self._dirty_on_disk = False

    def __getstate__(self):
        # Exclude large/non-picklable runtime caches so drive.data stays compact and safe
        state = self.__dict__.copy()
        state.pop("_used_ids_set", None)
        state.pop("_indexed_msg_ids", None)
        state.pop("_indexed_unique_ids", None)
        state.pop("_indexed_file_sigs", None)
        state.pop("_dirty_on_disk", None)
        return state

    def __setstate__(self, state):
        self.__dict__.update(state)
        if not hasattr(self, "bot_users") or self.bot_users is None:
            self.bot_users = set()
        elif not isinstance(self.bot_users, set):
            self.bot_users = set(self.bot_users)
        for attr in ("posted_msg_keys", "posted_unique_ids", "posted_file_sigs", "posted_movie_keys"):
            val = getattr(self, attr, None)
            if val is None:
                setattr(self, attr, set())
            elif not isinstance(val, set):
                setattr(self, attr, set(val))
        if not hasattr(self, "runtime_settings") or not isinstance(getattr(self, "runtime_settings", None), dict):
            self.runtime_settings = {}
        self._used_ids_set = set(self.used_ids) if getattr(self, "used_ids", None) else set()
        self._indexed_msg_ids = set()
        self._indexed_unique_ids = {}
        self._indexed_file_sigs = {}
        self._dirty_on_disk = False

    def _ensure_bot_users(self) -> set:
        users = getattr(self, "bot_users", None)
        if users is None:
            users = set()
            self.bot_users = users
        elif not isinstance(users, set):
            users = set(users)
            self.bot_users = users
        return users

    def register_user(self, user_id: int) -> bool:
        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            return False
        if uid <= 0:
            return False
        users = self._ensure_bot_users()
        if uid not in users:
            users.add(uid)
            self.isUpdated = True
            self._dirty_on_disk = True
            return True
        return False

    def remove_user(self, user_id: int) -> bool:
        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            return False
        users = self._ensure_bot_users()
        if uid in users:
            users.discard(uid)
            self.isUpdated = True
            self._dirty_on_disk = True
            return True
        return False

    def get_bot_users(self) -> list:
        return sorted(self._ensure_bot_users())

    def get_runtime_settings(self) -> dict:
        rs = getattr(self, "runtime_settings", None)
        if not isinstance(rs, dict):
            rs = {}
            self.runtime_settings = rs
        return dict(rs)

    def set_runtime_setting(self, key: str, value: str) -> None:
        rs = getattr(self, "runtime_settings", None)
        if not isinstance(rs, dict):
            rs = {}
            self.runtime_settings = rs
        rs[str(key).upper().strip()] = str(value)
        self.isUpdated = True
        self._dirty_on_disk = True
        self.save()

    def unset_runtime_setting(self, key: str) -> bool:
        rs = getattr(self, "runtime_settings", None)
        if not isinstance(rs, dict):
            return False
        k = str(key).upper().strip()
        if k in rs:
            rs.pop(k, None)
            self.isUpdated = True
            self._dirty_on_disk = True
            self.save()
            return True
        return False

    def _ensure_id_set(self) -> set:
        s = getattr(self, "_used_ids_set", None)
        if s is None:
            if not hasattr(self, "used_ids") or self.used_ids is None:
                self.used_ids = []
            s = set(self.used_ids)
            self._used_ids_set = s
        return s

    def _ensure_indexes(self):
        if (
            getattr(self, "_indexed_msg_ids", None) is None
            or getattr(self, "_indexed_unique_ids", None) is None
            or getattr(self, "_indexed_file_sigs", None) is None
        ):
            self.rebuild_indexes()

    def _ensure_msg_id_set(self) -> set:
        self._ensure_indexes()
        return self._indexed_msg_ids

    def rebuild_indexes(self) -> int:
        """Rebuilds O(1) lookup indexes for IDs, (chat_id, msg_id), file_unique_id, and (name, size)."""
        id_set = set(getattr(self, "used_ids", []) or [])
        msg_ids = set()
        unique_ids = {}
        file_sigs = {}
        file_count = 0

        root_dir = self.contents.get("/") if isinstance(self.contents, dict) else None
        if root_dir is not None:
            stack = [root_dir]
            while stack:
                folder = stack.pop()
                for item in getattr(folder, "contents", {}).values():
                    item_id = getattr(item, "id", None)
                    if item_id:
                        id_set.add(item_id)
                    item_type = getattr(item, "type", "")
                    if item_type == "folder":
                        stack.append(item)
                    elif item_type == "file":
                        file_count += 1
                        fid = getattr(item, "file_id", None)
                        fchat = getattr(item, "chat_id", None)
                        if fid is not None:
                            msg_ids.add(_make_chat_msg_key(fchat, fid))
                        item_path = "/" + "/".join(p for p in ((getattr(item, "path", "") or "").strip("/"), str(item_id)) if p)
                        uid = getattr(item, "unique_id", None)
                        if uid:
                            unique_ids[str(uid)] = item_path
                        sig = _make_file_sig(getattr(item, "name", ""), getattr(item, "size", 0))
                        if sig:
                            file_sigs[sig] = item_path

        self._used_ids_set = id_set
        self._indexed_msg_ids = msg_ids
        self._indexed_unique_ids = unique_ids
        self._indexed_file_sigs = file_sigs
        return file_count

    def has_msg_id(self, msg_id: int, chat_id=None) -> bool:
        self._ensure_indexes()
        return _make_chat_msg_key(chat_id, msg_id) in self._indexed_msg_ids

    def find_duplicate_path(
        self,
        msg_id: int = None,
        chat_id=None,
        unique_id: str = None,
        name: str = None,
        size: int = None,
    ):
        """Returns existing drive path if file_unique_id or (name, size) already exists in Drive."""
        self._ensure_indexes()
        if unique_id:
            existing = self._indexed_unique_ids.get(str(unique_id))
            if existing:
                return existing
        sig = _make_file_sig(name, size)
        if sig:
            existing = self._indexed_file_sigs.get(sig)
            if existing:
                return existing
        return None

    def has_duplicate_file(
        self,
        msg_id: int = None,
        chat_id=None,
        unique_id: str = None,
        name: str = None,
        size: int = None,
    ) -> bool:
        self._ensure_indexes()
        if msg_id is not None and _make_chat_msg_key(chat_id, msg_id) in self._indexed_msg_ids:
            return True
        return self.find_duplicate_path(msg_id=msg_id, chat_id=chat_id, unique_id=unique_id, name=name, size=size) is not None

    def find_file_by_id(self, target_id: str):
        """Finds and returns a File object anywhere in Drive by its short Drive ID."""
        item, _ = self.find_file_with_path_by_id(target_id)
        return item

    def find_file_with_path_by_id(self, target_id: str):
        """Finds and returns (File, full_drive_path) anywhere in Drive by its short Drive ID."""
        if not target_id:
            return None, None
        tid = str(target_id).strip()
        root_dir = self.contents.get("/") if isinstance(self.contents, dict) else None
        if root_dir is None:
            return None, None
        stack = [root_dir]
        while stack:
            folder = stack.pop()
            for item_id, item in getattr(folder, "contents", {}).items():
                item_type = getattr(item, "type", "")
                if item_type == "file" and str(item_id) == tid:
                    item_path = "/" + "/".join(p for p in ((getattr(item, "path", "") or "").strip("/"), str(item_id)) if p)
                    return item, item_path
                elif item_type == "folder":
                    stack.append(item)
        return None, None

    def _ensure_posted_sets(self):
        for attr in ("posted_msg_keys", "posted_unique_ids", "posted_file_sigs", "posted_movie_keys"):
            val = getattr(self, attr, None)
            if val is None:
                setattr(self, attr, set())
            elif not isinstance(val, set):
                setattr(self, attr, set(val))

    def is_movie_key_posted(self, movie_key: str) -> bool:
        """Returns True if a movie post with this IMDb ID / title|year was already sent."""
        mk = str(movie_key or "").strip().lower()
        if not mk:
            return False
        self._ensure_posted_sets()
        return mk in self.posted_movie_keys

    def mark_movie_key_posted(self, movie_key: str) -> None:
        mk = str(movie_key or "").strip().lower()
        if not mk:
            return
        self._ensure_posted_sets()
        if mk not in self.posted_movie_keys:
            self.posted_movie_keys.add(mk)
            self.isUpdated = True
            self._dirty_on_disk = True

    def is_file_posted(
        self,
        msg_id: int = None,
        chat_id=None,
        unique_id: str = None,
        name: str = None,
        size: int = None,
    ) -> bool:
        """Returns True if this file was already posted (persists across restarts)."""
        self._ensure_posted_sets()
        if msg_id is not None and _make_chat_msg_key(chat_id, msg_id) in self.posted_msg_keys:
            return True
        if unique_id and str(unique_id) in self.posted_unique_ids:
            return True
        sig = _make_file_sig(name, size)
        if sig and sig in self.posted_file_sigs:
            return True
        return False

    def mark_file_posted(
        self,
        msg_id: int = None,
        chat_id=None,
        unique_id: str = None,
        name: str = None,
        size: int = None,
    ) -> None:
        """Marks a file as posted so it is never auto-posted twice."""
        self._ensure_posted_sets()
        changed = False
        if msg_id is not None:
            key = _make_chat_msg_key(chat_id, msg_id)
            if key not in self.posted_msg_keys:
                self.posted_msg_keys.add(key)
                changed = True
        if unique_id:
            uid = str(unique_id)
            if uid not in self.posted_unique_ids:
                self.posted_unique_ids.add(uid)
                changed = True
        sig = _make_file_sig(name, size)
        if sig and sig not in self.posted_file_sigs:
            self.posted_file_sigs.add(sig)
            changed = True
        if changed:
            self.isUpdated = True
            self._dirty_on_disk = True

    def get_file_count(self) -> int:
        root_dir = self.contents.get("/") if isinstance(self.contents, dict) else None
        if root_dir is None:
            return 0
        count = 0
        stack = [root_dir]
        while stack:
            folder = stack.pop()
            for item in getattr(folder, "contents", {}).values():
                item_type = getattr(item, "type", "")
                if item_type == "file":
                    count += 1
                elif item_type == "folder":
                    stack.append(item)
        return count

    def _resolve_folder_safe(self, path: str) -> tuple[Folder, str]:
        """Resolves a folder path safely; falls back to root '/' if deleted/missing."""
        root_folder: Folder = self.contents["/"]
        clean = (path or "/").strip("/")
        if not clean:
            return root_folder, "/"
        current = root_folder
        try:
            for part in clean.split("/"):
                if part:
                    next_item = current.contents[part]
                    if getattr(next_item, "type", "") != "folder":
                        raise KeyError(part)
                    current = next_item
            return current, "/" + clean
        except (KeyError, AttributeError):
            logger.warning(f"Folder path '{path}' not found; falling back to '/'.")
            return root_folder, "/"

    def save(self, quiet: bool = False) -> None:
        """Atomically writes drive.data via temp file + os.replace so crashes never corrupt it."""
        cache_dir.mkdir(parents=True, exist_ok=True)
        with _SAVE_THREAD_LOCK:
            tmp_path = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    dir=str(cache_dir),
                    prefix="drive_",
                    suffix=".tmp",
                    delete=False,
                ) as tmp:
                    tmp_path = tmp.name
                    dill.dump(self, tmp, protocol=dill.HIGHEST_PROTOCOL)
                    tmp.flush()
                    os.fsync(tmp.fileno())
                os.replace(tmp_path, str(drive_cache_path))
                self.isUpdated = True
                self._dirty_on_disk = False
                if not quiet:
                    logger.info("Drive data saved successfully.")
            except Exception as e:
                if tmp_path and os.path.exists(tmp_path):
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass
                logger.error(f"Atomic save failed: {e}")
                raise

    async def save_async(self, quiet: bool = False) -> None:
        """Saves drive.data in a background thread so large 100k+ indexes don't block the event loop."""
        await asyncio.to_thread(self.save, quiet)

    def new_folder(self, path: str, name: str, save_now: bool = True):
        directory_folder, resolved_path = self._resolve_folder_safe(path)
        folder = Folder(name, resolved_path)
        directory_folder.contents[folder.id] = folder
        self.isUpdated = True
        self._dirty_on_disk = True
        if save_now:
            logger.info(f"Creating new folder '{name}' in path '{resolved_path}'.")
            self.save()
        return (folder.path + folder.id).replace("//", "/")

    def new_file(
        self,
        path: str,
        name: str,
        file_id: int,
        size: int,
        save_now: bool = True,
        chat_id=None,
        unique_id: str = None,
    ):
        directory_folder, resolved_path = self._resolve_folder_safe(path)
        file = File(name, file_id, size, resolved_path, chat_id=chat_id, unique_id=unique_id)
        directory_folder.contents[file.id] = file
        self._ensure_indexes()
        self._indexed_msg_ids.add(_make_chat_msg_key(chat_id, file_id))
        item_path = "/" + "/".join(p for p in (resolved_path.strip("/"), str(file.id)) if p)
        if unique_id:
            self._indexed_unique_ids[str(unique_id)] = item_path
        sig = _make_file_sig(name, size)
        if sig:
            self._indexed_file_sigs[sig] = item_path
        self.isUpdated = True
        self._dirty_on_disk = True
        if save_now:
            logger.info(f"Creating new file '{name}' in path '{resolved_path}'.")
            self.save()
        return file

    def get_directory(
        self, path: str, is_admin: bool = True, auth: str = None
    ) -> Folder:
        folder_data: Folder = self.contents["/"]
        auth_success = False
        auth_home_path = None

        if path != "/":
            path = path.strip("/")

            if "/" in path:
                path = path.split("/")
            else:
                path = [path]

            for folder in path:
                folder_data = folder_data.contents[folder]

                if auth in folder_data.auth_hashes:
                    auth_success = True
                    auth_home_path = (
                        "/" + folder_data.path.strip("/") + "/" + folder_data.id
                    )

        if not is_admin and not auth_success:
            logger.warning(f"Unauthorized access attempt to path '{path}'.")
            return None

        if auth_success:
            logger.info(f"Authorization successful for path '{path}'.")
            return folder_data, auth_home_path

        return folder_data

    def get_folder_auth(self, path: str) -> None:
        auth = getRandomID()
        folder_data: Folder = self.contents["/"]

        if path != "/":
            path = path.strip("/")

            if "/" in path:
                path = path.split("/")
            else:
                path = [path]

            for folder in path:
                folder_data = folder_data.contents[folder]

        folder_data.auth_hashes.append(auth)
        self.save()
        logger.info(f"Authorization hash generated for path '{path}'.")
        return auth

    def get_file(self, path) -> File:
        clean_path = "/" + str(path).strip("/")
        parts = [p for p in clean_path.split("/") if p]
        if not parts:
            raise KeyError("Empty file path")
        file_id = parts[-1]
        folder_path = "/" + "/".join(parts[:-1]) if len(parts) > 1 else "/"
        try:
            folder_data = self.get_directory(folder_path)
            if folder_data and file_id in folder_data.contents:
                return folder_data.contents[file_id]
        except Exception:
            pass
        root_dir = self.get_directory("/")
        found_file = [None]
        def traverse(fld):
            for item in getattr(fld, "contents", {}).values():
                item_type = getattr(item, "type", "")
                if item_type == "file" and str(getattr(item, "id", "")) == file_id:
                    found_file[0] = item
                    return
                elif item_type == "folder":
                    traverse(item)
        traverse(root_dir)
        if found_file[0]:
            return found_file[0]
        raise KeyError(f"File '{file_id}' not found in directory")

    def rename_file_folder(self, path: str, new_name: str) -> None:
        if len(path.strip("/").split("/")) > 0:
            folder_path = "/" + "/".join(path.strip("/").split("/")[:-1])
            file_id = path.strip("/").split("/")[-1]
        else:
            folder_path = "/"
            file_id = path.strip("/")
        folder_data = self.get_directory(folder_path)
        folder_data.contents[file_id].name = new_name
        self.save()
        logger.info(f"Item at path '{path}' renamed to '{new_name}'.")

    def trash_file_folder(self, path: str, trash: bool) -> None:
        action = "Trashing" if trash else "Restoring"

        if len(path.strip("/").split("/")) > 0:
            folder_path = "/" + "/".join(path.strip("/").split("/")[:-1])
            file_id = path.strip("/").split("/")[-1]
        else:
            folder_path = "/"
            file_id = path.strip("/")
        folder_data = self.get_directory(folder_path)
        folder_data.contents[file_id].trash = trash
        self.save()
        logger.info(f"Item at path '{path}' {action.lower()} successfully.")

    def get_trashed_files_folders(self):
        root_dir = self.get_directory("/")
        trash_data = {}

        def traverse_directory(folder):
            for item in folder.contents.values():
                if item.type == "folder":
                    if item.trash:
                        trash_data[item.id] = item
                    else:
                        # Recursively traverse the subfolder
                        traverse_directory(item)
                elif item.type == "file":
                    if item.trash:
                        trash_data[item.id] = item

        traverse_directory(root_dir)
        return trash_data

    def delete_file_folder(self, path: str) -> None:

        if len(path.strip("/").split("/")) > 0:
            folder_path = "/" + "/".join(path.strip("/").split("/")[:-1])
            file_id = path.strip("/").split("/")[-1]
        else:
            folder_path = "/"
            file_id = path.strip("/")

        folder_data = self.get_directory(folder_path)
        removed = folder_data.contents.pop(file_id, None)
        if removed is not None:
            if getattr(removed, "type", "") == "file":
                self._ensure_indexes()
                self._ensure_posted_sets()
                mkey = _make_chat_msg_key(getattr(removed, "chat_id", None), getattr(removed, "file_id", 0))
                self._indexed_msg_ids.discard(mkey)
                self.posted_msg_keys.discard(mkey)
                uid = getattr(removed, "unique_id", None)
                if uid:
                    self._indexed_unique_ids.pop(str(uid), None)
                    self.posted_unique_ids.discard(str(uid))
                sig = _make_file_sig(getattr(removed, "name", ""), getattr(removed, "size", 0))
                if sig:
                    self._indexed_file_sigs.pop(sig, None)
                    self.posted_file_sigs.discard(sig)
            elif getattr(removed, "type", "") == "folder":
                self.rebuild_indexes()
        self.save()
        logger.info(f"Item at path '{path}' deleted successfully.")

    def delete_all_files(self) -> int:
        """Deletes ALL files and folders from Drive (keeps bot_users & runtime_settings) and saves atomically."""
        removed_count = self.get_file_count()
        root_dir = self.contents.get("/") if isinstance(self.contents, dict) else None
        if root_dir is not None:
            root_dir.contents = {}
        self.used_ids = []
        self._used_ids_set = set()
        self._indexed_msg_ids = set()
        self._indexed_unique_ids = {}
        self._indexed_file_sigs = {}
        self._ensure_posted_sets()
        self.posted_msg_keys.clear()
        self.posted_unique_ids.clear()
        self.posted_file_sigs.clear()
        self.posted_movie_keys.clear()
        self.isUpdated = True
        self._dirty_on_disk = True
        self.save()
        logger.info(f"Deleted ALL files from Drive ({removed_count} file(s) removed).")
        return removed_count

    def search_file_folder(self, query: str):
        logger.info(f"Searching for items matching query '{query}'.")

        root_dir = self.get_directory("/")
        search_results = {}

        def traverse_directory(folder):
            for item in folder.contents.values():
                if query.lower() in item.name.lower():
                    search_results[item.id] = item
                if item.type == "folder":
                    traverse_directory(item)

        traverse_directory(root_dir)
        logger.info(f"Search completed. Found {len(search_results)} matching items.")
        return search_results

    def iter_all_files(self, include_trashed: bool = False):
        """Returns list of (full_drive_path, File) tuples across all folders."""
        root_dir = self.get_directory("/")
        collected = []

        def _walk(folder, prefix: str):
            for item in list(folder.contents.values()):
                if not include_trashed and getattr(item, "trash", False):
                    continue
                item_path = f"{prefix}/{item.id}" if prefix else f"/{item.id}"
                if getattr(item, "type", "") == "file":
                    collected.append((item_path, item))
                elif getattr(item, "type", "") == "folder":
                    _walk(item, item_path)

        _walk(root_dir, "")
        return collected

    def get_analytics_summary(self):
        root_dir = self.get_directory("/")
        all_files = []

        def collect_files(folder):
            for item in folder.contents.values():
                if item.type == "file":
                    all_files.append(item)
                elif item.type == "folder":
                    collect_files(item)

        collect_files(root_dir)

        total_files = len(all_files)
        total_views = sum(getattr(f, "views_count", 0) for f in all_files)
        total_downloads = sum(getattr(f, "downloads_count", 0) for f in all_files)

        sorted_files = sorted(all_files, key=lambda f: getattr(f, "views_count", 0), reverse=True)
        top_files = []
        recent_activity = []

        for f in sorted_files[:20]:
            top_files.append({
                "id": f.id,
                "name": f.name,
                "path": f.path,
                "size": f.size,
                "views": getattr(f, "views_count", 0),
                "downloads": getattr(f, "downloads_count", 0),
                "last_viewed": getattr(f, "last_viewed", None),
            })

        for f in all_files:
            logs = getattr(f, "view_logs", [])
            for log in logs:
                recent_activity.append({
                    "file_name": f.name,
                    "file_id": f.id,
                    "time": log.get("timestamp"),
                    "ip": log.get("ip"),
                    "agent": log.get("agent"),
                    "type": log.get("type"),
                })

        recent_activity.sort(key=lambda x: x.get("time") or "", reverse=True)

        return {
            "total_members": len(self._ensure_bot_users()),
            "total_files": total_files,
            "total_views": total_views,
            "total_downloads": total_downloads,
            "top_files": top_files,
            "recent_activity": recent_activity[:30],
        }


class NewBotMode:
    def __init__(self, drive_data: NewDriveData) -> None:
        self.drive_data = drive_data

        # Set the current folder to root directory by default
        self.current_folder = "/"
        self.current_folder_name = "/ (root directory)"

    def set_folder(self, folder_path: str, name: str) -> None:
        self.current_folder = folder_path
        self.current_folder_name = name
        self.drive_data.save()
        logger.info(f"Current folder set to '{name}' at path '{folder_path}'.")


DRIVE_DATA: NewDriveData = None
BOT_MODE: NewBotMode = None


def ensure_drive_data() -> NewDriveData:
    """Guarantees DRIVE_DATA is initialized so web endpoints never hit NoneType."""
    global DRIVE_DATA
    if DRIVE_DATA is None:
        DRIVE_DATA = NewDriveData({"/": Folder("/", "/")}, [])
    return DRIVE_DATA


_active_backup_msg_id: int = int(getattr(config, "DATABASE_BACKUP_MSG_ID", 0) or 0)


# Function to backup the drive data to telegram
async def backup_drive_data(loop=True):
    global DRIVE_DATA, _active_backup_msg_id
    logger.info("Starting backup drive data task.")

    while True:
        try:
            if not DRIVE_DATA or (not DRIVE_DATA.isUpdated and not getattr(DRIVE_DATA, "_dirty_on_disk", False)):
                if not loop:
                    break
                await asyncio.sleep(config.DATABASE_BACKUP_TIME)
                continue

            if getattr(DRIVE_DATA, "_dirty_on_disk", False) or not drive_cache_path.exists():
                await DRIVE_DATA.save_async(quiet=True)

            logger.info("Backing up drive data to Telegram.")
            from utils.clients import get_client

            client = get_client()
            time_text = f"📅 **Last Updated :** {get_current_utc_time()} (UTC +00:00)"
            caption = (
                f"🔐 **TG Drive Data Backup File**\n\n"
                "Do not edit or delete this message. This is a backup file for the tg drive data.\n\n"
                f"{time_text}"
            )

            msg = None
            if _active_backup_msg_id and _active_backup_msg_id > 0:
                try:
                    media_doc = InputMediaDocument(str(drive_cache_path), caption=caption)
                    msg = await client.edit_message_media(
                        chat_id=config.STORAGE_CHANNEL,
                        message_id=_active_backup_msg_id,
                        media=media_doc,
                    )
                except Exception as edit_err:
                    if "FLOOD_WAIT" in str(edit_err).upper():
                        wait_s = int(getattr(edit_err, "value", 30) or 30) + 2
                        logger.warning(f"Backup hit FloodWait, sleeping {wait_s}s")
                        await asyncio.sleep(wait_s)
                        continue
                    logger.warning(f"edit_message_media failed on msg {_active_backup_msg_id} ({edit_err}), sending a fresh backup document.")

            if msg is None:
                msg = await client.send_document(
                    chat_id=config.STORAGE_CHANNEL,
                    document=str(drive_cache_path),
                    caption=caption,
                    file_name="drive.data",
                )
                if getattr(msg, "id", None) and msg.id != _active_backup_msg_id:
                    _active_backup_msg_id = int(msg.id)
                    logger.info(
                        f"Active backup message updated to msg_id={_active_backup_msg_id}. "
                        f"Set DATABASE_BACKUP_MSG_ID={_active_backup_msg_id} in Koyeb so restarts load this backup automatically."
                    )

            DRIVE_DATA.isUpdated = False
            logger.info("Drive data backed up to Telegram successfully.")

            try:
                await msg.pin()
            except Exception as pin_e:
                logger.debug(f"Note on pinning backup message: {pin_e}")

            if not loop:
                break

            await asyncio.sleep(config.DATABASE_BACKUP_TIME)
        except Exception as e:
            logger.error(f"Backup Error: {e}")
            await asyncio.sleep(config.DATABASE_BACKUP_TIME)


async def init_drive_data():
    global DRIVE_DATA

    logger.info("Initializing drive data.")
    root_dir = DRIVE_DATA.get_directory("/")
    if not hasattr(root_dir, "auth_hashes"):
        root_dir.auth_hashes = []

    def traverse_directory(folder):
        for item in folder.contents.values():
            if item.type == "folder":
                traverse_directory(item)

                if not hasattr(item, "auth_hashes"):
                    item.auth_hashes = []

    traverse_directory(root_dir)
    indexed_count = DRIVE_DATA.rebuild_indexes()
    DRIVE_DATA.save()
    logger.info(f"Drive data initialization completed ({indexed_count} file(s) indexed).")


async def loadDriveData():
    global DRIVE_DATA, BOT_MODE, _active_backup_msg_id

    logger.info("Loading drive data.")
    ensure_drive_data()

    try:
        from utils.clients import get_client

        client = get_client()
        msg = None
        if config.DATABASE_BACKUP_MSG_ID and config.DATABASE_BACKUP_MSG_ID > 0:
            msg = await client.get_messages(
                config.STORAGE_CHANNEL, config.DATABASE_BACKUP_MSG_ID
            )
        if msg and getattr(msg, "document", None) and getattr(msg.document, "file_name", "") == "drive.data":
            dl_path = await msg.download()
            with open(dl_path, "rb") as f:
                DRIVE_DATA = dill.load(f)
            DRIVE_DATA.rebuild_indexes()
            _active_backup_msg_id = int(config.DATABASE_BACKUP_MSG_ID)
            logger.info("Drive data loaded from Telegram backup.")
        else:
            logger.info("No prior drive.data document found in backup message. Initializing fresh storage.")
            DRIVE_DATA = NewDriveData({"/": Folder("/", "/")}, [])
            DRIVE_DATA.save()
            # Send initial backup document so future edits succeed
            try:
                init_msg = await client.send_document(
                    chat_id=config.STORAGE_CHANNEL,
                    document=str(drive_cache_path),
                    caption="🔐 **TG Drive Initial Backup File**\n\nDo not delete.",
                    file_name="drive.data",
                )
                if getattr(init_msg, "id", None):
                    _active_backup_msg_id = int(init_msg.id)
                logger.info(
                    f"Initial backup document sent to Telegram (msg_id: {init_msg.id}). "
                    f"Set DATABASE_BACKUP_MSG_ID={init_msg.id} in Koyeb env to preserve files & members across restarts."
                )
            except Exception as send_err:
                logger.warning(f"Could not send initial backup doc: {send_err}")
    except Exception as e:
        logger.warning(f"Backup load failed: {e}")
        logger.info("Creating new drive.data file.")
        DRIVE_DATA = NewDriveData({"/": Folder("/", "/")}, [])
        DRIVE_DATA.save()

    await init_drive_data()

    if config.MAIN_BOT_TOKEN:
        try:
            from utils.bot_mode import start_bot_mode

            BOT_MODE = NewBotMode(DRIVE_DATA)
            await start_bot_mode(DRIVE_DATA, BOT_MODE)
            logger.info("Bot mode started.")
        except Exception as bot_err:
            logger.error(f"Failed to start Bot Mode: {bot_err}")
