import os
import asyncio
import sqlite3
import threading
import logging
import json
import urllib.request
import urllib.error
import uuid
import html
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
# Requirements: python-telegram-bot>=22.7,<23, Flask
# Telegram button background colors require Telegram clients updated after 9 Feb 2026.
# Environment: BOT_TOKEN, ADMIN_ID, RESELLER_API_KEY, DB_PATH, PORT (optional)
# =========================================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
RESELLER_API_KEY = os.getenv("RESELLER_API_KEY", "").strip()
RESELLER_BASE_URL = "https://api.willbeearnshop.com"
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

def color_button(*args, **kwargs):
    """Give every inline button a solid Telegram background style."""
    label = str(kwargs.get("text", args[0] if args else "")).lower()
    if "style" not in kwargs or not kwargs.get("style"):
        if any(word in label for word in ("delete", "reject", "remove", "ban", "main menu", "cancel")):
            kwargs["style"] = "danger"
        elif any(word in label for word in ("buy now", "approve", "deposit", "share", "joined", "open link", "add stock")):
            kwargs["style"] = "success"
        else:
            kwargs["style"] = "primary"
    return InlineKeyboardButton(*args, **kwargs)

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
        CREATE TABLE IF NOT EXISTS reseller_products(
            product_id TEXT PRIMARY KEY, name TEXT, full_name TEXT, category TEXT,
            api_price REAL NOT NULL DEFAULT 0, sell_price REAL,
            stock INTEGER NOT NULL DEFAULT 0, manual INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1, updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """)
        # Safe migration for databases created by the previous bot version.
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(deposits)")}
        if "currency" not in cols:
            conn.execute("ALTER TABLE deposits ADD COLUMN currency TEXT DEFAULT 'BDT'")
        if "created_at" not in cols:
            conn.execute("ALTER TABLE deposits ADD COLUMN created_at TEXT")
        reseller_cols = {r["name"] for r in conn.execute("PRAGMA table_info(reseller_products)")}
        if "category" not in reseller_cols:
            conn.execute("ALTER TABLE reseller_products ADD COLUMN category TEXT")
        order_cols = {r["name"] for r in conn.execute("PRAGMA table_info(orders)")}
        if "created_at" not in order_cols:
            conn.execute("ALTER TABLE orders ADD COLUMN created_at TEXT")
        for col, definition in (
            ("source", "TEXT DEFAULT 'local'"),
            ("api_order_id", "TEXT"),
            ("client_ref", "TEXT"),
            ("status", "TEXT DEFAULT 'delivered'")
        ):
            if col not in order_cols:
                conn.execute(f"ALTER TABLE orders ADD COLUMN {col} {definition}")

        # One-time conversion: the previous bot stored wallet/product/order amounts in USD.
        # Convert those existing values to BDT using the saved exchange rate, without
        # changing deposit records (which already retain their original currency).
        migrated = conn.execute("SELECT v FROM settings WHERE k='bdt_migration_v1'").fetchone()
        if not migrated:
            rate_row = conn.execute("SELECT v FROM settings WHERE k='rate'").fetchone()
            try:
                old_rate = max(0.01, float(rate_row["v"])) if rate_row else 132.0
            except (TypeError, ValueError):
                old_rate = 132.0
            conn.execute("UPDATE users SET balance=ROUND(balance * ?, 2), spent=ROUND(spent * ?, 2)",
                         (old_rate, old_rate))
            conn.execute("UPDATE products SET price=ROUND(price * ?, 2)", (old_rate,))
            conn.execute("UPDATE orders SET price=ROUND(price * ?, 2)", (old_rate,))
            conn.execute("INSERT OR REPLACE INTO settings(k,v) VALUES('bdt_migration_v1','1')")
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
            db_exec("INSERT INTO products(name,price,description,parent) VALUES(?,?,?,0)",(n,round(p*rate(),2),d))
        gmail = db_one("SELECT id FROM products WHERE name='Gmail OTP'")
        if gmail:
            for n,p,d in [
                ("Facebook Gmail",.50,"📧 Facebook Gmail OTP"),
                ("Instagram Gmail",.50,"📧 Instagram Gmail OTP"),
                ("X (Twitter) Gmail",.50,"📧 X Twitter Gmail OTP"),
                ("TikTok Gmail",.50,"📧 TikTok Gmail OTP")
            ]:
                db_exec("INSERT INTO products(name,price,description,parent) VALUES(?,?,?,?)",(n,round(p*rate(),2),d,gmail["id"]))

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
    return f"{float(v):.2f}"


def api_request(method, path, payload=None):
    """Call Will Be Earn Shop API. Never log or return the API key."""
    if not RESELLER_API_KEY:
        raise RuntimeError("RESELLER_API_KEY is not configured in the host environment.")
    url = RESELLER_BASE_URL + path
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {
        "X-API-Key": RESELLER_API_KEY,
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "DigitalStoreShop/1.0"
    }
    req = urllib.request.Request(url, data=body, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            raw = response.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            data = json.loads(raw)
        except Exception:
            data = {"message": raw[:300]}
        data.setdefault("ok", False)
        data.setdefault("http_status", exc.code)
        return data
    except urllib.error.URLError as exc:
        raise RuntimeError(f"API connection failed: {exc.reason}") from exc


def reseller_price(row):
    """Use admin retail price, otherwise supplier BDT price plus 10%."""
    value = row["sell_price"]
    supplier_price = float(row["api_price"] or 0)
    return round(float(value) if value is not None else supplier_price * 1.10, 2)


async def sync_reseller_products():
    data = await asyncio.to_thread(api_request, "GET", "/api/products")
    if not data.get("ok"):
        raise RuntimeError(data.get("message") or data.get("error") or "API product list failed.")
    products = data.get("products") or []
    with db_lock:
        for item in products:
            pid = str(item.get("id", "")).strip()
            if not pid:
                continue
            name = str(item.get("name") or item.get("full_name") or pid)[:150]
            full_name = str(item.get("full_name") or name)[:250]
            category = str(item.get("category") or "")[:100]
            price = round(float(item.get("price") or 0), 2)
            stock = max(0, int(item.get("stock") or 0))
            manual = 1 if item.get("manual") else 0
            conn.execute("""
                INSERT INTO reseller_products(product_id,name,full_name,category,api_price,sell_price,stock,manual)
                VALUES(?,?,?,?,?,NULL,?,?)
                ON CONFLICT(product_id) DO UPDATE SET
                    name=excluded.name, full_name=excluded.full_name, category=excluded.category,
                    api_price=excluded.api_price, stock=excluded.stock,
                    manual=excluded.manual, updated_at=CURRENT_TIMESTAMP
            """, (pid, name, full_name, category, price, stock, manual))
        conn.commit()
    return len(products)


async def show_reseller_products(q):
    rows = db_all("""
        SELECT * FROM reseller_products
        WHERE active=1 AND (stock>0 OR manual=1)
        ORDER BY name, product_id
    """)
    if not rows:
        await q.edit_message_text(
            "📦 API Product এখনো নেই অথবা স্টক শেষ। Admin Panel থেকে API Sync করুন।",
            reply_markup=back_kb("buy")
        )
        return
    kb = []
    for r in rows:
        price = reseller_price(r)
        stock_text = "Manual" if r["manual"] else str(r["stock"])
        title = (r["full_name"] or r["name"])[:32]
        kb.append([color_button(
            f"{title} · ৳{price:.2f} · Stock {stock_text}",
            callback_data=f"api_cat_{r['product_id']}"
        )])
    kb.append([color_button("🔙 Back", callback_data="buy")])
    await q.edit_message_text("🌐 RESELLER API PRODUCTS\n\nপণ্য নির্বাচন করুন:", reply_markup=InlineKeyboardMarkup(kb))


def safe_email_from_stock(raw):
    """Return only the email address; never expose password/token fields."""
    import re
    first = (raw or "").strip().split("|", 1)[0].strip()
    if len(first) <= 254 and re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", first):
        return first
    return ""

def main_kb():
    # Telegram Bot API 9.4+ / python-telegram-bot 22.7+: full solid button backgrounds.
    # Keep is_persistent=False so Telegram can collapse the reply keyboard and show
    # its own keyboard-toggle (four-square) icon beside the attachment control.
    return ReplyKeyboardMarkup([
        [KeyboardButton("🛒 BUY PRODUCTS", style="primary")],
        [KeyboardButton("👤 PROFILE", style="success"),
         KeyboardButton(setting("token_code_label", "🔗 TOKEN CODE"), style="primary")],
        [KeyboardButton("💲 DEPOSIT", style="success"),
         KeyboardButton("🌟 BALANCE", style="primary")],
        [KeyboardButton("🛍️ ORDERS", style="success"),
         KeyboardButton("🔗 REFERRAL", style="primary")],
        [KeyboardButton("✈️ SUPPORT", style="primary")]
    ], resize_keyboard=True, one_time_keyboard=False, is_persistent=False)

def back_kb(data="back"):
    return InlineKeyboardMarkup([[color_button("🔙 Back",callback_data=data)]])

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
        [color_button("📢 Join Channel",url=channel_link())],
        [color_button("✅ Joined - Check Again",callback_data="check_join")]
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
            f"🌟 Balance: ৳{u['balance']:.2f}\n"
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
        f"🌟 Your Balance\n──────────────────\n💰 Available: ৳{u['balance']:.2f}\n"
        f"💸 Spent: ৳{u['spent']:.2f}",
        reply_markup=InlineKeyboardMarkup([[color_button("💲 DEPOSIT",callback_data="deposit")]])
    )

async def show_support(update, context):
    username=support().lstrip("@")
    rows=[]
    if username:
        rows.append([color_button("✈️ CONTACT SUPPORT",url=f"https://t.me/{username}")])
    rows += [[color_button("✍️ Write Message Here",callback_data="write_support")],
             [color_button("❌ Back",callback_data="back")]]
    text=f"✈️ SUPPORT\n──────────────────\nযেকোনো সমস্যায় message করুন।\n\n👨‍💼 Support: {support()}"
    if update.callback_query:
        await update.callback_query.edit_message_text(text,reply_markup=InlineKeyboardMarkup(rows))
    else:
        await update.message.reply_text(text,reply_markup=InlineKeyboardMarkup(rows))

async def show_profile(update, context):
    uid = update.effective_user.id
    u = get_user(uid)
    refs = db_one("SELECT COUNT(*) c FROM users WHERE ref_by=?", (uid,))["c"]
    balance_bdt = float(u["balance"] or 0)
    balance_usd = balance_bdt / max(rate(), 0.01)
    name = html.escape((u["name"] or update.effective_user.full_name or "User").strip())
    username = html.escape(f"@{u['username']}") if u["username"] else "Not set"
    text = (
        "👤 <b>MY PROFILE</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"👑 <b>Name:</b> {name}\n"
        f"⚙️ <b>User ID:</b> <code>{uid}</code>\n"
        f"🌐 <b>Username:</b> {username}\n\n"
        "💵 <b>Balance</b>\n"
        f"   🇧🇩 BDT: <b>৳{balance_bdt:,.2f}</b>\n"
        f"   🇺🇸 USD: <b>${balance_usd:,.2f}</b>\n\n"
        f"🗂️ <b>Total Referral:</b> {refs}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"💱 USD হিসাব: 1 USD = ৳{rate():.2f}"
    )
    if update.callback_query:
        await update.callback_query.edit_message_text(text, parse_mode="HTML", reply_markup=back_kb("back"))
    else:
        await update.message.reply_text(text, parse_mode="HTML", reply_markup=main_kb())

def api_product_text(row):
    return " ".join(str(row[k] or "") for k in ("category", "name", "full_name")).lower()


def api_mail_group(row):
    """Split API mail stock into customer-friendly product families."""
    hay = api_product_text(row)
    if "recover" in hay:
        return "recovery"
    if "trust" in hay or "trusted" in hay:
        return "trust"
    if "gmail" in hay and ("otp" in hay or "code" in hay):
        return "gmail_otp"
    if "outlook" in hay or "hotmail" in hay:
        return "outlook"
    if "domain" in hay:
        return "domain_mail"
    return "other_mail"


API_MAIL_GROUPS = {
    "recovery": "📧 Recovery Mail",
    "trust": "📧 Trust Mail",
    "gmail_otp": "📧 Gmail OTP",
    "outlook": "📧 Outlook / Hotmail",
    "domain_mail": "📧 Domain Mail",
    "other_mail": "📧 Other Mail",
}

# Brand names are detected from synced supplier product titles. New brands are
# discovered automatically from product names during API sync/display.
VPN_BRANDS = [
    "Nord VPN", "HMA VPN", "Surfshark VPN", "Turbo VPN", "IPVanish",
    "Bitdefender VPN", "PIA VPN", "Hotspot Shield", "Express VPN",
    "Panda VPN", "CyberGhost VPN", "Proton VPN",
]
PROXY_BRANDS = [
    "9 Proxy", "Rapid Proxy", "711 Proxy", "Best Proxy", "Cli Proxy",
    "Mesh Proxy", "ABC Proxy", "DataImpulse",
]
BRAND_ICONS = {
    "nord vpn":"🔵", "hma vpn":"🟣", "surfshark vpn":"🦈", "turbo vpn":"⚡",
    "ipvanish":"🟢", "bitdefender vpn":"🛡️", "pia vpn":"🔐",
    "hotspot shield":"🔥", "express vpn":"🚀", "panda vpn":"🐼",
    "cyberghost vpn":"👻", "proton vpn":"🟣", "9 proxy":"🔵",
    "rapid proxy":"🟠", "711 proxy":"🔵", "best proxy":"🅱️",
    "cli proxy":"🔵", "mesh proxy":"🟢", "abc proxy":"🟣",
    "dataimpulse":"🟣",
}

def api_brand_name(row, kind):
    """Extract a customer-facing VPN/Proxy brand from supplier product text."""
    import re
    raw = " ".join(str(row[k] or "") for k in ("full_name", "name", "category")).strip()
    low = re.sub(r"[^a-z0-9]+", " ", raw.lower()).strip()
    compact = re.sub(r"[^a-z0-9]+", "", raw.lower())
    known = VPN_BRANDS if kind == "vpn" else PROXY_BRANDS
    aliases = {"ipvanish": ("ipvanish", "ip vanish"), "nord vpn": ("nordvpn", "nord vpn"),
               "surfshark vpn": ("surfshark", "surfshark vpn"), "express vpn": ("expressvpn", "express vpn"),
               "cyberghost vpn": ("cyberghost", "cyberghost vpn"), "proton vpn": ("protonvpn", "proton vpn"),
               "bitdefender vpn": ("bitdefender", "bitdefender vpn"), "hotspot shield": ("hotspotshield", "hotspot shield")}
    for brand in sorted(known, key=len, reverse=True):
        key = re.sub(r"[^a-z0-9]+", "", brand.lower())
        alias_keys = [re.sub(r"[^a-z0-9]+", "", x) for x in aliases.get(brand.lower(), (brand,))]
        if key in compact or any(alias in compact for alias in alias_keys) or re.sub(r"[^a-z0-9]+", " ", brand.lower()).strip() in low:
            return brand
    # Fallback for a newly-added brand: take the leading brand words before
    # package size/duration markers, then append the product family if needed.
    source = str(row["name"] or row["full_name"] or "").strip()
    source = re.sub(r"[|,:;()\[\]]", " ", source)
    stop = re.compile(r"\b(?:\d+\s*(?:gb|mb|tb|days?|day|months?|month|years?|year|hrs?|hours?|weeks?|week|weeks?|devices?|connections?)|\d+\s*[x×])\b", re.I)
    source = stop.split(source, maxsplit=1)[0].strip(" -_./")
    words = source.split()
    if len(words) > 3:
        words = words[:3]
    brand = " ".join(words).strip()
    if not brand:
        brand = "Other VPN" if kind == "vpn" else "Other Proxy"
    if kind == "vpn" and "vpn" not in brand.lower():
        brand += " VPN"
    if kind == "proxy" and "proxy" not in brand.lower():
        brand += " Proxy"
    return brand[:40]

def api_brand_slug(name):
    import re
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return slug[:40] or "other"

def api_brand_rows(kind):
    rows = api_rows_for_category("VPN" if kind == "vpn" else "Proxy")
    grouped = {}
    for row in rows:
        brand = api_brand_name(row, kind)
        grouped.setdefault(brand, []).append(row)
    return grouped

async def show_api_brands(q, kind):
    groups = api_brand_rows(kind)
    if not groups:
        await q.edit_message_text(
            f"এখনো কোনো {('VPN' if kind == 'vpn' else 'Proxy')} API পণ্য পাওয়া যায়নি। Admin Panel থেকে Sync API Products করুন।",
            reply_markup=back_kb("buy")
        )
        return
    brands = list(groups.items())
    kb = []
    for i in range(0, len(brands), 2):
        row_buttons = []
        for brand, products in brands[i:i+2]:
            icon = BRAND_ICONS.get(brand.lower(), "🌐" if kind == "proxy" else "🛡️")
            row_buttons.append(color_button(
                f"{icon} {brand} ({len(products)})",
                callback_data=f"api_brand_{kind}_{api_brand_slug(brand)}",
                style="primary"
            ))
        kb.append(row_buttons)
    kb.append([color_button("◀️ BACK", callback_data="buy", style="primary"),
               color_button("🛒 BUY PRODUCTS", callback_data="buy", style="success")])
    kb.append([color_button("❌ Menu", callback_data="back", style="danger")])
    title = "🌐 VPN select korun" if kind == "vpn" else "🌐 Select Proxy Brand:"
    await q.edit_message_text(f"{title}\n\nব্র্যান্ড নির্বাচন করুন:", reply_markup=InlineKeyboardMarkup(kb))

async def show_api_brand_products(q, kind, slug):
    groups = api_brand_rows(kind)
    selected = next(((brand, products) for brand, products in groups.items()
                     if api_brand_slug(brand) == slug), None)
    if not selected:
        await q.edit_message_text("এই ব্র্যান্ডের পণ্য এখন পাওয়া যাচ্ছে না।", reply_markup=back_kb("buy"))
        return
    brand, products = selected
    kb = []
    for product in products:
        price = reseller_price(product)
        stock = "Manual" if product["manual"] else str(product["stock"])
        title = (product["full_name"] or product["name"] or brand)[:42]
        kb.append([color_button(
            f"📦 {title} · ৳{price:.2f} · Stock {stock}",
            callback_data=f"api_cat_{product['product_id']}",
            style="primary"
        )])
    kb.append([color_button("◀️ BACK", callback_data=f"api_kind_{kind}", style="primary"),
               color_button("🛒 BUY PRODUCTS", callback_data="buy", style="success")])
    await q.edit_message_text(f"{BRAND_ICONS.get(brand.lower(), '🌐')} <b>{html.escape(brand)}</b>\n\nমেয়াদ / MB অনুযায়ী প্যাকেজ বেছে নিন:", parse_mode="HTML", reply_markup=InlineKeyboardMarkup(kb))


def api_rows_for_category(category_name):
    """Match supplier products to the existing customer-facing category buttons."""
    name = (category_name or "").lower()
    rows = db_all("SELECT * FROM reseller_products WHERE active=1 AND (stock>0 OR manual=1) ORDER BY full_name")
    matched = []
    for row in rows:
        hay = api_product_text(row)
        if any(x in name for x in ("mail", "gmail", "outlook", "hotmail", "email")):
            ok = any(x in hay for x in ("mail", "gmail", "outlook", "hotmail", "email"))
        elif "vpn" in name:
            ok = "vpn" in hay
        elif "proxy" in name:
            ok = "proxy" in hay
        else:
            ok = any(x in hay for x in name.split() if len(x) > 3)
        if ok:
            matched.append(row)
    return matched


async def show_api_mail_group(q, group):
    rows = [r for r in api_rows_for_category("MAIL") if api_mail_group(r) == group]
    if not rows:
        await q.edit_message_text("এই ধরনের মেইল এখন স্টকে নেই।", reply_markup=back_kb("buy"))
        return
    kb = []
    for r in rows:
        price = reseller_price(r)
        stock_text = "Manual" if r["manual"] else str(r["stock"])
        title = (r["full_name"] or r["name"])[:30]
        kb.append([color_button(f"{title} — ৳{price:.2f} · {stock_text}", callback_data=f"api_cat_{r['product_id']}", style="primary")])
    kb.append([color_button("🔙 Back to MAIL", callback_data="buy")])
    await q.edit_message_text(f"{API_MAIL_GROUPS.get(group, '📧 Mail')}\n\nপ্রোডাক্ট নির্বাচন করুন:", reply_markup=InlineKeyboardMarkup(kb))

async def show_buy(update,context,parent=0):
    uid=update.effective_user.id
    u=get_user(uid)
    rows=db_all("SELECT * FROM products WHERE parent=? AND active=1 ORDER BY id",(parent,))
    icons={"VPN":"🛡️","Proxy":"🌐","Trusted Mail":"📧","Other Domain Mail":"📧","Recovery Added Mail":"📧","Gmail OTP":"📧","Outlook / Hotmail":"📧","Outlook Domain":"🌐","Facebook ID":"📘","Number":"☎️"}
    kb=[]
    for i in range(0,len(rows),2):
        kb.append([color_button(
            f"{icons.get(r['name'],'📦')} {r['name']}",
            callback_data=f"cat_{r['id']}",
            style=("success" if "facebook" in r['name'].lower() else "primary")
        ) for r in rows[i:i+2]])
    # No separate API menu: supplier products are shown inside their matching category.
    kb.append([color_button("❌ Main Menu",callback_data="back",style="danger")])
    title="🛍️ Buy Products" if parent==0 else f"📦 {db_one('SELECT name FROM products WHERE id=?',(parent,))['name']}"
    text=f"{title}\n──────────────────\n🌟 Your balance: ৳{u['balance']:.2f}\n👆 Select a category:"
    if update.callback_query: await update.callback_query.edit_message_text(text,reply_markup=InlineKeyboardMarkup(kb))
    else: await update.message.reply_text(text,reply_markup=InlineKeyboardMarkup(kb))

async def show_deposit(update,context):
    min_dep=setting("min_deposit","20")
    kb=InlineKeyboardMarkup([
        [color_button("🌸 bKash",callback_data="dep_bkash"),color_button("🟠 Nagad",callback_data="dep_nagad")],
        [color_button("🟣 Rocket",callback_data="dep_rocket"),color_button("🟡 Binance",callback_data="dep_binance")],
        [color_button("🔙 Back",callback_data="back")]
    ])
    text=f"💰 DEPOSIT — Add Balance\n──────────────────\n📱 Mobile Banking → BDT (৳)\n💳 Binance → USD (ব্যালেন্সে BDT যোগ হবে)\n\n⏰ Minimum: {min_dep} ৳ / {setting('min_binance','1')} $\n💱 Binance Rate: {rate():.2f} ৳ = 1 $\n\nPayment method select করুন:"
    if update.callback_query: await update.callback_query.edit_message_text(text,reply_markup=kb)
    else: await update.message.reply_text(text,reply_markup=kb)

# ---------------------- Admin UI ----------------------
def admin_menu():
    return InlineKeyboardMarkup([
        [color_button("📦 Products",callback_data="adm_products"),color_button("📥 Add Stock",callback_data="adm_addstock")],
        [color_button("👥 Users",callback_data="adm_users"),color_button("💰 Deposits",callback_data="adm_deps")],
        [color_button("💸 Add Balance",callback_data="adm_addbal"),color_button("📢 Broadcast",callback_data="adm_broadcast")],
        [color_button("💳 Payment Settings",callback_data="adm_payments"),color_button("📢 Channel Settings",callback_data="adm_channel")],
        [color_button("⚙️ General Settings",callback_data="adm_settings"),color_button("🛡️ Admins",callback_data="adm_admins")],
        [color_button("🧾 Orders",callback_data="adm_orders"),color_button("📊 Stats",callback_data="adm_stats")],
        [color_button("🔧 Maintenance",callback_data="adm_maintenance"),color_button("📜 Admin Logs",callback_data="adm_logs")],
        [color_button("🔗 Menu & Button Links",callback_data="adm_menu_links")],
        [color_button("🌐 Reseller API Products",callback_data="adm_api")]
    ])

async def admin_cmd(update,context):
    if not is_admin(update.effective_user.id):
        await update.message.reply_text("❌ Admin Only!")
        return
    users=db_one("SELECT COUNT(*) c FROM users")["c"]
    pending=db_one("SELECT COUNT(*) c FROM deposits WHERE status='pending'")["c"]
    await update.message.reply_text(
        f"🛡️ ADMIN PANEL — DIGITAL STORE SHOP\n──────────────────\n👥 Users: {users}\n⏳ Pending Deposits: {pending}\n💰 Currency: BDT (৳)\n📢 Channel: {channel_name() or 'Disabled'}\n\nনিচ থেকে বেছে নিন:",
        reply_markup=admin_menu()
    )

async def admin_callback(q,context):
    d=q.data
    uid=q.from_user.id
    if not is_admin(uid):
        return

    if d == "adm_api":
        count = db_one("SELECT COUNT(*) c FROM reseller_products")["c"]
        await q.edit_message_text(
            f"🌐 RESELLER API CONTROL\n\nImported products: {count}\n"
            f"API Key: {'Configured' if RESELLER_API_KEY else 'Not configured'}\n\n"
            "Sync করলে supplier price ও stock আপডেট হবে; তোমার নির্ধারিত selling price অপরিবর্তিত থাকবে।",
            reply_markup=InlineKeyboardMarkup([
                [color_button("🔄 Sync API Products", callback_data="adm_api_sync")],
                [color_button("📦 Manage API Prices", callback_data="adm_api_list")],
                [color_button("💳 Supplier Balance", callback_data="adm_api_balance")],
                [color_button("🔙 Admin", callback_data="adm_back")]
            ])
        )
    elif d == "adm_api_sync":
        await q.edit_message_text("⏳ API product sync হচ্ছে...")
        try:
            count = await sync_reseller_products()
            log_admin(uid, f"Synced {count} reseller products")
            await q.edit_message_text(
                f"✅ API Sync complete.\nProducts received: {count}",
                reply_markup=back_kb("adm_api")
            )
        except Exception as exc:
            log.exception("Reseller product sync failed")
            await q.edit_message_text(
                f"❌ Sync failed: {str(exc)[:250]}",
                reply_markup=back_kb("adm_api")
            )
    elif d == "adm_api_list":
        rows = db_all("SELECT * FROM reseller_products ORDER BY name,product_id LIMIT 45")
        kb = []
        for r in rows:
            price = reseller_price(r)
            kb.append([color_button(
                f"{(r['full_name'] or r['name'])[:24]} | API ৳{r['api_price']:.2f} → ৳{price:.2f}",
                callback_data=f"adm_api_prod_{r['product_id']}"
            )])
        kb.append([color_button("🔙 API Control", callback_data="adm_api")])
        await q.edit_message_text(
            "📦 API Product Pricing\nপ্রোডাক্ট বেছে বিক্রির দাম নির্ধারণ করুন:",
            reply_markup=InlineKeyboardMarkup(kb)
        )
    elif d.startswith("adm_api_prod_"):
        pid = d[len("adm_api_prod_"):]
        r = db_one("SELECT * FROM reseller_products WHERE product_id=?", (pid,))
        if not r:
            await q.edit_message_text("Product not found.", reply_markup=back_kb("adm_api_list")); return
        retail = reseller_price(r)
        await q.edit_message_text(
            f"📦 {r['full_name']}\nProduct ID: {pid}\n"
            f"Supplier API দাম: ৳{r['api_price']:.2f}\n"
            f"তোমার বিক্রির দাম: ৳{retail:.2f}\n"
            f"Stock: {'Manual' if r['manual'] else r['stock']}\n"
            f"Status: {'ON' if r['active'] else 'OFF'}",
            reply_markup=InlineKeyboardMarkup([
                [color_button("✏️ Set Selling Price", callback_data=f"adm_api_price_{pid}")],
                [color_button("♻️ Reset to API +10%", callback_data=f"adm_api_reset_{pid}")],
                [color_button("🙈 Hide" if r["active"] else "👁 Show", callback_data=f"adm_api_toggle_{pid}")],
                [color_button("🔙 Product List", callback_data="adm_api_list")]
            ])
        )
    elif d.startswith("adm_api_price_"):
        pid = d[len("adm_api_price_"):]
        context.user_data["wait"] = "api_price_" + pid
        await q.edit_message_text("নতুন বিক্রির দাম BDT-তে লিখুন। উদাহরণ: 0.70\n/cancel")
    elif d.startswith("adm_api_reset_"):
        pid = d[len("adm_api_reset_"):]
        db_exec("UPDATE reseller_products SET sell_price=NULL WHERE product_id=?", (pid,))
        await q.edit_message_text("✅ Selling price আবার API দামের উপর ১০% যোগ করে সেট হয়েছে।", reply_markup=back_kb("adm_api_list"))
    elif d.startswith("adm_api_toggle_"):
        pid = d[len("adm_api_toggle_"):]
        db_exec("UPDATE reseller_products SET active=1-active WHERE product_id=?", (pid,))
        await q.edit_message_text("✅ API product visibility updated.", reply_markup=back_kb("adm_api_list"))
    elif d == "adm_api_balance":
        try:
            data = await asyncio.to_thread(api_request, "GET", "/api/balance")
            if not data.get("ok"):
                raise RuntimeError(data.get("message") or data.get("error") or "Balance request failed")
            await q.edit_message_text(
                f"💳 Supplier Balance\n{data.get('name','Reseller')}\n"
                f"Balance: ৳{float(data.get('balance') or 0):.2f}\n"
                f"Currency: {data.get('currency','BDT')}",
                reply_markup=back_kb("adm_api")
            )
        except Exception as exc:
            await q.edit_message_text(f"❌ {str(exc)[:250]}", reply_markup=back_kb("adm_api"))

    if d=="adm_back":
        await q.edit_message_text("🛡️ ADMIN PANEL\nনিচ থেকে বেছে নিন:",reply_markup=admin_menu())

    elif d=="adm_products":
        rows=db_all("SELECT * FROM products WHERE parent=0 ORDER BY id")
        kb=[]
        for r in rows:
            stock=db_one("SELECT COUNT(*) c FROM stock WHERE product_id=? AND sold=0",(r["id"],))["c"]
            kb.append([color_button(f"{'🟢' if r['active'] else '⚫'} {r['name']} | ৳{r['price']:.2f} | Stock {stock}",callback_data=f"adm_prod_{r['id']}")])
        kb += [[color_button("➕ Add Product",callback_data="adm_addprod")],[color_button("🔙 Admin",callback_data="adm_back")]]
        await q.edit_message_text("📦 Products — একটি প্রোডাক্ট বেছে নিন:",reply_markup=InlineKeyboardMarkup(kb))

    elif d.startswith("adm_prod_"):
        pid=int(d.rsplit("_",1)[1]); r=db_one("SELECT * FROM products WHERE id=?",(pid,))
        if not r: await q.edit_message_text("Product not found."); return
        subs=db_all("SELECT * FROM products WHERE parent=?",(pid,))
        stock=db_one("SELECT COUNT(*) c FROM stock WHERE product_id=? AND sold=0",(pid,))["c"]
        kb=[
            [color_button("✏️ Change Price",callback_data=f"adm_price_{pid}"),color_button("📝 Edit Name/Desc",callback_data=f"adm_editprod_{pid}")],
            [color_button("📥 Add Stock",callback_data=f"adm_stock_{pid}"),color_button("🗑 Delete Stock",callback_data=f"adm_delstock_{pid}")],
            [color_button("🙈 Hide" if r["active"] else "👁 Show",callback_data=f"adm_toggle_{pid}"),color_button("🗑 Delete Product",callback_data=f"adm_delprod_{pid}")],
            [color_button("➕ Add Sub-product",callback_data=f"adm_addsub_{pid}")]
        ]
        for s in subs: kb.append([color_button(f"↳ {s['name']} (৳{s['price']:.2f})",callback_data=f"adm_prod_{s['id']}")])
        kb.append([color_button("🔙 Products",callback_data="adm_products")])
        await q.edit_message_text(f"📦 {r['name']}\nPrice: ৳{r['price']:.2f}\nDescription: {r['description']}\nStock: {stock}\nVisible: {'Yes' if r['active'] else 'No'}",reply_markup=InlineKeyboardMarkup(kb))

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
        kb=[[color_button(r["name"],callback_data=f"adm_stock_{r['id']}")] for r in rows]
        kb.append([color_button("🔙 Admin",callback_data="adm_back")])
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
        kb=[[color_button(f"{r['name'] or r['id']} | ৳{r['balance']:.2f} | {'🚫' if r['banned'] else '✅'}",callback_data=f"adm_user_{r['id']}")] for r in rows]
        kb.append([color_button("🔙 Admin",callback_data="adm_back")])
        await q.edit_message_text("👥 সর্বশেষ ২০ জন User:",reply_markup=InlineKeyboardMarkup(kb))

    elif d.startswith("adm_user_"):
        target=int(d.rsplit("_",1)[1]); r=db_one("SELECT * FROM users WHERE id=?",(target,))
        if not r: await q.edit_message_text("User not found."); return
        kb=[
            [color_button("➕ Add Balance",callback_data=f"adm_baladd_{target}"),color_button("➖ Deduct",callback_data=f"adm_baldel_{target}")],
            [color_button("🚫 Ban" if not r["banned"] else "✅ Unban",callback_data=f"adm_ban_{target}")],
            [color_button("🔙 Users",callback_data="adm_users")]
        ]
        await q.edit_message_text(f"👤 {r['name']}\nID: {target}\nUsername: @{r['username'] or '-'}\nBalance: ৳{r['balance']:.2f}\nSpent: ৳{r['spent']:.2f}\nBanned: {r['banned']}",reply_markup=InlineKeyboardMarkup(kb))

    elif d.startswith("adm_baladd_") or d.startswith("adm_baldel_"):
        action,target=d.split("_")[1],d.rsplit("_",1)[1]
        context.user_data["wait"]=("addbal_" if action=="baladd" else "deductbal_")+target
        await q.edit_message_text("Amount লিখুন (BDT)। উদাহরণ: 50.75\n/cancel")

    elif d.startswith("adm_ban_"):
        target=int(d.rsplit("_",1)[1])
        db_exec("UPDATE users SET banned=1-banned WHERE id=?",(target,))
        log_admin(uid,f"Toggled ban for {target}")
        await q.edit_message_text("✅ User ban status updated.",reply_markup=back_kb("adm_users"))

    elif d=="adm_deps":
        rows=db_all("SELECT * FROM deposits WHERE status='pending' ORDER BY id DESC LIMIT 30")
        kb=[[color_button(f"#{r['id']} {r['method']} {r['amount']} {r['currency']} | {r['user_id']}",callback_data=f"adm_dep_{r['id']}")] for r in rows]
        kb.append([color_button("🔙 Admin",callback_data="adm_back")])
        await q.edit_message_text("💰 Pending Deposits:" if rows else "✅ কোনো Pending Deposit নেই।",reply_markup=InlineKeyboardMarkup(kb))

    elif d.startswith("adm_dep_"):
        did=int(d.rsplit("_",1)[1]); r=db_one("SELECT * FROM deposits WHERE id=?",(did,))
        if not r: await q.edit_message_text("Deposit not found."); return
        kb=[[color_button("✅ Approve",callback_data=f"adm_approve_{did}"),color_button("❌ Reject",callback_data=f"adm_reject_{did}")],[color_button("🔙 Deposits",callback_data="adm_deps")]]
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
        bdt=round(float(r["amount"]) * rate() if r["currency"]=="USD" else float(r["amount"]), 2)
        with db_lock:
            conn.execute("UPDATE deposits SET status='approved' WHERE id=? AND status='pending'",(did,))
            changed=conn.execute("SELECT changes()").fetchone()[0]
            if changed:
                conn.execute("UPDATE users SET balance=balance+? WHERE id=?",(bdt,r["user_id"]))
                conn.commit()
        if not changed:
            await q.edit_message_text("⚠️ Deposit already processed."); return
        ref=db_one("SELECT ref_by FROM users WHERE id=?",(r["user_id"],))
        if ref and ref["ref_by"]:
            approved=db_one("SELECT COUNT(*) c FROM deposits WHERE user_id=? AND status='approved'",(r["user_id"],))["c"]
            if approved==1:
                bonus=round(bdt*ref_pct()/100, 2)
                db_exec("UPDATE users SET balance=balance+? WHERE id=?",(bonus,ref["ref_by"]))
                try: await context.bot.send_message(ref["ref_by"],f"🎁 Referral Bonus: ৳{bonus:.2f}")
                except Exception: pass
        log_admin(uid,f"Approved deposit {did}")
        await q.edit_message_text(f"✅ Deposit #{did} approved. ৳{bdt:.2f} credited.")
        try: await context.bot.send_message(r["user_id"],f"✅ Deposit Approved!\nAdded balance: ৳{bdt:.2f}")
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
        await q.edit_message_text("UserID|Amount (BDT)\nExample: 123456789|50.75\n/cancel")

    elif d=="adm_broadcast":
        context.user_data["wait"]="broadcast"
        await q.edit_message_text("Broadcast text পাঠান।\n/cancel")

    elif d=="adm_payments":
        await q.edit_message_text(
            f"💳 Payment Settings\n\nbKash: {payment('bkash') or '-'}\nNagad: {payment('nagad') or '-'}\nRocket: {payment('rocket') or '-'}\nBinance: {payment('binance') or '-'}\nMin Deposit: {setting('min_deposit','20')} ৳ / Binance minimum {setting('min_binance','1')} $\nBinance conversion: {rate()} ৳ = 1 $",
            reply_markup=InlineKeyboardMarkup([
                [color_button("bKash",callback_data="adm_pay_bkash"),color_button("Nagad",callback_data="adm_pay_nagad")],
                [color_button("Rocket",callback_data="adm_pay_rocket"),color_button("Binance",callback_data="adm_pay_binance")],
                [color_button("Min BDT",callback_data="adm_min_bdt"),color_button("Min Binance USD",callback_data="adm_min_usd")],
                [color_button("🔙 Admin",callback_data="adm_back")]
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
                [color_button("✏️ Username",callback_data="adm_ch_username"),color_button("🔗 Link",callback_data="adm_ch_link")],
                [color_button("🔛 Toggle Force Join",callback_data="adm_ch_toggle")],
                [color_button("🗑 Delete Channel",callback_data="adm_ch_delete")],
                [color_button("🔙 Admin",callback_data="adm_back")]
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
                [color_button("✏️ Change Button Name",callback_data="adm_token_label")],
                [color_button("🌐 Set / Change URL",callback_data="adm_token_url")],
                [color_button("🗑 Clear URL",callback_data="adm_token_clear")],
                [color_button("🔙 Admin",callback_data="adm_back")]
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
            f"⚙️ General Settings\nCurrency: BDT (৳)\nUSD conversion rate (Binance only): {rate()} ৳ = 1 $\nSupport: {support()}\nReferral: {ref_pct()}%\nWelcome: {setting('welcome','Default')}",
            reply_markup=InlineKeyboardMarkup([
                [color_button("💱 Rate",callback_data="adm_set_rate"),color_button("📞 Support",callback_data="adm_set_support")],
                [color_button("🎁 Referral %",callback_data="adm_set_ref"),color_button("👋 Welcome",callback_data="adm_set_welcome")],
                [color_button("🔙 Admin",callback_data="adm_back")]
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
        kb=[[color_button(f"👤 {r['user_id']}  ❌ Remove",callback_data=f"adm_adminremove_{r['user_id']}")] for r in rows if r["user_id"]!=OWNER_ID]
        kb += [[color_button("➕ Add Admin",callback_data="adm_adminadd")],[color_button("🔙 Admin",callback_data="adm_back")]]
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
        await q.edit_message_text(f"📊 Statistics\n\n👥 Total Users: {users}\n💰 Total Balance: ৳{bal:.2f}\n🛍️ Total Orders: {orders}\n💸 Approved Deposits: {deps:.2f}\n⏳ Pending Deposits: {pending}",reply_markup=back_kb("adm_back"))

    elif d=="adm_orders":
        rows=db_all("SELECT * FROM orders ORDER BY id DESC LIMIT 15")
        text="🧾 Recent Orders\n\n"+"\n".join([f"#{r['id']} User:{r['user_id']} | {r['product']} | ৳{r['price']:.2f}" for r in rows])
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
                [color_button("📢 Join Channel",url=channel_link())],
                [color_button("✅ Check Again",callback_data="check_join")]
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

    elif d == "api_products":
        if not RESELLER_API_KEY:
            await q.edit_message_text("⚠️ API সংযুক্ত করা হয়নি। Admin-কে জানান।", reply_markup=back_kb("buy"))
            return
        try:
            if not db_one("SELECT product_id FROM reseller_products LIMIT 1"):
                await sync_reseller_products()
            await show_reseller_products(q)
        except Exception as exc:
            log.exception("Could not load reseller products")
            await q.edit_message_text(f"❌ API products load হয়নি: {str(exc)[:180]}", reply_markup=back_kb("buy"))
    elif d.startswith("api_kind_"):
        kind = d[len("api_kind_"):]
        if kind not in ("vpn", "proxy"):
            await q.edit_message_text("ভুল ক্যাটাগরি।", reply_markup=back_kb("buy")); return
        await show_api_brands(q, kind)
    elif d.startswith("api_brand_"):
        parts = d.split("_", 3)
        if len(parts) != 4 or parts[2] not in ("vpn", "proxy"):
            await q.edit_message_text("ভুল ব্র্যান্ড।", reply_markup=back_kb("buy")); return
        await show_api_brand_products(q, parts[2], parts[3])
    elif d.startswith("api_group_"):
        group = d[len("api_group_"):]
        if group not in API_MAIL_GROUPS:
            await q.edit_message_text("ভুল ক্যাটাগরি।", reply_markup=back_kb("buy")); return
        await show_api_mail_group(q, group)
    elif d.startswith("api_cat_"):
        pid = d[len("api_cat_"):]
        r = db_one("SELECT * FROM reseller_products WHERE product_id=? AND active=1", (pid,))
        if not r:
            await q.edit_message_text("এই API product এখন available নয়।", reply_markup=back_kb("buy")); return
        if not r["manual"] and int(r["stock"]) <= 0:
            await q.edit_message_text("❌ Stock শেষ।", reply_markup=back_kb("buy")); return
        retail = reseller_price(r)
        stock_label = "Manual / Admin Processing" if r["manual"] else str(r["stock"])
        await q.edit_message_text(
            f"📦 {r['full_name']}\n\n"
            f"💰 Price: ৳{retail:.2f}\n"
            f"📦 Stock: {stock_label}",
            reply_markup=InlineKeyboardMarkup([
                [color_button(f"✅ Buy Now — ৳{retail:.2f}", callback_data=f"api_buy_{pid}")],
                [color_button("🔙 Back to Category", callback_data="buy")]
            ])
        )
    elif d.startswith("api_buy_"):
        pid = d[len("api_buy_"):]
        r = db_one("SELECT * FROM reseller_products WHERE product_id=? AND active=1", (pid,))
        u = get_user(q.from_user.id)
        if not r:
            await q.edit_message_text("Product unavailable.", reply_markup=back_kb("buy")); return
        retail = reseller_price(r)
        if float(u["balance"]) + 1e-9 < retail:
            await q.edit_message_text(
                f"❌ পর্যাপ্ত ব্যালেন্স নেই।\nআপনার ব্যালেন্স: ৳{u['balance']:.2f}\nপ্রয়োজন: ৳{retail:.2f}",
                reply_markup=InlineKeyboardMarkup([[color_button("💰 Deposit", callback_data="deposit")]])
            )
            return
        if not r["manual"] and int(r["stock"]) <= 0:
            await q.edit_message_text("❌ Supplier stock শেষ।", reply_markup=back_kb("buy")); return
        client_ref = ("ds" + uuid.uuid4().hex)[:32]
        await q.edit_message_text("⏳ API order processing হচ্ছে...")
        try:
            api_pid = int(pid) if pid.isdigit() else pid
            result = await asyncio.to_thread(
                api_request, "POST", "/api/buy",
                {"product_id": api_pid, "qty": 1, "client_ref": client_ref}
            )
            if not result.get("ok"):
                msg = result.get("message") or result.get("error") or "Supplier rejected the order."
                await q.edit_message_text(f"❌ অর্ডার সফল হয়নি। টাকা কাটা হয়নি।\n{str(msg)[:250]}",
                                          reply_markup=back_kb("buy"))
                return
            supplier_status = str(result.get("status") or "").lower()
            if result.get("refunded") or supplier_status in ("cancelled", "canceled", "failed", "refunded"):
                await q.edit_message_text(
                    f"❌ Supplier অর্ডারটি বাতিল করেছে। তোমার ব্যালেন্স থেকে টাকা কাটা হয়নি।\n"
                    f"Supplier Order ID: {result.get('order_id','-')}\n"
                    f"Message: {str(result.get('message') or 'Cancelled')[:200]}",
                    reply_markup=back_kb("buy")
                )
                return
            # API accepted the order. Charge only the admin-defined retail price.
            # Use a DB transaction to avoid duplicate wallet deductions.
            with db_lock:
                conn.execute("BEGIN IMMEDIATE")
                current = conn.execute("SELECT balance,spent FROM users WHERE id=?", (q.from_user.id,)).fetchone()
                if not current or float(current["balance"]) + 1e-9 < retail:
                    conn.rollback()
                    await q.edit_message_text(
                        "⚠️ Supplier অর্ডার গ্রহণ করেছে, কিন্তু আপনার ব্যালেন্সে সমস্যা হয়েছে। "
                        "Order ID সহ Support-এ যোগাযোগ করুন।",
                        reply_markup=back_kb("buy")
                    )
                    return
                conn.execute("UPDATE users SET balance=balance-?,spent=spent+? WHERE id=?",
                             (retail, retail, q.from_user.id))
                status = str(result.get("status") or ("pending" if result.get("manual") else "success"))
                safe_items = []
                items = result.get("items") or []
                if not items and result.get("details"):
                    items = [result.get("details")]
                # Mail supplier responses are restricted to email-only identifiers.
                is_mail = any(x in (r["full_name"] or "").lower() for x in ("mail", "hotmail", "outlook", "gmail"))
                if is_mail:
                    for item in items:
                        raw = item if isinstance(item, str) else str(item.get("item") or item.get("data") or "")
                        email = safe_email_from_stock(raw)
                        if email:
                            safe_items.append(email)
                else:
                    # Do not expose structured supplier payloads blindly.
                    for item in items:
                        if isinstance(item, str):
                            safe_items.append(item[:500])
                        elif isinstance(item, dict):
                            safe_items.append(str(item.get("data") or item.get("item") or item.get("code") or "")[:500])
                delivered_text = "\n".join(safe_items)
                conn.execute(
                    "INSERT INTO orders(user_id,product,item,price,source,api_order_id,client_ref,status) VALUES(?,?,?,?,?,?,?,?)",
                    (q.from_user.id, r["full_name"], delivered_text, retail, "api",
                     str(result.get("order_id") or ""), client_ref, status)
                )
                order_id = conn.execute("SELECT last_insert_rowid() id").fetchone()["id"]
                conn.commit()
            # Refresh this product's stock after a successful purchase.
            try:
                await sync_reseller_products()
            except Exception:
                log.warning("Post-purchase API stock refresh failed")
            msg = (f"✅ Order Submitted\n━━━━━━━━━━━━━━━━━━\n"
                   f"📦 Product: {r['full_name']}\n💰 Charged: ৳{retail:.2f}\n"
                   f"🧾 Order ID: {result.get('order_id','-')}\n"
                   f"📌 Status: {status}\n")
            if safe_items:
                msg += "\n📦 Delivery:\n" + "\n".join(safe_items[:10])
            elif status.lower() in ("pending", "processing") or result.get("manual"):
                msg += "\n⏳ অর্ডারটি supplier-এর manual processing-এ আছে। প্রস্তুত হলে status আপডেট দেখতে পাবেন।"
            else:
                msg += "\nডেলিভারির তথ্য API-তে পাওয়া যায়নি। Order History থেকে status দেখুন।"
            msg += f"\n\n💰 Remaining Balance: ৳{float(current['balance'])-retail:.2f}"
            await q.edit_message_text(msg[:4000], reply_markup=InlineKeyboardMarkup([
                [color_button("🛍️ My Orders", callback_data="orders")],
                [color_button("🛍️ Categories", callback_data="buy")]
            ]))
        except Exception as exc:
            log.exception("Reseller purchase failed")
            await q.edit_message_text(
                f"❌ API order error: {str(exc)[:220]}\n"
                "যদি supplier order তৈরি হয়ে থাকে, Order ID যাচাই না করে আবার কিনবেন না।",
                reply_markup=back_kb("buy")
            )
    elif d=="deposit": await show_deposit(update,context)
    elif d=="balance":
        u=get_user(q.from_user.id)
        await q.edit_message_text(f"🌟 Your Balance\nAvailable: ৳{u['balance']:.2f}\nSpent: ৳{u['spent']:.2f}",reply_markup=InlineKeyboardMarkup([[color_button("💲 Deposit",callback_data="deposit")]]))
    elif d=="support": await show_support(update,context)
    elif d=="profile": await show_profile(update,context)
    elif d=="mailcode":
        # This safe workflow does not request passwords, refresh tokens, client secrets or login codes.
        context.user_data["wait"]="safe_mail_request"
        await q.edit_message_text("📧 Mail support request পাঠাতে আপনার সমস্যার সংক্ষিপ্ত বিবরণ লিখুন। কোনো password, token বা OTP পাঠাবেন না।\n\nCancel: /cancel",reply_markup=back_kb())
    elif d=="referral":
        u=get_user(q.from_user.id)
        refs=db_one("SELECT COUNT(*) c FROM users WHERE ref_by=?",(q.from_user.id,))["c"]
        link=f"https://t.me/{context.bot.username}?start=ref_{u['id']}"
        text=(
            "🎁 <b>REFERRAL CLUB</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "বন্ধুদের আমন্ত্রণ জানান, তাদের প্রথম অনুমোদিত ডিপোজিট থেকে বোনাস অর্জন করুন।\n\n"
            "👥 <b>YOUR INVITES</b>\n"
            f"<b>{refs}</b> জন বন্ধু আপনার লিংকে যুক্ত হয়েছেন।\n\n"
            "💎 <b>YOUR REWARD</b>\n"
            f"প্রথম অনুমোদিত ডিপোজিটের <b>{ref_pct():g}%</b> আপনার ব্যালেন্সে যোগ হবে।\n\n"
            "🚀 <b>কীভাবে কাজ করে?</b>\n"
            "১. আপনার লিংক বন্ধুকে শেয়ার করুন।\n"
            "২. বন্ধু আপনার লিংক দিয়ে বটে JOIN করবে।\n"
            "৩. তার প্রথম Deposit Admin Approve হলে বোনাস পাবেন।\n\n"
            "🔗 <b>YOUR PERSONAL LINK</b>\n"
            f"<code>{link}</code>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "📤 নিচের Share বাটনে চাপ দিয়ে লিংকটি পাঠিয়ে দিন।"
        )
        await q.edit_message_text(text,parse_mode="HTML",reply_markup=InlineKeyboardMarkup([
            [color_button("📤 বন্ধুদের সাথে শেয়ার করুন",url=f"https://t.me/share/url?url={link}",style="success")],
            [color_button("🔙 Main Menu",callback_data="back",style="primary")]
        ]))
    elif d=="orders":
        rows=db_all("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10",(q.from_user.id,))
        if not rows:
            await q.edit_message_text("🛍️ কোনো অর্ডার নেই।",reply_markup=back_kb()); return
        kb=[]
        for r in rows:
            email=safe_email_from_stock(r["item"])
            label=f"#{r['id']} {r['product']} — ৳{r['price']:.2f}"
            if r["source"] == "api":
                label += f" · {r['status']}"
            if email: label += f" — {email[:24]}"
            kb.append([color_button(label[:60],callback_data=f"order_details_{r['id']}")])
        kb.append([color_button("🔙 Back",callback_data="back")])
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
        order=db_one("SELECT product,item,price,source,api_order_id,status FROM orders WHERE id=? AND user_id=?",(oid,q.from_user.id))
        if not order:
            await q.edit_message_text("অর্ডারটি পাওয়া যায়নি।",reply_markup=back_kb("orders")); return
        email=safe_email_from_stock(order["item"])
        details=(f"📦 {order['product']}\n💰 Price: ৳{order['price']:.2f}\n" +
                  (f"🧾 API Order: {order['api_order_id']}\n📌 Status: {order['status']}\n" if order["source"] == "api" else "") +
                 (f"📧 Email: {email}\n\n" if email else "") +
                 "\n🔐 নিরাপত্তার জন্য Password, Refresh Token বা Mailbox Access Token এখানে দেখানো হয় না।\n" +
                 "নিজের অনুমোদিত অ্যাকাউন্টে সরাসরি সাইন ইন করে প্রয়োজনীয় তথ্য নিজে যাচাই করুন।")
        await q.edit_message_text(details,reply_markup=InlineKeyboardMarkup([
            [color_button("📧 Email Copy / View",callback_data=f"order_email_{oid}")],
            [color_button("🔙 My Orders",callback_data="orders")]
        ]))
    elif d.startswith("cat_"):
        pid=int(d[4:]); p=db_one("SELECT * FROM products WHERE id=? AND active=1",(pid,))
        if not p: await q.edit_message_text("এই Product এখন available নয়।"); return
        children=db_all("SELECT * FROM products WHERE parent=? AND active=1",(pid,))
        api_matches = api_rows_for_category(p["name"])
        if children or api_matches:
            kb=[[color_button(f"📦 {s['name']} — ৳{s['price']:.2f}",callback_data=f"cat_{s['id']}")] for s in children]
            if any(x in (p["name"] or "").lower() for x in ("mail", "gmail", "outlook", "hotmail", "email")):
                pname = (p["name"] or "").lower()
                specific_group = None
                if "recover" in pname:
                    specific_group = "recovery"
                elif "trust" in pname:
                    specific_group = "trust"
                elif "gmail" in pname:
                    specific_group = "gmail_otp"
                elif "outlook" in pname or "hotmail" in pname:
                    specific_group = "outlook"
                elif "domain" in pname:
                    specific_group = "domain_mail"
                if specific_group:
                    for api_product in api_matches:
                        if api_mail_group(api_product) != specific_group:
                            continue
                        price = reseller_price(api_product)
                        stock_text = "Manual" if api_product["manual"] else str(api_product["stock"])
                        kb.append([color_button(
                            f"📦 {((api_product['full_name'] or api_product['name'])[:24])} — ৳{price:.2f} · {stock_text}",
                            callback_data=f"api_cat_{api_product['product_id']}"
                        )])
                else:
                    groups = []
                    for api_product in api_matches:
                        group = api_mail_group(api_product)
                        if group not in groups:
                            groups.append(group)
                    for group in groups:
                        group_rows = [r for r in api_matches if api_mail_group(r) == group]
                        kb.append([color_button(
                            f"{API_MAIL_GROUPS[group]} ({len(group_rows)})",
                            callback_data=f"api_group_{group}"
                        )])
            elif "vpn" in (p["name"] or "").lower() or "proxy" in (p["name"] or "").lower():
                kind = "vpn" if "vpn" in (p["name"] or "").lower() else "proxy"
                groups = list(api_brand_rows(kind).items())
                for i in range(0, len(groups), 2):
                    brand_row = []
                    for brand, brand_products in groups[i:i+2]:
                        icon = BRAND_ICONS.get(brand.lower(), "🌐" if kind == "proxy" else "🛡️")
                        brand_row.append(color_button(
                            f"{icon} {brand} ({len(brand_products)})",
                            callback_data=f"api_brand_{kind}_{api_brand_slug(brand)}",
                            style="primary"
                        ))
                    kb.append(brand_row)
            else:
                for api_product in api_matches:
                    price = reseller_price(api_product)
                    stock_text = "Manual" if api_product["manual"] else str(api_product["stock"])
                    kb.append([color_button(
                        f"📦 {((api_product['full_name'] or api_product['name'])[:24])} — ৳{price:.2f} · {stock_text}",
                        callback_data=f"api_cat_{api_product['product_id']}"
                    )])
            kb.append([color_button("🔙 Back",callback_data="buy")])
            await q.edit_message_text(f"📦 {p['name']}\n\nপ্রোডাক্ট নির্বাচন করুন:",reply_markup=InlineKeyboardMarkup(kb)); return
        stock=db_one("SELECT COUNT(*) c FROM stock WHERE product_id=? AND sold=0",(pid,))["c"]
        await q.edit_message_text(f"{p['description']}\n\nPrice: ৳{p['price']:.2f}\nStock: {stock}",reply_markup=InlineKeyboardMarkup([
            [color_button(f"✅ Buy Now — ৳{p['price']:.2f} (Stock:{stock})",callback_data=f"buy_{pid}")],
            [color_button("🔙 Back",callback_data="buy")]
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
                conn.rollback(); await q.edit_message_text(f"❌ Balance কম। আপনার: ৳{u['balance']:.2f} | প্রয়োজন: ৳{p['price']:.2f}",reply_markup=InlineKeyboardMarkup([[color_button("💲 Deposit",callback_data="deposit")]])); return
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
                     f"📦 Product: {p['name']}\n💰 Charged: ৳{p['price']:.2f}\n")
        if safe_email:
            result_text += f"\n📧 Email: `{safe_email}`\n"
        result_text += f"\n💰 Remaining Balance: ৳{u['balance']-p['price']:.2f}\n\n"
        result_text += "🔐 Password/Refresh Token বা Mailbox Access Token বট দেখায় বা সংগ্রহ করে না।"
        await q.edit_message_text(result_text,parse_mode="Markdown",reply_markup=InlineKeyboardMarkup([
            [color_button("📧 Email Copy / View",callback_data=f"order_email_{order_id}")],
            [color_button("📋 Product Details",callback_data=f"order_details_{order_id}")],
            [color_button("🛍️ My Orders",callback_data="orders")]
        ]))
    elif d.startswith("dep_"):
        method=d[4:].upper()
        if method not in ("BKASH","NAGAD","ROCKET","BINANCE"): return
        if method!="BINANCE" and not payment(method):
            await q.edit_message_text(f"⚠️ {method} payment number এখনো Admin সেট করেননি।"); return
        context.user_data["wait"]="deposit_amt_"+method
        if method=="BINANCE":
            text=f"💰 BINANCE Deposit\nAddress/ID: {payment('binance') or 'Admin-এর সাথে যোগাযোগ করুন'}\nMinimum: {setting('min_binance','1')} $\nUSD amount লিখুন; ব্যালেন্সে BDT যোগ হবে (Rate: ৳{rate():.2f}):"
        else:
            text=f"💰 {method} Deposit\nNumber: {payment(method)}\nMinimum: {setting('min_deposit','20')} ৳\nSend Money করুন। Amount ৳ লিখুন:"
        await q.edit_message_text(text+"\n\nCancel: /cancel")
    elif d=="write_support":
        context.user_data["wait"]="support"
        await q.edit_message_text("আপনার মেসেজ লিখে পাঠান।\n/cancel")
    elif d=="back":
        await q.edit_message_text("🟣 DIGITAL STORE SHOP\n\nনিচের মেনু থেকে বেছে নিন:", reply_markup=None)
        await context.bot.send_message(q.message.chat_id, "🏠 MAIN MENU", reply_markup=main_kb())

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
    if txt=="👤 PROFILE": await show_profile(update,context); return
    if txt==setting("token_code_label", "🔗 TOKEN CODE"):
        target_url=setting("token_code_url","").strip()
        if target_url.startswith(("https://","http://")):
            await update.message.reply_text(
                "🔗 Link খুলতে নিচের বাটনে চাপ দিন।",
                reply_markup=InlineKeyboardMarkup([[color_button("🌐 Open Link",url=target_url)]])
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
            label=f"#{r['id']} {r['product']} — ৳{r['price']:.2f}"
            if r["source"] == "api":
                label += f" · {r['status']}"
            if email: label += f" — {email[:24]}"
            kb.append([color_button(label[:60],callback_data=f"order_details_{r['id']}")])
        await update.message.reply_text("🛍️ MY ORDERS\nনিচের অর্ডার থেকে বিস্তারিত দেখুন:",reply_markup=InlineKeyboardMarkup(kb))
        return
    if txt=="🔗 REFERRAL":
        u=get_user(user.id)
        refs=db_one("SELECT COUNT(*) c FROM users WHERE ref_by=?",(user.id,))["c"]
        link=f"https://t.me/{context.bot.username}?start=ref_{u['id']}"
        text=(
            "🎁 <b>REFERRAL CLUB</b>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "বন্ধুদের আমন্ত্রণ জানান, তাদের প্রথম অনুমোদিত ডিপোজিট থেকে বোনাস অর্জন করুন।\n\n"
            "👥 <b>YOUR INVITES</b>\n"
            f"<b>{refs}</b> জন বন্ধু আপনার লিংকে যুক্ত হয়েছেন।\n\n"
            "💎 <b>YOUR REWARD</b>\n"
            f"প্রথম অনুমোদিত ডিপোজিটের <b>{ref_pct():g}%</b> আপনার ব্যালেন্সে যোগ হবে।\n\n"
            "🚀 <b>কীভাবে কাজ করে?</b>\n"
            "১. আপনার লিংক বন্ধুকে শেয়ার করুন।\n"
            "২. বন্ধু আপনার লিংক দিয়ে বটে JOIN করবে।\n"
            "৩. তার প্রথম Deposit Admin Approve হলে বোনাস পাবেন।\n\n"
            "🔗 <b>YOUR PERSONAL LINK</b>\n"
            f"<code>{link}</code>\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "📤 নিচের Share বাটনে চাপ দিয়ে লিংকটি পাঠিয়ে দিন।"
        )
        await update.message.reply_text(text,parse_mode="HTML",reply_markup=InlineKeyboardMarkup([
            [color_button("📤 বন্ধুদের সাথে শেয়ার করুন",url=f"https://t.me/share/url?url={link}",style="success")],
            [color_button("🏠 Main Menu",callback_data="back",style="primary")]
        ]))
        return
    if txt=="✈️ SUPPORT": await show_support(update,context); return
    if txt=="/cancel":
        context.user_data["wait"]=None
        await update.message.reply_text("Cancelled ✅",reply_markup=main_kb()); return
    if not wait: return

    admin=is_admin(user.id)
    if wait.startswith(("set_","addprod","addsub_","addstock_","price_","editprod_","addbal_","deductbal_","admin_addbal_input","broadcast","add_admin","set_token_code_label","set_token_code_url","api_price_")) and not admin:
        context.user_data["wait"]=None
        await update.message.reply_text("❌ Admin only."); return

    try:
        if wait.startswith("api_price_"):
            pid = wait[len("api_price_"):]
            v = float(txt)
            if v < 0: raise ValueError()
            db_exec("UPDATE reseller_products SET sell_price=? WHERE product_id=?", (round(v, 2), pid))
            log_admin(user.id, f"Set reseller product {pid} selling price to BDT {v:.2f}")
            await update.message.reply_text(f"✅ বিক্রির দাম ৳{v:.2f} সেট হয়েছে।")
            context.user_data["wait"] = None
            return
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
            name,price,desc=parts; price=round(float(price),2)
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
            pid=int(wait.split("_",1)[1]); v=round(float(txt),2)
            if v<0: raise ValueError()
            db_exec("UPDATE products SET price=? WHERE id=?",(v,pid))
            await update.message.reply_text("✅ Price updated."); context.user_data["wait"]=None; return
        if wait.startswith("editprod_"):
            pid=int(wait.split("_",1)[1]); parts=[x.strip() for x in txt.split("|",2)]
            if len(parts)!=3: raise ValueError()
            name,price,desc=parts
            db_exec("UPDATE products SET name=?,price=?,description=? WHERE id=?",(name,round(float(price),2),desc,pid))
            await update.message.reply_text("✅ Product updated."); context.user_data["wait"]=None; return
        if wait.startswith("addbal_") or wait.startswith("deductbal_"):
            add=wait.startswith("addbal_")
            target=int(wait.split("_",1)[1]); amount=round(float(txt),2)
            if amount<=0: raise ValueError()
            delta=amount if add else -amount
            cur=db_exec("UPDATE users SET balance=balance+? WHERE id=? AND balance+?>=0",(delta,target,delta))
            if cur.rowcount==0: await update.message.reply_text("❌ User not found or insufficient balance."); return
            log_admin(user.id,f"{'Added' if add else 'Deducted'} ৳{amount} for {target}")
            await update.message.reply_text("✅ Balance updated."); context.user_data["wait"]=None
            try: await context.bot.send_message(target,f"ℹ️ Admin আপনার balance {'যোগ' if add else 'কমানো'} করেছেন: ৳{amount:.2f}")
            except Exception: pass
            return
        if wait=="admin_addbal_input":
            target,amount=[x.strip() for x in txt.split("|",1)]
            target=int(target); amount=round(float(amount),2)
            if amount<=0: raise ValueError()
            cur=db_exec("UPDATE users SET balance=balance+? WHERE id=?",(amount,target))
            if not cur.rowcount: await update.message.reply_text("❌ User ID পাওয়া যায়নি।"); return
            log_admin(user.id,f"Added ৳{amount} to {target}")
            await update.message.reply_text(f"✅ ৳{amount:.2f} added to {target}."); context.user_data["wait"]=None
            try: await context.bot.send_message(target,f"✅ আপনার Balance-এ ৳{amount:.2f} যোগ হয়েছে।")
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
            amount=round(float(txt),2)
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
    # python-telegram-bot run_polling() expects an event loop to exist.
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
