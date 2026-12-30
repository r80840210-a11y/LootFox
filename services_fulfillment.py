import logging
import aiohttp
from typing import Optional
from aiogram import Bot

from config import Config
from database import Database

logger = logging.getLogger(__name__)


async def fetch_code_from_supplier_api(config: Config, sku: str, order_code: str) -> Optional[str]:
    """
    Заготовка под подключение внешнего API поставщика (Reloadly, eSIM Access и т.д.).
    Ожидает JSON-ответ вида {"code": "XXXX-YYYY-ZZZZ"}.
    Подстрой URL и поля под документацию конкретного поставщика.
    """
    if not (config.supplier_api_url and config.supplier_api_key):
        return None

    headers = {
        "Authorization": f"Bearer {config.supplier_api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "sku": sku,
        "reference": order_code,
        "quantity": 1,
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{config.supplier_api_url}/orders",
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status not in (200, 201):
                    text = await resp.text()
                    logger.error("Supplier API error %s: %s", resp.status, text)
                    return None
                data = await resp.json()
                return data.get("code") or data.get("voucher") or data.get("data", {}).get("code")
    except Exception as exc:
        logger.exception("Supplier API request failed: %s", exc)
        return None


async def fulfill_order(bot: Bot, db: Database, config: Config, order_id: int) -> bool:
    """
    Единая точка выдачи заказа после подтверждения оплаты (Balance / Monobank / Stars / TON).
    Идемпотентна: не выдаст товар дважды.
    """
    order = await db.get_order_by_id(order_id)
    if not order:
        return False
    if order["status"] in ("delivered", "paid"):
        return True

    user_id = order["user_id"]

    # Пополнение баланса (в гривнах)
    if order["order_type"] == "topup":
        await db.add_balance(user_id, float(order["amount"]))
        await db.mark_order_paid(order_id, delivered_code="TOPUP")
        await bot.send_message(
            user_id,
            f"✅ Оплата получена! Баланс пополнен на <b>+{order['amount']:.2f} грн</b>.\n"
            f"Заказ: <code>{order['order_code']}</code>",
            parse_mode="HTML",
        )
        await notify_admins(
            bot,
            db,
            f"💰 Пополнение баланса #{order['order_code']}\n"
            f"Пользователь: <code>{user_id}</code>\n"
            f"Сумма: {order['amount']:.2f} {order['currency']} ({order['payment_method']})",
        )
        return True

    # Выдача цифрового товара
    product = await db.get_product(order["product_id"])
    code: Optional[str] = None

    if product and product.get("supplier_sku") and config.supplier_mode == "api":
        code = await fetch_code_from_supplier_api(config, product["supplier_sku"], order["order_code"])
    else:
        code = await db.reserve_and_take_code(order["product_id"], order_id)

    if code:
        await db.mark_order_delivered(order_id, code)
        await bot.send_message(
            user_id,
            f"✅ <b>Оплата прошла! Твой товар:</b>\n\n"
            f"📦 {order['product_name']}\n"
            f"🧾 Заказ: <code>{order['order_code']}</code>\n\n"
            f"🔑 Код / данные:\n<code>{code}</code>",
            parse_mode="HTML",
        )
        await notify_admins(
            bot,
            db,
            f"🛒 Новая продажа #{order['order_code']}\n"
            f"Товар: {order['product_name']}\n"
            f"Сумма: {order['amount']} {order['currency']} ({order['payment_method']})\n"
            f"Покупатель: <code>{user_id}</code>",
        )
        return True

    # Если коды закончились или поставщик не ответил — фиксируем оплату и зовём админа
    await db.mark_order_paid(order_id)
    await bot.send_message(
        user_id,
        f"✅ Оплата за заказ <code>{order['order_code']}</code> получена!\n"
        "⏳ Товар временно закончился на автовыдаче — администратор уже получил уведомление и выдаст код вручную в ближайшее время.",
        parse_mode="HTML",
    )
    await notify_admins(
        bot,
        db,
        f"⚠️ <b>ОПЛАЧЕН, НО НЕТ КОДА В НАЛИЧИИ!</b>\n"
        f"Заказ: <code>{order['order_code']}</code>\n"
        f"Товар: {order['product_name']}\n"
        f"Покупатель: <code>{user_id}</code>\n"
        "Выдай код вручную и пополни остаток.",
    )
    return False


async def notify_admins(bot: Bot, db: Database, text: str) -> None:
    admins = await db.list_admins()
    for adm in admins:
        try:
            await bot.send_message(adm["user_id"], text, parse_mode="HTML")
        except Exception:
            pass
