from aiogram import Router, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery

from config import Config
from database import Database
from keyboards import (
    admin_home_kb,
    admin_admins_kb,
    admin_promos_kb,
    admin_products_kb,
    admin_product_detail_kb,
    admin_pick_category_kb,
    admin_delete_categories_kb,
    admin_confirm_delete_kb,
    admin_discounts_kb,
    admin_user_detail_kb,
    admin_edit_product_kb,
    admin_pending_orders_kb,
)
from media_utils import edit_banner
from states import AdminStates

router = Router()


async def ensure_admin(user_id: int, db: Database) -> bool:
    return await db.is_admin(user_id)


def _admin_home_text(maintenance: bool) -> str:
    status = "🔴 <b>Тех. работы ВКЛ</b> (покупки остановлены)" if maintenance else "🟢 <b>Магазин работает</b>"
    return f"⚙️ <b>Админ-панель</b>\nСтатус: {status}\n\nВыбери нужный раздел:"


@router.callback_query(F.data == "admin:home")
async def cb_admin_home(call: CallbackQuery, state: FSMContext, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.clear()
    maintenance = await db.is_maintenance()
    await edit_banner(call, 
        _admin_home_text(maintenance),
        reply_markup=admin_home_kb(maintenance),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data == "admin:toggle_maintenance")
async def cb_toggle_maintenance(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    new_state = not (await db.is_maintenance())
    await db.set_maintenance(new_state)
    alert_text = (
        "🔴 Тех. работы ВКЛЮЧЕНЫ.\nПокупки и пополнения для пользователей приостановлены."
        if new_state
        else "🟢 Тех. работы ВЫКЛЮЧЕНЫ.\nБот снова открыт для покупок."
    )
    await edit_banner(call, 
        _admin_home_text(new_state),
        reply_markup=admin_home_kb(new_state),
        parse_mode="HTML",
    )
    await call.answer(alert_text, show_alert=True)


# ---------- СТАТИСТИКА ----------
@router.callback_query(F.data == "admin:stats")
async def cb_admin_stats(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    s = await db.get_stats()
    text = (
        "📊 <b>Статистика бота</b>\n\n"
        f"👥 Пользователей всего: <b>{s['users_total']}</b> (сегодня: +{s['users_today']})\n"
        f"🧾 Заказов всего: <b>{s['orders_total']}</b>\n"
        f"✅ Оплаченных: <b>{s['orders_paid']}</b>\n\n"
        "<b>Выручка (оплаченные заказы):</b>\n"
        f"• UAH (карта / баланс): <b>{s['rev_uah']:.2f} грн</b>\n"
        f"• Telegram Stars: <b>{s['rev_stars']} ⭐</b>\n"
        f"• TON: <b>{s['rev_ton']:.4f} TON</b>\n\n"
        f"🔑 Кодов в наличии: <b>{s['codes_stock']}</b> | Продано: <b>{s['codes_sold']}</b>\n"
        f"🎁 Активных промокодов: <b>{s['promos_active']}</b>"
    )
    await edit_banner(call, text, reply_markup=admin_home_kb(await db.is_maintenance()), parse_mode="HTML")
    await call.answer()


# ---------- ИСТОРИЯ ЗАКАЗОВ ----------
@router.callback_query(F.data == "admin:orders")
async def cb_admin_orders(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    orders = await db.get_recent_orders(limit=15)
    if not orders:
        await edit_banner(call, "Заказов пока нет.", reply_markup=admin_home_kb(await db.is_maintenance()))
        await call.answer()
        return

    lines = ["🧾 <b>Последние 15 заказов:</b>\n"]
    for o in orders:
        uname = f"@{o['username']}" if o.get("username") else f"ID {o['user_id']}"
        lines.append(
            f"• <code>{o['order_code']}</code> | {o['status']}\n"
            f"  {o['product_name']} — <b>{o['amount']} {o['currency']}</b> ({o['payment_method']})\n"
            f"  Покупатель: {uname} | {o['created_at']}"
        )
    await edit_banner(call, "\n".join(lines), reply_markup=admin_home_kb(await db.is_maintenance()), parse_mode="HTML")
    await call.answer()


# ---------- АДМИНЫ ----------
@router.callback_query(F.data == "admin:admins")
async def cb_admin_admins(call: CallbackQuery, db: Database, config: Config):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    admins = await db.list_admins()
    lines = ["👑 <b>Список админов:</b>\n"]
    for a in admins:
        tag = " (главный)" if a["user_id"] == config.super_admin_id else ""
        uname = f"@{a['username']}" if a.get("username") else (a.get("full_name") or "без имени")
        lines.append(f"• <code>{a['user_id']}</code> — {uname}{tag}")
    await edit_banner(call, "\n".join(lines), reply_markup=admin_admins_kb(), parse_mode="HTML")
    await call.answer()


@router.callback_query(F.data == "admin:add_admin")
async def cb_add_admin(call: CallbackQuery, state: FSMContext, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_add_admin_id)
    await edit_banner(call, 
        "Отправь Telegram <b>user_id</b> нового админа (узнать можно у @userinfobot):",
        reply_markup=admin_admins_kb(),
        parse_mode="HTML",
    )
    await call.answer()


@router.message(AdminStates.waiting_add_admin_id)
async def msg_add_admin(message: Message, state: FSMContext, db: Database):
    if not await ensure_admin(message.from_user.id, db):
        return
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("Нужен числовой ID, например: <code>123456789</code>", parse_mode="HTML")
        return
    new_id = int(raw)
    await db.add_admin(new_id, message.from_user.id)
    await state.clear()
    await message.answer(
        f"✅ Пользователь <code>{new_id}</code> добавлен в админы.",
        reply_markup=admin_admins_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "admin:remove_admin")
async def cb_remove_admin(call: CallbackQuery, state: FSMContext, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_remove_admin_id)
    await edit_banner(call, 
        "Отправь Telegram <b>user_id</b> админа, которого нужно удалить:",
        reply_markup=admin_admins_kb(),
        parse_mode="HTML",
    )
    await call.answer()


@router.message(AdminStates.waiting_remove_admin_id)
async def msg_remove_admin(message: Message, state: FSMContext, db: Database, config: Config):
    if not await ensure_admin(message.from_user.id, db):
        return
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("Нужен числовой ID.")
        return
    target_id = int(raw)
    if target_id == config.super_admin_id:
        await state.clear()
        await message.answer("⛔️ Главного владельца (SUPER_ADMIN_ID) удалить нельзя.", reply_markup=admin_admins_kb())
        return
    removed = await db.remove_admin(target_id)
    await state.clear()
    text = f"🗑 Админ <code>{target_id}</code> удалён." if removed else "Такой админ не найден."
    await message.answer(text, reply_markup=admin_admins_kb(), parse_mode="HTML")


# ---------- ПРОМОКОДЫ (НА ГРИВНЫ) ----------
@router.callback_query(F.data == "admin:promos")
async def cb_admin_promos(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    promos = await db.list_promocodes()
    text = "🎁 <b>Управление промокодами</b>\nПромокод начисляет гривны на баланс пользователя."
    await edit_banner(call, text, reply_markup=admin_promos_kb(promos), parse_mode="HTML")
    await call.answer()


@router.callback_query(F.data == "admin:add_promo")
async def cb_add_promo(call: CallbackQuery, state: FSMContext, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_promo_code)
    await edit_banner(call, 
        "Введи название промокода (например: <code>START50</code>):",
        parse_mode="HTML",
    )
    await call.answer()


@router.message(AdminStates.waiting_promo_code)
async def msg_promo_code(message: Message, state: FSMContext):
    code = (message.text or "").strip().upper()
    if len(code) < 2:
        await message.answer("Слишком короткий код. Попробуй ещё раз:")
        return
    await state.update_data(promo_code=code)
    await state.set_state(AdminStates.waiting_promo_amount)
    await message.answer("Сколько <b>гривен</b> начислять за активацию? (например: <code>50</code>)", parse_mode="HTML")


@router.message(AdminStates.waiting_promo_amount)
async def msg_promo_amount(message: Message, state: FSMContext):
    raw = (message.text or "").replace(",", ".").strip()
    try:
        amount = float(raw)
        if amount <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Введи положительное число:")
        return
    await state.update_data(promo_amount=amount)
    await state.set_state(AdminStates.waiting_promo_uses)
    await message.answer("Сколько максимум человек могут активировать промокод? (например: <code>10</code>)", parse_mode="HTML")


@router.message(AdminStates.waiting_promo_uses)
async def msg_promo_uses(message: Message, state: FSMContext, db: Database):
    raw = (message.text or "").strip()
    if not raw.isdigit() or int(raw) < 1:
        await message.answer("Введи целое число >= 1:")
        return
    data = await state.get_data()
    code = data["promo_code"]
    amount = float(data["promo_amount"])
    max_uses = int(raw)
    try:
        await db.create_promocode(code, amount, max_uses, message.from_user.id)
    except Exception:
        await state.clear()
        await message.answer("Такой промокод уже существует.", reply_markup=admin_home_kb(await db.is_maintenance()))
        return
    await state.clear()
    await message.answer(
        f"✅ Промокод <code>{code}</code> создан!\n"
        f"Начисление: <b>{amount:.2f} грн</b>\n"
        f"Лимит активаций: <b>{max_uses}</b>",
        reply_markup=admin_promos_kb(await db.list_promocodes()),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("admin:del_promo:"))
async def cb_del_promo(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    promo_id = int(call.data.split(":")[2])
    await db.deactivate_promocode(promo_id)
    await call.answer("Промокод отключён")
    await call.message.edit_reply_markup(reply_markup=admin_promos_kb(await db.list_promocodes()))


# ---------- КАТЕГОРИИ И ТОВАРЫ ----------
@router.callback_query(F.data == "admin:add_cat")
async def cb_add_cat(call: CallbackQuery, state: FSMContext, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_category_name)
    await edit_banner(call, "Введи название новой категории (например: <code>Steam / Игры</code>):", parse_mode="HTML")
    await call.answer()


@router.message(AdminStates.waiting_category_name)
async def msg_add_cat(message: Message, state: FSMContext, db: Database):
    if not await ensure_admin(message.from_user.id, db):
        return
    name = (message.text or "").strip()
    if not name:
        await message.answer("Название не может быть пустым.")
        return
    try:
        await db.add_category(name)
    except Exception:
        await state.clear()
        await message.answer("Такая категория уже есть.", reply_markup=admin_home_kb(await db.is_maintenance()))
        return
    await state.clear()
    await message.answer(f"✅ Категория <b>{name}</b> добавлена!", reply_markup=admin_home_kb(await db.is_maintenance()), parse_mode="HTML")


@router.callback_query(F.data == "admin:del_cats")
async def cb_del_cats_list(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    cats = await db.list_categories()
    if not cats:
        await call.answer("Категорий пока нет", show_alert=True)
        return
    await edit_banner(
        call,
        "🗑 <b>Удаление категории</b>\n\n"
        "Выбери категорию (вместе с ней удалятся все её товары и коды):",
        reply_markup=admin_delete_categories_kb(cats),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("admin:del_cat_ask:"))
async def cb_del_cat_ask(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    cat_id = int(call.data.split(":")[2])
    cats = await db.list_categories()
    cat = next((c for c in cats if c["id"] == cat_id), None)
    if not cat:
        await call.answer("Категория не найдена", show_alert=True)
        return
    await edit_banner(
        call,
        f"⚠️ <b>Подтверди удаление категории</b>\n\n"
        f"Категория: <b>{cat['name']}</b>\n"
        "Все товары и нераспроданные коды внутри неё тоже удалятся.",
        reply_markup=admin_confirm_delete_kb(f"admin:del_cat_yes:{cat_id}", "admin:del_cats"),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("admin:del_cat_yes:"))
async def cb_del_cat_yes(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    cat_id = int(call.data.split(":")[2])
    await db.delete_category(cat_id)
    cats = await db.list_categories()
    await call.answer("🗑 Категория удалена", show_alert=True)
    if cats:
        await edit_banner(
            call,
            "🗑 <b>Удаление категории</b>\nВыбери категорию или вернись назад:",
            reply_markup=admin_delete_categories_kb(cats),
            parse_mode="HTML",
        )
    else:
        maintenance = await db.is_maintenance()
        await edit_banner(
            call,
            _admin_home_text(maintenance),
            reply_markup=admin_home_kb(maintenance),
            parse_mode="HTML",
        )


@router.callback_query(F.data == "admin:products")
async def cb_admin_products(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    products = await db.list_all_products()
    await edit_banner(call, 
        "📦 <b>Управление товарами и кодами:</b>",
        reply_markup=admin_products_kb(products),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data == "admin:add_product")
async def cb_add_product(call: CallbackQuery, state: FSMContext, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    cats = await db.list_categories()
    if not cats:
        await call.answer("Сначала создай хотя бы одну категорию!", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_product_category)
    await edit_banner(call, "Выбери категорию для нового товара:", reply_markup=admin_pick_category_kb(cats))
    await call.answer()


@router.callback_query(AdminStates.waiting_product_category, F.data.startswith("admin:pick_cat:"))
async def cb_pick_cat(call: CallbackQuery, state: FSMContext):
    cat_id = int(call.data.split(":")[2])
    await state.update_data(cat_id=cat_id)
    await state.set_state(AdminStates.waiting_product_name)
    await edit_banner(call, "Введи название товара (например: <code>Steam Gift Card 5$</code>):", parse_mode="HTML")
    await call.answer()


@router.message(AdminStates.waiting_product_name)
async def msg_prod_name(message: Message, state: FSMContext):
    await state.update_data(name=(message.text or "").strip())
    await state.set_state(AdminStates.waiting_product_desc)
    await message.answer("Введи описание товара (или <code>-</code> чтобы пропустить):", parse_mode="HTML")


@router.message(AdminStates.waiting_product_desc)
async def msg_prod_desc(message: Message, state: FSMContext):
    desc = "" if (message.text or "").strip() == "-" else (message.text or "").strip()
    await state.update_data(desc=desc)
    await state.set_state(AdminStates.waiting_product_price_uah)
    await message.answer("Введи цену в <b>гривнах (UAH)</b> (например: <code>250</code>):", parse_mode="HTML")


@router.message(AdminStates.waiting_product_price_uah)
async def msg_prod_uah(message: Message, state: FSMContext):
    try:
        val = float((message.text or "").replace(",", ".").strip())
        if val <= 0:
            raise ValueError
    except ValueError:
        await message.answer("Введи число > 0:")
        return
    await state.update_data(price_uah=val)
    await state.set_state(AdminStates.waiting_product_price_stars)
    await message.answer("Введи цену в <b>Telegram Stars</b> (целое число, <code>0</code> — отключить):", parse_mode="HTML")


@router.message(AdminStates.waiting_product_price_stars)
async def msg_prod_stars(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("Введи целое число (или 0):")
        return
    await state.update_data(price_stars=int(raw))
    await state.set_state(AdminStates.waiting_product_price_ton)
    await message.answer("Введи цену в <b>TON</b> (например: <code>1.2</code>, или <code>0</code> чтобы отключить):", parse_mode="HTML")


@router.message(AdminStates.waiting_product_price_ton)
async def msg_prod_ton(message: Message, state: FSMContext):
    try:
        val = float((message.text or "").replace(",", ".").strip())
        if val < 0:
            raise ValueError
    except ValueError:
        await message.answer("Введи число >= 0:")
        return
    await state.update_data(price_ton=val)
    await state.set_state(AdminStates.waiting_product_sku)
    await message.answer(
        "Если товар берётся через <b>API поставщика</b>, введи его SKU.\n"
        "Если будешь загружать коды вручную — отправь <code>-</code>:",
        parse_mode="HTML",
    )


@router.message(AdminStates.waiting_product_sku)
async def msg_prod_sku(message: Message, state: FSMContext, db: Database):
    sku_raw = (message.text or "").strip()
    sku = None if sku_raw == "-" else sku_raw
    d = await state.get_data()
    pid = await db.add_product(
        category_id=d["cat_id"],
        name=d["name"],
        description=d["desc"],
        price_uah=d["price_uah"],
        price_stars=d["price_stars"],
        price_ton=d["price_ton"],
        supplier_sku=sku,
    )
    await state.clear()
    await message.answer(
        f"✅ Товар <b>{d['name']}</b> создан (ID: <code>{pid}</code>)!\n"
        "Теперь можешь загрузить в него коды.",
        reply_markup=admin_product_detail_kb(pid, 1),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("admin:prod:"))
async def cb_admin_prod_detail(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    pid = int(call.data.split(":")[2])
    p = await db.get_product(pid)
    if not p:
        await call.answer("Товар не найден", show_alert=True)
        return
    text = (
        f"📦 <b>{p['name']}</b>\n"
        f"💵 {p['price_uah']:.2f} грн | ⭐ {p['price_stars']} | 💎 {p['price_ton']} TON\n"
        f"📊 Кодов в наличии: <b>{p['stock']}</b>\n"
        f"🔗 SKU поставщика: <code>{p['supplier_sku'] or 'нет (локальный склад)'}</code>"
    )
    await edit_banner(call, 
        text,
        reply_markup=admin_product_detail_kb(pid, p["is_active"]),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("admin:toggle_prod:"))
async def cb_toggle_prod(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    _, _, pid_raw, flag_raw = call.data.split(":")
    await db.toggle_product(int(pid_raw), int(flag_raw))
    await call.answer("Статус обновлён")
    p = await db.get_product(int(pid_raw))
    await call.message.edit_reply_markup(reply_markup=admin_product_detail_kb(int(pid_raw), p["is_active"]))


@router.callback_query(F.data.startswith("admin:del_prod:"))
async def cb_del_prod_ask(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    pid = int(call.data.split(":")[2])
    p = await db.get_product(pid)
    if not p:
        await call.answer("Товар не найден", show_alert=True)
        return
    await edit_banner(
        call,
        f"⚠️ <b>Подтверди удаление товара</b>\n\n"
        f"Товар: <b>{p['name']}</b>\n"
        f"Непроданных кодов внутри: <b>{p['stock']} шт.</b>\n\n"
        "Товар и все его коды будут удалены безвозвратно.",
        reply_markup=admin_confirm_delete_kb(f"admin:del_prod_yes:{pid}", f"admin:prod:{pid}"),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("admin:del_prod_yes:"))
async def cb_del_prod_yes(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    pid = int(call.data.split(":")[2])
    await db.delete_product(pid)
    products = await db.list_all_products()
    await call.answer("🗑 Товар удалён", show_alert=True)
    await edit_banner(
        call,
        "📦 <b>Управление товарами и кодами:</b>",
        reply_markup=admin_products_kb(products),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("admin:add_codes:"))
async def cb_add_codes(call: CallbackQuery, state: FSMContext, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    pid = int(call.data.split(":")[2])
    await state.update_data(codes_product_id=pid)
    await state.set_state(AdminStates.waiting_codes_text)
    await edit_banner(call, 
        "📥 Отправь коды списком — <b>каждый код с новой строки</b>:\n"
        "<code>CODE-1111\nCODE-2222\nCODE-3333</code>",
        parse_mode="HTML",
    )
    await call.answer()


@router.message(AdminStates.waiting_codes_text)
async def msg_add_codes(message: Message, state: FSMContext, db: Database):
    if not await ensure_admin(message.from_user.id, db):
        return
    d = await state.get_data()
    pid = d["codes_product_id"]
    lines = (message.text or "").splitlines()
    added = await db.add_codes(pid, lines)
    await state.clear()
    p = await db.get_product(pid)
    await message.answer(
        f"✅ Загружено кодов: <b>{added}</b>. Всего в наличии: <b>{p['stock']}</b>.",
        reply_markup=admin_product_detail_kb(pid, p["is_active"]),
        parse_mode="HTML",
    )


# ---------- СКИДКИ И АКЦИИ ----------
def _discount_admin_text(disc: dict) -> str:
    status = f"🟢 <b>ВКЛ (-{disc['percent']}%)</b>" if disc["enabled"] else "🔴 <b>ВЫКЛ</b>"
    title = disc["title"] or "не задано"
    return (
        "🏷 <b>Скидки и акции</b>\n\n"
        f"Статус: {status}\n"
        f"Размер скидки: <b>{disc['percent']}%</b>\n"
        f"Описание (в честь чего):\n<i>{title}</i>\n\n"
        "Когда скидка включена, она показывается на экране /start и автоматически снижает цены на товары."
    )


@router.callback_query(F.data == "admin:discounts")
async def cb_admin_discounts(call: CallbackQuery, state: FSMContext, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.clear()
    disc = await db.get_discount()
    await edit_banner(
        call,
        _discount_admin_text(disc),
        reply_markup=admin_discounts_kb(disc["enabled"]),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("admin:toggle_discount:"))
async def cb_toggle_discount(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    flag = call.data.split(":")[2] == "1"
    disc = await db.get_discount()
    if flag and disc["percent"] <= 0:
        await call.answer("Сначала задай процент скидки и описание!", show_alert=True)
        return
    await db.set_discount_enabled(flag)
    disc = await db.get_discount()
    await call.answer("✅ Скидка включена!" if disc["enabled"] else "⛔️ Скидка выключена", show_alert=True)
    await edit_banner(
        call,
        _discount_admin_text(disc),
        reply_markup=admin_discounts_kb(disc["enabled"]),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "admin:set_discount")
async def cb_set_discount(call: CallbackQuery, state: FSMContext, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_discount_percent)
    await edit_banner(
        call,
        "🏷 <b>Настройка скидки</b>\n\n"
        "Введи размер скидки в процентах (целое число от <code>1</code> до <code>90</code>, например: <code>10</code>):",
        parse_mode="HTML",
    )
    await call.answer()


@router.message(AdminStates.waiting_discount_percent)
async def msg_discount_percent(message: Message, state: FSMContext, db: Database):
    if not await ensure_admin(message.from_user.id, db):
        return
    raw = (message.text or "").replace("%", "").strip()
    if not raw.isdigit() or not (1 <= int(raw) <= 90):
        await message.answer("Введи целое число от 1 до 90, например: <code>10</code>.", parse_mode="HTML")
        return
    await state.update_data(discount_percent=int(raw))
    await state.set_state(AdminStates.waiting_discount_title)
    await message.answer(
        "Теперь введи <b>описание акции</b> (в честь чего скидки), которое увидят пользователи на /start:\n"
        "Например: <code>🎄 Новогодние скидки на все товары!</code>",
        parse_mode="HTML",
    )


@router.message(AdminStates.waiting_discount_title)
async def msg_discount_title(message: Message, state: FSMContext, db: Database):
    if not await ensure_admin(message.from_user.id, db):
        return
    title = (message.text or "").strip()
    if not title:
        await message.answer("Описание не может быть пустым. Напиши текст акции:")
        return
    data = await state.get_data()
    pct = int(data["discount_percent"])
    await db.set_discount(pct, title, enabled=True)
    await state.clear()
    disc = await db.get_discount()
    await message.answer(
        "✅ <b>Акция сохранена и включена!</b>\n\n" + _discount_admin_text(disc),
        reply_markup=admin_discounts_kb(disc["enabled"]),
        parse_mode="HTML",
    )


# ---------- ПОЛЬЗОВАТЕЛИ (ПОИСК / БАЛАНС / БАН) ----------
async def _user_card_text(db: Database, user: dict) -> str:
    orders = await db.get_user_orders(user["user_id"], limit=500)
    paid_count = sum(1 for o in orders if o["status"] in ("paid", "delivered"))
    uname = f"@{user['username']}" if user.get("username") else "нет"
    status = "🚫 <b>Забанен</b>" if user.get("is_banned") else "✅ <b>Активен</b>"
    return (
        f"👤 <b>Пользователь</b>\n\n"
        f"• Имя: <b>{user.get('full_name') or '—'}</b>\n"
        f"• Username: {uname}\n"
        f"• ID: <code>{user['user_id']}</code>\n"
        f"• Статус: {status}\n"
        f"• Оплаченных заказов: <b>{paid_count}</b>\n\n"
        f"💳 <b>Баланс:</b>\n"
        f"• UAH: <b>{float(user.get('balance_uah') or 0):.2f} грн</b>\n"
        f"• Stars: <b>{int(user.get('balance_stars') or 0)} ⭐</b>\n"
        f"• TON: <b>{float(user.get('balance_ton') or 0):.4f} TON</b>"
    )


@router.callback_query(F.data == "admin:users")
async def cb_admin_users(call: CallbackQuery, state: FSMContext, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_user_search)
    await edit_banner(
        call,
        "👥 <b>Поиск пользователя</b>\n\n"
        "Отправь <b>Telegram ID</b> или <b>@username</b> пользователя:",
        parse_mode="HTML",
    )
    await call.answer()


@router.message(AdminStates.waiting_user_search)
async def msg_admin_user_search(message: Message, state: FSMContext, db: Database):
    if not await ensure_admin(message.from_user.id, db):
        return
    user = await db.find_user(message.text or "")
    if not user:
        await message.answer(
            "Пользователь не найден (он должен хотя бы раз нажать /start). Попробуй ещё раз:",
            reply_markup=admin_home_kb(await db.is_maintenance()),
        )
        await state.clear()
        return
    await state.clear()
    await message.answer(
        await _user_card_text(db, user),
        reply_markup=admin_user_detail_kb(user["user_id"], bool(user.get("is_banned"))),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("admin:uban:"))
async def cb_admin_user_ban(call: CallbackQuery, db: Database, config: Config):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    _, _, uid_raw, flag_raw = call.data.split(":")
    uid = int(uid_raw)
    banned = flag_raw == "1"
    if banned and (uid == config.super_admin_id or await db.is_admin(uid)):
        await call.answer("Админа забанить нельзя!", show_alert=True)
        return
    await db.set_user_banned(uid, banned)
    user = await db.get_user(uid)
    await call.answer("🚫 Пользователь забанен" if banned else "✅ Пользователь разбанен", show_alert=True)
    await edit_banner(
        call,
        await _user_card_text(db, user),
        reply_markup=admin_user_detail_kb(uid, bool(user.get("is_banned"))),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("admin:ubal:"))
async def cb_admin_user_bal_ask(call: CallbackQuery, state: FSMContext, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    _, _, uid_raw, cur = call.data.split(":")
    uid = int(uid_raw)
    labels = {"uah": "UAH (грн)", "stars": "Telegram Stars (⭐)", "ton": "TON"}
    await state.update_data(target_user_id=uid, target_currency=cur)
    await state.set_state(AdminStates.waiting_user_balance_delta)
    await edit_banner(
        call,
        f"💳 Введи сумму для изменения баланса <b>{labels[cur]}</b> пользователю <code>{uid}</code>.\n\n"
        "Положительное число — начислить (например: <code>100</code>)\n"
        "С минусом — списать (например: <code>-50</code>):",
        parse_mode="HTML",
    )
    await call.answer()


@router.message(AdminStates.waiting_user_balance_delta)
async def msg_admin_user_bal_apply(message: Message, state: FSMContext, db: Database):
    if not await ensure_admin(message.from_user.id, db):
        return
    d = await state.get_data()
    uid = int(d["target_user_id"])
    cur = d["target_currency"]
    raw = (message.text or "").replace(",", ".").strip()
    try:
        val = float(raw)
        if val == 0:
            raise ValueError
    except ValueError:
        await message.answer("Введи ненулевое число, например <code>100</code> или <code>-50</code>.", parse_mode="HTML")
        return

    if cur == "uah":
        if val > 0:
            await db.add_balance(uid, val)
        else:
            await db.deduct_balance(uid, abs(val))
    elif cur == "stars":
        s_val = int(round(val))
        if s_val > 0:
            await db.add_balance_stars(uid, s_val)
        elif s_val < 0:
            await db.deduct_balance_stars(uid, abs(s_val))
    elif cur == "ton":
        if val > 0:
            await db.add_balance_ton(uid, val)
        else:
            await db.deduct_balance_ton(uid, abs(val))

    await state.clear()
    user = await db.get_user(uid)
    await message.answer(
        "✅ Баланс обновлён!\n\n" + await _user_card_text(db, user),
        reply_markup=admin_user_detail_kb(uid, bool(user.get("is_banned"))),
        parse_mode="HTML",
    )


# ---------- РЕДАКТИРОВАНИЕ ТОВАРА ----------
@router.callback_query(F.data.startswith("admin:edit_prod:"))
async def cb_admin_edit_prod(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    pid = int(call.data.split(":")[2])
    p = await db.get_product(pid)
    if not p:
        await call.answer("Товар не найден", show_alert=True)
        return
    await edit_banner(
        call,
        f"✏️ <b>Редактирование товара:</b> {p['name']}\n\nВыбери, что изменить:",
        reply_markup=admin_edit_product_kb(pid),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("admin:epf:"))
async def cb_admin_epf(call: CallbackQuery, state: FSMContext, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    _, _, pid_raw, field = call.data.split(":")
    pid = int(pid_raw)
    prompts = {
        "name": "Введи новое <b>название</b> товара:",
        "description": "Введи новое <b>описание</b> товара (или <code>-</code> чтобы очистить):",
        "price_uah": "Введи новую цену в <b>UAH</b> (например: <code>299</code>):",
        "price_stars": "Введи новую цену в <b>Telegram Stars</b> (целое число, <code>0</code> — отключить):",
        "price_ton": "Введи новую цену в <b>TON</b> (например: <code>1.5</code>, <code>0</code> — отключить):",
    }
    await state.update_data(edit_pid=pid, edit_field=field)
    await state.set_state(AdminStates.waiting_edit_product_value)
    await edit_banner(call, prompts[field], parse_mode="HTML")
    await call.answer()


@router.message(AdminStates.waiting_edit_product_value)
async def msg_admin_epf_value(message: Message, state: FSMContext, db: Database):
    if not await ensure_admin(message.from_user.id, db):
        return
    d = await state.get_data()
    pid = int(d["edit_pid"])
    field = d["edit_field"]
    raw = (message.text or "").strip()

    if field == "name":
        if not raw:
            await message.answer("Название не может быть пустым:")
            return
        val = raw
    elif field == "description":
        val = "" if raw == "-" else raw
    elif field == "price_uah":
        try:
            val = round(float(raw.replace(",", ".")), 2)
            if val <= 0:
                raise ValueError
        except ValueError:
            await message.answer("Введи число > 0:")
            return
    elif field == "price_stars":
        if not raw.isdigit():
            await message.answer("Введи целое число >= 0:")
            return
        val = int(raw)
    elif field == "price_ton":
        try:
            val = round(float(raw.replace(",", ".")), 4)
            if val < 0:
                raise ValueError
        except ValueError:
            await message.answer("Введи число >= 0:")
            return
    else:
        await state.clear()
        return

    await db.update_product_field(pid, field, val)
    await state.clear()
    p = await db.get_product(pid)
    await message.answer(
        f"✅ Товар обновлён!\n\n"
        f"📦 <b>{p['name']}</b>\n"
        f"💵 {p['price_uah']:.2f} грн | ⭐ {p['price_stars']} | 💎 {p['price_ton']} TON\n"
        f"📊 Кодов в наличии: <b>{p['stock']}</b>",
        reply_markup=admin_product_detail_kb(pid, p["is_active"]),
        parse_mode="HTML",
    )


# ---------- РУЧНАЯ ВЫДАЧА ОПЛАЧЕННЫХ ЗАКАЗОВ БЕЗ КОДА ----------
@router.callback_query(F.data == "admin:pending_delivery")
async def cb_admin_pending_delivery(call: CallbackQuery, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    orders = await db.get_orders_waiting_delivery(limit=20)
    if not orders:
        await call.answer("✅ Все оплаченные заказы уже выданы!", show_alert=True)
        return
    lines = ["⏳ <b>Оплаченные заказы без кода:</b>\n"]
    for o in orders:
        uname = f"@{o['username']}" if o.get("username") else f"ID {o['user_id']}"
        lines.append(f"• <code>{o['order_code']}</code> — {o['product_name']} ({uname})")
    lines.append("\nНажми на заказ, чтобы вручную отправить код покупателю:")
    await edit_banner(
        call,
        "\n".join(lines),
        reply_markup=admin_pending_orders_kb(orders),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("admin:manual_order:"))
async def cb_admin_manual_order(call: CallbackQuery, state: FSMContext, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    oid = int(call.data.split(":")[2])
    o = await db.get_order_by_id(oid)
    if not o:
        await call.answer("Заказ не найден", show_alert=True)
        return
    await state.update_data(manual_order_id=oid)
    await state.set_state(AdminStates.waiting_manual_order_code)
    await edit_banner(
        call,
        f"⏳ <b>Ручная выдача заказа</b> <code>{o['order_code']}</code>\n"
        f"Товар: <b>{o['product_name']}</b>\n"
        f"Покупатель: <code>{o['user_id']}</code>\n\n"
        "Отправь код/данные одним сообщением — бот сразу перешлёт их покупателю и закроет заказ:",
        parse_mode="HTML",
    )
    await call.answer()


@router.message(AdminStates.waiting_manual_order_code)
async def msg_admin_manual_order_code(message: Message, state: FSMContext, bot: Bot, db: Database):
    if not await ensure_admin(message.from_user.id, db):
        return
    code = (message.text or "").strip()
    if not code:
        await message.answer("Код не может быть пустым. Отправь код:")
        return
    d = await state.get_data()
    oid = int(d["manual_order_id"])
    o = await db.get_order_by_id(oid)
    await state.clear()
    if not o:
        await message.answer("Заказ не найден.", reply_markup=admin_home_kb(await db.is_maintenance()))
        return
    await db.mark_order_delivered(oid, code)
    try:
        await bot.send_message(
            o["user_id"],
            f"✅ <b>Твой заказ выдан администратором!</b>\n\n"
            f"📦 {o['product_name']}\n"
            f"🧾 Заказ: <code>{o['order_code']}</code>\n\n"
            f"🔑 Код / данные:\n<code>{code}</code>",
            parse_mode="HTML",
        )
        sent_note = "Покупатель получил сообщение."
    except Exception:
        sent_note = "Не удалось отправить сообщение покупателю (возможно, он заблокировал бота), но в истории заказов код сохранён."
    await message.answer(
        f"✅ Заказ <code>{o['order_code']}</code> закрыт! {sent_note}",
        reply_markup=admin_home_kb(await db.is_maintenance()),
        parse_mode="HTML",
    )


# ---------- РАССЫЛКА ----------
@router.callback_query(F.data == "admin:broadcast")
async def cb_broadcast(call: CallbackQuery, state: FSMContext, db: Database):
    if not await ensure_admin(call.from_user.id, db):
        await call.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_broadcast_text)
    await edit_banner(call, "📢 Отправь текст сообщения для рассылки всем пользователям бота:")
    await call.answer()


@router.message(AdminStates.waiting_broadcast_text)
async def msg_broadcast(message: Message, state: FSMContext, bot: Bot, db: Database):
    if not await ensure_admin(message.from_user.id, db):
        return
    text = message.text or ""
    await state.clear()
    user_ids = await db.get_all_user_ids()
    sent, failed = 0, 0
    for uid in user_ids:
        try:
            await bot.send_message(uid, text)
            sent += 1
        except Exception:
            failed += 1
    await message.answer(
        f"📢 Рассылка завершена.\nОтправлено: <b>{sent}</b> | Не доставлено: <b>{failed}</b>",
        reply_markup=admin_home_kb(await db.is_maintenance()),
        parse_mode="HTML",
    )
