import os, sqlite3, hashlib, time, random
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

BOT_TOKEN = "YOUR_BOT_TOKEN"
ADMIN_ID = 123456789  # তোমার Telegram ID
CHANNEL = "@DGT_STR_SHOP_UPDATE"
CHANNEL_LINK = "https://t.me/DGT_STR_SHOP_UPDATE"
SUPPORT_USER = "@Faruk_Azam"
BKASH_NUMBER = "01759286388"
RATE = 132  # 1$ = 132 ৳
MIN_DEPOSIT = 20
REFERRAL_PERCENT = 5  # শুধু প্রথম deposit এ

DB = "shop.db"
con = sqlite3.connect(DB, check_same_thread=False)
cur = con.cursor()

cur.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT, balance REAL DEFAULT 0, spent REAL DEFAULT 0, ref_by INTEGER DEFAULT 0, referrals INTEGER DEFAULT 0, ref_bonus REAL DEFAULT 0, banned INTEGER DEFAULT 0, first_deposit INTEGER DEFAULT 0)")
cur.execute("CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, price REAL, stock TEXT DEFAULT '', active INTEGER DEFAULT 1)")
cur.execute("CREATE TABLE IF NOT EXISTS deposits (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, method TEXT, taka REAL, usd REAL, trxid TEXT, photo TEXT, status TEXT DEFAULT 'pending')")
cur.execute("CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, product TEXT, item TEXT, price REAL, date TEXT)")
cur.execute("CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY, v TEXT)")
con.commit()

# Default products - লিগ্যাল প্রোডাক্ট
for name, price in [("VPN", 2), ("Proxy", 1.5), ("Trusted Mail", 1), ("Outlook / Hotmail Mail", 1), ("Domain Mail", 1.2), ("Software License", 3)]:
    cur.execute("INSERT OR IGNORE INTO products (id, name, price) VALUES ((SELECT id FROM products WHERE name=?), ?, ?)", (name, name, price))
con.commit()

# ---------- Helpers ----------
def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛒 BUY PRODUCTS", callback_data="buy")],
        [InlineKeyboardButton("👤 PROFILE", callback_data="profile"), InlineKeyboardButton("🔗 TOKEN CODE", callback_data="tokencode")],
        [InlineKeyboardButton("💲 DEPOSIT", callback_data="deposit"), InlineKeyboardButton("🌟 BALANCE", callback_data="balance")],
        [InlineKeyboardButton("🛍️ ORDERS", callback_data="orders"), InlineKeyboardButton("🔗 REFERRAL", callback_data="referral")],
        [InlineKeyboardButton("✈️ SUPPORT", callback_data="support")],
    ])

def get_user(uid, username=""):
    cur.execute("SELECT * FROM users WHERE id=?", (uid,))
    r = cur.fetchone()
    if not r:
        cur.execute("INSERT INTO users (id, username) VALUES (?,?)", (uid, username))
        con.commit()
        return get_user(uid, username)
    return r

def is_banned(uid):
    u = get_user(uid)
    return u[7] == 1

async def check_join(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    try:
        m = await context.bot.get_chat_member(CHANNEL, uid)
        if m.status in ["left", "kicked"]:
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("📢 Join Channel", url=CHANNEL_LINK)], [InlineKeyboardButton("✅ Joined - Check", callback_data="check_join")]])
            if update.message:
                await update.message.reply_text(f"⚠️ প্রথমে আমাদের চ্যানেল Join করো ভাই\n\n{CHANNEL_LINK}\n\nJoin করে ✅ Joined চাপো", reply_markup=kb)
            else:
                await update.callback_query.edit_message_text(f"⚠️ প্রথমে চ্যানেল Join করো\n\n{CHANNEL_LINK}", reply_markup=kb)
            return False
    except:
        pass
    return True

# ---------- Start ----------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_join(update, context): return
    u = update.effective_user
    get_user(u.id, u.username or "")
    # Referral
    if context.args and context.args[0].startswith("ref_"):
        try:
            ref = int(context.args[0].replace("ref_", ""))
            if ref != u.id:
                cur.execute("UPDATE users SET ref_by=? WHERE id=? AND ref_by=0", (ref, u.id))
                con.commit()
        except: pass
    if is_banned(u.id):
        await update.message.reply_text("🚫 তুমি Ban আছো। Support এ যোগাযোগ করো।")
        return
    txt = f"👋 স্বাগতম, {u.first_name}\n\n🏪 *DIGITAL STORE SHOP*\n\nPremium VPN, Proxy, Trusted Mail, Outlook, Domain Mail পাবে এখানে।\n\nনিচ থেকে যেকোনো একটা বাছো 👇"
    await update.message.reply_text(txt, parse_mode="Markdown", reply_markup=main_menu())

# ---------- Callback ----------
async def cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    data = q.data
    if not await check_join(update, context): return
    if is_banned(uid):
        await q.edit_message_text("🚫 তুমি Ban আছো।"); return
    u = get_user(uid, q.from_user.username or "")

    if data == "check_join":
        await q.edit_message_text("✅ Joined! স্বাগতম DIGITAL STORE SHOP এ", reply_markup=main_menu()); return
    if data == "back":
        await q.edit_message_text("🏪 *DIGITAL STORE SHOP*\n\nনিচ থেকে বাছো 👇", parse_mode="Markdown", reply_markup=main_menu()); return

    if data == "buy":
        cur.execute("SELECT id, name, price FROM products WHERE active=1")
        rows = cur.fetchall()
        kb = []
        for i in range(0, len(rows), 2):
            row = []
            for pid, name, price in rows[i:i+2]:
                row.append(InlineKeyboardButton(f"{name} - ${price}", callback_data=f"p_{pid}"))
            kb.append(row)
        kb.append([InlineKeyboardButton("🔙 Back", callback_data="back")])
        await q.edit_message_text("🛒 *BUY PRODUCTS*\n\nপ্রোডাক্ট বাছো:", parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb)); return

    if data.startswith("p_"):
        pid = int(data.split("_")[1])
        cur.execute("SELECT name, price, stock FROM products WHERE id=?", (pid,))
        name, price, stock = cur.fetchone()
        stock_list = [s for s in stock.split("\n") if s.strip()] if stock else []
        txt = f"📦 *{name}*\n\n💲 Price: ${price} ~ {price*RATE:.0f} ৳\n📦 Stock: {len(stock_list)} টা আছে\n\nকিনতে চাইলে Buy চাপো।"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Buy Now", callback_data=f"buy_{pid}")], [InlineKeyboardButton("🔙 Back", callback_data="buy")]])
        await q.edit_message_text(txt, parse_mode="Markdown", reply_markup=kb); return

    if data.startswith("buy_"):
        pid = int(data.split("_")[1])
        cur.execute("SELECT name, price, stock FROM products WHERE id=?", (pid,))
        name, price, stock = cur.fetchone()
        if u[2] < price:
            await q.edit_message_text(f"❌ ব্যালেন্স কম!\n\nতোমার ব্যালেন্স: ${u[2]:.2f}\nদরকার: ${price}\n\nআগে Deposit করো।", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💲 Deposit", callback_data="deposit")], [InlineKeyboardButton("🔙 Back", callback_data="back")]])); return
        items = [s for s in stock.split("\n") if s.strip()] if stock else []
        if not items:
            await q.edit_message_text("❌ স্টক শেষ। পরে চেষ্টা করো।", reply_markup=main_menu()); return
        item = items.pop(0)
        cur.execute("UPDATE users SET balance=balance-?, spent=spent+? WHERE id=?", (price, price, uid))
        cur.execute("UPDATE products SET stock=? WHERE id=?", ("\n".join(items), pid))
        cur.execute("INSERT INTO orders (user_id, product, item, price, date) VALUES (?,?,?,?,?)", (uid, name, item, price, time.strftime("%Y-%m-%d %H:%M")))
        con.commit()
        await q.edit_message_text(f"✅ *Order Successful!*\n\n📦 {name}\n🔑 Item:\n`{item}`\n\n💲 ${price} কাটা হইছে।", parse_mode="Markdown", reply_markup=main_menu()); return

    if data == "profile":
        taka = u[2]*RATE
        txt = f"👤 *PROFILE*\n\n🆔 User ID: `{uid}`\n👤 Username: @{u[1] or 'N/A'}\n💰 Balance: ${u[2]:.2f} ~ {taka:.0f} ৳\n💸 Total Spent: ${u[3]:.2f}\n👥 Total Referral: {u[5]}\n🎁 Referral Bonus: ${u[6]:.2f}"
        await q.edit_message_text(txt, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back")]])); return

    if data == "balance":
        taka = u[2]*RATE
        txt = f"🌟 *BALANCE*\n\n✅ Available: ${u[2]:.2f} ~ {taka:.0f} ৳\n💸 Spent: ${u[3]:.2f}\n\nকম থাকলে Deposit করো।"
        await q.edit_message_text(txt, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("💲 Deposit", callback_data="deposit")], [InlineKeyboardButton("🔙 Back", callback_data="back")]])); return

    if data == "deposit":
        txt = f"💲 *DEPOSIT*\n\nRate: 132 ৳ = 1 $\nMinimum: bKash / Nagad / Rocket - 20 ৳\nBinance - 1 $\n\nমেথড বাছো:"
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📱 bKash", callback_data="dep_bKash"), InlineKeyboardButton("📱 Nagad", callback_data="dep_Nagad")],
            [InlineKeyboardButton("📱 Rocket", callback_data="dep_Rocket"), InlineKeyboardButton("🪙 Binance", callback_data="dep_Binance")],
            [InlineKeyboardButton("🔙 Back", callback_data="back")]
        ])
        await q.edit_message_text(txt, parse_mode="Markdown", reply_markup=kb); return

    if data.startswith("dep_"):
        method = data.split("_")[1]
        context.user_data["dep_method"] = method
        context.user_data["step"] = "dep_amount"
        if method == "Binance":
            await q.edit_message_text("🪙 *Binance Deposit*\n\nMinimum 1 $\n\nকত $ পাঠাবা? শুধু সংখ্যা লিখো, যেমন: 5", parse_mode="Markdown"); return
        await q.edit_message_text(f"📱 *{method} Deposit*\n\nNumber: `{BKASH_NUMBER}`\nRate: 132 ৳ = 1 $\nMinimum: 20 ৳\n\n1. এই নাম্বারে টাকা পাঠাও\n2. কত টাকা পাঠাইছো? সংখ্যা লিখো, যেমন: 100", parse_mode="Markdown"); return

    if data == "tokencode":
        context.user_data["step"] = "token"
        await q.edit_message_text("🔗 *TOKEN CODE*\n\nতোমার নিজের মেইলের জন্য টোকেন নিতে চাইলে এইভাবে পাঠাও:\n\n`Email | Password | Refresh Token | Client ID`\n\nযেমন:\n`test@gmail.com | pass123 | token123 | client123`\n\nOTP বেচা না, শুধু তোমার নিজের মেইলের টোকেন।", parse_mode="Markdown", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back")]])); return

    if data == "orders":
        cur.execute("SELECT product, item, price, date FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 10", (uid,))
        rows = cur.fetchall()
        if not rows:
            await q.edit_message_text("🛍️ এখনো কোনো Order নাই।", reply_markup=main_menu()); return
        txt = "🛍️ *ORDERS*\n\n"
        for p, it, pr, dt in rows:
            txt += f"• {p} - ${pr} - {dt}\n`{it}`\n\n"
        await q.edit_message_text(txt, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back")]])); return

    if data == "referral":
        bot = (await context.bot.get_me()).username
        link = f"https://t.me/{bot}?start=ref_{uid}"
        txt = f"🎁 *REFERRAL*\n\n👥 Total Referral: {u[5]}\n💰 Bonus: ${u[6]:.2f}\n📢 Bonus: 5% শুধু প্রথম Deposit এ\n\nতোমার লিংক:\n`{link}`\n\nলিংক শেয়ার করো, বন্ধু প্রথম Deposit করলেই তুমি 5% পাবা।"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("📤 Share Link", url=f"https://t.me/share/url?url={link}")], [InlineKeyboardButton("🔙 Back", callback_data="back")]])
        await q.edit_message_text(txt, parse_mode="Markdown", reply_markup=kb); return

    if data == "support":
        await q.edit_message_text(f"📞 *SUPPORT*\n\nকোনো সমস্যা হলে মেসেজ করো:\n{SUPPORT_USER}\n\nসাধারণত ১০-৩০ মিনিটের মধ্যে রিপ্লাই পাবা।", parse_mode="Markdown", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back")]])); return

    # --- Admin ---
    if data == "admin":
        if uid != ADMIN_ID: return
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📦 Products", callback_data="adm_products"), InlineKeyboardButton("💲 Deposits", callback_data="adm_deps")],
            [InlineKeyboardButton("👤 Users", callback_data="adm_users"), InlineKeyboardButton("📢 Broadcast", callback_data="adm_broadcast")],
            [InlineKeyboardButton("⚙️ Settings", callback_data="adm_settings"), InlineKeyboardButton("📊 Stats", callback_data="adm_stats")],
            [InlineKeyboardButton("🔙 Back", callback_data="back")]
        ])
        await q.edit_message_text("🛠️ *ADMIN PANEL*\n\nসবকিছু এখান থেকে পরিচালনা করো:", parse_mode="Markdown", reply_markup=kb); return

    if data == "adm_deps":
        cur.execute("SELECT id, user_id, method, taka, usd, trxid FROM deposits WHERE status='pending'")
        rows = cur.fetchall()
        if not rows:
            await q.edit_message_text("✅ কোনো Pending Deposit নাই।", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin", callback_data="admin")]])); return
        kb = []
        txt = "💲 *Pending Deposits*\n\n"
        for did, duid, meth, taka, usd, trx in rows:
            txt += f"ID {did} | User {duid} | {meth} | {taka} ৳ / ${usd:.2f} | Trx: {trx}\n"
            kb.append([InlineKeyboardButton(f"✅ Approve {did}", callback_data=f"ap_{did}"), InlineKeyboardButton(f"❌ Reject {did}", callback_data=f"rj_{did}")])
        kb.append([InlineKeyboardButton("🔙 Admin", callback_data="admin")])
        await q.edit_message_text(txt, reply_markup=InlineKeyboardMarkup(kb)); return

    if data.startswith("ap_"):
        did = int(data.split("_")[1])
        cur.execute("SELECT user_id, usd, taka FROM deposits WHERE id=?", (did,))
        duid, usd, taka = cur.fetchone()
        cur.execute("UPDATE deposits SET status='approved' WHERE id=?", (did,))
        # Referral bonus - শুধু প্রথম deposit
        cur.execute("SELECT ref_by, first_deposit FROM users WHERE id=?", (duid,))
        ref_by, first_dep = cur.fetchone()
        bonus = 0
        if first_dep == 0 and ref_by:
            bonus = usd * REFERRAL_PERCENT / 100
            cur.execute("UPDATE users SET balance=balance+?, ref_bonus=ref_bonus+?, referrals=referrals+1 WHERE id=?", (bonus, bonus, ref_by))
        cur.execute("UPDATE users SET balance=balance+?, first_deposit=1 WHERE id=?", (usd, duid))
        con.commit()
        await context.bot.send_message(duid, f"✅ *Deposit Approved!*\n\n💰 ${usd:.2f} ~ {taka:.0f} ৳ যোগ হইছে।\n\nএখন প্রোডাক্ট কিনতে পারবা। ধন্যবাদ! ❤️", parse_mode="Markdown")
        await q.edit_message_text(f"✅ Deposit {did} Approved. Bonus ${bonus:.2f} দেওয়া হইছে।", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin", callback_data="admin")]])); return

    if data.startswith("rj_"):
        did = int(data.split("_")[1])
        cur.execute("SELECT user_id FROM deposits WHERE id=?", (did,))
        duid = cur.fetchone()[0]
        cur.execute("UPDATE deposits SET status='rejected' WHERE id=?", (did,)); con.commit()
        await context.bot.send_message(duid, f"❌ *Deposit Rejected!*\n\nতোমার Deposit টা Approve হয় নাই।\n\nকারণ হতে পারে - ভুল TrxID, ভুল Screenshot, বা টাকা পাওয়া যায় নাই।\n\nআবার সঠিকভাবে পাঠিয়ে Support এ যোগাযোগ করো: {SUPPORT_USER}", parse_mode="Markdown")
        await q.edit_message_text(f"❌ Deposit {did} Rejected.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin", callback_data="admin")]])); return

    if data == "adm_products":
        cur.execute("SELECT id, name, price FROM products")
        rows = cur.fetchall()
        kb = [[InlineKeyboardButton(f"{n} - ${p}", callback_data=f"adm_p_{i}")] for i, n, p in rows]
        kb.append([InlineKeyboardButton("➕ Add Product", callback_data="adm_add_p"), InlineKeyboardButton("🔙 Admin", callback_data="admin")])
        await q.edit_message_text("📦 *Products*\n\nপ্রোডাক্টে চাপ দিয়ে দাম / স্টক চেঞ্জ করো:", parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb)); return

    if data == "adm_stats":
        cur.execute("SELECT COUNT(*), SUM(balance), SUM(spent) FROM users")
        uc, bal, sp = cur.fetchone()
        cur.execute("SELECT COUNT(*), SUM(usd) FROM deposits WHERE status='approved'")
        dc, dsum = cur.fetchone()
        await q.edit_message_text(f"📊 *Stats*\n\n👤 Users: {uc}\n💰 Total Balance: ${bal or 0:.2f}\n💸 Total Spent: ${sp or 0:.2f}\n💲 Approved Deposits: {dc} - ${dsum or 0:.2f}", parse_mode="Markdown", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin", callback_data="admin")]])); return

    if data == "adm_settings":
        await q.edit_message_text(f"⚙️ *Settings*\n\nRate: {RATE} ৳ = 1 $\n bKash: {BKASH_NUMBER}\nSupport: {SUPPORT_USER}\nReferral: {REFERRAL_PERCENT}%\n\nচেঞ্জ করতে চাইলে কোডে RATE / BKASH_NUMBER / SUPPORT_USER চেঞ্জ করো।", parse_mode="Markdown", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin", callback_data="admin")]])); return

# ---------- Text Handler ----------
async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    txt = update.message.text.strip()
    step = context.user_data.get("step")

    if uid == ADMIN_ID and txt.startswith("/admin"):
        await update.message.reply_text("Admin Panel:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🛠️ Open Admin Panel", callback_data="admin")]])); return

    if step == "dep_amount":
        try: amt = float(txt)
        except:
            await update.message.reply_text("❌ শুধু সংখ্যা লিখো, যেমন: 100"); return
        method = context.user_data.get("dep_method", "bKash")
        if method == "Binance":
            if amt < 1:
                await update.message.reply_text("❌ Binance Minimum 1 $"); return
            usd = amt; taka = amt*RATE
        else:
            if amt < MIN_DEPOSIT:
                await update.message.reply_text(f"❌ Minimum {MIN_DEPOSIT} ৳"); return
            taka = amt; usd = amt/RATE
        context.user_data["dep_taka"] = taka; context.user_data["dep_usd"] = usd; context.user_data["step"] = "dep_proof"
        await update.message.reply_text(f"✅ Amount: {taka:.0f} ৳ ~ ${usd:.2f}\n\nএখন Screenshot পাঠাও, Caption এ TrxID লিখে দাও।\nযেমন Caption: `9JX123ABC`"); return

    if step == "token":
        parts = [p.strip() for p in txt.split("|")]
        if len(parts) < 4:
            await update.message.reply_text("❌ এইভাবে পাঠাও:\n`Email | Password | Refresh Token | Client ID`"); return
        email = parts[0]
        code = hashlib.sha256(f"{email}{parts[2]}{time.time()}".encode()).hexdigest()[:12].upper()
        context.user_data["step"] = None
        await update.message.reply_text(f"✅ *TOKEN CODE Generated*\n\n📧 Email: `{email}`\n🔗 TOKEN CODE: `{code}`\n\nএই কোডটা কপি করে রাখো।", parse_mode="Markdown", reply_markup=main_menu()); return

    if txt.startswith("/"):
        return
    await update.message.reply_text("নিচের মেনু থেকে বাছো 👇", reply_markup=main_menu())

async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if context.user_data.get("step") != "dep_proof":
        await update.message.reply_text("আগে Deposit Amount দাও।"); return
    trx = (update.message.caption or "").strip()
    if not trx:
        await update.message.reply_text("❌ Caption এ TrxID লিখো। আবার Screenshot + TrxID পাঠাও।"); return
    method = context.user_data.get("dep_method", "bKash")
    taka = context.user_data.get("dep_taka", 0); usd = context.user_data.get("dep_usd", 0)
    photo = update.message.photo[-1].file_id
    cur.execute("INSERT INTO deposits (user_id, method, taka, usd, trxid, photo) VALUES (?,?,?,?,?,?)", (uid, method, taka, usd, trx, photo))
    did = cur.lastrowid; con.commit()
    context.user_data["step"] = None
    await update.message.reply_text(f"⏳ *Deposit Pending!*\n\n💲 ${usd:.2f} ~ {taka:.0f} ৳\n🧾 TrxID: `{trx}`\n🆔 Deposit ID: {did}\n\nAdmin Approve করলেই ব্যালেন্স যোগ হবে। একটু অপেক্ষা করো।", parse_mode="Markdown", reply_markup=main_menu())
    await context.bot.send_message(ADMIN_ID, f"🔔 New Deposit!\nID {did} | User {uid} | {method} | {taka} ৳ | Trx {trx}\n\n/admin দিয়ে Approve করো।")

async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID: return
    await update.message.reply_text("Admin Panel:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🛠️ Open Admin Panel", callback_data="admin")]]))

def main():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_cmd))
    app.add_handler(CommandHandler("balance", lambda u,c: u.message.reply_text("Balance দেখতে মেনু থেকে BALANCE চাপো", reply_markup=main_menu())))
    app.add_handler(CommandHandler("support", lambda u,c: u.message.reply_text(f"Support: {SUPPORT_USER}")))
    app.add_handler(CallbackQueryHandler(cb))
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    print("DIGITAL STORE SHOP Running...")
    app.run_polling()

if __name__ == "__main__":
    main()
