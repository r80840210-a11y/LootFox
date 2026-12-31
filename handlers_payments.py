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
from keyboards import back_to_menu_kb, topup_methods_kb
from services_fulfillment import fulfill_order
from services_monobank import MonobankClient
from media_utils import send_banner, edit_banner
from states import UserStates

router = Router()


def make_order_code() -> str:
    return f"ORD-{secrets.token_hex(3).upper()}"


@router.callback_query(F.data == "topup_balance")
async def cb_topup_balance(call: CallbackQuery, state: FSMContext, db: Database, config: Config):
    await state.clear()
    if not await db.is_admin(call.from_user.id) and await db.is_banned(call.from_user.id):
        await call.answer("🚫 Ваш аккаунт заблокирован.", show_alert=True)
        return
    if await db.is_maintenance() and not await db.is_admin(call.from_user.id):
        await call.answer(
            "🛠 В боте идут тех. работы — добавляем обновление. Пополнение временно недоступно.",
            show_alert=True,
        )
        return
    await edit_banner(
        call,
        "💰 <b>Пополнение баланса</b>\n\nВыберите способ оплаты:",
        reply_markup=topup_methods_kb(has_mono=bool(config.mono_token), has_ton=bool(config.ton_wallet)),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data == "topup:mono")
async def cb_topup_mono(call: CallbackQuery, state: FSMContext, db: Database, config: Config):
    if await db.is_maintenance() and not await db.is_admin(call.from_user.id):
        await call.answer("🛠 В боте идут тех. работы.", show_alert=True)
        return
    if not config.mono_token:
        await call.answer("Пополнение в UAH (Monobank) пока не настроено.", show_alert=True)
        return
    await state.set_state(UserStates.waiting_topup_amount)
    await edit_banner(
        call,
        "₴ <b>Пополнение баланса (UAH)</b>\n\n"
        "Введи сумму пополнения в гривнах (минимум 10 грн, например: <code>200</code>):",
        reply_markup=back_to_menu_kb(),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data == "topup:stars")
async def cb_topup_stars(call: CallbackQuery, state: FSMContext, db: Database):
    if await db.is_maintenance() and not await db.is_admin(call.from_user.id):
        await call.answer("🛠 В боте идут тех. работы.", show_alert=True)
        return
    await state.set_state(UserStates.waiting_topup_stars)
    await edit_banner(
        call,
        "⭐️ <b>Пополнение баланса (Telegram Stars)</b>\n\n"
        "Введи количество звёзд (целое число, минимум 1, например: <code>100</code>):",
        reply_markup=back_to_menu_kb(),
        parse_mode="HTML",
    )
    await call.answer()


@router.message(UserStates.waiting_topup_stars)
async def msg_topup_stars(message: Message, state: FSMContext, bot: Bot, db: Database):
    if await db.is_maintenance() and not await db.is_admin(message.from_user.id):
        await state.clear()
        await message.answer("🛠 В боте идут тех. работы.", reply_markup=back_to_menu_kb())
        return
    raw = (message.text or "").strip()
    if not raw.isdigit() or int(raw) < 1:
        await message.answer("Введи целое число звёзд >= 1, например: <code>100</code>.", parse_mode="HTML")
        return
    stars_amount = int(raw)
    await state.clear()
    order_code = make_order_code()
    order_id = await db.create_order(
        order_code=order_code,
        user_id=message.from_user.id,
        order_type="topup",
        product_id=None,
        product_name=f"Пополнение баланса на {stars_amount} ⭐",
        payment_method="stars",
        amount=float(stars_amount),
        currency="XTR",
    )
    await bot.send_invoice(
        chat_id=message.from_user.id,
        title=f"Пополнение баланса ({stars_amount} ⭐)",
        description=f"Заказ {order_code} — пополнение баланса Telegram Stars",
        payload=f"order:{order_id}",
        currency="XTR",
        prices=[LabeledPrice(label=f"{stars_amount} ⭐", amount=stars_amount)],
    )


@router.callback_query(F.data == "topup:ton")
async def cb_topup_ton(call: CallbackQuery, state: FSMContext, db: Database, config: Config):
    if await db.is_maintenance() and not await db.is_admin(call.from_user.id):
        await call.answer("🛠 В боте идут тех. работы.", show_alert=True)
        return
    if not config.ton_wallet:
        await call.answer("Пополнение в TON пока не настроено.", show_alert=True)
        return
    await state.set_state(UserStates.waiting_topup_ton)
    await edit_banner(
        call,
        "💎 <b>Пополнение баланса (TON)</b>\n\n"
        "Введи сумму в TON (минимум 0.1 TON, например: <code>1.5</code>):",
        reply_markup=back_to_menu_kb(),
        parse_mode="HTML",
    )
    await call.answer()


@router.message(UserStates.waiting_topup_ton)
async def msg_topup_ton(message: Message, state: FSMContext, db: Database, config: Config):
    if await db.is_maintenance() and not await db.is_admin(message.from_user.id):
        await state.clear()
        await message.answer("🛠 В боте идут тех. работы.", reply_markup=back_to_menu_kb())
        return
    raw = (message.text or "").replace(",", ".").strip()
    try:
        amount = round(float(raw), 4)
    except ValueError:
        await message.answer("Введи число, например: <code>1.5</code>.", parse_mode="HTML")
        return
    if amount < 0.1:
        await message.answer("Минимальная сумма пополнения — 0.1 TON.")
        return
    await state.clear()
    order_code = make_order_code()
    order_id = await db.create_order(
        order_code=order_code,
        user_id=message.from_user.id,
        order_type="topup",
        product_id=None,
        product_name=f"Пополнение баланса на {amount} TON",
        payment_method="ton",
        amount=amount,
        currency="TON",
        memo=order_code,
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отменить пополнение", callback_data=f"cancel_order:{order_id}")],
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")],
        ]
    )
    await send_banner(
        message,
        f"💎 <b>Пополнение баланса в TON</b>\n\n"
        f"🧾 Счёт: <code>{order_code}</code>\n"
        f"💰 Сумма: <code>{amount}</code> TON\n"
        f"👛 Кошелёк:\n<code>{config.ton_wallet}</code>\n"
        f"📝 Обязательный комментарий (memo):\n<code>{order_code}</code>\n\n"
        "⚠️ <b>Обязательно укажи комментарий</b> — как только перевод придёт, баланс пополнится автоматически (15–40 сек).",
        reply_markup=kb,
        parse_mode="HTML",
    )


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
            [InlineKeyboardButton(text="❌ Отменить покупку", callback_data=f"cancel_order:{order_id}")],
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
    if not await db.is_admin(call.from_user.id) and await db.is_banned(call.from_user.id):
        await call.answer("🚫 Ваш аккаунт заблокирован.", show_alert=True)
        return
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
        await call.answer("😔 Пока нет в наличии. Зайди чуть позже!", show_alert=True)
        return

    disc = await db.get_discount()
    pct = disc["percent"] if disc["enabled"] else 0
    if pct > 0:
        product = dict(product)
        product["price_uah"] = round(float(product["price_uah"]) * (100 - pct) / 100.0, 2)
        if product["price_stars"] > 0:
            product["price_stars"] = max(1, round(int(product["price_stars"]) * (100 - pct) / 100.0))
        if product["price_ton"] > 0:
            product["price_ton"] = round(float(product["price_ton"]) * (100 - pct) / 100.0, 4)

    order_code = make_order_code()

    # 1b) Оплата с баланса Stars
    if method == "bal_stars":
        stars_price = int(product["price_stars"])
        if stars_price <= 0:
            await call.answer("Оплата звёздами для этого товара недоступна.", show_alert=True)
            return
        ok = await db.deduct_balance_stars(call.from_user.id, stars_price)
        if not ok:
            await call.answer("Недостаточно Stars на балансе! Пополни баланс или выбери другой способ.", show_alert=True)
            return
        order_id = await db.create_order(
            order_code=order_code,
            user_id=call.from_user.id,
            order_type="product",
            product_id=product_id,
            product_name=product["name"],
            payment_method="balance",
            amount=float(stars_price),
            currency="XTR",
        )
        await call.answer("Оплата с баланса Stars принята!")
        await fulfill_order(bot, db, config, order_id)
        return

    # 1c) Оплата с баланса TON
    if method == "bal_ton":
        ton_price = float(product["price_ton"])
        if ton_price <= 0:
            await call.answer("Оплата TON для этого товара недоступна.", show_alert=True)
            return
        ok = await db.deduct_balance_ton(call.from_user.id, ton_price)
        if not ok:
            await call.answer("Недостаточно TON на балансе! Пополни баланс или выбери другой способ.", show_alert=True)
            return
        order_id = await db.create_order(
            order_code=order_code,
            user_id=call.from_user.id,
            order_type="product",
            product_id=product_id,
            product_name=product["name"],
            payment_method="balance",
            amount=ton_price,
            currency="TON",
        )
        await call.answer("Оплата с баланса TON принята!")
        await fulfill_order(bot, db, config, order_id)
        return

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
                [InlineKeyboardButton(text="❌ Отменить покупку", callback_data=f"cancel_order:{order_id}")],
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
        order_id = await db.create_order(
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
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="❌ Отменить покупку", callback_data=f"cancel_order:{order_id}")],
                [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")],
            ]
        )
        await edit_banner(
            call,
            f"💎 <b>Оплата в TON</b>\n\n"
            f"📦 Товар: {product['name']}\n"
            f"💰 Сумма: <code>{ton_price}</code> TON\n"
            f"👛 Кошелёк:\n<code>{config.ton_wallet}</code>\n"
            f"📝 Обязательный комментарий (memo):\n<code>{memo}</code>\n\n"
            "⚠️ <b>Обязательно укажи комментарий</b>, иначе бот не сможет найти твой платёж.\n"
            "Как только перевод поступит в сеть, бот сам отправит код (обычно 15–40 сек).",
            reply_markup=kb,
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
    if order["status"] == "cancelled":
        await call.answer("Этот заказ был отменён.", show_alert=True)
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


@router.callback_query(F.data.startswith("cancel_order:"))
async def cb_cancel_order(call: CallbackQuery, db: Database):
    order_id = int(call.data.split(":")[1])
    order = await db.get_order_by_id(order_id)
    if not order or int(order["user_id"]) != call.from_user.id:
        await call.answer("Заказ не найден", show_alert=True)
        return
    if order["status"] in ("paid", "delivered"):
        await call.answer("Этот заказ уже оплачен — отменить его нельзя.", show_alert=True)
        return
    if order["status"] == "cancelled":
        await call.answer("Заказ уже отменён.", show_alert=True)
        return
    await db.mark_order_status(order_id, "cancelled")
    await edit_banner(
        call,
        f"❌ <b>Заказ <code>{order['order_code']}</code> отменён.</b>\n\n"
        "Товар не списывался и полностью доступен для покупки другими пользователями.",
        reply_markup=back_to_menu_kb(),
        parse_mode="HTML",
    )
    await call.answer("Покупка отменена")


@router.pre_checkout_query()
async def on_pre_checkout(query: PreCheckoutQuery, db: Database, config: Config):
    if await db.is_maintenance() and not await db.is_admin(query.from_user.id):
        await query.answer(
            ok=False,
            error_message="🛠 В боте идут технические работы — добавляем обновление. Попробуй оплатить позже.",
        )
        return
    payload = query.invoice_payload or ""
    if payload.startswith("order:"):
        order_id = int(payload.split(":")[1])
        order = await db.get_order_by_id(order_id)
        if order and order.get("order_type") == "product" and order.get("product_id"):
            product = await db.get_product(int(order["product_id"]))
            is_api = bool(product and product.get("supplier_sku") and config.supplier_mode == "api")
            if not product or not product["is_active"] or (not is_api and int(product.get("stock") or 0) <= 0):
                await query.answer(
                    ok=False,
                    error_message="😔 Пока нет в наличии — товар только что разобрали. Попробуй позже!",
                )
                return
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def on_successful_payment(message: Message, bot: Bot, db: Database, config: Config):
    payload = message.successful_payment.invoice_payload or ""
    if payload.startswith("order:"):
        order_id = int(payload.split(":")[1])
        await fulfill_order(bot, db, config, order_id)
