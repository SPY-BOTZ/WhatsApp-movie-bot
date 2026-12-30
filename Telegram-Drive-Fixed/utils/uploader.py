from utils.clients import get_client
from pyrogram import Client
from pyrogram.types import Message
from config import STORAGE_CHANNEL
import os
from utils.logger import Logger
from urllib.parse import unquote_plus

logger = Logger(__name__)
PROGRESS_CACHE = {}
STOP_TRANSMISSION = []


async def progress_callback(current, total, id, client: Client, file_path):
    global PROGRESS_CACHE, STOP_TRANSMISSION

    PROGRESS_CACHE[id] = ("running", current, total)
    if id in STOP_TRANSMISSION:
        logger.info(f"Stopping transmission {id}")
        client.stop_transmission()
        try:
            os.remove(file_path)
        except:
            pass


async def start_file_uploader(
    file_path, id, directory_path, filename, file_size, delete=True
):
    global PROGRESS_CACHE
    from utils.directoryHandler import ensure_drive_data
    DRIVE_DATA = ensure_drive_data()

    logger.info(f"Uploading file {file_path} {id}")

    client: Client = get_client()

    PROGRESS_CACHE[id] = ("running", 0, 0)

    message: Message = await client.send_document(
        STORAGE_CHANNEL,
        file_path,
        progress=progress_callback,
        progress_args=(id, client, file_path),
        disable_notification=True,
    )
    media_obj = (
        message.photo
        or message.document
        or message.video
        or message.audio
        or message.sticker
    )
    size = media_obj.file_size
    unique_id = getattr(media_obj, "file_unique_id", None)

    filename = unquote_plus(filename)

    DRIVE_DATA.new_file(
        directory_path,
        filename,
        message.id,
        size,
        chat_id=STORAGE_CHANNEL,
        unique_id=unique_id,
    )
    PROGRESS_CACHE[id] = ("completed", size, size)

    logger.info(f"Uploaded file {file_path} {id}")

    if delete:
        try:
            os.remove(file_path)
        except Exception as e:
            pass
