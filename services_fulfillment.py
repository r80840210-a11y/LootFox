import html
import logging
import aiohttp
from typing import Optional
from aiogram import Bot

from config import Config
from database import Database

logger = logging.getLogger(__name__)

PAYMENT_LABELS = {
    "balance": "Баланс (UAH)",
    "mono": "Monobank (Карта / Apple Pay / Google Pay)",
    "stars": "Telegram Stars (XTR)",
    "ton": "Крипта TON",
}


def _esc(value) -> str:
    return html.escape(str(value or ""))


async def _build_user_block(db: Database, user_id: int) -> str:
    user = await db.get_user(user_id)
    orders = await db.get_user_orders(user_id, limit=500)
    paid_count = sum(1 for o in orders if o["status"] in ("paid", "delivered"))

    if user:
        full_name = _esc(user.get("full_name") or "Без имени")
        username_raw = (user.get("username") or "").strip().lstrip("@")
        username_str = f"@{_esc(username_raw)}" if username_raw else "нет"
        balance_str = (
            f"{float(user.get('balance_uah') or 0):.2f} UAH / "
            f"{int(user.get('balance_stars') or 0)} ⭐ / "
            f"{float(user.get('balance_ton') or 0):.4f} TON"
        )
    else:
        full_name = "Неизвестен"
        username_str = "нет"
        balance_str = "—"

    profile_link = f'<a href="tg://user?id={user_id}">{full_name}</a>'
    return (
        f"👤 <b>Покупатель:</b> {profile_link}\n"
        f"• Username: {username_str}\n"
        f"• Telegram ID: <code>{user_id}</code>\n"
        f"• Текущий баланс: <b>{balance_str}</b>\n"
        f"• Оплаченных заказов (всего): <b>{paid_count}</b>"
    )


def _format_amount(amount, currency: str) -> str:
    cur = str(currency or "")
    val = float(amount or 0)
    if cur == "XTR":
        return f"{int(val)} ⭐ (XTR)"
    if cur == "TON":
        return f"{val:.4f} TON"
    return f"{val:.2f} {cur}"


def _build_payment_block(order: dict) -> str:
    method_key = str(order.get("payment_method") or "")
    method_label = PAYMENT_LABELS.get(method_key, method_key or "—")
    lines = [
        f"💳 <b>Оплата:</b> {_esc(method_label)}",
        f"• Сумма: <b>{_format_amount(order.get('amount'), order.get('currency', ''))}</b>",
    ]
    if order.get("external_id"):
        lines.append(f"• ID платежа: <code>{_esc(order['external_id'])}</code>")
    if order.get("memo"):
        lines.append(f"• Memo: <code>{_esc(order['memo'])}</code>")
    lines.append(f"• Создан (UTC): <code>{_esc(order.get('created_at') or '—')}</code>")
    lines.append(f"• Оплачен (UTC): <code>{_esc(order.get('paid_at') or '—')}</code>")
    return "\n".join(lines)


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

    # Пополнение баланса (UAH / Telegram Stars / TON)
    if order["order_type"] == "topup":
        cur = str(order.get("currency") or "UAH")
        if cur == "XTR":
            await db.add_balance_stars(user_id, int(order["amount"]))
            added_str = f"+{int(order['amount'])} ⭐"
        elif cur == "TON":
            await db.add_balance_ton(user_id, float(order["amount"]))
            added_str = f"+{float(order['amount']):.4f} TON"
        else:
            await db.add_balance(user_id, float(order["amount"]))
            added_str = f"+{float(order['amount']):.2f} UAH"
        await db.mark_order_paid(order_id, delivered_code="TOPUP")
        order = await db.get_order_by_id(order_id) or order
        await bot.send_message(
            user_id,
            f"✅ Оплата получена! Баланс пополнен на <b>{added_str}</b>.\n"
            f"Заказ: <code>{order['order_code']}</code>",
            parse_mode="HTML",
        )
        user_block = await _build_user_block(db, user_id)
        pay_block = _build_payment_block(order)
        await notify_admins(
            bot,
            db,
            config,
            f"💰 <b>ПОПОЛНЕНИЕ БАЛАНСА</b>\n"
            f"🧾 Заказ: <code>{_esc(order['order_code'])}</code>\n"
            f"📌 Статус: <b>paid</b>\n\n"
            f"{user_block}\n\n"
            f"{pay_block}",
        )
        return True

    # Выдача цифрового товара
    product = await db.get_product(order["product_id"])
    is_api = bool(product and product.get("supplier_sku") and config.supplier_mode == "api")
    code: Optional[str] = None

    if is_api:
        code = await fetch_code_from_supplier_api(config, product["supplier_sku"], order["order_code"])
    else:
        code = await db.reserve_and_take_code(order["product_id"], order_id)

    if code:
        await db.mark_order_delivered(order_id, code)
        order = await db.get_order_by_id(order_id) or order
        fresh_product = await db.get_product(order["product_id"]) if order.get("product_id") else None
        stock_str = (
            f"API поставщика (SKU: {_esc(product['supplier_sku'])})"
            if is_api
            else f"Локальный склад (осталось: <b>{fresh_product['stock']} шт.</b>)" if fresh_product else "Локальный склад"
        )
        await bot.send_message(
            user_id,
            f"✅ <b>Оплата прошла! Твой товар:</b>\n\n"
            f"📦 {order['product_name']}\n"
            f"🧾 Заказ: <code>{order['order_code']}</code>\n\n"
            f"🔑 Код / данные:\n<code>{code}</code>",
            parse_mode="HTML",
        )
        user_block = await _build_user_block(db, user_id)
        pay_block = _build_payment_block(order)
        await notify_admins(
            bot,
            db,
            config,
            f"🛒 <b>НОВАЯ ПРОДАЖА — ЗАКАЗ ВЫДАН</b>\n"
            f"🧾 Заказ: <code>{_esc(order['order_code'])}</code>\n"
            f"📦 Товар: <b>{_esc(order['product_name'])}</b> (ID товара: <code>{order.get('product_id') or '—'}</code>)\n"
            f"🚚 Выдача: {stock_str}\n"
            f"🔑 Выданный код:\n<code>{_esc(code)}</code>\n\n"
            f"{user_block}\n\n"
            f"{pay_block}",
        )
        return True

    # Если коды закончились или поставщик не ответил — фиксируем оплату и зовём админа
    await db.mark_order_paid(order_id)
    order = await db.get_order_by_id(order_id) or order
    await bot.send_message(
        user_id,
        f"✅ Оплата за заказ <code>{order['order_code']}</code> получена!\n"
        "⏳ Товар временно закончился на автовыдаче — администратор уже получил уведомление и выдаст код вручную в ближайшее время.",
        parse_mode="HTML",
    )
    user_block = await _build_user_block(db, user_id)
    pay_block = _build_payment_block(order)
    reason = (
        f"API поставщика не вернул код (SKU: {_esc(product['supplier_sku'])})"
        if is_api
        else "На локальном складе закончились коды"
    )
    await notify_admins(
        bot,
        db,
        config,
        f"⚠️ <b>ОПЛАЧЕН, НО НЕТ КОДА В НАЛИЧИИ!</b>\n"
        f"🧾 Заказ: <code>{_esc(order['order_code'])}</code>\n"
        f"📦 Товар: <b>{_esc(order['product_name'])}</b> (ID товара: <code>{order.get('product_id') or '—'}</code>)\n"
        f"❗ Причина: {reason}\n\n"
        f"{user_block}\n\n"
        f"{pay_block}\n\n"
        "Выдай код покупателю вручную и пополни остаток.",
    )
    return False


async def notify_admins(bot: Bot, db: Database, config: Optional[Config], text: str) -> None:
    admins = await db.list_admins()
    admin_ids: list[int] = []
    seen: set[int] = set()
    for adm in admins:
        uid = int(adm["user_id"])
        if uid not in seen:
            seen.add(uid)
            admin_ids.append(uid)
    if config and config.super_admin_id and config.super_admin_id not in seen:
        admin_ids.append(config.super_admin_id)

    for uid in admin_ids:
        try:
            await bot.send_message(uid, text, parse_mode="HTML")
        except Exception:
            pass


async def notify_admins_promo(
    bot: Bot,
    db: Database,
    config: Optional[Config],
    tg_user,
    promo_code: str,
    amount_uah: float,
) -> None:
    """Подробное уведомление админам об активации промокода пользователем."""
    from database import utc_now

    user_id = tg_user.id
    user = await db.get_user(user_id)
    orders = await db.get_user_orders(user_id, limit=500)
    paid_count = sum(1 for o in orders if o["status"] in ("paid", "delivered"))

    full_name = _esc(getattr(tg_user, "full_name", None) or (user.get("full_name") if user else "Без имени"))
    username_raw = (getattr(tg_user, "username", None) or (user.get("username") if user else "") or "").strip().lstrip("@")
    username_str = f"@{_esc(username_raw)}" if username_raw else "нет"
    lang_code = _esc(getattr(tg_user, "language_code", None) or "не указан")
    is_prem = "Да" if getattr(tg_user, "is_premium", False) else "Нет"

    if user:
        bal_str = (
            f"{float(user.get('balance_uah') or 0):.2f} UAH / "
            f"{int(user.get('balance_stars') or 0)} ⭐ / "
            f"{float(user.get('balance_ton') or 0):.4f} TON"
        )
    else:
        bal_str = "—"

    promos = await db.list_promocodes()
    promo = next((p for p in promos if p["code"].upper() == promo_code.upper()), None)
    uses_str = f"{promo['used_count']}/{promo['max_uses']}" if promo else "—"

    profile_link = f'<a href="tg://user?id={user_id}">{full_name}</a>'
    text = (
        f"🎁 <b>АКТИВАЦИЯ ПРОМОКОДА</b>\n"
        f"• Промокод: <code>{_esc(promo_code.upper())}</code>\n"
        f"• Начислено: <b>+{float(amount_uah):.2f} UAH</b>\n"
        f"• Использований: <b>{uses_str}</b>\n"
        f"• Время (UTC): <code>{utc_now()}</code>\n\n"
        f"👤 <b>Пользователь:</b> {profile_link}\n"
        f"• Username: {username_str}\n"
        f"• Telegram ID: <code>{user_id}</code>\n"
        f"• Язык Telegram: <code>{lang_code}</code>\n"
        f"• Telegram Premium: <b>{is_prem}</b>\n"
        f"• Баланс после активации: <b>{bal_str}</b>\n"
        f"• Оплаченных заказов (всего): <b>{paid_count}</b>"
    )
    await notify_admins(bot, db, config, text)
