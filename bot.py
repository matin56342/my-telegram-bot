import telebot
from telebot import types
from keep_alive import keep_alive
import os
import requests
import time
from datetime import datetime

TOKEN = os.environ.get("TELEGRAM_TOKEN")
bot = telebot.TeleBot(TOKEN)

CHANNEL_USERNAME = "@testhon_channel" 
ADMIN_USERNAME = "Spider_ff1"

# لیست ۲۰ ارز
COINS = {
    "90": "BTC", "80": "ETH", "2710": "BNB", "48543": "SOL", "58": "XRP", 
    "257": "ADA", "2": "DOGE", "2713": "TRX", "41553": "DOT", "1": "LTC",
    "27500": "SHIB", "44883": "AVAX", "44097": "LINK", "3890": "MATIC", "33566": "UNI",
    "32351": "ATOM", "36016": "XLM", "34290": "ETC", "40067": "FIL", "36368": "NEAR"
}

CACHE_DURATION = 60
cached_data = None
last_fetch_time = 0

user_states = {}
admin_reply_state = {}

# ----------------- توابع دریافت قیمت -----------------
def get_crypto_prices():
    global cached_data, last_fetch_time
    current_time = time.time()
    
    # اگر اطلاعات از کش موجود بود، از آن استفاده کن
    if cached_data and (current_time - last_fetch_time < CACHE_DURATION):
        return cached_data
        
    ids = ",".join(COINS.keys())
    url = f"https://api.coinlore.net/api/ticker/?id={ids}"
    
    try:
        response = requests.get(url, timeout=15)
        response.raise_for_status()
        data = response.json()
        
        result = {}
        for item in data:
            result[item['id']] = item
            
        cached_data = result
        last_fetch_time = current_time
        return result
    except Exception as e:
        print(f"API Error: {e}")
        last_fetch_time = current_time 
        return cached_data 

def build_price_message():
    global last_fetch_time
    data = get_crypto_prices()
    
    if not data:
        return "⚠️ متأسفانه در حال حاضر امکان دریافت قیمت‌ها وجود ندارد. لطفاً بعداً تلاش کنید."

    message = "📊 <b>قیمت لحظه‌ای ۲۰ ارز دیجیتال برتر (دلار)</b>\n\n"
    
    for coin_id, symbol in COINS.items():
        if coin_id in data:
            item = data[coin_id]
            try:
                price = float(item['price_usd']) if item['price_usd'] else 0.0
                change = float(item['percent_change_24h']) if item['percent_change_24h'] else 0.0
                market_cap = float(item['market_cap_usd']) if item['market_cap_usd'] else 0.0
            except:
                continue
                
            if change > 0:
                change_icon = "🟢"; sign = "+"
            elif change < 0:
                change_icon = "🔴"; sign = ""
            else:
                change_icon = "⚪"; sign = ""
                
            if price >= 1_000_000: price_str = f"${price:,.0f}"
            elif price >= 1: price_str = f"${price:,.2f}"
            else: price_str = f"${price:,.4f}"
                
            if market_cap >= 1_000_000_000: mcap_str = f"${market_cap/1_000_000_000:.1f}B"
            elif market_cap >= 1_000_000: mcap_str = f"${market_cap/1_000_000:.0f}M"
            else: mcap_str = f"${market_cap:,.0f}"
                
            message += (
                f"<b>{symbol}</b> | {price_str}\n"
                f"   تغییر ۲۴س: {change_icon} {sign}{change:.2f}%\n"
                f"   مارکت‌کپ: {mcap_str}\n\n"
            )
            
    time_str = datetime.fromtimestamp(last_fetch_time).strftime('%Y-%m-%d %H:%M:%S') if last_fetch_time > 0 else "نامشخص"
    message += f"🕒 <i>آخرین بروزرسانی: {time_str}</i>\n🌐 <i>منبع: CoinLore</i>"
    return message

# ----------------- متن‌های ربات -----------------
def get_rules_text():
    return (
        "📜 <b>قوانین ربات ( نمودار لحظه ای ارز های دیجیتال ) تستون به شرح زیر می باشد</b> ♨️\n\n"
        "1- ربات هر 1 دقیقه یکبار بروزرسانی انجام می دهد و لیست را آپدیت می کند 🔁\n\n"
        "2- تیم سازنده ( مدیریت ربات تستون ) هیچگونه مسئولیتی در مقابل فعالیت شما در بازار کریپتو یا ترید را ندارد چنانچه شما با در نظر گرفتن قیمت لحظه ای ارز در نمودار ربات ، فعالیتی را انجام دهید ، مسئولیت فعالیت شما به عهده خودتان می باشد 🔴\n\n"
        "3- کاملا ربات در هر دقیقه نمودار دقیق رمز ارز ها را نشان می‌دهد و کاملا لحظه ای بر دقیقه می باشد 📊"
    )

def get_about_text():
    return (
        "ℹ️ <b>درباره ما</b>\n\n"
        "تیم ما متشکل از ابتدایی ترین ابزار ها می باشد ، این ربات پروژه ای برنامه ریزی شده برای نشان دادن لحظه ای قیمت کریپتو و بازار ارز می باشد ، تمامی عوامل و سرور ها 24 ساعته روی سیستم تمرکز دارند ، الویت سازنده در این ربات افزایش دقت در نمودار ارزها می باشد 🌀\n\n"
        "از تمامی کاربران تشکر میکنیم که تستون بات را انتخاب کردند 🌀"
    )

# ----------------- پنل‌ها -----------------
def main_panel():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("💰 قیمت لحظه‌ای", callback_data="crypto_prices"),
        types.InlineKeyboardButton("🔄 به‌روزرسانی", callback_data="refresh_crypto"),
        types.InlineKeyboardButton("📜 قوانین", callback_data="rules"),
        types.InlineKeyboardButton("ℹ️ درباره ما", callback_data="about"),
        types.InlineKeyboardButton("📞 ارتباط با پشتیبانی", callback_data="support"),
        types.InlineKeyboardButton("📢 تبلیغات", callback_data="advertise")
    )
    return markup

def sub_panel():
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("🔙 برگشت", callback_data="back_to_main"))
    return markup

# ----------------- سیستم جوین اجباری -----------------
def is_user_member(user_id):
    try:
        member = bot.get_chat_member(CHANNEL_USERNAME, user_id)
        return member.status in ['member', 'administrator', 'creator']
    except Exception:
        return False

def send_join_warning(chat_id):
    markup = types.InlineKeyboardMarkup()
    channel_link = f"https://t.me/{CHANNEL_USERNAME.lstrip('@')}"
    markup.add(types.InlineKeyboardButton("📢 عضویت در کانال", url=channel_link))
    markup.add(types.InlineKeyboardButton("✅ عضو شدم", callback_data="check_join"))
    text = "⚠️ برای بهره‌مندی از قابلیت‌های ربات، ابتدا باید در کانال زیر عضو شوید.\n\nپس از عضویت، روی دکمه «✅ عضو شدم» بزنید."
    bot.send_message(chat_id, text, reply_markup=markup)

# ----------------- هندلرهای اصلی -----------------
@bot.message_handler(commands=['start', 'menu'])
def start(message):
    if not is_user_member(message.from_user.id):
        send_join_warning(message.chat.id)
        return
        
    text = (
        f"سلام {message.from_user.first_name} عزیز! 👋\n\n"
        "به داشبورد ربات تستون خوش آمدید.\n"
        "از دکمه‌های زیر برای ناوبری استفاده کنید:"
    )
    bot.send_message(message.chat.id, text, reply_markup=main_panel())

@bot.callback_query_handler(func=lambda call: True)
def callback(call):
    # بررسی جوین اجباری
    if call.data == "check_join":
        if is_user_member(call.from_user.id):
            try: bot.delete_message(call.message.chat.id, call.message.message_id)
            except: pass
            start(call.message) 
        else:
            bot.answer_callback_query(call.id, "❌ شما هنوز در کانال عضو نشده‌اید!", show_alert=True)
        return

    if not is_user_member(call.from_user.id):
        bot.answer_callback_query(call.id, "⚠️ لطفاً ابتدا در کانال عضو شوید.", show_alert=True)
        return

    # هندل کردن دکمه پاسخ ادمین
    if call.data.startswith("reply_"):
        target_user_id = int(call.data.split("_")[1])
        admin_reply_state[call.from_user.id] = target_user_id
        bot.send_message(call.from_user.id, "لطفاً پاسخ خود را برای این کاربر بنویسید:")
        bot.answer_callback_query(call.id)
        return

    # نمایش لودینگ برای دکمه‌های قیمت
    if call.data in ["crypto_prices", "refresh_crypto"]:
        bot.answer_callback_query(call.id, "⏳ در حال دریافت اطلاعات از سرور...")

    try:
        if call.data == "crypto_prices" or call.data == "refresh_crypto":
            global last_fetch_time
            if call.data == "refresh_crypto":
                last_fetch_time = 0 # اجبار به دریافت جدید
            
            msg_text = build_price_message()
            
            # اگر متن دقیقا برابر با متن قبلی بود، تلگرام خطا میده. این خطا رو نادیده میگیریم
            try:
                bot.edit_message_text(msg_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=main_panel())
            except Exception as e:
                if "message is not modified" not in str(e):
                    bot.send_message(call.message.chat.id, f"خطا در ویرایش پیام: {str(e)}")
            
        elif call.data == "rules":
            bot.edit_message_text(get_rules_text(), chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=main_panel())
            
        elif call.data == "about":
            bot.edit_message_text(get_about_text(), chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=main_panel())

        elif call.data == "advertise":
            adv_text = (
                "📢 <b>تبلیغات</b>\n\n"
                "برای ثبت تبلیغ در ربات به صورت جوین اجباری با آیدی زیر در پی وی ارتباط برقرار کنید.\n\n"
                f"👤 @{ADMIN_USERNAME}"
            )
            bot.edit_message_text(adv_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())

        elif call.data == "support":
            user_states[call.from_user.id] = 'waiting_for_support'
            bot.edit_message_text("📞 <b>ارتباط با پشتیبانی</b>\n\nلطفاً پیام خود را بنویسید. پیام شما به صورت ناشناس برای مدیریت ارسال می‌شود.", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())
            
        elif call.data == "back_to_main":
            if call.from_user.id in user_states: del user_states[call.from_user.id]
            bot.edit_message_text("📋 <b>منوی اصلی:</b>", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=main_panel())
            
    except Exception as e:
        print(f"Callback Main Error: {e}")
        try:
            bot.answer_callback_query(call.id, f"خطای سیستمی: {str(e)[:50]}", show_alert=True)
        except: pass

@bot.message_handler(func=lambda m: True)
def fallback(message):
    user_id = message.from_user.id

    if user_id in admin_reply_state:
        target_user = admin_reply_state[user_id]
        try:
            bot.send_message(target_user, f"📩 <b>پاسخ پشتیبانی:</b>\n\n{message.text}", parse_mode="HTML")
            bot.reply_to(message, "✅ پاسخ شما با موفقیت برای کاربر ارسال شد.")
        except Exception:
            bot.reply_to(message, "❌ خطا در ارسال پیام به کاربر.")
        del admin_reply_state[user_id]
        return

    if user_id in user_states and user_states[user_id] == 'waiting_for_support':
        try:
            markup = types.InlineKeyboardMarkup()
            markup.add(types.InlineKeyboardButton("پاسخ", callback_data=f"reply_{user_id}"))
            
            admin_msg = (
                f"📩 <b>پیام جدید از پشتیبانی</b>\n\n"
                f"👤 نام: {message.from_user.first_name}\n"
                f"🆔 آیدی: <code>{user_id}</code>\n"
                f"🔗 یوزرنیم: @{message.from_user.username if message.from_user.username else 'ندارد'}\n\n"
                f"💬 متن پیام:\n{message.text}"
            )
            bot.send_message(f"@{ADMIN_USERNAME}", admin_msg, parse_mode="HTML", reply_markup=markup)
            
            bot.reply_to(message, "✅ پیام شما ارسال شد. به زودی پاسخ داده می‌شود.", reply_markup=main_panel())
        except Exception as e:
            bot.reply_to(message, "❌ متأسفانه در ارسال پیام خطایی رخ داد. لطفاً بعدا تلاش کنید.")
            print(f"Support Error: {e}")
            
        del user_states[user_id]
        return

    if not is_user_member(user_id):
        send_join_warning(message.chat.id)
    else:
        bot.reply_to(message, "برای استفاده از ربات، از دکمه‌های ربات استفاده کنید یا /start را بزنید 😊", reply_markup=main_panel())

keep_alive()
print("✅ ربات با موفقیت آپدیت شد...")
bot.infinity_polling()
