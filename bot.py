import os, asyncio, threading, sqlite3
from flask import Flask
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, BotCommand
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

BOT_TOKEN = os.environ.get("BOT_TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
SUPPORT_USER = "@Faruk_Azam"

app = Flask(__name__)
@app.route('/')
def home(): return "Bot Running!"
def run_flask(): app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))

conn = sqlite3.connect("shop.db", check_same_thread=False)
cur = conn.cursor()
cur.execute("CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, balance REAL DEFAULT 0, ref_by INTEGER, banned INTEGER DEFAULT 0)")
cur.execute("CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, price REAL, desc TEXT, active INTEGER DEFAULT 1)")
cur.execute("CREATE TABLE IF NOT EXISTS stock(id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER, item TEXT, sold INTEGER DEFAULT 0)")
cur.execute("CREATE TABLE IF NOT EXISTS deposits(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, method TEXT, amount REAL, trxid TEXT, status TEXT DEFAULT 'pending')")
cur.execute("CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, product TEXT, item TEXT, price REAL)")
conn.commit()

cur.execute("SELECT COUNT(*) FROM products")
if cur.fetchone()[0]==0:
    defaults=[("Gmail OTP",0.50,"✅ Gmail OTP - Fresh Gmail"),("Proxy / VPN",1.20,"🛡️ Premium Proxy / VPN"),("Outlook / Hotmail",0.80,"📧 Outlook / Hotmail High Quality"),("Outlook Domain",1.00,"🌐 Outlook Domain"),("Facebook ID",0.90,"📘 Facebook ID"),("Number",0.40,"☎️ Number"),("Mail",0.60,"📧 Mail")]
    cur.executemany("INSERT INTO products(name,price,desc) VALUES (?,?,?)",defaults); conn.commit()

def get_user(uid,name=""):
    cur.execute("SELECT * FROM users WHERE id=?", (uid,)); r=cur.fetchone()
    if not r:
        cur.execute("INSERT INTO users(id,name) VALUES (?,?)",(uid,name)); conn.commit()
        return (uid,name,0,None,0)
    return r

def is_admin(uid): return uid==ADMIN_ID

def main_kb(uid):
    rows=[[KeyboardButton("🛍️ All Services"),KeyboardButton("🏦 Deposit")],[KeyboardButton("👤 Profile"),KeyboardButton("📞 Support")],[KeyboardButton("🔗 Get Code"),KeyboardButton("🎁 Referral")]]
    if is_admin(uid):
        rows.append([KeyboardButton("🛡️ ADMIN PANEL")])
    return ReplyKeyboardMarkup(rows,resize_keyboard=True)

# ছবির মতো বাটন সাজানো - BUY PRODUCTS উপরে একা, তারপর 2টা 2টা
def buy_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛒 BUY PRODUCTS",callback_data="buy")],
        [InlineKeyboardButton("📧 ACTIVE GMAIL",callback_data="buy"), InlineKeyboardButton("🔗 TOKEN CODE",callback_data="token")],
        [InlineKeyboardButton("💲 DEPOSIT",callback_data="deposit"), InlineKeyboardButton("🌟 BALANCE",callback_data="balance")],
        [InlineKeyboardButton("🛍️ ORDERS",callback_data="orders"), InlineKeyboardButton("🔗 REFERRAL",callback_data="referral")],
        [InlineKeyboardButton("✈️ SUPPORT",callback_data="support")],
    ])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u=get_user(update.effective_user.id, update.effective_user.first_name)
    if u[4]==1: await update.message.reply_text("❌ আপনি Ban হয়েছেন।"); return
    if context.args and context.args[0].startswith("ref"):
        try:
            rid=int(context.args[0][3:])
            if rid!=update.effective_user.id:
                cur.execute("UPDATE users SET ref_by=? WHERE id=? AND ref_by IS NULL",(rid,update.effective_user.id)); conn.commit()
        except: pass
    # ছবির 1 নাম্বার মেসেজের মতো Welcome
    txt1=f"💖 প্রিয় মেম্বারগণ, সুখবর! 🎉\nআমাদের বটে এখন সব প্রোডাক্ট available আছে —\n\n✅ Gmail OTP · Facebook ID · Fresh Gmail\n✅ Outlook / Hotmail · Outlook Domain\n✅ Number · Proxy / VPN\n\n⚡ সবই instant delivery — নিচের button থেকে এখনই কিনতে পারেন!\n\nধন্যবাদ ❤️\n— OTP SHOP · PREMIUM"
    await update.message.reply_text(txt1, reply_markup=main_kb(update.effective_user.id))
    # ছবির 4 নাম্বার মেসেজের মতো /start এর মেইন মেনু
    txt2=f"🟣 OTP SHOP · PREMIUM\n──────────────────\n👋 Hello, {update.effective_user.first_name}\n\n🏪 Open shop / main menu\n/start\n💰 My balance\n/balance\n🆘 Support\n/support"
    if is_admin(update.effective_user.id):
        txt2+=f"\n🛡️ Admin Panel\n/admin"
    await update.message.reply_text(txt2, reply_markup=buy_kb())

async def balance_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u=get_user(update.effective_user.id)
    await update.message.reply_text(f"🌟 Your balance: {u[2]:.3f}$\n\n💲 Deposit করতে নিচে চাপ দিন:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💲 DEPOSIT",callback_data="deposit")]]))

async def support_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_support(update, context)

async def show_buy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u=get_user(update.effective_user.id)
    cur.execute("SELECT * FROM products WHERE active=1"); rows=cur.fetchall()
    kb=[]
    # ছবির মতো - বাটনে শুধু নাম, দাম/স্টক বাটনে না
    icons={"Gmail OTP":"📧","Proxy / VPN":"🛡️","Outlook / Hotmail":"📧","Outlook Domain":"🌐","Facebook ID":"📘","Number":"☎️","Mail":"📧"}
    for r in rows:
        icon=icons.get(r[1],"📦")
        kb.append([InlineKeyboardButton(f"{icon} {r[1]}", callback_data=f"cat_{r[0]}")])
    kb.append([InlineKeyboardButton("❌ Main Menu",callback_data="back")])
    txt=f"🌟 Your balance: {u[2]:.3f}$\n👆 Tap a category to buy instantly"
    if update.callback_query: await update.callback_query.edit_message_text(txt, reply_markup=InlineKeyboardMarkup(kb))
    else: await update.message.reply_text(txt, reply_markup=InlineKeyboardMarkup(kb))

async def show_deposit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb=InlineKeyboardMarkup([[InlineKeyboardButton("🌸 bKash",callback_data="dep_bkash"),InlineKeyboardButton("🟠 Nagad",callback_data="dep_nagad")],[InlineKeyboardButton("🟣 Rocket",callback_data="dep_rocket"),InlineKeyboardButton("🟡 Binance",callback_data="dep_binance")],[InlineKeyboardButton("🔙 Back",callback_data="back")]])
    txt="💰 কিসের মাধ্যমে পেমেন্ট করতে চাচ্ছেন\nনিচের মেথড সিলেক্ট করুন:"
    if update.callback_query: await update.callback_query.edit_message_text(txt, reply_markup=kb)
    else: await update.message.reply_text(txt, reply_markup=kb)

async def show_support(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb=InlineKeyboardMarkup([[InlineKeyboardButton("✈️ CONTACT SUPPORT",url=f"https://t.me/{SUPPORT_USER.replace('@','')}")],[InlineKeyboardButton("✍️ Write Message Here",callback_data="write_support")],[InlineKeyboardButton("❌ Back",callback_data="back")]])
    # ছবির মতো SUPPORT লেখা
    txt=f"✈️ SUPPORT\n──────────────────\nযেকোনো সমস্যায় message করুন —\nযত দ্রুত সম্ভব reply দেওয়া হবে।\n\n👨‍💼 Support:\n{SUPPORT_USER}"
    if update.callback_query: await update.callback_query.edit_message_text(txt, reply_markup=kb)
    else: await update.message.reply_text(txt, reply_markup=kb)

async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): await update.message.reply_text("❌ Admin Only!"); return
    kb=InlineKeyboardMarkup([
        [InlineKeyboardButton("📦 Products / Stock",callback_data="adm_products")],
        [InlineKeyboardButton("➕ Add Product",callback_data="adm_addprod"),InlineKeyboardButton("📥 Add Stock",callback_data="adm_addstock")],
        [InlineKeyboardButton("👥 Users",callback_data="adm_users"),InlineKeyboardButton("💰 Deposit Requests",callback_data="adm_deps")],
        [InlineKeyboardButton("💸 Add Balance",callback_data="adm_addbal"),InlineKeyboardButton("📢 Broadcast",callback_data="adm_broadcast")],
        [InlineKeyboardButton("📊 Stats",callback_data="adm_stats")],
    ])
    cur.execute("SELECT COUNT(*) FROM users"); uc=cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM deposits WHERE status='pending'"); pc=cur.fetchone()[0]
    await update.message.reply_text(f"🛡️ ADMIN PANEL\n──────────────────\n\n👥 Users: {uc}\n⏳ Pending Deposit: {pc}\n\nনিচ থেকে বেছে নিন:", reply_markup=kb)

async def admin_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q=update.callback_query; await q.answer(); d=q.data
    if d=="adm_products":
        cur.execute("SELECT * FROM products"); rows=cur.fetchall()
        kb=[]
        for r in rows:
            cur.execute("SELECT COUNT(*) FROM stock WHERE product_id=? AND sold=0",(r[0],)); s=cur.fetchone()[0]
            kb.append([InlineKeyboardButton(f"{'✅' if r[4] else '❌'} {r[1]} | {r[2]}$ | Stock:{s}",callback_data=f"adm_prod_{r[0]}")])
        kb.append([InlineKeyboardButton("🔙 Admin",callback_data="adm_back")])
        await q.edit_message_text("📦 Products - একটায় চাপ দিয়ে Edit / Delete করবেন:", reply_markup=InlineKeyboardMarkup(kb))
    elif d.startswith("adm_prod_"):
        pid=int(d[9:]); cur.execute("SELECT * FROM products WHERE id=?",(pid,)); r=cur.fetchone()
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("✏️ দাম Change",callback_data=f"adm_price_{pid}"),InlineKeyboardButton("🗑️ Delete",callback_data=f"adm_delprod_{pid}")],[InlineKeyboardButton("🔙 Back",callback_data="adm_products")]])
        await q.edit_message_text(f"📦 {r[1]}\nPrice: {r[2]}$\nDesc: {r[3]}\nActive: {r[4]}", reply_markup=kb)
    elif d.startswith("adm_delprod_"):
        cur.execute("DELETE FROM products WHERE id=?",(int(d[12:]),)); conn.commit(); await q.edit_message_text("✅ Deleted! /admin দেন আবার")
    elif d=="adm_addprod":
        context.user_data["wait"]="addprod"; await q.edit_message_text("➕ Add Product\n\nএইভাবে পাঠান:\n`নাম|দাম|বিবরণ`\nযেমন:\n`Gmail OTP|0.50|Fresh Gmail`\n\nCancel: /cancel")
    elif d=="adm_addstock":
        cur.execute("SELECT * FROM products"); rows=cur.fetchall()
        kb=[[InlineKeyboardButton(r[1],callback_data=f"adm_stock_{r[0]}")] for r in rows]
        await q.edit_message_text("📥 কোন প্রোডাক্টে Stock দিবেন?", reply_markup=InlineKeyboardMarkup(kb))
    elif d.startswith("adm_stock_"):
        context.user_data["wait"]=f"addstock_{d[10:]}"
        await q.edit_message_text("📥 Stock পাঠান, এক লাইনে একটা করে:\n`mail|pass`\n`mail|pass`\n\nCancel: /cancel")
    elif d=="adm_users":
        cur.execute("SELECT * FROM users ORDER BY id DESC LIMIT 10"); rows=cur.fetchall()
        kb=[]
        for r in rows: kb.append([InlineKeyboardButton(f"{r[1]} | {r[2]:.2f}$ | {'🚫' if r[4] else '✅'}",callback_data=f"adm_user_{r[0]}")])
        kb.append([InlineKeyboardButton("🔙 Admin",callback_data="adm_back")])
        await q.edit_message_text("👥 Last 10 Users:", reply_markup=InlineKeyboardMarkup(kb))
    elif d.startswith("adm_user_"):
        uid=int(d[9:]); cur.execute("SELECT * FROM users WHERE id=?",(uid,)); r=cur.fetchone()
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("💸 + Balance",callback_data=f"adm_bal_{uid}"),InlineKeyboardButton("🚫 Ban/Unban",callback_data=f"adm_ban_{uid}")],[InlineKeyboardButton("🔙 Back",callback_data="adm_users")]])
        await q.edit_message_text(f"👤 {r[1]}\nID: {r[0]}\nBalance: {r[2]:.3f}$\nBanned: {r[4]}", reply_markup=kb)
    elif d.startswith("adm_bal_"):
        context.user_data["wait"]=f"addbal_{d[8:]}"; await q.edit_message_text("💸 কত $ দিবেন? শুধু সংখ্যা লিখেন:\nযেমন: `5`\nCancel: /cancel")
    elif d.startswith("adm_ban_"):
        uid=int(d[8:]); cur.execute("UPDATE users SET banned=1-banned WHERE id=?",(uid,)); conn.commit(); await q.edit_message_text("✅ Ban Status Change হইছে! /admin")
    elif d=="adm_deps":
        cur.execute("SELECT * FROM deposits WHERE status='pending'"); rows=cur.fetchall()
        if not rows: await q.edit_message_text("✅ কোনো Pending Deposit নাই।"); return
        kb=[]
        for r in rows: kb.append([InlineKeyboardButton(f"{r[2]} | {r[3]}$ | {r[4]} | User:{r[1]}",callback_data=f"adm_dep_{r[0]}")])
        await q.edit_message_text("💰 Pending Deposits:", reply_markup=InlineKeyboardMarkup(kb))
    elif d.startswith("adm_dep_"):
        did=int(d[8:]); cur.execute("SELECT * FROM deposits WHERE id=?",(did,)); r=cur.fetchone()
        kb=InlineKeyboardMarkup([[InlineKeyboardButton("✅ Approve",callback_data=f"adm_approve_{did}"),InlineKeyboardButton("❌ Reject",callback_data=f"adm_reject_{did}")]])
        await q.edit_message_text(f"💰 Deposit #{r[0]}\nUser: {r[1]}\nMethod: {r[2]}\nAmount: {r[3]}$\nTrxID: {r[4]}", reply_markup=kb)
    elif d.startswith("adm_approve_"):
        did=int(d[12:]); cur.execute("SELECT * FROM deposits WHERE id=?",(did,)); r=cur.fetchone()
        cur.execute("UPDATE deposits SET status='approved' WHERE id=?",(did,)); cur.execute("UPDATE users SET balance=balance+? WHERE id=?",(r[3],r[1])); conn.commit()
        await q.edit_message_text("✅ Approved! Balance যোগ হয়ে গেছে।")
        try: await context.bot.send_message(r[1], f"✅ আপনার {r[3]}$ Deposit Approve হইছে!")
        except: pass
    elif d.startswith("adm_reject_"):
        did=int(d[11:]); cur.execute("UPDATE deposits SET status='rejected' WHERE id=?",(did,)); conn.commit(); await q.edit_message_text("❌ Rejected!")
    elif d=="adm_addbal":
        context.user_data["wait"]="admin_addbal_input"
        await q.edit_message_text("💸 Add Balance\n\nএইভাবে পাঠান:\n`UserID|Amount`\nযেমন:\n`7123456789|5`\n\nCancel: /cancel")
    elif d=="adm_broadcast":
        context.user_data["wait"]="broadcast"; await q.edit_message_text("📢 Broadcast মেসেজটা লিখে পাঠান। সব ইউজার পাবে।\nCancel: /cancel")
    elif d=="adm_stats":
        cur.execute("SELECT COUNT(*) FROM users"); uc=cur.fetchone()[0]
        cur.execute("SELECT SUM(balance) FROM users"); tb=cur.fetchone()[0] or 0
        cur.execute("SELECT COUNT(*) FROM orders"); oc=cur.fetchone()[0]
        cur.execute("SELECT SUM(amount) FROM deposits WHERE status='approved'"); td=cur.fetchone()[0] or 0
        await q.edit_message_text(f"📊 Stats\n\n👥 Users: {uc}\n💰 Total Balance: {tb:.2f}$\n🛍️ Total Orders: {oc}\n💸 Total Deposit Approved: {td:.2f}$")
    elif d=="adm_back":
        await admin_cmd(update, context)
    elif d.startswith("adm_price_"):
        context.user_data["wait"]=f"price_{d[10:]}"; await q.edit_message_text("✏️ নতুন দাম লিখেন, শুধু সংখ্যা:\nযেমন: `0.80`")

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q=update.callback_query; await q.answer(); d=q.data
    if d.startswith("adm_"): await admin_cb(update, context); return
    if d=="buy": await show_buy(update, context)
    elif d=="deposit": await show_deposit(update, context)
    elif d=="balance":
        u=get_user(q.from_user.id); await q.edit_message_text(f"🌟 Your balance: {u[2]:.3f}$", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back",callback_data="back")]]))
    elif d=="support": await show_support(update, context)
    elif d=="referral":
        u=get_user(q.from_user.id); await q.edit_message_text(f"🎁 Referral\nLink: https://t.me/{context.bot.username}?start=ref{u[0]}\n\nLink share করুন → বন্ধু প্রথম deposit করলেই bonus পাবেন।", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back",callback_data="back")]]))
    elif d=="token": context.user_data["wait"]="token"; await q.edit_message_text("🔐 TOKEN CODE\n──────────────────\nSend one line:\nemail|password|token\nor email|token\n\nCancel: /cancel")
    elif d=="orders":
        cur.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 5",(q.from_user.id,)); rows=cur.fetchall()
        txt="🛍️ ORDERS\n" + ("\n".join([f"{r[2]} - {r[3]}" for r in rows]) if rows else "কোনো অর্ডার নেই।")
        await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back",callback_data="back")]]))
    elif d.startswith("cat_"):
        pid=int(d[4:]); cur.execute("SELECT * FROM products WHERE id=?",(pid,)); r=cur.fetchone()
        cur.execute("SELECT COUNT(*) FROM stock WHERE product_id=? AND sold=0",(pid,)); s=cur.fetchone()[0]
        kb=InlineKeyboardMarkup([[InlineKeyboardButton(f"✅ Buy Now - {r[2]}$ (Stock:{s})",callback_data=f"buy_{pid}")],[InlineKeyboardButton("🔙 Back",callback_data="buy")]])
        await q.edit_message_text(f"{r[3]}\n\nPrice: {r[2]}$\nStock: {s}", reply_markup=kb)
    elif d.startswith("buy_"):
        pid=int(d[4:]); cur.execute("SELECT * FROM products WHERE id=?",(pid,)); r=cur.fetchone()
        u=get_user(q.from_user.id)
        if u[2] < r[2]: await q.edit_message_text(f"❌ Balance কম! Balance: {u[2]:.3f}$ | লাগবে: {r[2]}$", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💲 Deposit",callback_data="deposit")]])); return
        cur.execute("SELECT * FROM stock WHERE product_id=? AND sold=0 LIMIT 1",(pid,)); st=cur.fetchone()
        if not st: await q.edit_message_text("❌ Stock শেষ! Admin কে জানান।"); return
        cur.execute("UPDATE stock SET sold=1 WHERE id=?",(st[0],)); cur.execute("UPDATE users SET balance=balance-? WHERE id=?",(r[2],q.from_user.id)); cur.execute("INSERT INTO orders(user_id,product,item,price) VALUES (?,?,?,?)",(q.from_user.id,r[1],st[2],r[2])); conn.commit()
        await q.edit_message_text(f"✅ Order Done!\n\n{r[1]}\n📦 Item: `{st[2]}`\n💰 বাকি Balance: {u[2]-r[2]:.3f}$")
    elif d.startswith("dep_"):
        m=d[4:].upper(); context.user_data["wait"]=f"deposit_{m}"
        await q.edit_message_text(f"💰 {m} Deposit\n\n{m} Number: 018XXXXXXXX (Send Money)\nএখন এইভাবে পাঠান:\n`Amount|TrxID`\nযেমন: `5|9HX123ABC`\n\nCancel: /cancel")
    elif d=="write_support": context.user_data["wait"]="support"; await q.edit_message_text("✍️ মেসেজ লিখে পাঠান।\nCancel: /cancel")
    elif d=="back": await q.edit_message_text("🛍️ Main Menu", reply_markup=buy_kb())

async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt=update.message.text; wait=context.user_data.get("wait")
    if txt=="🛍️ All Services": await show_buy(update, context); return
    if txt=="🏦 Deposit": await show_deposit(update, context); return
    if txt=="🛡️ ADMIN PANEL": await admin_cmd(update, context); return
    if txt=="👤 Profile":
        u=get_user(update.effective_user.id); await update.message.reply_text(f"👤 Profile\nID: {u[0]}\nName: {u[1]}\n💰 Balance: {u[2]:.3f}$\n🔗 https://t.me/{context.bot.username}?start=ref{u[0]}"); return
    if txt=="📞 Support": await show_support(update, context); return
    if txt=="🔗 Get Code": context.user_data["wait"]="token"; await update.message.reply_text("🔐 TOKEN CODE\nSend: email|password|token"); return
    if txt=="🎁 Referral":
        u=get_user(update.effective_user.id); await update.message.reply_text(f"🎁 Link:\nhttps://t.me/{context.bot.username}?start=ref{u[0]}\n\nLink share করুন → বন্ধু প্রথম deposit করলেই bonus পাবেন।"); return
    if txt=="/cancel": context.user_data["wait"]=None; await update.message.reply_text("Cancelled ✅"); return
    if not wait: return
    if wait=="addprod" and is_admin(update.effective_user.id):
        try: n,p,ds=[x.strip() for x in txt.split("|")]; cur.execute("INSERT INTO products(name,price,desc) VALUES (?,?,?)",(n,float(p),ds)); conn.commit(); await update.message.reply_text(f"✅ Product Added: {n}"); context.user_data["wait"]=None
        except: await update.message.reply_text("❌ ভুল! এইভাবে: নাম|দাম|বিবরণ")
        return
    if wait.startswith("addstock_") and is_admin(update.effective_user.id):
        pid=int(wait.split("_")[1]); lines=[l.strip() for l in txt.split("\n") if l.strip()]
        for l in lines: cur.execute("INSERT INTO stock(product_id,item) VALUES (?,?)",(pid,l))
        conn.commit(); await update.message.reply_text(f"✅ {len(lines)} টা Stock Added!"); context.user_data["wait"]=None; return
    if wait.startswith("addbal_") and is_admin(update.effective_user.id):
        try: uid=int(wait.split("_")[1]); amt=float(txt); cur.execute("UPDATE users SET balance=balance+? WHERE id=?",(amt,uid)); conn.commit(); await update.message.reply_text(f"✅ {amt}$ Added!"); await context.bot.send_message(uid,f"✅ Balance এ {amt}$ যোগ হইছে!"); context.user_data["wait"]=None
        except: await update.message.reply_text("❌ শুধু সংখ্যা দেন")
        return
    if wait=="admin_addbal_input" and is_admin(update.effective_user.id):
        try:
            uid, amt = [x.strip() for x in txt.split("|")]
            cur.execute("UPDATE users SET balance=balance+? WHERE id=?", (float(amt), int(uid))); conn.commit()
            await update.message.reply_text(f"✅ {amt}$ Added to {uid}")
            try: await context.bot.send_message(int(uid), f"✅ Balance এ {amt}$ যোগ হইছে!")
            except: pass
            context.user_data["wait"]=None
        except: await update.message.reply_text("❌ এইভাবে দেন: UserID|Amount\nযেমন: 7123456789|5")
        return
    if wait.startswith("price_") and is_admin(update.effective_user.id):
        try: pid=int(wait.split("_")[1]); cur.execute("UPDATE products SET price=? WHERE id=?",(float(txt),pid)); conn.commit(); await update.message.reply_text("✅ দাম Change হইছে!"); context.user_data["wait"]=None
        except: await update.message.reply_text("❌ শুধু সংখ্যা দেন")
        return
    if wait=="broadcast" and is_admin(update.effective_user.id):
        cur.execute("SELECT id FROM users"); rows=cur.fetchall(); ok=0
        for (uid,) in rows:
            try: await context.bot.send_message(uid, f"📢 {txt}"); ok+=1
            except: pass
        await update.message.reply_text(f"✅ {ok} জনকে Broadcast পাঠানো হইছে!"); context.user_data["wait"]=None; return
    if wait.startswith("deposit_"):
        try: amt,trx=[x.strip() for x in txt.split("|")]; m=wait.split("_")[1]
        except: await update.message.reply_text("❌ এইভাবে: Amount|TrxID\nযেমন: 5|9HX123"); return
        cur.execute("INSERT INTO deposits(user_id,method,amount,trxid) VALUES (?,?,?,?)",(update.effective_user.id,m,float(amt),trx)); conn.commit()
        await update.message.reply_text("✅ Deposit Request পাঠানো হইছে! Admin Approve করলেই Balance পাবেন।")
        try: await context.bot.send_message(ADMIN_ID, f"💰 New Deposit!\nUser: {update.effective_user.id}\nMethod: {m}\nAmount: {amt}$\nTrxID: {trx}\n/admin -> Deposit Requests থেকে Approve করেন।")
        except: pass
        context.user_data["wait"]=None; return
    if wait=="token":
        await update.message.reply_text("✅ Token Received! Code generate হচ্ছে..."); context.user_data["wait"]=None; return
    if wait=="support":
        await update.message.reply_text("✅ মেসেজ Admin কে পাঠানো হইছে.")
        try: await context.bot.send_message(ADMIN_ID, f"📩 Support {update.effective_user.first_name} ({update.effective_user.id}):\n{txt}")
        except: pass
        context.user_data["wait"]=None; return

async def post_init(app_bot):
    await app_bot.bot.set_my_commands([BotCommand("start","🏪 Open shop / main menu"),BotCommand("balance","💰 My balance"),BotCommand("support","🆘 Support"),BotCommand("admin","🛡️ Admin Panel")])

def main():
    threading.Thread(target=run_flask, daemon=True).start()
    loop=asyncio.new_event_loop(); asyncio.set_event_loop(loop)
    app_bot=Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app_bot.add_handler(CommandHandler("start", start))
    app_bot.add_handler(CommandHandler("admin", admin_cmd))
    app_bot.add_handler(CommandHandler("balance", balance_cmd))
    app_bot.add_handler(CommandHandler("support", support_cmd))
    app_bot.add_handler(CallbackQueryHandler(button_handler))
    app_bot.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    print("Bot Running..."); app_bot.run_polling()
if __name__=="__main__": main()
