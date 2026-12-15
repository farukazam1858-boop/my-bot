import os, asyncio, threading, sqlite3
from flask import Flask
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, BotCommand
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

BOT_TOKEN = os.environ.get("BOT_TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
CHANNEL = "@DGT_STR_SHOP_UPDATE"
CHANNEL_URL = "https://t.me/DGT_STR_SHOP_UPDATE"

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
conn.commit()

def get_set(k, default):
    cur.execute("SELECT v FROM settings WHERE k=?", (k,)); r=cur.fetchone()
    return r[0] if r else default
def set_set(k,v):
    cur.execute("INSERT OR REPLACE INTO settings(k,v) VALUES (?,?)",(k,str(v))); conn.commit()
def RATE(): return float(get_set("rate","132"))
def BKASH(): return get_set("bkash","01759286388")
def SUPPORT(): return get_set("support","@Faruk_Azam")
def REF_PCT(): return float(get_set("ref_pct","5"))

cur.execute("SELECT COUNT(*) FROM products")
if cur.fetchone()[0]==0:
    tops=[("VPN",1.20,"🛡️ Premium VPN"),("Proxy",1.00,"🌐 Premium Proxy"),("Trusted Mail",0.60,"📧 Trusted Mail"),("Other Domain Mail",0.80,"📧 Other Domain Mail"),("Recovery Added Mail",0.90,"📧 Recovery Added Mail"),("Gmail OTP",0.50,"📧 Gmail OTP - FB/IG 24H X/TT 6H"),("Outlook / Hotmail",0.80,"📧 Outlook / Hotmail"),("Outlook Domain",1.00,"🌐 Outlook Domain"),("Facebook ID",0.90,"📘 Facebook ID"),("Number",0.40,"☎️ Number")]
    for n,p,d in tops:
        cur.execute("INSERT INTO products(name,price,desc,parent) VALUES (?,?,?,0)",(n,p,d))
    conn.commit()
    cur.execute("SELECT id FROM products WHERE name='Gmail OTP'"); gid=cur.fetchone()[0]
    subs=[("Facebook Gmail",0.50,"📧 Facebook Gmail OTP"),("Instagram Gmail",0.50,"📧 Instagram Gmail OTP"),("X (Twitter) Gmail",0.50,"📧 X Twitter Gmail OTP"),("TikTok Gmail",0.50,"📧 TikTok Gmail OTP")]
    for n,p,d in subs:
        cur.execute("INSERT INTO products(name,price,desc,parent) VALUES (?,?,?,?)",(n,p,d,gid))
    conn.commit()

def get_user(uid,name="",username=""):
    cur.execute("SELECT * FROM users WHERE id=?", (uid,)); r=cur.fetchone()
    if not r:
        cur.execute("INSERT INTO users(id,name,username) VALUES (?,?,?)",(uid,name,username)); conn.commit()
        return (uid,name,username,0,0,None,0)
    if username and r[2]!=username:
        cur.execute("UPDATE users SET username=? WHERE id=?",(username,uid)); conn.commit()
    return r
def is_admin(uid): return uid==ADMIN_ID

def main_kb():
    return ReplyKeyboardMarkup([
        [KeyboardButton("🛒 BUY PRODUCTS")],
        [KeyboardButton("📧 ACTIVE GMAIL"), KeyboardButton("🔗 TOKEN CODE")],
        [KeyboardButton("💲 DEPOSIT"), KeyboardButton("🌟 BALANCE")],
        [KeyboardButton("🛍️ ORDERS"), KeyboardButton("🔗 REFERRAL")],
        [KeyboardButton("✈️ SUPPORT")],
    ], resize_keyboard=True)

async def is_joined(bot, uid):
    try:
        m=await bot.get_chat_member(CHANNEL, uid)
        return m.status in ["member","administrator","creator"]
    except: return False

async def need_join(update, context):
    uid=update.effective_user.id
    if is_admin(uid): return False
    if await is_joined(context.bot, uid): return False
    kb=InlineKeyboardMarkup([[InlineKeyboardButton("📢 Join Channel",url=CHANNEL_URL)],[InlineKeyboardButton("✅ Joined - Check Again",callback_data="check_join")]])
    txt="⚠️ বট ব্যবহার করতে আগে আমাদের Update Channel এ Join করেন\n\n👇 নিচে Join বাটনে চাপ দিন, তারপর Check Again দেন।"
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
            rid=int(context.args[0][4:] if context.args[0].startswith("ref_") else context.args[0][3:])
            if rid!=user.id:
                cur.execute("UPDATE users SET ref_by=? WHERE id=? AND ref_by IS NULL",(rid,user.id)); conn.commit()
        except: pass
    txt=f"🟣 OTP SHOP · PREMIUM\n──────────────────\n👋 Hello, {user.first_name}\n\n🌟 Balance: {u[3]:.3f}$ · ~{u[3]*RATE():.0f}৳\n🔥 Instant delivery · Auto refund\n✅ Gmail · Number · Outlook · VPN / Proxy\n\n👋 Choose a service from the menu below"
    await update.message.reply_text(txt, reply_markup=main_kb())

async def balance_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await need_join(update, context): return
    u=get_user(update.effective_user.id)
    await update.message.reply_text(f"🌟 Your Balance\n──────────────────\n💰 Available: {u[3]:.3f}$ · ~{u[3]*RATE():.0f}৳\n💸 Spent: {u[4]:.3f}$\n\n🖐️ Balance কম? DEPOSIT button চাপুন", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💲 DEPOSIT",callback_data="deposit")]]))
async def support_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE): await show_support(update, context)
async def show_support(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb=InlineKeyboardMarkup([[InlineKeyboardButton("✈️ CONTACT SUPPORT",url=f"https://t.me/{SUPPORT().replace('@','')}")],[InlineKeyboardButton("✍️ Write Message Here",callback_data="write_support")],[InlineKeyboardButton("❌ Back",callback_data="back")]])
    txt=f"✈️ SUPPORT\n──────────────────\nযেকোনো সমস্যায় message করুন —\nযত দ্রুত সম্ভব reply দেওয়া হবে।\n\n👨‍💼 Support:\n{SUPPORT()}"
    if update.callback_query: await update.callback_query.edit_message_text(txt, reply_markup=kb)
    else: await update.message.reply_text(txt, reply_markup=kb)

async def show_profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid=update.effective_user.id if update.message else update.callback_query.from_user.id
    u=get_user(uid)
    cur.execute("SELECT COUNT(*) FROM users WHERE ref_by=?",(uid,)); refs=cur.fetchone()[0]
    txt=f"👤 Your Account Profile\n──────────────────\n🆔 User ID: {u[0]}\n👤 Username: @{u[2] if u[2] else 'No Username'}\n💰 Account Balance: ৳{u[3]*RATE():.1f} (~${u[3]:.2f})\n🎁 Total Referral: {refs} জন\n🎁 Total Referral Bonus: ৳0.00"
    if update.callback_query: await update.callback_query.edit_message_text(txt, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back",callback_data="back")]]))
    else: await update.message.reply_text(txt)

async def show_buy(update: Update, context: ContextTypes.DEFAULT_TYPE, parent=0):
    uid=update.effective_user.id if update.message else update.callback_query.from_user.id
    u=get_user(uid)
    cur.execute("SELECT * FROM products WHERE parent=? AND active=1",(parent,)); rows=cur.fetchall()
    icons={"VPN":"🛡️","Proxy":"🌐","Trusted Mail":"📧","Other Domain Mail":"📧","Recovery Added Mail":"📧","Gmail OTP":"📧","Outlook / Hotmail":"📧","Outlook Domain":"🌐","Facebook ID":"📘","Number":"☎️","Facebook Gmail":"📘","Instagram Gmail":"📸","X (Twitter) Gmail":"✖️","TikTok Gmail":"🎵"}
    kb=[]
    for i in range(0,len(rows),2):
        row=[]
        for r in rows[i:i+2]:
            row.append(InlineKeyboardButton(f"{icons.get(r[1],'📦')} {r[1]}",callback_data=f"cat_{r[0]}"))
        kb.append(row)
    kb.append([InlineKeyboardButton("❌ Main Menu",callback_data="back")])
    if parent==0: title="🛍️ Buy Products"
    else:
        cur.execute("SELECT name FROM products WHERE id=?",(parent,)); title=f"📧 {cur.fetchone()[0]}"
    txt=f"{title}\n──────────────────\n🌟 Your balance: {u[3]:.3f}$\n👆 Tap a category to buy instantly\n\nSelect a category:"
    if update.callback_query: await update.callback_query.edit_message_text(txt, reply_markup=InlineKeyboardMarkup(kb))
    else: await update.message.reply_text(txt, reply_markup=InlineKeyboardMarkup(kb))

async def show_deposit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb=InlineKeyboardMarkup([[InlineKeyboardButton("🌸 bKash",callback_data="dep_bkash"),InlineKeyboardButton("🟠 Nagad",callback_data="dep_nagad")],[InlineKeyboardButton("🟣 Rocket",callback_data="dep_rocket"),InlineKeyboardButton("🟡 Binance",callback_data="dep_binance")],[InlineKeyboardButton("🔙 Back",callback_data="back")]])
    txt=f"💰 DEPOSIT — Add Balance\n──────────────────\n📱 Mobile Banking → Taka (৳)\n💲 Binance → USD ($)\n\n⏰ Minimum: bKash 20 ৳ · Nagad 20 ৳\n💱 Rate: {RATE():.1f} ৳ = 1 $\n\n🖐️ Payment method select করুন:"
    if update.callback_query: await update.callback_query.edit_message_text(txt, reply_markup=kb)
    else: await update.message.reply_text(txt, reply_markup=kb)

async def show_mailcode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb=InlineKeyboardMarkup([[InlineKeyboardButton("🔗 Open Mail Code by Website",url="https://t.me/")],[InlineKeyboardButton("‹ Back",callback_data="back")],[InlineKeyboardButton("❌ Cancel",callback_data="back")]])
    txt="📧 আপনার Mail এর Full Data এক লাইনে পাঠান, ঠিক যেভাবে কিনেছেন:\n\n`email|password|refresh_token|client_id`\n\n📌 একবারে একটা অ্যাকাউন্টের ডাটা দিন, ডাটার মাঝে `|` চিহ্নটা থাকতে হবে, আলাদা লাইন ভাঙবেন না।\n\nCancel: /cancel"
    context.user_data["wait"]="mailcode"
    if update.callback_query: await update.callback_query.edit_message_text(txt, reply_markup=kb)
    else: await update.message.reply_text(txt, reply_markup=kb)

async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): await update.message.reply_text("❌ Admin Only!"); return
    kb=InlineKeyboardMarkup([
        [InlineKeyboardButton("📦 Products / Categories",callback_data="adm_products")],
        [InlineKeyboardButton("➕ Add Product",callback_data="adm_addprod"),InlineKeyboardButton("📥 Add Stock",callback_data="adm_addstock")],
        [InlineKeyboardButton("👥 Users",callback_data="adm_users"),InlineKeyboardButton("💰 Deposit Requests",callback_data="adm_deps")],
        [InlineKeyboardButton("💸 Add Balance",callback_data="adm_addbal"),InlineKeyboardButton("📢 Broadcast",callback_data="adm_broadcast")],
        [InlineKeyboardButton("⚙️ Settings: Rate / bKash / Support",callback_data="adm_settings")],
        [InlineKeyboardButton("📊 Stats",callback_data="adm_stats")],
    ])
    cur.execute("SELECT COUNT(*) FROM users"); uc=cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM deposits WHERE status='pending'"); pc=cur.fetchone()[0]
    await update.message.reply_text(f"🛡️ ADMIN PANEL - DIGITAL STORE SHOP\n──────────────────\n\n👥 Users: {uc}\n⏳ Pending Deposit: {pc}\n💱 Rate: {RATE()} ৳\n📱 bKash: {BKASH()}\n📞 Support: {SUPPORT()}\n\nনিচ থেকে বেছে নিন:", reply_markup=kb)

async def admin_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q=update.callback_query; await q.answer(); d=q.data
    if d=="adm_products":
        cur.execute("SELECT * FROM products WHERE parent=0"); rows=cur.fetchall()
        kb=[]
        for r in rows:
            cur.execute("SELECT COUNT(*) FROM stock WHERE product_id=? AND sold=0",(r[0],)); s=cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM products WHERE parent=?",(r[0],)); sub=cur.fetchone()[0]
            kb.append([InlineKeyboardButton(f"{'✅' if r[4] else '❌'} {r[1]} | {r[2]}$ | Stock:{s} | Sub:{sub}",callback_data=f"adm_prod_{r[0]}")])
        kb.append([InlineKeyboardButton("🔙 Admin",callback_data="adm_back")])
        await q.edit_message_text("📦 Products / Categories - চাপ দিয়ে ভিতরে ঢুকুন:", reply_markup=InlineKeyboardMarkup(kb))
    elif d.startswith("adm_prod_"):
        pid=int(d[9:]); cur.execute("SELECT * FROM products WHERE id=?",(pid,)); r=cur.fetchone()
        cur.execute("SELECT * FROM products WHERE parent=?",(pid,)); subs=cur.fetchall()
        kb=[[InlineKeyboardButton("✏️ দাম Change",callback_data=f"adm_price_{pid}"),InlineKeyboardButton("🗑️ Delete",callback_data=f"adm_delprod_{pid}")],[InlineKeyboardButton("➕ Sub-Product যোগ",callback_data=f"adm_addsub_{pid}")]]
        for s in subs: kb.append([InlineKeyboardButton(f"↳ {s[1]} | {s[2]}$",callback_data=f"adm_prod_{s[0]}")])
        kb.append([InlineKeyboardButton("🔙 Back",callback_data="adm_products")])
        await q.edit_message_text(f"📦 {r[1]}\nPrice: {r[2]}$\nDesc: {r[3]}\nSub Products: {len(subs)}\n\nএইটার ভিতরে সবকিছু এখান থেকে চালাতে পারবেন।", reply_markup=InlineKeyboardMarkup(kb))
    elif d.startswith("adm_delprod_"):
        cur.execute("DELETE FROM products WHERE id=?",(int(d[12:]),)); conn.commit(); await q.edit_message_text("✅ Deleted! /admin দেন আবার")
    elif d.startswith("adm_addsub_"):
        context.user_data["wait"]=f"addsub_{d[11:]}"; await q.edit_message_text("➕ Sub-Product যোগ\n\nএইভাবে পাঠান:\n`নাম|দাম|বিবরণ`\nযেমন:\n`Facebook Gmail|0.50|Facebook Gmail OTP`\n\nCancel: /cancel")
    elif d=="adm_addprod":
        context.user_data["wait"]="addprod"; await q.edit_message_text("➕ Add Product\n\nএইভাবে পাঠান:\n`নাম|দাম|বিবরণ`\nযেমন:\n`Gmail OTP|0.50|Fresh Gmail`\n\nCancel: /cancel")
    elif d=="adm_addstock":
        cur.execute("SELECT * FROM products"); rows=cur.fetchall()
        kb=[[InlineKeyboardButton(r[1],callback_data=f"adm_stock_{r[0]}")] for r in rows]
        await q.edit_message_text("📥 কোন প্রোডাক্টে Stock দিবেন?", reply_markup=InlineKeyboardMarkup(kb))
    elif d.startswith("adm_stock_"):
        context.user_data["wait"]=f"addstock_{d[10:]}"; await q.edit_message_text("📥 Stock পাঠান, এক লাইনে একটা করে:\n`mail|pass`\n\nCancel: /cancel")
    elif d=="adm_users":
        cur.execute("SELECT * FROM users ORDER BY id DESC LIMIT 10"); rows=cur.fetchall()
        kb=[]
        for r in rows: kb.append([InlineKeyboardButton(f"{r[1]} | {r[3]:.2f}$ | {'🚫' if r[6] else '✅'}",callback_data=f"adm_user_{r[0]}")])
        kb.append([InlineKeyboardButton("🔙 Admin",callback_data="adm_back")])
        await q.edit_message_text("👥 Last 10 Users:", reply_markup=InlineKeyboardMarkup(kb))
    elif d.startswith("adm_user_"):
        uid=int(d[9:]); cur.execute("SELECT * FROM users WHERE id=?",(uid,)); r=cur.fetchone()
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("💸 + Balance",callback_data=f"adm_bal_{uid}"),InlineKeyboardButton("🚫 Ban/Unban",callback_data=f"adm_ban_{uid}")],[InlineKeyboardButton("🔙 Back",callback_data="adm_users")]])
        await q.edit_message_text(f"👤 {r[1]}\nID: {r[0]}\nBalance: {r[3]:.3f}$\nSpent: {r[4]:.3f}$\nBanned: {r[6]}", reply_markup=kb)
    elif d.startswith("adm_bal_"):
        context.user_data["wait"]=f"addbal_{d[8:]}"; await q.edit_message_text("💸 কত $ দিবেন? শুধু সংখ্যা লিখেন:\nযেমন: `5`\nCancel: /cancel")
    elif d.startswith("adm_ban_"):
        uid=int(d[8:]); cur.execute("UPDATE users SET banned=1-banned WHERE id=?",(uid,)); conn.commit(); await q.edit_message_text("✅ Ban Status Change হইছে! /admin")
    elif d=="adm_deps":
        cur.execute("SELECT * FROM deposits WHERE status='pending'"); rows=cur.fetchall()
        if not rows: await q.edit_message_text("✅ কোনো Pending Deposit নাই।"); return
        kb=[]
        for r in rows: kb.append([InlineKeyboardButton(f"{r[2]} | {r[3]}৳ | {r[4]} | User:{r[1]}",callback_data=f"adm_dep_{r[0]}")])
        await q.edit_message_text("💰 Pending Deposits:", reply_markup=InlineKeyboardMarkup(kb))
    elif d.startswith("adm_dep_"):
        did=int(d[8:]); cur.execute("SELECT * FROM deposits WHERE id=?",(did,)); r=cur.fetchone()
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("✅ Approve",callback_data=f"adm_approve_{did}"),InlineKeyboardButton("❌ Reject",callback_data=f"adm_reject_{did}")]])
        await q.edit_message_text(f"💰 Deposit #{r[0]}\nUser: {r[1]}\nMethod: {r[2]}\nAmount: {r[3]}৳\nTrxID: {r[4]}\nPhoto: {'Yes' if r[5] else 'No'}", reply_markup=kb)
    elif d.startswith("adm_approve_"):
        did=int(d[12:]); cur.execute("SELECT * FROM deposits WHERE id=?",(did,)); r=cur.fetchone()
        usd=r[3]/RATE()
        cur.execute("UPDATE deposits SET status='approved' WHERE id=?",(did,)); cur.execute("UPDATE users SET balance=balance+? WHERE id=?",(usd,r[1])); conn.commit()
        cur.execute("SELECT ref_by FROM users WHERE id=?",(r[1],)); ref=cur.fetchone()[0]
        if ref:
            cur.execute("SELECT COUNT(*) FROM deposits WHERE user_id=? AND status='approved'",(r[1],)); cnt=cur.fetchone()[0]
            if cnt==1:
                bonus=usd*REF_PCT()/100
                cur.execute("UPDATE users SET balance=balance+? WHERE id=?",(bonus,ref)); conn.commit()
                try: await context.bot.send_message(ref, f"🎁 Referral Bonus!\nআপনার বন্ধুর প্রথম Deposit থেকে {bonus:.3f}$ Bonus পাইছেন!")
                except: pass
        await q.edit_message_text("✅ Approved! Balance যোগ হয়ে গেছে।")
        try: await context.bot.send_message(r[1], f"✅ Deposit Approved!\n──────────────────\n💰 Amount: {r[3]} ৳\n💱 Balance যোগ হইছে: {usd:.3f}$ (~{r[3]}৳)\n🌟 এখন Buy করতে পারবেন।\n\nধন্যবাদ ❤️\n— DIGITAL STORE SHOP")
        except: pass
    elif d.startswith("adm_reject_"):
        did=int(d[11:]); cur.execute("SELECT * FROM deposits WHERE id=?",(did,)); r=cur.fetchone()
        cur.execute("UPDATE deposits SET status='rejected' WHERE id=?",(did,)); conn.commit(); await q.edit_message_text("❌ Rejected!")
        try: await context.bot.send_message(r[1], f"❌ Deposit Rejected!\n──────────────────\n💰 Amount: {r[3]} ৳\n📝 TrxID: {r[4]}\n\n📞 ভুল TrxID / Screenshot হলে Support এ মেসেজ করেন:\n{SUPPORT()}\n\nআবার সঠিকভাবে চেষ্টা করেন।")
        except: pass
    elif d=="adm_addbal":
        context.user_data["wait"]="admin_addbal_input"; await q.edit_message_text("💸 Add Balance\n\nএইভাবে পাঠান:\n`UserID|Amount`\nযেমন:\n`7123456789|5`\n\nCancel: /cancel")
    elif d=="adm_broadcast":
        context.user_data["wait"]="broadcast"; await q.edit_message_text("📢 Broadcast মেসেজটা লিখে পাঠান। সব ইউজার পাবে।\nCancel: /cancel")
    elif d=="adm_settings":
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("💱 Rate Change",callback_data="adm_set_rate"),InlineKeyboardButton("📱 bKash Number",callback_data="adm_set_bkash")],[InlineKeyboardButton("📞 Support Username",callback_data="adm_set_support"),InlineKeyboardButton("🎁 Referral %",callback_data="adm_set_ref")],[InlineKeyboardButton("🔙 Admin",callback_data="adm_back")]])
        await q.edit_message_text(f"⚙️ Settings\n\n💱 Rate: {RATE()} ৳ = 1 $\n📱 bKash: {BKASH()}\n📞 Support: {SUPPORT()}\n🎁 Referral: {REF_PCT()}%", reply_markup=kb)
    elif d=="adm_set_rate": context.user_data["wait"]="set_rate"; await q.edit_message_text("💱 নতুন Rate লিখেন (যেমন: 132)\nCancel: /cancel")
    elif d=="adm_set_bkash": context.user_data["wait"]="set_bkash"; await q.edit_message_text("📱 নতুন bKash Number লিখেন\nCancel: /cancel")
    elif d=="adm_set_support": context.user_data["wait"]="set_support"; await q.edit_message_text("📞 নতুন Support Username লিখেন (যেমন: @Faruk_Azam)\nCancel: /cancel")
    elif d=="adm_set_ref": context.user_data["wait"]="set_ref"; await q.edit_message_text("🎁 নতুন Referral % লিখেন (যেমন: 5)\nCancel: /cancel")
    elif d=="adm_stats":
        cur.execute("SELECT COUNT(*) FROM users"); uc=cur.fetchone()[0]
        cur.execute("SELECT SUM(balance) FROM users"); tb=cur.fetchone()[0] or 0
        cur.execute("SELECT COUNT(*) FROM orders"); oc=cur.fetchone()[0]
        cur.execute("SELECT SUM(amount) FROM deposits WHERE status='approved'"); td=cur.fetchone()[0] or 0
        await q.edit_message_text(f"📊 Stats\n\n👥 Users: {uc}\n💰 Total Balance: {tb:.2f}$\n🛍️ Total Orders: {oc}\n💸 Total Deposit Approved: {td:.2f}৳")
    elif d=="adm_back": await admin_cmd(update, context)
    elif d.startswith("adm_price_"):
        context.user_data["wait"]=f"price_{d[10:]}"; await q.edit_message_text("✏️ নতুন দাম লিখেন, শুধু সংখ্যা:\nযেমন: `0.80`")

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q=update.callback_query; await q.answer(); d=q.data
    if d=="check_join":
        if await is_joined(context.bot, q.from_user.id): await start(update, context)
        else: await q.edit_message_text("❌ এখনো Join করেন নাই! আগে Join করেন।", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📢 Join Channel",url=CHANNEL_URL)],[InlineKeyboardButton("✅ Joined - Check Again",callback_data="check_join")]]))
        return
    if d.startswith("adm_"): await admin_cb(update, context); return
    if await need_join(update, context): return
    if d=="buy": await show_buy(update, context, 0)
    elif d=="cat_gmail":
        cur.execute("SELECT id FROM products WHERE name='Gmail OTP'"); r=cur.fetchone()
        if r: await show_buy(update, context, r[0])
        else: await show_buy(update, context, 0)
    elif d=="deposit": await show_deposit(update, context)
    elif d=="balance":
        u=get_user(q.from_user.id); await q.edit_message_text(f"🌟 Your Balance\n──────────────────\n💰 Available: {u[3]:.3f}$ · ~{u[3]*RATE():.0f}৳\n💸 Spent: {u[4]:.3f}$\n\n🖐️ Balance কম? DEPOSIT button চাপুন", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💲 DEPOSIT",callback_data="deposit")]]))
    elif d=="support": await show_support(update, context)
    elif d=="profile": await show_profile(update, context)
    elif d=="mailcode": await show_mailcode(update, context)
    elif d=="referral":
        u=get_user(q.from_user.id); cur.execute("SELECT COUNT(*) FROM users WHERE ref_by=?",(q.from_user.id,)); refs=cur.fetchone()[0]
        await q.edit_message_text(f"🎁 Referral Program\n──────────────────\n🔗 Your referral link:\nhttps://t.me/{context.bot.username}?start=ref_{u[0]}\n\n👥 Total referrals: {refs}\n🎁 Bonus: {REF_PCT()}% — শুধু বন্ধুর প্রথম deposit-এ\n\nLink share করুন → বন্ধু প্রথম deposit করলেই bonus পাবেন। পরের deposit-এ bonus নেই।", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔗 Share link",url=f"https://t.me/share/url?url=https://t.me/{context.bot.username}?start=ref_{u[0]}")],[InlineKeyboardButton("🔙 Back",callback_data="back")]]))
    elif d=="orders":
        cur.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 5",(q.from_user.id,)); rows=cur.fetchall()
        txt="🛍️ ORDERS\n" + ("\n".join([f"{r[2]} - {r[3]}" for r in rows]) if rows else "কোনো অর্ডার নেই।")
        await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back",callback_data="back")]]))
    elif d.startswith("cat_"):
        pid=int(d[4:]); cur.execute("SELECT * FROM products WHERE id=?",(pid,)); r=cur.fetchone()
        cur.execute("SELECT COUNT(*) FROM products WHERE parent=? AND active=1",(pid,)); has_child=cur.fetchone()[0]
        if has_child>0:
            u=get_user(q.from_user.id)
            cur.execute("SELECT * FROM products WHERE parent=? AND active=1",(pid,)); subs=cur.fetchall()
            kb=[]
            for s in subs: kb.append([InlineKeyboardButton(f"📧 {s[1]} - {s[2]}$",callback_data=f"cat_{s[0]}")])
            kb.append([InlineKeyboardButton("🔙 Back",callback_data="buy")])
            await q.edit_message_text(f"📧 GMAIL\n──────────────────\n🕐 FB/IG 24H · X/TT 6H · MULTI-CODE\n· CHOOSE SERVICE:\n\nBalance: {u[3]:.3f}$", reply_markup=InlineKeyboardMarkup(kb))
            return
        cur.execute("SELECT COUNT(*) FROM stock WHERE product_id=? AND sold=0",(pid,)); s=cur.fetchone()[0]
        kb=InlineKeyboardMarkup([[InlineKeyboardButton(f"✅ Buy Now - {r[2]}$ (Stock:{s})",callback_data=f"buy_{pid}")],[InlineKeyboardButton("🔙 Back",callback_data="buy")]])
        await q.edit_message_text(f"{r[3]}\n\nPrice: {r[2]}$\nStock: {s}", reply_markup=kb)
    elif d.startswith("buy_"):
        pid=int(d[4:]); cur.execute("SELECT * FROM products WHERE id=?",(pid,)); r=cur.fetchone()
        u=get_user(q.from_user.id)
        if u[3] < r[2]: await q.edit_message_text(f"❌ Balance কম! Balance: {u[3]:.3f}$ | লাগবে: {r[2]}$", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💲 Deposit",callback_data="deposit")]])); return
        cur.execute("SELECT * FROM stock WHERE product_id=? AND sold=0 LIMIT 1",(pid,)); st=cur.fetchone()
        if not st: await q.edit_message_text("❌ Stock শেষ! Admin কে জানান।"); return
        cur.execute("UPDATE stock SET sold=1 WHERE id=?",(st[0],)); cur.execute("UPDATE users SET balance=balance-?, spent=spent+? WHERE id=?",(r[2],r[2],q.from_user.id)); cur.execute("INSERT INTO orders(user_id,product,item,price) VALUES (?,?,?,?)",(q.from_user.id,r[1],st[2],r[2])); conn.commit()
        await q.edit_message_text(f"✅ Order Done!\n\n{r[1]}\n📦 Item: `{st[2]}`\n💰 বাকি Balance: {u[3]-r[2]:.3f}$")
    elif d.startswith("dep_"):
        m=d[4:].upper(); context.user_data["wait"]=f"deposit_amt_{m}"
        if m=="BINANCE":
            await q.edit_message_text(f"💰 {m} — Deposit\n\nRate: {RATE():.1f} ৳ = 1 $\nMinimum: 1 $\n\n🖐️ এবার amount লিখুন (যেমন: 1)\n\nCancel: /cancel")
        else:
            await q.edit_message_text(f"💰 {m} — Deposit\n──────────────────\n📱 Number: {BKASH() if m=='BKASH' else 'Admin থেকে নিন'}\n💱 Rate: {RATE():.1f} ৳ = 1 $\n⏰ Minimum: 20 ৳ (শুধু টাকা — USDT / $ নয়)\n\n🖐️ এবার amount লিখুন (যেমন: 50)\n\nCancel: /cancel")
    elif d=="write_support": context.user_data["wait"]="support"; await q.edit_message_text("✍️ মেসেজ লিখে পাঠান।\nCancel: /cancel")
    elif d=="back": await q.edit_message_text("🟣 DIGITAL STORE SHOP\n\nনিচের মেনু থেকে বেছে নিন:")

async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt=update.message.text or ""; wait=context.user_data.get("wait"); user=update.effective_user
    if txt=="🛒 BUY PRODUCTS": await show_buy(update, context, 0); return
    if txt=="📧 ACTIVE GMAIL":
        cur.execute("SELECT id FROM products WHERE name='Gmail OTP'"); r=cur.fetchone()
        if r: await show_buy(update, context, r[0])
        else: await show_buy(update, context, 0)
        return
    if txt=="🔗 TOKEN CODE": await show_mailcode(update, context); return
    if txt=="💲 DEPOSIT": await show_deposit(update, context); return
    if txt=="🌟 BALANCE":
        u=get_user(user.id); await update.message.reply_text(f"🌟 Your Balance\n──────────────────\n💰 Available: {u[3]:.3f}$ · ~{u[3]*RATE():.0f}৳\n💸 Spent: {u[4]:.3f}$", reply_markup=main_kb()); return
    if txt=="🛍️ ORDERS":
        cur.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 5",(user.id,)); rows=cur.fetchall()
        t="🛍️ ORDERS\n" + ("\n".join([f"{r[2]} - {r[3]}" for r in rows]) if rows else "কোনো অর্ডার নেই।")
        await update.message.reply_text(t, reply_markup=main_kb()); return
    if txt=="🔗 REFERRAL":
        u=get_user(user.id); cur.execute("SELECT COUNT(*) FROM users WHERE ref_by=?",(user.id,)); refs=cur.fetchone()[0]
        await update.message.reply_text(f"🎁 Referral\nLink:\nhttps://t.me/{context.bot.username}?start=ref_{u[0]}\n\n👥 Total: {refs}\n🎁 Bonus: {REF_PCT()}% প্রথম deposit-এ", reply_markup=main_kb()); return
    if txt=="✈️ SUPPORT": await show_support(update, context); return
    if txt=="🛍️ All Services": await show_buy(update, context, 0); return
    if txt=="🏦 Deposit": await show_deposit(update, context); return
    if txt=="👤 Profile": await show_profile(update, context); return
    if txt=="📞 Support": await show_support(update, context); return
    if txt=="🔗 Get Code": await show_mailcode(update, context); return
    if txt=="🔄 Restart Bot": await start(update, context); return
    if txt=="🎁 Referral":
        u=get_user(user.id); await update.message.reply_text(f"🎁 Referral\nLink:\nhttps://t.me/{context.bot.username}?start=ref_{u[0]}"); return
    if txt=="/cancel": context.user_data["wait"]=None; await update.message.reply_text("Cancelled ✅"); return
    if not wait: return
    if wait=="set_rate" and is_admin(user.id): set_set("rate",txt); await update.message.reply_text(f"✅ Rate Change হইছে: {txt} ৳"); context.user_data["wait"]=None; return
    if wait=="set_bkash" and is_admin(user.id): set_set("bkash",txt); await update.message.reply_text(f"✅ bKash Number Change হইছে: {txt}"); context.user_data["wait"]=None; return
    if wait=="set_support" and is_admin(user.id): set_set("support",txt); await update.message.reply_text(f"✅ Support Change হইছে: {txt}"); context.user_data["wait"]=None; return
    if wait=="set_ref" and is_admin(user.id): set_set("ref_pct",txt); await update.message.reply_text(f"✅ Referral % Change হইছে: {txt}%"); context.user_data["wait"]=None; return
    if wait=="addprod" and is_admin(user.id):
        try: n,p,ds=[x.strip() for x in txt.split("|")]; cur.execute("INSERT INTO products(name,price,desc,parent) VALUES (?,?,?,0)",(n,float(p),ds)); conn.commit(); await update.message.reply_text(f"✅ Product Added: {n}"); context.user_data["wait"]=None
        except: await update.message.reply_text("❌ ভুল! এইভাবে: নাম|দাম|বিবরণ")
        return
    if wait.startswith("addsub_") and is_admin(user.id):
        try: pid=int(wait.split("_")[1]); n,p,ds=[x.strip() for x in txt.split("|")]; cur.execute("INSERT INTO products(name,price,desc,parent) VALUES (?,?,?,?)",(n,float(p),ds,pid)); conn.commit(); await update.message.reply_text(f"✅ Sub-Product Added: {n}"); context.user_data["wait"]=None
        except: await update.message.reply_text("❌ ভুল! নাম|দাম|বিবরণ")
        return
    if wait.startswith("addstock_") and is_admin(user.id):
        pid=int(wait.split("_")[1]); lines=[l.strip() for l in txt.split("\n") if l.strip()]
        for l in lines: cur.execute("INSERT INTO stock(product_id,item) VALUES (?,?)",(pid,l))
        conn.commit(); await update.message.reply_text(f"✅ {len(lines)} টা Stock Added!"); context.user_data["wait"]=None; return
    if wait.startswith("addbal_") and is_admin(user.id):
        try: uid=int(wait.split("_")[1]); amt=float(txt); cur.execute("UPDATE users SET balance=balance+? WHERE id=?",(amt,uid)); conn.commit(); await update.message.reply_text(f"✅ {amt}$ Added!"); await context.bot.send_message(uid,f"✅ Balance এ {amt}$ যোগ হইছে!"); context.user_data["wait"]=None
        except: await update.message.reply_text("❌ শুধু সংখ্যা দেন")
        return
    if wait=="admin_addbal_input" and is_admin(user.id):
        try:
            uid, amt = [x.strip() for x in txt.split("|")]
            cur.execute("UPDATE users SET balance=balance+? WHERE id=?", (float(amt), int(uid))); conn.commit()
            await update.message.reply_text(f"✅ {amt}$ Added to {uid}")
            try: await context.bot.send_message(int(uid), f"✅ Balance এ {amt}$ যোগ হইছে!")
            except: pass
            context.user_data["wait"]=None
        except: await update.message.reply_text("❌ এইভাবে দেন: UserID|Amount")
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
        await update.message.reply_text(f"✅ {ok} জনকে Broadcast পাঠানো হইছে!"); context.user_data["wait"]=None; return
    if wait.startswith("deposit_amt_"):
        m=wait.split("_")[2]
        try: amt=float(txt)
        except: await update.message.reply_text("❌ শুধু সংখ্যা দেন, যেমন: 50"); return
        if m!="BINANCE" and amt<20: await update.message.reply_text("❌ Minimum 20 ৳ দিতে হবে!"); return
        context.user_data["wait"]=f"deposit_proof_{m}_{amt}"
        await update.message.reply_text(f"✅ Amount: {amt} ৳\n📱 Number: {BKASH() if m!='BINANCE' else 'Binance'}\n\n✉️ Send Money করে payment-এর screenshot পাঠান, caption-এ TrxID লিখে দিন।\n\nযেমন caption: `9HX123ABC`")
        return
    if wait=="mailcode":
        parts=[x.strip() for x in txt.split("|")]
        if len(parts)>=4:
            await update.message.reply_text(f"✅ Mail Code Received!\n\n📧 Email: {parts[0]}\n🔑 Code Generate হচ্ছে...")
            try: await context.bot.send_message(ADMIN_ID, f"📧 New Mail Code Request\nUser: {user.id} @{user.username}\nData: {txt}")
            except: pass
        else: await update.message.reply_text("❌ ভুল ফরম্যাট! এইভাবে দেন:\n`email|password|refresh_token|client_id`"); return
        context.user_data["wait"]=None; return
    if wait=="support":
        await update.message.reply_text("✅ মেসেজ Admin কে পাঠানো হইছে.")
        try: await context.bot.send_message(ADMIN_ID, f"📩 Support {user.first_name} ({user.id}):\n{txt}")
        except: pass
        context.user_data["wait"]=None; return

async def photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    wait=context.user_data.get("wait"); user=update.effective_user
    if wait and wait.startswith("deposit_proof_"):
        parts=wait.split("_"); m=parts[2]; amt=float(parts[3]); trx=(update.message.caption or "No TrxID").strip()
        photo=update.message.photo[-1].file_id
        cur.execute("INSERT INTO deposits(user_id,method,amount,trxid,photo) VALUES (?,?,?,?,?)",(user.id,m,amt,trx,photo)); conn.commit()
        await update.message.reply_text("✅ Deposit Request পাঠানো হইছে! Admin Approve করলেই Balance পাবেন।")
        try: await context.bot.send_message(ADMIN_ID, f"💰 New Deposit!\nUser: {user.id}\nMethod: {m}\nAmount: {amt}৳\nTrxID: {trx}\n/admin -> Deposit Requests থেকে Approve করেন।")
        except: pass
        context.user_data["wait"]=None

async def post_init(app_bot):
    await app_bot.bot.set_my_commands([BotCommand("start","Open shop / main menu"),BotCommand("balance","My balance"),BotCommand("support","Support")])

def main():
    threading.Thread(target=run_flask, daemon=True).start()
    loop=asyncio.new_event_loop(); asyncio.set_event_loop(loop)
    app_bot=Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app_bot.add_handler(CommandHandler("start", start))
    app_bot.add_handler(CommandHandler("admin", admin_cmd))
    app_bot.add_handler(CommandHandler("balance", balance_cmd))
    app_bot.add_handler(CommandHandler("support", support_cmd))
    app_bot.add_handler(CallbackQueryHandler(button_handler))
    app_bot.add_handler(MessageHandler(filters.PHOTO, photo_handler))
    app_bot.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    print("Bot Running..."); app_bot.run_polling()
if __name__=="__main__": main()
