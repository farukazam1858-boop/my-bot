import os, json, threading
from flask import Flask
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardButton, InlineKeyboardMarkup, BotCommand
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes

BOT_TOKEN = os.environ.get("BOT_TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
SUPPORT_USERNAME = "@YourSupport"

DB_FILE = "database.json"
def load_db():
    if not os.path.exists(DB_FILE):
        return {"users":{},"cats":{"Mail":[],"Proxy":[],"VPN":[],"Meta AI ID":[],"Telegram All Service Buy":[]},"payments":{"bKash":"017XXXXXXXX","Nagad":"017XXXXXXXX","Rocket":"017XXXXXXXX","Binance":"TRC20 Address"},"settings":{"welcome":"Welcome {name}! 🛍️ আমাদের Shop এ আপনাকে স্বাগতম","ref_join":0.10,"ref_deposit":2,"ref_percent":5},"deposits":[]}
    with open(DB_FILE) as f: return json.load(f)
def save_db(db):
    with open(DB_FILE,"w") as f: json.dump(db,f,indent=2,ensure_ascii=False)
db = load_db()

def get_user(uid):
    uid=str(uid)
    if uid not in db["users"]:
        db["users"][uid]={"balance":0,"orders":0,"refs":0,"ref_by":None}
        save_db(db)
    return db["users"][uid]

def welcome_msg(user):
    return db["settings"]["welcome"].replace("{name}", user.first_name)

def main_kb(is_admin=False):
    kb=[
        [KeyboardButton("🛍️ All Services"), KeyboardButton("💰 Deposit")],
        [KeyboardButton("👤 Profile"), KeyboardButton("🎧 Support")],
        [KeyboardButton("🔗 Get Code"), KeyboardButton("🎁 Referral")],
        [KeyboardButton("🔄 Restart Bot")],
    ]
    if is_admin: kb.append([KeyboardButton("🛠️ Admin Panel")])
    return ReplyKeyboardMarkup(kb, resize_keyboard=True)

def admin_kb():
    return ReplyKeyboardMarkup([
        [KeyboardButton("➕ Add Category"), KeyboardButton("➕ Add Product")],
        [KeyboardButton("✏️ Edit Price"), KeyboardButton("📦 Edit Stock")],
        [KeyboardButton("🗑️ Delete Product"), KeyboardButton("📋 All Products")],
        [KeyboardButton("💳 Set Payment"), KeyboardButton("🎁 Set Referral")],
        [KeyboardButton("✅ Pending Deposit"), KeyboardButton("📢 Broadcast")],
        [KeyboardButton("🔙 Back to Menu")],
    ], resize_keyboard=True)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    u = get_user(user.id)
    is_admin = (user.id == ADMIN_ID)
    if context.args and u.get("ref_by") is None:
        try:
            ref_id = str(context.args[0])
            if ref_id != str(user.id) and ref_id in db["users"]:
                u["ref_by"] = ref_id
                db["users"][ref_id]["refs"] += 1
                db["users"][ref_id]["balance"] += db["settings"]["ref_join"]
                save_db(db)
        except: pass
    await update.message.reply_text(welcome_msg(user), reply_markup=main_kb(is_admin))
        async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    txt = update.message.text
    u = get_user(user.id)
    is_admin = (user.id == ADMIN_ID)
    state = context.user_data.get("state")

    # --- STATE HANDLING (Admin + Deposit) ---
    if state == "add_cat" and is_admin:
        db["cats"][txt] = []; save_db(db); context.user_data["state"]=None
        await update.message.reply_text(f"✅ Category যোগ হইছে: {txt}", reply_markup=admin_kb()); return
    if state == "add_prod_cat" and is_admin:
        if txt not in db["cats"]:
            await update.message.reply_text("❌ এই Category নাই। আবার পাঠান।"); return
        context.user_data["tmp_cat"]=txt; context.user_data["state"]="add_prod_name"
        await update.message.reply_text("প্রোডাক্টের নাম পাঠান:"); return
    if state == "add_prod_name" and is_admin:
        context.user_data["tmp_name"]=txt; context.user_data["state"]="add_prod_price"
        await update.message.reply_text("দাম পাঠান (শুধু সংখ্যা):"); return
    if state == "add_prod_price" and is_admin:
        try: price=float(txt)
        except: await update.message.reply_text("শুধু সংখ্যা পাঠান"); return
        context.user_data["tmp_price"]=price; context.user_data["state"]="add_prod_stock"
        await update.message.reply_text("স্টক কত পিস?"); return
    if state == "add_prod_stock" and is_admin:
        try: stock=int(txt)
        except: await update.message.reply_text("শুধু সংখ্যা পাঠান"); return
        context.user_data["tmp_stock"]=stock; context.user_data["state"]="add_prod_details"
        await update.message.reply_text("Details / Code পাঠান:"); return
    if state == "add_prod_details" and is_admin:
        cat=context.user_data["tmp_cat"]
        db["cats"][cat].append({"name":context.user_data["tmp_name"],"price":context.user_data["tmp_price"],"stock":context.user_data["tmp_stock"],"details":txt})
        save_db(db); context.user_data["state"]=None
        await update.message.reply_text(f"✅ প্রোডাক্ট যোগ হইছে: {cat} -> {context.user_data.get('tmp_name')}", reply_markup=admin_kb()); return
    if state == "edit_price" and is_admin:
        try:
            cat,idx,price = [x.strip() for x in txt.split("|")]
            db["cats"][cat][int(idx)]["price"]=float(price); save_db(db)
            await update.message.reply_text("✅ দাম বদলে গেছে", reply_markup=admin_kb())
        except: await update.message.reply_text("ভুল ফরম্যাট! `Category | Index | দাম`")
        context.user_data["state"]=None; return
    if state == "edit_stock" and is_admin:
        try:
            cat,idx,stock = [x.strip() for x in txt.split("|")]
            db["cats"][cat][int(idx)]["stock"]=int(stock); save_db(db)
            await update.message.reply_text("✅ স্টক বদলে গেছে", reply_markup=admin_kb())
        except: await update.message.reply_text("ভুল ফরম্যাট!")
        context.user_data["state"]=None; return
    if state == "del_prod" and is_admin:
        try:
            cat,idx = [x.strip() for x in txt.split("|")]
            db["cats"][cat].pop(int(idx)); save_db(db)
            await update.message.reply_text("✅ ডিলিট হইছে", reply_markup=admin_kb())
        except: await update.message.reply_text("ভুল ফরম্যাট!")
        context.user_data["state"]=None; return
    if state == "set_pay" and is_admin:
        try:
            m,n = [x.strip() for x in txt.split("|")]
            db["payments"][m]=n; save_db(db)
            await update.message.reply_text(f"✅ {m} নাম্বার সেট হইছে", reply_markup=admin_kb())
        except: await update.message.reply_text("ভুল ফরম্যাট! `bKash | 017XXX`")
        context.user_data["state"]=None; return
    if state == "set_ref" and is_admin:
        try:
            j,d = [x.strip() for x in txt.split("|")]
            db["settings"]["ref_join"]=float(j); db["settings"]["ref_deposit"]=float(d); save_db(db)
            await update.message.reply_text("✅ Referral সেট হইছে", reply_markup=admin_kb())
        except: await update.message.reply_text("ভুল ফরম্যাট!")
        context.user_data["state"]=None; return
    if state == "approve" and is_admin:
        try:
            uid2,amt = [x.strip() for x in txt.split("|")]
            target=get_user(int(uid2)); target["balance"]+=float(amt); save_db(db)
            await update.message.reply_text(f"✅ {amt} টাকা দিলেন ID {uid2} কে", reply_markup=admin_kb())
            try: await context.bot.send_message(chat_id=int(uid2), text=f"✅ আপনার Deposit Approved! {amt}৳ Balance যোগ হইছে।")
            except: pass
        except: await update.message.reply_text("ভুল ফরম্যাট!")
        context.user_data["state"]=None; return
    if state == "broadcast" and is_admin:
        count=0
        for uid2 in list(db["users"].keys()):
            try: await context.bot.send_message(chat_id=int(uid2), text=txt); count+=1
            except: pass
        context.user_data["state"]=None
        await update.message.reply_text(f"✅ Broadcast পাঠানো হইছে {count} জনকে", reply_markup=admin_kb()); return
    if state == "deposit_trx":
        method=context.user_data.get("pay","bKash")
        db["deposits"].append({"user_id":user.id,"method":method,"trxid":txt,"status":"pending"}); save_db(db)
        context.user_data["state"]=None
        await update.message.reply_text(f"✅ TrxID জমা হইছে: {txt}\nএডমিন চেক করে Balance দিবে।", reply_markup=main_kb(is_admin))
        try: await context.bot.send_message(chat_id=ADMIN_ID, text=f"💰 নতুন Deposit!\nUser: {user.id}\nMethod: {method}\nTrxID: {txt}")
        except: pass
        return

    # --- MENU ---
    if txt=="🔙 Back to Menu":
        await update.message.reply_text(welcome_msg(user), reply_markup=main_kb(is_admin)); return
    if txt=="🛠️ Admin Panel" and is_admin:
        await update.message.reply_text("🛠️ **Admin Panel**\n\nসব প্যাকেজ এখান থেকে কন্ট্রোল করেন।", reply_markup=admin_kb(), parse_mode="Markdown"); return
    if txt=="➕ Add Category" and is_admin:
        await update.message.reply_text("নতুন Category এর নাম পাঠান:\nযেমন: `Mail` / `VPN` / `Netflix`", reply_markup=admin_kb()); context.user_data["state"]="add_cat"; return
    if txt=="➕ Add Product" and is_admin:
        await update.message.reply_text(f"কোন Category তে যোগ করবেন? নাম পাঠান:\n{', '.join(db['cats'].keys())}", reply_markup=admin_kb()); context.user_data["state"]="add_prod_cat"; return
    if txt=="✏️ Edit Price" and is_admin:
        await update.message.reply_text("ফরম্যাটে পাঠান:\n`Category | Index | নতুন দাম`", reply_markup=admin_kb()); context.user_data["state"]="edit_price"; return
    if txt=="📦 Edit Stock" and is_admin:
        await update.message.reply_text("ফরম্যাটে পাঠান:\n`Category | Index | নতুন স্টক`", reply_markup=admin_kb()); context.user_data["state"]="edit_stock"; return
    if txt=="🗑️ Delete Product" and is_admin:
        await update.message.reply_text("ফরম্যাটে পাঠান:\n`Category | Index`", reply_markup=admin_kb()); context.user_data["state"]="del_prod"; return
    if txt=="📋 All Products" and is_admin:
        msg="📋 **All Products (Admin):**\n\n"
        for cat,prods in db["cats"].items():
            msg+=f"--- {cat} ---\n"
            for i,p in enumerate(prods): msg+=f"{i}: {p['name']} | {p['price']}৳ | Stock {p['stock']}\n"
            msg+="\n"
        await update.message.reply_text(msg or "কোন প্রোডাক্ট নেই", reply_markup=admin_kb(), parse_mode="Markdown"); return
    if txt=="💳 Set Payment" and is_admin:
        await update.message.reply_text(f"বর্তমান:\n{db['payments']}\n\nফরম্যাটে পাঠান:\n`bKash | 017XXXX`", reply_markup=admin_kb()); context.user_data["state"]="set_pay"; return
    if txt=="🎁 Set Referral" and is_admin:
        await update.message.reply_text(f"বর্তমান Join: {db['settings']['ref_join']}, Deposit: {db['settings']['ref_deposit']}\n\nফরম্যাট: `Join Bonus | Deposit Bonus` যেমন `0.10 | 2`", reply_markup=admin_kb()); context.user_data["state"]="set_ref"; return
    if txt=="✅ Pending Deposit" and is_admin:
        pend=[d for d in db["deposits"] if d["status"]=="pending"]
        if not pend: await update.message.reply_text("কোন Pending নেই", reply_markup=admin_kb()); return
        msg="⏳ **Pending:**\n\n"
        for d in pend: msg+=f"ID: {d['user_id']} | {d['method']} | {d['trxid']}\n"
        msg+="\nApprove করতে পাঠান:\n`UserID | Amount` যেমন `12345 | 100`"
        await update.message.reply_text(msg, reply_markup=admin_kb(), parse_mode="Markdown"); context.user_data["state"]="approve"; return
    if txt=="📢 Broadcast" and is_admin:
        await update.message.reply_text("সবাইকে কি মেসেজ পাঠাবেন? লিখে পাঠান:", reply_markup=admin_kb()); context.user_data["state"]="broadcast"; return

    # --- USER MENU ---
    if txt=="🛍️ All Services":
        kb=[[InlineKeyboardButton(f"📁 {cat}", callback_data=f"cat_{cat}")] for cat in db["cats"]]
        await update.message.reply_text("🛍️ **All Services - ক্যাটাগরি বেছে নিন:**", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown"); return
    if txt=="👤 Profile":
        await update.message.reply_text(f"👤 **Profile**\n\n🆔 ID: `{user.id}`\n💰 Balance: {u['balance']} টাকা\n🛒 Orders: {u['orders']}\n🎁 Referrals: {u['refs']}", parse_mode="Markdown"); return
    if txt=="🎧 Support":
        await update.message.reply_text(f"🎧 Support: {SUPPORT_USERNAME}"); return
    if txt=="🔗 Get Code":
        await update.message.reply_text(f"🔗 আপনার Referral Link:\n`https://t.me/YOUR_BOT_USERNAME?start={user.id}`", parse_mode="Markdown"); return
    if txt=="🎁 Referral":
        s=db["settings"]
        await update.message.reply_text(f"🎁 **Referral**\n\nJoin: {s['ref_join']}৳\nDeposit: {s['ref_deposit']}৳", parse_mode="Markdown"); return
    if txt=="💰 Deposit":
        kb=[[InlineKeyboardButton("bKash", callback_data="pay_bKash"), InlineKeyboardButton("Nagad", callback_data="pay_Nagad")],[InlineKeyboardButton("Rocket", callback_data="pay_Rocket"), InlineKeyboardButton("Binance", callback_data="pay_Binance")]]
        await update.message.reply_text("💰 **Deposit - মাধ্যম বেছে নিন:**", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown"); return
    if txt=="🔄 Restart Bot":
        await update.message.reply_text("বট রিস্টার্ট হয়ে গেছে ✅", reply_markup=main_kb(is_admin)); return

async def button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q=update.callback_query; await q.answer()
    user=q.from_user; u=get_user(user.id); data=q.data
    if data=="home":
        await q.edit_message_text(welcome_msg(user)); return
    if data.startswith("cat_"):
        cat=data.replace("cat_","")
        prods=db["cats"].get(cat,[])
        if not prods: await q.edit_message_text(f"😔 {cat} এখন স্টকে নেই।", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="home")]])); return
        msg=f"📦 **{cat}**\n\n"
        kb=[]
        for i,p in enumerate(prods):
            msg+=f"{i}. {p['name']} - {p['price']} ৳ | Stock: {p['stock']}\n"
            kb.append([InlineKeyboardButton(f"Buy {p['name']} - {p['price']}৳", callback_data=f"buy_{cat}_{i}")])
        kb.append([InlineKeyboardButton("🔙 Back", callback_data="home")])
        await q.edit_message_text(msg, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown"); return
    if data.startswith("buy_"):
        _,cat,idx=data.split("_"); idx=int(idx); p=db["cats"][cat][idx]
        if u["balance"] < p["price"]: await q.edit_message_text(f"❌ ব্যালেন্স কম! দাম {p['price']} ৳, আপনার আছে {u['balance']:.2f} ৳\nআগে Deposit করেন।"); return
        if p["stock"]<=0: await q.edit_message_text("❌ স্টক শেষ!"); return
        u["balance"]-=p["price"]; u["orders"]+=1; p["stock"]-=1; save_db(db)
        await q.edit_message_text(f"✅ কেনা সফল!\n\n📦 {p['name']}\n🔑 Details:\n`{p['details']}`\n\n💰 বাকি ব্যালেন্স: {u['balance']:.2f} ৳", parse_mode="Markdown"); return
    if data.startswith("pay_"):
        method=data.replace("pay_","")
        num=db["payments"].get(method,"")
        kb=[[InlineKeyboardButton("✅ আমি টাকা পাঠাইছি", callback_data=f"sent_{method}")]]
        await q.edit_message_text(f"💰 **{method} Deposit**\n\n📱 নাম্বার: `{num}`\n\n1. এই নাম্বারে টাকা পাঠান\n2. TrxID টা কপি করেন\n3. নিচের বাটনে চাপ দিয়ে TrxID পাঠান", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown"); return
    if data.startswith("sent_"):
        method=data.replace("sent_","")
        context.user_data["state"]="deposit_trx"; context.user_data["pay"]=method
        await q.edit_message_text(f"আপনার {method} TrxID টা এখানে পাঠান:"); return

async def post_init(app):
    await app.bot.set_my_commands([BotCommand("start","Open Shop")])

app_flask = Flask(__name__)
@app_flask.route('/')
def home(): return "Bot is Running!"
def run_flask():
    port=int(os.environ.get("PORT",10000))
    app_flask.run(host="0.0.0.0", port=port)

def main():
    threading.Thread(target=run_flask, daemon=True).start()
    app=Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    print("Bot Running... All Service Bot")
    app.run_polling()

if __name__=="__main__": main()
