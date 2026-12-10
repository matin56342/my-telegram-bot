import telebot
from telebot import types
from keep_alive import keep_alive
import os
import requests
import time

TOKEN = os.environ.get("TELEGRAM_TOKEN")
bot = telebot.TeleBot(TOKEN)

# ۱۰ ارز مهم از صرافی Binance
COINS = {
    "BTCUSDT": "BTC",
    "ETHUSDT": "ETH",
    "BNBUSDT": "BNB",
    "SOLUSDT": "SOL",
    "XRPUSDT": "XRP",
    "ADAUSDT": "ADA",
    "DOGEUSDT": "DOGE",
    "TRXUSDT": "TRX",
    "DOTUSDT": "DOT",
    "LTCUSDT": "LTC"
}

# تنظیمات حافظه موقت (کش)
CACHE_DURATION = 60  # ثانیه
cached_data = None
last_fetch_time = 0

def get_crypto_prices():
    global cached_data, last_fetch_time
    current_time = time.time()
    
    # اگر اطلاعات کمتر از ۶۰ ثانیه پیش گرفته شده، از همون استفاده کن
    if cached_data and (current_time - last_fetch_time < CACHE_DURATION):
        return cached_data
        
    url = "https://api.binance.com/api/v3/ticker/24hr"
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        # فیلتر کردن ارزهای مورد نظر
        result = {}
        for item in data:
            symbol = item['symbol']
            if symbol in COINS:
                result[symbol] = {
                    'usd': float(item['lastPrice']),
                    'usd_24h_change': float(item['priceChangePercent']),
                    'usd_market_cap': float(item['quoteVolume'])
                }
        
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
    for symbol_id, symbol in COINS.items():
        if symbol_id in data:
            price = data[symbol_id]['usd']
            change = data[symbol_id]['usd_24h_change']
            market_cap = data[symbol_id]['usd_market_cap']
            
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
            else:
                mcap_str = f"${market_cap/1_000_000:.0f}M"
                
            message += (
                f"*{symbol}* | {price_str}\n"
                f"   تغییر ۲۴س: {change_icon} {sign}{change:.2f}%\n"
                f"   حجم معاملات: {mcap_str}\n\n"
            )
    message += "🕒 _منبع: Binance_"
    return message

def main_menu():
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(
        types.InlineKeyboardButton("💰 قیمت لحظه‌ای ارزها", callback_data="crypto_prices"),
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
            "این ربات قیمت لحظه‌ای ۱۰ ارز دیجیتال برتر را از Binance دریافت و نمایش می‌دهد."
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
print("✅ ربات قیمت ارز دیجیتال روشن شد...")
bot.infinity_polling()
