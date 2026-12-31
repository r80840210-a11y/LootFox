from aiogram.fsm.state import State, StatesGroup


class UserStates(StatesGroup):
    waiting_promo = State()
    waiting_topup_amount = State()
    waiting_topup_stars = State()
    waiting_topup_ton = State()


class AdminStates(StatesGroup):
    waiting_add_admin_id = State()
    waiting_remove_admin_id = State()
    waiting_category_name = State()
    waiting_product_category = State()
    waiting_product_name = State()
    waiting_product_desc = State()
    waiting_product_price_uah = State()
    waiting_product_price_stars = State()
    waiting_product_price_ton = State()
    waiting_product_sku = State()
    waiting_codes_text = State()
    waiting_promo_code = State()
    waiting_promo_amount = State()
    waiting_promo_uses = State()
    waiting_broadcast_text = State()
    waiting_discount_percent = State()
    waiting_discount_title = State()
    waiting_user_search = State()
    waiting_user_balance_delta = State()
    waiting_edit_product_value = State()
    waiting_manual_order_code = State()
