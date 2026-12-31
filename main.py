import asyncio
import logging
from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from config import load_config
from database import Database
import handlers_user as user
import handlers_payments as payments
import handlers_admin as admin
from services_fulfillment import fulfill_order
from services_ton_watcher import ton_watcher_loop

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)


async def create_webhook_app(bot: Bot, db: Database, config) -> web.Application:
    app = web.Application()

    async def monobank_webhook(request: web.Request) -> web.Response:
        try:
            data = await request.json()
        except Exception:
            return web.Response(status=400, text="Invalid JSON")

        invoice_id = data.get("invoiceId")
        status = data.get("status")
        reference = data.get("reference")
        logger.info("Monobank webhook: invoiceId=%s ref=%s status=%s", invoice_id, reference, status)

        if status == "success":
            order = None
            if reference:
                order = await db.get_order_by_code(reference)
            if not order and invoice_id:
                order = await db.get_order_by_external_id(invoice_id)
            if order:
                await fulfill_order(bot, db, config, order["id"])
        elif status in ("failure", "expired"):
            order = await db.get_order_by_external_id(invoice_id) if invoice_id else None
            if order and order["status"] == "pending":
                await db.mark_order_status(order["id"], "failed")

        return web.Response(status=200, text="ok")

    async def healthcheck(_: web.Request) -> web.Response:
        return web.Response(status=200, text="alive")

    app.router.add_post("/webhook/monobank", monobank_webhook)
    app.router.add_get("/", healthcheck)
    app.router.add_route("HEAD", "/", healthcheck)
    app.router.add_get("/health", healthcheck)
    app.router.add_route("HEAD", "/health", healthcheck)
    return app


async def main() -> None:
    config = load_config()
    db = Database(config.db_path, config.database_url)
    await db.init(config.super_admin_id)

    bot = Bot(token=config.bot_token)
    dp = Dispatcher(storage=MemoryStorage())

    # Прокидываем config и db во все хендлеры
    dp["config"] = config
    dp["db"] = db

    dp.include_router(user.router)
    dp.include_router(payments.router)
    dp.include_router(admin.router)

    # HTTP-сервер для webhook Monobank
    web_app = await create_webhook_app(bot, db, config)
    runner = web.AppRunner(web_app)
    await runner.setup()
    site = web.TCPSite(runner, config.webhook_host, config.webhook_port)
    await site.start()
    logger.info("Webhook server listening on %s:%s", config.webhook_host, config.webhook_port)

    # Фоновая проверка TON-переводов
    ton_task = asyncio.create_task(ton_watcher_loop(bot, db, config))

    try:
        me = await bot.get_me()
        await bot.delete_webhook(drop_pending_updates=False)
        logger.info("Бот запущен: @%s (id=%s)", me.username, me.id)
        await dp.start_polling(bot)
    finally:
        ton_task.cancel()
        await runner.cleanup()
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
