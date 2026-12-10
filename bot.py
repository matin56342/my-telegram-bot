import telebot
from telebot import types
from keep_alive import keep_alive
import os

TOKEN = os.environ.get("TELEGRAM_TOKEN")
bot = telebot.TeleBot(TOKEN)

def main_menu():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("📖 درباره ما", callback_data="about"),
        types.InlineKeyboardButton("🛠 خدمات", callback_data="services"),
        types.InlineKeyboardButton("📞 تماس با ما", callback_data="contact"),
        types.InlineKeyboardButton("❓ راهنما", callback_data="help"),
    )
    return markup

def back_menu():
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("🔙 بازگشت به منو", callback_data="back"))
    return markup

@bot.message_handler(commands=['start'])
def start(message):
    text = f"سلام {message.from_user.first_name} عزیز! 👋\n\nاز منوی زیر یکی رو انتخاب کن:"
    bot.send_message(message.chat.id, text, reply_markup=main_menu())

@bot.message_handler(commands=['menu'])
def menu(message):
    bot.send_message(message.chat.id, "📋 منوی اصلی:", reply_markup=main_menu())

@bot.callback_query_handler(func=lambda call: True)
def callback(call):
    if call.data == "about":
        bot.edit_message_text("📖 درباره ما\n\nما یک تیم کوچک هستیم که ربات تلگرامی می‌سازیم.",
            chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=back_menu())
    elif call.data == "services":
        bot.edit_message_text("🛠 خدمات ما\n\n• ساخت ربات\n• مشاوره\n• پشتیبانی",
            chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=back_menu())
    elif call.data == "contact":
        bot.edit_message_text("📞 تماس با ما\n\nآیدی: @your_username",
            chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=back_menu())
    elif call.data == "help":
        bot.edit_message_text("❓ راهنما\n\nاز دکمه‌ها استفاده کن. دستور /menu هم منو رو می‌آره.",
            chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=back_menu())
    elif call.data == "back":
        bot.edit_message_text("📋 منوی اصلی:",
            chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=main_menu())
    bot.answer_callback_query(call.id)

@bot.message_handler(func=lambda m: True)
def fallback(message):
    bot.reply_to(message, "از منو استفاده کن 😊\n/menu")

keep_alive()

print("✅ ربات روشن شد...")
bot.infinity_polling()
