import os
import threading
from flask import Flask
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

BOT_TOKEN = os.environ.get("BOT_TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))

# Render কে জাগিয়ে রাখার জন্য ছোট সার্ভার
app = Flask(__name__)
@app.route('/')
def home():
    return "Bot is Running!"

def run_flask():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("🛍️ প্রোডাক্ট দেখুন", callback_data="products")],
        [InlineKeyboardButton("📞 যোগাযোগ", callback_data="contact")],
        [InlineKeyboardButton("🛒 অর্ডার করুন", callback_data="order")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("আসসালামু আলাইকুম! আমাদের দোকানে স্বাগতম ❤️\nনিচ থেকে বেছে নিন:", reply_markup=reply_markup)

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "products":
        await query.edit_message_text("আমাদের প্রোডাক্ট:\n1. পাঞ্জাবি - ১২০০ টাকা\n2. শার্ট - ৮০০ টাকা\n3. প্যান্ট - ৯০০ টাকা\n\nঅর্ডার করতে /start দিয়ে অর্ডার বাটনে চাপ দিন।")
    elif query.data == "contact":
        await query.edit_message_text("যোগাযোগ: 018XXXXXXXX\nঠিকানা: উখিয়া, কক্সবাজার")
    elif query.data == "order":
        await query.edit_message_text("অর্ডার করতে আপনার নাম, ঠিকানা, প্রোডাক্টের নাম লিখে পাঠান। আমরা কল দিবো ইনশাআল্লাহ।")

def main():
    threading.Thread(target=run_flask, daemon=True).start()
    application = Application.builder().token(BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CallbackQueryHandler(button_handler))
    print("Bot Running...")
    application.run_polling()

if __name__ == "__main__":
    main()
