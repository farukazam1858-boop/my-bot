import os
import logging
import sqlite3
import asyncio
from datetime import datetime, timezone

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    ReplyKeyboardMarkup, KeyboardButton
)
from telegram.ext import (
    ApplicationBuilder, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters
)

# ============================================================
# RENDER ENVIRONMENT VARIABLES
# BOT_TOKEN = Telegram bot token from BotFather
# ADMIN_ID  = Your numeric Telegram user ID
# DB_PATH   = Optional persistent database path (recommended: /var/data/shop.db)
# ============================================================
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or "0")
DB_PATH = os.getenv("DB_PATH", "shop.db")  # Set to /var/data/shop.db after attaching a Render Persistent Disk

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO
)
log = logging.getLogger("proxy_shop")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing. Add BOT_TOKEN in Render Environment.")
if ADMIN_ID <= 0:
    raise RuntimeError("ADMIN_ID is missing or invalid. Add your numeric Telegram ID in Render Environment.")

# Create the parent folder if it exists as a path such as /var/data/shop.db.
os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)

db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
db.execute("PRAGMA foreign_keys = ON")

def execute(sql, params=()):
    cur = db.execute(sql, params)
    db.commit()
    return cur

def one(sql, params=()):
    return db.execute(sql, params).fetchone()

def all_rows(sql, params=()):
    return db.execute(sql, params).fetchall()

def init_db():
    db.executescript("""
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY, value TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT DEFAULT '',
        balance REAL DEFAULT 0,
        ref_by INTEGER,
        banned INTEGER DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        price REAL NOT NULL CHECK(price >= 0),
        active INTEGER DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS stock (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER NOT NULL,
        item TEXT NOT NULL,
        used INTEGER DEFAULT 0,
        FOREIGN KEY(product_id) REFERENCES products(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS deposits (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        method TEXT NOT NULL,
        amount_bdt REAL NOT NULL,
        trx_id TEXT NOT NULL,
        photo_file_id TEXT,
        status TEXT DEFAULT 'pending',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        reviewed_at TEXT
    );
    CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        product_name TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        total_usd REAL NOT NULL,
        delivered TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """)
    defaults = {
        "rate": "132",
        "bkash": "01700000000",
        "nagad": "01700000000",
        "rocket": "01700000000",
        "min_deposit": "20",
        "referral_pct": "5",
        "support": "@Faruk_Azam",
        "welcome": "স্বাগতম! Proxy কিনতে BUY PROXIES চাপুন।",
        "maintenance": "0",
        "deposit_instructions": "Send Money করুন, তারপর TrxID ও Screenshot পাঠান।"
    }
    for key, value in defaults.items():
        db.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (key, value))
    db.commit()

init_db()

def setting(key):
    row = one("SELECT value FROM settings WHERE key=?", (key,))
    return row["value"] if row else ""

def set_setting(key, value):
    execute("INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

def is_admin(user_id):
    return user_id == ADMIN_ID

def ensure_user(user):
    execute(
        "INSERT OR IGNORE INTO users(user_id,username) VALUES(?,?)",
        (user.id, user.username or "")
    )
    execute("UPDATE users SET username=? WHERE user_id=?", (user.username or "", user.id))

def user_row(user_id):
    return one("SELECT * FROM users WHERE user_id=?", (user_id,))

def balance(user_id):
    row = user_row(user_id)
    return float(row["balance"]) if row else 0.0

def stock_count(product_id):
    row = one("SELECT COUNT(*) AS n FROM stock WHERE product_id=? AND used=0", (product_id,))
    return int(row["n"])

def main_keyboard():
    return ReplyKeyboardMarkup([
        [KeyboardButton("🛒 BUY PROXIES")],
        [KeyboardButton("💳 DEPOSIT"), KeyboardButton("💰 BALANCE")],
        [KeyboardButton("📦 MY ORDERS"), KeyboardButton("🎁 REFERRAL")],
        [KeyboardButton("🆘 SUPPORT")]
    ], resize_keyboard=True)

def admin_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📦 Products", callback_data="a_products"),
         InlineKeyboardButton("➕ Add Product", callback_data="a_add_product")],
        [InlineKeyboardButton("📥 Add Stock", callback_data="a_add_stock"),
         InlineKeyboardButton("💳 Pending Deposits", callback_data="a_deposits")],
        [InlineKeyboardButton("👥 Users", callback_data="a_users"),
         InlineKeyboardButton("🧾 Orders", callback_data="a_orders")],
        [InlineKeyboardButton("📢 Broadcast", callback_data="a_broadcast"),
         InlineKeyboardButton("📊 Statistics", callback_data="a_stats")],
        [InlineKeyboardButton("⚙️ Settings", callback_data="a_settings")]
    ])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    ensure_user(user)
    args = context.args
    if args:
        try:
            ref_id = int(args[0])
            if ref_id != user.id and user_row(ref_id):
                execute("UPDATE users SET ref_by=? WHERE user_id=? AND ref_by IS NULL",
                        (ref_id, user.id))
        except ValueError:
            pass
    if setting("maintenance") == "1" and not is_admin(user.id):
        await update.message.reply_text("🛠️ বট Maintenance-এ আছে। পরে আবার চেষ্টা করুন।")
        return
    await update.message.reply_text(setting("welcome"), reply_markup=main_keyboard())

async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Admin access নেই।")
        return
    await update.message.reply_text("👑 ADMIN CONTROL PANEL", reply_markup=admin_keyboard())

async def send_products(message):
    products = all_rows("SELECT * FROM products WHERE active=1 ORDER BY id DESC")
    if not products:
        await message.reply_text("এখন কোনো Proxy product নেই।")
        return
    buttons = []
    for p in products:
        buttons.append([InlineKeyboardButton(
            f"{p['name']} | ${p['price']:.4f} | Stock: {stock_count(p['id'])}",
            callback_data=f"p_{p['id']}"
        )])
    await message.reply_text("🛒 Proxy বেছে নিন:", reply_markup=InlineKeyboardMarkup(buttons))

async def show_deposit_methods(message):
    text = (
        f"💳 DEPOSIT\n\n"
        f"Minimum: {setting('min_deposit')} BDT\n"
        f"Rate: 1 USD = {setting('rate')} BDT\n\n"
        f"bKash: {setting('bkash')}\n"
        f"Nagad: {setting('nagad')}\n"
        f"Rocket: {setting('rocket')}\n\n"
        f"{setting('deposit_instructions')}\n\n"
        "প্রথমে bKash / Nagad / Rocket লিখে পাঠান। উদাহরণ: bkash"
    )
    await message.reply_text(text, reply_markup=main_keyboard())

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = update.effective_user.id
    data = q.data

    # User actions
    if data.startswith("p_"):
        try:
            pid = int(data.split("_", 1)[1])
        except ValueError:
            return
        p = one("SELECT * FROM products WHERE id=? AND active=1", (pid,))
        if not p:
            await q.message.reply_text("এই Product আর উপলব্ধ নেই।")
            return
        count = stock_count(pid)
        if count < 1:
            await q.message.reply_text("দুঃখিত, এই Product-এর Stock শেষ।")
            return
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(str(n), callback_data=f"buy_{pid}_{n}") for n in (1, 2, 3)],
            [InlineKeyboardButton("5", callback_data=f"buy_{pid}_5"),
             InlineKeyboardButton("10", callback_data=f"buy_{pid}_10")]
        ])
        await q.message.reply_text(
            f"{p['name']}\nদাম: ${p['price']:.4f} / unit\n"
            f"Stock: {count}\nআপনার Balance: ${balance(uid):.4f}\nকতটি কিনবেন?",
            reply_markup=kb
        )
        return

    if data.startswith("buy_"):
        try:
            _, pid_s, qty_s = data.split("_")
            pid, qty = int(pid_s), int(qty_s)
        except ValueError:
            return
        if qty < 1 or qty > 100:
            await q.message.reply_text("Quantity সঠিক নয়।")
            return
        # Atomic stock reservation and balance deduction.
        try:
            db.execute("BEGIN IMMEDIATE")
            p = db.execute("SELECT * FROM products WHERE id=? AND active=1", (pid,)).fetchone()
            u = db.execute("SELECT balance,banned FROM users WHERE user_id=?", (uid,)).fetchone()
            if not p or not u or u["banned"]:
                db.rollback()
                await q.message.reply_text("অর্ডার করা যাচ্ছে না।")
                return
            total = float(p["price"]) * qty
            if float(u["balance"]) + 1e-9 < total:
                db.rollback()
                await q.message.reply_text(f"Balance কম। প্রয়োজন ${total:.4f}; আছে ${float(u['balance']):.4f}")
                return
            items = db.execute(
                "SELECT id,item FROM stock WHERE product_id=? AND used=0 ORDER BY id LIMIT ?",
                (pid, qty)
            ).fetchall()
            if len(items) != qty:
                db.rollback()
                await q.message.reply_text("Stock পর্যাপ্ত নেই।")
                return
            for item in items:
                db.execute("UPDATE stock SET used=1 WHERE id=? AND used=0", (item["id"],))
            db.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (total, uid))
            delivered = "\n".join(item["item"] for item in items)
            db.execute(
                "INSERT INTO orders(user_id,product_name,quantity,total_usd,delivered) VALUES(?,?,?,?,?)",
                (uid, p["name"], qty, total, delivered)
            )
            db.commit()
        except Exception:
            db.rollback()
            log.exception("Purchase failed")
            await q.message.reply_text("অর্ডার সম্পন্ন হয়নি। Admin-কে জানান।")
            return
        await q.message.reply_text(
            f"✅ Order complete\nProduct: {p['name']}\nQuantity: {qty}\n"
            f"Total: ${total:.4f}\n\nআপনার Proxy details:\n{delivered}"
        )
        return

    if data == "cancel":
        context.user_data.clear()
        await q.message.reply_text("বাতিল করা হয়েছে।", reply_markup=main_keyboard())
        return

    # Admin-only actions below
    if data.startswith("a_") or data.startswith("d_") or data.startswith("u_") or data.startswith("s_"):
        if not is_admin(uid):
            await q.message.reply_text("⛔ Admin access নেই।")
            return

    if data == "a_home":
        await q.message.reply_text("👑 ADMIN CONTROL PANEL", reply_markup=admin_keyboard())
        return
    if data == "a_products":
        rows = all_rows("SELECT * FROM products ORDER BY id DESC")
        if not rows:
            await q.message.reply_text("Product list খালি।")
        for p in rows:
            await q.message.reply_text(
                f"ID: {p['id']} | {p['name']} | ${p['price']:.4f} | "
                f"Stock: {stock_count(p['id'])} | {'Active' if p['active'] else 'Hidden'}",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("Edit price/name", callback_data=f"a_edit_{p['id']}"),
                     InlineKeyboardButton("Hide/Show", callback_data=f"a_toggle_{p['id']}")],
                    [InlineKeyboardButton("Delete", callback_data=f"a_delete_{p['id']}")]
                ])
            )
        return
    if data == "a_add_product":
        context.user_data["state"] = "add_product"
        await q.message.reply_text("Product পাঠান এই format-এ:\nনাম|দাম (USD)\nউদাহরণ: Residential Proxy|2.50")
        return
    if data == "a_add_stock":
        rows = all_rows("SELECT id,name FROM products WHERE active=1")
        if not rows:
            await q.message.reply_text("আগে Product যোগ করুন।")
            return
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(x["name"], callback_data=f"a_stock_{x['id']}")] for x in rows])
        await q.message.reply_text("কোন Product-এ Stock যোগ করবেন?", reply_markup=kb)
        return
    if data.startswith("a_stock_"):
        pid = int(data.rsplit("_", 1)[1])
        context.user_data["state"] = f"add_stock:{pid}"
        await q.message.reply_text("প্রতি লাইনে একটি Proxy দিন। শুধু বৈধ Proxy access details দিন।")
        return
    if data.startswith("a_edit_"):
        pid = int(data.rsplit("_", 1)[1])
        context.user_data["state"] = f"edit_product:{pid}"
        await q.message.reply_text("নতুন নাম|দাম পাঠান। উদাহরণ: Residential Proxy|3.00")
        return
    if data.startswith("a_toggle_"):
        pid = int(data.rsplit("_", 1)[1])
        execute("UPDATE products SET active=1-active WHERE id=?", (pid,))
        await q.message.reply_text("Product visibility পরিবর্তন হয়েছে।")
        return
    if data.startswith("a_delete_"):
        pid = int(data.rsplit("_", 1)[1])
        execute("DELETE FROM products WHERE id=?", (pid,))
        await q.message.reply_text("Product এবং তার Stock মুছে ফেলা হয়েছে।")
        return
    if data == "a_deposits":
        rows = all_rows("SELECT * FROM deposits WHERE status='pending' ORDER BY id")
        if not rows:
            await q.message.reply_text("Pending Deposit নেই।")
            return
        for d in rows:
            text = (f"Deposit #{d['id']}\nUser: {d['user_id']}\nMethod: {d['method']}\n"
                    f"Amount: {d['amount_bdt']} BDT\nTrxID: {d['trx_id']}")
            kb = InlineKeyboardMarkup([[
                InlineKeyboardButton("✅ Approve", callback_data=f"d_ok_{d['id']}"),
                InlineKeyboardButton("❌ Reject", callback_data=f"d_no_{d['id']}")
            ]])
            await q.message.reply_text(text, reply_markup=kb)
            if d["photo_file_id"]:
                try:
                    await context.bot.send_photo(ADMIN_ID, d["photo_file_id"], caption=f"Deposit #{d['id']} screenshot")
                except Exception:
                    log.exception("Could not resend deposit photo")
        return
    if data.startswith("d_ok_") or data.startswith("d_no_"):
        approve = data.startswith("d_ok_")
        did = int(data.rsplit("_", 1)[1])
        try:
            db.execute("BEGIN IMMEDIATE")
            d = db.execute("SELECT * FROM deposits WHERE id=?", (did,)).fetchone()
            if not d or d["status"] != "pending":
                db.rollback()
                await q.message.reply_text("এই Deposit আগে Review করা হয়েছে বা পাওয়া যায়নি।")
                return
            if approve:
                rate = float(setting("rate"))
                if rate <= 0:
                    db.rollback()
                    await q.message.reply_text("Settings-এ Rate ভুল আছে।")
                    return
                usd = float(d["amount_bdt"]) / rate
                db.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (usd, d["user_id"]))
                db.execute("UPDATE deposits SET status='approved',reviewed_at=? WHERE id=?",
                           (datetime.now(timezone.utc).isoformat(), did))
                ref = db.execute("SELECT ref_by FROM users WHERE user_id=?", (d["user_id"],)).fetchone()
                if ref and ref["ref_by"]:
                    pct = max(0.0, float(setting("referral_pct")))
                    bonus = usd * pct / 100.0
                    db.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (bonus, ref["ref_by"]))
            else:
                db.execute("UPDATE deposits SET status='rejected',reviewed_at=? WHERE id=?",
                           (datetime.now(timezone.utc).isoformat(), did))
                usd = 0
                ref = None
                bonus = 0
            db.commit()
        except Exception:
            db.rollback()
            log.exception("Deposit review failed")
            await q.message.reply_text("Deposit review-তে সমস্যা হয়েছে।")
            return
        if approve:
            await q.message.reply_text(f"✅ Deposit #{did} approved. Added ${usd:.4f}")
            try:
                await context.bot.send_message(d["user_id"], f"✅ Deposit approved. Balance-এ ${usd:.4f} যোগ হয়েছে।")
            except Exception:
                pass
            if ref and ref["ref_by"] and bonus > 0:
                try:
                    await context.bot.send_message(ref["ref_by"], f"🎁 Referral bonus: ${bonus:.4f}")
                except Exception:
                    pass
        else:
            await q.message.reply_text(f"❌ Deposit #{did} rejected.")
            try:
                await context.bot.send_message(d["user_id"], f"❌ Deposit #{did} rejected হয়েছে। Support: {setting('support')}")
            except Exception:
                pass
        return
    if data == "a_users":
        rows = all_rows("SELECT user_id,username,balance,banned FROM users ORDER BY created_at DESC LIMIT 20")
        if not rows:
            await q.message.reply_text("কোনো User নেই।")
            return
        for u in rows:
            await q.message.reply_text(
                f"ID: {u['user_id']}\nUsername: @{u['username'] or 'N/A'}\n"
                f"Balance: ${u['balance']:.4f}\nBanned: {'Yes' if u['banned'] else 'No'}",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton("Ban" if not u["banned"] else "Unban",
                                         callback_data=f"u_ban_{u['user_id']}")
                ]])
            )
        await q.message.reply_text("নির্দিষ্ট User-এর Balance পরিবর্তন করতে /setbalance USER_ID AMOUNT ব্যবহার করুন।")
        return
    if data.startswith("u_ban_"):
        target = int(data.rsplit("_", 1)[1])
        if target == ADMIN_ID:
            await q.message.reply_text("Admin-কে Ban করা যাবে না।")
            return
        execute("UPDATE users SET banned=1-banned WHERE user_id=?", (target,))
        u = user_row(target)
        await q.message.reply_text("User status পরিবর্তন হয়েছে: " + ("Banned" if u and u["banned"] else "Unbanned"))
        return
    if data == "a_orders":
        rows = all_rows("SELECT * FROM orders ORDER BY id DESC LIMIT 15")
        if not rows:
            await q.message.reply_text("কোনো Order নেই।")
        for o in rows:
            await q.message.reply_text(
                f"Order #{o['id']} | User {o['user_id']}\n{o['product_name']} x{o['quantity']}\n"
                f"Total: ${o['total_usd']:.4f}\nDate: {o['created_at']}"
            )
        return
    if data == "a_broadcast":
        context.user_data["state"] = "broadcast"
        await q.message.reply_text("সব User-কে পাঠানোর Message লিখুন।")
        return
    if data == "a_stats":
        users = one("SELECT COUNT(*) n FROM users")["n"]
        orders = one("SELECT COUNT(*) n FROM orders")["n"]
        deposits = one("SELECT COUNT(*) n FROM deposits WHERE status='pending'")["n"]
        products = one("SELECT COUNT(*) n FROM products WHERE active=1")["n"]
        await q.message.reply_text(f"📊 Statistics\nUsers: {users}\nOrders: {orders}\nPending deposits: {deposits}\nActive products: {products}")
        return
    if data == "a_settings":
        text = (
            "⚙️ SETTINGS\n"
            f"Rate: {setting('rate')} BDT/USD\n"
            f"bKash: {setting('bkash')}\nNagad: {setting('nagad')}\nRocket: {setting('rocket')}\n"
            f"Min deposit: {setting('min_deposit')} BDT\nReferral: {setting('referral_pct')}%\n"
            f"Support: {setting('support')}\nMaintenance: {setting('maintenance')}"
        )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("Rate", callback_data="s_rate"),
             InlineKeyboardButton("Min Deposit", callback_data="s_min_deposit")],
            [InlineKeyboardButton("bKash", callback_data="s_bkash"),
             InlineKeyboardButton("Nagad", callback_data="s_nagad")],
            [InlineKeyboardButton("Rocket", callback_data="s_rocket"),
             InlineKeyboardButton("Referral %", callback_data="s_referral_pct")],
            [InlineKeyboardButton("Support", callback_data="s_support"),
             InlineKeyboardButton("Welcome", callback_data="s_welcome")],
            [InlineKeyboardButton("Deposit Instructions", callback_data="s_deposit_instructions"),
             InlineKeyboardButton("Maintenance ON/OFF", callback_data="s_maintenance")]
        ])
        await q.message.reply_text(text, reply_markup=kb)
        return
    if data.startswith("s_"):
        key = data[2:]
        if key == "maintenance":
            set_setting("maintenance", "0" if setting("maintenance") == "1" else "1")
            await q.message.reply_text("Maintenance: " + setting("maintenance"))
        else:
            context.user_data["state"] = f"setting:{key}"
            await q.message.reply_text(f"{key} এর নতুন Value পাঠান।")
        return

async def setbalance_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id):
        return
    if len(context.args) != 2:
        await update.message.reply_text("ব্যবহার: /setbalance USER_ID AMOUNT\nউদাহরণ: /setbalance 123456789 2.5")
        return
    try:
        target = int(context.args[0])
        amount = float(context.args[1])
        if amount < 0 or not user_row(target):
            raise ValueError
        execute("UPDATE users SET balance=? WHERE user_id=?", (amount, target))
        await update.message.reply_text(f"User {target} balance set to ${amount:.4f}")
        try:
            await context.bot.send_message(target, f"Admin আপনার Balance ${amount:.4f} সেট করেছেন।")
        except Exception:
            pass
    except ValueError:
        await update.message.reply_text("সঠিক User ID ও non-negative amount দিন।")

async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    user = update.effective_user
    uid = user.id
    ensure_user(user)
    if user_row(uid)["banned"] and not is_admin(uid):
        await msg.reply_text("⛔ আপনার অ্যাকাউন্ট সীমাবদ্ধ করা হয়েছে।")
        return

    # Admin workflow states
    state = context.user_data.get("state")
    if is_admin(uid) and state:
        if state == "add_product":
            try:
                name, price_s = msg.text.split("|", 1)
                price = float(price_s.strip())
                if not name.strip() or price < 0:
                    raise ValueError
                execute("INSERT INTO products(name,price) VALUES(?,?)", (name.strip(), price))
                context.user_data.pop("state", None)
                await msg.reply_text("✅ Product যোগ হয়েছে।")
            except ValueError:
                await msg.reply_text("Format ভুল। লিখুন: Product Name|2.50")
            return
        if state.startswith("add_stock:"):
            pid = int(state.split(":", 1)[1])
            lines = [x.strip() for x in msg.text.splitlines() if x.strip()]
            if not lines:
                await msg.reply_text("কমপক্ষে একটি Stock line দিন।")
                return
            if not one("SELECT id FROM products WHERE id=?", (pid,)):
                context.user_data.pop("state", None)
                await msg.reply_text("Product পাওয়া যায়নি।")
                return
            db.executemany("INSERT INTO stock(product_id,item) VALUES(?,?)", [(pid, x) for x in lines])
            db.commit()
            context.user_data.pop("state", None)
            await msg.reply_text(f"✅ {len(lines)} টি Proxy Stock যোগ হয়েছে।")
            return
        if state.startswith("edit_product:"):
            pid = int(state.split(":", 1)[1])
            try:
                name, price_s = msg.text.split("|", 1)
                price = float(price_s.strip())
                if price < 0 or not name.strip():
                    raise ValueError
                execute("UPDATE products SET name=?,price=? WHERE id=?", (name.strip(), price, pid))
                context.user_data.pop("state", None)
                await msg.reply_text("✅ Product আপডেট হয়েছে।")
            except ValueError:
                await msg.reply_text("Format: নতুন নাম|দাম")
            return
        if state.startswith("setting:"):
            key = state.split(":", 1)[1]
            allowed = {"rate", "min_deposit", "bkash", "nagad", "rocket",
                       "referral_pct", "support", "welcome", "deposit_instructions"}
            if key not in allowed:
                context.user_data.pop("state", None)
                await msg.reply_text("এই Setting পরিবর্তন করা যাবে না।")
                return
            if key in {"rate", "min_deposit", "referral_pct"}:
                try:
                    val = float(msg.text.strip())
                    if val <= 0 and key != "referral_pct":
                        raise ValueError
                    if key == "referral_pct" and not 0 <= val <= 100:
                        raise ValueError
                except ValueError:
                    await msg.reply_text("সঠিক সংখ্যা দিন।")
                    return
            set_setting(key, msg.text.strip())
            context.user_data.pop("state", None)
            await msg.reply_text(f"✅ {key} আপডেট হয়েছে।")
            return
        if state == "broadcast":
            context.user_data.pop("state", None)
            targets = all_rows("SELECT user_id FROM users WHERE banned=0")
            sent = 0
            for target in targets:
                try:
                    await context.bot.send_message(target["user_id"], msg.text)
                    sent += 1
                except Exception:
                    pass
            await msg.reply_text(f"Broadcast complete: {sent}/{len(targets)} sent.")
            return

    # Deposit flow: method -> amount -> TrxID -> screenshot
    deposit = context.user_data.get("deposit")
    if deposit:
        step = deposit.get("step")
        if step == "method":
            method = msg.text.strip().lower()
            if method not in {"bkash", "nagad", "rocket"}:
                await msg.reply_text("শুধু bkash, nagad অথবা rocket লিখুন।")
                return
            deposit.update(method=method, step="amount")
            await msg.reply_text("কত BDT Send Money করেছেন? শুধু Amount লিখুন।")
            return
        if step == "amount":
            try:
                amount = float(msg.text.strip())
                if amount < float(setting("min_deposit")):
                    await msg.reply_text(f"Minimum deposit {setting('min_deposit')} BDT।")
                    return
                if amount <= 0:
                    raise ValueError
                deposit.update(amount=amount, step="trx")
                await msg.reply_text("এখন Transaction ID (TrxID) পাঠান।")
            except ValueError:
                await msg.reply_text("সঠিক Amount লিখুন, যেমন 200")
            return
        if step == "trx":
            if len(msg.text.strip()) < 4:
                await msg.reply_text("সঠিক TrxID পাঠান।")
                return
            deposit.update(trx=msg.text.strip(), step="photo")
            await msg.reply_text("এখন Payment Screenshot ছবি হিসেবে পাঠান।")
            return

    if msg.text == "🛒 BUY PROXIES":
        await send_products(msg)
    elif msg.text == "💳 DEPOSIT":
        context.user_data["deposit"] = {"step": "method"}
        await show_deposit_methods(msg)
    elif msg.text == "💰 BALANCE":
        await msg.reply_text(f"আপনার Balance: ${balance(uid):.4f}", reply_markup=main_keyboard())
    elif msg.text == "📦 MY ORDERS":
        rows = all_rows("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10", (uid,))
        if not rows:
            await msg.reply_text("এখনো কোনো Order নেই।", reply_markup=main_keyboard())
        else:
            text = "\n\n".join(
                f"Order #{o['id']} | {o['product_name']} x{o['quantity']} | ${o['total_usd']:.4f}\n{o['created_at']}"
                for o in rows
            )
            await msg.reply_text(text, reply_markup=main_keyboard())
    elif msg.text == "🎁 REFERRAL":
        me = await context.bot.get_me()
        await msg.reply_text(
            f"আপনার Referral Link:\nhttps://t.me/{me.username}?start={uid}\n"
            f"Bonus: {setting('referral_pct')}% (প্রতিটি approved deposit-এ)",
            reply_markup=main_keyboard()
        )
    elif msg.text == "🆘 SUPPORT":
        await msg.reply_text(f"Support: {setting('support')}", reply_markup=main_keyboard())
    else:
        await msg.reply_text("Menu থেকে একটি অপশন বেছে নিন।", reply_markup=main_keyboard())

async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    deposit = context.user_data.get("deposit")
    if not deposit or deposit.get("step") != "photo":
        await update.message.reply_text("Deposit Screenshot জমা দিতে আগে 💳 DEPOSIT চাপুন।")
        return
    photo_id = update.message.photo[-1].file_id
    d = deposit
    execute(
        "INSERT INTO deposits(user_id,method,amount_bdt,trx_id,photo_file_id) VALUES(?,?,?,?,?)",
        (uid, d["method"], d["amount"], d["trx"], photo_id)
    )
    did = one("SELECT last_insert_rowid() id")["id"]
    context.user_data.pop("deposit", None)
    await update.message.reply_text(
        f"✅ Deposit Request জমা হয়েছে।\nRequest ID: #{did}\nAdmin review করলে Balance যোগ হবে।",
        reply_markup=main_keyboard()
    )
    caption = (
        f"💳 New Deposit #{did}\nUser: {uid}\nMethod: {d['method']}\n"
        f"Amount: {d['amount']} BDT\nTrxID: {d['trx']}"
    )
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Approve", callback_data=f"d_ok_{did}"),
        InlineKeyboardButton("❌ Reject", callback_data=f"d_no_{did}")
    ]])
    try:
        await context.bot.send_photo(ADMIN_ID, photo_id, caption=caption, reply_markup=kb)
    except Exception:
        log.exception("Could not notify admin about deposit")
        await context.bot.send_message(ADMIN_ID, caption, reply_markup=kb)

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    log.exception("Unhandled bot error", exc_info=context.error)

async def run_bot():
    """Run PTB without Application.run_polling(), avoiding nested event-loop issues."""
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("setbalance", setbalance_command))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.PHOTO, photo_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    app.add_error_handler(error_handler)

    await app.initialize()
    await app.start()
    if app.updater is None:
        raise RuntimeError("Telegram Updater is unavailable. Check python-telegram-bot installation.")

    try:
        await app.updater.start_polling(drop_pending_updates=True)
        log.info("Bot is running. Polling started successfully.")
        # Keep the Render worker alive until the process is stopped.
        await asyncio.Event().wait()
    finally:
        log.info("Stopping Telegram bot...")
        if app.updater and app.updater.running:
            await app.updater.stop()
        if app.running:
            await app.stop()
        await app.shutdown()

def main():
    asyncio.run(run_bot())

if __name__ == "__main__":
    main()
