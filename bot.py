import telebot
from telebot import types
from keep_alive import keep_alive
import os
import requests
import time
from datetime import datetime

TOKEN = os.environ.get("TELEGRAM_TOKEN")
bot = telebot.TeleBot(TOKEN)

# ⚠️ نام کاربری کانال خود را اینجا وارد کنید
CHANNEL_USERNAME = "@YourChannelUsername" 

COINS = { ... } # (همان دیکشنری قبلی)

CACHE_DURATION = 60
cached_data = None
last_fetch_time = 0

# ----------------- بررسی عضویت -----------------
def is_user_member(user_id):
    try:
        member = bot.get_chat_member(CHANNEL_USERNAME, user_id)
        return member.status in ['member', 'administrator', 'creator']
    except Exception:
        return False

# ----------------- ارسال پیام اخطار -----------------
def send_join_warning(chat_id):
    markup = types.InlineKeyboardMarkup()
    channel_link = f"https://t.me/{CHANNEL_USERNAME.lstrip('@')}"
    markup.add(types.InlineKeyboardButton("📢 عضویت در کانال", url=channel_link))
    markup.add(types.InlineKeyboardButton("✅ عضو شدم", callback_data="check_join"))
    bot.send_message(chat_id, "⚠️ برای بهره‌مندی از قابلیت‌های ربات، ابتدا باید در کانال زیر عضو شوید.", reply_markup=markup)

# ----------------- هندلر دستور /start -----------------
@bot.message_handler(commands=['start', 'menu'])
def start(message):
    if not is_user_member(message.from_user.id):
        send_join_warning(message.chat.id)
        return
    # اگر عضو بود، پنل اصلی را نشان بده
    text = (f"سلام {message.from_user.first_name} عزیز! 👋\n\n"
            "به داشبورد ربات تستون خوش آمدید.\n"
            "از دکمه‌های زیر برای ناوبری استفاده کنید:")
    bot.send_message(message.chat.id, text, parse_mode="Markdown", reply_markup=main_panel())

# ----------------- هندلر دکمه‌ها -----------------
@bot.callback_query_handler(func=lambda call: True)
def callback(call):
    # 1. بررسی مجدد عضویت
    if call.data == "check_join":
        if is_user_member(call.from_user.id):
            bot.delete_message(call.message.chat.id, call.message.message_id)
            start(call.message) # فراخوانی مجدد استارت برای نمایش پنل
        else:
            bot.answer_callback_query(call.id, "❌ شما هنوز در کانال عضو نشده‌اید!", show_alert=True)
        return

    # 2. بررسی اجباری عضویت برای سایر دکمه‌ها
    if not is_user_member(call.from_user.id):
        send_join_warning(call.message.chat.id)
        return

    # ... (بقیه کدهای مربوط به دکمه‌های قیمت، قوانین و ... بدون تغییر)
