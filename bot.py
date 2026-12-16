import os, asyncio, threading, sqlite3
from flask import Flask
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, BotCommand
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

BOT_TOKEN = os.environ.get("BOT_TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))

app = Flask(__name__)
@app.route('/')
def home(): return "Bot Running!"
def run_flask(): app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))

conn = sqlite3.connect("shop.db", check_same_thread=False)
cur = conn.cursor()
cur.execute("CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, username TEXT, balance REAL DEFAULT 0, spent REAL DEFAULT 0, ref_by INTEGER, banned INTEGER DEFAULT 0)")
cur.execute("CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, price REAL, desc TEXT, parent INTEGER DEFAULT 0, active INTEGER DEFAULT 1)")
cur.execute("CREATE TABLE IF NOT EXISTS stock(id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER, item TEXT, sold INTEGER DEFAULT 0)")
cur.execute("CREATE TABLE IF NOT EXISTS deposits(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, method TEXT, amount REAL, trxid TEXT, photo TEXT, status TEXT DEFAULT 'pending')")
cur.execute("CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, product TEXT, item TEXT, price REAL)")
cur.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
cur.execute("CREATE TABLE IF NOT EXISTS admins(id INTEGER PRIMARY KEY)")
conn.commit()

def get_set(k, default):
    cur.execute("SELECT v FROM settings WHERE k=?", (k,)); r=cur.fetchone()
    return r[0] if r else default
def set_set(k,v):
    cur.execute("INSERT OR REPLACE INTO settings(k,v) VALUES (?,?)",(k,str(v))); conn.commit()
def RATE(): return float(get_set("rate","132"))
def BKASH(): return get_set("bkash","01700000000")
def NAGAD(): return get_set("nagad","01700000000")
def ROCKET(): return get_set("rocket","01700000000")
def BINANCE(): return get_set("binance","Binance ID")
def SUPPORT(): return get_set("support","@YourSupport")
def REF_PCT(): return float(get_set("ref_pct","5"))
def MIN_DEP(): return float(get_set("min_dep","20"))
def CHANNEL(): return get_set("channel","@YourChannel")
def CHANNEL_URL(): return get_set("channel_url","https://t.me/YourChannel")
def FORCE_JOIN(): return get_set("force_join","1")=="1"
def WELCOME(): return get_set("welcome","👋 Hello! নিচের মেনু থেকে সার্ভিস বেছে নিন")
def get_admins():
    cur.execute("SELECT id FROM admins"); return [r[0] for r in cur.fetchall()] + [ADMIN_ID]

def get_user(uid,name="",username=""):
    cur.execute("SELECT * FROM users WHERE id=?", (uid,)); r=cur.fetchone()
    if not r:
        cur.execute("INSERT INTO users(id,name,username) VALUES (?,?,?)",(uid,name,username)); conn.commit()
        return (uid,name,username,0,0,None,0)
    return r
def is_admin(uid): return uid in get_admins()

def main_kb():
    return ReplyKeyboardMarkup([[KeyboardButton("🛒 BUY PRODUCTS")],[KeyboardButton("💲 DEPOSIT"), KeyboardButton("🌟 BALANCE")],[KeyboardButton("🛍️ ORDERS"), KeyboardButton("🔗 REFERRAL")],[KeyboardButton("✈️ SUPPORT")]], resize_keyboard=True)

async def is_joined(bot, uid):
    if not FORCE_JOIN(): return True
    try:
        m=await bot.get_chat_member(CHANNEL(), uid)
        return m.status in ["member","administrator","creator"]
    except: return False

async def need_join(update, context):
    uid=update.effective_user.id
    if is_admin(uid): return False
    if await is_joined(context.bot, uid): return False
    kb=InlineKeyboardMarkup([[InlineKeyboardButton("📢 Join Channel",url=CHANNEL_URL())],[InlineKeyboardButton("✅ Joined - Check Again",callback_data="check_join")]])
    txt="⚠️ বট ব্যবহার করতে আগে চ্যানেলে Join করেন"
    if update.callback_query: await update.callback_query.edit_message_text(txt, reply_markup=kb)
    elif update.message: await update.message.reply_text(txt, reply_markup=kb)
    return True

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user=update.effective_user
    if await need_join(update, context): return
    u=get_user(user.id, user.first_name, user.username)
    if u[6]==1: await update.message.reply_text("❌ আপনি Ban হয়েছেন।"); return
    if context.args and context.args[0].startswith("ref"):
        try:
            rid=int(context.args[0].replace("ref_","").replace("ref",""))
            if rid!=user.id:
                cur.execute("UPDATE users SET ref_by=? WHERE id=? AND ref_by IS NULL",(rid,user.id)); conn.commit()
        except: pass
    await update.message.reply_text(f"{WELCOME()}\n\n🌟 Balance: {u[3]:.3f}$ · ~{u[3]*RATE():.0f}৳", reply_markup=main_kb())

async def show_buy(update: Update, context: ContextTypes.DEFAULT_TYPE, parent=0):
    uid=update.effective_user.id if update.message else update.callback_query.from_user.id
    u=get_user(uid)
    cur.execute("SELECT * FROM products WHERE parent=? AND active=1",(parent,)); rows=cur.fetchall()
    kb=[]
    for r in rows: kb.append([InlineKeyboardButton(f"{r[1]} - {r[2]}$",callback_data=f"cat_{r[0]}")])
    kb.append([InlineKeyboardButton("❌ Main Menu",callback_data="back")])
    txt=f"🛍️ Buy Products\nBalance: {u[3]:.3f}$"
    if update.callback_query: await update.callback_query.edit_message_text(txt, reply_markup=InlineKeyboardMarkup(kb))
    else: await update.message.reply_text(txt, reply_markup=InlineKeyboardMarkup(kb))

async def show_deposit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb=InlineKeyboardMarkup([[InlineKeyboardButton("🌸 bKash",callback_data="dep_bkash"),InlineKeyboardButton("🟠 Nagad",callback_data="dep_nagad")],[InlineKeyboardButton("🟣 Rocket",callback_data="dep_rocket"),InlineKeyboardButton("🟡 Binance",callback_data="dep_binance")],[InlineKeyboardButton("🔙 Back",callback_data="back")]])
    txt=f"💰 DEPOSIT\nRate: {RATE()} ৳ = 1 $\nMinimum: {MIN_DEP()} ৳"
    if update.callback_query: await update.callback_query.edit_message_text(txt, reply_markup=kb)
    else: await update.message.reply_text(txt, reply_markup=kb)

# --- ADMIN ---
async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): await update.message.reply_text("❌ Admin Only!"); return
    kb=InlineKeyboardMarkup([
        [InlineKeyboardButton("📦 Products",callback_data="adm_products")],
        [InlineKeyboardButton("➕ Add Product",callback_data="adm_addprod"),InlineKeyboardButton("📥 Add Stock",callback_data="adm_addstock")],
        [InlineKeyboardButton("👥 Users",callback_data="adm_users"),InlineKeyboardButton("💰 Deposit Requests",callback_data="adm_deps")],
        [InlineKeyboardButton("💸 Add Balance",callback_data="adm_addbal"),InlineKeyboardButton("📢 Broadcast",callback_data="adm_broadcast")],
        [InlineKeyboardButton("💳 Payment Numbers",callback_data="adm_payments")],
        [InlineKeyboardButton("📢 Channel Settings",callback_data="adm_channel")],
        [InlineKeyboardButton("⚙️ Settings: Rate / Support / Welcome",callback_data="adm_settings")],
        [InlineKeyboardButton("🛡️ Admins",callback_data="adm_admins"),InlineKeyboardButton("📊 Stats",callback_data="adm_stats")],
    ])
    cur.execute("SELECT COUNT(*) FROM users"); uc=cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM deposits WHERE status='pending'"); pc=cur.fetchone()[0]
    await update.message.reply_text(f"🛡️ ADMIN PANEL\n👥 Users: {uc}\n⏳ Pending: {pc}\n💱 Rate: {RATE()}\n📱 bKash: {BKASH()} | Nagad: {NAGAD()}\n📢 Channel: {CHANNEL()}", reply_markup=kb)

async def admin_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q=update.callback_query; await q.answer(); d=q.data
    if d=="adm_products":
        cur.execute("SELECT * FROM products WHERE parent=0"); rows=cur.fetchall()
        kb=[]
        for r in rows:
            cur.execute("SELECT COUNT(*) FROM stock WHERE product_id=? AND sold=0",(r[0],)); s=cur.fetchone()[0]
            kb.append([InlineKeyboardButton(f"{'✅' if r[4] else '❌'} {r[1]} | {r[2]}$ | Stock:{s}",callback_data=f"adm_prod_{r[0]}")])
        kb.append([InlineKeyboardButton("🔙 Admin",callback_data="adm_back")])
        await q.edit_message_text("📦 Products:", reply_markup=InlineKeyboardMarkup(kb))
    elif d.startswith("adm_prod_"):
        pid=int(d[9:]); cur.execute("SELECT * FROM products WHERE id=?",(pid,)); r=cur.fetchone()
        kb=[[InlineKeyboardButton("✏️ দাম Change",callback_data=f"adm_price_{pid}"),InlineKeyboardButton("👁️ Hide/Show",callback_data=f"adm_toggle_{pid}")],[InlineKeyboardButton("🗑️ Delete",callback_data=f"adm_delprod_{pid}")],[InlineKeyboardButton("🔙 Back",callback_data="adm_products")]]
        await q.edit_message_text(f"📦 {r[1]}\nPrice: {r[2]}$\nDesc: {r[3]}", reply_markup=InlineKeyboardMarkup(kb))
    elif d.startswith("adm_toggle_"):
        pid=int(d[11:]); cur.execute("UPDATE products SET active=1-active WHERE id=?",(pid,)); conn.commit(); await q.edit_message_text("✅ Hide/Show Change হইছে! /admin")
    elif d.startswith("adm_delprod_"):
        cur.execute("DELETE FROM products WHERE id=?",(int(d[12:]),)); conn.commit(); await q.edit_message_text("✅ Deleted! /admin")
    elif d=="adm_addprod":
        context.user_data["wait"]="addprod"; await q.edit_message_text("➕ Add Product\nএইভাবে পাঠান:\n`নাম|দাম|বিবরণ`\nCancel: /cancel")
    elif d=="adm_addstock":
        cur.execute("SELECT * FROM products"); rows=cur.fetchall()
        kb=[[InlineKeyboardButton(r[1],callback_data=f"adm_stock_{r[0]}")] for r in rows]
        await q.edit_message_text("📥 কোন প্রোডাক্টে Stock দিবেন?", reply_markup=InlineKeyboardMarkup(kb))
    elif d.startswith("adm_stock_"):
        context.user_data["wait"]=f"addstock_{d[10:]}"; await q.edit_message_text("📥 Stock পাঠান, এক লাইনে একটা করে:\nCancel: /cancel")
    elif d=="adm_users":
        cur.execute("SELECT * FROM users ORDER BY id DESC LIMIT 10"); rows=cur.fetchall()
        kb=[]
        for r in rows: kb.append([InlineKeyboardButton(f"{r[1]} | {r[3]:.2f}$ | {'🚫' if r[6] else '✅'}",callback_data=f"adm_user_{r[0]}")])
        kb.append([InlineKeyboardButton("🔙 Admin",callback_data="adm_back")])
        await q.edit_message_text("👥 Last 10 Users:", reply_markup=InlineKeyboardMarkup(kb))
    elif d.startswith("adm_user_"):
        uid=int(d[9:]); cur.execute("SELECT * FROM users WHERE id=?",(uid,)); r=cur.fetchone()
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("💸 + Balance",callback_data=f"adm_bal_{uid}"),InlineKeyboardButton("🚫 Ban/Unban",callback_data=f"adm_ban_{uid}")],[InlineKeyboardButton("🔙 Back",callback_data="adm_users")]])
        await q.edit_message_text(f"👤 {r[1]}\nID: {r[0]}\nBalance: {r[3]:.3f}$\nSpent: {r[4]:.3f}$", reply_markup=kb)
    elif d.startswith("adm_bal_"):
        context.user_data["wait"]=f"addbal_{d[8:]}"; await q.edit_message_text("💸 কত $ দিবেন? শুধু সংখ্যা:\nCancel: /cancel")
    elif d.startswith("adm_ban_"):
        uid=int(d[8:]); cur.execute("UPDATE users SET banned=1-banned WHERE id=?",(uid,)); conn.commit(); await q.edit_message_text("✅ Ban Status Change হইছে! /admin")
    elif d=="adm_deps":
        cur.execute("SELECT * FROM deposits WHERE status='pending'"); rows=cur.fetchall()
        if not rows: await q.edit_message_text("✅ কোনো Pending নাই।"); return
        kb=[]
        for r in rows: kb.append([InlineKeyboardButton(f"{r[2]} | {r[3]}৳ | {r[4]} | User:{r[1]}",callback_data=f"adm_dep_{r[0]}")])
        await q.edit_message_text("💰 Pending:", reply_markup=InlineKeyboardMarkup(kb))
    elif d.startswith("adm_dep_"):
        did=int(d[8:]); cur.execute("SELECT * FROM deposits WHERE id=?",(did,)); r=cur.fetchone()
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("✅ Approve",callback_data=f"adm_approve_{did}"),InlineKeyboardButton("❌ Reject",callback_data=f"adm_reject_{did}")]])
        await q.edit_message_text(f"💰 Deposit #{r[0]}\nUser: {r[1]}\nMethod: {r[2]}\nAmount: {r[3]}৳\nTrxID: {r[4]}", reply_markup=kb)
    elif d.startswith("adm_approve_"):
        did=int(d[12:]); cur.execute("SELECT * FROM deposits WHERE id=?",(did,)); r=cur.fetchone()
        usd=r[3]/RATE(); cur.execute("UPDATE deposits SET status='approved' WHERE id=?",(did,)); cur.execute("UPDATE users SET balance=balance+? WHERE id=?",(usd,r[1])); conn.commit()
        cur.execute("SELECT ref_by FROM users WHERE id=?",(r[1],)); ref=cur.fetchone()[0]
        if ref:
            cur.execute("SELECT COUNT(*) FROM deposits WHERE user_id=? AND status='approved'",(r[1],)); cnt=cur.fetchone()[0]
            if cnt==1:
                bonus=usd*REF_PCT()/100; cur.execute("UPDATE users SET balance=balance+? WHERE id=?",(bonus,ref)); conn.commit()
        await q.edit_message_text("✅ Approved!")
        try: await context.bot.send_message(r[1], f"✅ Deposit Approved! {usd:.3f}$ যোগ হইছে।")
        except: pass
    elif d.startswith("adm_reject_"):
        did=int(d[11:]); cur.execute("UPDATE deposits SET status='rejected' WHERE id=?",(did,)); conn.commit(); await q.edit_message_text("❌ Rejected!")
    elif d=="adm_addbal":
        context.user_data["wait"]="admin_addbal_input"; await q.edit_message_text("💸 এইভাবে পাঠান:\n`UserID|Amount`\nCancel: /cancel")
    elif d=="adm_broadcast":
        context.user_data["wait"]="broadcast"; await q.edit_message_text("📢 Broadcast মেসেজ লিখুন:\nCancel: /cancel")
    elif d=="adm_payments":
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("🌸 bKash",callback_data="adm_set_bkash"),InlineKeyboardButton("🟠 Nagad",callback_data="adm_set_nagad")],[InlineKeyboardButton("🟣 Rocket",callback_data="adm_set_rocket"),InlineKeyboardButton("🟡 Binance",callback_data="adm_set_binance")],[InlineKeyboardButton("💰 Min Deposit",callback_data="adm_set_mindep"),InlineKeyboardButton("💱 Rate",callback_data="adm_set_rate")],[InlineKeyboardButton("🔙 Admin",callback_data="adm_back")]])
        await q.edit_message_text(f"💳 Payment Numbers\nbKash: {BKASH()}\nNagad: {NAGAD()}\nRocket: {ROCKET()}\nBinance: {BINANCE()}\nMin: {MIN_DEP()} ৳\nRate: {RATE()}", reply_markup=kb)
    elif d=="adm_channel":
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("📢 Channel Username",callback_data="adm_set_channel"),InlineKeyboardButton("🔗 Channel Link",callback_data="adm_set_channel_url")],[InlineKeyboardButton("🔛 Force Join On/Off",callback_data="adm_toggle_join")],[InlineKeyboardButton("🔙 Admin",callback_data="adm_back")]])
        await q.edit_message_text(f"📢 Channel Settings\nChannel: {CHANNEL()}\nLink: {CHANNEL_URL()}\nForce Join: {'ON' if FORCE_JOIN() else 'OFF'}", reply_markup=kb)
    elif d=="adm_toggle_join":
        set_set("force_join","0" if FORCE_JOIN() else "1"); await q.edit_message_text(f"✅ Force Join এখন {'OFF' if not FORCE_JOIN() else 'ON'}! /admin")
    elif d=="adm_settings":
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("💱 Rate",callback_data="adm_set_rate"),InlineKeyboardButton("📞 Support",callback_data="adm_set_support")],[InlineKeyboardButton("🎁 Referral %",callback_data="adm_set_ref"),InlineKeyboardButton("👋 Welcome Msg",callback_data="adm_set_welcome")],[InlineKeyboardButton("🔙 Admin",callback_data="adm_back")]])
        await q.edit_message_text(f"⚙️ Settings\nRate: {RATE()}\nSupport: {SUPPORT()}\nReferral: {REF_PCT()}%\nWelcome: {WELCOME()}", reply_markup=kb)
    elif d=="adm_admins":
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("➕ Add Admin",callback_data="adm_add_admin")],[InlineKeyboardButton("🔙 Admin",callback_data="adm_back")]])
        await q.edit_message_text(f"🛡️ Admins: {get_admins()}", reply_markup=kb)
    elif d=="adm_stats":
        cur.execute("SELECT COUNT(*) FROM users"); uc=cur.fetchone()[0]
        cur.execute("SELECT SUM(balance) FROM users"); tb=cur.fetchone()[0] or 0
        cur.execute("SELECT COUNT(*) FROM orders"); oc=cur.fetchone()[0]
        cur.execute("SELECT SUM(amount) FROM deposits WHERE status='approved'"); td=cur.fetchone()[0] or 0
        await q.edit_message_text(f"📊 Stats\nUsers: {uc}\nTotal Balance: {tb:.2f}$\nOrders: {oc}\nDeposit Approved: {td:.2f}৳")
    elif d=="adm_back": await admin_cmd(update, context)
    elif d.startswith("adm_price_"):
        context.user_data["wait"]=f"price_{d[10:]}"; await q.edit_message_text("✏️ নতুন দাম লিখেন:\nCancel: /cancel")
    elif d=="adm_set_rate": context.user_data["wait"]="set_rate"; await q.edit_message_text("💱 নতুন Rate লিখেন:\nCancel: /cancel")
    elif d=="adm_set_bkash": context.user_data["wait"]="set_bkash"; await q.edit_message_text("📱 নতুন bKash Number:\nCancel: /cancel")
    elif d=="adm_set_nagad": context.user_data["wait"]="set_nagad"; await q.edit_message_text("📱 নতুন Nagad Number:\nCancel: /cancel")
    elif d=="adm_set_rocket": context.user_data["wait"]="set_rocket"; await q.edit_message_text("📱 নতুন Rocket Number:\nCancel: /cancel")
    elif d=="adm_set_binance": context.user_data["wait"]="set_binance"; await q.edit_message_text("🟡 নতুন Binance ID / Address:\nCancel: /cancel")
    elif d=="adm_set_mindep": context.user_data["wait"]="set_mindep"; await q.edit_message_text("💰 নতুন Min Deposit (৳):\nCancel: /cancel")
    elif d=="adm_set_support": context.user_data["wait"]="set_support"; await q.edit_message_text("📞 নতুন Support Username:\nCancel: /cancel")
    elif d=="adm_set_ref": context.user_data["wait"]="set_ref"; await q.edit_message_text("🎁 নতুন Referral %:\nCancel: /cancel")
    elif d=="adm_set_welcome": context.user_data["wait"]="set_welcome"; await q.edit_message_text("👋 নতুন Welcome মেসেজ লিখেন:\nCancel: /cancel")
    elif d=="adm_set_channel": context.user_data["wait"]="set_channel"; await q.edit_message_text("📢 নতুন Channel Username (যেমন @MyChannel):\nCancel: /cancel")
    elif d=="adm_set_channel_url": context.user_data["wait"]="set_channel_url"; await q.edit_message_text("🔗 নতুন Channel Link:\nCancel: /cancel")
    elif d=="adm_add_admin": context.user_data["wait"]="add_admin"; await q.edit_message_text("🛡️ নতুন Admin এর User ID লিখেন:\nCancel: /cancel")

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q=update.callback_query; await q.answer(); d=q.data
    if d=="check_join":
        if await is_joined(context.bot, q.from_user.id): await start(update, context)
        else: await q.edit_message_text("❌ এখনো Join করেন নাই!", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📢 Join Channel",url=CHANNEL_URL())],[InlineKeyboardButton("✅ Check Again",callback_data="check_join")]]))
        return
    if d.startswith("adm_"): await admin_cb(update, context); return
    if await need_join(update, context): return
    if d=="buy": await show_buy(update, context, 0)
    elif d=="deposit": await show_deposit(update, context)
    elif d=="back": await q.edit_message_text("🏠 Main Menu - নিচের মেনু থেকে বেছে নিন")
    elif d.startswith("cat_"):
        pid=int(d[4:]); cur.execute("SELECT * FROM products WHERE id=?",(pid,)); r=cur.fetchone()
        cur.execute("SELECT COUNT(*) FROM stock WHERE product_id=? AND sold=0",(pid,)); s=cur.fetchone()[0]
        kb=InlineKeyboardMarkup([[InlineKeyboardButton(f"✅ Buy Now - {r[2]}$ (Stock:{s})",callback_data=f"buy_{pid}")],[InlineKeyboardButton("🔙 Back",callback_data="buy")]])
        await q.edit_message_text(f"{r[3]}\nPrice: {r[2]}$\nStock: {s}", reply_markup=kb)
    elif d.startswith("buy_"):
        pid=int(d[4:]); cur.execute("SELECT * FROM products WHERE id=?",(pid,)); r=cur.fetchone()
        u=get_user(q.from_user.id)
        if u[3] < r[2]: await q.edit_message_text(f"❌ Balance কম!"); return
        cur.execute("SELECT * FROM stock WHERE product_id=? AND sold=0 LIMIT 1",(pid,)); st=cur.fetchone()
        if not st: await q.edit_message_text("❌ Stock শেষ!"); return
        cur.execute("UPDATE stock SET sold=1 WHERE id=?",(st[0],)); cur.execute("UPDATE users SET balance=balance-?, spent=spent+? WHERE id=?",(r[2],r[2],q.from_user.id)); cur.execute("INSERT INTO orders(user_id,product,item,price) VALUES (?,?,?,?)",(q.from_user.id,r[1],st[2],r[2])); conn.commit()
        await q.edit_message_text(f"✅ Order Done!\n{r[1]}\n📦 Item: `{st[2]}`")
    elif d.startswith("dep_"):
        m=d[4:].upper(); context.user_data["wait"]=f"deposit_amt_{m}"
        nums={"BKASH":BKASH(),"NAGAD":NAGAD(),"ROCKET":ROCKET(),"BINANCE":BINANCE()}
        await q.edit_message_text(f"💰 {m} — Deposit\nNumber: {nums.get(m)}\nRate: {RATE()} ৳ = 1 $\nMinimum: {MIN_DEP()} ৳\n\nAmount লিখুন:\nCancel: /cancel")
    elif d=="referral":
        u=get_user(q.from_user.id); cur.execute("SELECT COUNT(*) FROM users WHERE ref_by=?",(q.from_user.id,)); refs=cur.fetchone()[0]
        await q.edit_message_text(f"🎁 Referral\nLink: https://t.me/{context.bot.username}?start=ref_{u[0]}\nTotal: {refs}\nBonus: {REF_PCT()}% প্রথম deposit-এ", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back",callback_data="back")]]))

async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt=update.message.text or ""; wait=context.user_data.get("wait"); user=update.effective_user
    if txt=="🛒 BUY PRODUCTS": await show_buy(update, context, 0); return
    if txt=="💲 DEPOSIT": await show_deposit(update, context); return
    if txt=="🌟 BALANCE":
        u=get_user(user.id); await update.message.reply_text(f"🌟 Balance: {u[3]:.3f}$ · ~{u[3]*RATE():.0f}৳", reply_markup=main_kb()); return
    if txt=="🛍️ ORDERS":
        cur.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 5",(user.id,)); rows=cur.fetchall()
        await update.message.reply_text("🛍️ ORDERS\n" + ("\n".join([f"{r[2]} - {r[3]}" for r in rows]) if rows else "কোনো অর্ডার নেই।"), reply_markup=main_kb()); return
    if txt=="🔗 REFERRAL":
        u=get_user(user.id); await update.message.reply_text(f"🎁 Referral\nLink: https://t.me/{context.bot.username}?start=ref_{u[0]}", reply_markup=main_kb()); return
    if txt=="✈️ SUPPORT": await update.message.reply_text(f"✈️ Support: {SUPPORT()}", reply_markup=main_kb()); return
    if txt=="/cancel": context.user_data["wait"]=None; await update.message.reply_text("Cancelled ✅"); return
    if not wait: return
    # Admin settings
    mapping={"set_rate":"rate","set_bkash":"bkash","set_nagad":"nagad","set_rocket":"rocket","set_binance":"binance","set_mindep":"min_dep","set_support":"support","set_ref":"ref_pct","set_welcome":"welcome","set_channel":"channel","set_channel_url":"channel_url"}
    if wait in mapping and is_admin(user.id):
        set_set(mapping[wait],txt); await update.message.reply_text(f"✅ Change হইছে: {txt}"); context.user_data["wait"]=None; return
    if wait=="add_admin" and is_admin(user.id):
        try: cur.execute("INSERT OR IGNORE INTO admins(id) VALUES (?)",(int(txt),)); conn.commit(); await update.message.reply_text("✅ Admin Added!"); context.user_data["wait"]=None
        except: await update.message.reply_text("❌ শুধু ID দেন")
        return
    if wait=="addprod" and is_admin(user.id):
        try: n,p,ds=[x.strip() for x in txt.split("|")]; cur.execute("INSERT INTO products(name,price,desc,parent) VALUES (?,?,?,0)",(n,float(p),ds)); conn.commit(); await update.message.reply_text(f"✅ Product Added: {n}"); context.user_data["wait"]=None
        except: await update.message.reply_text("❌ ভুল! নাম|দাম|বিবরণ")
        return
    if wait.startswith("addstock_") and is_admin(user.id):
        pid=int(wait.split("_")[1]); lines=[l.strip() for l in txt.split("\n") if l.strip()]
        for l in lines: cur.execute("INSERT INTO stock(product_id,item) VALUES (?,?)",(pid,l))
        conn.commit(); await update.message.reply_text(f"✅ {len(lines)} টা Stock Added!"); context.user_data["wait"]=None; return
    if wait.startswith("addbal_") and is_admin(user.id):
        try: uid=int(wait.split("_")[1]); amt=float(txt); cur.execute("UPDATE users SET balance=balance+? WHERE id=?",(amt,uid)); conn.commit(); await update.message.reply_text(f"✅ {amt}$ Added!"); context.user_data["wait"]=None
        except: await update.message.reply_text("❌ শুধু সংখ্যা দেন")
        return
    if wait=="admin_addbal_input" and is_admin(user.id):
        try:
            uid, amt = [x.strip() for x in txt.split("|")]; cur.execute("UPDATE users SET balance=balance+? WHERE id=?", (float(amt), int(uid))); conn.commit(); await update.message.reply_text(f"✅ {amt}$ Added to {uid}"); context.user_data["wait"]=None
        except: await update.message.reply_text("❌ UserID|Amount")
        return
    if wait.startswith("price_") and is_admin(user.id):
        try: pid=int(wait.split("_")[1]); cur.execute("UPDATE products SET price=? WHERE id=?",(float(txt),pid)); conn.commit(); await update.message.reply_text("✅ দাম Change হইছে!"); context.user_data["wait"]=None
        except: await update.message.reply_text("❌ শুধু সংখ্যা দেন")
        return
    if wait=="broadcast" and is_admin(user.id):
        cur.execute("SELECT id FROM users"); rows=cur.fetchall(); ok=0
        for (uid,) in rows:
            try: await context.bot.send_message(uid, f"📢 {txt}"); ok+=1
            except: pass
        await update.message.reply_text(f"✅ {ok} জনকে পাঠানো হইছে!"); context.user_data["wait"]=None; return
    if wait.startswith("deposit_amt_"):
        m=wait.split("_")[2]
        try: amt=float(txt)
        except: await update.message.reply_text("❌ শুধু সংখ্যা দেন"); return
        if amt<MIN_DEP(): await update.message.reply_text(f"❌ Minimum {MIN_DEP()} ৳!"); return
        context.user_data["wait"]=f"deposit_proof_{m}_{amt}"
        await update.message.reply_text(f"✅ Amount: {amt} ৳\nScreenshot পাঠান, caption-এ TrxID লিখে দিন।")
        return

async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    wait=context.user_data.get("wait"); user=update.effective_user
    if wait and wait.startswith("deposit_proof_"):
        parts=wait.split("_"); m=parts[2]; amt=float(parts[3]); trx=(update.message.caption or "No TrxID").strip()
        photo=update.message.photo[-1].file_id
        cur.execute("INSERT INTO deposits(user_id,method,amount,trxid,photo) VALUES (?,?,?,?,?)",(user.id,m,amt,trx,photo)); conn.commit()
        await update.message.reply_text("✅ Deposit Request পাঠানো হইছে! Admin Approve করলেই Balance পাবেন।")
        try: await context.bot.send_message(ADMIN_ID, f"💰 New Deposit!\nUser: {user.id}\nMethod: {m}\nAmount: {amt}৳\nTrxID: {trx}")
        except: pass
        context.user_data["wait"]=None

async def post_init(app_bot):
    await app_bot.bot.set_my_commands([BotCommand("start","Open shop"),BotCommand("admin","Admin Panel")])

def main():
    threading.Thread(target=run_flask, daemon=True).start()
    loop=asyncio.new_event_loop(); asyncio.set_event_loop(loop)
    app_bot=Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app_bot.add_handler(CommandHandler("start", start))
    app_bot.add_handler(CommandHandler("admin", admin_cmd))
    app_bot.add_handler(CallbackQueryHandler(button_handler))
    app_bot.add_handler(MessageHandler(filters.PHOTO, photo_handler))
    app_bot.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    print("Bot Running..."); app_bot.run_polling()
if __name__=="__main__": main()
