from aiogram import Router, F
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery

from config import Config
from database import Database
from keyboards import (
    main_menu_kb,
    back_to_menu_kb,
    categories_kb,
    products_kb,
    product_buy_kb,
    profile_kb,
    language_kb,
)
from media_utils import send_banner, edit_banner
from states import UserStates

router = Router()

MAINTENANCE_MESSAGE = (
    "🛠 <b>В боте идут технические работы</b>\n\n"
    "Мы добавляем обновление, поэтому покупки и пополнение баланса временно недоступны. "
    "Загляни чуть позже — скоро всё вернётся!\n\n"
    "<i>Если ты уже оплатил заказ раньше, твои коды по-прежнему доступны в разделе «Профиль → Мои заказы».</i>"
)
MAINTENANCE_BANNER = (
    "\n\n🛠 <b>Сейчас идут тех. работы</b> — добавляем обновление. "
    "Покупки и пополнения временно недоступны."
)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, db: Database, config: Config):
    await state.clear()
    await db.upsert_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.full_name,
    )
    is_admin = await db.is_admin(message.from_user.id)
    maintenance = await db.is_maintenance()
    welcome_text = (
        "👋 <b>Добро пожаловать в магазин цифровых товаров!</b>\n\n"
        "Оплата картой / Apple Pay / Google Pay, Telegram Stars или TON. "
        "Выдача сразу после оплаты."
    )
    if maintenance and not is_admin:
        welcome_text += MAINTENANCE_BANNER
    elif maintenance and is_admin:
        welcome_text += "\n\n🔴 <i>Напоминание: сейчас включены тех. работы (админам доступ открыт).</i>"
    await send_banner(
        message,
        welcome_text,
        reply_markup=main_menu_kb(is_admin, config.support_url),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "menu")
async def cb_menu(call: CallbackQuery, state: FSMContext, db: Database, config: Config):
    await state.clear()
    is_admin = await db.is_admin(call.from_user.id)
    maintenance = await db.is_maintenance()
    menu_text = "🏠 <b>Главное меню</b>\nВыбери раздел:"
    if maintenance and not is_admin:
        menu_text += MAINTENANCE_BANNER
    elif maintenance and is_admin:
        menu_text += "\n\n🔴 <i>Режим тех. работ включён (админам доступ открыт).</i>"
    await edit_banner(call, 
        menu_text,
        reply_markup=main_menu_kb(is_admin, config.support_url),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data == "catalog")
async def cb_catalog(call: CallbackQuery, db: Database):
    if await db.is_maintenance() and not await db.is_admin(call.from_user.id):
        await edit_banner(call, 
            MAINTENANCE_MESSAGE,
            reply_markup=back_to_menu_kb(),
            parse_mode="HTML",
        )
        await call.answer("🛠 В боте идут тех. работы", show_alert=True)
        return
    cats = await db.list_categories()
    if not cats:
        await edit_banner(call, 
            "😔 Каталог пока пуст. Зайди чуть позже!",
            reply_markup=back_to_menu_kb(),
        )
        await call.answer()
        return
    await edit_banner(call, 
        "🛍 <b>Выбери категорию:</b>",
        reply_markup=categories_kb(cats),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("cat:"))
async def cb_category(call: CallbackQuery, db: Database):
    if await db.is_maintenance() and not await db.is_admin(call.from_user.id):
        await edit_banner(call, 
            MAINTENANCE_MESSAGE,
            reply_markup=back_to_menu_kb(),
            parse_mode="HTML",
        )
        await call.answer("🛠 В боте идут тех. работы", show_alert=True)
        return
    category_id = int(call.data.split(":")[1])
    products = await db.list_products_by_category(category_id, only_active=True)
    if not products:
        await edit_banner(call, 
            "В этой категории пока нет товаров.",
            reply_markup=categories_kb(await db.list_categories()),
        )
        await call.answer()
        return
    await edit_banner(call, 
        "📦 <b>Выбери товар:</b>",
        reply_markup=products_kb(products, category_id),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("prod:"))
async def cb_product(call: CallbackQuery, db: Database, config: Config):
    if await db.is_maintenance() and not await db.is_admin(call.from_user.id):
        await edit_banner(call, 
            MAINTENANCE_MESSAGE,
            reply_markup=back_to_menu_kb(),
            parse_mode="HTML",
        )
        await call.answer("🛠 В боте идут тех. работы", show_alert=True)
        return
    product_id = int(call.data.split(":")[1])
    product = await db.get_product(product_id)
    if not product or not product["is_active"]:
        await call.answer("Товар не найден", show_alert=True)
        return

    stock_text = (
        f"{product['stock']} шт."
        if not (product.get("supplier_sku") and config.supplier_mode == "api")
        else "под заказ (API)"
    )
    text = (
        f"📦 <b>{product['name']}</b>\n\n"
        f"{product['description'] or 'Без описания'}\n\n"
        f"💵 Цена: <b>{product['price_uah']:.2f} грн</b>\n"
    )
    if product["price_stars"] > 0:
        text += f"⭐️ В звёздах: <b>{product['price_stars']} ⭐</b>\n"
    if config.ton_wallet and product["price_ton"] > 0:
        text += f"💎 В TON: <b>{product['price_ton']} TON</b>\n"
    text += f"📊 В наличии: <b>{stock_text}</b>\n\nВыбери способ оплаты:"

    await edit_banner(call, 
        text,
        reply_markup=product_buy_kb(
            product,
            has_mono=bool(config.mono_token),
            has_ton=bool(config.ton_wallet),
        ),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data == "profile")
async def cb_profile(call: CallbackQuery, db: Database):
    user = await db.get_user(call.from_user.id)
    if not user:
        await db.upsert_user(call.from_user.id, call.from_user.username, call.from_user.full_name)
        user = await db.get_user(call.from_user.id)

    orders = await db.get_user_orders(call.from_user.id, limit=100)
    paid_count = sum(1 for o in orders if o["status"] in ("paid", "delivered"))

    bal_uah = float(user.get("balance_uah") or 0)
    bal_stars = int(user.get("balance_stars") or 0)
    bal_ton = float(user.get("balance_ton") or 0)
    text = (
        f"👤 <b>Личный кабинет:</b>\n\n"
        f"🆔 <b>Ваш ID:</b> <code>{user['user_id']}</code>\n"
        f"💳 <b>Ваш баланс:</b> <b>{bal_uah:.2f} UAH</b> / <b>{bal_stars} ⭐</b> / <b>{bal_ton:.4f} TON</b>\n"
        f"🛒 <b>Покупок:</b> <b>{paid_count}</b>"
    )
    await edit_banner(call, text, reply_markup=profile_kb(), parse_mode="HTML")
    await call.answer()


@router.callback_query(F.data == "my_orders")
async def cb_my_orders(call: CallbackQuery, db: Database):
    orders = await db.get_user_orders(call.from_user.id, limit=10)
    if not orders:
        await edit_banner(call, "У тебя пока нет заказов.", reply_markup=profile_kb())
        await call.answer()
        return

    lines = ["🧾 <b>Последние заказы:</b>\n"]
    for o in orders:
        lines.append(
            f"• <code>{o['order_code']}</code> — {o['product_name']}\n"
            f"  {o['amount']} {o['currency']} | {o['payment_method']} | <b>{o['status']}</b>"
        )
        if o["delivered_code"] and o["delivered_code"] != "TOPUP":
            lines.append(f"  🔑 <code>{o['delivered_code']}</code>")
    await edit_banner(call, "\n".join(lines), reply_markup=profile_kb(), parse_mode="HTML")
    await call.answer()


@router.callback_query(F.data == "change_lang")
async def cb_change_lang(call: CallbackQuery, db: Database):
    current = await db.get_setting(f"user_lang:{call.from_user.id}", "ru")
    await edit_banner(
        call,
        "🌐 <b>Язык / Language</b>\n\nВыбери удобный язык интерфейса:",
        reply_markup=language_kb(current),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("set_lang:"))
async def cb_set_lang(call: CallbackQuery, db: Database):
    code = call.data.split(":")[1]
    if code not in ("ru", "uk", "en"):
        code = "ru"
    await db.set_setting(f"user_lang:{call.from_user.id}", code)
    labels = {"ru": "Русский", "uk": "Українська", "en": "English"}
    await call.answer(f"✅ Выбран язык: {labels[code]}", show_alert=True)
    await edit_banner(
        call,
        f"🌐 <b>Язык / Language</b>\n\nСохранено: <b>{labels[code]}</b>",
        reply_markup=language_kb(code),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "redeem_promo")
async def cb_redeem_promo(call: CallbackQuery, state: FSMContext):
    await state.set_state(UserStates.waiting_promo)
    await edit_banner(call, 
        "🎁 Отправь промокод одним сообщением (например: <code>BONUS50</code>):",
        reply_markup=back_to_menu_kb(),
        parse_mode="HTML",
    )
    await call.answer()


@router.message(UserStates.waiting_promo)
async def msg_redeem_promo(message: Message, state: FSMContext, db: Database):
    ok, msg_text, _ = await db.redeem_promocode(message.text or "", message.from_user.id)
    await state.clear()
    await send_banner(
        message,
        ("✅ " if ok else "❌ ") + msg_text,
        reply_markup=back_to_menu_kb(),
        parse_mode=None,
    )
