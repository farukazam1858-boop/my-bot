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
        return {"users": {}, "cats": {"Mail": [], "Proxy": [], "VPN": [], "Meta AI ID": [], "Telegram All Service Buy": []}, "payments": {"bKash": "017XXXXXXXX", "Nagad": "017XXXXXXXX", "Rocket": "017XXXXXXXX", "Binance": "TRC20 Address"}, "settings": {"welcome": "Welcome {name}! Shop e apnake swagotom", "ref_join": 0.10, "ref_deposit": 2, "ref_percent": 5}, "deposits": []}
    with open(DB_FILE) as f:
        return json.load(f)
def save_db(db):
    with open(DB_FILE, "w") as f:
        json.dump(db, f, indent=2, ensure_ascii=False)
db = load_db()
def get_user(uid):
    uid = str(uid)
    if uid not in db["users"]:
        db["users"][uid] = {"balance": 0, "orders": 0, "refs": 0, "ref_by": None}
        save_db(db)
    return db["users"][uid]
def welcome_msg(user):
    return db["settings"]["welcome"].replace("{name}", user.first_name)
def main_kb(is_admin=False):
    kb = [[KeyboardButton("All Services"), KeyboardButton("Deposit")], [KeyboardButton("Profile"), KeyboardButton("Support")], [KeyboardButton("Get Code"), KeyboardButton("Referral")], [KeyboardButton("Restart Bot")]]
    if is_admin:
        kb.append([KeyboardButton("Admin Panel")])
    return ReplyKeyboardMarkup(kb, resize_keyboard=True)
def admin_kb():
    return ReplyKeyboardMarkup([[KeyboardButton("Add Category"), KeyboardButton("Add Product")], [KeyboardButton("Edit Price"), KeyboardButton("Edit Stock")], [KeyboardButton("Delete Product"), KeyboardButton("All Products")], [KeyboardButton("Set Payment"), KeyboardButton("Set Referral")], [KeyboardButton("Pending Deposit"), KeyboardButton("Broadcast")], [KeyboardButton("Back to Menu")]], resize_keyboard=True)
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
        except:
            pass
    await update.message.reply_text(welcome_msg(user), reply_markup=main_kb(is_admin))
async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    txt = update.message.text
    u = get_user(user.id)
    is_admin = (user.id == ADMIN_ID)
    state = context.user_data.get("state")
    if state == "add_cat" and is_admin:
        db["cats"][txt] = []
        save_db(db)
        context.user_data["state"] = None
        await update.message.reply_text("Category jog hoise: " + txt, reply_markup=admin_kb())
        return
    if state == "add_prod_cat" and is_admin:
        if txt not in db["cats"]:
            await update.message.reply_text("Ei Category nai")
            return
        context.user_data["tmp_cat"] = txt
        context.user_data["state"] = "add_prod_name"
        await update.message.reply_text("Product er nam pathan:")
        return
    if state == "add_prod_name" and is_admin:
        context.user_data["tmp_name"] = txt
        context.user_data["state"] = "add_prod_price"
        await update.message.reply_text("Dam pathan (sudhu sonkha):")
        return
    if state == "add_prod_price" and is_admin:
        try:
            price = float(txt)
        except:
            await update.message.reply_text("Sudhu sonkha pathan")
            return
        context.user_data["tmp_price"] = price
        context.user_data["state"] = "add_prod_stock"
        await update.message.reply_text("Stock koto pis?")
        return
    if state == "add_prod_stock" and is_admin:
        try:
            stock = int(txt)
        except:
            await update.message.reply_text("Sudhu sonkha pathan")
            return
        context.user_data["tmp_stock"] = stock
        context.user_data["state"] = "add_prod_details"
        await update.message.reply_text("Details / Code pathan:")
        return
    if state == "add_prod_details" and is_admin:
        cat = context.user_data["tmp_cat"]
        db["cats"][cat].append({"name": context.user_data["tmp_name"], "price": context.user_data["tmp_price"], "stock": context.user_data["tmp_stock"], "details": txt})
        save_db(db)
        context.user_data["state"] = None
        await update.message.reply_text("Product jog hoise!", reply_markup=admin_kb())
        return
    if state == "edit_price" and is_admin:
        try:
            cat, idx, price = [x.strip() for x in txt.split("|")]
            db["cats"][cat][int(idx)]["price"] = float(price)
            save_db(db)
            await update.message.reply_text("Dam bodle gese", reply_markup=admin_kb())
        except:
            await update.message.reply_text("Vul format! Category | Index | Dam")
        context.user_data["state"] = None
        return
    if state == "edit_stock" and is_admin:
        try:
            cat, idx, stock = [x.strip() for x in txt.split("|")]
            db["cats"][cat][int(idx)]["stock"] = int(stock)
            save_db(db)
            await update.message.reply_text("Stock bodle gese", reply_markup=admin_kb())
        except:
            await update.message.reply_text("Vul format!")
        context.user_data["state"] = None
        return
    if state == "del_prod" and is_admin:
        try:
            cat, idx = [x.strip() for x in txt.split("|")]
            db["cats"][cat].pop(int(idx))
            save_db(db)
            await update.message.reply_text("Delete hoise", reply_markup=admin_kb())
        except:
            await update.message.reply_text("Vul format!")
        context.user_data["state"] = None
        return
    if state == "set_pay" and is_admin:
        try:
            m, n = [x.strip() for x in txt.split("|")]
            db["payments"][m] = n
            save_db(db)
            await update.message.reply_text(m + " number set hoise", reply_markup=admin_kb())
        except:
            await update.message.reply_text("Vul format! bKash |except:
            await update.message.reply_text("Vul format! bKash | 017XXX")
        context.user_data["state"] = None
        return
    if state == "set_ref" and is_admin:
        try:
            j, d = [x.strip() for x in txt.split("|")]
            db["settings"]["ref_join"] = float(j)
            db["settings"]["ref_deposit"] = float(d)
            save_db(db)
            await update.message.reply_text("Referral set hoise", reply_markup=admin_kb())
        except:
            await update.message.reply_text("Vul format!")
        context.user_data["state"] = None
        return
    if state == "approve" and is_admin:
        try:
            uid2, amt = [x.strip() for x in txt.split("|")]
            target = get_user(int(uid2))
            target["balance"] += float(amt)
            save_db(db)
            await update.message.reply_text("Balance dilen " + amt, reply_markup=admin_kb())
            try:
                await context.bot.send_message(chat_id=int(uid2), text="Apnar Deposit Approved! " + amt + " Balance jog hoise.")
            except:
                pass
        except:
            await update.message.reply_text("Vul format!")
        context.user_data["state"] = None
        return
    if state == "broadcast" and is_admin:
        count = 0
        for uid2 in list(db["users"].keys()):
            try:
                await context.bot.send_message(chat_id=int(uid2), text=txt)
                count += 1
            except:
                pass
        context.user_data["state"] = None
        await update.message.reply_text("Broadcast pathano hoise " + str(count) + " jonke", reply_markup=admin_kb())
        return
    if state == "deposit_trx":
        method = context.user_data.get("pay", "bKash")
        db["deposits"].append({"user_id": user.id, "method": method, "trxid": txt, "status": "pending"})
        save_db(db)
        context.user_data["state"] = None
        await update.message.reply_text("TrxID joma hoise: " + txt, reply_markup=main_kb(is_admin))
        try:
            await context.bot.send_message(chat_id=ADMIN_ID, text="Notun Deposit! User: " + str(user.id) + " Method: " + method + " TrxID: " + txt)
        except:
            pass
        return
    if txt == "Back to Menu":
        await update.message.reply_text(welcome_msg(user), reply_markup=main_kb(is_admin))
        return
    if txt == "Admin Panel" and is_admin:
        await update.message.reply_text("Admin Panel", reply_markup=admin_kb())
        return
    if txt == "Add Category" and is_admin:
        await update.message.reply_text("Notun Category er nam pathan:", reply_markup=admin_kb())
        context.user_data["state"] = "add_cat"
        return
    if txt == "Add Product" and is_admin:
        await update.message.reply_text("Kon Category te jog korben? Nam pathan: " + ", ".join(db["cats"].keys()), reply_markup=admin_kb())
        context.user_data["state"] = "add_prod_cat"
        return
    if txt == "Edit Price" and is_admin:
        await update.message.reply_text("Format: Category | Index | Notun Dam", reply_markup=admin_kb())
        context.user_data["state"] = "edit_price"
        return
    if txt == "Edit Stock" and is_admin:
        await update.message.reply_text("Format: Category | Index | Notun Stock", reply_markup=admin_kb())
        context.user_data["state"] = "edit_stock"
        return
    if txt == "Delete Product" and is_admin:
        await update.message.reply_text("Format: Category | Index", reply_markup=admin_kb())
        context.user_data["state"] = "del_prod"
        return
    if txt == "All Products" and is_admin:
        msg = "All Products:\n\n"
        for cat, prods in db["cats"].items():
            msg += "--- " + cat + " ---\n"
            for i, p in enumerate(prods):
                msg += str(i) + ": " + p["name"] + " | " + str(p["price"]) + " | Stock " + str(p["stock"]) + "\n"
            msg += "\n"
        await update.message.reply_text(msg, reply_markup=admin_kb())
        return
    if txt == "Set Payment" and is_admin:
        await update.message.reply_text("Bortoman: " + str(db["payments"]) + "\nFormat: bKash | 017XXXX", reply_markup=admin_kb())
        context.user_data["state"] = "set_pay"
        return
    if txt == "Set Referral" and is_admin:
        await update.message.reply_text("Bortoman Join: " + str(db["settings"]["ref_join"]) + " Deposit: " + str(db["settings"]["ref_deposit"]) + "\nFormat: Join | Deposit", reply_markup=admin_kb())
        context.user_data["state"] = "set_ref"
        return
    if txt == "Pending Deposit" and is_admin:
        pend = [d for d in db["deposits"] if d["status"] == "pending"]
        if not pend:
            await update.message.reply_text("Kono Pending nei", reply_markup=admin_kb())
            return
        msg = "Pending:\n\n"
        for d in pend:
            msg += "ID: " + str(d["user_id"]) + " | " + d["method"] + " | " + d["trxid"] + "\n"
        msg += "\nApprove korte pathan: UserID | Amount"
        await update.message.reply_text(msg, reply_markup=admin_kb())
        context.user_data["state"] = "approve"
        return
    if txt == "Broadcast" and is_admin:
        await update.message.reply_text("Sobaike ki message pathaben? Likhe pathan:", reply_markup=admin_kb())
        context.user_data["state"] = "broadcast"
        return
    if txt == "All Services":
        kb = [[InlineKeyboardButton(cat, callback_data="cat_" + cat)] for cat in db["cats"]]
        await update.message.reply_text("All Services - Category beche nin:", reply_markup=InlineKeyboardMarkup(kb))
        return
    if txt == "Profile":
        await update.message.reply_text("Profile\nID: " + str(user.id) + "\nBalance: " + str(u["balance"]) + "\nOrders: " + str(u["orders"]) + "\nReferrals: " + str(u["refs"]))
        return
    if txt == "Support":
        await update.message.reply_text("Support: " + SUPPORT_USERNAME)
        return
    if txt == "Get Code":
        await update.message.reply_text("Apnar Referral Link:\nhttps://t.me/YOUR_BOT_USERNAME?start=" + str(user.id))
        return
    if txt == "Referral":
        s = db["settings"]
        await update.message.reply_text("Referral\nJoin: " + str(s["ref_join"]) + "\nDeposit: " + str(s["ref_deposit"]))
        return
    if txt == "Deposit":
        kb = [[InlineKeyboardButton("bKash", callback_data="pay_bKash"), InlineKeyboardButton("Nagad", callback_data="pay_Nagad")], [InlineKeyboardButton("Rocket", callback_data="pay_Rocket"), InlineKeyboardButton("Binance", callback_data="pay_Binance")]]
        await update.message.reply_text("Deposit - Maddhom beche nin:", reply_markup=InlineKeyboardMarkup(kb))
        return
    if txt == "Restart Bot":
        await update.message.reply_text("Bot restart hoye gese", reply_markup=main_kb(is_admin))
        return
async def button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    user = q.from_user
    u = get_user(user.id)
    data = q.data
    if data == "home":
        await q.edit_message_text(welcome_msg(user))
        return
    if data.startswith("cat_"):
        cat = data.replace("cat_", "")
        prods = db["cats"].get(cat, [])
        if not prods:
            await q.edit_message_text(cat + " ekhon stock e nei.")
            return
        msg = cat + "\n\n"
        kb = []
        for i, p in enumerate(prods):
            msg += str(i) + ". " + p["name"] + " - " + str(p["price"]) + " | Stock: " + str(p["stock"]) + "\n"
            kb.append([InlineKeyboardButton("Buy " + p["name"] + " - " + str(p["price"]), callback_data="buy_" + cat + "_" + str(i))])
        kb.append([InlineKeyboardButton("Back", callback_data="home")])
        await q.edit_message_text(msg, reply_markup=InlineKeyboardMarkup(kb))
        return
    if data.startswith("buy_"):
        _, cat, idx = data.split("_")
        idx = int(idx)
        p = db["cats"][cat][idx]
        if u["balance"] < p["price"]:
            await q.edit_message_text("Balance kom! Dam " + str(p["price"]) + ", Apnar ase " + str(u["balance"]))
            return
        if p["stock"] <= 0:
            await q.edit_message_text("Stock ses!")
            return
        u["balance"] -= p["price"]
        u["orders"] += 1
        p["stock"] -= 1
        save_db(db)
        await q.edit_message_text("Kena sofol!\n" + p["name"] + "\nDetails: " + p["details"] + "\nBaki Balance: " + str(u["balance"]))
        return
    if data.startswith("pay_"):
        method = data.replace("pay_", "")
        num = db["payments"].get(method, "")
        kb = [[InlineKeyboardButton("Ami Taka Pathaisi", callback_data="sent_" + method)]]
        await q.edit_message_text(method + " Deposit\nNumber: " + num + "\n1. Ei number e taka pathan\n2. TrxID copy koren\n3. Nicher button e chap diye TrxID pathan", reply_markup=InlineKeyboardMarkup(kb))
        return
    if data.startswith("sent_"):
        method = data.replace("sent_", "")
        context.user_data["state"] = "deposit_trx"
        context.user_data["pay"] = method
        await q.edit_message_text("Apnar " + method + " TrxID ta ekhane pathan:")
        return
async def post_init(app):
    await app.bot.set_my_commands([BotCommand("start", "Open Shop")])
app_flask = Flask(__name__)
@app_flask.route("/")
def home():
    return "Bot is Running!"
def run_flask():
    port = int(os.environ.get("PORT", 10000))
    app_flask.run(host="0.0.0.0", port=port)
def main():
    threading.Thread(target=run_flask, daemon=True).start()
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    print("Bot Running...")
    app.run_polling()
if __name__ == "__main__":
