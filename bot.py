import os
import asyncio
import sqlite3
import threading
import logging
from contextlib import contextmanager
from flask import Flask, jsonify
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    ReplyKeyboardMarkup, KeyboardButton, BotCommand,
    BotCommandScopeDefault, BotCommandScopeChat
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters
)

# =========================================================
# DIGITAL STORE SHOP - single-file bot
# Requirements: python-telegram-bot==21.6, Flask
# Environment: BOT_TOKEN, ADMIN_ID, PORT (optional)
# =========================================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
try:
    OWNER_ID = int(os.getenv("ADMIN_ID", "0"))
except ValueError:
    OWNER_ID = 0

DB_PATH = os.getenv("DB_PATH", "shop.db")
PORT = int(os.getenv("PORT", "10000"))
logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO
)
log = logging.getLogger("digital-store")

# ---------------------- HTTP health server ----------------------
web = Flask(__name__)

@web.get("/")
def home():
    return "Digital Store Shop bot is running.", 200

@web.get("/health")
def health():
    return jsonify({"status": "ok", "service": "telegram-shop"}), 200

def run_web():
    web.run(host="0.0.0.0", port=PORT, threaded=True, use_reloader=False)

# ---------------------- Database ----------------------
db_lock = threading.RLock()
conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
conn.row_factory = sqlite3.Row

def db_exec(sql, params=()):
    with db_lock:
        cur = conn.execute(sql, params)
        conn.commit()
        return cur

def db_one(sql, params=()):
    with db_lock:
        return conn.execute(sql, params).fetchone()

def db_all(sql, params=()):
    with db_lock:
        return conn.execute(sql, params).fetchall()

def init_db():
    with db_lock:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY, name TEXT, username TEXT,
            balance REAL DEFAULT 0, spent REAL DEFAULT 0,
            ref_by INTEGER, banned INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS products(
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT,
            price REAL, description TEXT, parent INTEGER DEFAULT 0,
            active INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS stock(
            id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER,
            item TEXT, sold INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS deposits(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
            method TEXT, amount REAL, trxid TEXT, photo TEXT,
            status TEXT DEFAULT 'pending', currency TEXT DEFAULT 'BDT',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
            product TEXT, item TEXT, price REAL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS admins(user_id INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS admin_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT, admin_id INTEGER,
            action TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """)
        # Safe migration for databases created by the previous bot version.
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(deposits)")}
        if "currency" not in cols:
            conn.execute("ALTER TABLE deposits ADD COLUMN currency TEXT DEFAULT 'BDT'")
        if "created_at" not in cols:
            conn.execute("ALTER TABLE deposits ADD COLUMN created_at TEXT")
        order_cols = {r["name"] for r in conn.execute("PRAGMA table_info(orders)")}
        if "created_at" not in order_cols:
            conn.execute("ALTER TABLE orders ADD COLUMN created_at TEXT")
        # Remove only the old hard-coded channel defaults; admin may configure new values.
        conn.execute("UPDATE settings SET v='' WHERE k='channel_username' AND v='@DGT_STR_SHOP_UPDATE'")
        conn.execute("UPDATE settings SET v='' WHERE k='channel_link' AND v='https://t.me/DGT_STR_SHOP_UPDATE'")
        # Existing owner remains the primary admin.
        if OWNER_ID:
            conn.execute("INSERT OR IGNORE INTO admins(user_id) VALUES (?)", (OWNER_ID,))
        conn.commit()

    # Remove password/token fields from existing mail-product stock records.
    mail_rows = db_all("SELECT s.id,s.item,p.name FROM stock s JOIN products p ON p.id=s.product_id")
    for row in mail_rows:
        pname = (row["name"] or "").lower()
        if any(word in pname for word in ("mail", "gmail", "outlook", "hotmail")):
            safe_email = safe_email_from_stock(row["item"])
            if safe_email and safe_email != row["item"]:
                db_exec("UPDATE stock SET item=? WHERE id=?", (safe_email, row["id"]))

    if not db_one("SELECT id FROM products LIMIT 1"):
        tops = [
            ("VPN",1.20,"🛡️ Premium VPN"),
            ("Proxy",1.00,"🌐 Premium Proxy"),
            ("Trusted Mail",0.60,"📧 Trusted Mail"),
            ("Other Domain Mail",0.80,"📧 Other Domain Mail"),
            ("Recovery Added Mail",0.90,"📧 Recovery Added Mail"),
            ("Gmail OTP",0.50,"📧 Gmail OTP - FB/IG 24H X/TT 6H"),
            ("Outlook / Hotmail",0.80,"📧 Outlook / Hotmail"),
            ("Outlook Domain",1.00,"🌐 Outlook Domain"),
            ("Facebook ID",0.90,"📘 Facebook ID"),
            ("Number",0.40,"☎️ Number")
        ]
        for n,p,d in tops:
            db_exec("INSERT INTO products(name,price,description,parent) VALUES(?,?,?,0)",(n,p,d))
        gmail = db_one("SELECT id FROM products WHERE name='Gmail OTP'")
        if gmail:
            for n,p,d in [
                ("Facebook Gmail",.50,"📧 Facebook Gmail OTP"),
                ("Instagram Gmail",.50,"📧 Instagram Gmail OTP"),
                ("X (Twitter) Gmail",.50,"📧 X Twitter Gmail OTP"),
                ("TikTok Gmail",.50,"📧 TikTok Gmail OTP")
            ]:
                db_exec("INSERT INTO products(name,price,description,parent) VALUES(?,?,?,?)",(n,p,d,gmail["id"]))

def setting(key, default=""):
    r = db_one("SELECT v FROM settings WHERE k=?", (key,))
    return r["v"] if r else str(default)

def set_setting(key, value):
    db_exec("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)",(key,str(value)))

def rate():
    try: return max(0.01, float(setting("rate","132")))
    except ValueError: return 132.0

def ref_pct():
    try: return max(0.0, min(100.0, float(setting("ref_pct","5"))))
    except ValueError: return 5.0

def get_user(uid, name="", username=""):
    r = db_one("SELECT * FROM users WHERE id=?", (uid,))
    if not r:
        db_exec("INSERT OR IGNORE INTO users(id,name,username) VALUES(?,?,?)",(uid,name or "",username or ""))
        r = db_one("SELECT * FROM users WHERE id=?", (uid,))
    elif name or username:
        db_exec("UPDATE users SET name=?, username=? WHERE id=?",
                (name or r["name"], username or r["username"], uid))
        r = db_one("SELECT * FROM users WHERE id=?", (uid,))
    return r

def is_admin(uid):
    return bool(db_one("SELECT 1 FROM admins WHERE user_id=?", (uid,)))

def log_admin(uid, action):
    db_exec("INSERT INTO admin_logs(admin_id,action) VALUES(?,?)",(uid,action[:500]))

def money(v):
    return f"{float(v):.3f}"

def safe_email_from_stock(raw):
    """Return only the email address; never expose password/token fields."""
    import re
    first = (raw or "").strip().split("|", 1)[0].strip()
    if len(first) <= 254 and re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", first):
        return first
    return ""

def main_kb():
    return ReplyKeyboardMarkup([
        [KeyboardButton("🛒 BUY PRODUCTS")],
        [KeyboardButton("📧 ACTIVE GMAIL"), KeyboardButton(setting("token_code_label", "🔗 TOKEN CODE"))],
        [KeyboardButton("💲 DEPOSIT"), KeyboardButton("🌟 BALANCE")],
        [KeyboardButton("🛍️ ORDERS"), KeyboardButton("🔗 REFERRAL")],
        [KeyboardButton("✈️ SUPPORT")]
    ], resize_keyboard=True)

def back_kb(data="back"):
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back",callback_data=data)]])

def channel_name():
    return setting("channel_username", "").strip()

def channel_link():
    return setting("channel_link", "").strip()

def force_join():
    return setting("force_join", "0") == "1"

def support():
    return setting("support", "@Faruk_Azam").strip()

def payment(method):
    return setting("pay_" + method.lower(), {
        "bkash":"01759286388", "nagad":"", "rocket":"", "binance":""
    }.get(method.lower(),""))

async def joined(bot, uid):
    ch = channel_name()
    if not ch:
        return True
    try:
        member = await bot.get_chat_member(ch, uid)
        return member.status in ("member","administrator","creator")
    except Exception:
        log.warning("Could not check membership for %s in %s", uid, ch)
        return False

async def need_join(update, context):
    uid = update.effective_user.id
    if is_admin(uid) or not force_join() or not channel_name():
        return False
    if await joined(context.bot, uid):
        return False
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("📢 Join Channel",url=channel_link())],
        [InlineKeyboardButton("✅ Joined - Check Again",callback_data="check_join")]
    ])
    msg = "⚠️ বট ব্যবহার করতে আগে Update Channel-এ Join করুন।"
    if update.callback_query:
        await update.callback_query.edit_message_text(msg,reply_markup=kb)
    elif update.message:
        await update.message.reply_text(msg,reply_markup=kb)
    return True

async def safe_start(update, context):
    user = update.effective_user
    if await need_join(update, context): return
    u = get_user(user.id,user.first_name,user.username)
    if u["banned"]:
        await update.effective_message.reply_text("❌ আপনি Ban হয়েছেন।")
        return
    if context.args and context.args[0].startswith("ref_"):
        try:
            rid = int(context.args[0][4:])
            if rid != user.id:
                db_exec("UPDATE users SET ref_by=? WHERE id=? AND ref_by IS NULL",(rid,user.id))
        except ValueError:
            pass
    welcome = setting("welcome", "")
    if not welcome:
        welcome = (
            f"🟣 OTP SHOP · PREMIUM\n──────────────────\n"
            f"👋 Hello, {user.first_name}\n\n"
            f"🌟 Balance: {u['balance']:.3f}$ · ~{u['balance']*rate():.0f}৳\n"
            f"🔥 Instant delivery · Auto refund\n"
            f"✅ VPN · Proxy · Digital Products\n\n"
            f"Choose a service from the menu below."
        )
    else:
        welcome = welcome.replace("{name}", user.first_name).replace("{balance}", money(u["balance"]))
    await update.effective_message.reply_text(welcome,reply_markup=main_kb())

async def start(update, context):
    await safe_start(update,context)

async def balance_cmd(update, context):
    if await need_join(update,context): return
    u=get_user(update.effective_user.id)
    await update.message.reply_text(
        f"🌟 Your Balance\n──────────────────\n💰 Available: {u['balance']:.3f}$ · ~{u['balance']*rate():.0f}৳\n"
        f"💸 Spent: {u['spent']:.3f}$",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💲 DEPOSIT",callback_data="deposit")]])
    )

async def show_support(update, context):
    username=support().lstrip("@")
    rows=[]
    if username:
        rows.append([InlineKeyboardButton("✈️ CONTACT SUPPORT",url=f"https://t.me/{username}")])
    rows += [[InlineKeyboardButton("✍️ Write Message Here",callback_data="write_support")],
             [InlineKeyboardButton("❌ Back",callback_data="back")]]
    text=f"✈️ SUPPORT\n──────────────────\nযেকোনো সমস্যায় message করুন।\n\n👨‍💼 Support: {support()}"
    if update.callback_query:
        await update.callback_query.edit_message_text(text,reply_markup=InlineKeyboardMarkup(rows))
    else:
        await update.message.reply_text(text,reply_markup=InlineKeyboardMarkup(rows))

async def show_profile(update, context):
    uid=update.effective_user.id
    u=get_user(uid)
    refs=db_one("SELECT COUNT(*) c FROM users WHERE ref_by=?",(uid,))["c"]
    text=f"👤 Your Account Profile\n──────────────────\n🆔 User ID: {uid}\n👤 Username: @{u['username'] or 'No Username'}\n💰 Balance: ৳{u['balance']*rate():.1f} (~${u['balance']:.2f})\n🎁 Total Referral: {refs}"
    if update.callback_query: await update.callback_query.edit_message_text(text,reply_markup=back_kb())
    else: await update.message.reply_text(text)

async def show_buy(update,context,parent=0):
    uid=update.effective_user.id
    u=get_user(uid)
    rows=db_all("SELECT * FROM products WHERE parent=? AND active=1 ORDER BY id",(parent,))
    icons={"VPN":"🛡️","Proxy":"🌐","Trusted Mail":"📧","Other Domain Mail":"📧","Recovery Added Mail":"📧","Gmail OTP":"📧","Outlook / Hotmail":"📧","Outlook Domain":"🌐","Facebook ID":"📘","Number":"☎️"}
    kb=[]
    for i in range(0,len(rows),2):
        kb.append([InlineKeyboardButton(f"{icons.get(r['name'],'📦')} {r['name']}",callback_data=f"cat_{r['id']}") for r in rows[i:i+2]])
    kb.append([InlineKeyboardButton("❌ Main Menu",callback_data="back")])
    title="🛍️ Buy Products" if parent==0 else f"📦 {db_one('SELECT name FROM products WHERE id=?',(parent,))['name']}"
    text=f"{title}\n──────────────────\n🌟 Your balance: {u['balance']:.3f}$\n👆 Select a category:"
    if update.callback_query: await update.callback_query.edit_message_text(text,reply_markup=InlineKeyboardMarkup(kb))
    else: await update.message.reply_text(text,reply_markup=InlineKeyboardMarkup(kb))

async def show_deposit(update,context):
    min_dep=setting("min_deposit","20")
    kb=InlineKeyboardMarkup([
        [InlineKeyboardButton("🌸 bKash",callback_data="dep_bkash"),InlineKeyboardButton("🟠 Nagad",callback_data="dep_nagad")],
        [InlineKeyboardButton("🟣 Rocket",callback_data="dep_rocket"),InlineKeyboardButton("🟡 Binance",callback_data="dep_binance")],
        [InlineKeyboardButton("🔙 Back",callback_data="back")]
    ])
    text=f"💰 DEPOSIT — Add Balance\n──────────────────\n📱 Mobile Banking → Taka (৳)\n💲 Binance → USD ($)\n\n⏰ Minimum: {min_dep} ৳ / {setting('min_binance','1')} $\n💱 Rate: {rate():.1f} ৳ = 1 $\n\nPayment method select করুন:"
    if update.callback_query: await update.callback_query.edit_message_text(text,reply_markup=kb)
    else: await update.message.reply_text(text,reply_markup=kb)

# ---------------------- Admin UI ----------------------
def admin_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📦 Products",callback_data="adm_products"),InlineKeyboardButton("📥 Add Stock",callback_data="adm_addstock")],
        [InlineKeyboardButton("👥 Users",callback_data="adm_users"),InlineKeyboardButton("💰 Deposits",callback_data="adm_deps")],
        [InlineKeyboardButton("💸 Add Balance",callback_data="adm_addbal"),InlineKeyboardButton("📢 Broadcast",callback_data="adm_broadcast")],
        [InlineKeyboardButton("💳 Payment Settings",callback_data="adm_payments"),InlineKeyboardButton("📢 Channel Settings",callback_data="adm_channel")],
        [InlineKeyboardButton("⚙️ General Settings",callback_data="adm_settings"),InlineKeyboardButton("🛡️ Admins",callback_data="adm_admins")],
        [InlineKeyboardButton("🧾 Orders",callback_data="adm_orders"),InlineKeyboardButton("📊 Stats",callback_data="adm_stats")],
        [InlineKeyboardButton("🔧 Maintenance",callback_data="adm_maintenance"),InlineKeyboardButton("📜 Admin Logs",callback_data="adm_logs")],
        [InlineKeyboardButton("🔗 Menu & Button Links",callback_data="adm_menu_links")]
    ])

async def admin_cmd(update,context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("❌ Admin Only!")
        return
    users=db_one("SELECT COUNT(*) c FROM users")["c"]
    pending=db_one("SELECT COUNT(*) c FROM deposits WHERE status='pending'")["c"]
    await update.message.reply_text(
        f"🛡️ ADMIN PANEL — DIGITAL STORE SHOP\n──────────────────\n👥 Users: {users}\n⏳ Pending Deposits: {pending}\n💱 Rate: {rate()} ৳ = 1 $\n📢 Channel: {channel_name() or 'Disabled'}\n\nনিচ থেকে বেছে নিন:",
        reply_markup=admin_menu()
    )

async def admin_callback(q,context):
    d=q.data
    uid=q.from_user.id
    if not is_admin(uid):
        return

    if d=="adm_back":
        await q.edit_message_text("🛡️ ADMIN PANEL\nনিচ থেকে বেছে নিন:",reply_markup=admin_menu())

    elif d=="adm_products":
        rows=db_all("SELECT * FROM products WHERE parent=0 ORDER BY id")
        kb=[]
        for r in rows:
            stock=db_one("SELECT COUNT(*) c FROM stock WHERE product_id=? AND sold=0",(r["id"],))["c"]
            kb.append([InlineKeyboardButton(f"{'🟢' if r['active'] else '⚫'} {r['name']} | ${r['price']} | Stock {stock}",callback_data=f"adm_prod_{r['id']}")])
        kb += [[InlineKeyboardButton("➕ Add Product",callback_data="adm_addprod")],[InlineKeyboardButton("🔙 Admin",callback_data="adm_back")]]
        await q.edit_message_text("📦 Products — একটি প্রোডাক্ট বেছে নিন:",reply_markup=InlineKeyboardMarkup(kb))

    elif d.startswith("adm_prod_"):
        pid=int(d.rsplit("_",1)[1]); r=db_one("SELECT * FROM products WHERE id=?",(pid,))
        if not r: await q.edit_message_text("Product not found."); return
        subs=db_all("SELECT * FROM products WHERE parent=?",(pid,))
        stock=db_one("SELECT COUNT(*) c FROM stock WHERE product_id=? AND sold=0",(pid,))["c"]
        kb=[
            [InlineKeyboardButton("✏️ Change Price",callback_data=f"adm_price_{pid}"),InlineKeyboardButton("📝 Edit Name/Desc",callback_data=f"adm_editprod_{pid}")],
            [InlineKeyboardButton("📥 Add Stock",callback_data=f"adm_stock_{pid}"),InlineKeyboardButton("🗑 Delete Stock",callback_data=f"adm_delstock_{pid}")],
            [InlineKeyboardButton("🙈 Hide" if r["active"] else "👁 Show",callback_data=f"adm_toggle_{pid}"),InlineKeyboardButton("🗑 Delete Product",callback_data=f"adm_delprod_{pid}")],
            [InlineKeyboardButton("➕ Add Sub-product",callback_data=f"adm_addsub_{pid}")]
        ]
        for s in subs: kb.append([InlineKeyboardButton(f"↳ {s['name']} (${s['price']})",callback_data=f"adm_prod_{s['id']}")])
        kb.append([InlineKeyboardButton("🔙 Products",callback_data="adm_products")])
        await q.edit_message_text(f"📦 {r['name']}\nPrice: ${r['price']}\nDescription: {r['description']}\nStock: {stock}\nVisible: {'Yes' if r['active'] else 'No'}",reply_markup=InlineKeyboardMarkup(kb))

    elif d=="adm_addprod":
        context.user_data["wait"]="addprod"
        await q.edit_message_text("নতুন Product পাঠান:\nনাম|দাম|বিবরণ\n\nCancel: /cancel")

    elif d.startswith("adm_addsub_"):
        context.user_data["wait"]="addsub_"+d.rsplit("_",1)[1]
        await q.edit_message_text("Sub-product পাঠান:\nনাম|দাম|বিবরণ\n\nCancel: /cancel")

    elif d.startswith("adm_price_"):
        context.user_data["wait"]="price_"+d.rsplit("_",1)[1]
        await q.edit_message_text("নতুন দাম লিখুন (যেমন 0.80)।\n/cancel")

    elif d.startswith("adm_editprod_"):
        context.user_data["wait"]="editprod_"+d.rsplit("_",1)[1]
        await q.edit_message_text("নতুন নাম|দাম|বিবরণ পাঠান।\n/cancel")

    elif d.startswith("adm_toggle_"):
        pid=int(d.rsplit("_",1)[1])
        db_exec("UPDATE products SET active=1-active WHERE id=?",(pid,))
        await q.edit_message_text("✅ Product visibility updated.",reply_markup=back_kb("adm_products"))

    elif d.startswith("adm_delprod_"):
        pid=int(d.rsplit("_",1)[1])
        db_exec("DELETE FROM stock WHERE product_id=? AND sold=0",(pid,))
        db_exec("DELETE FROM products WHERE id=?",(pid,))
        log_admin(uid,f"Deleted product {pid}")
        await q.edit_message_text("✅ Product deleted (unsold stock removed).",reply_markup=back_kb("adm_products"))

    elif d=="adm_addstock":
        rows=db_all("SELECT id,name FROM products ORDER BY name")
        kb=[[InlineKeyboardButton(r["name"],callback_data=f"adm_stock_{r['id']}")] for r in rows]
        kb.append([InlineKeyboardButton("🔙 Admin",callback_data="adm_back")])
        await q.edit_message_text("কোন Product-এ Stock যোগ করবেন?",reply_markup=InlineKeyboardMarkup(kb))

    elif d.startswith("adm_stock_"):
        context.user_data["wait"]="addstock_"+d.rsplit("_",1)[1]
        await q.edit_message_text("প্রতি লাইনে একটি করে stock item পাঠান।\n/cancel")

    elif d.startswith("adm_delstock_"):
        pid=int(d.rsplit("_",1)[1])
        db_exec("DELETE FROM stock WHERE product_id=? AND sold=0",(pid,))
        await q.edit_message_text("✅ সব unsold stock মুছে ফেলা হয়েছে।",reply_markup=back_kb("adm_products"))

    elif d=="adm_users":
        rows=db_all("SELECT * FROM users ORDER BY id DESC LIMIT 20")
        kb=[[InlineKeyboardButton(f"{r['name'] or r['id']} | ${r['balance']:.2f} | {'🚫' if r['banned'] else '✅'}",callback_data=f"adm_user_{r['id']}")] for r in rows]
        kb.append([InlineKeyboardButton("🔙 Admin",callback_data="adm_back")])
        await q.edit_message_text("👥 সর্বশেষ ২০ জন User:",reply_markup=InlineKeyboardMarkup(kb))

    elif d.startswith("adm_user_"):
        target=int(d.rsplit("_",1)[1]); r=db_one("SELECT * FROM users WHERE id=?",(target,))
        if not r: await q.edit_message_text("User not found."); return
        kb=[
            [InlineKeyboardButton("➕ Add Balance",callback_data=f"adm_baladd_{target}"),InlineKeyboardButton("➖ Deduct",callback_data=f"adm_baldel_{target}")],
            [InlineKeyboardButton("🚫 Ban" if not r["banned"] else "✅ Unban",callback_data=f"adm_ban_{target}")],
            [InlineKeyboardButton("🔙 Users",callback_data="adm_users")]
        ]
        await q.edit_message_text(f"👤 {r['name']}\nID: {target}\nUsername: @{r['username'] or '-'}\nBalance: ${r['balance']:.3f}\nSpent: ${r['spent']:.3f}\nBanned: {r['banned']}",reply_markup=InlineKeyboardMarkup(kb))

    elif d.startswith("adm_baladd_") or d.startswith("adm_baldel_"):
        action,target=d.split("_")[1],d.rsplit("_",1)[1]
        context.user_data["wait"]=("addbal_" if action=="baladd" else "deductbal_")+target
        await q.edit_message_text("Amount লিখুন (USD)।\n/cancel")

    elif d.startswith("adm_ban_"):
        target=int(d.rsplit("_",1)[1])
        db_exec("UPDATE users SET banned=1-banned WHERE id=?",(target,))
        log_admin(uid,f"Toggled ban for {target}")
        await q.edit_message_text("✅ User ban status updated.",reply_markup=back_kb("adm_users"))

    elif d=="adm_deps":
        rows=db_all("SELECT * FROM deposits WHERE status='pending' ORDER BY id DESC LIMIT 30")
        kb=[[InlineKeyboardButton(f"#{r['id']} {r['method']} {r['amount']} {r['currency']} | {r['user_id']}",callback_data=f"adm_dep_{r['id']}")] for r in rows]
        kb.append([InlineKeyboardButton("🔙 Admin",callback_data="adm_back")])
        await q.edit_message_text("💰 Pending Deposits:" if rows else "✅ কোনো Pending Deposit নেই।",reply_markup=InlineKeyboardMarkup(kb))

    elif d.startswith("adm_dep_"):
        did=int(d.rsplit("_",1)[1]); r=db_one("SELECT * FROM deposits WHERE id=?",(did,))
        if not r: await q.edit_message_text("Deposit not found."); return
        kb=[[InlineKeyboardButton("✅ Approve",callback_data=f"adm_approve_{did}"),InlineKeyboardButton("❌ Reject",callback_data=f"adm_reject_{did}")],[InlineKeyboardButton("🔙 Deposits",callback_data="adm_deps")]]
        await q.edit_message_text(f"Deposit #{did}\nUser: {r['user_id']}\nMethod: {r['method']}\nAmount: {r['amount']} {r['currency']}\nTrxID: {r['trxid']}\nScreenshot: {'Yes' if r['photo'] else 'No'}",reply_markup=InlineKeyboardMarkup(kb))
        if r["photo"]:
            try: await context.bot.send_photo(uid,r["photo"],caption=f"Deposit #{did} screenshot")
            except Exception: pass

    elif d.startswith("adm_approve_"):
        did=int(d.rsplit("_",1)[1])
        # Conditional update prevents duplicate approvals and double credit.
        r=db_one("SELECT * FROM deposits WHERE id=?",(did,))
        if not r or r["status"]!="pending":
            await q.edit_message_text("⚠️ এই Deposit আগে থেকেই প্রসেস করা হয়েছে।"); return
        usd=float(r["amount"]) if r["currency"]=="USD" else float(r["amount"])/rate()
        with db_lock:
            conn.execute("UPDATE deposits SET status='approved' WHERE id=? AND status='pending'",(did,))
            changed=conn.execute("SELECT changes()").fetchone()[0]
            if changed:
                conn.execute("UPDATE users SET balance=balance+? WHERE id=?",(usd,r["user_id"]))
                conn.commit()
        if not changed:
            await q.edit_message_text("⚠️ Deposit already processed."); return
        ref=db_one("SELECT ref_by FROM users WHERE id=?",(r["user_id"],))
        if ref and ref["ref_by"]:
            approved=db_one("SELECT COUNT(*) c FROM deposits WHERE user_id=? AND status='approved'",(r["user_id"],))["c"]
            if approved==1:
                bonus=usd*ref_pct()/100
                db_exec("UPDATE users SET balance=balance+? WHERE id=?",(bonus,ref["ref_by"]))
                try: await context.bot.send_message(ref["ref_by"],f"🎁 Referral Bonus: ${bonus:.3f}")
                except Exception: pass
        log_admin(uid,f"Approved deposit {did}")
        await q.edit_message_text(f"✅ Deposit #{did} approved. ${usd:.3f} credited.")
        try: await context.bot.send_message(r["user_id"],f"✅ Deposit Approved!\nAdded balance: ${usd:.3f}")
        except Exception: pass

    elif d.startswith("adm_reject_"):
        did=int(d.rsplit("_",1)[1]); r=db_one("SELECT * FROM deposits WHERE id=?",(did,))
        if not r or r["status"]!="pending":
            await q.edit_message_text("⚠️ Deposit already processed."); return
        db_exec("UPDATE deposits SET status='rejected' WHERE id=? AND status='pending'",(did,))
        log_admin(uid,f"Rejected deposit {did}")
        await q.edit_message_text("❌ Deposit rejected.")
        try: await context.bot.send_message(r["user_id"],f"❌ Deposit #{did} rejected. Support: {support()}")
        except Exception: pass

    elif d=="adm_addbal":
        context.user_data["wait"]="admin_addbal_input"
        await q.edit_message_text("UserID|Amount (USD)\nExample: 123456789|5\n/cancel")

    elif d=="adm_broadcast":
        context.user_data["wait"]="broadcast"
        await q.edit_message_text("Broadcast text পাঠান।\n/cancel")

    elif d=="adm_payments":
        await q.edit_message_text(
            f"💳 Payment Settings\n\nbKash: {payment('bkash') or '-'}\nNagad: {payment('nagad') or '-'}\nRocket: {payment('rocket') or '-'}\nBinance: {payment('binance') or '-'}\nMin Deposit: {setting('min_deposit','20')} ৳ / {setting('min_binance','1')} $\nRate: {rate()} ৳ = 1 $",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("bKash",callback_data="adm_pay_bkash"),InlineKeyboardButton("Nagad",callback_data="adm_pay_nagad")],
                [InlineKeyboardButton("Rocket",callback_data="adm_pay_rocket"),InlineKeyboardButton("Binance",callback_data="adm_pay_binance")],
                [InlineKeyboardButton("Min BDT",callback_data="adm_min_bdt"),InlineKeyboardButton("Min USD",callback_data="adm_min_usd")],
                [InlineKeyboardButton("🔙 Admin",callback_data="adm_back")]
            ])
        )

    elif d.startswith("adm_pay_"):
        method=d.rsplit("_",1)[1]
        context.user_data["wait"]="set_pay_"+method
        await q.edit_message_text(f"নতুন {method.upper()} নম্বর/Address পাঠান। ফাঁকা করতে /clear লিখুন।\n/cancel")

    elif d=="adm_min_bdt" or d=="adm_min_usd":
        context.user_data["wait"]="set_min_deposit" if d.endswith("bdt") else "set_min_binance"
        await q.edit_message_text("নতুন minimum amount লিখুন।\n/cancel")

    elif d=="adm_channel":
        await q.edit_message_text(
            f"📢 Channel Settings\n\nUsername: {channel_name() or 'Disabled'}\nLink: {channel_link() or '-'}\nForce Join: {'ON' if force_join() else 'OFF'}",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("✏️ Username",callback_data="adm_ch_username"),InlineKeyboardButton("🔗 Link",callback_data="adm_ch_link")],
                [InlineKeyboardButton("🔛 Toggle Force Join",callback_data="adm_ch_toggle")],
                [InlineKeyboardButton("🗑 Delete Channel",callback_data="adm_ch_delete")],
                [InlineKeyboardButton("🔙 Admin",callback_data="adm_back")]
            ])
        )

    elif d=="adm_ch_username":
        context.user_data["wait"]="set_channel_username"
        await q.edit_message_text("Channel username দিন, যেমন @MyChannel। Disable করতে /clear লিখুন।\n/cancel")

    elif d=="adm_ch_link":
        context.user_data["wait"]="set_channel_link"
        await q.edit_message_text("Channel invite/public link দিন।\n/cancel")

    elif d=="adm_ch_toggle":
        set_setting("force_join","0" if force_join() else "1")
        await q.edit_message_text("✅ Force Join setting changed.",reply_markup=back_kb("adm_channel"))

    elif d=="adm_ch_delete":
        set_setting("channel_username","")
        set_setting("channel_link","")
        set_setting("force_join","0")
        log_admin(uid,"Deleted force-join channel settings")
        await q.edit_message_text("✅ বাধ্যতামূলক Channel মুছে দেওয়া হয়েছে এবং Force Join OFF করা হয়েছে।",reply_markup=back_kb("adm_channel"))

    elif d=="adm_menu_links":
        await q.edit_message_text(
            f"🔗 Menu & Button Links\n\nTOKEN CODE label: {setting('token_code_label','🔗 TOKEN CODE')}\nTOKEN CODE URL: {setting('token_code_url','Not set')}",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("✏️ Change Button Name",callback_data="adm_token_label")],
                [InlineKeyboardButton("🌐 Set / Change URL",callback_data="adm_token_url")],
                [InlineKeyboardButton("🗑 Clear URL",callback_data="adm_token_clear")],
                [InlineKeyboardButton("🔙 Admin",callback_data="adm_back")]
            ])
        )
    elif d=="adm_token_label":
        context.user_data["wait"]="set_token_code_label"
        await q.edit_message_text("নতুন বাটনের নাম লিখুন।\n/cancel")
    elif d=="adm_token_url":
        context.user_data["wait"]="set_token_code_url"
        await q.edit_message_text("TOKEN CODE বাটনের URL পাঠান (https:// দিয়ে শুরু)।\n/cancel")
    elif d=="adm_token_clear":
        set_setting("token_code_url","")
        log_admin(uid,"Cleared TOKEN CODE URL")
        await q.edit_message_text("✅ TOKEN CODE URL মুছে ফেলা হয়েছে।",reply_markup=back_kb("adm_menu_links"))

    elif d=="adm_settings":
        await q.edit_message_text(
            f"⚙️ General Settings\nRate: {rate()} ৳ = 1 $\nSupport: {support()}\nReferral: {ref_pct()}%\nWelcome: {setting('welcome','Default')}",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("💱 Rate",callback_data="adm_set_rate"),InlineKeyboardButton("📞 Support",callback_data="adm_set_support")],
                [InlineKeyboardButton("🎁 Referral %",callback_data="adm_set_ref"),InlineKeyboardButton("👋 Welcome",callback_data="adm_set_welcome")],
                [InlineKeyboardButton("🔙 Admin",callback_data="adm_back")]
            ])
        )

    elif d in ("adm_set_rate","adm_set_support","adm_set_ref","adm_set_welcome"):
        context.user_data["wait"]={
            "adm_set_rate":"set_rate","adm_set_support":"set_support",
            "adm_set_ref":"set_ref","adm_set_welcome":"set_welcome"
        }[d]
        await q.edit_message_text("নতুন value পাঠান।\nWelcome message-এ {name} ও {balance} ব্যবহার করতে পারবেন।\n/cancel")

    elif d=="adm_admins":
        rows=db_all("SELECT user_id FROM admins ORDER BY user_id")
        kb=[[InlineKeyboardButton(f"👤 {r['user_id']}  ❌ Remove",callback_data=f"adm_adminremove_{r['user_id']}")] for r in rows if r["user_id"]!=OWNER_ID]
        kb += [[InlineKeyboardButton("➕ Add Admin",callback_data="adm_adminadd")],[InlineKeyboardButton("🔙 Admin",callback_data="adm_back")]]
        await q.edit_message_text("🛡️ Admin List\nOwner ID cannot be removed here.",reply_markup=InlineKeyboardMarkup(kb))

    elif d=="adm_adminadd":
        context.user_data["wait"]="add_admin"
        await q.edit_message_text("নতুন Admin-এর Telegram User ID পাঠান।\n/cancel")

    elif d.startswith("adm_adminremove_"):
        target=int(d.rsplit("_",1)[1])
        if target==OWNER_ID:
            await q.edit_message_text("Owner admin remove করা যাবে না।"); return
        db_exec("DELETE FROM admins WHERE user_id=?",(target,))
        log_admin(uid,f"Removed admin {target}")
        try:
            await context.bot.delete_my_commands(scope=BotCommandScopeChat(chat_id=target))
        except Exception:
            log.exception("Could not reset command menu for removed admin %s", target)
        await q.edit_message_text("✅ Admin removed.",reply_markup=back_kb("adm_admins"))

    elif d=="adm_stats":
        users=db_one("SELECT COUNT(*) c FROM users")["c"]
        bal=db_one("SELECT COALESCE(SUM(balance),0) s FROM users")["s"]
        orders=db_one("SELECT COUNT(*) c FROM orders")["c"]
        deps=db_one("SELECT COALESCE(SUM(amount),0) s FROM deposits WHERE status='approved'")["s"]
        pending=db_one("SELECT COUNT(*) c FROM deposits WHERE status='pending'")["c"]
        await q.edit_message_text(f"📊 Statistics\n\n👥 Total Users: {users}\n💰 Total Balance: ${bal:.3f}\n🛍️ Total Orders: {orders}\n💸 Approved Deposits: {deps:.2f}\n⏳ Pending Deposits: {pending}",reply_markup=back_kb("adm_back"))

    elif d=="adm_orders":
        rows=db_all("SELECT * FROM orders ORDER BY id DESC LIMIT 15")
        text="🧾 Recent Orders\n\n"+"\n".join([f"#{r['id']} User:{r['user_id']} | {r['product']} | ${r['price']:.3f}" for r in rows])
        await q.edit_message_text(text[:4000] if rows else "No orders yet.",reply_markup=back_kb("adm_back"))

    elif d=="adm_maintenance":
        enabled=setting("maintenance","0")=="1"
        set_setting("maintenance","0" if enabled else "1")
        await q.edit_message_text(f"🔧 Maintenance is now {'OFF' if enabled else 'ON'}.",reply_markup=back_kb("adm_back"))

    elif d=="adm_logs":
        rows=db_all("SELECT * FROM admin_logs ORDER BY id DESC LIMIT 15")
        text="📜 Admin Logs\n\n"+"\n".join([f"{r['created_at']} | {r['admin_id']}: {r['action']}" for r in rows])
        await q.edit_message_text(text[:4000] if rows else "No logs.",reply_markup=back_kb("adm_back"))

# ---------------------- User callbacks ----------------------
async def user_callback(update,context):
    q=update.callback_query
    d=q.data
    if d.startswith("adm_") and not is_admin(q.from_user.id):
        await q.answer("Admin only!",show_alert=True)
        return
    await q.answer()
    if d=="check_join":
        if await joined(context.bot,q.from_user.id):
            await safe_start(update,context)
        else:
            await q.edit_message_text("❌ এখনো Join করেননি।",reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📢 Join Channel",url=channel_link())],
                [InlineKeyboardButton("✅ Check Again",callback_data="check_join")]
            ]))
        return
    if d.startswith("adm_"):
        await admin_callback(q,context); return
    if await need_join(update,context): return
    if db_one("SELECT banned FROM users WHERE id=?",(q.from_user.id,)) and db_one("SELECT banned FROM users WHERE id=?",(q.from_user.id,))["banned"]:
        await q.edit_message_text("❌ আপনার অ্যাকাউন্ট Ban করা হয়েছে।"); return

    if d in ("buy","cat_gmail"):
        parent=0
        if d=="cat_gmail":
            r=db_one("SELECT id FROM products WHERE name='Gmail OTP'")
            parent=r["id"] if r else 0
        await show_buy(update,context,parent)

    elif d=="deposit": await show_deposit(update,context)
    elif d=="balance":
        u=get_user(q.from_user.id)
        await q.edit_message_text(f"🌟 Your Balance\nAvailable: ${u['balance']:.3f} (~৳{u['balance']*rate():.0f})\nSpent: ${u['spent']:.3f}",reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💲 Deposit",callback_data="deposit")]]))
    elif d=="support": await show_support(update,context)
    elif d=="profile": await show_profile(update,context)
    elif d=="mailcode":
        # This safe workflow does not request passwords, refresh tokens, client secrets or login codes.
        context.user_data["wait"]="safe_mail_request"
        await q.edit_message_text("📧 Mail support request পাঠাতে আপনার সমস্যার সংক্ষিপ্ত বিবরণ লিখুন। কোনো password, token বা OTP পাঠাবেন না।\n\nCancel: /cancel",reply_markup=back_kb())
    elif d=="referral":
        u=get_user(q.from_user.id)
        refs=db_one("SELECT COUNT(*) c FROM users WHERE ref_by=?",(q.from_user.id,))["c"]
        await q.edit_message_text(f"🎁 Referral Program\n\n🔗 https://t.me/{context.bot.username}?start=ref_{u['id']}\n👥 Total referrals: {refs}\n🎁 Bonus: {ref_pct()}% — বন্ধুর প্রথম approved deposit-এ",reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔗 Share link",url=f"https://t.me/share/url?url=https://t.me/{context.bot.username}?start=ref_{u['id']}")],[InlineKeyboardButton("🔙 Back",callback_data="back")]]))
    elif d=="orders":
        rows=db_all("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10",(q.from_user.id,))
        if not rows:
            await q.edit_message_text("🛍️ কোনো অর্ডার নেই।",reply_markup=back_kb()); return
        kb=[]
        for r in rows:
            email=safe_email_from_stock(r["item"])
            label=f"#{r['id']} {r['product']} — ${r['price']:.3f}"
            if email: label += f" — {email[:24]}"
            kb.append([InlineKeyboardButton(label[:60],callback_data=f"order_details_{r['id']}")])
        kb.append([InlineKeyboardButton("🔙 Back",callback_data="back")])
        await q.edit_message_text("🛍️ MY ORDERS\nনিচের অর্ডার থেকে বিস্তারিত দেখুন:",reply_markup=InlineKeyboardMarkup(kb))
    elif d.startswith("order_email_"):
        oid=int(d.rsplit("_",1)[1])
        order=db_one("SELECT item FROM orders WHERE id=? AND user_id=?",(oid,q.from_user.id))
        email=safe_email_from_stock(order["item"]) if order else ""
        if email:
            await q.answer("Email পাঠানো হয়েছে।")
            await q.message.reply_text(f"📧 Email Address\n```{email}```",parse_mode="Markdown")
        else:
            await q.answer("এই অর্ডারে Email Address পাওয়া যায়নি।",show_alert=True)
        return
    elif d.startswith("order_details_"):
        oid=int(d.rsplit("_",1)[1])
        order=db_one("SELECT product,item,price FROM orders WHERE id=? AND user_id=?",(oid,q.from_user.id))
        if not order:
            await q.edit_message_text("অর্ডারটি পাওয়া যায়নি।",reply_markup=back_kb("orders")); return
        email=safe_email_from_stock(order["item"])
        details=(f"📦 {order['product']}\n💰 Price: ${order['price']:.3f}\n" +
                 (f"📧 Email: {email}\n\n" if email else "") +
                 "\n🔐 নিরাপত্তার জন্য Password, Refresh Token বা Mailbox Access Token এখানে দেখানো হয় না।\n" +
                 "নিজের অনুমোদিত অ্যাকাউন্টে সরাসরি সাইন ইন করে প্রয়োজনীয় তথ্য নিজে যাচাই করুন।")
        await q.edit_message_text(details,reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("📧 Email Copy / View",callback_data=f"order_email_{oid}")],
            [InlineKeyboardButton("🔙 My Orders",callback_data="orders")]
        ]))
    elif d.startswith("cat_"):
        pid=int(d[4:]); p=db_one("SELECT * FROM products WHERE id=? AND active=1",(pid,))
        if not p: await q.edit_message_text("এই Product এখন available নয়।"); return
        children=db_all("SELECT * FROM products WHERE parent=? AND active=1",(pid,))
        if children:
            kb=[[InlineKeyboardButton(f"📦 {s['name']} — ${s['price']}",callback_data=f"cat_{s['id']}")] for s in children]
            kb.append([InlineKeyboardButton("🔙 Back",callback_data="buy")])
            await q.edit_message_text(f"📦 {p['name']}\n\nএকটি service বেছে নিন:",reply_markup=InlineKeyboardMarkup(kb)); return
        stock=db_one("SELECT COUNT(*) c FROM stock WHERE product_id=? AND sold=0",(pid,))["c"]
        await q.edit_message_text(f"{p['description']}\n\nPrice: ${p['price']:.3f}\nStock: {stock}",reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton(f"✅ Buy Now — ${p['price']:.3f} (Stock:{stock})",callback_data=f"buy_{pid}")],
            [InlineKeyboardButton("🔙 Back",callback_data="buy")]
        ]))
    elif d.startswith("buy_"):
        pid=int(d[4:])
        # Transaction protects against concurrent double-purchase.
        with db_lock:
            conn.execute("BEGIN IMMEDIATE")
            p=conn.execute("SELECT * FROM products WHERE id=? AND active=1",(pid,)).fetchone()
            u=conn.execute("SELECT * FROM users WHERE id=?",(q.from_user.id,)).fetchone()
            st=conn.execute("SELECT * FROM stock WHERE product_id=? AND sold=0 ORDER BY id LIMIT 1",(pid,)).fetchone()
            if not p or not u:
                conn.rollback(); await q.edit_message_text("Product/User not found."); return
            if u["balance"] < p["price"]:
                conn.rollback(); await q.edit_message_text(f"❌ Balance কম। আপনার: ${u['balance']:.3f} | প্রয়োজন: ${p['price']:.3f}",reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💲 Deposit",callback_data="deposit")]])); return
            if not st:
                conn.rollback(); await q.edit_message_text("❌ Stock শেষ! Admin-কে জানান।"); return
            conn.execute("UPDATE stock SET sold=1 WHERE id=?",(st["id"],))
            conn.execute("UPDATE users SET balance=balance-?,spent=spent+? WHERE id=?",(p["price"],p["price"],q.from_user.id))
            # Store only the non-secret email identifier in order history.
            safe_email=safe_email_from_stock(st["item"])
            conn.execute("INSERT INTO orders(user_id,product,item,price) VALUES(?,?,?,?)",(q.from_user.id,p["name"],safe_email,p["price"]))
            order_id=conn.execute("SELECT last_insert_rowid() id").fetchone()["id"]
            conn.commit()
        result_text=(f"✅ Purchase Successful!\n━━━━━━━━━━━━━━━━━━\n"
                     f"📦 Product: {p['name']}\n💰 Charged: ${p['price']:.3f}\n")
        if safe_email:
            result_text += f"\n📧 Email: `{safe_email}`\n"
        result_text += f"\n💰 Remaining Balance: ${u['balance']-p['price']:.3f}\n\n"
        result_text += "🔐 Password/Refresh Token বা Mailbox Access Token বট দেখায় বা সংগ্রহ করে না।"
        await q.edit_message_text(result_text,parse_mode="Markdown",reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("📧 Email Copy / View",callback_data=f"order_email_{order_id}")],
            [InlineKeyboardButton("📋 Product Details",callback_data=f"order_details_{order_id}")],
            [InlineKeyboardButton("🛍️ My Orders",callback_data="orders")]
        ]))
    elif d.startswith("dep_"):
        method=d[4:].upper()
        if method not in ("BKASH","NAGAD","ROCKET","BINANCE"): return
        if method!="BINANCE" and not payment(method):
            await q.edit_message_text(f"⚠️ {method} payment number এখনো Admin সেট করেননি।"); return
        context.user_data["wait"]="deposit_amt_"+method
        if method=="BINANCE":
            text=f"💰 BINANCE Deposit\nAddress/ID: {payment('binance') or 'Admin-এর সাথে যোগাযোগ করুন'}\nMinimum: {setting('min_binance','1')} $\nAmount USD লিখুন:"
        else:
            text=f"💰 {method} Deposit\nNumber: {payment(method)}\nRate: {rate()} ৳ = 1 $\nMinimum: {setting('min_deposit','20')} ৳\nSend Money করুন। Amount ৳ লিখুন:"
        await q.edit_message_text(text+"\n\nCancel: /cancel")
    elif d=="write_support":
        context.user_data["wait"]="support"
        await q.edit_message_text("আপনার মেসেজ লিখে পাঠান।\n/cancel")
    elif d=="back":
        await q.edit_message_text("🟣 DIGITAL STORE SHOP\n\nনিচের মেনু থেকে বেছে নিন:")

async def photo_handler(update,context):
    wait=context.user_data.get("wait")
    if not wait or not wait.startswith("deposit_proof_"): return
    user=update.effective_user
    try:
        _,_,method,amount,currency=wait.split("_",4)
        amount=float(amount)
    except Exception:
        await update.message.reply_text("Deposit session error. আবার চেষ্টা করুন।")
        context.user_data["wait"]=None; return
    caption=(update.message.caption or "").strip()
    trx=caption.replace("TrxID:","").strip() or "Not provided"
    photo=update.message.photo[-1].file_id
    db_exec("INSERT INTO deposits(user_id,method,amount,trxid,photo,currency) VALUES(?,?,?,?,?,?)",
            (user.id,method,amount,trx,photo,currency))
    did=db_one("SELECT last_insert_rowid() id")["id"]
    context.user_data["wait"]=None
    await update.message.reply_text("✅ Deposit Request পাঠানো হয়েছে। Admin যাচাই করে Approve করলে Balance যোগ হবে।",reply_markup=main_kb())
    for admin in db_all("SELECT user_id FROM admins"):
        try:
            await context.bot.send_photo(admin["user_id"],photo,caption=f"💰 New Deposit #{did}\nUser: {user.id}\nMethod: {method}\nAmount: {amount} {currency}\nTrxID: {trx}\nAdmin Panel → Deposit Requests")
        except Exception:
            pass

async def text_handler(update,context):
    if not update.message or not update.message.text: return
    txt=update.message.text.strip()
    user=update.effective_user
    wait=context.user_data.get("wait")

    # Main keyboard actions
    if txt=="🛒 BUY PRODUCTS": await show_buy(update,context,0); return
    if txt=="📧 ACTIVE GMAIL":
        r=db_one("SELECT id FROM products WHERE name='Gmail OTP'")
        await show_buy(update,context,r["id"] if r else 0); return
    if txt==setting("token_code_label", "🔗 TOKEN CODE"):
        target_url=setting("token_code_url","").strip()
        if target_url.startswith(("https://","http://")):
            await update.message.reply_text(
                "🔗 Link খুলতে নিচের বাটনে চাপ দিন।",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🌐 Open Link",url=target_url)]])
            )
        else:
            await update.message.reply_text("⚠️ এই বাটনের URL এখনো Admin Panel থেকে সেট করা হয়নি।")
        return
    if txt=="💲 DEPOSIT": await show_deposit(update,context); return
    if txt=="🌟 BALANCE": await balance_cmd(update,context); return
    if txt=="🛍️ ORDERS":
        rows=db_all("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10",(user.id,))
        if not rows:
            await update.message.reply_text("🛍️ কোনো অর্ডার নেই।",reply_markup=main_kb()); return
        kb=[]
        for r in rows:
            email=safe_email_from_stock(r["item"])
            label=f"#{r['id']} {r['product']} — ${r['price']:.3f}"
            if email: label += f" — {email[:24]}"
            kb.append([InlineKeyboardButton(label[:60],callback_data=f"order_details_{r['id']}")])
        await update.message.reply_text("🛍️ MY ORDERS\nনিচের অর্ডার থেকে বিস্তারিত দেখুন:",reply_markup=InlineKeyboardMarkup(kb))
        return
    if txt=="🔗 REFERRAL":
        u=get_user(user.id)
        refs=db_one("SELECT COUNT(*) c FROM users WHERE ref_by=?",(user.id,))["c"]
        await update.message.reply_text(f"🎁 Referral\nhttps://t.me/{context.bot.username}?start=ref_{u['id']}\nTotal: {refs}\nBonus: {ref_pct()}% প্রথম approved deposit-এ",reply_markup=main_kb()); return
    if txt=="✈️ SUPPORT": await show_support(update,context); return
    if txt=="/cancel":
        context.user_data["wait"]=None
        await update.message.reply_text("Cancelled ✅",reply_markup=main_kb()); return
    if not wait: return

    admin=is_admin(user.id)
    if wait.startswith(("set_","addprod","addsub_","addstock_","price_","editprod_","addbal_","deductbal_","admin_addbal_input","broadcast","add_admin","set_token_code_label","set_token_code_url")) and not admin:
        context.user_data["wait"]=None
        await update.message.reply_text("❌ Admin only."); return

    try:
        if wait=="set_rate":
            v=float(txt)
            if v<=0: raise ValueError()
            set_setting("rate",v); await update.message.reply_text(f"✅ Rate updated: {v} ৳"); context.user_data["wait"]=None; return
        if wait=="set_ref":
            v=float(txt)
            if not 0<=v<=100: raise ValueError()
            set_setting("ref_pct",v); await update.message.reply_text("✅ Referral % updated."); context.user_data["wait"]=None; return
        if wait=="set_token_code_label":
            label=txt.strip()
            if not label or len(label)>40: raise ValueError()
            set_setting("token_code_label",label)
            await update.message.reply_text("✅ TOKEN CODE বাটনের নাম আপডেট হয়েছে।")
            context.user_data["wait"]=None; return
        if wait=="set_token_code_url":
            if not txt.startswith(("https://","http://")): raise ValueError()
            set_setting("token_code_url",txt)
            log_admin(user.id,"Updated TOKEN CODE URL")
            await update.message.reply_text("✅ TOKEN CODE URL আপডেট হয়েছে।")
            context.user_data["wait"]=None; return
        if wait=="set_support":
            set_setting("support",txt); await update.message.reply_text("✅ Support updated."); context.user_data["wait"]=None; return
        if wait=="set_welcome":
            set_setting("welcome",txt); await update.message.reply_text("✅ Welcome message updated."); context.user_data["wait"]=None; return
        if wait.startswith("set_pay_"):
            method=wait[8:]; set_setting("pay_"+method,"" if txt=="/clear" else txt)
            await update.message.reply_text(f"✅ {method.upper()} setting updated."); context.user_data["wait"]=None; return
        if wait=="set_min_deposit" or wait=="set_min_binance":
            v=float(txt)
            if v<=0: raise ValueError()
            set_setting("min_deposit" if wait=="set_min_deposit" else "min_binance",v)
            await update.message.reply_text("✅ Minimum deposit updated."); context.user_data["wait"]=None; return
        if wait=="set_channel_username":
            val="" if txt=="/clear" else txt
            set_setting("channel_username",val)
            await update.message.reply_text("✅ Channel username updated."); context.user_data["wait"]=None; return
        if wait=="set_channel_link":
            if not txt.startswith(("https://t.me/","https://telegram.me/")): raise ValueError()
            set_setting("channel_link",txt); await update.message.reply_text("✅ Channel link updated."); context.user_data["wait"]=None; return
        if wait=="add_admin":
            target=int(txt)
            if target<=0: raise ValueError()
            db_exec("INSERT OR IGNORE INTO admins(user_id) VALUES(?)",(target,))
            log_admin(user.id,f"Added admin {target}")
            try:
                await context.bot.set_my_commands(
                    [BotCommand("start","Open shop / main menu"), BotCommand("balance","My balance"),
                     BotCommand("support","Support"), BotCommand("admin","Admin panel")],
                    scope=BotCommandScopeChat(chat_id=target)
                )
            except Exception:
                log.exception("Could not set command menu for new admin %s", target)
            await update.message.reply_text(f"✅ Admin added: {target}")
            context.user_data["wait"]=None; return
        if wait=="addprod" or wait.startswith("addsub_"):
            parts=[x.strip() for x in txt.split("|",2)]
            if len(parts)!=3: raise ValueError()
            name,price,desc=parts; price=float(price)
            if not name or price<0: raise ValueError()
            parent=int(wait.split("_",1)[1]) if wait.startswith("addsub_") else 0
            db_exec("INSERT INTO products(name,price,description,parent) VALUES(?,?,?,?)",(name,price,desc,parent))
            log_admin(user.id,f"Added product {name}")
            await update.message.reply_text(f"✅ Product added: {name}"); context.user_data["wait"]=None; return
        if wait.startswith("addstock_"):
            pid=int(wait.split("_",1)[1])
            product=db_one("SELECT name FROM products WHERE id=?",(pid,))
            if not product: raise ValueError()
            lines=[x.strip() for x in txt.splitlines() if x.strip()]
            is_mail=any(word in (product["name"] or "").lower() for word in ("mail","gmail","outlook","hotmail"))
            added=0
            for line in lines:
                # For mail products, retain only the email address, never passwords/tokens.
                if is_mail:
                    line=safe_email_from_stock(line)
                    if not line:
                        continue
                db_exec("INSERT INTO stock(product_id,item) VALUES(?,?)",(pid,line)); added+=1
            await update.message.reply_text(f"✅ {added} stock item(s) added.\nMail stock-এ শুধু Email Address রাখা হয়েছে; password/token রাখা হয়নি."); context.user_data["wait"]=None; return
        if wait.startswith("price_"):
            pid=int(wait.split("_",1)[1]); v=float(txt)
            if v<0: raise ValueError()
            db_exec("UPDATE products SET price=? WHERE id=?",(v,pid))
            await update.message.reply_text("✅ Price updated."); context.user_data["wait"]=None; return
        if wait.startswith("editprod_"):
            pid=int(wait.split("_",1)[1]); parts=[x.strip() for x in txt.split("|",2)]
            if len(parts)!=3: raise ValueError()
            name,price,desc=parts
            db_exec("UPDATE products SET name=?,price=?,description=? WHERE id=?",(name,float(price),desc,pid))
            await update.message.reply_text("✅ Product updated."); context.user_data["wait"]=None; return
        if wait.startswith("addbal_") or wait.startswith("deductbal_"):
            add=wait.startswith("addbal_")
            target=int(wait.split("_",1)[1]); amount=float(txt)
            if amount<=0: raise ValueError()
            delta=amount if add else -amount
            cur=db_exec("UPDATE users SET balance=balance+? WHERE id=? AND balance+?>=0",(delta,target,delta))
            if cur.rowcount==0: await update.message.reply_text("❌ User not found or insufficient balance."); return
            log_admin(user.id,f"{'Added' if add else 'Deducted'} ${amount} for {target}")
            await update.message.reply_text("✅ Balance updated."); context.user_data["wait"]=None
            try: await context.bot.send_message(target,f"ℹ️ Admin আপনার balance {'যোগ' if add else 'কমানো'} করেছেন: ${amount:.3f}")
            except Exception: pass
            return
        if wait=="admin_addbal_input":
            target,amount=[x.strip() for x in txt.split("|",1)]
            target=int(target); amount=float(amount)
            if amount<=0: raise ValueError()
            cur=db_exec("UPDATE users SET balance=balance+? WHERE id=?",(amount,target))
            if not cur.rowcount: await update.message.reply_text("❌ User ID পাওয়া যায়নি।"); return
            log_admin(user.id,f"Added ${amount} to {target}")
            await update.message.reply_text(f"✅ ${amount} added to {target}."); context.user_data["wait"]=None
            try: await context.bot.send_message(target,f"✅ আপনার Balance-এ ${amount:.3f} যোগ হয়েছে।")
            except Exception: pass
            return
        if wait=="broadcast":
            rows=db_all("SELECT id FROM users WHERE banned=0")
            sent=0
            for row in rows:
                try: await context.bot.send_message(row["id"],txt); sent+=1
                except Exception: pass
                await asyncio.sleep(0.03)
            log_admin(user.id,f"Broadcast sent to {sent} users")
            await update.message.reply_text(f"✅ Broadcast sent: {sent} users."); context.user_data["wait"]=None; return
        if wait.startswith("deposit_amt_"):
            method=wait[len("deposit_amt_"):]
            amount=float(txt)
            if amount<=0: raise ValueError()
            if method=="BINANCE":
                minimum=float(setting("min_binance","1"))
                if amount<minimum: await update.message.reply_text(f"❌ Minimum {minimum} USD."); return
                currency="USD"
            else:
                minimum=float(setting("min_deposit","20"))
                if amount<minimum: await update.message.reply_text(f"❌ Minimum {minimum} BDT."); return
                currency="BDT"
            context.user_data["wait"]=f"deposit_proof_{method}_{amount}_{currency}"
            await update.message.reply_text(f"✅ Amount: {amount} {currency}\n\nPayment পাঠিয়ে Screenshot দিন। Caption-এ TrxID লিখুন।\n/cancel")
            return
        if wait=="support":
            await update.message.reply_text("✅ আপনার মেসেজ Admin-কে পাঠানো হয়েছে।")
            for a in db_all("SELECT user_id FROM admins"):
                try: await context.bot.send_message(a["user_id"],f"📩 Support message\nUser: {user.id} @{user.username}\n\n{txt}")
                except Exception: pass
            context.user_data["wait"]=None; return
        if wait=="safe_mail_request":
            await update.message.reply_text("✅ আপনার support request গ্রহণ করা হয়েছে। কোনো password, refresh token বা OTP পাঠাবেন না।")
            for a in db_all("SELECT user_id FROM admins"):
                try: await context.bot.send_message(a["user_id"],f"📧 Mail support request\nUser: {user.id}\nMessage: {txt}")
                except Exception: pass
            context.user_data["wait"]=None; return
    except (ValueError,TypeError):
        await update.message.reply_text("❌ ইনপুট সঠিক নয়। আবার চেষ্টা করুন অথবা /cancel দিন।")
    except Exception:
        log.exception("text handler error")
        await update.message.reply_text("❌ কাজটি সম্পন্ন হয়নি। ইনপুট যাচাই করে আবার চেষ্টা করুন।")

async def maintenance_guard(update,context):
    if is_admin(update.effective_user.id): return False
    if setting("maintenance","0")=="1":
        if update.effective_message:
            await update.effective_message.reply_text("🔧 Bot maintenance চলছে। কিছুক্ষণ পরে চেষ্টা করুন।")
        return True
    return False

async def user_message_guard(update,context):
    if await maintenance_guard(update,context): return
    if await need_join(update,context): return
    u=get_user(update.effective_user.id,update.effective_user.first_name,update.effective_user.username)
    if u["banned"]:
        await update.effective_message.reply_text("❌ আপনি Ban হয়েছেন।")
        return
    await text_handler(update,context)

async def user_photo_guard(update,context):
    if await maintenance_guard(update,context): return
    if await need_join(update,context): return
    u=get_user(update.effective_user.id,update.effective_user.first_name,update.effective_user.username)
    if u["banned"]:
        await update.message.reply_text("❌ আপনি Ban হয়েছেন।"); return
    await photo_handler(update,context)

async def post_init(application):
    user_commands = [
        BotCommand("start","Open shop / main menu"),
        BotCommand("balance","My balance"),
        BotCommand("support","Support")
    ]
    admin_commands = user_commands + [BotCommand("admin","Admin panel")]
    await application.bot.set_my_commands(user_commands, scope=BotCommandScopeDefault())
    for row in db_all("SELECT user_id FROM admins"):
        try:
            await application.bot.set_my_commands(
                admin_commands, scope=BotCommandScopeChat(chat_id=int(row["user_id"]))
            )
        except Exception:
            log.exception("Could not set admin command scope for %s", row["user_id"])

def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is missing.")
    if not OWNER_ID:
        raise RuntimeError("ADMIN_ID environment variable is missing or invalid.")
    init_db()
    threading.Thread(target=run_web,daemon=True).start()
    application=(Application.builder().token(BOT_TOKEN).post_init(post_init).build())
    application.add_handler(CommandHandler("start",start))
    application.add_handler(CommandHandler("admin",admin_cmd))
    application.add_handler(CommandHandler("balance",balance_cmd))
    application.add_handler(CommandHandler("support",show_support))
    application.add_handler(CommandHandler("cancel",cancel_cmd))
    application.add_handler(CallbackQueryHandler(user_callback))
    application.add_handler(MessageHandler(filters.PHOTO,user_photo_guard))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND,user_message_guard))
    log.info("Bot polling started.")
    # Python 3.14 no longer creates a default event loop automatically.
    # python-telegram-bot 21.x run_polling() expects one to exist.
    try:
        asyncio.get_event_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())
    application.run_polling(drop_pending_updates=True)

async def cancel_cmd(update,context):
    context.user_data["wait"]=None
    await update.message.reply_text("Cancelled ✅",reply_markup=main_kb())

if __name__=="__main__":
    main()
