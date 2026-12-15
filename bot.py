import os, sqlite3, asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, MessageHandler, ContextTypes, filters
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
ADMIN_ID_STR = os.environ.get("ADMIN_ID", "0").strip()
ADMIN_ID = int(ADMIN_ID_STR) if ADMIN_ID_STR.isdigit() else 0
if not BOT_TOKEN:
    print("ERROR: BOT_TOKEN Render Environment এ দেওয়া নাই!")
if ADMIN_ID == 0:
    print("ERROR: ADMIN_ID Render Environment এ দেওয়া নাই! /admin কাজ করবে না।")
DB = "shop.db"
conn = sqlite3.connect(DB, check_same_thread=False)
cur = conn.cursor()
cur.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT)")
cur.execute("CREATE TABLE IF NOT EXISTS users(user_id INTEGER PRIMARY KEY, username TEXT, balance REAL DEFAULT 0, ref_by INTEGER, banned INTEGER DEFAULT 0)")
cur.execute("CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, price REAL)")
cur.execute("CREATE TABLE IF NOT EXISTS stocks(id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER, data TEXT, used INTEGER DEFAULT 0)")
cur.execute("CREATE TABLE IF NOT EXISTS deposits(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, method TEXT, amount REAL, trx TEXT, status TEXT DEFAULT 'pending')")
cur.execute("CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, product TEXT, qty INTEGER, price REAL, details TEXT)")
cur.execute("CREATE TABLE IF NOT EXISTS user_tokens(user_id INTEGER, email TEXT, token TEXT)")
conn.commit()
DEFAULTS = {
    "rate": "132", "bkash": "01700000000", "nagad": "01700000000", "rocket": "01700000000", "binance": "YOUR_BINANCE_ID",
    "support": "@Faruk_Azam", "referral_pct": "5", "min_deposit": "20",
    "welcome_msg": "OTP SHOP PREMIUM\n\nপ্রিয় মেম্বারগণ, স্বাগতম!\n\nনিচের বাটন থেকে কিনুন।\nDeposit করে Balance নিন।",
    "channel_username": "@DGT_STR_SHOP_UPDATE", "channel_link": "https://t.me/DGT_STR_SHOP_UPDATE",
    "join_required": "1", "maintenance": "0", "maintenance_msg": "বট এখন Maintenance এ আছে। একটু পরে চেষ্টা করুন।",
    "deposit_time": "সকাল ৮টা - রাত ১২টা",
    "delivery_note": "Next codes unlimited time\nNO REFUND - final sale\nTap email / line to copy"
}
def get_set(k):
    cur.execute("SELECT value FROM settings WHERE key=?", (k,))
    r = cur.fetchone()
    if r: return r[0]
    cur.execute("INSERT OR IGNORE INTO settings VALUES(?,?)", (k, DEFAULTS.get(k,"")))
    conn.commit()
    return DEFAULTS.get(k,"")
def set_set(k,v):
    cur.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (k,str(v))); conn.commit()
def ensure_user(u):
    cur.execute("INSERT OR IGNORE INTO users(user_id, username) VALUES(?,?)", (u.id, u.username or "")); conn.commit()
def get_balance(uid):
    cur.execute("SELECT balance FROM users WHERE user_id=?", (uid,)); r=cur.fetchone(); return r[0] if r else 0
def get_stock_count(pid):
    cur.execute("SELECT COUNT(*) FROM stocks WHERE product_id=? AND used=0", (pid,)); return cur.fetchone()[0]
def main_kb():
    return ReplyKeyboardMarkup([
        [KeyboardButton("🛒 BUY PRODUCTS")],
        [KeyboardButton("📧 ACTIVE GMAIL"), KeyboardButton("🔗 TOKEN CODE")],
        [KeyboardButton("💲 DEPOSIT"), KeyboardButton("🌼 BALANCE")],
        [KeyboardButton("🧾 ORDERS"), KeyboardButton("🔗 REFERRAL")],
        [KeyboardButton("✈️ SUPPORT")],
    ], resize_keyboard=True)
async def check_join(update, context):
    if get_set("join_required") != "1": return True
    try:
        m = await context.bot.get_chat_member(get_set("channel_username"), update.effective_user.id)
        if m.status in ["left","kicked"]:
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("📢 Join Channel", url=get_set("channel_link"))],[InlineKeyboardButton("✅ Joined - Check", callback_data="check_join")]])
            msg = update.effective_message or (update.callback_query.message if update.callback_query else None)
            if msg: await msg.reply_text("প্রথমে চ্যানেলে Join করুন।", reply_markup=kb)
            return False
        return True
    except: return True
async def notify_new_stock(context, product_name, price, count):
    cur.execute("SELECT user_id FROM users WHERE banned=0"); users=cur.fetchall()
    msg = f"📦 নতুন স্টক এসেছে!\n\n✅ {product_name}\n💰 দাম: {price}$\n📥 স্টক: {count} টা\n\n🛒 এখনই কিনতে নিচে BUY PRODUCTS চাপুন।"
    for (uid,) in users:
        try: await context.bot.send_message(chat_id=uid, text=msg, parse_mode="Markdown"); await asyncio.sleep(0.05)
        except: pass
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if get_set("maintenance")=="1" and update.effective_user.id!=ADMIN_ID:
        await update.message.reply_text(get_set("maintenance_msg")); return
    ensure_user(update.effective_user)
    args = context.args
    if args:
        try:
            ref=int(args[0])
            if ref!=update.effective_user.id:
                cur.execute("UPDATE users SET ref_by=? WHERE user_id=? AND ref_by IS NULL", (ref, update.effective_user.id)); conn.commit()
        except: pass
    if not await check_join(update, context): return
    await update.message.reply_text(get_set("welcome_msg"), reply_markup=main_kb())
async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id!=ADMIN_ID:
        await update.message.reply_text(f"❌ You are not admin.\nYour ID: {update.effective_user.id}\nADMIN_ID in Render: {ADMIN_ID}")
        return
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("⚙️ Settings", callback_data="adm_settings")],
        [InlineKeyboardButton("📦 Products", callback_data="adm_products"), InlineKeyboardButton("📥 Add Stock", callback_data="adm_addstock")],
        [InlineKeyboardButton("💰 Deposits", callback_data="adm_deposits"), InlineKeyboardButton("👥 Users", callback_data="adm_users")],
        [InlineKeyboardButton("📢 Broadcast", callback_data="adm_broadcast"), InlineKeyboardButton("📊 Stats", callback_data="adm_stats")],
    ])
    await update.message.reply_text("👑 ADMIN PANEL\nসবকিছু এখান থেকে চালাবেন।", reply_markup=kb, parse_mode="Markdown")
async def show_settings(q):
    txt = f"⚙️ SETTINGS\n\n💱 Rate: {get_set('rate')} ৳\n📱 bKash: {get_set('bkash')}\n📱 Nagad: {get_set('nagad')}\n📱 Rocket: {get_set('rocket')}\n🟡 Binance: {get_set('binance')}\n📞 Support: {get_set('support')}\n🎁 Referral: {get_set('referral_pct')}%\n💰 Min Deposit: {get_set('min_deposit')} ৳\n⏰ Deposit Time: {get_set('deposit_time')}\n📢 Channel: {get_set('channel_username')}\n🔒 Join: {'ON' if get_set('join_required')=='1' else 'OFF'}\n🛠️ Maintenance: {'ON' if get_set('maintenance')=='1' else 'OFF'}"
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("💱 Rate", callback_data="set_rate"), InlineKeyboardButton("🎁 Referral %", callback_data="set_referral_pct")],
        [InlineKeyboardButton("📱 bKash", callback_data="set_bkash"), InlineKeyboardButton("📱 Nagad", callback_data="set_nagad")],
        [InlineKeyboardButton("📱 Rocket", callback_data="set_rocket"), InlineKeyboardButton("🟡 Binance", callback_data="set_binance")],
        [InlineKeyboardButton("📞 Support", callback_data="set_support"), InlineKeyboardButton("💰 Min Deposit", callback_data="set_min_deposit")],
        [InlineKeyboardButton("👋 Welcome Msg", callback_data="set_welcome_msg"), InlineKeyboardButton("⏰ Deposit Time", callback_data="set_deposit_time")],
        [InlineKeyboardButton("📢 Channel Username", callback_data="set_channel_username"), InlineKeyboardButton("🔗 Channel Link", callback_data="set_channel_link")],
        [InlineKeyboardButton("🔒 Join ON/OFF", callback_data="toggle_join"), InlineKeyboardButton("🛠️ Maintenance ON/OFF", callback_data="toggle_maint")],
        [InlineKeyboardButton("⬅️ Back", callback_data="back_admin")],
    ])
    try: await q.edit_message_text(txt, reply_markup=kb, parse_mode="Markdown")
    except: await q.message.reply_text(txt, reply_markup=kb, parse_mode="Markdown")
async def show_products(q):
    cur.execute("SELECT * FROM products"); rows=cur.fetchall()
    if not rows:
        try: await q.edit_message_text("কোনো প্রোডাক্ট নাই")
        except: await q.message.reply_text("কোনো প্রোডাক্ট নাই")
        return
    kb=InlineKeyboardMarkup([[InlineKeyboardButton(f"{r[1]} - {r[2]}$ | Stock: {get_stock_count(r[0])}", callback_data=f"buy_{r[0]}")] for r in rows])
    try: await q.edit_message_text("🛒 প্রোডাক্ট বেছে নিন:", reply_markup=kb)
    except: await q.message.reply_text("🛒 প্রোডাক্ট বেছে নিন:", reply_markup=kb)
async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q=update.callback_query
    try: await q.answer()
    except: pass
    data=q.data; uid=update.effective_user.id
    if data=="check_join":
        try: await q.delete_message()
        except: pass
        await start(update, context); return
    if data=="menu":
        await q.message.reply_text("Menu", reply_markup=main_kb()); return
    if data=="buy_again" or data=="buy_list":
        await show_products(q); return
    if data.startswith("checkcode_"):
        email=data.replace("checkcode_","")
        cur.execute("SELECT token FROM user_tokens WHERE email=?", (email,)); r=cur.fetchone()
        if not r:
            await q.message.reply_text("Token পাওয়া যায়নি, আবার পাঠান।"); return
        await q.message.reply_text(f"🔗 OTP / Code: নিচের কোড চেক চাপুন\n🧿 {email}\n\n✅ Token পাওয়া গেছে।\nSupport: {get_set('support')}")
        return
    if data=="back_admin":
        try: await q.edit_message_text("👑 ADMIN PANEL", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⚙️ Settings", callback_data="adm_settings")]]))
        except: await q.message.reply_text("👑 ADMIN PANEL")
        return
    if data.startswith("adm_") or data.startswith("set_") or data.startswith("toggle_") or data.startswith("dep_") or data.startswith("stockfor_"):
        if uid!=ADMIN_ID:
            await q.message.reply_text("❌ You are not admin."); return
    if data=="adm_settings": await show_settings(q); return
    if data=="toggle_join":
        set_set("join_required","0" if get_set("join_required")=="1" else "1"); await show_settings(q); return
    if data=="toggle_maint":
        set_set("maintenance","0" if get_set("maintenance")=="1" else "1"); await show_settings(q); return
    if data.startswith("set_"):
        context.user_data["waiting_for"]=data.replace("set_",""); await q.message.reply_text(f"✏️ নতুন মান পাঠান: {context.user_data['waiting_for']}\nবর্তমান: {get_set(context.user_data['waiting_for'])}"); return
    if data=="adm_products":
        cur.execute("SELECT * FROM products"); rows=cur.fetchall()
        txt="📦 Products:\n"+"\n".join([f"{r[0]}. {r[1]} - {r[2]}$ | Stock: {get_stock_count(r[0])}" for r in rows]) if rows else "কোনো প্রোডাক্ট নাই"
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("➕ Add Product - নাম|দাম লিখে পাঠান", callback_data="adm_add_product")],[InlineKeyboardButton("⬅️ Back", callback_data="back_admin")]])
        try: await q.edit_message_text(txt, reply_markup=kb)
        except: await q.message.reply_text(txt, reply_markup=kb)
        return
    if data=="adm_add_product":
        context.user_data["waiting_for"]="__add_product"; await q.message.reply_text("➕ প্রোডাক্ট পাঠান এইভাবে:\nLong Live Hotmail|0.0063"); return
    if data=="adm_addstock":
        cur.execute("SELECT * FROM products"); rows=cur.fetchall()
        if not rows: await q.message.reply_text("আগে প্রোডাক্ট যোগ করুন।"); return
        kb=InlineKeyboardMarkup([[InlineKeyboardButton(f"{r[1]}", callback_data=f"stockfor_{r[0]}")] for r in rows])
        try: await q.edit_message_text("কোন প্রোডাক্টে স্টক দিবেন?", reply_markup=kb)
        except: await q.message.reply_text("কোন প্রোডাক্টে স্টক দিবেন?", reply_markup=kb)
        return
    if data.startswith("stockfor_"):
        try: pid=int(data.replace("stockfor_",""))
        except: return
        context.user_data["waiting_for"]=f"__stock_{pid}"
        await q.message.reply_text(f"📥 Product ID {pid} এর জন্য স্টক পাঠান।\nএক লাইনে একটা করে:\nemail|pass|token"); return
    if data=="adm_deposits":
        cur.execute("SELECT * FROM deposits WHERE status='pending'"); rows=cur.fetchall()
        if not rows:
            try: await q.edit_message_text("কোনো Pending Deposit নাই")
            except: await q.message.reply_text("কোনো Pending Deposit নাই")
            return
        for r in rows:
            kb=InlineKeyboardMarkup([[InlineKeyboardButton("✅ Approve", callback_data=f"dep_ok_{r[0]}"), InlineKeyboardButton("❌ Reject", callback_data=f"dep_no_{r[0]}")]])
            await q.message.reply_text(f"💰 ID:{r[0]} User:{r[1]} {r[2]} {r[3]}৳ Trx:{r[4]}", reply_markup=kb)
        return
    if data.startswith("dep_ok_"):
        try: did=int(data.replace("dep_ok_",""))
        except: return
        cur.execute("SELECT user_id, amount FROM deposits WHERE id=?", (did,)); r=cur.fetchone()
        if r:
            usd=r[1]/float(get_set("rate")); cur.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (usd, r[0])); cur.execute("UPDATE deposits SET status='approved' WHERE id=?", (did,)); conn.commit()
            cur.execute("SELECT ref_by FROM users WHERE user_id=?", (r[0],)); ref=cur.fetchone()
            if ref and ref[0]:
                bonus=usd*float(get_set("referral_pct"))/100; cur.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (bonus, ref[0])); conn.commit()
                try: await context.bot.send_message(ref[0], f"🎁 Referral Bonus: {bonus:.4f}$ পেয়েছেন!")
                except: pass
            await q.message.reply_text(f"✅ Approved {usd:.4f}$")
            try: await context.bot.send_message(r[0], f"✅ Deposit Approved! Balance যোগ হয়েছে: {usd:.4f}$")
            except: pass
        return
    if data.startswith("dep_no_"):
        try: did=int(data.replace("dep_no_",""))
        except: return
        cur.execute("UPDATE deposits SET status='rejected' WHERE id=?", (did,)); conn.commit(); await q.message.reply_text("❌ Rejected"); return
    if data=="adm_users":
        cur.execute("SELECT COUNT(*) FROM users")
        try: await q.edit_message_text(f"👥 Total Users: {cur.fetchone()[0]}")
        except: await q.message.reply_text(f"👥 Total Users: {cur.fetchone()[0]}")
        return
    if data=="adm_stats":
        cur.execute("SELECT COUNT(*) FROM users"); u=cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM orders"); o=cur.fetchone()[0]
        try: await q.edit_message_text(f"📊 Stats\n👥 Users: {u}\n🧾 Orders: {o}")
        except: await q.message.reply_text(f"📊 Stats\n👥 Users: {u}\n🧾 Orders: {o}")
        return
    if data=="adm_broadcast":
        context.user_data["waiting_for"]="__broadcast"; await q.message.reply_text("📢 Broadcast মেসেজ পাঠান। সব ইউজারের কাছে যাবে।"); return
    if data.startswith("buy_"):
        try: pid=int(data.replace("buy_",""))
        except: return
        cur.execute("SELECT * FROM products WHERE id=?", (pid,)); p=cur.fetchone()
        if not p: return
        bal=get_balance(uid); stock=get_stock_count(pid); rate=float(get_set("rate"))
        txt=f"🧿 {p[1]}\n\n👑 {p[2]}$ / pcs (~{p[2]*rate:.2f}৳)\n🌼 Balance: {bal:.3f}$\n🟢 Stock: {stock}\n\n🖐️ কয়টা কিনবেন?\n(১টা → কোড চেক বাটন · ২+ → Excel + TOKEN CODE)"
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("1️⃣ 1", callback_data=f"qty_{pid}_1"), InlineKeyboardButton("2️⃣ 2", callback_data=f"qty_{pid}_2"), InlineKeyboardButton("3️⃣ 3", callback_data=f"qty_{pid}_3")],[InlineKeyboardButton("✅ 5", callback_data=f"qty_{pid}_5"), InlineKeyboardButton("🔝 10", callback_data=f"qty_{pid}_10")],[InlineKeyboardButton("❌ Back", callback_data="buy_list")]])
        try: await q.edit_message_text(txt, reply_markup=kb)
        except: await q.message.reply_text(txt, reply_markup=kb)
        return
    if data.startswith("qty_"):
        try: _, pid, qty = data.split("_"); pid=int(pid); qty=int(qty)
        except: return
        cur.execute("SELECT * FROM products WHERE id=?", (pid,)); p=cur.fetchone()
        if not p: return
        total=p[2]*qty; bal=get_balance(uid)
        if bal<total: await q.message.reply_text(f"Balance কম! লাগবে {total}$ আছে {bal:.3f}$"); return
        cur.execute("SELECT * FROM stocks WHERE product_id=? AND used=0 LIMIT ?", (pid, qty)); items=cur.fetchall()
        if len(items)<qty: await q.message.reply_text("Stock কম!"); return
        cur.execute("UPDATE users SET balance=balance-? WHERE user_id=?", (total, uid))
        details=[]
        for it in items:
            cur.execute("UPDATE stocks SET used=1 WHERE id=?", (it[0],)); details.append(it[2])
        cur.execute("INSERT INTO orders(user_id, product, qty, price, details) VALUES(?,?,?,?,?)", (uid, p[1], qty, total, "\n".join(details))); conn.commit()
        if qty==1:
            line=details[0]; email=line.split("|")[0] if "|" in line else line
            kb=InlineKeyboardMarkup([[InlineKeyboardButton("✉️ কোড চেক", callback_data=f"checkcode_{email}")],[InlineKeyboardButton("🔄 BUY AGAIN", callback_data="buy_again")],[InlineKeyboardButton("❌ Menu", callback_data="menu")]])
            await q.message.reply_text(f"🧿 Email: {email}\n\n➡️ Full line:\n{line}\n\n🔗 OTP / Code: নিচের কোড চেক চাপুন\n{get_set('delivery_note')}", reply_markup=kb)
        else:
            txt="🧾 আপনার অর্ডার:\n\n"+"\n".join(details)+"\n\n🔗 TOKEN CODE এর জন্য উপরের লাইনগুলা TOKEN CODE এ পাঠান।\n"+get_set("delivery_note")
            await q.message.reply_text(txt)
            kb=InlineKeyboardMarkup([[InlineKeyboardButton("🔄 BUY AGAIN", callback_data="buy_again")],[InlineKeyboardButton("❌ Menu", callback_data="menu")]])
            await q.message.reply_text("✅ অর্ডার সম্পন্ন!", reply_markup=kb)
        return
async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt=update.message.text.strip(); uid=update.effective_user.id
    if uid==ADMIN_ID and "waiting_for" in context.user_data:
        w=context.user_data.pop("waiting_for")
        if w=="__add_product":
            try: name, price = txt.split("|"); cur.execute("INSERT INTO products(name,price) VALUES(?,?)", (name.strip(), float(price))); conn.commit(); await update.message.reply_text(f"✅ Product যোগ হয়েছে: {name}"); return
            except: await update.message.reply_text("ভুল ফরমেট। নাম|দাম"); return
        if w.startswith("__stock_"):
            pid=int(w.replace("__stock_","")); lines=[l.strip() for l in txt.split("\n") if l.strip()]
            for l in lines: cur.execute("INSERT INTO stocks(product_id,data) VALUES(?,?)", (pid, l))
            conn.commit()
            cur.execute("SELECT name, price FROM products WHERE id=?", (pid,)); p=cur.fetchone()
            await update.message.reply_text(f"✅ {len(lines)} টা স্টক যোগ হয়েছে। সব ইউজারকে মেসেজ যাচ্ছে...")
            await notify_new_stock(context, p[0], p[1], len(lines)); return
        if w=="__broadcast":
            cur.execute("SELECT user_id FROM users WHERE banned=0")
            for (u,) in cur.fetchall():
                try: await context.bot.send_message(u, txt); await asyncio.sleep(0.05)
                except: pass
            await update.message.reply_text("✅ Broadcast পাঠানো হয়েছে।"); return
        set_set(w, txt); await update.message.reply_text(f"✅ {w} আপডেট: {txt}"); return
    if "|" in txt and "@" in txt and txt.count("|")>=1:
        parts=txt.split("|"); email=parts[0].strip(); token=parts[-1].strip()
        if "." in email and len(token)>5:
            cur.execute("INSERT OR REPLACE INTO user_tokens(user_id,email,token) VALUES(?,?,?)", (uid, email, token)); conn.commit()
            kb=InlineKeyboardMarkup([[InlineKeyboardButton("✉️ কোড চেক", callback_data=f"checkcode_{email}")],[InlineKeyboardButton("🔄 BUY AGAIN", callback_data="buy_again")],[InlineKeyboardButton("❌ Menu", callback_data="menu")]])
            await update.message.reply_text(f"✅ Token saved\n\n🧿 {email}\n\n🔗 নিচের কোড চেক চাপুন", reply_markup=kb); return
    if txt=="🛒 BUY PRODUCTS":
        cur.execute("SELECT * FROM products"); rows=cur.fetchall()
        if not rows: await update.message.reply_text("কোনো প্রোডাক্ট নাই।", reply_markup=main_kb()); return
        kb=InlineKeyboardMarkup([[InlineKeyboardButton(f"{r[1]} - {r[2]}$ | Stock: {get_stock_count(r[0])}", callback_data=f"buy_{r[0]}")] for r in rows])
        await update.message.reply_text("🛒 প্রোডাক্ট বেছে নিন:", reply_markup=kb); return
    if txt=="📧 ACTIVE GMAIL":
        await update.message.reply_text("📧 ACTIVE GMAIL\n\n🛒 BUY PRODUCTS থেকে Gmail কিনুন। কিনার পর কোড চেক করতে পারবেন।", reply_markup=main_kb()); return
    if txt=="🔗 TOKEN CODE":
        await update.message.reply_text("🔐 TOKEN CODE\n\nSend one line:\nemail|password|token\nor email|token", reply_markup=main_kb()); return
    if txt=="💲 DEPOSIT":
        await update.message.reply_text(f"💲 DEPOSIT\n\n⏰ Deposit সময়: {get_set('deposit_time')}\n💱 Rate: 1$ = {get_set('rate')}৳\n💰 Min: {get_set('min_deposit')}৳\n\n📱 bKash: {get_set('bkash')}\n📱 Nagad: {get_set('nagad')}\n📱 Rocket: {get_set('rocket')}\n🟡 Binance: {get_set('binance')}\n\nটাকা পাঠিয়ে TrxID পাঠান এইভাবে:\nbKash 100 TRX123", parse_mode="Markdown", reply_markup=main_kb()); return
    if txt=="🌼 BALANCE":
        await update.message.reply_text(f"🌼 Balance: {get_balance(uid):.3f}$\n~{get_balance(uid)*float(get_set('rate')):.0f}৳", reply_markup=main_kb()); return
    if txt=="🧾 ORDERS":
        cur.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 5", (uid,)); rows=cur.fetchall()
        if not rows: await update.message.reply_text("কোনো অর্ডার নাই।", reply_markup=main_kb()); return
        await update.message.reply_text("🧾 Last Orders:\n"+"\n".join([f"{r[2]} x{r[3]} - {r[4]}$" for r in rows]), reply_markup=main_kb()); return
    if txt=="🔗 REFERRAL":
        me=await context.bot.get_me(); await update.message.reply_text(f"🔗 Referral\n\nআপনার লিংক:\nhttps://t.me/{me.username}?start={uid}\n🎁 বোনাস: {get_set('referral_pct')}% (প্রথম Deposit এ)", reply_markup=main_kb()); return
    if txt=="✈️ SUPPORT":
        await update.message.reply_text(f"✈️ Support: {get_set('support')}", reply_markup=main_kb()); return
    parts=txt.split()
    if len(parts)>=3 and parts[0].lower() in ["bkash","nagad","rocket","binance"]:
        try:
            amt=float(parts[1]); cur.execute("INSERT INTO deposits(user_id,method,amount,trx) VALUES(?,?,?,?)", (uid, parts[0], amt, parts[2])); conn.commit()
            await update.message.reply_text("✅ Deposit Request পাঠানো হয়েছে। এডমিন Approve করলে Balance যোগ হবে।", reply_markup=main_kb())
            try: await context.bot.send_message(ADMIN_ID, f"💰 New Deposit: User {uid} {parts[0]} {amt}৳ Trx:{parts[2]}")
            except: pass
            return
        except: pass
    await update.message.reply_text("নিচের বাটন ব্যবহার করুন।", reply_markup=main_kb())
def main():
    app=ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    print("Bot Started")
    app.run_polling()
if __name__=="__main__": main()
