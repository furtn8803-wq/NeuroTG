import asyncio
import logging
from aiohttp import web, ClientSession
import os

# -----------------------
# Логирование
# -----------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# -----------------------
# HTTP-сервер
# -----------------------
async def handle(request):
    return web.Response(text="Bot is alive!")

async def start_server():
    app = web.Application()
    app.router.add_get("/", handle)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))  # Render даёт PORT через env
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logger.info(f"[Render] Web server started on port {port}")

# -----------------------
# Self-ping
# -----------------------
async def self_ping():
    hostname = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
    if not hostname:
        logger.warning("[self-ping] RENDER_EXTERNAL_HOSTNAME not found. Skipping self-ping.")
        return

    url = f"https://{hostname}/"
    logger.info(f"[self-ping] Starting self-ping to {url}")

    async with ClientSession() as session:
        while True:
            try:
                async with session.get(url) as response:
                    if response.status == 200:
                        logger.info("[self-ping] ✅ Ping successful")
                    else:
                        logger.warning(f"[self-ping] ⚠️ Unexpected status: {response.status}")
            except Exception as e:
                logger.error(f"[self-ping] ❌ Ping failed: {e}")
            await asyncio.sleep(300)  # каждые 5 минут

# -----------------------
# Функция запуска
# -----------------------
def keep_alive():
    loop = asyncio.get_event_loop()
    loop.create_task(start_server())
    loop.create_task(self_ping())