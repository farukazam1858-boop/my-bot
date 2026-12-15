import sqlite3, random, string, time
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, MessageHandler, ContextTypes, filters

BOT_TOKEN = "PASTE_YOUR_BOT_TOKEN_HERE"
ADMIN_ID = 123456789
SUPPORT = "@Faruk_Azam"
BKASH_NUMBER = "01759286388"
FORCE_JOIN = "https://t.me/DGT_STR_SHOP_UPDATE"
RATE = 132
REFERRAL_PERCENT = 5

con = sqlite3.connect("shop.db", check_same_thread=False)
cur = con.cursor()
cur.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT, balance REAL DEFAULT 0, referral_by INTEGER, total_deposit REAL DEFAULT 0, total_order INTEGER DEFAULT 0)")
cur.execute("CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, price REAL, stock TEXT)")
cur.execute("CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, product TEXT, item TEXT, price REAL, time TEXT)")
cur.execute("CREATE TABLE IF NOT EXISTS deposits (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, amount REAL, trx TEXT, status TEXT DEFAULT 'pending')")
con.commit()

if cur.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
    defaults = [
        ("🔐 VPN - 1 Month", 2.5, "vpn1|vpn2|vpn3"),
        ("🌐 Proxy - 1 Month", 1.5, "proxy1|proxy2"),
        ("📧 Trusted Mail", 1.0, "mail1|mail2|mail3"),
        ("📧 Outlook Mail", 0.8, "outlook1|outlook2"),
        ("🌍 Domain Mail", 1.2, "domain1|domain2"),
    ]
    cur.executemany("INSERT INTO products (name, price, stock) VALUES (?,?,?)", defaults)
    con.commit()

def get_user(uid, username=""):
    u = cur.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not u:
        cur.execute("INSERT INTO users (id, username) VALUES (?,?)", (uid, username))
        con.commit()
        u = cur.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return u

def main_menu():
    kb = [
        [InlineKeyboardButton("🛒 BUY PRODUCTS", callback_data="buy")],
        [InlineKeyboardButton("👤 PROFILE", callback_data="profile"), InlineKeyboardButton("🔑 TOKEN CODE", callback_data="token")],
        [InlineKeyboardButton("💰 DEPOSIT", callback_data="deposit"), InlineKeyboardButton("💳 BALANCE", callback_data="balance")],
        [InlineKeyboardButton("📦 ORDERS", callback_data="orders"), InlineKeyboardButton("👥 REFERRAL", callback_data="referral")],
        [InlineKeyboardButton("🆘 SUPPORT", callback_data="support")],
    ]
    return InlineKeyboardMarkup(kb)

def admin_menu():
    kb = [
        [InlineKeyboardButton("📦 Add Product", callback_data="admin_add"), InlineKeyboardButton("🗑️ Delete Product", callback_data="admin_del")],
        [InlineKeyboardButton("💰 Pending Deposit", callback_data="admin_deposit"), InlineKeyboardButton("👤 Users", callback_data="admin_users")],
        [InlineKeyboardButton("➕ Add Balance", callback_data="admin_addbal"), InlineKeyboardButton("📢 Broadcast", callback_data="admin_broadcast")],
        [InlineKeyboardButton("📊 Stats", callback_data="admin_stats"), InlineKeyboardButton("🏠 Main Menu", callback_data="home")],
    ]
    return InlineKeyboardMarkup(kb)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    username = update.effective_user.username or ""
    if context.args:
        try:
            ref = int(context.args[0].replace("ref_", ""))
            if ref != uid:
                get_user(ref)
                u = get_user(uid, username)
                if not u[3]:
                    cur.execute("UPDATE users SET referral_by=? WHERE id=?", (ref, uid)); con.commit()
        except: pass
    get_user(uid, username)
    text = f"""👋 Welcome to **DIGITAL STORE SHOP** 🛒

🔥 VPN | Proxy | Trusted Mail | Outlook | Domain Mail
💲 Rate: 1$ = {RATE}৳
🆘 Support: {SUPPORT}

⚠️ প্রথমে আমাদের আপডেট চ্যানেলে Join করো:
{FORCE_JOIN}

নিচে থেকে একটা অপশন বেছে নাও 👇"""
    await update.message.reply_text(text, reply_markup=main_menu(), parse_mode="Markdown")

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    data = q.data
    get_user(uid, q.from_user.username or "")

    if data == "home":
        await q.edit_message_text("🏠 **MAIN MENU**\n\nনিচে থেকে বেছে নাও 👇", reply_markup=main_menu(), parse_mode="Markdown")
        return

    if data == "buy":
        rows = cur.execute("SELECT id, name, price, stock FROM products").fetchall()
        if not rows:
            await q.edit_message_text("❌ কোনো প্রোডাক্ট নাই।", reply_markup=main_menu()); return
        kb = []
        for pid, name, price, stock in rows:
            count = len([s for s in stock.split("|") if s.strip()]) if stock else 0
            kb.append([InlineKeyboardButton(f"{name} - ${price} | Stock: {count}", callback_data=f"buy_{pid}")])
        kb.append([InlineKeyboardButton("🔙 Back", callback_data="home")])
        await q.edit_message_text("🛒 **BUY PRODUCTS**\n\nপ্রোডাক্ট বেছে নাও:", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")
        return

    if data.startswith("buy_"):
        pid = int(data.split("_")[1])
        p = cur.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
        if not p: return
        kb = [[InlineKeyboardButton("✅ Buy Now", callback_data=f"confirm_{pid}")], [InlineKeyboardButton("🔙 Back", callback_data="buy")]]
        await q.edit_message_text(f"📦 **{p[1]}**\n💲 Price: ${p[2]} = {int(p[2]*RATE)}৳\n\nকিনতে চাইলে Buy Now চাপো।", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")
        return

    if data.startswith("confirm_"):
        pid = int(data.split("_")[1])
        p = cur.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
        u = get_user(uid)
        if u[2] < p[2]:
            await q.edit_message_text(f"❌ ব্যালেন্স কম!\nতোমার ব্যালেন্স: ${u[2]}\nলাগবে: ${p[2]}\n\nপ্রথমে Deposit করো।", reply_markup=main_menu()); return
        stock = [s for s in p[3].split("|") if s.strip()]
        if not stock:
            await q.edit_message_text("❌ Stock শেষ!", reply_markup=main_menu()); return
        item = stock.pop(0)
        new_stock = "|".join(stock)
        new_bal = u[2] - p[2]
        cur.execute("UPDATE users SET balance=? WHERE id=?", (new_bal, uid))
        cur.execute("UPDATE products SET stock=? WHERE id=?", (new_stock, pid))
        cur.execute("INSERT INTO orders (user_id, product, item, price, time) VALUES (?,?,?,?,?)", (uid, p[1], item, p[2], time.strftime("%Y-%m-%d %H:%M")))
        if u[3]:
            comm = p[2] * REFERRAL_PERCENT / 100
            cur.execute("UPDATE users SET balance=balance+? WHERE id=?", (comm, u[3])); con.commit()
        con.commit()
        await q.edit_message_text(f"✅ **Order Success!**\n\n📦 Product: {p[1]}\n🔑 Item: `{item}`\n💲 Price: ${p[2]}\n💳 New Balance: ${new_bal:.2f}", reply_markup=main_menu(), parse_mode="Markdown")
        return

    if data == "profile":
        u = get_user(uid)
        await q.edit_message_text(f"👤 **PROFILE**\n\n🆔 ID: `{uid}`\n👤 Username: @{q.from_user.username or 'N/A'}\n💳 Balance: ${u[2]:.2f} = {int(u[2]*RATE)}৳\n📦 Total Order: {u[5]}\n💰 Total Deposit: ${u[4]:.2f}", reply_markup=main_menu(), parse_mode="Markdown")
        return

    if data == "balance":
        u = get_user(uid)
        await q.edit_message_text(f"💳 **BALANCE**\n\n💲 Balance: ${u[2]:.2f}\n🇧🇩 Taka: {int(u[2]*RATE)}৳", reply_markup=main_menu(), parse_mode="Markdown")
        return

    if data == "deposit":
        await q.edit_message_text(f"💰 **DEPOSIT**\n\n📱 bKash Send Money: `{BKASH_NUMBER}`\n💲 Rate: 1$ = {RATE}৳\n\nপেমেন্ট করে এইভাবে পাঠাও:\n`Amount TrxID`\nযেমন: `132 ABC123XYZ`\n\nউদাহরণ: 132 টাকা = 1$", reply_markup=main_menu(), parse_mode="Markdown")
        context.user_data["waiting"] = "deposit"
        return

    if data == "orders":
        rows = cur.execute("SELECT product, item, price, time FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10", (uid,)).fetchall()
        if not rows:
            await q.edit_message_text("📦 কোনো Order নাই।", reply_markup=main_menu()); return
        txt = "📦 **MY ORDERS**\n\n"
        for r in rows: txt += f"• {r[0]} | {r[1]} | ${r[2]} | {r[3]}\n"
        await q.edit_message_text(txt, reply_markup=main_menu(), parse_mode="Markdown")
        return

    if data == "referral":
        link = f"https://t.me/{context.bot.username}?start=ref_{uid}"
        await q.edit_message_text(f"👥 **REFERRAL**\n\n🔗 তোমার লিংক:\n`{link}`\n\n💰 তোমার লিংক দিয়ে কেউ কিনলে তুমি পাবা {REFERRAL_PERCENT}% কমিশন!", reply_markup=main_menu(), parse_mode="Markdown")
        return

    if data == "token":
        await q.edit_message_text("🔑 **TOKEN CODE**\n\nতোমার নিজের মেইলের জন্য Token Code বানাতে এই ফরম্যাটে পাঠাও:\n\n`Email | Password | Refresh Token | Client ID`\n\n⚠️ এটা শুধু তোমার নিজের মেইলের জন্য।\n\nউদাহরণ:\n`test@gmail.com | pass123 | refresh_xxx | client_xxx`", reply_markup=main_menu(), parse_mode="Markdown")
        context.user_data["waiting"] = "token"
        return

    if data == "support":
        await q.edit_message_text(f"🆘 **SUPPORT**\n\n📩 Admin: {SUPPORT}\n📢 Channel: {FORCE_JOIN}\n\nযেকোনো সমস্যায় Admin কে মেসেজ দাও।", reply_markup=main_menu(), parse_mode="Markdown")
        return

    if uid != ADMIN_ID and data.startswith("admin"):
        await q.edit_message_text("❌ তুমি Admin না!", reply_markup=main_menu()); return

    if data == "admin_deposit":
        rows = cur.execute("SELECT id, user_id, amount, trx FROM deposits WHERE status='pending'").fetchall()
        if not rows:
            await q.edit_message_text("✅ কোনো Pending Deposit নাই।", reply_markup=admin_menu()); return
        kb = []
        for r in rows:
            kb.append([InlineKeyboardButton(f"User {r[1]} - ${r[2]} - {r[3]}", callback_data=f"dep_{r[0]}")])
        kb.append([InlineKeyboardButton("🔙 Back", callback_data="admin")])
        await q.edit_message_text("💰 **Pending Deposits**", reply_markup=InlineKeyboardMarkup(kb))
        return

    if data.startswith("dep_"):
        did = int(data.split("_")[1])
        d = cur.execute("SELECT * FROM deposits WHERE id=?", (did,)).fetchone()
        kb = [[InlineKeyboardButton("✅ Approve", callback_data=f"approve_{did}"), InlineKeyboardButton("❌ Reject", callback_data=f"reject_{did}")]]
        await q.edit_message_text(f"Deposit ID: {did}\nUser: {d[1]}\nAmount: ${d[2]}\nTrx: {d[3]}", reply_markup=InlineKeyboardMarkup(kb))
        return

    if data.startswith("approve_"):
        did = int(data.split("_")[1])
        d = cur.execute("SELECT * FROM deposits WHERE id=?", (did,)).fetchone()
        cur.execute("UPDATE deposits SET status='approved' WHERE id=?", (did,))
        cur.execute("UPDATE users SET balance=balance+?, total_deposit=total_deposit+? WHERE id=?", (d[2], d[2], d[1])); con.commit()
        await q.edit_message_text(f"✅ Approved ${d[2]} for User {d[1]}", reply_markup=admin_menu())
        try: await context.bot.send_message(d[1], f"✅ তোমার Deposit ${d[2]} Approve হয়েছে!")
        except: pass
        return

    if data.startswith("reject_"):
        did = int(data.split("_")[1])
        cur.execute("UPDATE deposits SET status='rejected' WHERE id=?", (did,)); con.commit()
        await q.edit_message_text("❌ Rejected", reply_markup=admin_menu()); return

    if data == "admin_stats":
        total_u = cur.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        total_d = cur.execute("SELECT SUM(amount) FROM deposits WHERE status='approved'").fetchone()[0] or 0
        total_o = cur.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        await q.edit_message_text(f"📊 **STATS**\n\n👤 Users: {total_u}\n💰 Total Deposit: ${total_d}\n📦 Total Orders: {total_o}", reply_markup=admin_menu(), parse_mode="Markdown")
        return

    if data == "admin":
        await q.edit_message_text("⚙️ **ADMIN PANEL**", reply_markup=admin_menu(), parse_mode="Markdown")
        return

async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    txt = update.message.text.strip()
    waiting = context.user_data.get("waiting")

    if waiting == "deposit":
        try:
            parts = txt.split()
            amt_taka = float(parts[0]); trx = parts[1]
            amt_usd = amt_taka / RATE
            cur.execute("INSERT INTO deposits (user_id, amount, trx) VALUES (?,?,?)", (uid, amt_usd, trx)); con.commit()
            context.user_data["waiting"] = None
            await update.message.reply_text(f"⏳ Deposit Request পাঠানো হয়েছে!\n💲 ${amt_usd:.2f}\n🔖 Trx: {trx}\n\nAdmin Approve করলে ব্যালেন্স যোগ হবে।", reply_markup=main_menu())
            try: await context.bot.send_message(ADMIN_ID, f"💰 New Deposit!\nUser: {uid}\nAmount: ${amt_usd:.2f}\nTrx: {trx}\n\n/admin দিয়ে Approve করো।")
            except: pass
        except:
            await update.message.reply_text("❌ ভুল ফরম্যাট! এইভাবে পাঠাও: `132 ABC123`", reply_markup=main_menu())
        return

    if waiting == "token":
        if "|" in txt:
            code = "".join(random.choices(string.ascii_uppercase + string.digits, k=16))
            context.user_data["waiting"] = None
            await update.message.reply_text(f"🔑 **YOUR TOKEN CODE**\n\n`{code}`\n\n⚠️ এই কোডটা সেভ করে রাখো। এটা তোমার নিজের মেইলের জন্য।", reply_markup=main_menu(), parse_mode="Markdown")
        else:
            await update.message.reply_text("❌ ফরম্যাট: `Email | Password | Refresh Token | Client ID`", reply_markup=main_menu())
        return

    if txt == "/admin" and uid == ADMIN_ID:
        await update.message.reply_text("⚙️ **ADMIN PANEL**", reply_markup=admin_menu(), parse_mode="Markdown")
        return

async def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    print("Bot Running...")
    await app.run_polling()

if __name__ == "__main__":
    import asyncio; asyncio.run(main())
