import asyncio
import logging
import aiohttp
from aiogram import Bot

from config import Config
from database import Database
from services_fulfillment import fulfill_order

logger = logging.getLogger(__name__)
TONAPI_BASE = "https://tonapi.io/v2"


async def fetch_incoming_ton_txs(config: Config) -> list[dict]:
    headers = {}
    if config.tonapi_key:
        headers["Authorization"] = f"Bearer {config.tonapi_key}"

    url = f"{TONAPI_BASE}/blockchain/accounts/{config.ton_wallet}/transactions"
    params = {"limit": 30}
    async with aiohttp.ClientSession() as session:
        async with session.get(
            url, params=params, headers=headers, timeout=aiohttp.ClientTimeout(total=15)
        ) as resp:
            if resp.status != 200:
                logger.warning("TonAPI returned HTTP %s", resp.status)
                return []
            data = await resp.json()
            return data.get("transactions", [])


def extract_tx_amount_and_memo(tx: dict) -> tuple[float, str]:
    in_msg = tx.get("in_msg") or {}
    value_nano = int(in_msg.get("value", 0) or 0)
    amount_ton = value_nano / 1_000_000_000

    decoded = in_msg.get("decoded_body") or {}
    memo = str(decoded.get("text") or "").strip()
    return amount_ton, memo


async def ton_watcher_loop(bot: Bot, db: Database, config: Config) -> None:
    if not config.ton_wallet:
        logger.info("TON_WALLET не задан — фоновая проверка TON выключена.")
        return

    logger.info("Запущен TON watcher для кошелька %s", config.ton_wallet)
    while True:
        try:
            pending = await db.get_pending_ton_orders()
            if pending:
                txs = await fetch_incoming_ton_txs(config)
                for order in pending:
                    expected_memo = (order.get("memo") or "").strip()
                    expected_amount = float(order["amount"])
                    if not expected_memo:
                        continue
                    for tx in txs:
                        if not tx.get("success", True):
                            continue
                        tx_amount, tx_memo = extract_tx_amount_and_memo(tx)
                        # Допускаем минимальную погрешность округления
                        if tx_memo == expected_memo and tx_amount + 0.0001 >= expected_amount:
                            logger.info(
                                "Подтверждена TON-оплата для заказа %s (%.4f TON)",
                                order["order_code"],
                                tx_amount,
                            )
                            await fulfill_order(bot, db, config, order["id"])
                            break
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.exception("Ошибка в TON watcher: %s", exc)

        await asyncio.sleep(config.ton_poll_interval)
