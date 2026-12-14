        await update.message.reply_text(welcome_msg(user), reply_markup=main_kb(is_admin)); return
    if txt=="🔙 Back to Menu":
        await update.message.reply_text(welcome_msg(user), reply_markup=main_kb(is_admin)); return

    # --- ADMIN MENU ---
    if txt=="🛠️ Admin Panel" and is_admin:
        await update.message.reply_text("🛠️ **Admin Panel**\n\nসব প্যাকেজ এখান থেকে কন্ট্রোল করেন।", reply_markup=admin_kb(), parse_mode="Markdown"); return
    if txt=="➕ Add Category" and is_admin:
        await update.message.reply_text("নতুন Category এর নাম পাঠান:\nযেমন: `Mail` / `VPN` / `Netflix`", reply_markup=admin_kb()); context.user_data["state"]="add_cat"; return
    if txt=="➕ Add Product" and is_admin:
        await update.message.reply_text(f"কোন Category তে যোগ করবেন? নাম পাঠান:\n{', '.join(db['cats'].keys())}", reply_markup=admin_kb()); context.user_data["state"]="add_prod_cat"; return
    if txt=="✏️ Edit Price" and is_admin:
        await update.message.reply_text("ফরম্যাটে পাঠান:\n`Category | Index | নতুন দাম`\n\nIndex দেখতে All Products এ যান।", reply_markup=admin_kb()); context.user_data["state"]="edit_price"; return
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
        await q.edit_message_text(f"💰 **{method} Deposit**\n\n📱 নাম্বার: `{num}`\n\n1. এই নাম্বারে টাকা পাঠান (Send Money)\n2. TrxID টা কপি করেন\n3. নিচের বাটনে চাপ দিয়ে TrxID পাঠান", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown"); return
    if data.startswith("sent_"):
        method=data.replace("sent_","")
        context.user_data["state"]="deposit_trx"; context.user_data["pay"]=method
        await q.edit_message_text(f"আপনার {method} TrxID টা এখানে পাঠান:"); return

async def post_init(app):
    from telegram import BotCommand
    await app.bot.set_my_commands([BotCommand("start","Open Shop")])

def main():
    app=Application.builder().token(BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    print("Bot Running... All Service Bot")
    app.run_polling()

if __name__=="__main__": main()
