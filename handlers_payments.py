import secrets
from aiogram import Router, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    Message,
    LabeledPrice,
    PreCheckoutQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)

from config import Config
from database import Database
from keyboards import back_to_menu_kb
from services_fulfillment import fulfill_order
from services_monobank import MonobankClient
from media_utils import send_banner, edit_banner
from states import UserStates

router = Router()


def make_order_code() -> str:
    return f"ORD-{secrets.token_hex(3).upper()}"


@router.callback_query(F.data == "topup_balance")
async def cb_topup_balance(call: CallbackQuery, state: FSMContext, db: Database, config: Config):
    if await db.is_maintenance() and not await db.is_admin(call.from_user.id):
        await call.answer(
            "🛠 В боте идут тех. работы — добавляем обновление. Пополнение временно недоступно.",
            show_alert=True,
        )
        return
    if not config.mono_token:
        await call.answer(
            "Пополнение картой пока не настроено (нет MONO_TOKEN). Используй промокод или прямую оплату.",
            show_alert=True,
        )
        return
    await state.set_state(UserStates.waiting_topup_amount)
    await edit_banner(call, 
        "💳 Введи сумму пополнения в гривнах (минимум 10 грн, например: <code>200</code>):",
        reply_markup=back_to_menu_kb(),
        parse_mode="HTML",
    )
    await call.answer()


@router.message(UserStates.waiting_topup_amount)
async def msg_topup_amount(message: Message, state: FSMContext, db: Database, config: Config):
    if await db.is_maintenance() and not await db.is_admin(message.from_user.id):
        await state.clear()
        await message.answer(
            "🛠 В боте идут тех. работы — добавляем обновление. Пополнение временно недоступно.",
            reply_markup=back_to_menu_kb(),
        )
        return
    raw = (message.text or "").replace(",", ".").strip()
    try:
        amount = round(float(raw), 2)
    except ValueError:
        await message.answer("Введи число, например <code>150</code>.", parse_mode="HTML")
        return
    if amount < 10:
        await message.answer("Минимальная сумма пополнения — 10 грн.")
        return

    await state.clear()
    order_code = make_order_code()
    order_id = await db.create_order(
        order_code=order_code,
        user_id=message.from_user.id,
        order_type="topup",
        product_id=None,
        product_name=f"Пополнение баланса на {amount:.2f} грн",
        payment_method="mono",
        amount=amount,
        currency="UAH",
    )
    mono = MonobankClient(config.mono_token, config.webhook_base_url)
    try:
        inv = await mono.create_invoice(order_code, amount, f"Пополнение баланса {order_code}")
    except Exception as exc:
        await db.mark_order_status(order_id, "failed")
        await message.answer(f"❌ Не удалось создать счёт Monobank: {exc}", reply_markup=back_to_menu_kb())
        return

    await db.set_order_external_id(order_id, inv["invoiceId"])
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💳 Оплатить (Карта / Apple Pay / Google Pay)", url=inv["pageUrl"])],
            [InlineKeyboardButton(text="🔄 Проверить оплату", callback_data=f"check_mono:{order_id}")],
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")],
        ]
    )
    await send_banner(
        message,
        f"🧾 Счёт <code>{order_code}</code> создан!\n"
        f"Сумма: <b>{amount:.2f} грн</b>\n\n"
        "Оплати по кнопке ниже — баланс пополнится автоматически.",
        reply_markup=kb,
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("buy:"))
async def cb_buy_product(call: CallbackQuery, bot: Bot, db: Database, config: Config):
    if await db.is_maintenance() and not await db.is_admin(call.from_user.id):
        await call.answer(
            "🛠 В боте идут тех. работы — добавляем обновление. Покупки временно недоступны, попробуй позже!",
            show_alert=True,
        )
        return
    _, method, prod_id_raw = call.data.split(":")
    product_id = int(prod_id_raw)
    product = await db.get_product(product_id)
    if not product or not product["is_active"]:
        await call.answer("Товар недоступен", show_alert=True)
        return

    is_api_item = bool(product.get("supplier_sku") and config.supplier_mode == "api")
    if not is_api_item and product["stock"] <= 0:
        await call.answer("Товар временно закончился", show_alert=True)
        return

    order_code = make_order_code()

    # 1) Оплата с баланса (UAH)
    if method == "balance":
        ok = await db.deduct_balance(call.from_user.id, float(product["price_uah"]))
        if not ok:
            await call.answer("Недостаточно средств на балансе! Пополни баланс или выбери другой способ.", show_alert=True)
            return
        order_id = await db.create_order(
            order_code=order_code,
            user_id=call.from_user.id,
            order_type="product",
            product_id=product_id,
            product_name=product["name"],
            payment_method="balance",
            amount=float(product["price_uah"]),
            currency="UAH",
        )
        await call.answer("Оплата с баланса принята!")
        await fulfill_order(bot, db, config, order_id)
        return

    # 2) Оплата Monobank (ФОП: карта, Apple Pay, Google Pay)
    if method == "mono":
        if not config.mono_token:
            await call.answer("Оплата картой пока не подключена.", show_alert=True)
            return
        order_id = await db.create_order(
            order_code=order_code,
            user_id=call.from_user.id,
            order_type="product",
            product_id=product_id,
            product_name=product["name"],
            payment_method="mono",
            amount=float(product["price_uah"]),
            currency="UAH",
        )
        mono = MonobankClient(config.mono_token, config.webhook_base_url)
        try:
            inv = await mono.create_invoice(order_code, float(product["price_uah"]), product["name"])
        except Exception as exc:
            await db.mark_order_status(order_id, "failed")
            await call.message.answer(f"❌ Ошибка Monobank: {exc}")
            await call.answer()
            return
        await db.set_order_external_id(order_id, inv["invoiceId"])
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="💳 Оплатить (Карта / Apple Pay / Google Pay)", url=inv["pageUrl"])],
                [InlineKeyboardButton(text="🔄 Проверить оплату", callback_data=f"check_mono:{order_id}")],
                [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")],
            ]
        )
        await edit_banner(call, 
            f"🧾 Заказ <code>{order_code}</code>\n"
            f"📦 {product['name']}\n"
            f"💵 К оплате: <b>{product['price_uah']:.2f} грн</b>\n\n"
            "Нажми кнопку ниже. После оплаты код прилетит автоматически.",
            reply_markup=kb,
            parse_mode="HTML",
        )
        await call.answer()
        return

    # 3) Оплата Telegram Stars (XTR)
    if method == "stars":
        stars_price = int(product["price_stars"])
        if stars_price <= 0:
            await call.answer("Оплата звёздами для этого товара недоступна.", show_alert=True)
            return
        order_id = await db.create_order(
            order_code=order_code,
            user_id=call.from_user.id,
            order_type="product",
            product_id=product_id,
            product_name=product["name"],
            payment_method="stars",
            amount=float(stars_price),
            currency="XTR",
        )
        await bot.send_invoice(
            chat_id=call.from_user.id,
            title=product["name"],
            description=product["description"] or f"Заказ {order_code}",
            payload=f"order:{order_id}",
            currency="XTR",
            prices=[LabeledPrice(label=product["name"], amount=stars_price)],
        )
        await call.answer()
        return

    # 4) Оплата TON (напрямую на кошелёк с уникальным memo)
    if method == "ton":
        ton_price = float(product["price_ton"])
        if not config.ton_wallet or ton_price <= 0:
            await call.answer("Оплата TON для этого товара недоступна.", show_alert=True)
            return
        memo = order_code
        await db.create_order(
            order_code=order_code,
            user_id=call.from_user.id,
            order_type="product",
            product_id=product_id,
            product_name=product["name"],
            payment_method="ton",
            amount=ton_price,
            currency="TON",
            memo=memo,
        )
        await edit_banner(call, 
            f"💎 <b>Оплата в TON</b>\n\n"
            f"📦 Товар: {product['name']}\n"
            f"💰 Сумма: <code>{ton_price}</code> TON\n"
            f"👛 Кошелёк:\n<code>{config.ton_wallet}</code>\n"
            f"📝 Обязательный комментарий (memo):\n<code>{memo}</code>\n\n"
            "⚠️ <b>Обязательно укажи комментарий</b>, иначе бот не сможет найти твой платёж.\n"
            "Как только перевод поступит в сеть, бот сам отправит код (обычно 15–40 сек).",
            reply_markup=back_to_menu_kb(),
            parse_mode="HTML",
        )
        await call.answer()


@router.callback_query(F.data.startswith("check_mono:"))
async def cb_check_mono(call: CallbackQuery, bot: Bot, db: Database, config: Config):
    order_id = int(call.data.split(":")[1])
    order = await db.get_order_by_id(order_id)
    if not order or not order.get("external_id"):
        await call.answer("Счёт не найден", show_alert=True)
        return
    if order["status"] in ("paid", "delivered"):
        await call.answer("Заказ уже оплачен и выдан!", show_alert=True)
        return

    mono = MonobankClient(config.mono_token, config.webhook_base_url)
    try:
        st = await mono.get_invoice_status(order["external_id"])
    except Exception as exc:
        await call.answer(f"Ошибка проверки: {exc}", show_alert=True)
        return

    status = st.get("status", "")
    if status == "success":
        await call.answer("Оплата подтверждена! Выдаём товар...", show_alert=True)
        await fulfill_order(bot, db, config, order_id)
    elif status in ("failure", "expired"):
        await db.mark_order_status(order_id, "failed")
        await call.answer(f"Платёж не прошёл (статус: {status}).", show_alert=True)
    else:
        await call.answer("Платёж ещё не поступил. Подожди пару секунд и проверь снова.", show_alert=True)


@router.pre_checkout_query()
async def on_pre_checkout(query: PreCheckoutQuery, db: Database):
    if await db.is_maintenance() and not await db.is_admin(query.from_user.id):
        await query.answer(
            ok=False,
            error_message="🛠 В боте идут технические работы — добавляем обновление. Попробуй оплатить позже.",
        )
        return
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def on_successful_payment(message: Message, bot: Bot, db: Database, config: Config):
    payload = message.successful_payment.invoice_payload or ""
    if payload.startswith("order:"):
        order_id = int(payload.split(":")[1])
        await fulfill_order(bot, db, config, order_id)
