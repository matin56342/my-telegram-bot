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
import threading

TOKEN = os.environ.get("TELEGRAM_TOKEN")
bot = telebot.TeleBot(TOKEN)

# 👇 آیدی کانال‌ها
CHANNEL_USERNAME = "@testhon_arz" 
AUTO_POST_CHANNEL = "@testhon_arz" 

ADMIN_USER_ID = 8204160976
ADMIN_USERNAME = "Spider_ff1"

# 👇 لینک مستقیم عکس خوش‌آمدگویی (عکس رو توی سایت آپلود کن و لینکش رو اینجا بذار)
WELCOME_IMAGE_URL = "https://i.ibb.co/your-image-link.jpg" # ⚠️ این خط را حتماً تغییر بده

BOT_USERNAME = "" 

# 👇 آیدی‌های CoinCap (دقیق‌ترین منبع قیمت)
COINS = {
    "bitcoin": {"sym": "BTC", "fa": "بیت کوین"},
    "ethereum": {"sym": "ETH", "fa": "اتریوم"},
    "binance-coin": {"sym": "BNB", "fa": "بایننس"},
    "solana": {"sym": "SOL", "fa": "سولانا"},
    "ripple": {"sym": "XRP", "fa": "ریپل"},
    "cardano": {"sym": "ADA", "fa": "کاردانو"},
    "dogecoin": {"sym": "DOGE", "fa": "دوج کوین"},
    "tron": {"sym": "TRX", "fa": "ترون"},
    "polkadot": {"sym": "DOT", "fa": "پولکادات"},
    "litecoin": {"sym": "LTC", "fa": "لایت کوین"},
    "chainlink": {"sym": "LINK", "fa": "چین لینک"},
    "the-open-network": {"sym": "TON", "fa": "تون کوین"}
}

CACHE_DURATION = 60
cached_data = None
last_fetch_time = 0
user_states = {} 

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

# ----------------- توابع دریافت قیمت (تغییر یافته به CoinCap) -----------------
def get_crypto_prices():
    global cached_data, last_fetch_time
    current_time = time.time()
    
    if cached_data and (current_time - last_fetch_time < CACHE_DURATION):
        return cached_data
        
    ids = ",".join(COINS.keys())
    url = f"https://api.coincap.io/v2/assets?ids={ids}"
    
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        data = response.json()
        
        result = {}
        for item in data.get('data', []):
            result[item['id']] = {
                'price_usd': item['priceUsd'],
                'percent_change_24h': item['changePercent24Hr'],
                'market_cap_usd': item['marketCapUsd']
            }
            
        cached_data = result
        last_fetch_time = current_time
        return result
    except Exception as e:
        print(f"API Error: {e}")
        return cached_data 

def get_toman_price():
    try:
        res = requests.get("https://api.nobitex.ir/v2/orderbook/USDTIRT", timeout=5).json()
        return float(res['lastTradePrice']) / 10
    except:
        return 60000

def build_price_message():
    global last_fetch_time, BOT_USERNAME
    data = get_crypto_prices()
    if not data:
        return "⚠️ متأسفانه در حال حاضر امکان دریافت قیمت‌ها وجود ندارد. لطفاً بعداً تلاش کنید."
    
    message = "📊 <b>قیمت لحظه‌ای ۱۲ ارز دیجیتال برتر (دلار)</b>\n\n"
    for coin_id, info in COINS.items():
        if coin_id in data:
            item = data[coin_id]
            try:
                price = float(item['price_usd']) if item['price_usd'] else 0.0
                change = float(item['percent_change_24h']) if item['percent_change_24h'] else 0.0
                market_cap = float(item['market_cap_usd']) if item['market_cap_usd'] else 0.0
            except: continue
            if change > 0: change_icon = "🟢"; sign = "+"
            elif change < 0: change_icon = "🔴"; sign = ""
            else: change_icon = "⚪"; sign = ""
            if price >= 1_000_000: price_str = f"${price:,.0f}"
            elif price >= 1: price_str = f"${price:,.2f}"
            else: price_str = f"${price:,.4f}"
            if market_cap >= 1_000_000_000: mcap_str = f"${market_cap/1_000_000_000:.1f}B"
            elif market_cap >= 1_000_000: mcap_str = f"${market_cap/1_000_000:.0f}M"
            else: mcap_str = f"${market_cap:,.0f}"
            message += f"<b>{info['sym']}</b> | {price_str}\n   تغییر ۲۴س: {change_icon} {sign}{change:.2f}%\n   مارکت‌کپ: {mcap_str}\n\n"
            
    time_str = datetime.fromtimestamp(last_fetch_time).strftime('%Y-%m-%d %H:%M:%S') if last_fetch_time > 0 else "نامشخص"
    message += f"🕒 <i>آخرین بروزرسانی: {time_str}</i>\n🌐 <i>منبع: CoinCap</i>"
    
    if BOT_USERNAME:
        message += f"\n\n👉 <a href='https://t.me/{BOT_USERNAME}'><b>ورود به ربات</b></a>"
        
    return message

# ----------------- تابع پیدا کردن داغ‌ترین ارز -----------------
def build_hot_coin_message():
    data = get_crypto_prices()
    if not data: return "⚠️ دیتایی برای تحلیل وجود ندارد."
    
    hottest = None
    max_change = -999
    
    for coin_id, info in COINS.items():
        if coin_id in data:
            try:
                change = float(data[coin_id]['percent_change_24h'])
                if change > max_change:
                    max_change = change
                    price = float(data[coin_id]['price_usd'])
                    hottest = {
                        "fa": info['fa'], "sym": info['sym'], 
                        "price": price, "change": change
                    }
            except: continue
            
    if not hottest: return "⚠️ ارزی برای نمایش پیدا نشد."
    
    msg = (
        f"🔥 <b>داغ‌ترین ارز بازار در یک ساعت گذشته</b> 🔥\n\n"
        f"🚀 ارز: <b>{hottest['fa']} ({hottest['sym']})</b>\n"
        f"💵 قیمت لحظه‌ای: <b>${hottest['price']:,.4f}</b>\n"
        f"📈 رشد ۲۴ ساعته: <b>{hottest['change']:.2f}%</b> 🟢\n\n"
    )
    
    if BOT_USERNAME:
        msg += f"👉 <a href='https://t.me/{BOT_USERNAME}'><b>ورود به ربات برای خرید و تبدیل</b></a>"
        
    return msg

# ----------------- تابع ارسال خودکار به کانال -----------------
def auto_post_prices():
    global BOT_USERNAME
    print(f"🔄 سیستم ارسال خودکار به کانال {AUTO_POST_CHANNEL} فعال شد...")
    
    try:
        if not BOT_USERNAME:
            BOT_USERNAME = bot.get_me().username
    except: pass

    minute_counter = 0
    
    while True:
        try:
            # 1. ارسال لیست قیمت‌ها (هر دقیقه)
            msg_text = build_price_message()
            bot.send_message(AUTO_POST_CHANNEL, msg_text, parse_mode="HTML", disable_web_page_preview=True)
            
            # 2. ارسال داغ‌ترین ارز (هر 60 دقیقه)
            minute_counter += 1
            if minute_counter >= 60:
                hot_msg = build_hot_coin_message()
                bot.send_message(AUTO_POST_CHANNEL, hot_msg, parse_mode="HTML", disable_web_page_preview=True)
                print(f"🔥 پیام داغ‌ترین ارز در کانال ارسال شد.")
                minute_counter = 0 # ریست کردن تایمر
                
            print(f"✅ پیام لیست قیمت در کانال ارسال شد. ({datetime.now().strftime('%H:%M:%S')})")
        except Exception as e:
            print(f"❌ خطا در ارسال خودکار به کانال: {e}")
            
        time.sleep(60)

# ----------------- متن‌ها و پنل‌ها -----------------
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

def main_panel(user_id):
    markup = types.InlineKeyboardMarkup(row_width=2)
    
    # دکمه‌های ردیف اول
    markup.add(
        types.InlineKeyboardButton("💰 قیمت لحظه‌ای", callback_data="crypto_prices"),
        types.InlineKeyboardButton("🔄 به‌روزرسانی", callback_data="refresh_crypto")
    )
    
    # 👇 دکمه تبدیل (پررنگ و تمام عرض)
    markup.row(types.InlineKeyboardButton("🔥💱 تبدیل لحظه‌ای به تومان 💱🔥", callback_data="convert_menu"))
    
    # دکمه‌های ردیف سوم به بعد
    markup.add(
        types.InlineKeyboardButton("🎁 جایزه", callback_data="referral_menu"),
        types.InlineKeyboardButton("📊 Market Index", callback_data="market_index"),
        types.InlineKeyboardButton("📜 قوانین", callback_data="rules"),
        types.InlineKeyboardButton("ℹ️ درباره ما", callback_data="about"),
        types.InlineKeyboardButton("📞 ارتباط با پشتیبانی", callback_data="support"),
        types.InlineKeyboardButton("📢 تبلیغات", callback_data="advertise")
    )
    
    if user_id == ADMIN_USER_ID:
        markup.add(types.InlineKeyboardButton("📣 ارسال پیام همگانی", callback_data="admin_broadcast"))
        markup.add(types.InlineKeyboardButton("📊 آمار کاربران", callback_data="admin_stats"))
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
    user_id = message.from_user.id
    user_id_str = str(user_id)
    
    if user_id_str not in db["users"]:
        db["users"][user_id_str] = {"invites": 0, "invited_by": None}
        args = message.text.split()
        if len(args) > 1:
            referrer_id = args[1]
            if referrer_id != user_id_str and referrer_id in db["users"]:
                db["users"][user_id_str]["invited_by"] = referrer_id
                db["users"][referrer_id]["invites"] += 1
                if db["users"][referrer_id]["invites"] % 5 == 0:
                    token_code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
                    token_link = f"TOKEN-{token_code}"
                    db["tokens"].append({"owner": referrer_id, "token": token_link, "used": False})
                    try:
                        bot.send_message(int(referrer_id), f"🎉 <b>تبریک!</b>\n\nشما موفق شدید ۵ نفر را با لینک خود به ربات دعوت کنید.\n🎁 یک توکن تبلیغات رایگان (۲۴ ساعته) به شما تعلق گرفت.\n\n🔗 لینک توکن اختصاصی شما:\n<code>{token_link}</code>\n\nبرای استفاده از این توکن، لطفاً به پشتیبانی <b>@{ADMIN_USERNAME}</b> پیام دهید.", parse_mode="HTML")
                    except Exception as e: pass
        save_data(db)

    if not is_user_member(user_id):
        send_join_warning(message.chat.id)
        return
        
    # متن خوش‌آمدگویی همراه با عکس
    welcome_caption = (
        f"سلام {message.from_user.first_name} عزیز! 👋\n\n"
        "به دنیای <b>تستون</b> خوش آمدی! 🚀\n"
        "دستیار هوشمند و لحظه‌ای بازار کریپتو در خدمت شماست.\n\n"
        "از منوی زیر برای ناوبری استفاده کن:"
    )
    
    try:
        bot.send_photo(
            chat_id=message.chat.id,
            photo=WELCOME_IMAGE_URL,
            caption=welcome_caption,
            parse_mode="HTML",
            reply_markup=main_panel(user_id)
        )
    except Exception as e:
        bot.send_message(message.chat.id, welcome_caption, parse_mode="HTML", reply_markup=main_panel(user_id))

@bot.callback_query_handler(func=lambda call: True)
def callback(call):
    global last_fetch_time
    user_id = call.from_user.id
    
    if call.data == "check_join":
        if is_user_member(user_id):
            try: bot.delete_message(call.message.chat.id, call.message.message_id)
            except: pass
            start(call.message) 
        else:
            bot.answer_callback_query(call.id, "❌ شما هنوز در کانال عضو نشده‌اید!", show_alert=True)
        return

    if not is_user_member(user_id):
        bot.answer_callback_query(call.id, "⚠️ لطفاً ابتدا در کانال عضو شوید.", show_alert=True)
        return

    if call.data in ["crypto_prices", "refresh_crypto"]:
        bot.answer_callback_query(call.id, "⏳ در حال دریافت اطلاعات...")

    try:
        if call.data == "admin_stats":
            if user_id == ADMIN_USER_ID:
                total_users = len(db["users"])
                total_invites = sum(user.get("invites", 0) for user in db["users"].values())
                total_tokens = len(db["tokens"])
                stats_text = (
                    "📊 <b>آمار کاربران ربات</b>\n\n"
                    f"👥 تعداد کل کاربران: <b>{total_users}</b> نفر\n"
                    f"🤝 تعداد کل دعوت‌های موفق: <b>{total_invites}</b> نفر\n"
                    f"🎁 تعداد توکن‌های صادر شده: <b>{total_tokens}</b> عدد\n\n"
                    "<i>* این آمار بر اساس دیتابیس فعلی ربات به‌روزرسانی می‌شود.</i>"
                )
                bot.edit_message_text(stats_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())
            else:
                bot.answer_callback_query(call.id, "❌ شما دسترسی به این بخش ندارید.", show_alert=True)
            return

        if call.data == "admin_broadcast":
            if user_id == ADMIN_USER_ID:
                user_states[user_id] = 'waiting_for_broadcast'
                bot.edit_message_text(
                    "📣 <b>ارسال پیام همگانی</b>\n\n"
                    "لطفاً پیام مورد نظر خود (متن، عکس یا هر چیزی) را ارسال کنید تا برای تمامی کاربران ربات ارسال شود.\n\n"
                    "⚠️ برای انصراف دستور /cancel را بزنید.",
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                    parse_mode="HTML",
                    reply_markup=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("🔙 انصراف", callback_data="back_to_main"))
                )
            else:
                bot.answer_callback_query(call.id, "❌ شما دسترسی به این بخش ندارید.", show_alert=True)
            return

        if call.data == "crypto_prices" or call.data == "refresh_crypto":
            if call.data == "refresh_crypto": last_fetch_time = 0 
            msg_text = build_price_message()
            try:
                bot.edit_message_text(msg_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=main_panel(user_id), disable_web_page_preview=True)
            except Exception as e:
                if "message is not modified" not in str(e): pass
            
        elif call.data == "rules":
            bot.edit_message_text(get_rules_text(), chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=main_panel(user_id))
            
        elif call.data == "about":
            bot.edit_message_text(get_about_text(), chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=main_panel(user_id))

        elif call.data == "advertise":
            adv_text = "📢 <b>تبلیغات</b>\n\nبرای ثبت تبلیغ در ربات به صورت جوین اجباری با آیدی زیر در پی وی ارتباط برقرار کنید.\n\n" f"👤 @{ADMIN_USERNAME}"
            bot.edit_message_text(adv_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())

        elif call.data == "support":
            support_text = "📞 <b>ارتباط با پشتیبانی</b>\n\nبرای ارتباط با پشتیبانی لطفاً با آیدی زیر ارتباط برقرار کنید .\n\n" f"👤 @{ADMIN_USERNAME}"
            bot.edit_message_text(support_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())
            
        elif call.data == "referral_menu":
            invites = db["users"].get(str(user_id), {}).get("invites", 0)
            try:
                bot_info_username = bot.get_me().username
            except:
                bot_info_username = ""
                
            ref_link = f"https://t.me/{bot_info_username}?start={user_id}" if bot_info_username else f"https://t.me/?start={user_id}"
            to_next = 5 - (invites % 5) if invites % 5 != 0 else 5
            ref_text = (
                "🎁 <b>سیستم دعوت از دوستان</b>\n\n"
                f"👥 تعداد دعوت‌های موفق شما: <b>{invites}</b> نفر\n"
                f"🎯 تا دریافت جایزه بعدی: <b>{to_next}</b> نفر دیگر\n\n"
                "با دعوت از دوستان خود به ازای هر <b>۵ نفر</b>، یک <b>توکن تبلیغات رایگان (۲۴ ساعته)</b> دریافت کنید!\n\n"
                "🔗 <b>لینک اختصاصی دعوت شما:</b>\n"
                f"<code>{ref_link}</code>"
            )
            bot.edit_message_text(ref_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())
            
        elif call.data == "market_index":
            try:
                res = requests.get("https://api.alternative.me/fng/", timeout=5).json()
                val = res['data'][0]['value']
                classification = res['data'][0]['value_classification']
                fa_class = classification
                if classification == "Extreme Fear": fa_class = "ترس شدید"
                elif classification == "Fear": fa_class = "ترس"
                elif classification == "Neutral": fa_class = "خنثی"
                elif classification == "Greed": fa_class = "طمع"
                elif classification == "Extreme Greed": fa_class = "طمع شدید"
                index_text = f"📊 <b>Market Index</b>\n\nمقدار شاخص: <b>{val}</b> از ۱۰۰\nوضعیت فعلی بازار: <b>{fa_class}</b>"
                bot.edit_message_text(index_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())
            except:
                bot.answer_callback_query(call.id, "❌ خطا در دریافت شاخص بازار", show_alert=True)
                
        elif call.data == "convert_menu":
            bot.edit_message_text("💱 <b>مبدل لحظه‌ای به تومان</b>\n\nلطفاً ارز مورد نظر خود را انتخاب کنید:", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=convert_coin_panel())
            
        elif call.data.startswith("conv_"):
            coin_id = call.data.split("_")[1]
            coin_info = COINS[coin_id]
            user_states[user_id] = coin_id
            bot.edit_message_text(
                f"💱 <b>تبدیل {coin_info['fa']} ({coin_info['sym']}) به تومان</b>\n\nلطفاً مقدار مورد نظر را بنویسید (مثلاً: 8):",
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                parse_mode="HTML",
                reply_markup=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("🔙 انصراف", callback_data="back_to_main"))
            )

        elif call.data == "back_to_main":
            if user_id in user_states: del user_states[user_id]
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
                start(call.message)
            except:
                bot.send_message(call.message.chat.id, "📋 منوی اصلی:", reply_markup=main_panel(user_id))
            
    except Exception as e:
        print(f"Callback Error: {e}")

@bot.message_handler(func=lambda m: True)
def fallback(message):
    user_id = message.from_user.id

    if message.text == "/cancel" and user_id == ADMIN_USER_ID:
        if user_id in user_states: del user_states[user_id]
        bot.reply_to(message, "❌ عملیات لغو شد.", reply_markup=main_panel(user_id))
        return

    if user_id in user_states and user_states[user_id] == 'waiting_for_broadcast':
        if user_id == ADMIN_USER_ID:
            bot.reply_to(message, "⏳ در حال ارسال پیام به تمامی کاربران... لطفاً صبر کنید.")
            success = 0
            failed = 0
            all_users = list(db["users"].keys())
            for u_id in all_users:
                try:
                    bot.copy_message(chat_id=u_id, from_chat_id=message.chat.id, message_id=message.message_id)
                    success += 1
                    time.sleep(0.05) 
                except Exception:
                    failed += 1
            report = f"✅ <b>ارسال همگانی پایان یافت!</b>\n\n📬 ارسال موفق: {success} نفر\n🚫 ارسال ناموفق (ربات را بلاک کرده‌اند): {failed} نفر"
            bot.reply_to(message, report, parse_mode="HTML", reply_markup=main_panel(user_id))
            del user_states[user_id]
        return

    if user_id in user_states and user_states[user_id] in COINS:
        coin_id = user_states[user_id]
        coin_info = COINS[coin_id]
        try:
            amount = float(message.text)
            prices = get_crypto_prices()
            usd_rate = get_toman_price()
            
            if coin_id in prices:
                coin_usd = float(prices[coin_id]['price_usd'])
                total_usd = amount * coin_usd
                total_toman = total_usd * usd_rate
                result_text = (
                    f"✅ <b>نتیجه تبدیل:</b>\n\n"
                    f"💎 مقدار: <b>{amount:,.4f}</b> {coin_info['fa']}\n"
                    f"💵 قیمت دلاری: <b>${coin_usd:,.2f}</b>\n"
                    f"💶 نرخ دلار: <b>{usd_rate:,.0f} تومان</b>\n"
                    f"➖➖➖➖➖➖➖➖\n"
                    f"💰 معادل تومانی: <b>{total_toman:,.0f} تومان</b>"
                )
                bot.reply_to(message, result_text, parse_mode="HTML", reply_markup=main_panel(user_id))
            else:
                bot.reply_to(message, "⚠️ متأسفانه قیمت این ارز در حال حاضر در دسترس نیست.", reply_markup=main_panel(user_id))
        except ValueError:
            bot.reply_to(message, "❌ لطفاً فقط یک عدد معتبر وارد کنید (مثلاً 1.5 یا 8).", reply_markup=main_panel(user_id))
        del user_states[user_id]
        return

    if not is_user_member(user_id):
        send_join_warning(message.chat.id)
    else:
        bot.reply_to(message, "برای استفاده از ربات، از دکمه‌های ربات استفاده کنید یا /start را بزنید 😊", reply_markup=main_panel(user_id))

if __name__ == '__main__':
    keep_alive()
    threading.Thread(target=auto_post_prices, daemon=True).start()
    print("✅ ربات روشن شد...")
    bot.infinity_polling()
