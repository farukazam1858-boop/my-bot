import os, json, threading
from flask import Flask
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardButton, InlineKeyboardMarkup, BotCommand
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
BOT_TOKEN = os.environ.get("BOT_TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
DB_FILE = "database.json"
def load_db():
    if not os.path.exists(DB_FILE):
        return {"users": {}, "cats": {"Mail": [], "VPN": [], "Proxy": []}, "payments": {"bKash": "017XXXXXXXX", "Nagad": "017XXXXXXXX"}, "settings": {"welcome": "Welcome! Shop e swagotom", "ref_join": 0.10}, "deposits": []}
    with open(DB_FILE) as f:
        return json.load(f)
def save_db():
    with open(DB_FILE, "w") as f:
        json.dump(db, f, indent=2)
db = load_db()
def get_user(uid):
    uid = str(uid)
    if uid not in db["users"]:
        db["users"][uid] = {"balance": 0, "orders": 0, "refs": 0}
        save_db()
    return db["users"][uid]
def main_kb(admin=False):
    kb = [["All Services", "Deposit"], ["Profile", "Support"], ["Get Code", "Referral"], ["Restart Bot"]]
    if admin:
        kb.append(["Admin Panel"])
    return ReplyKeyboardMarkup([[KeyboardButton(x) for x in row] for row in kb], resize_keyboard=True)
def admin_kb():
    rows = [["Add Category", "Add Product"], ["Edit Price", "Edit Stock"], ["Delete Product", "All Products"], ["Set Payment", "Set Referral"], ["Pending Deposit", "Broadcast"], ["Back to Menu"]]
    return ReplyKeyboardMarkup([[KeyboardButton(x) for x in row] for row in rows], resize_keyboard=True)
async def start(update, context):
    u = get_user(update.effective_user.id)
    admin = update.effective_user.id == ADMIN_ID
    if context.args:
        try:
            r = str(context.args[0])
            if r != str(update.effective_user.id) and r in db["users"]:
                db["users"][r]["refs"] += 1
                db["users"][r]["balance"] += db["settings"]["ref_join"]
                save_db()
        except:
            pass
    await update.message.reply_text("Welcome " + update.effective_user.first_name + "! Shop e swagotom", reply_markup=main_kb(admin))
async def handle_text(update, context):
    user = update.effective_user
    txt = update.message.text
    u = get_user(user.id)
    admin = user.id == ADMIN_ID
    st = context.user_data.get("state")
    d = context.user_data
    if st and admin:
        if st == "add_cat":
            db["cats"][txt] = []
            save_db()
            d["state"] = None
            await update.message.reply_text("Category jog hoise", reply_markup=admin_kb())
            return
        if st == "add_prod_cat":
            if txt not in db["cats"]:
                await update.message.reply_text("Ei category nai")
                return
            d["cat"] = txt
            d["state"] = "add_prod_name"
            await update.message.reply_text("Product nam pathan:")
            return
        if st == "add_prod_name":
            d["name"] = txt
            d["state"] = "add_prod_price"
            await update.message.reply_text("Dam pathan:")
            return
        if st == "add_prod_price":
            try:
                d["price"] = float(txt)
            except:
                await update.message.reply_text("Sudhu sonkha")
                return
            d["state"] = "add_prod_stock"
            await update.message.reply_text("Stock pathan:")
            return
        if st == "add_prod_stock":
            try:
                d["stock"] = int(txt)
            except:
                await update.message.reply_text("Sudhu sonkha")
                return
            d["state"] = "add_prod_details"
            await update.message.reply_text("Details pathan:")
            return
        if st == "add_prod_details":
            db["cats"][d["cat"]].append({"name": d["name"], "price": d["price"], "stock": d["stock"], "details": txt})
            save_db()
            d["state"] = None
            await update.message.reply_text("Product jog hoise!", reply_markup=admin_kb())
            return
        if st in ["edit_price", "edit_stock", "del_prod"]:
            try:
                parts = [x.strip() for x in txt.split("|")]
                cat = parts[0]
                idx = int(parts[1])
                if st == "edit_price":
                    db["cats"][cat][idx]["price"] = float(parts[2])
                elif st == "edit_stock":
                    db["cats"][cat][idx]["stock"] = int(parts[2])
                else:
                    db["cats"][cat].pop(idx)
                save_db()
                await update.message.reply_text("Hoye gese", reply_markup=admin_kb())
            except:
                await update.message.reply_text("Vul format! Category | Index | Value")
            d["state"] = None
            return
        if st == "set_pay":
            try:
                m, n = [x.strip() for x in txt.split("|")]
                db["payments"][m] = n
                save_db()
                await update.message.reply_text("Payment set hoise", reply_markup=admin_kb())
            except:
                await update.message.reply_text("Vul format! bKash | 017XXX")
            d["state"] = None
            return
        if st == "set_ref":
            try:
                db["settings"]["ref_join"] = float(txt)
                save_db()
                await update.message.reply_text("Referral set hoise", reply_markup=admin_kb())
            except:
                await update.message.reply_text("Sudhu sonkha")
            d["state"] = None
            return
        if st == "approve":
            try:
                uid2, amt = [x.strip() for x in txt.split("|")]
                get_user(int(uid2))["balance"] += float(amt)
                save_db()
                await update.message.reply_text("Balance deya hoise", reply_markup=admin_kb())
                try:
                    await context.bot.send_message(chat_id=int(uid2), text="Deposit Approved! " + amt + " jog hoise")
                except:
                    pass
            except:
                await update.message.reply_text("Vul format! UserID | Amount")
            d["state"] = None
            return
        if st == "broadcast":
            c = 0
            for uid2 in list(db["users"].keys()):
                try:
                    await context.bot.send_message(chat_id=int(uid2), text=txt)
                    c += 1
                except:
                    pass
            d["state"] = None
            await update.message.reply_text("Broadcast " + str(c) + " jonke", reply_markup=admin_kb())
            return
    if st == "deposit_trx":
        db["deposits"].append({"user_id": user.id, "method": d.get("pay", "bKash"), "trxid": txt, "status": "pending"})
        save_db()
        d["state"] = None
        await update.message.reply_text("TrxID joma hoise", reply_markup=main_kb(admin))
        try:
            await context.bot.send_message(chat_id=ADMIN_ID, text="Notun Deposit! User:" + str(user.id) + " TrxID:" + txt)
        except:
            pass
        return
    if txt == "Back to Menu":
        await update.message.reply_text("Welcome back!", reply_markup=main_kb(admin))
        return
    if txt == "Admin Panel" and admin:
        await update.message.reply_text("Admin Panel", reply_markup=admin_kb())
        return
    if txt == "Add Category" and admin:
        d["state"] = "add_cat"
        await update.message.reply_text("Category nam pathan:", reply_markup=admin_kb())
        return
    if txt == "Add Product" and admin:
        d["state"] = "add_prod_cat"
        await update.message.reply_text("Kon category? " + ", ".join(db["cats"].keys()), reply_markup=admin_kb())
        return
    if txt == "Edit Price" and admin:
        d["state"] = "edit_price"
        await update.message.reply_text("Format: Category | Index | Dam", reply_markup=admin_kb())
        return
    if txt == "Edit Stock" and admin:
        d["state"] = "edit_stock"
        await update.message.reply_text("Format: Category | Index | Stock", reply_markup=admin_kb())
        return
    if txt == "Delete Product" and admin:
        d["state"] = "del_prod"
        await update.message.reply_text("Format: Category | Index", reply_markup=admin_kb())
        return
    if txt == "All Products" and admin:
        msg = "All Products:\n"
        for cat, prods in db["cats"].items():
            msg += "--- " + cat + " ---\n"
            for i, p in enumerate(prods):
                msg += str(i) + ": " + p["name"] + " | " + str(p["price"]) + " | " + str(p["stock"]) + "\n"
        await update.message.reply_text(msg, reply_markup=admin_kb())
        return
    if txt == "Set Payment" and admin:
        d["state"] = "set_pay"
        await update.message.reply_text("Format: bKash | 017XXX", reply_markup=admin_kb())
        return
    if txt == "Set Referral" and admin:
        d["state"] = "set_ref"
        await update.message.reply_text("Join bonus koto? Sudhu sonkha pathan", reply_markup=admin_kb())
        return
    if txt == "Pending Deposit" and admin:
        pend = [x for x in db["deposits"] if x["status"] == "pending"]
        if not pend:
            await update.message.reply_text("Kono pending nei", reply_markup=admin_kb())
            return
        msg = "Pending:\n"
        for x in pend:
            msg += "ID:" + str(x["user_id"]) + " | " + x["method"] + " | " + x["trxid"] + "\n"
        msg += "Approve: UserID | Amount"
        d["state"] = "approve"
        await update.message.reply_text(msg, reply_markup=admin_kb())
        return
    if txt == "Broadcast" and admin:
        d["state"] = "broadcast"
        await update.message.reply_text("Ki message pathaben?", reply_markup=admin_kb())
        return
    if txt == "All Services":
        kb = [[InlineKeyboardButton(c, callback_data="cat_" + c)] for c in db["cats"]]
        await update.message.reply_text("All Services:", reply_markup=InlineKeyboardMarkup(kb))
        return
    if txt == "Profile":
        await update.message.reply_text("Profile\nID:" + str(user.id) + "\nBalance:" + str(u["balance"]) + "\nOrders:" + str(u["orders"]) + "\nRefs:" + str(u["refs"]))
        return
    if txt == "Support":
        await update.message.reply_text("Support: @YourSupport")
        return
    if txt == "Get Code":
        await update.message.reply_text("Referral Link:\nhttps://t.me/YOUR_BOT_USERNAME?start=" + str(user.id))
        return
    if txt == "Referral":
        await update.message.reply_text("Referral Join Bonus: " + str(db["settings"]["ref_join"]))
        return
    if txt == "Deposit":
        kb = [[InlineKeyboardButton("bKash", callback_data="pay_bKash"), InlineKeyboardButton("Nagad", callback_data="pay_Nagad")]]
        await update.message.reply_text("Deposit:", reply_markup=InlineKeyboardMarkup(kb))
        return
    if txt == "Restart Bot":
        await update.message.reply_text("Restart hoye gese", reply_markup=main_kb(admin))
        return
async def button(update, context):
    q = update.callback_query
    await q.answer()
    user = q.from_user
    u = get_user(user.id)
    data = q.data
    if data == "home":
        await q.edit_message_text("Welcome back!")
        return
    if data.startswith("cat_"):
        cat = data.replace("cat_", "")
        prods = db["cats"].get(cat, [])
        if not prods:
            await q.edit_message_text(cat + " stock e nei")
            return
        msg = cat + "\n"
        kb = []
        for i, p in enumerate(prods):
            msg += str(i) + ". " + p["name"] + " - " + str(p["price"]) + " | " + str(p["stock"]) + "\n"
            kb.append([InlineKeyboardButton("Buy " + p["name"], callback_data="buy_" + cat + "_" + str(i))])
        kb.append([InlineKeyboardButton("Back", callback_data="home")])
        await q.edit_message_text(msg, reply_markup=InlineKeyboardMarkup(kb))
        return
    if data.startswith("buy_"):
        _, cat, idx = data.split("_")
        p = db["cats"][cat][int(idx)]
        if u["balance"] < p["price"]:
            await q.edit_message_text("Balance kom! Dam " + str(p["price"]))
            return
        if p["stock"] <= 0:
            await q.edit_message_text("Stock ses!")
            return
        u["balance"] -= p["price"]
        u["orders"] += 1
        p["stock"] -= 1
        save_db()
        await q.edit_message_text("Kena sofol!\n" + p["name"] + "\nDetails: " + p["details"] + "\nBalance: " + str(u["balance"]))
        return
    if data.startswith("pay_"):
        method = data.replace("pay_", "")
        num = db["payments"].get(method, "")
        kb = [[InlineKeyboardButton("Ami Taka Pathaisi", callback_data="sent_" + method)]]
        await q.edit_message_text(method + " Number: " + num + "\nTaka pathiye TrxID pathan", reply_markup=InlineKeyboardMarkup(kb))
        return
    if data.startswith("sent_"):
        context.user_data["state"] = "deposit_trx"
        context.user_data["pay"] = data.replace("sent_", "")
        await q.edit_message_text("TrxID pathan:")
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
    main()
