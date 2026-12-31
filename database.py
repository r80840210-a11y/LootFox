import re
import aiosqlite
from datetime import datetime, timezone
from typing import Optional, Any

try:
    import asyncpg
except ImportError:
    asyncpg = None


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _to_pg_sql(sql: str) -> str:
    """Конвертирует SQL с ?-плейсхолдерами в PostgreSQL ($1, $2, ...)."""
    idx = 0

    def repl(_match):
        nonlocal idx
        idx += 1
        return f"${idx}"

    return re.sub(r"\?", repl, sql)


class Database:
    """
    Универсальная база данных:
    - Если задан DATABASE_URL (postgres:// или postgresql://) — работает через PostgreSQL (asyncpg),
      данные НЕ стираются при перезапусках на Render.com.
    - Если DATABASE_URL пуст — работает локально через SQLite (aiosqlite).
    """

    def __init__(self, db_path: str = "bot_store.db", database_url: str = ""):
        self.db_path = db_path
        url = (database_url or "").strip()
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        self.database_url = url
        self.use_pg = bool(self.database_url.startswith("postgresql://"))
        self.pool = None

    async def init(self, super_admin_id: int) -> None:
        if self.use_pg:
            if asyncpg is None:
                raise RuntimeError("Для PostgreSQL установи пакет asyncpg: pip install asyncpg")
            self.pool = await asyncpg.create_pool(self.database_url, min_size=1, max_size=5)
            async with self.pool.acquire() as conn:
                await conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        user_id BIGINT PRIMARY KEY,
                        username TEXT,
                        full_name TEXT,
                        balance_uah DOUBLE PRECISION NOT NULL DEFAULT 0,
                        balance_stars INTEGER NOT NULL DEFAULT 0,
                        balance_ton DOUBLE PRECISION NOT NULL DEFAULT 0,
                        is_banned INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS admins (
                        user_id BIGINT PRIMARY KEY,
                        added_by BIGINT,
                        added_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS categories (
                        id SERIAL PRIMARY KEY,
                        name TEXT NOT NULL UNIQUE,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS products (
                        id SERIAL PRIMARY KEY,
                        category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
                        name TEXT NOT NULL,
                        description TEXT NOT NULL DEFAULT '',
                        price_uah DOUBLE PRECISION NOT NULL,
                        price_stars INTEGER NOT NULL DEFAULT 0,
                        price_ton DOUBLE PRECISION NOT NULL DEFAULT 0,
                        supplier_sku TEXT,
                        is_active INTEGER NOT NULL DEFAULT 1,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS product_codes (
                        id SERIAL PRIMARY KEY,
                        product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                        code TEXT NOT NULL,
                        is_sold INTEGER NOT NULL DEFAULT 0,
                        sold_to_order_id INTEGER,
                        added_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS orders (
                        id SERIAL PRIMARY KEY,
                        order_code TEXT NOT NULL UNIQUE,
                        user_id BIGINT NOT NULL REFERENCES users(user_id),
                        order_type TEXT NOT NULL DEFAULT 'product',
                        product_id INTEGER,
                        product_name TEXT NOT NULL,
                        payment_method TEXT NOT NULL,
                        amount DOUBLE PRECISION NOT NULL,
                        currency TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'pending',
                        external_id TEXT,
                        memo TEXT,
                        delivered_code TEXT,
                        created_at TEXT NOT NULL,
                        paid_at TEXT
                    );

                    CREATE TABLE IF NOT EXISTS promocodes (
                        id SERIAL PRIMARY KEY,
                        code TEXT NOT NULL UNIQUE,
                        amount_uah DOUBLE PRECISION NOT NULL,
                        max_uses INTEGER NOT NULL DEFAULT 1,
                        used_count INTEGER NOT NULL DEFAULT 0,
                        is_active INTEGER NOT NULL DEFAULT 1,
                        created_by BIGINT,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS promo_uses (
                        id SERIAL PRIMARY KEY,
                        promo_id INTEGER NOT NULL REFERENCES promocodes(id) ON DELETE CASCADE,
                        user_id BIGINT NOT NULL,
                        used_at TEXT NOT NULL,
                        UNIQUE(promo_id, user_id)
                    );

                    CREATE TABLE IF NOT EXISTS settings (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    );
                    """
                )
                # Безопасная миграция для существующих таблиц PostgreSQL
                await conn.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS balance_stars INTEGER NOT NULL DEFAULT 0")
                await conn.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS balance_ton DOUBLE PRECISION NOT NULL DEFAULT 0")
                await conn.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS is_banned INTEGER NOT NULL DEFAULT 0")
                if super_admin_id:
                    await conn.execute(
                        "INSERT INTO admins (user_id, added_by, added_at) VALUES ($1, $2, $3) ON CONFLICT (user_id) DO NOTHING",
                        super_admin_id,
                        super_admin_id,
                        utc_now(),
                    )
        else:
            async with aiosqlite.connect(self.db_path) as db:
                await db.executescript(
                    """
                    PRAGMA journal_mode=WAL;
                    PRAGMA foreign_keys=ON;

                    CREATE TABLE IF NOT EXISTS users (
                        user_id INTEGER PRIMARY KEY,
                        username TEXT,
                        full_name TEXT,
                        balance_uah REAL NOT NULL DEFAULT 0,
                        balance_stars INTEGER NOT NULL DEFAULT 0,
                        balance_ton REAL NOT NULL DEFAULT 0,
                        is_banned INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS admins (
                        user_id INTEGER PRIMARY KEY,
                        added_by INTEGER,
                        added_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS categories (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL UNIQUE,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS products (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        category_id INTEGER NOT NULL,
                        name TEXT NOT NULL,
                        description TEXT NOT NULL DEFAULT '',
                        price_uah REAL NOT NULL,
                        price_stars INTEGER NOT NULL DEFAULT 0,
                        price_ton REAL NOT NULL DEFAULT 0,
                        supplier_sku TEXT,
                        is_active INTEGER NOT NULL DEFAULT 1,
                        created_at TEXT NOT NULL,
                        FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE CASCADE
                    );

                    CREATE TABLE IF NOT EXISTS product_codes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        product_id INTEGER NOT NULL,
                        code TEXT NOT NULL,
                        is_sold INTEGER NOT NULL DEFAULT 0,
                        sold_to_order_id INTEGER,
                        added_at TEXT NOT NULL,
                        FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
                    );

                    CREATE TABLE IF NOT EXISTS orders (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        order_code TEXT NOT NULL UNIQUE,
                        user_id INTEGER NOT NULL,
                        order_type TEXT NOT NULL DEFAULT 'product',
                        product_id INTEGER,
                        product_name TEXT NOT NULL,
                        payment_method TEXT NOT NULL,
                        amount REAL NOT NULL,
                        currency TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'pending',
                        external_id TEXT,
                        memo TEXT,
                        delivered_code TEXT,
                        created_at TEXT NOT NULL,
                        paid_at TEXT,
                        FOREIGN KEY (user_id) REFERENCES users(user_id)
                    );

                    CREATE TABLE IF NOT EXISTS promocodes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        code TEXT NOT NULL UNIQUE,
                        amount_uah REAL NOT NULL,
                        max_uses INTEGER NOT NULL DEFAULT 1,
                        used_count INTEGER NOT NULL DEFAULT 0,
                        is_active INTEGER NOT NULL DEFAULT 1,
                        created_by INTEGER,
                        created_at TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS promo_uses (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        promo_id INTEGER NOT NULL,
                        user_id INTEGER NOT NULL,
                        used_at TEXT NOT NULL,
                        UNIQUE(promo_id, user_id),
                        FOREIGN KEY (promo_id) REFERENCES promocodes(id) ON DELETE CASCADE
                    );

                    CREATE TABLE IF NOT EXISTS settings (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    );
                    """
                )
                # Безопасная миграция для существующих таблиц SQLite
                cur = await db.execute("PRAGMA table_info(users)")
                cols = {row[1] for row in await cur.fetchall()}
                if "balance_stars" not in cols:
                    await db.execute("ALTER TABLE users ADD COLUMN balance_stars INTEGER NOT NULL DEFAULT 0")
                if "balance_ton" not in cols:
                    await db.execute("ALTER TABLE users ADD COLUMN balance_ton REAL NOT NULL DEFAULT 0")
                if "is_banned" not in cols:
                    await db.execute("ALTER TABLE users ADD COLUMN is_banned INTEGER NOT NULL DEFAULT 0")
                if super_admin_id:
                    await db.execute(
                        "INSERT OR IGNORE INTO admins (user_id, added_by, added_at) VALUES (?, ?, ?)",
                        (super_admin_id, super_admin_id, utc_now()),
                    )
                await db.commit()

    async def close(self) -> None:
        if self.pool is not None:
            await self.pool.close()
            self.pool = None

    # ---------- Internal query helpers ----------
    async def _execute(self, sql: str, params: tuple = ()) -> int:
        if self.use_pg:
            async with self.pool.acquire() as conn:
                status = await conn.execute(_to_pg_sql(sql), *params)
                parts = status.split()
                return int(parts[-1]) if parts and parts[-1].isdigit() else 0
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(sql, params)
            await db.commit()
            return cur.rowcount

    async def _insert_returning_id(self, sql: str, params: tuple = ()) -> int:
        if self.use_pg:
            async with self.pool.acquire() as conn:
                val = await conn.fetchval(_to_pg_sql(sql) + " RETURNING id", *params)
                return int(val)
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(sql, params)
            await db.commit()
            return int(cur.lastrowid)

    async def _fetchone(self, sql: str, params: tuple = ()) -> Optional[dict]:
        if self.use_pg:
            async with self.pool.acquire() as conn:
                row = await conn.fetchrow(_to_pg_sql(sql), *params)
                return dict(row) if row else None
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(sql, params)
            row = await cur.fetchone()
            return dict(row) if row else None

    async def _fetchall(self, sql: str, params: tuple = ()) -> list[dict]:
        if self.use_pg:
            async with self.pool.acquire() as conn:
                rows = await conn.fetch(_to_pg_sql(sql), *params)
                return [dict(r) for r in rows]
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(sql, params)
            rows = await cur.fetchall()
            return [dict(r) for r in rows]

    async def _scalar(self, sql: str, params: tuple = ()) -> Any:
        if self.use_pg:
            async with self.pool.acquire() as conn:
                val = await conn.fetchval(_to_pg_sql(sql), *params)
                return val if val is not None else 0
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(sql, params)
            row = await cur.fetchone()
            return row[0] if row and row[0] is not None else 0

    # ---------- Users ----------
    async def upsert_user(self, user_id: int, username: Optional[str], full_name: str) -> None:
        await self._execute(
            """
            INSERT INTO users (user_id, username, full_name, balance_uah, created_at)
            VALUES (?, ?, ?, 0, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                full_name = excluded.full_name
            """,
            (user_id, username or "", full_name or "", utc_now()),
        )

    async def get_user(self, user_id: int) -> Optional[dict]:
        return await self._fetchone("SELECT * FROM users WHERE user_id = ?", (user_id,))

    async def add_balance(self, user_id: int, amount_uah: float) -> None:
        if self.use_pg:
            await self._execute(
                "UPDATE users SET balance_uah = ROUND((balance_uah + ?)::numeric, 2)::double precision WHERE user_id = ?",
                (float(amount_uah), user_id),
            )
        else:
            await self._execute(
                "UPDATE users SET balance_uah = ROUND(balance_uah + ?, 2) WHERE user_id = ?",
                (float(amount_uah), user_id),
            )

    async def deduct_balance(self, user_id: int, amount_uah: float) -> bool:
        if self.use_pg:
            rc = await self._execute(
                "UPDATE users SET balance_uah = ROUND((balance_uah - ?)::numeric, 2)::double precision "
                "WHERE user_id = ? AND balance_uah >= ?",
                (float(amount_uah), user_id, float(amount_uah)),
            )
        else:
            rc = await self._execute(
                "UPDATE users SET balance_uah = ROUND(balance_uah - ?, 2) "
                "WHERE user_id = ? AND balance_uah >= ?",
                (float(amount_uah), user_id, float(amount_uah)),
            )
        return rc > 0

    async def add_balance_stars(self, user_id: int, amount_stars: int) -> None:
        await self._execute(
            "UPDATE users SET balance_stars = balance_stars + ? WHERE user_id = ?",
            (int(amount_stars), user_id),
        )

    async def deduct_balance_stars(self, user_id: int, amount_stars: int) -> bool:
        rc = await self._execute(
            "UPDATE users SET balance_stars = balance_stars - ? WHERE user_id = ? AND balance_stars >= ?",
            (int(amount_stars), user_id, int(amount_stars)),
        )
        return rc > 0

    async def add_balance_ton(self, user_id: int, amount_ton: float) -> None:
        if self.use_pg:
            await self._execute(
                "UPDATE users SET balance_ton = ROUND((balance_ton + ?)::numeric, 6)::double precision WHERE user_id = ?",
                (float(amount_ton), user_id),
            )
        else:
            await self._execute(
                "UPDATE users SET balance_ton = ROUND(balance_ton + ?, 6) WHERE user_id = ?",
                (float(amount_ton), user_id),
            )

    async def deduct_balance_ton(self, user_id: int, amount_ton: float) -> bool:
        if self.use_pg:
            rc = await self._execute(
                "UPDATE users SET balance_ton = ROUND((balance_ton - ?)::numeric, 6)::double precision "
                "WHERE user_id = ? AND balance_ton >= ?",
                (float(amount_ton), user_id, float(amount_ton)),
            )
        else:
            rc = await self._execute(
                "UPDATE users SET balance_ton = ROUND(balance_ton - ?, 6) "
                "WHERE user_id = ? AND balance_ton >= ?",
                (float(amount_ton), user_id, float(amount_ton)),
            )
        return rc > 0

    async def find_user(self, query: str) -> Optional[dict]:
        q = (query or "").strip().lstrip("@")
        if not q:
            return None
        if q.isdigit():
            return await self._fetchone("SELECT * FROM users WHERE user_id = ?", (int(q),))
        return await self._fetchone(
            "SELECT * FROM users WHERE LOWER(username) = LOWER(?) LIMIT 1",
            (q,),
        )

    async def set_user_banned(self, user_id: int, banned: bool) -> None:
        await self._execute("UPDATE users SET is_banned = ? WHERE user_id = ?", (1 if banned else 0, user_id))

    async def is_banned(self, user_id: int) -> bool:
        row = await self._fetchone("SELECT is_banned FROM users WHERE user_id = ?", (user_id,))
        return bool(row and row.get("is_banned"))

    async def get_all_user_ids(self) -> list[int]:
        rows = await self._fetchall("SELECT user_id FROM users")
        return [int(r["user_id"]) for r in rows]

    # ---------- Admins ----------
    async def is_admin(self, user_id: int) -> bool:
        row = await self._fetchone("SELECT 1 AS ok FROM admins WHERE user_id = ?", (user_id,))
        return row is not None

    async def list_admins(self) -> list[dict]:
        return await self._fetchall(
            """
            SELECT a.user_id, a.added_by, a.added_at, u.username, u.full_name
            FROM admins a
            LEFT JOIN users u ON u.user_id = a.user_id
            ORDER BY a.added_at ASC
            """
        )

    async def add_admin(self, user_id: int, added_by: int) -> None:
        if self.use_pg:
            await self._execute(
                "INSERT INTO admins (user_id, added_by, added_at) VALUES (?, ?, ?) ON CONFLICT (user_id) DO NOTHING",
                (user_id, added_by, utc_now()),
            )
        else:
            await self._execute(
                "INSERT OR IGNORE INTO admins (user_id, added_by, added_at) VALUES (?, ?, ?)",
                (user_id, added_by, utc_now()),
            )

    async def remove_admin(self, user_id: int) -> bool:
        return (await self._execute("DELETE FROM admins WHERE user_id = ?", (user_id,))) > 0

    # ---------- Categories & Products ----------
    async def add_category(self, name: str) -> int:
        return await self._insert_returning_id(
            "INSERT INTO categories (name, created_at) VALUES (?, ?)",
            (name.strip(), utc_now()),
        )

    async def list_categories(self) -> list[dict]:
        return await self._fetchall("SELECT * FROM categories ORDER BY id ASC")

    async def delete_category(self, category_id: int) -> None:
        await self._execute("DELETE FROM categories WHERE id = ?", (category_id,))

    async def add_product(
        self,
        category_id: int,
        name: str,
        description: str,
        price_uah: float,
        price_stars: int,
        price_ton: float,
        supplier_sku: Optional[str] = None,
    ) -> int:
        return await self._insert_returning_id(
            """
            INSERT INTO products
            (category_id, name, description, price_uah, price_stars, price_ton, supplier_sku, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                category_id,
                name.strip(),
                description.strip(),
                round(price_uah, 2),
                int(price_stars),
                float(price_ton),
                supplier_sku.strip() if supplier_sku else None,
                utc_now(),
            ),
        )

    async def list_products_by_category(self, category_id: int, only_active: bool = True) -> list[dict]:
        cond = "AND p.is_active = 1" if only_active else ""
        return await self._fetchall(
            f"""
            SELECT p.*,
                   (SELECT COUNT(*) FROM product_codes pc WHERE pc.product_id = p.id AND pc.is_sold = 0) AS stock
            FROM products p
            WHERE p.category_id = ? {cond}
            ORDER BY p.id ASC
            """,
            (category_id,),
        )

    async def list_all_products(self) -> list[dict]:
        return await self._fetchall(
            """
            SELECT p.*, c.name AS category_name,
                   (SELECT COUNT(*) FROM product_codes pc WHERE pc.product_id = p.id AND pc.is_sold = 0) AS stock
            FROM products p
            JOIN categories c ON c.id = p.category_id
            ORDER BY c.id ASC, p.id ASC
            """
        )

    async def get_product(self, product_id: int) -> Optional[dict]:
        return await self._fetchone(
            """
            SELECT p.*,
                   (SELECT COUNT(*) FROM product_codes pc WHERE pc.product_id = p.id AND pc.is_sold = 0) AS stock
            FROM products p
            WHERE p.id = ?
            """,
            (product_id,),
        )

    async def toggle_product(self, product_id: int, is_active: int) -> None:
        await self._execute("UPDATE products SET is_active = ? WHERE id = ?", (is_active, product_id))

    async def delete_product(self, product_id: int) -> None:
        await self._execute("DELETE FROM products WHERE id = ?", (product_id,))

    async def update_product_field(self, product_id: int, field: str, value: Any) -> None:
        allowed = {"name", "description", "price_uah", "price_stars", "price_ton"}
        if field not in allowed:
            raise ValueError(f"Unsupported field: {field}")
        await self._execute(f"UPDATE products SET {field} = ? WHERE id = ?", (value, product_id))

    async def add_codes(self, product_id: int, codes: list[str]) -> int:
        clean = [c.strip() for c in codes if c.strip()]
        if not clean:
            return 0
        now = utc_now()
        if self.use_pg:
            async with self.pool.acquire() as conn:
                await conn.executemany(
                    "INSERT INTO product_codes (product_id, code, added_at) VALUES ($1, $2, $3)",
                    [(product_id, c, now) for c in clean],
                )
        else:
            async with aiosqlite.connect(self.db_path) as db:
                await db.executemany(
                    "INSERT INTO product_codes (product_id, code, added_at) VALUES (?, ?, ?)",
                    [(product_id, c, now) for c in clean],
                )
                await db.commit()
        return len(clean)

    async def reserve_and_take_code(self, product_id: int, order_id: int) -> Optional[str]:
        if self.use_pg:
            async with self.pool.acquire() as conn:
                async with conn.transaction():
                    row = await conn.fetchrow(
                        "SELECT id, code FROM product_codes "
                        "WHERE product_id = $1 AND is_sold = 0 "
                        "ORDER BY id ASC LIMIT 1 FOR UPDATE SKIP LOCKED",
                        product_id,
                    )
                    if not row:
                        return None
                    await conn.execute(
                        "UPDATE product_codes SET is_sold = 1, sold_to_order_id = $1 WHERE id = $2",
                        order_id,
                        row["id"],
                    )
                    return row["code"]
        else:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute("BEGIN IMMEDIATE")
                cur = await db.execute(
                    "SELECT id, code FROM product_codes WHERE product_id = ? AND is_sold = 0 ORDER BY id ASC LIMIT 1",
                    (product_id,),
                )
                row = await cur.fetchone()
                if not row:
                    await db.rollback()
                    return None
                code_id, code = row
                await db.execute(
                    "UPDATE product_codes SET is_sold = 1, sold_to_order_id = ? WHERE id = ?",
                    (order_id, code_id),
                )
                await db.commit()
                return code

    # ---------- Orders ----------
    async def create_order(
        self,
        order_code: str,
        user_id: int,
        order_type: str,
        product_id: Optional[int],
        product_name: str,
        payment_method: str,
        amount: float,
        currency: str,
        external_id: Optional[str] = None,
        memo: Optional[str] = None,
    ) -> int:
        return await self._insert_returning_id(
            """
            INSERT INTO orders
            (order_code, user_id, order_type, product_id, product_name, payment_method,
             amount, currency, status, external_id, memo, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)
            """,
            (
                order_code,
                user_id,
                order_type,
                product_id,
                product_name,
                payment_method,
                float(amount),
                currency,
                external_id,
                memo,
                utc_now(),
            ),
        )

    async def set_order_external_id(self, order_id: int, external_id: str) -> None:
        await self._execute("UPDATE orders SET external_id = ? WHERE id = ?", (external_id, order_id))

    async def get_order_by_id(self, order_id: int) -> Optional[dict]:
        return await self._fetchone("SELECT * FROM orders WHERE id = ?", (order_id,))

    async def get_order_by_code(self, order_code: str) -> Optional[dict]:
        return await self._fetchone("SELECT * FROM orders WHERE order_code = ?", (order_code,))

    async def get_order_by_external_id(self, external_id: str) -> Optional[dict]:
        return await self._fetchone("SELECT * FROM orders WHERE external_id = ?", (external_id,))

    async def get_pending_ton_orders(self) -> list[dict]:
        return await self._fetchall(
            "SELECT * FROM orders WHERE payment_method = 'ton' AND status = 'pending' ORDER BY id ASC"
        )

    async def mark_order_delivered(self, order_id: int, delivered_code: str) -> None:
        await self._execute(
            "UPDATE orders SET status = 'delivered', delivered_code = ?, paid_at = ? WHERE id = ?",
            (delivered_code, utc_now(), order_id),
        )

    async def mark_order_paid(self, order_id: int, delivered_code: Optional[str] = None) -> None:
        await self._execute(
            "UPDATE orders SET status = 'paid', delivered_code = COALESCE(?, delivered_code), paid_at = ? WHERE id = ?",
            (delivered_code, utc_now(), order_id),
        )

    async def mark_order_status(self, order_id: int, status: str) -> None:
        await self._execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))

    async def get_user_orders(self, user_id: int, limit: int = 15, only_paid: bool = False) -> list[dict]:
        if only_paid:
            return await self._fetchall(
                "SELECT * FROM orders WHERE user_id = ? AND status IN ('paid', 'delivered') ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            )
        return await self._fetchall(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        )

    async def get_orders_waiting_delivery(self, limit: int = 20) -> list[dict]:
        return await self._fetchall(
            """
            SELECT o.*, u.username, u.full_name
            FROM orders o
            LEFT JOIN users u ON u.user_id = o.user_id
            WHERE o.order_type = 'product'
              AND o.status = 'paid'
              AND (o.delivered_code IS NULL OR o.delivered_code = '')
            ORDER BY o.id ASC
            LIMIT ?
            """,
            (limit,),
        )

    async def get_recent_orders(self, limit: int = 20) -> list[dict]:
        return await self._fetchall(
            """
            SELECT o.*, u.username, u.full_name
            FROM orders o
            LEFT JOIN users u ON u.user_id = o.user_id
            ORDER BY o.id DESC
            LIMIT ?
            """,
            (limit,),
        )

    # ---------- Promocodes ----------
    async def create_promocode(self, code: str, amount_uah: float, max_uses: int, created_by: int) -> int:
        return await self._insert_returning_id(
            """
            INSERT INTO promocodes (code, amount_uah, max_uses, created_by, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (code.strip().upper(), round(amount_uah, 2), int(max_uses), created_by, utc_now()),
        )

    async def list_promocodes(self) -> list[dict]:
        return await self._fetchall("SELECT * FROM promocodes ORDER BY id DESC LIMIT 50")

    async def deactivate_promocode(self, promo_id: int) -> None:
        await self._execute("UPDATE promocodes SET is_active = 0 WHERE id = ?", (promo_id,))

    async def redeem_promocode(self, code: str, user_id: int) -> tuple[bool, str, float]:
        code_norm = code.strip().upper()
        if self.use_pg:
            async with self.pool.acquire() as conn:
                async with conn.transaction():
                    promo = await conn.fetchrow(
                        "SELECT * FROM promocodes WHERE code = $1 FOR UPDATE", code_norm
                    )
                    if not promo:
                        return False, "Промокод не найден.", 0.0
                    if not promo["is_active"]:
                        return False, "Этот промокод уже неактивен.", 0.0
                    if promo["used_count"] >= promo["max_uses"]:
                        return False, "Лимит использований промокода исчерпан.", 0.0
                    used = await conn.fetchrow(
                        "SELECT 1 FROM promo_uses WHERE promo_id = $1 AND user_id = $2",
                        promo["id"],
                        user_id,
                    )
                    if used:
                        return False, "Ты уже активировал этот промокод.", 0.0
                    amount = float(promo["amount_uah"])
                    await conn.execute(
                        "INSERT INTO promo_uses (promo_id, user_id, used_at) VALUES ($1, $2, $3)",
                        promo["id"],
                        user_id,
                        utc_now(),
                    )
                    await conn.execute(
                        "UPDATE promocodes SET used_count = used_count + 1 WHERE id = $1",
                        promo["id"],
                    )
                    await conn.execute(
                        "UPDATE users SET balance_uah = ROUND((balance_uah + $1)::numeric, 2)::double precision WHERE user_id = $2",
                        amount,
                        user_id,
                    )
                    return True, f"Промокод активирован! На баланс начислено +{amount:.2f} грн.", amount
        else:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute("BEGIN IMMEDIATE")
                db.row_factory = aiosqlite.Row
                cur = await db.execute("SELECT * FROM promocodes WHERE code = ?", (code_norm,))
                promo = await cur.fetchone()
                if not promo:
                    await db.rollback()
                    return False, "Промокод не найден.", 0.0
                if not promo["is_active"]:
                    await db.rollback()
                    return False, "Этот промокод уже неактивен.", 0.0
                if promo["used_count"] >= promo["max_uses"]:
                    await db.rollback()
                    return False, "Лимит использований промокода исчерпан.", 0.0
                used_cur = await db.execute(
                    "SELECT 1 FROM promo_uses WHERE promo_id = ? AND user_id = ?",
                    (promo["id"], user_id),
                )
                if await used_cur.fetchone():
                    await db.rollback()
                    return False, "Ты уже активировал этот промокод.", 0.0
                amount = float(promo["amount_uah"])
                await db.execute(
                    "INSERT INTO promo_uses (promo_id, user_id, used_at) VALUES (?, ?, ?)",
                    (promo["id"], user_id, utc_now()),
                )
                await db.execute(
                    "UPDATE promocodes SET used_count = used_count + 1 WHERE id = ?",
                    (promo["id"],),
                )
                await db.execute(
                    "UPDATE users SET balance_uah = ROUND(balance_uah + ?, 2) WHERE user_id = ?",
                    (amount, user_id),
                )
                await db.commit()
                return True, f"Промокод активирован! На баланс начислено +{amount:.2f} грн.", amount

    # ---------- Settings (Maintenance mode etc.) ----------
    async def get_setting(self, key: str, default: str = "") -> str:
        row = await self._fetchone("SELECT value FROM settings WHERE key = ?", (key,))
        return str(row["value"]) if row else default

    async def set_setting(self, key: str, value: str) -> None:
        await self._execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, value),
        )

    async def is_maintenance(self) -> bool:
        return (await self.get_setting("maintenance_mode", "0")) == "1"

    async def set_maintenance(self, enabled: bool) -> None:
        await self.set_setting("maintenance_mode", "1" if enabled else "0")

    async def get_discount(self) -> dict:
        enabled = (await self.get_setting("discount_enabled", "0")) == "1"
        raw_pct = await self.get_setting("discount_percent", "0")
        try:
            pct = max(0, min(90, int(raw_pct)))
        except ValueError:
            pct = 0
        title = await self.get_setting("discount_title", "")
        return {"enabled": enabled and pct > 0, "raw_enabled": enabled, "percent": pct, "title": title}

    async def set_discount(self, percent: int, title: str, enabled: bool = True) -> None:
        pct = max(0, min(90, int(percent)))
        await self.set_setting("discount_percent", str(pct))
        await self.set_setting("discount_title", (title or "").strip())
        await self.set_setting("discount_enabled", "1" if (enabled and pct > 0) else "0")

    async def set_discount_enabled(self, enabled: bool) -> None:
        await self.set_setting("discount_enabled", "1" if enabled else "0")

    # ---------- Stats ----------
    async def get_stats(self) -> dict:
        today_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        users_total = await self._scalar("SELECT COUNT(*) FROM users")
        users_today = await self._scalar("SELECT COUNT(*) FROM users WHERE created_at LIKE ?", (f"{today_prefix}%",))
        orders_total = await self._scalar("SELECT COUNT(*) FROM orders")
        orders_paid = await self._scalar("SELECT COUNT(*) FROM orders WHERE status IN ('paid', 'delivered')")
        rev_uah = await self._scalar(
            "SELECT COALESCE(SUM(amount), 0) FROM orders WHERE currency = 'UAH' AND status IN ('paid', 'delivered')"
        )
        rev_stars = await self._scalar(
            "SELECT COALESCE(SUM(amount), 0) FROM orders WHERE currency = 'XTR' AND status IN ('paid', 'delivered')"
        )
        rev_ton = await self._scalar(
            "SELECT COALESCE(SUM(amount), 0) FROM orders WHERE currency = 'TON' AND status IN ('paid', 'delivered')"
        )
        codes_stock = await self._scalar("SELECT COUNT(*) FROM product_codes WHERE is_sold = 0")
        codes_sold = await self._scalar("SELECT COUNT(*) FROM product_codes WHERE is_sold = 1")
        promos_active = await self._scalar("SELECT COUNT(*) FROM promocodes WHERE is_active = 1")

        return {
            "users_total": int(users_total),
            "users_today": int(users_today),
            "orders_total": int(orders_total),
            "orders_paid": int(orders_paid),
            "rev_uah": round(float(rev_uah), 2),
            "rev_stars": int(rev_stars),
            "rev_ton": round(float(rev_ton), 4),
            "codes_stock": int(codes_stock),
            "codes_sold": int(codes_sold),
            "promos_active": int(promos_active),
        }
