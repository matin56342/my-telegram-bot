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

CHANNEL_USERNAME = "@testhon_arz" 
AUTO_POST_CHANNEL = "@testhon_arz" 

ADMIN_USER_ID = 8204160976
ADMIN_USERNAME = "Spider_ff1"

WELCOME_IMAGE_URL = "https://i.ibb.co/your-image-link.jpg" # 👈 لینک عکس خود را اینجا قرار دهید
BOT_USERNAME = "" 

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
    "44097": {"sym": "LINK", "fa": "چین لینک"},
    "43770": {"sym": "TON", "fa": "تون کوین"}
}

CACHE_DURATION = 60
cached_data = None
last_fetch_time = 0
cached_toman_rate = 0
last_toman_time = 0
user_states = {} 

DATA_FILE = "bot_data.json"
def load_data():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f: return json.load(f)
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
        for item in data: result[item['id']] = item
        cached_data = result
        last_fetch_time = current_time
        return result
    except Exception as e:
        return cached_data 

def get_toman_price():
    global cached_toman_rate, last_toman_time
    current_time = time.time()
    
    if cached_toman_rate > 0 and (current_time - last_toman_time < 60):
        return cached_toman_rate

    # دریافت مستقیم نرخ تتر به تومان از API والکس
    url = "https://api.wallex.ir/v1/otc/markets"
    headers = {'Accept': 'application/json', 'User-Agent': 'Mozilla/5.0'}
    try:
        response = requests.get(url, headers=headers, timeout=5)
        response.raise_for_status()
        data = response.json()
        rate = float(data['result']['USDTTMN']['stats']['lastPrice'])
        if rate > 1000: # اعتبارسنجی ساده
            cached_toman_rate = rate
            last_toman_time = current_time
            return rate
    except Exception as e:
        pass
        
    # اگر والکس خطا داد، تلاش برای دریافت از نوبیتکس (تقسیم بر 10 برای تبدیل ریال به تومان)
    try:
        res = requests.get("https://apiv2.nobitex.ir/v3/orderbook/USDTIRT", timeout=5).json()
        rate = float(res['lastTradePrice']) / 10
        cached_toman_rate = rate
        last_toman_time = current_time
        return rate
    except:
        return 60000 # قیمت پیش‌فرض در صورت قطعی کامل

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
    message += f"🕒 <i>آخرین بروزرسانی: {time_str}</i>\n🌐 <i>منبع: CoinLore</i>"
    
    if BOT_USERNAME:
        message += f"\n\n👉 <a href='https://t.me/{BOT_USERNAME}'><b>ورود به ربات</b></a>"
    return message

def build_hot_coin_message():
    data = get_crypto_prices()
    if not data: return "⚠️ دیتایی برای تحلیل وجود ندارد."
    hottest = None; max_change = -999
    for coin_id, info in COINS.items():
        if coin_id in data:
            try:
                change = float(data[coin_id]['percent_change_24h'])
                if change > max_change:
                    max_change = change
                    hottest = {"fa": info['fa'], "sym": info['sym'], "price": float(data[coin_id]['price_usd']), "change": change}
            except: continue
    if not hottest: return "⚠️ ارزی برای نمایش پیدا نشد."
    msg = (
        f"🔥 <b>داغ‌ترین ارز بازار در یک ساعت گذشته</b> 🔥\n\n"
        f"🚀 ارز: <b>{hottest['fa']} ({hottest['sym']})</b>\n"
        f"💵 قیمت لحظه‌ای: <b>${hottest['price']:,.4f}</b>\n"
        f"📈 رشد ۲۴ ساعته: <b>{hottest['change']:.2f}%</b> 🟢\n\n"
    )
    if BOT_USERNAME: msg += f"👉 <a href='https://t.me/{BOT_USERNAME}'><b>ورود به ربات</b></a>"
    return msg

def auto_post_prices():
    global BOT_USERNAME
    try:
        if not BOT_USERNAME: BOT_USERNAME = bot.get_me().username
    except: pass
    minute_counter = 0
    while True:
        try:
            msg_text = build_price_message()
            bot.send_message(AUTO_POST_CHANNEL, msg_text, parse_mode="HTML", disable_web_page_preview=True)
            minute_counter += 1
            if minute_counter >= 60:
                hot_msg = build_hot_coin_message()
                bot.send_message(AUTO_POST_CHANNEL, hot_msg, parse_mode="HTML", disable_web_page_preview=True)
                minute_counter = 0
        except Exception as e:
            print(f"❌ خطا در ارسال خودکار: {e}")
        time.sleep(60)

# ----------------- متن‌ها و پنل‌ها -----------------
def get_rules_text():
    return (
        "📜 <b>قوانین ربات ( نمودار لحظه ای ارز های دیجیتال ) تستون به شرح زیر می باشد</b> ♨️\n\n"
        "1- ربات هر 1 دقیقه یکبار بروزرسانی انجام می دهد و لیست را آپدیت می کند 🔁\n\n"
        "2- تیم سازنده ( مدیریت ربات تستون ) هیچگونه مسئولیتی در مقابل فعالیت شما در بازار کریپتو یا ترید را ندارد 🔴\n\n"
        "3- کاملا ربات در هر دقیقه نمودار دقیق رمز ارز ها را نشان می‌دهد و کاملا لحظه ای بر دقیقه می باشد 📊"
    )

def get_about_text():
    return (
        "ℹ️ <b>درباره ما</b>\n\n"
        "تیم ما متشکل از ابتدایی ترین ابزار ها می باشد ، این ربات پروژه ای برنامه ریزی شده برای نشان دادن لحظه ای قیمت کریپتو و بازار ارز می باشد ، تمامی عوامل و سرور ها 24 ساعته روی سیستم تمرکز دارند 🌀\n\n"
        "از تمامی کاربران تشکر میکنیم که تستون بات را انتخاب کردند 🌀"
    )

def main_panel(user_id):
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("💰 قیمت لحظه‌ای", callback_data="crypto_prices"),
        types.InlineKeyboardButton("🔄 به‌روزرسانی", callback_data="refresh_crypto")
    )
    markup.row(types.InlineKeyboardButton("🔥💱 تبدیل لحظه‌ای به تومان 💱🔥", callback_data="convert_menu"))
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
    bot.send_message(chat_id, "⚠️ برای بهره‌مندی از قابلیت‌های ربات، ابتدا باید در کانال زیر عضو شوید.\n\nپس از عضویت، روی دکمه «✅ عضو شدم» بزنید.", reply_markup=markup)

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
                    token_link = f"TOKEN-{''.join(random.choices(string.ascii_uppercase + string.digits, k=6))}"
                    db["tokens"].append({"owner": referrer_id, "token": token_link, "used": False})
                    try:
                        bot.send_message(int(referrer_id), f"🎉 <b>تبریک!</b>\n\nشما موفق شدید ۵ نفر را با لینک خود به ربات دعوت کنید.\n🎁 یک توکن تبلیغات رایگان (۲۴ ساعته) به شما تعلق گرفت.\n\n🔗 لینک توکن اختصاصی شما:\n<code>{token_link}</code>\n\nبرای استفاده از این توکن، لطفاً به پشتیبانی <b>@{ADMIN_USERNAME}</b> پیام دهید.", parse_mode="HTML")
                    except Exception: pass
        save_data(db)

    if not is_user_member(user_id):
        send_join_warning(message.chat.id)
        return
        
    welcome_caption = f"سلام {message.from_user.first_name} عزیز! 👋\n\nبه دنیای <b>تستون</b> خوش آمدی! 🚀\nدستیار هوشمند و لحظه‌ای بازار کریپتو در خدمت شماست.\n\nاز منوی زیر برای ناوبری استفاده کن:"
    try:
        bot.send_photo(chat_id=message.chat.id, photo=WELCOME_IMAGE_URL, caption=welcome_caption, parse_mode="HTML", reply_markup=main_panel(user_id))
    except Exception:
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
            bot.answer_callback_query(call.id, "❌ شما هنوز عضو نشده‌اید!", show_alert=True)
        return

    if not is_user_member(user_id):
        bot.answer_callback_query(call.id, "⚠️ ابتدا در کانال عضو شوید.", show_alert=True)
        return

    if call.data in ["crypto_prices", "refresh_crypto"]:
        bot.answer_callback_query(call.id, "⏳ در حال دریافت اطلاعات...")

    try:
        if call.data == "admin_stats":
            if user_id == ADMIN_USER_ID:
                stats_text = f"📊 <b>آمار کاربران ربات</b>\n\n👥 کل کاربران: <b>{len(db['users'])}</b> نفر\n🤝 کل دعوت‌ها: <b>{sum(u.get('invites', 0) for u in db['users'].values())}</b> نفر\n🎁 توکن‌های صادر شده: <b>{len(db['tokens'])}</b> عدد"
                bot.edit_message_text(stats_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())
            else: bot.answer_callback_query(call.id, "❌ دسترسی ندارید.", show_alert=True)
            return

        if call.data == "admin_broadcast":
            if user_id == ADMIN_USER_ID:
                user_states[user_id] = 'waiting_for_broadcast'
                bot.edit_message_text("📣 <b>ارسال پیام همگانی</b>\n\nلطفاً پیام خود را ارسال کنید تا برای همه کاربران برود.\n\n⚠️ برای انصراف دستور /cancel را بزنید.", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("🔙 انصراف", callback_data="back_to_main")))
            else: bot.answer_callback_query(call.id, "❌ دسترسی ندارید.", show_alert=True)
            return

        if call.data == "crypto_prices" or call.data == "refresh_crypto":
            if call.data == "refresh_crypto": last_fetch_time = 0 
            try:
                bot.edit_message_text(build_price_message(), chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=main_panel(user_id), disable_web_page_preview=True)
            except Exception as e:
                if "message is not modified" not in str(e): pass
            
        elif call.data == "rules":
            bot.edit_message_text(get_rules_text(), chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=main_panel(user_id))
        elif call.data == "about":
            bot.edit_message_text(get_about_text(), chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=main_panel(user_id))
        elif call.data == "advertise":
            bot.edit_message_text("📢 <b>تبلیغات</b>\n\nبرای ثبت تبلیغ در ربات به صورت جوین اجباری با آیدی زیر در پی وی ارتباط برقرار کنید.\n\n" f"👤 @{ADMIN_USERNAME}", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())
        elif call.data == "support":
            bot.edit_message_text("📞 <b>ارتباط با پشتیبانی</b>\n\nبرای ارتباط با پشتیبانی لطفاً با آیدی زیر ارتباط برقرار کنید .\n\n" f"👤 @{ADMIN_USERNAME}", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())
        elif call.data == "referral_menu":
            invites = db["users"].get(str(user_id), {}).get("invites", 0)
            try: bot_info_username = bot.get_me().username
            except: bot_info_username = ""
            ref_link = f"https://t.me/{bot_info_username}?start={user_id}" if bot_info_username else f"https://t.me/?start={user_id}"
            to_next = 5 - (invites % 5) if invites % 5 != 0 else 5
            ref_text = f"🎁 <b>سیستم دعوت از دوستان</b>\n\n👥 دعوت‌های موفق شما: <b>{invites}</b> نفر\n🎯 تا جایزه بعدی: <b>{to_next}</b> نفر\n\nبا دعوت هر <b>۵ نفر</b>، یک <b>توکن تبلیغات رایگان (۲۴ ساعته)</b> بگیرید!\n\n🔗 <b>لینک اختصاصی شما:</b>\n<code>{ref_link}</code>"
            bot.edit_message_text(ref_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())
        elif call.data == "market_index":
            try:
                res = requests.get("https://api.alternative.me/fng/", timeout=5).json()
                val = res['data'][0]['value']; classification = res['data'][0]['value_classification']
                fa_class = {"Extreme Fear":"ترس شدید","Fear":"ترس","Neutral":"خنثی","Greed":"طمع","Extreme Greed":"طمع شدید"}.get(classification, classification)
                bot.edit_message_text(f"📊 <b>Market Index</b>\n\nمقدار شاخص: <b>{val}</b> از ۱۰۰\nوضعیت فعلی بازار: <b>{fa_class}</b>", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=sub_panel())
            except: bot.answer_callback_query(call.id, "❌ خطا در دریافت شاخص بازار", show_alert=True)
        elif call.data == "convert_menu":
            bot.edit_message_text("💱 <b>مبدل لحظه‌ای به تومان</b>\n\nلطفاً ارز مورد نظر خود را انتخاب کنید:", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=convert_coin_panel())
        elif call.data.startswith("conv_"):
            coin_id = call.data.split("_")[1]; coin_info = COINS[coin_id]
            user_states[user_id] = coin_id
            bot.edit_message_text(f"💱 <b>تبدیل {coin_info['fa']} ({coin_info['sym']}) به تومان</b>\n\nلطفاً مقدار مورد نظر را بنویسید (مثلاً: 8):", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("🔙 انصراف", callback_data="back_to_main")))
        elif call.data == "back_to_main":
            if user_id in user_states: del user_states[user_id]
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id); start(call.message)
            except: bot.send_message(call.message.chat.id, "📋 منوی اصلی:", reply_markup=main_panel(user_id))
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
            bot.reply_to(message, "⏳ در حال ارسال پیام...")
            success = 0; failed = 0
            for u_id in list(db["users"].keys()):
                try:
                    bot.copy_message(chat_id=u_id, from_chat_id=message.chat.id, message_id=message.message_id)
                    success += 1; time.sleep(0.05) 
                except Exception: failed += 1
            bot.reply_to(message, f"✅ <b>ارسال همگانی پایان یافت!</b>\n\n📬 موفق: {success} نفر\n🚫 ناموفق: {failed} نفر", parse_mode="HTML", reply_markup=main_panel(user_id))
            del user_states[user_id]
        return
    if user_id in user_states and user_states[user_id] in COINS:
        coin_id = user_states[user_id]; coin_info = COINS[coin_id]
        try:
            amount = float(message.text)
            prices = get_crypto_prices(); usd_rate = get_toman_price()
            if coin_id in prices:
                coin_usd = float(prices[coin_id]['price_usd'])
                total_toman = amount * coin_usd * usd_rate
                result_text = f"✅ <b>نتیجه تبدیل:</b>\n\n💎 مقدار: <b>{amount:,.4f}</b> {coin_info['fa']}\n💵 قیمت دلاری: <b>${coin_usd:,.2f}</b>\n💶 نرخ دلار: <b>{usd_rate:,.0f} تومان</b>\n➖➖➖➖➖➖➖➖\n💰 معادل تومانی: <b>{total_toman:,.0f} تومان</b>"
                bot.reply_to(message, result_text, parse_mode="HTML", reply_markup=main_panel(user_id))
            else: bot.reply_to(message, "⚠️ قیمت این ارز در دسترس نیست.", reply_markup=main_panel(user_id))
        except ValueError: bot.reply_to(message, "❌ لطفاً فقط یک عدد معتبر وارد کنید.", reply_markup=main_panel(user_id))
        del user_states[user_id]
        return
    if not is_user_member(user_id): send_join_warning(message.chat.id)
    else: bot.reply_to(message, "برای استفاده از ربات، از دکمه‌ها استفاده کنید یا /start را بزنید 😊", reply_markup=main_panel(user_id))

if __name__ == '__main__':
    keep_alive()
    threading.Thread(target=auto_post_prices, daemon=True).start()
    bot.infinity_polling()
