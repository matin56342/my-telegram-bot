import telebot
from telebot import types
from keep_alive import keep_alive
import os
import requests
import time
from datetime import datetime
import random
import string
import threading
from pymongo import MongoClient
from bson.objectid import ObjectId

TOKEN = os.environ.get("TELEGRAM_TOKEN")
bot = telebot.TeleBot(TOKEN)

MONGO_URI = os.environ.get("MONGO_URI") 

CHANNEL_USERNAME = "@testhon_arz" 
AUTO_POST_CHANNEL = "@testhon_arz" 

ADMIN_USER_ID = 8204160976
ADMIN_USERNAME = "Spider_ff1"
WELCOME_IMAGE_URL = "https://i.ibb.co/your-image-link.jpg" 

BOT_USERNAME = "" 

COINS = {
    "90": {"sym": "BTC", "fa": "بیت کوین"},
    "80": {"sym": "ETH", "fa": "اتریوم"},
    "2710": {"sym": "BNB", "fa": "بایننس"},
    "2": {"sym": "DOGE", "fa": "دوج کوین"},
    "518": {"sym": "USDT", "fa": "تتر"},
    "2713": {"sym": "TRX", "fa": "ترون"},
    "43770": {"sym": "TON", "fa": "تون کوین"},
    "48543": {"sym": "SOL", "fa": "سولانا"},
    "58": {"sym": "XRP", "fa": "ریپل"},
    "27500": {"sym": "SHIB", "fa": "شیبا اینو"},
    "47449": {"sym": "SUI", "fa": "سویی"}
}

try:
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=30000, connectTimeoutMS=30000, socketTimeoutMS=30000, tlsAllowInvalidCertificates=True)
    db = client['testhon_bot']
    users_col = db['users']
    ads_col = db['ads']
    print("✅ اتصال به دیتابیس با موفقیت انجام شد.")
except Exception as e:
    print(f"❌ خطا در اتصال به دیتابیس: {e}")

CACHE_DURATION = 60
cached_data = None
last_fetch_time = 0
cached_toman_rate = 0
last_toman_time = 0
user_states = {} 

# ----------------- توابع دریافت قیمت -----------------
def get_crypto_prices():
    global cached_data, last_fetch_time
    current_time = time.time()
    if cached_data and (current_time - last_fetch_time < CACHE_DURATION): return cached_data
    ids = ",".join(COINS.keys())
    url = f"https://api.coinlore.net/api/ticker/?id={ids}"
    try:
        response = requests.get(url, timeout=15)
        response.raise_for_status()
        data = response.json()
        result = {item['id']: item for item in data}
        cached_data = result
        last_fetch_time = current_time
        return result
    except: return cached_data 

def get_toman_price():
    global cached_toman_rate, last_toman_time
    current_time = time.time()
    if cached_toman_rate > 0 and (current_time - last_toman_time < CACHE_DURATION): return cached_toman_rate
    try:
        res = requests.get("https://api.wallex.ir/v1/otc/markets", timeout=5).json()
        rate = float(res['result']['USDTTMN']['stats']['lastPrice'])
        if rate > 1000:
            cached_toman_rate = rate; last_toman_time = current_time; return rate
    except: pass
    try:
        res = requests.get("https://apiv2.nobitex.ir/v3/orderbook/USDTIRT", timeout=5).json()
        rate = float(res['lastTradePrice']) / 10
        if rate > 1000:
            cached_toman_rate = rate; last_toman_time = current_time; return rate
    except: pass
    return cached_toman_rate if cached_toman_rate > 0 else 60000

def build_price_message():
    global last_fetch_time, BOT_USERNAME
    data = get_crypto_prices()
    usd_rate = get_toman_price()
    if not data: data = {}
    message = f"📊 <b>قیمت لحظه‌ای {len(COINS)} ارز دیجیتال برتر (دلار)</b>\n\n"
    for coin_id, info in COINS.items():
        if coin_id in data:
            item = data[coin_id]
            try:
                price = float(item['price_usd']) if item['price_usd'] else 0.0
                change = float(item['percent_change_24h']) if item['percent_change_24h'] else 0.0
                market_cap = float(item['market_cap_usd']) if item['market_cap_usd'] else 0.0
            except: price, change, market_cap = 0.0, 0.0, 0.0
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
        else: message += f"<b>{info['sym']}</b> | \n\n"
    message += "➖➖➖➖➖➖➖➖\n"
    message += f"💵 <b>دلار آمریکا</b> | {usd_rate:,.0f} تومان\n"
    message += f"🥇 <b>طلای ۱۸ عیار (گرم)</b> | \n" 
    message += "➖➖➖➖➖➖➖➖\n\n"
    time_str = datetime.fromtimestamp(last_fetch_time).strftime('%H:%M:%S') if last_fetch_time > 0 else "نامشخص"
    message += f"🕒 <i>آخرین بروزرسانی: {time_str}</i>\n🌐 <i>منبع: CoinLore, Wallex, Nobitex</i>"
    if BOT_USERNAME: message += f"\n\n👉 <a href='https://t.me/{BOT_USERNAME}'><b>ورود به ربات</b></a>"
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
    if not hottest: return "⚠️ ارزی پیدا نشد."
    msg = f"🔥 <b>داغ‌ترین ارز بازار</b> 🔥\n\n🚀 ارز: <b>{hottest['fa']} ({hottest['sym']})</b>\n💵 قیمت: <b>${hottest['price']:,.4f}</b>\n📈 رشد: <b>{hottest['change']:.2f}%</b> 🟢\n\n"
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
            bot.send_message(AUTO_POST_CHANNEL, build_price_message(), parse_mode="HTML", disable_web_page_preview=True)
            minute_counter += 1
            if minute_counter >= 60:
                bot.send_message(AUTO_POST_CHANNEL, build_hot_coin_message(), parse_mode="HTML", disable_web_page_preview=True)
                minute_counter = 0
        except Exception as e: print(f"❌ خطا در ارسال خودکار: {e}")
        time.sleep(60)

# ----------------- کیبوردهای اصلی (پایین صفحه) -----------------
def reply_main_panel(user_id):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add(
        "💰 قیمت لحظه‌ای", "🔄 به‌روزرسانی",
        "👤 حساب کاربری من", "🛒 بازار آگهی‌ها",
        "🎁 جایزه", "📊 Market Index",
        "📜 قوانین", "📖 راهنما",
        "📞 پشتیبانی", "📢 تبلیغات"
    )
    markup.row("🔥💱 تبدیل لحظه‌ای به تومان 💱🔥")
    
    if str(user_id) == str(ADMIN_USER_ID):
        markup.add("📣 ارسال پیام همگانی", "📊 آمار کاربران")
    return markup

def reply_market_panel():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=1)
    markup.add("📝 ثبت آگهی جدید", "📋 مشاهده تمام آگهی‌ها", "📂 آگهی‌های من", "🔙 برگشت به منو")
    return markup

def reply_cancel_panel():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("🔙 انصراف و بازگشت")
    return markup

# منوی تبدیل به دلیل تعدد دکمه‌ها شیشه‌ای می‌مونه
def inline_convert_panel():
    markup = types.InlineKeyboardMarkup(row_width=2)
    for coin_id, info in COINS.items():
        markup.add(types.InlineKeyboardButton(f"{info['fa']} ({info['sym']})", callback_data=f"conv_{coin_id}"))
    markup.add(types.InlineKeyboardButton("دلار آمریکا (USD)", callback_data="conv_usd"))
    markup.add(types.InlineKeyboardButton("🔙 برگشت", callback_data="back_to_main_inline"))
    return markup

def is_user_member(user_id):
    try:
        member = bot.get_chat_member(CHANNEL_USERNAME, user_id)
        return member.status in ['member', 'administrator', 'creator']
    except: return False

def send_join_warning(chat_id):
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("📢 عضویت در کانال", url=f"https://t.me/{CHANNEL_USERNAME.lstrip('@')}"))
    markup.add(types.InlineKeyboardButton("✅ عضو شدم", callback_data="check_join"))
    bot.send_message(chat_id, "⚠️ برای استفاده از ربات، ابتدا در کانال زیر عضو شوید.", reply_markup=markup)

# ----------------- هندلرها -----------------
@bot.message_handler(commands=['start', 'menu'])
def start(message):
    user_id = message.from_user.id
    user_id_str = str(user_id)
    
    user = users_col.find_one({"user_id": user_id_str})
    if not user:
        new_user = {"user_id": user_id_str, "first_name": message.from_user.first_name, "username": message.from_user.username, "invites": 0, "invited_by": None}
        args = message.text.split()
        if len(args) > 1:
            referrer_id = args[1]
            if referrer_id != user_id_str:
                ref_user = users_col.find_one({"user_id": referrer_id})
                if ref_user:
                    new_user["invited_by"] = referrer_id
                    users_col.update_one({"user_id": referrer_id}, {"$inc": {"invites": 1}})
                    if (ref_user.get("invites", 0) + 1) % 5 == 0:
                        token_link = f"TOKEN-{''.join(random.choices(string.ascii_uppercase + string.digits, k=6))}"
                        db['tokens'].insert_one({"owner": referrer_id, "token": token_link, "used": False})
                        try: bot.send_message(int(referrer_id), f"🎉 <b>تبریک!</b>\n\nشما ۵ نفر را دعوت کردید.\n🎁 توکن تبلیغات رایگان شما:\n<code>{token_link}</code>\n\nبرای استفاده به پشتیبانی <b>@{ADMIN_USERNAME}</b> پیام دهید.", parse_mode="HTML")
                        except: pass
        users_col.insert_one(new_user)

    if not is_user_member(user_id):
        send_join_warning(message.chat.id)
        return
        
    welcome_caption = f"سلام {message.from_user.first_name} عزیز! 👋\n\nبه دنیای <b>تستون</b> خوش آمدی! 🚀\nاز منوی پایین صفحه استفاده کن:"
    try: bot.send_photo(chat_id=message.chat.id, photo=WELCOME_IMAGE_URL, caption=welcome_caption, parse_mode="HTML", reply_markup=reply_main_panel(user_id))
    except: bot.send_message(message.chat.id, welcome_caption, parse_mode="HTML", reply_markup=reply_main_panel(user_id))

@bot.callback_query_handler(func=lambda call: True)
def callback(call):
    global last_fetch_time, last_toman_time
    user_id = call.from_user.id
    user_id_str = str(user_id)
    
    if call.data == "check_join":
        if is_user_member(user_id):
            try: bot.delete_message(call.message.chat.id, call.message.message_id)
            except: pass
            start(call.message) 
        else: bot.answer_callback_query(call.id, "❌ شما هنوز عضو نشده‌اید!", show_alert=True)
        return

    if not is_user_member(user_id):
        bot.answer_callback_query(call.id, "⚠️ ابتدا در کانال عضو شوید.", show_alert=True)
        return

    try:
        # دکمه‌های شیشه‌ای باقیمانده (تبدیل و ادمین)
        if call.data == "back_to_main_inline":
            try: bot.delete_message(call.message.chat.id, call.message.message_id)
            except: pass
            bot.send_message(call.message.chat.id, "📋 منوی اصلی:", reply_markup=reply_main_panel(user_id))
            
        elif call.data == "conv_usd":
            user_states[user_id] = {"state": "convert", "coin_id": "usd"}
            bot.edit_message_text("💱 <b>تبدیل دلار آمریکا</b>\n\nمقدار دلار را بنویسید (مثلاً: 100):", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML")

        elif call.data.startswith("conv_"):
            coin_id = call.data.split("_")[1]
            coin_info = COINS.get(coin_id)
            if not coin_info: return
            user_states[user_id] = {"state": "convert", "coin_id": coin_id}
            bot.edit_message_text(f"💱 <b>تبدیل {coin_info['fa']}</b>\n\nمقدار را بنویسید (مثلاً: 8):", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML")

        elif call.data.startswith("approve_ad_"):
            if str(user_id) == str(ADMIN_USER_ID):
                ad_id = call.data.split("_")[2]
                ads_col.update_one({"_id": ObjectId(ad_id)}, {"$set": {"status": "approved"}})
                ad = ads_col.find_one({"_id": ObjectId(ad_id)})
                bot.edit_message_text("✅ آگهی تایید شد.", chat_id=call.message.chat.id, message_id=call.message.message_id)
                try: bot.send_message(int(ad['user_id']), "✅ آگهی شما تایید و منتشر شد.")
                except: pass

        elif call.data.startswith("reject_ad_"):
            if str(user_id) == str(ADMIN_USER_ID):
                ad_id = call.data.split("_")[2]
                ads_col.update_one({"_id": ObjectId(ad_id)}, {"$set": {"status": "rejected"}})
                ad = ads_col.find_one({"_id": ObjectId(ad_id)})
                bot.edit_message_text("❌ آگهی رد شد.", chat_id=call.message.chat.id, message_id=call.message.message_id)
                try: bot.send_message(int(ad['user_id']), "❌ متأسفانه آگهی شما رد شد.")
                except: pass
    except Exception as e:
        print(f"Callback Error: {e}")

@bot.message_handler(func=lambda m: True)
def fallback(message):
    user_id = message.from_user.id
    user_id_str = str(user_id)
    text = message.text

    # لغو عملیات
    if text == "/cancel" or text == "🔙 انصراف و بازگشت":
        if user_id in user_states: del user_states[user_id]
        bot.reply_to(message, "❌ عملیات لغو شد.", reply_markup=reply_main_panel(user_id))
        return

    # بررسی وضعیت‌ها (تبدیل، ثبت آگهی و...)
    if user_id in user_states and isinstance(user_states[user_id], dict):
        state = user_states[user_id].get("state")
        
        if state == "ad_coin":
            user_states[user_id]["coin"] = text.upper()
            user_states[user_id]["state"] = "ad_amount"
            bot.reply_to(message, "مقدار مورد نظر را وارد کنید:", reply_markup=reply_cancel_panel())
        elif state == "ad_amount":
            user_states[user_id]["amount"] = text
            user_states[user_id]["state"] = "ad_price"
            bot.reply_to(message, "قیمت پیشنهادی (تومان)؟", reply_markup=reply_cancel_panel())
        elif state == "ad_price":
            user_states[user_id]["price"] = text
            user_states[user_id]["state"] = "ad_desc"
            bot.reply_to(message, "یک توضیح کوتاه بنویسید:", reply_markup=reply_cancel_panel())
        elif state == "ad_desc":
            ad_data = user_states[user_id]
            ad_data.update({"desc": text, "user_id": user_id_str, "username": message.from_user.username or "ندارد", "status": "pending", "date": datetime.now()})
            result = ads_col.insert_one(ad_data)
            ad_id = str(result.inserted_id)
            type_fa = "خرید" if ad_data['type'] == "buy" else "فروش"
            admin_msg = f"📝 <b>آگهی جدید (در انتظار تایید)</b>\n\nنوع: {type_fa}\nارز: {ad_data['coin']}\nمقدار: {ad_data['amount']}\nقیمت: {ad_data['price']}\nتوضیحات: {ad_data['desc']}\nیوزرنیم: @{ad_data['username']}"
            markup = types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("✅ تایید", callback_data=f"approve_ad_{ad_id}"), types.InlineKeyboardButton("❌ رد", callback_data=f"reject_ad_{ad_id}"))
            bot.send_message(ADMIN_USER_ID, admin_msg, reply_markup=markup)
            bot.reply_to(message, "✅ آگهی ثبت و در انتظار تایید است.", reply_markup=reply_market_panel())
            del user_states[user_id]
            
        elif state == "convert":
            coin_id = user_states[user_id]["coin_id"]
            try:
                amount = float(text)
                usd_rate = get_toman_price()
                if coin_id == "usd":
                    total_toman = amount * usd_rate
                    bot.reply_to(message, f"✅ <b>نتیجه تبدیل:</b>\n\n💵 مقدار: <b>{amount:,.2f}</b> دلار\n💶 نرخ دلار: <b>{usd_rate:,.0f} تومان</b>\n➖➖➖➖➖➖➖➖\n💰 معادل تومانی: <b>{total_toman:,.0f} تومان</b>", parse_mode="HTML", reply_markup=reply_main_panel(user_id))
                    del user_states[user_id]
                    return
                coin_info = COINS[coin_id]
                prices = get_crypto_prices()
                if coin_id in prices:
                    coin_usd = float(prices[coin_id]['price_usd'])
                    total_toman = amount * coin_usd * usd_rate
                    bot.reply_to(message, f"✅ <b>نتیجه تبدیل:</b>\n\n💎 مقدار: <b>{amount:,.4f}</b> {coin_info['fa']}\n💵 قیمت دلاری: <b>${coin_usd:,.4f}</b>\n💶 نرخ دلار: <b>{usd_rate:,.0f} تومان</b>\n➖➖➖➖➖➖➖➖\n💰 معادل تومانی: <b>{total_toman:,.0f} تومان</b>", parse_mode="HTML", reply_markup=reply_main_panel(user_id))
                else: bot.reply_to(message, "⚠️ قیمت در دسترس نیست.", reply_markup=reply_main_panel(user_id))
            except ValueError: bot.reply_to(message, "❌ لطفاً فقط عدد وارد کنید.", reply_markup=reply_main_panel(user_id))
            del user_states[user_id]
        return

    # دکمه‌های منوی اصلی (Reply Keyboard)
    if text == "💰 قیمت لحظه‌ای":
        bot.reply_to(message, build_price_message(), parse_mode="HTML", reply_markup=reply_main_panel(user_id), disable_web_page_preview=True)
    elif text == "🔄 به‌روزرسانی":
        last_fetch_time = 0 
        last_toman_time = 0
        bot.reply_to(message, build_price_message(), parse_mode="HTML", reply_markup=reply_main_panel(user_id), disable_web_page_preview=True)
    elif text == "🔥💱 تبدیل لحظه‌ای به تومان 💱🔥":
        bot.reply_to(message, "💱 <b>مبدل لحظه‌ای</b>\n\nارز مورد نظر را انتخاب کنید:", parse_mode="HTML", reply_markup=inline_convert_panel())
    elif text == "👤 حساب کاربری من":
        user = users_col.find_one({"user_id": user_id_str})
        invites = user.get("invites", 0) if user else 0
        ads_count = ads_col.count_documents({"user_id": user_id_str})
        profile_text = f"👤 <b>پروفایل کاربری شما</b>\n\n🆔 آیدی: <code>{user_id}</code>\n📛 نام: {message.from_user.first_name}\n🤝 دعوت‌ها: <b>{invites}</b> نفر\n📝 آگهی‌ها: <b>{ads_count}</b> عدد"
        bot.reply_to(message, profile_text, parse_mode="HTML", reply_markup=reply_main_panel(user_id))
    elif text == "🛒 بازار آگهی‌ها":
        bot.reply_to(message, "🛒 <b>بازار آگهی‌های تستون</b>\n\nاز طریق دکمه‌های زیر آگهی‌های خود را ثبت یا مشاهده کنید.", reply_markup=reply_market_panel())
    elif text == "📝 ثبت آگهی جدید":
        user_states[user_id] = {"state": "ad_type"}
        markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
        markup.add("🟢 خرید (Buy)", "🔴 فروش (Sell)", "🔙 انصراف و بازگشت")
        bot.reply_to(message, "📝 <b>ثبت آگهی جدید</b>\n\nآیا قصد خرید دارید یا فروش؟", reply_markup=markup)
    elif text in ["🟢 خرید (Buy)", "🔴 فروش (Sell)"]:
        ad_type = "buy" if text == "🟢 خرید (Buy)" else "sell"
        user_states[user_id] = {"state": "ad_coin", "type": ad_type}
        bot.reply_to(message, "سکه یا ارز مورد نظر خود را بنویسید (مثلاً: USDT، BTC، TON):", reply_markup=reply_cancel_panel())
    elif text == "📋 مشاهده تمام آگهی‌ها" or text == "📂 آگهی‌های من":
        query = {"status": "approved"}
        if text == "📂 آگهی‌های من": query = {"user_id": user_id_str}
        ads = list(ads_col.find(query).sort("_id", -1).limit(10))
        if not ads:
            bot.reply_to(message, "📭 در حال حاضر هیچ آگهی فعالی وجود ندارد.", reply_markup=reply_market_panel())
        else:
            bot.reply_to(message, "📋 <b>لیست آگهی‌ها:</b>", reply_markup=reply_market_panel())
            for ad in ads:
                type_fa = "🟢 خرید" if ad['type'] == "buy" else "🔴 فروش"
                ad_text = f"{type_fa} | <b>{ad['coin']}</b>\n💰 مقدار: {ad['amount']} | قیمت: {ad['price']}\n📝 توضیحات: {ad['desc']}\n👤 ثبت‌کننده: @{ad.get('username', 'ندارد')}"
                markup = None
                if ad['user_id'] == user_id_str or str(user_id) == str(ADMIN_USER_ID):
                    markup = types.InlineKeyboardMarkup().add(types.InlineKeyboardButton(f"🗑 برداشتن آگهی {ad['coin']}", callback_data=f"del_ad_{ad['_id']}"))
                bot.send_message(message.chat.id, ad_text, parse_mode="HTML", reply_markup=markup)
    elif text == "🎁 جایزه":
        user = users_col.find_one({"user_id": user_id_str})
        invites = user.get("invites", 0) if user else 0
        try: bot_info_username = bot.get_me().username
        except: bot_info_username = ""
        ref_link = f"https://t.me/{bot_info_username}?start={user_id}"
        to_next = 5 - (invites % 5) if invites % 5 != 0 else 5
        ref_text = f"🎁 <b>دعوت از دوستان</b>\n\n👥 دعوت موفق: <b>{invites}</b>\n🎯 تا جایزه بعدی: <b>{to_next}</b> نفر\n\nبا دعوت ۵ نفر، توکن تبلیغ رایگان بگیرید!\n\n🔗 <code>{ref_link}</code>"
        bot.reply_to(message, ref_text, parse_mode="HTML", reply_markup=reply_main_panel(user_id))
    elif text == "📊 Market Index":
        try:
            res = requests.get("https://api.alternative.me/fng/", timeout=5).json()
            val = res['data'][0]['value']; classification = res['data'][0]['value_classification']
            fa_class = {"Extreme Fear":"ترس شدید","Fear":"ترس","Neutral":"خنثی","Greed":"طمع","Extreme Greed":"طمع شدید"}.get(classification, classification)
            bot.reply_to(message, f"📊 <b>Market Index</b>\n\nمقدار: <b>{val}</b> از ۱۰۰\nوضعیت: <b>{fa_class}</b>", parse_mode="HTML", reply_markup=reply_main_panel(user_id))
        except: bot.reply_to(message, "❌ خطا در دریافت شاخص بازار", reply_markup=reply_main_panel(user_id))
    elif text == "📜 قوانین":
        rules = (
            "📜 <b>قوانین ربات تستون</b>\n\n"
            "1- ربات هر 1 دقیقه آپدیت می‌شود 🔁\n\n"
            "2- مدیریت هیچ مسئولیتی در قبال ترید شما ندارد 🔴\n\n"
            "3- در بازار آگهی‌ها، مسئولیت معامله با خود شماست. کلاهبرداری = مسدودی 🚫\n\n"
            "4- تیم تستون بات هیچگونه مسئولیتی در قبال معاملات ارزی شما به واسطه آگهی‌های فروش ندارد ⚠️\n\n"
            "5- بعد از خرید یا فروش، آگهی خود را بردارید 🗑\n\n"
            "6- آگهی شما نیاز به تأیید مدیریت دارد ✅"
        )
        bot.reply_to(message, rules, parse_mode="HTML", reply_markup=reply_main_panel(user_id))
    elif text == "📖 راهنما":
        guide_text = (
            "📖 <b>راهنمای جامع ربات تستون</b>\n\n"
            "🔹 <b>قیمت لحظه‌ای:</b> مشاهده قیمت ۱۱ ارز دیجیتال برتر، نرخ لحظه‌ای دلار.\n\n"
            "🔹 <b>تبدیل:</b> محاسبه دقیق ارزش هر ارز دیجیتال یا دلار به تومان.\n\n"
            "🔹 <b>بازار آگهی‌ها:</b> ثبت آگهی خرید یا فروش. پس از معامله، آگهی خود را بردارید.\n\n"
            "🔹 <b>جایزه:</b> با دعوت از دوستان، پس از هر ۵ نفر، توکن تبلیغات رایگان بگیرید.\n\n"
            "🔹 <b>شاخص بازار:</b> مشاهده وضعیت کلی احساسات بازار."
        )
        bot.reply_to(message, guide_text, parse_mode="HTML", reply_markup=reply_main_panel(user_id))
    elif text == "📞 پشتیبانی":
        bot.reply_to(message, f"📞 <b>ارتباط با پشتیبانی</b>\n\nبرای ارتباط با پشتیبانی لطفاً با آیدی زیر ارتباط برقرار کنید .\n\n👤 @{ADMIN_USERNAME}", parse_mode="HTML", reply_markup=reply_main_panel(user_id))
    elif text == "📢 تبلیغات":
        bot.reply_to(message, f"📢 <b>تبلیغات</b>\n\nبرای ثبت تبلیغ در ربات به صورت جوین اجباری با آیدی زیر در پی وی ارتباط برقرار کنید.\n\n👤 @{ADMIN_USERNAME}", parse_mode="HTML", reply_markup=reply_main_panel(user_id))
    
    # دکمه‌های ادمین
    elif text == "📊 آمار کاربران" and str(user_id) == str(ADMIN_USER_ID):
        total_users = len(list(users_col.find({})))
        total_invites = sum(u.get("invites", 0) for u in users_col.find({}))
        total_tokens = len(list(db['tokens'].find({})))
        stats_text = f"📊 <b>آمار کاربران ربات</b>\n\n👥 کل کاربران: <b>{total_users}</b> نفر\n🤝 کل دعوت‌ها: <b>{total_invites}</b> نفر\n🎁 توکن‌های صادر شده: <b>{total_tokens}</b> عدد"
        bot.reply_to(message, stats_text, parse_mode="HTML", reply_markup=reply_main_panel(user_id))
    elif text == "📣 ارسال پیام همگانی" and str(user_id) == str(ADMIN_USER_ID):
        user_states[user_id] = 'waiting_for_broadcast'
        bot.reply_to(message, "📣 <b>ارسال پیام همگانی</b>\n\nلطفاً پیام خود را ارسال کنید.\n\n⚠️ برای انصراف دستور /cancel را بزنید.", parse_mode="HTML", reply_markup=reply_cancel_panel())
    elif user_id in user_states and user_states[user_id] == 'waiting_for_broadcast' and str(user_id) == str(ADMIN_USER_ID):
        bot.reply_to(message, "⏳ در حال ارسال پیام... لطفاً صبر کنید.")
        success = 0; failed = 0
        for u in list(users_col.find({})):
            try:
                target_id = int(u['user_id']) 
                bot.copy_message(chat_id=target_id, from_chat_id=message.chat.id, message_id=message.message_id)
                success += 1
                time.sleep(0.08)
            except Exception: failed += 1
        bot.reply_to(message, f"✅ <b>پایان ارسال!</b>\n\n📬 موفق: {success}\n🚫 ناموفق: {failed}", parse_mode="HTML", reply_markup=reply_main_panel(user_id))
        del user_states[user_id]
    elif text == "🔙 برگشت به منو":
        bot.reply_to(message, "📋 منوی اصلی:", reply_markup=reply_main_panel(user_id))
        
    elif not is_user_member(user_id): 
        send_join_warning(message.chat.id)

if __name__ == '__main__':
    keep_alive()
    threading.Thread(target=auto_post_prices, daemon=True).start()
    print("✅ ربات با موفقیت روشن شد...")
    bot.infinity_polling()
