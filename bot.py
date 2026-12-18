# DIGITAL STORE SHOP V2 — SINGLE FILE EDITION
# Combined from the original V2 project files:
# bot.py + db.py + hotmail143.py + admin.py
#
# Install dependencies:
#   pip install python-telegram-bot==21.6 Flask requests
#
# Required environment variables:
#   BOT_TOKEN, ADMIN_ID
# Optional:
#   HOTMAIL143_API_KEY, DB_PATH, PORT
#
# Note: This is a single-file convenience edition of the original starter.
# The original project also included render.yaml, requirements.txt,
# .env.example and README_BN.md; those non-Python files are listed at
# the bottom of this file as reference text.

import os
import logging
import sqlite3
import threading
import requests

from flask import Flask
from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    ContextTypes, filters
)

# ---------------------------------------------------------------------
# DATABASE (original db.py, combined into this file)
# ---------------------------------------------------------------------

DB = os.getenv("DB_PATH", "shop_v2.db")

def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def init_db():
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            balance REAL NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS local_products(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            stock INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS api_products(
            id INTEGER PRIMARY KEY,
            title TEXT,
            category TEXT,
            price REAL,
            your_price REAL,
            stock INTEGER,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS deposits(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            amount REAL,
            trxid TEXT,
            status TEXT DEFAULT 'pending',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            product_name TEXT,
            quantity INTEGER,
            total REAL,
            status TEXT DEFAULT 'pending_admin',
            source TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS admin_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_id INTEGER,
            action TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """)
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('markup_percent','10')")
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('support_username','')")

def get_user(uid, username):
    with conn() as c:
        c.execute(
            "INSERT OR IGNORE INTO users(user_id,username) VALUES(?,?)",
            (uid, username)
        )
        c.execute("UPDATE users SET username=? WHERE user_id=?", (username, uid))
        r = c.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone()
        return dict(r)

def get_setting(k, default=""):
    with conn() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (k,)).fetchone()
        return r["value"] if r else default

def set_setting(k, v):
    with conn() as c:
        c.execute(
            """INSERT INTO settings(key,value) VALUES(?,?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
            (k, str(v))
        )

def list_local_products():
    with conn() as c:
        return [
            dict(r) for r in c.execute(
                "SELECT * FROM local_products WHERE active=1 ORDER BY id DESC"
            )
        ]

def list_api_products():
    with conn() as c:
        return [
            dict(r) for r in c.execute(
                "SELECT * FROM api_products ORDER BY title"
            )
        ]

def save_api_products(products):
    with conn() as c:
        for p in products:
            category = (
                (p.get("category") or {}).get("name")
                if isinstance(p.get("category"), dict)
                else p.get("category")
            )
            c.execute("""
                INSERT INTO api_products(
                    id,title,category,price,your_price,stock,updated_at
                ) VALUES(?,?,?,?,?,?,CURRENT_TIMESTAMP)
                ON CONFLICT(id) DO UPDATE SET
                    title=excluded.title,
                    category=excluded.category,
                    price=excluded.price,
                    your_price=excluded.your_price,
                    stock=excluded.stock,
                    updated_at=CURRENT_TIMESTAMP
            """, (
                p.get("id"), p.get("title"), category,
                p.get("price"), p.get("your_price"), p.get("stock", 0)
            ))

# ---------------------------------------------------------------------
# HOTMAIL143 API CLIENT (original hotmail143.py)
# Read-only catalogue/quote endpoints in this starter.
# ---------------------------------------------------------------------

HOTMAIL143_BASE = "https://hotmail143.com/api/v1"

class Hotmail143:
    """Read-only catalogue and quote client. Does not log API credentials."""

    def __init__(self, api_key):
        self.session = requests.Session()
        if api_key:
            self.session.headers["Authorization"] = f"Bearer {api_key}"
        self.session.headers["Accept"] = "application/json"

    def _get(self, path, params=None):
        response = self.session.get(
            HOTMAIL143_BASE + path, params=params, timeout=30
        )
        response.raise_for_status()
        body = response.json()
        if not body.get("success"):
            err = body.get("error", {})
            raise RuntimeError(err.get("code", "api_error"))
        return body

    def categories(self):
        return self._get("/categories")

    def products(self, **params):
        return self._get("/products", params=params)

    def product(self, product_id):
        return self._get(f"/products/{product_id}")

    def stock(self, product_id):
        return self._get(f"/products/{product_id}/stock")

    def quote(self, product_id, quantity=1):
        return self._get(
            f"/products/{product_id}/quote", {"quantity": quantity}
        )

    def me(self):
        return self._get("/me")

    def balance(self):
        return self._get("/balance")

    def stats(self):
        return self._get("/stats")

    def discounts(self):
        return self._get("/discounts")

    def referrals(self):
        return self._get("/referrals")

    def status(self):
        return self._get("/status")

# ---------------------------------------------------------------------
# ADMIN COMMANDS (original admin.py)
# ---------------------------------------------------------------------

def admin_text():
    return (
        "🛠 ADMIN CONTROL\n"
        "Commands:\n"
        "/admin - show this panel\n"
        "SET MARKUP 10\n"
        "SET SUPPORT @username\n"
        "ADD LOCAL name | price | stock\n"
        "DEPOSIT LIST\n"
        "ORDERS LIST\n"
        "API STATUS (API status is available through the API client)"
    )

async def handle_admin(update, context, text):
    t = text.strip()

    if t.upper().startswith("SET MARKUP "):
        try:
            value = float(t.split()[-1])
            if value < 0 or value > 500:
                raise ValueError()
            set_setting("markup_percent", value)
            await update.message.reply_text(f"Markup updated: {value}%")
        except ValueError:
            await update.message.reply_text(
                "Invalid markup. Example: SET MARKUP 10"
            )

    elif t.upper().startswith("SET SUPPORT "):
        value = t.split(" ", 2)[2].strip()
        set_setting("support_username", value)
        await update.message.reply_text("Support contact updated.")

    elif t.upper().startswith("ADD LOCAL "):
        try:
            name, price, stock = [x.strip() for x in t[10:].split("|")]
            with conn() as c:
                c.execute(
                    "INSERT INTO local_products(name,price,stock) VALUES(?,?,?)",
                    (name, float(price), int(stock))
                )
            await update.message.reply_text("Local product added.")
        except Exception:
            await update.message.reply_text(
                "Format: ADD LOCAL name | price | stock"
            )

    elif t.upper() == "ORDERS LIST":
        with conn() as c:
            rows = c.execute("""
                SELECT id,user_id,product_name,quantity,total,status
                FROM orders ORDER BY id DESC LIMIT 20
            """).fetchall()
        await update.message.reply_text(
            "\n".join(map(str, [tuple(r) for r in rows])) or "No orders."
        )

    elif t.upper() == "DEPOSIT LIST":
        with conn() as c:
            rows = c.execute("""
                SELECT id,user_id,amount,trxid,status
                FROM deposits ORDER BY id DESC LIMIT 20
            """).fetchall()
        await update.message.reply_text(
            "\n".join(map(str, [tuple(r) for r in rows])) or "No deposits."
        )

    else:
        await update.message.reply_text(
            "Unknown admin command. Use /admin."
        )

# ---------------------------------------------------------------------
# TELEGRAM BOT (original bot.py)
# ---------------------------------------------------------------------

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("digital-store-v2")

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
API_KEY = os.getenv("HOTMAIL143_API_KEY", "")

app_web = Flask(__name__)

@app_web.get("/")
def home():
    return "DIGITAL STORE SHOP V2 is running."

@app_web.get("/health")
def health():
    return {"status": "ok"}

def run_web():
    app_web.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", "10000")),
        threaded=True,
        use_reloader=False
    )

MENU = [
    ["🛍 BUY PRODUCTS", "👤 MY PROFILE"],
    ["💳 DEPOSIT", "💰 BALANCE"],
    ["📦 MY ORDERS", "❓ FAQ"],
    ["👥 REFERRAL", "☎️ SUPPORT"]
]

def kb():
    return ReplyKeyboardMarkup(MENU, resize_keyboard=True)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    get_user(user.id, user.username or "")
    await update.message.reply_text(
        "✨ DIGITAL STORE SHOP V2\nWelcome! Choose an option below.",
        reply_markup=kb()
    )

async def show_products(update, context):
    api = Hotmail143(API_KEY) if API_KEY else None
    lines = ["🛍 PRODUCTS", "", "🌐 API PRODUCTS"]

    if api:
        try:
            data = api.products(per_page=100)
            products = data.get("data", [])
            save_api_products(products)

            if products:
                markup = float(get_setting("markup_percent", "10"))
                for product in products[:30]:
                    price = product.get(
                        "your_price", product.get("price", 0)
                    )
                    sell_price = round(
                        float(price or 0) * (1 + markup / 100), 2
                    )
                    lines.append(
                        f"• {product.get('title', 'Product')} — "
                        f"৳{sell_price:.2f} | "
                        f"Stock: {product.get('stock', 0)}"
                    )
            else:
                lines.append("No API products available.")

        except Exception as exc:
            log.warning("API catalogue unavailable: %s", exc)
            lines.append("API catalogue temporarily unavailable.")
    else:
        lines.append("API is not configured by admin.")

    lines += ["", "🏪 LOCAL PRODUCTS"]
    local_products = list_local_products()

    if local_products:
        for product in local_products:
            lines.append(
                f"• {product['name']} — ৳{product['price']:.2f} "
                f"| Stock: {product['stock']}"
            )
    else:
        lines.append("No local products yet.")

    await update.message.reply_text("\n".join(lines), reply_markup=kb())

async def profile(update, context):
    user = get_user(
        update.effective_user.id,
        update.effective_user.username or ""
    )
    await update.message.reply_text(
        f"👤 MY PROFILE\n"
        f"ID: {user['user_id']}\n"
        f"Balance: ৳{user['balance']:.2f}\n"
        f"Status: {user['status']}",
        reply_markup=kb()
    )

async def balance(update, context):
    user = get_user(
        update.effective_user.id,
        update.effective_user.username or ""
    )
    await update.message.reply_text(
        f"💰 Available balance: ৳{user['balance']:.2f}",
        reply_markup=kb()
    )

async def faq(update, context):
    await update.message.reply_text(
        "❓ FAQ\n"
        "• Select a product from BUY PRODUCTS.\n"
        "• Check price and stock before ordering.\n"
        "• Deposits require admin approval.\n"
        "• Contact support if an order is delayed.",
        reply_markup=kb()
    )

async def deposit(update, context):
    await update.message.reply_text(
        "💳 DEPOSIT\n"
        "Send your payment using the payment details provided by the "
        "administrator, then contact support with the transaction ID. "
        "Admin approval is required.",
        reply_markup=kb()
    )

async def orders(update, context):
    await update.message.reply_text(
        "📦 Your order history will appear here after order processing "
        "is enabled.",
        reply_markup=kb()
    )

async def referral(update, context):
    await update.message.reply_text(
        f"👥 Your referral code: {update.effective_user.id}\n"
        "Referral rewards can be configured by admin.",
        reply_markup=kb()
    )

async def support(update, context):
    handle = get_setting("support_username", "")
    await update.message.reply_text(
        f"☎️ Support: {handle or 'Please contact the administrator.'}",
        reply_markup=kb()
    )

async def admin_cmd(update, context):
    if update.effective_user.id != ADMIN_ID:
        return
    await update.message.reply_text(admin_text(), reply_markup=kb())

async def text_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text_value = update.message.text

    if text_value == "🛍 BUY PRODUCTS":
        await show_products(update, context)
    elif text_value == "👤 MY PROFILE":
        await profile(update, context)
    elif text_value == "💰 BALANCE":
        await balance(update, context)
    elif text_value == "💳 DEPOSIT":
        await deposit(update, context)
    elif text_value == "📦 MY ORDERS":
        await orders(update, context)
    elif text_value == "❓ FAQ":
        await faq(update, context)
    elif text_value == "👥 REFERRAL":
        await referral(update, context)
    elif text_value == "☎️ SUPPORT":
        await support(update, context)
    elif update.effective_user.id == ADMIN_ID:
        await handle_admin(update, context, text_value)
    else:
        await update.message.reply_text(
            "Please choose an option from the menu.",
            reply_markup=kb()
        )

def main():
    init_db()
    threading.Thread(target=run_web, daemon=True).start()

    application = Application.builder().token(TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("admin", admin_cmd))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, text_router)
    )
    application.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()

# ---------------------------------------------------------------------
# ORIGINAL NON-PYTHON PROJECT FILES (reference)
# ---------------------------------------------------------------------
# requirements.txt:
# python-telegram-bot==21.6
# Flask
# requests
#
# render.yaml and .env.example were separate deployment/configuration files
# in the ZIP. Their contents are not executable Python and must be configured
# in Render/GitHub separately.
