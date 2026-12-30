import asyncio, config
from pathlib import Path
from pyrogram import Client
from utils.directoryHandler import backup_drive_data, ensure_drive_data, loadDriveData
from utils.logger import Logger
import os
import signal

logger = Logger(__name__)

multi_clients = {}
work_loads = {}
main_bot = None


async def initialize_clients():
    global multi_clients, work_loads
    logger.info("Initializing Clients")

    try:
        session_cache_path = Path(f"./cache")
        session_cache_path.mkdir(parents=True, exist_ok=True)

        all_tokens = dict((i, t) for i, t in enumerate(config.BOT_TOKENS, start=1))

        async def start_client(client_id, token):
            try:
                logger.info(f"Starting - Bot Client {client_id}")

                client = Client(
                    name=str(client_id),
                    api_id=config.API_ID,
                    api_hash=config.API_HASH,
                    bot_token=token,
                    workdir=session_cache_path,
                )
                client.loop = asyncio.get_running_loop()
                await client.start()
                multi_clients[client_id] = client
                work_loads[client_id] = 0
                try:
                    await client.send_message(
                        config.STORAGE_CHANNEL,
                        f"Started - Bot Client {client_id}",
                    )
                except Exception as msg_err:
                    logger.warning(
                        f"Client {client_id} started, but failed to send startup message to STORAGE_CHANNEL ({config.STORAGE_CHANNEL}): {msg_err}"
                    )

                logger.info(f"Started - Bot Client {client_id}")
            except Exception as e:
                logger.error(
                    f"Failed To Start Bot Client - {client_id} Error: {e}"
                )

        await asyncio.gather(
            *[
                start_client(client_id, client)
                for client_id, client in all_tokens.items()
            ]
        )
        # If no worker BOT_TOKENS were supplied, use MAIN_BOT_TOKEN as the
        # worker client too. This prevents startup from failing before drive data
        # can be loaded on deployments that configure only the main bot token.
        if len(multi_clients) == 0 and config.MAIN_BOT_TOKEN:
            try:
                from utils.bot_mode import main_bot
                if not getattr(main_bot, "is_connected", False):
                    await main_bot.start()
                logger.info("MAIN_BOT_TOKEN initialized as the fallback Telegram worker.")
            except Exception as e:
                logger.error(f"Failed to initialize MAIN_BOT_TOKEN as worker: {e}")

        if len(multi_clients) == 0:
            logger.warning("No BOT_TOKENS worker clients initialized.")
        else:
            logger.info(f"Clients Initialized Successfully ({len(multi_clients)} bot worker(s))")

        # Load drive data (with safe fallback even if Telegram backup is unreachable)
        await loadDriveData()

        # Start the backup drive data task
        asyncio.create_task(backup_drive_data())
    except Exception as e:
        logger.error(f"Client initialization failed: {e}", exc_info=True)
        ensure_drive_data()


def get_client() -> Client:
    global multi_clients, work_loads

    if len(multi_clients) == 0:
        # Fallback to the main bot when no separate worker BOT_TOKENS exist.
        try:
            from utils.bot_mode import main_bot
            if getattr(main_bot, "is_connected", False):
                return main_bot
        except Exception:
            pass

        raise RuntimeError(
            "No Telegram client is connected. Set BOT_TOKENS or a valid MAIN_BOT_TOKEN, "
            "and verify API_ID, API_HASH and STORAGE_CHANNEL."
        )

    index = min(work_loads, key=work_loads.get)
    work_loads[index] += 1
    return multi_clients[index]
