from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.keyboard import InlineKeyboardBuilder


def main_menu_kb(is_admin: bool, support_url: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🛒 Купить", callback_data="catalog")
    kb.button(text="👤 Кабинет", callback_data="profile")
    kb.button(text="💰 Пополнить", callback_data="topup_balance")
    kb.button(text="📖 Правила", callback_data="rules")
    kb.button(text="🆘 Поддержка", url=support_url)
    if is_admin:
        kb.button(text="⚙️ Админ-панель", callback_data="admin:home")
        kb.adjust(1, 2, 2, 1)
    else:
        kb.adjust(1, 2, 2)
    return kb.as_markup()


def back_to_menu_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="⬅️ В главное меню", callback_data="menu")
    return kb.as_markup()


def categories_kb(categories: list[dict]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for c in categories:
        kb.button(text=f"📁 {c['name']}", callback_data=f"cat:{c['id']}")
    kb.button(text="⬅️ В меню", callback_data="menu")
    kb.adjust(1)
    return kb.as_markup()


def products_kb(products: list[dict], category_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for p in products:
        is_api = bool(p.get("supplier_sku"))
        if not is_api and int(p.get("stock") or 0) <= 0:
            label = f"❌ {p['name']} — нет в наличии"
        else:
            stock_label = "API" if is_api else f"{p['stock']} шт."
            label = f"{p['name']} — {p['price_uah']:.0f} грн ({stock_label})"
        kb.button(text=label, callback_data=f"prod:{p['id']}")
    kb.button(text="⬅️ К категориям", callback_data="catalog")
    kb.adjust(1)
    return kb.as_markup()


def product_buy_kb(product: dict, has_mono: bool, has_ton: bool) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    pid = product["id"]
    kb.button(text=f"💰 С баланса UAH ({product['price_uah']:.2f} грн)", callback_data=f"buy:balance:{pid}")
    if product["price_stars"] > 0:
        kb.button(text=f"⭐ С баланса Stars ({product['price_stars']} ⭐)", callback_data=f"buy:bal_stars:{pid}")
    if product["price_ton"] > 0:
        kb.button(text=f"💎 С баланса TON ({product['price_ton']} TON)", callback_data=f"buy:bal_ton:{pid}")
    if has_mono:
        kb.button(
            text=f"💳 Карта / Apple Pay / Google Pay ({product['price_uah']:.0f} грн)",
            callback_data=f"buy:mono:{pid}",
        )
    if product["price_stars"] > 0:
        kb.button(
            text=f"⭐️ Оплатить Telegram Stars ({product['price_stars']} ⭐)",
            callback_data=f"buy:stars:{pid}",
        )
    if has_ton and product["price_ton"] > 0:
        kb.button(
            text=f"💎 Оплатить TON ({product['price_ton']} TON)",
            callback_data=f"buy:ton:{pid}",
        )
    kb.button(text="⬅️ Назад", callback_data=f"cat:{product['category_id']}")
    kb.adjust(1)
    return kb.as_markup()


def profile_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="💸 Пополнить баланс", callback_data="topup_balance")
    kb.button(text="🎁 Промокод", callback_data="redeem_promo")
    kb.button(text="🛒 История покупок", callback_data="my_orders")
    kb.button(text="🌐 Язык / Language", callback_data="change_lang")
    kb.button(text="⬅️ Назад", callback_data="menu")
    kb.adjust(1)
    return kb.as_markup()


def topup_methods_kb(has_mono: bool = True, has_ton: bool = True) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="⭐️ Telegram Stars", callback_data="topup:stars")
    if has_ton:
        kb.button(text="💎 TON", callback_data="topup:ton")
    if has_mono:
        kb.button(text="₴ UAH (Карта / Apple / Google Pay)", callback_data="topup:mono")
    kb.button(text="⬅️ Назад", callback_data="profile")
    kb.adjust(1)
    return kb.as_markup()


def language_kb(current: str = "ru") -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    items = [
        ("ru", "🇷🇺 Русский"),
        ("uk", "🇺🇦 Українська"),
        ("en", "🇬🇧 English"),
    ]
    for code, label in items:
        mark = " ✅" if current == code else ""
        kb.button(text=f"{label}{mark}", callback_data=f"set_lang:{code}")
    kb.button(text="⬅️ Назад", callback_data="profile")
    kb.adjust(1)
    return kb.as_markup()


def admin_home_kb(maintenance: bool = False) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="📊 Статистика бота", callback_data="admin:stats")
    kb.button(text="🧾 История заказов", callback_data="admin:orders")
    kb.button(text="📦 Товары и коды", callback_data="admin:products")
    kb.button(text="📁 Добавить категорию", callback_data="admin:add_cat")
    kb.button(text="🗑 Удалить категорию", callback_data="admin:del_cats")
    kb.button(text="🎁 Промокоды", callback_data="admin:promos")
    kb.button(text="👑 Админы", callback_data="admin:admins")
    kb.button(text="👥 Пользователи", callback_data="admin:users")
    kb.button(text="⏳ Без кода (выдать)", callback_data="admin:pending_delivery")
    kb.button(text="🏷 Скидки и акции", callback_data="admin:discounts")
    kb.button(text="📢 Рассылка", callback_data="admin:broadcast")
    maint_text = "🔴 Тех. работы: ВКЛ" if maintenance else "🟢 Тех. работы: ВЫКЛ"
    kb.button(text=maint_text, callback_data="admin:toggle_maintenance")
    kb.button(text="⬅️ В меню пользователя", callback_data="menu")
    kb.adjust(2, 2, 2, 2, 2, 2, 1)
    return kb.as_markup()


def admin_admins_kb() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Добавить админа", callback_data="admin:add_admin")
    kb.button(text="➖ Удалить админа", callback_data="admin:remove_admin")
    kb.button(text="⬅️ Назад", callback_data="admin:home")
    kb.adjust(2, 1)
    return kb.as_markup()


def admin_promos_kb(promos: list[dict]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Создать промокод (грн)", callback_data="admin:add_promo")
    for p in promos[:10]:
        if p["is_active"]:
            kb.button(
                text=f"🚫 Отключить {p['code']} ({p['amount_uah']:.0f} грн | {p['used_count']}/{p['max_uses']})",
                callback_data=f"admin:del_promo:{p['id']}",
            )
    kb.button(text="⬅️ Назад", callback_data="admin:home")
    kb.adjust(1)
    return kb.as_markup()


def admin_products_kb(products: list[dict]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Добавить товар", callback_data="admin:add_product")
    for p in products[:25]:
        status = "✅" if p["is_active"] else "⛔️"
        kb.button(
            text=f"{status} {p['name']} (ост: {p['stock']})",
            callback_data=f"admin:prod:{p['id']}",
        )
    kb.button(text="⬅️ Назад", callback_data="admin:home")
    kb.adjust(1)
    return kb.as_markup()


def admin_product_detail_kb(product_id: int, is_active: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="📥 Загрузить коды (списком)", callback_data=f"admin:add_codes:{product_id}")
    kb.button(text="✏️ Редактировать товар", callback_data=f"admin:edit_prod:{product_id}")
    if is_active:
        kb.button(text="⛔️ Скрыть товар", callback_data=f"admin:toggle_prod:{product_id}:0")
    else:
        kb.button(text="✅ Показать товар", callback_data=f"admin:toggle_prod:{product_id}:1")
    kb.button(text="🗑 Удалить товар", callback_data=f"admin:del_prod:{product_id}")
    kb.button(text="⬅️ К товарам", callback_data="admin:products")
    kb.adjust(1)
    return kb.as_markup()


def admin_pick_category_kb(categories: list[dict]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for c in categories:
        kb.button(text=c["name"], callback_data=f"admin:pick_cat:{c['id']}")
    kb.button(text="❌ Отмена", callback_data="admin:products")
    kb.adjust(1)
    return kb.as_markup()


def admin_delete_categories_kb(categories: list[dict]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for c in categories:
        kb.button(text=f"🗑 {c['name']}", callback_data=f"admin:del_cat_ask:{c['id']}")
    kb.button(text="⬅️ Назад", callback_data="admin:home")
    kb.adjust(1)
    return kb.as_markup()


def admin_confirm_delete_kb(confirm_cb: str, cancel_cb: str) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Да, удалить", callback_data=confirm_cb)
    kb.button(text="❌ Отмена", callback_data=cancel_cb)
    kb.adjust(2)
    return kb.as_markup()


def admin_discounts_kb(enabled: bool) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✏️ Задать скидку (% и описание)", callback_data="admin:set_discount")
    if enabled:
        kb.button(text="⛔️ Выключить скидку", callback_data="admin:toggle_discount:0")
    else:
        kb.button(text="✅ Включить скидку", callback_data="admin:toggle_discount:1")
    kb.button(text="⬅️ Назад", callback_data="admin:home")
    kb.adjust(1)
    return kb.as_markup()


def admin_user_detail_kb(user_id: int, is_banned: bool) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="₴ Изменить UAH", callback_data=f"admin:ubal:{user_id}:uah")
    kb.button(text="⭐ Изменить Stars", callback_data=f"admin:ubal:{user_id}:stars")
    kb.button(text="💎 Изменить TON", callback_data=f"admin:ubal:{user_id}:ton")
    if is_banned:
        kb.button(text="✅ Разбанить", callback_data=f"admin:uban:{user_id}:0")
    else:
        kb.button(text="🚫 Забанить", callback_data=f"admin:uban:{user_id}:1")
    kb.button(text="🔍 Найти другого", callback_data="admin:users")
    kb.button(text="⬅️ В админку", callback_data="admin:home")
    kb.adjust(1, 2, 1, 2)
    return kb.as_markup()


def admin_edit_product_kb(product_id: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="📝 Название", callback_data=f"admin:epf:{product_id}:name")
    kb.button(text="📄 Описание", callback_data=f"admin:epf:{product_id}:description")
    kb.button(text="₴ Цена UAH", callback_data=f"admin:epf:{product_id}:price_uah")
    kb.button(text="⭐ Цена Stars", callback_data=f"admin:epf:{product_id}:price_stars")
    kb.button(text="💎 Цена TON", callback_data=f"admin:epf:{product_id}:price_ton")
    kb.button(text="⬅️ Назад к товару", callback_data=f"admin:prod:{product_id}")
    kb.adjust(2, 2, 1, 1)
    return kb.as_markup()


def admin_pending_orders_kb(orders: list[dict]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for o in orders[:15]:
        kb.button(
            text=f"⏳ {o['order_code']} — {o['product_name']}",
            callback_data=f"admin:manual_order:{o['id']}",
        )
    kb.button(text="⬅️ В админку", callback_data="admin:home")
    kb.adjust(1)
    return kb.as_markup()
