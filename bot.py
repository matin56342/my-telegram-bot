import telebot
from telebot import types
from keep_alive import keep_alive
import os
import requests
import time

TOKEN = os.environ.get("TELEGRAM_TOKEN")
bot = telebot.TeleBot(TOKEN)

COINS = {
    "90": "BTC",
    "80": "ETH",
    "2710": "BNB",
    "48543": "SOL",
    "58": "XRP",
    "257": "ADA",
    "2": "DOGE",
    "2713": "TRX",
    "41553": "DOT",
    "1": "LTC"
}

CACHE_DURATION = 60
cached_data = None
last_fetch_time = 0

def get_crypto_prices():
    global cached_data, last_fetch_time
    current_time = time.time()
    
    if cached_data and (current_time - last_fetch_time < CACHE_DURATION):
        return cached_data
        
    ids = ",".join(COINS.keys())
    url = f"https://api.coinlore.net/api/ticker/?id={ids}"
    
    try:
        response = requests.get(url, timeout=10)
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
        return cached_data 

def build_price_message():
    data = get_crypto_prices()
    if not data:
        return "⚠️ متأسفانه در حال حاضر امکان دریافت قیمت‌ها وجود ندارد. لطفاً بعداً تلاش کنید."

    message = "📊 *قیمت لحظه‌ای ارزهای دیجیتال (دلار)*\n\n"
    
    for coin_id, symbol in COINS.items():
        if coin_id in data:
            item = data[coin_id]
            price = float(item['price_usd'])
            change = float(item['percent_change_24h'])
            market_cap = float(item['market_cap_usd'])
            
            if change > 0:
                change_icon = "🟢"
                sign = "+"
            elif change < 0:
                change_icon = "🔴"
                sign = ""
            else:
                change_icon = "⚪"
                sign = ""
                
            if price >= 1_000_000:
                price_str = f"${price:,.0f}"
            elif price >= 1:
                price_str = f"${price:,.2f}"
            else:
                price_str = f"${price:,.4f}"
                
            if market_cap >= 1_000_000_000:
                mcap_str = f"${market_cap/1_000_000_000:.1f}B"
            elif market_cap >= 1_000_000:
                mcap_str = f"${market_cap/1_000_000:.0f}M"
            else:
                mcap_str = f"${market_cap:,.0f}"
                
            message += (
                f"*{symbol}* | {price_str}\n"
                f"   تغییر ۲۴س: {change_icon} {sign}{change:.2f}%\n"
                f"   مارکت‌کپ: {mcap_str}\n\n"
            )
    message += "🕒 _منبع: CoinLore_"
    return message

# ----------------- منوی اصلی -----------------
def main_menu():
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(
        types.InlineKeyboardButton("💰 قیمت لحظه‌ای ارزها", callback_data="crypto_prices"),
        types.InlineKeyboardButton("📜 قوانین", callback_data="rules"),
        types.InlineKeyboardButton("🔄 به‌روزرسانی قیمت‌ها", callback_data="refresh_crypto"),
        types.InlineKeyboardButton("ℹ️ درباره ربات", callback_data="about"),
    )
    return markup

def back_menu():
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("🔙 بازگشت به منو", callback_data="back"))
    return markup

@bot.message_handler(commands=['start', 'menu'])
def start(message):
    text = (
        f"سلام {message.from_user.first_name} عزیز! 👋\n\n"
        "به ربات قیمت ارز دیجیتال خوش آمدید.\n"
        "برای مشاهده قیمت‌های لحظه‌ای از دکمه‌های زیر استفاده کنید:"
    )
    bot.send_message(message.chat.id, text, reply_markup=main_menu())

@bot.callback_query_handler(func=lambda call: True)
def callback(call):
    if call.data == "crypto_prices":
        msg = bot.send_message(call.message.chat.id, "⏳ در حال دریافت قیمت‌ها...")
        price_text = build_price_message()
        bot.edit_message_text(
            price_text,
            chat_id=call.message.chat.id,
            message_id=msg.message_id,
            parse_mode="Markdown",
            reply_markup=back_menu()
        )
        
    # ----------------- بخش متن قوانین -----------------
    elif call.data == "rules":
        rules_text = """📜 *قوانین ربات ( نمودار لحظه ای ارز های دیجیتال ) تستون به شرح زیر می باشد* ♨️

1- ربات هر 1 دقیقه یکبار بروزرسانی انجام می دهد و لیست را آپدیت می کند 🔁

2- تیم سازنده ( مدیریت ربات تستون ) هیچگونه مسئولیتی در مقابل فعالیت شما در بازار کریپتو یا ترید را ندارد چنانچه شما با در نظر گرفتن قیمت لحظه ای ارز در نمودار ربات ، فعالیتی را انجام دهید ، مسئولیت فعالیت شما به عهده خودتان می باشد 🔴

3- کاملا ربات در هر دقیقه نمودار دقیق رمز ارز ها را نشان می‌دهد و کاملا لحظه ای بر دقیقه می باشد 📊"""
        
        bot.edit_message_text(
            rules_text,
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            parse_mode="Markdown",
            reply_markup=back_menu()
        )

    elif call.data == "refresh_crypto":
        global last_fetch_time
        last_fetch_time = 0 
        msg = bot.send_message(call.message.chat.id, "🔄 در حال به‌روزرسانی...")
        price_text = build_price_message()
        bot.edit_message_text(
            price_text,
            chat_id=call.message.chat.id,
            message_id=msg.message_id,
            parse_mode="Markdown",
            reply_markup=back_menu()
        )
    elif call.data == "about":
        about_text = (
            "ℹ️ *درباره این ربات*\n\n"
            "این ربات قیمت لحظه‌ای ۱۰ ارز دیجیتال برتر را نمایش می‌دهد."
        )
        bot.edit_message_text(
            about_text,
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            parse_mode="Markdown",
            reply_markup=back_menu()
        )
    elif call.data == "back":
        bot.edit_message_text(
            "📋 منوی اصلی:",
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            reply_markup=main_menu()
        )
    bot.answer_callback_query(call.id)

@bot.message_handler(func=lambda m: True)
def fallback(message):
    bot.reply_to(message, "از منوی زیر استفاده کنید 😊\n/menu")

keep_alive()
print("✅ ربات با دکمه قوانین روشن شد...")
bot.infinity_polling()
