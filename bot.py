# DIGITAL STORE SHOP - Single Menu Version
# pip install python-telegram-bot==20.7

import sqlite3, random, string, asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, ContextTypes, filters

BOT_TOKEN = "PASTE_YOUR_BOT_TOKEN"
ADMIN_ID = 123456789  # তোমার Telegram ID
CHANNEL = "@DGT_STR_SHOP_UPDATE"
CHANNEL_LINK = "https://t.me/DGT_STR_SHOP_UPDATE"
SUPPORT = "@Faruk_Azam"
BKASH_NUMBER = "01759286388"
RATE = 132  # 1$ = 132 ৳
MIN_DEPOSIT = 20
REFERRAL_PERCENT = 5

conn = sqlite3.connect("shop.db", check_same_thread=False)
cur = conn.cursor()

cur.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, username TEXT, balance REAL DEFAULT 0, spent REAL DEFAULT 0, ref_by INTEGER DEFAULT 0, total_ref INTEGER DEFAULT 0, ref_bonus REAL DEFAULT 0, banned INTEGER DEFAULT 0, first_deposit_done INTEGER DEFAULT 0)")
cur.execute("CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, price REAL, stock TEXT DEFAULT '', category TEXT DEFAULT 'main', active INTEGER DEFAULT 1)")
cur.execute("CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, product TEXT, price REAL, item TEXT, status TEXT DEFAULT 'Done', date TEXT)")
cur.execute("CREATE TABLE IF NOT EXISTS deposits (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, method TEXT, taka REAL, usd REAL, trxid TEXT, photo TEXT, status TEXT DEFAULT 'pending')")
conn.commit()

# ডিফল্ট প্রোডাক্ট - OTP বেচা না, শুধু লিগ্যাল প্রোডাক্ট
def seed():
    cur.execute("SELECT COUNT(*) FROM products")
    if cur.fetchone()[0] == 0:
        items = [
            ("VPN", 1.5), ("Proxy", 1.0),
            ("Trusted Mail", 0.5), ("Other Domain Mail", 0.4),
            ("Recovery Added Mail", 0.6), ("Outlook / Hotmail", 0.5),
            ("Outlook Domain", 0.7), ("Facebook ID", 2.0),
            ("Number", 1.2),
        ]
        for n, p in items:
            cur.execute("INSERT INTO products (name, price, stock) VALUES (?,?,?)", (n, p, "demo1@gmail.com:pass123\ndemo2@gmail.com:pass123"))
        conn.commit()
seed()

def get_user(uid, username=""):
    cur.execute("SELECT * FROM users WHERE user_id=?", (uid,))
    u = cur.fetchone()
    if not u:
        cur.execute("INSERT INTO users (user_id, username) VALUES (?,?)", (uid, username))
        conn.commit()
        cur.execute("SELECT * FROM users WHERE user_id=?", (uid,))
        u = cur.fetchone()
    return u

def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛒 BUY PRODUCTS", callback_data="buy")],
        [InlineKeyboardButton("👤 PROFILE", callback_data="profile"), InlineKeyboardButton("🔗 TOKEN CODE", callback_data="tokencode")],
        [InlineKeyboardButton("💲 DEPOSIT", callback_data="deposit"), InlineKeyboardButton("🌟 BALANCE", callback_data="balance")],
        [InlineKeyboardButton("🛍️ ORDERS", callback_data="orders"), InlineKeyboardButton("🎁 REFERRAL", callback_data="referral")],
        [InlineKeyboardButton("✈️ SUPPORT", callback_data="support")],
    ])

async def check_join(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    try:
        m = await context.bot.get_chat_member(CHANNEL, uid)
        if m.status in ["left", "kicked"]:
            return False
    except:
        return False
    return True

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    args = context.args
    ref_by = 0
    if args and args[0].startswith("ref_"):
        try: ref_by = int(args[0].replace("ref_", ""))
        except: ref_by = 0
    u = get_user(user.id, user.username or "")
    if ref_by and ref_by != user.id and u[4] == 0:
        cur.execute("UPDATE users SET ref_by=? WHERE user_id=?", (ref_by, user.id))
        cur.execute("UPDATE users SET total_ref=total_ref+1 WHERE user_id=?", (ref_by,))
        conn.commit()
    if not await check_join(update, context):
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("📢 Join Channel", url=CHANNEL_LINK)], [InlineKeyboardButton("✅ Joined - Check Again", callback_data="check_join")]])
        await update.message.reply_text(f"👋 স্বাগতম {user.first_name}\n\n**DIGITAL STORE SHOP** ব্যবহার করতে চ্যানেলে Join করতে হবে।", reply_markup=kb, parse_mode="Markdown")
        return
    await update.message.reply_text(
        f"👋 স্বাগতম {user.first_name}\n\n🛍️ **DIGITAL STORE SHOP**\nPremium VPN, Proxy, Trusted Mail & More\n\nনিচ থেকে সিলেক্ট করুন 👇",
        reply_markup=main_menu(), parse_mode="Markdown")

async def show_menu(query, text):
    await query.edit_message_text(text, reply_markup=main_menu(), parse_mode="Markdown")

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    data = q.data
    user = get_user(uid, q.from_user.username or "")

    if data == "check_join":
        if await check_join(update, context):
            await q.edit_message_text("✅ Join Done! Welcome to DIGITAL STORE SHOP", reply_markup=main_menu())
        else:
            await q.answer("❌ এখনো Join করো নাই!", show_alert=True)
        return

    if data == "buy":
        cur.execute("SELECT id, name, price FROM products WHERE active=1")
        rows = cur.fetchall()
        kb = []
        for i in range(0, len(rows), 2):
            row = [InlineKeyboardButton(f"{rows[i][1]} - ${rows[i][2]}", callback_data=f"p_{rows[i][0]}")]
            if i+1 < len(rows):
                row.append(InlineKeyboardButton(f"{rows[i+1][1]} - ${rows[i+1][2]}", callback_data=f"p_{rows[i+1][0]}"))
            kb.append(row)
        kb.append([InlineKeyboardButton("🔙 Back", callback_data="back")])
        await q.edit_message_text("🛒 **BUY PRODUCTS**\n\nপ্রোডাক্ট সিলেক্ট করুন:", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")
        return

    if data.startswith("p_"):
        pid = int(data.split("_")[1])
        cur.execute("SELECT name, price, stock FROM products WHERE id=?", (pid,))
        name, price, stock = cur.fetchone()
        context.user_data["buy_id"] = pid
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(f"✅ Buy Now - ${price}", callback_data=f"confirm_{pid}")], [InlineKeyboardButton("🔙 Back", callback_data="buy")]])
        await q.edit_message_text(f"📦 **{name}**\n💲 Price: ${price} (~{int(price*RATE)} ৳)\n\nকিনতে চাইলে Buy Now চাপুন", reply_markup=kb, parse_mode="Markdown")
        return

    if data.startswith("confirm_"):
        pid = int(data.split("_")[1])
        cur.execute("SELECT name, price, stock FROM products WHERE id=?", (pid,))
        name, price, stock = cur.fetchone()
        if user[2] < price:
            await q.edit_message_text(f"❌ Balance কম! দরকার ${price}, আছে ${user[2]}\n\nDeposit করুন।", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💲 Deposit", callback_data="deposit")], [InlineKeyboardButton("🔙 Back", callback_data="back")]]))
            return
        items = stock.split("\n")
        item = items[0] if items else "No Stock"
        new_stock = "\n".join(items[1:])
        cur.execute("UPDATE products SET stock=? WHERE id=?", (new_stock, pid))
        cur.execute("UPDATE users SET balance=balance-?, spent=spent+? WHERE user_id=?", (price, price, uid))
        import datetime
        cur.execute("INSERT INTO orders (user_id, product, price, item, date) VALUES (?,?,?,?,?)", (uid, name, price, item, str(datetime.datetime.now())[:19]))
        conn.commit()
        await q.edit_message_text(f"✅ **Order Done!**\n\n📦 {name}\n🔑 Item:\n`{item}`\n\nধন্যবাদ!", reply_markup=main_menu(), parse_mode="Markdown")
        return

    if data == "profile":
        await q.edit_message_text(
            f"👤 **PROFILE**\n\n🆔 User ID: `{uid}`\n👤 Username: @{q.from_user.username or 'N/A'}\n💰 Balance: ${user[2]:.2f} (~{int(user[2]*RATE)} ৳)\n💸 Spent: ${user[3]:.2f}\n👥 Total Referral: {user[5]}\n🎁 Referral Bonus: ${user[6]:.2f}",
            reply_markup=main_menu(), parse_mode="Markdown")
        return

    if data == "tokencode":
        context.user_data["step"] = "tokencode"
        await q.edit_message_text(
            "🔗 **TOKEN CODE**\n\nতোমার নিজের মেইলের টোকেন নিতে চাইলে এই ফরম্যাটে পাঠাও:\n\n`Email | Password | Refresh Token | Client ID`\n\nউদাহরণ:\n`demo@gmail.com | pass123 | 1//xxx | 123.apps.googleusercontent.com`",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back")]]), parse_mode="Markdown")
        return

    if data == "balance":
        await q.edit_message_text(
            f"🌟 **BALANCE**\n\n💰 Available: ${user[2]:.2f} (~{int(user[2]*RATE)} ৳)\n💸 Spent: ${user[3]:.2f}\n\nRate: 1$ = {RATE} ৳",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💲 Deposit", callback_data="deposit")], [InlineKeyboardButton("🔙 Back", callback_data="back")]]), parse_mode="Markdown")
        return

    if data == "deposit":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📱 bKash", callback_data="dep_bKash"), InlineKeyboardButton("📱 Nagad", callback_data="dep_Nagad")],
            [InlineKeyboardButton("📱 Rocket", callback_data="dep_Rocket"), InlineKeyboardButton("💰 Binance", callback_data="dep_Binance")],
            [InlineKeyboardButton("🔙 Back", callback_data="back")],
        ])
        await q.edit_message_text(f"💲 **DEPOSIT**\n\nRate: 1$ = {RATE} ৳\nMinimum: bKash / Nagad {MIN_DEPOSIT} ৳\n\nMethod সিলেক্ট করুন:", reply_markup=kb, parse_mode="Markdown")
        return

    if data.startswith("dep_"):
        method = data.replace("dep_", "")
        context.user_data["dep_method"] = method
        context.user_data["step"] = "dep_amount"
        if method == "Binance":
            txt = f"💰 **Binance Deposit**\n\nMinimum: 1$\nRate: 1$ = {RATE} ৳\n\nকত $ পাঠাতে চাও? শুধু সংখ্যা লিখো:"
        else:
            txt = f"📱 **{method} Deposit**\n\nNumber: `{BKASH_NUMBER}`\nRate: 1$ = {RATE} ৳\nMinimum: {MIN_DEPOSIT} ৳\n\nপ্রথমে {method} এ টাকা পাঠাও, তারপর কত টাকা পাঠাইছো লিখো:"
        await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="deposit")]]), parse_mode="Markdown")
        return

    if data == "orders":
        cur.execute("SELECT product, price, item, date FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10", (uid,))
        rows = cur.fetchall()
        txt = "🛍️ **MY ORDERS**\n\n"
        if not rows: txt += "কোনো অর্ডার নাই।"
        else:
            for r in rows: txt += f"• {r[0]} - ${r[1]} - {r[3]}\n`{r[2]}`\n\n"
        await q.edit_message_text(txt, reply_markup=main_menu(), parse_mode="Markdown")
        return

    if data == "referral":
        link = f"https://t.me/{(await context.bot.get_me()).username}?start=ref_{uid}"
        await q.edit_message_text(
            f"🎁 **REFERRAL**\n\n👥 Total Referral: {user[5]}\n💰 Bonus: ${user[6]:.2f}\n\nতোমার রেফার করা ইউজার প্রথম Deposit করলে তুমি {REFERRAL_PERCENT}% বোনাস পাবা।\n\n🔗 Link:\n`{link}`",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📤 Share Link", url=f"https://t.me/share/url?url={link}&text=Join DIGITAL STORE SHOP")], [InlineKeyboardButton("🔙 Back", callback_data="back")]]), parse_mode="Markdown")
        return

    if data == "support":
        await q.edit_message_text(f"✈️ **SUPPORT**\n\nকোনো সমস্যা হলে মেসেজ করো:\n{SUPPORT}", reply_markup=main_menu(), parse_mode="Markdown")
        return

    if data == "back":
        await q.edit_message_text("🛍️ **DIGITAL STORE SHOP**\n\nনিচ থেকে সিলেক্ট করুন 👇", reply_markup=main_menu(), parse_mode="Markdown")
        return

    # ADMIN
    if data == "admin":
        if uid != ADMIN_ID: return
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📦 Products", callback_data="adm_products"), InlineKeyboardButton("📦 Add Product", callback_data="adm_addprod")],
            [InlineKeyboardButton("💲 Deposits", callback_data="adm_deps"), InlineKeyboardButton("👥 Users", callback_data="adm_users")],
            [InlineKeyboardButton("📢 Broadcast", callback_data="adm_broadcast"), InlineKeyboardButton("📊 Stats", callback_data="adm_stats")],
            [InlineKeyboardButton("🔙 Back", callback_data="back")],
        ])
        await q.edit_message_text("🛠️ **ADMIN PANEL**", reply_markup=kb, parse_mode="Markdown")
        return
    if data == "adm_deps":
        cur.execute("SELECT id, user_id, method, taka, usd, trxid FROM deposits WHERE status='pending'")
        rows = cur.fetchall()
        if not rows:
            await q.edit_message_text("কোনো Pending Deposit নাই।", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin")]]))
            return
        kb = []
        for r in rows:
            kb.append([InlineKeyboardButton(f"#{r[0]} {r[2]} {r[3]}৳ User:{r[1]}", callback_data=f"depview_{r[0]}")])
        kb.append([InlineKeyboardButton("🔙 Back", callback_data="admin")])
        await q.edit_message_text("💲 **Pending Deposits**", reply_markup=InlineKeyboardMarkup(kb))
        return
    if data.startswith("depview_"):
        did = int(data.split("_")[1])
        cur.execute("SELECT user_id, method, taka, usd, trxid, photo FROM deposits WHERE id=?", (did,))
        u, m, t, usd, trx, photo = cur.fetchone()
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Approve", callback_data=f"depok_{did}"), InlineKeyboardButton("❌ Reject", callback_data=f"depno_{did}")], [InlineKeyboardButton("🔙 Back", callback_data="adm_deps")]])
        await q.edit_message_text(f"Deposit #{did}\nUser: {u}\nMethod: {m}\nTaka: {t} ৳\nUSD: ${usd}\nTrxID: {trx}", reply_markup=kb)
        if photo:
            try: await context.bot.send_photo(uid, photo, caption=f"Deposit #{did} Screenshot")
            except: pass
        return
    if data.startswith("depok_"):
        did = int(data.split("_")[1])
        cur.execute("SELECT user_id, usd, method FROM deposits WHERE id=?", (did,))
        u, usd, m = cur.fetchone()
        cur.execute("UPDATE deposits SET status='approved' WHERE id=?", (did,))
        # Referral Bonus - শুধু প্রথম Deposit এ
        cur.execute("SELECT ref_by, first_deposit_done FROM users WHERE user_id=?", (u,))
        ref_by, done = cur.fetchone()
        if ref_by and done == 0:
            bonus = usd * REFERRAL_PERCENT / 100
            cur.execute("UPDATE users SET balance=balance+?, ref_bonus=ref_bonus+? WHERE user_id=?", (bonus, bonus, ref_by))
            try: await context.bot.send_message(ref_by, f"🎁 Referral Bonus! তোমার রেফার করা ইউজার Deposit করছে। তুমি পাইছো ${bonus:.2f}")
            except: pass
        cur.execute("UPDATE users SET balance=balance+?, first_deposit_done=1 WHERE user_id=?", (usd, u))
        conn.commit()
        try: await context.bot.send_message(u, f"✅ **Deposit Approved!**\n\n💰 ${usd:.2f} তোমার Balance এ Add হয়েছে।\nধন্যবাদ DIGITAL STORE SHOP ব্যবহার করার জন্য।", parse_mode="Markdown")
        except: pass
        await q.edit_message_text("✅ Approved!", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="adm_deps")]]))
        return
    if data.startswith("depno_"):
        did = int(data.split("_")[1])
        cur.execute("SELECT user_id FROM deposits WHERE id=?", (did,))
        u = cur.fetchone()[0]
        cur.execute("UPDATE deposits SET status='rejected' WHERE id=?", (did,))
        conn.commit()
        try: await context.bot.send_message(u, "❌ **Deposit Rejected!**\n\nTrxID / Screenshot ঠিক নাই। আবার সঠিকভাবে পাঠাও বা Support এ মেসেজ করো: " + SUPPORT, parse_mode="Markdown")
        except: pass
        await q.edit_message_text("❌ Rejected!", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="adm_deps")]]))
        return
    if data == "adm_products":
        cur.execute("SELECT id, name, price FROM products")
        rows = cur.fetchall()
        kb = [[InlineKeyboardButton(f"{r[1]} - ${r[2]}", callback_data=f"adm_p_{r[0]}")] for r in rows]
        kb.append([InlineKeyboardButton("🔙 Back", callback_data="admin")])
        await q.edit_message_text("📦 Products - একটা সিলেক্ট করে দাম / স্টক চেঞ্জ করো", reply_markup=InlineKeyboardMarkup(kb))
        return
    if data == "adm_users":
        cur.execute("SELECT user_id, username, balance FROM users ORDER BY user_id DESC LIMIT 20")
        rows = cur.fetchall()
        txt = "👥 **Users (Last 20)**\n\n"
        for r in rows: txt += f"ID: {r[0]} @{r[1]} Bal: ${r[2]:.2f}\n"
        txt += "\nBalance দিতে: `/addbal USERID AMOUNT`"
        await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin")]]), parse_mode="Markdown")
        return
    if data == "adm_stats":
        cur.execute("SELECT COUNT(*), SUM(balance), SUM(spent) FROM users")
        c, b, s = cur.fetchone()
        await q.edit_message_text(f"📊 **Stats**\n\nUsers: {c}\nTotal Balance: ${b or 0:.2f}\nTotal Spent: ${s or 0:.2f}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin")]]), parse_mode="Markdown")
        return
    if data == "adm_broadcast":
        context.user_data["step"] = "broadcast"
        await q.edit_message_text("📢 Broadcast মেসেজ পাঠাও:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin")]]))
        return
    if data == "adm_addprod":
        context.user_data["step"] = "addprod"
        await q.edit_message_text("📦 নতুন প্রোডাক্ট যোগ করতে এই ফরম্যাটে পাঠাও:\n\n`Name | Price`\nউদাহরণ: `VPN Pro | 2.5`", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin")]]), parse_mode="Markdown")
        return

async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    step = context.user_data.get("step", "")
    text = update.message.text or ""
    # Admin commands
    if text.startswith("/addbal") and uid == ADMIN_ID:
        try:
            _, tu, amt = text.split()
            cur.execute("UPDATE users SET balance=balance+? WHERE user_id=?", (float(amt), int(tu)))
            conn.commit()
            await update.message.reply_text(f"✅ {amt}$ Add Done to {tu}")
            try: await context.bot.send_message(int(tu), f"✅ Admin তোমাকে ${amt} দিয়েছে।")
            except: pass
        except: await update.message.reply_text("ভুল ফরম্যাট: /addbal USERID AMOUNT")
        return
    if text.startswith("/admin") and uid == ADMIN_ID:
        await update.message.reply_text("🛠️ ADMIN PANEL", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🛠️ Open Admin", callback_data="admin")]]))
        return
    if step == "broadcast" and uid == ADMIN_ID:
        cur.execute("SELECT user_id FROM users")
        for (u,) in cur.fetchall():
            try: await context.bot.send_message(u, f"📢 {text}")
            except: pass
        context.user_data["step"] = ""
        await update.message.reply_text("✅ Broadcast Done!")
        return
    if step == "addprod" and uid == ADMIN_ID:
        try:
            name, price = text.split("|")
            cur.execute("INSERT INTO products (name, price, stock) VALUES (?,?,?)", (name.strip(), float(price.strip()), ""))
            conn.commit()
            await update.message.reply_text(f"✅ Product Add: {name}")
        except: await update.message.reply_text("ভুল ফরম্যাট! Name | Price")
        context.user_data["step"] = ""
        return
    if step == "tokencode":
        if "|" in text:
            parts = [p.strip() for p in text.split("|")]
            if len(parts) >= 4:
                code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))
                await update.message.reply_text(f"✅ **TOKEN CODE Generated**\n\nEmail: {parts[0]}\nToken Code: `{code}`\n\nএই কোড দিয়ে তোমার নিজের মেইল ভেরিফাই করো।", reply_markup=main_menu(), parse_mode="Markdown")
                context.user_data["step"] = ""
                return
        await update.message.reply_text("❌ ভুল ফরম্যাট! আবার পাঠাও:\n`Email | Password | Refresh Token | Client ID`", parse_mode="Markdown")
        return
    if step == "dep_amount":
        try: amt = float(text)
        except:
            await update.message.reply_text("❌ শুধু সংখ্যা লিখো!")
            return
        method = context.user_data.get("dep_method", "bKash")
        if method == "Binance":
            usd = amt
            taka = amt * RATE
        else:
            if amt < MIN_DEPOSIT:
                await update.message.reply_text(f"❌ Minimum {MIN_DEPOSIT} ৳!")
                return
            taka = amt
            usd = amt / RATE
        context.user_data["dep_taka"] = taka
        context.user_data["dep_usd"] = usd
        context.user_data["step"] = "dep_proof"
        await update.message.reply_text(f"✅ Amount: {taka} ৳ = ${usd:.2f}\n\nএখন Screenshot + TrxID পাঠাও।\nScreenshot এর Caption এ TrxID লিখে দাও।", parse_mode="Markdown")
        return
    if step == "dep_proof":
        trxid = text
        photo = None
        if update.message.photo:
            photo = update.message.photo[-1].file_id
            trxid = update.message.caption or "No TrxID"
        method = context.user_data.get("dep_method", "bKash")
        cur.execute("INSERT INTO deposits (user_id, method, taka, usd, trxid, photo) VALUES (?,?,?,?,?,?)", (uid, method, context.user_data.get("dep_taka", 0), context.user_data.get("dep_usd", 0), trxid, photo))
        conn.commit()
        context.user_data["step"] = ""
        await update.message.reply_text("⏳ **Deposit Pending!**\n\nAdmin চেক করে Approve করবে। Approve হলে মেসেজ পাবা।", reply_markup=main_menu(), parse_mode="Markdown")
        try: await context.bot.send_message(ADMIN_ID, f"🔔 New Deposit!\nUser: {uid}\nMethod: {method}\nTaka: {context.user_data.get('dep_taka')} ৳\nTrxID: {trxid}\n/admin দিয়ে চেক করো")
        except: pass
        return

async def balance_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    u = get_user(update.effective_user.id, update.effective_user.username or "")
    await update.message.reply_text(f"🌟 Balance: ${u[2]:.2f} (~{int(u[2]*RATE)} ৳)\nSpent: ${u[3]:.2f}")
async def support_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"✈️ Support: {SUPPORT}")

def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("balance", balance_cmd))
    app.add_handler(CommandHandler("support", support_cmd))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT | filters.PHOTO, on_message))
    print("DIGITAL STORE SHOP Running...")
    app.run_polling()

if __name__ == "__main__":
    main()
