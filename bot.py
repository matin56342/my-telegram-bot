import telebot
from telebot import types
from keep_alive import keep_alive
import os
import requests
import time
from datetime import datetime
import json
import random
import string

TOKEN = os.environ.get("TELEGRAM_TOKEN")
bot = telebot.TeleBot(TOKEN)

CHANNEL_USERNAME = "@testhon_channel" 
ADMIN_USERNAME = "Spider_ff1"

# دیکشنری ارزها (تگ انگلیسی + نام فارسی)
COINS = {
    "90": {"sym": "BTC", "fa": "بیت کوین"},
    "80": {"sym": "ETH", "fa": "اتریوم"},
    "2710": {"sym": "BNB", "fa": "بایننس"},
    "48543": {"sym": "SOL", "fa": "سولانا"},
    "58": {"sym": "XRP", "fa": "ریپل"},
    "257": {"sym": "ADA", "fa": "کاردانو"},
    "2": {"sym": "DOGE", "fa": "دوج کوین"},
    "2713": {"sym": "TRX", "fa": "ترون"},
    "41553": {"sym": "DOT", "fa": "پولکادات"},
    "1": {"sym": "LTC", "fa": "لایت کوین"},
    "27500": {"sym": "SHIB", "fa": "شیبا"},
    "44883": {"sym": "AVAX", "fa": "آوالانچ"},
    "44097": {"sym": "LINK", "fa": "چین لینک"}
}

CACHE_DURATION = 60
cached_data = None
last_fetch_time = 0

user_states = {} # برای ذخیره وضعیت کاربر (مثل وقتی منتظر مبلغ تبدیل است)

# ----------------- سیستم دیتابیس (ذخیره دعوت‌ها) -----------------
DATA_FILE = "bot_data.json"

def load_data():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except: pass
    return {"users": {}, "tokens": []}

def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

db = load_data()

# ----------------- توابع دریافت قیمت -----------------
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
        last_fetch_time = current_time 
        return cached_data 

def get_toman_price():
    # دریافت قیمت دلار به تومان از نوبیتکس
    try:
        res = requests.get("https://api.nobitex.ir/v2/orderbook/USDTIRT", timeout=5).json()
        # lastTradePrice به ریاله، تقسیم بر 10 میکنیم میشه تومان
        return float(res['lastTradePrice']) / 10
    except:
        return 60000 # قیمت پیش‌فرض در صورت قطعی

def build_price_message():
    global last_fetch_time
    data = get_crypto_prices()
    if not data:
        return "⚠️ متأسفانه در حال حاضر امکان دریافت قیمت‌ها وجود ندارد. لطفاً بعداً تلاش کنید."

    message = "📊 <b>قیمت لحظه‌ای ۱۳ ارز دیجیتال برتر (دلار)</b>\n\n"
    
    for coin_id, info in COINS.items():
        if coin_id in data:
            item = data[coin_id]
            try:
                price = float(item['price_usd']) if item['price_usd'] else 0.0
                change = float(item['percent_change_24h']) if item['percent_change_24h'] else 0.0
                market_cap = float(item['market_cap_usd']) if item['market_cap_usd'] else 0.0
            except:
                continue
                
            if change > 0: change_icon = "🟢"; sign = "+"
            elif change < 0: change_icon = "🔴"; sign = ""
            else: change_icon = "⚪"; sign = ""
                
            if price >= 1_000_000: price_str = f"${price:,.0f}"
            elif price >= 1: price_str = f"${price:,.2f}"
            else: price_str = f"${price:,.4f}"
                
            if market_cap >= 1_000_000_000: mcap_str = f"${market_cap/1_000_000_000:.1f}B"
            elif market_cap >= 1_000_000: mcap_str = f"${market_cap/1_000_000:.0f}M"
            else: mcap_str = f"${market_cap:,.0f}"
                
            message += (
                f"<b>{info['sym']}</b> | {price_str}\n"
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
        types.InlineKeyboardButton("💱 تبدیل", callback_data="convert_menu"),
        types.InlineKeyboardButton("🎁 جایزه", callback_data="referral_menu"),
        types.InlineKeyboardButton("📊 Market Index", callback_data="market_index"),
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

def convert_coin_panel():
    markup = types.InlineKeyboardMarkup(row_width=2)
    for coin_id, info in COINS.items():
        btn_text = f"{info['fa']} ({info['sym']})"
        markup.add(types.InlineKeyboardButton(btn_text, callback_data=f"conv_{coin_id}"))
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
    user_id = str(message.from_user.id)
    
    # ثبت نام کاربر در دیتابیس در صورت جدید بودن
    if user_id not in db["users"]:
        db["users"][user_id] = {"invites": 0, "invited_by": None}
        
        # بررسی اینکه آیا کاربر با لینک دعوت اومده یا نه
        args = message.text.split()
        if len(args) > 1:
            referrer_id = args[1]
            if referrer_id != user_id and referrer_id in db["users"]:
                db["users"][user_id]["invited_by"] = referrer_id
                db["users"][referrer_id]["invites"] += 1
                
                # بررسی جایزه (هر 5 دعوت)
                if db["users"][referrer_id]["invites"] % 5 == 0:
                    token_code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
                    token_link = f"TOKEN-{token_code}"
                    db["tokens"].append({"owner": referrer_id, "token": token_link, "used": False})
                    
                    try:
                        bot.send_message(int(referrer_id), 
                            f"🎉 <b>تبریک!</b>\n\nشما موفق شدید ۵ نفر را با لینک خود به ربات دعوت کنید.\n"
                            f"🎁 یک توکن تبلیغات رایگان (۲۴ ساعته) به شما تعلق گرفت.\n\n"
                            f"🔗 لینک توکن اختصاصی شما:\n<code>{token_link}</code>\n\n"
                            f"برای استفاده از این توکن، لطفاً به پشتیبانی <b>@{ADMIN_USERNAME}</b> پیام دهید و این کد را برای مدیریت ارسال کنید.", 
                            parse_mode="HTML")
                    except Exception as e:
                        print(f"Error sending reward: {e}")
        save_data(db)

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

    if call.data in ["crypto_prices", "refresh_crypto"]:
        bot.answer_callback_query(call.id, "⏳ در حال دریافت اطلاعات...")

    try:
        if call.data == "crypto_prices" or call.data == "refresh_crypto":
            global last_fetch_time
            if call.data == "refresh_crypto":
                last_fetch_time = 0 
            
            msg_text = build_price_message()
            try:
                bot.edit_message_text(msg_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=main_panel())
            except Exception as e:
                if "message is not modified" not in str(e): pass
            
        elif call.data == "rules":
            bot.edit_message_text(get_rules_text(), chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=main_panel())
            
        elif call.data == "about":
            bot.edit_message_text(get_about_text(), chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=main_panel())

        elif call.data == "advertise":
            adv_text = "📢 <b>تبلیغات</b>\n\nبرای ثبت تبلیغ در ربات به صورت جوین اجباری با آیدی زیر در پی وی ارتباط برقرار کنید.\n\n" f"👤 @{ADMIN_USERNAME}"
            bot.edit_message_text(adv_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())

        elif call.data == "support":
            support_text = "📞 <b>ارتباط با پشتیبانی</b>\n\nبرای ارتباط با پشتیبانی لطفاً با آیدی زیر ارتباط برقرار کنید .\n\n" f"👤 @{ADMIN_USERNAME}"
            bot.edit_message_text(support_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())
            
        # ----------------- سیستم دعوت -----------------
        elif call.data == "referral_menu":
            user_id = str(call.from_user.id)
            invites = db["users"].get(user_id, {}).get("invites", 0)
            bot_info = bot.get_me()
            ref_link = f"https://t.me/{bot_info.username}?start={user_id}"
            
            # محاسبه تعداد نفرات تا جایزه بعدی
            to_next = 5 - (invites % 5) if invites % 5 != 0 else 5
            
            ref_text = (
                "🎁 <b>سیستم دعوت از دوستان</b>\n\n"
                f"👥 تعداد دعوت‌های موفق شما: <b>{invites}</b> نفر\n"
                f"🎯 تا دریافت جایزه بعدی: <b>{to_next}</b> نفر دیگر\n\n"
                "با دعوت از دوستان خود به ازای هر <b>۵ نفر</b>، یک <b>توکن تبلیغات رایگان (۲۴ ساعته)</b> دریافت کنید!\n\n"
                "🔗 <b>لینک اختصاصی دعوت شما:</b>\n"
                f"<code>{ref_link}</code>\n\n"
                "<i>این لینک را برای دوستان خود فوروارد کنید.</i>"
            )
            bot.edit_message_text(ref_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())
            
        # ----------------- شاخص بازار -----------------
        elif call.data == "market_index":
            try:
                res = requests.get("https://api.alternative.me/fng/", timeout=5).json()
                val = res['data'][0]['value']
                classification = res['data'][0]['value_classification']
                
                # ترجمه کلاسیفیکیشن
                fa_class = classification
                if classification == "Extreme Fear": fa_class = "ترس شدید"
                elif classification == "Fear": fa_class = "ترس"
                elif classification == "Neutral": fa_class = "خنثی"
                elif classification == "Greed": fa_class = "طمع"
                elif classification == "Extreme Greed": fa_class = "طمع شدید"
                
                index_text = (
                    "📊 <b>Market Index</b>\n\n"
                    f"مقدار شاخص: <b>{val}</b> از ۱۰۰\n"
                    f"وضعیت فعلی بازار: <b>{fa_class}</b>\n\n"
                    "<i>این شاخص میزان احساسات کلی بازار کریپتو را نشان می‌دهد.</i>"
                )
                bot.edit_message_text(index_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())
            except:
                bot.answer_callback_query(call.id, "❌ خطا در دریافت شاخص بازار", show_alert=True)
                
        # ----------------- سیستم تبدیل -----------------
        elif call.data == "convert_menu":
            bot.edit_message_text("💱 <b>مبدل لحظه‌ای به تومان</b>\n\nلطفاً ارز مورد نظر خود را انتخاب کنید:", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=convert_coin_panel())
            
        elif call.data.startswith("conv_"):
            coin_id = call.data.split("_")[1]
            coin_info = COINS[coin_id]
            
            user_states[call.from_user.id] = coin_id
            bot.edit_message_text(
                f"💱 <b>تبدیل {coin_info['fa']} ({coin_info['sym']}) به تومان</b>\n\n"
                f"لطفاً مقدار <b>{coin_info['fa']}</b> را که می‌خواهید تبدیل کنید بنویسید (مثلاً: 8):",
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                parse_mode="HTML",
                reply_markup=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("🔙 انصراف", callback_data="back_to_main"))
            )

        elif call.data == "back_to_main":
            if call.from_user.id in user_states:
                del user_states[call.from_user.id]
            bot.edit_message_text("📋 <b>منوی اصلی:</b>", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=main_panel())
            
    except Exception as e:
        print(f"Callback Error: {e}")

@bot.message_handler(func=lambda m: True)
def fallback(message):
    user_id = message.from_user.id

    # بررسی وضعیت تبدیل
    if user_id in user_states:
        coin_id = user_states[user_id]
        coin_info = COINS[coin_id]
        try:
            amount = float(message.text)
            
            # دریافت قیمت‌ها
            prices = get_crypto_prices()
            usd_rate = get_toman_price()
            
            if coin_id in prices:
                coin_usd = float(prices[coin_id]['price_usd'])
                total_usd = amount * coin_usd
                total_toman = total_usd * usd_rate
                
                result_text = (
                    f"✅ <b>نتیجه تبدیل:</b>\n\n"
                    f"💎 مقدار: <b>{amount:,.4f}</b> {coin_info['fa']} ({coin_info['sym']})\n"
                    f"💵 قیمت دلاری: <b>${coin_usd:,.2f}</b>\n"
                    f"💶 قیمت دلار به تومان: <b>{usd_rate:,.0f} تومان</b>\n"
                    f"➖➖➖➖➖➖➖➖\n"
                    f"💰 معادل تومانی: <b>{total_toman:,.0f} تومان</b>"
                )
                bot.reply_to(message, result_text, parse_mode="HTML", reply_markup=main_panel())
            else:
                bot.reply_to(message, "⚠️ متأسفانه قیمت این ارز در حال حاضر در دسترس نیست.", reply_markup=main_panel())
                
        except ValueError:
            bot.reply_to(message, "❌ لطفاً فقط یک عدد معتبر وارد کنید (مثلاً 1.5 یا 8).", reply_markup=main_panel())
            
        del user_states[user_id]
        return

    # پیام‌های عادی
    if not is_user_member(message.from_user.id):
        send_join_warning(message.chat.id)
    else:
        bot.reply_to(message, "برای استفاده از ربات، از دکمه‌های ربات استفاده کنید یا /start را بزنید 😊", reply_markup=main_panel())

keep_alive()
print("✅ ربات با تمام قابلیت‌های جدید روشن شد...")
bot.infinity_polling()
