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

# خواندن لینک دیتابیس از تنظیمات Render
MONGO_URI = os.environ.get("MONGO_URI") 

CHANNEL_USERNAME = "@testhon_arz" 
AUTO_POST_CHANNEL = "@testhon_arz" 

ADMIN_USER_ID = 8204160976
ADMIN_USERNAME = "Spider_ff1"
WELCOME_IMAGE_URL = "https://i.ibb.co/your-image-link.jpg" 

BOT_USERNAME = "" 

# 👇 لیست دقیقاً ۱۰ ارز (توجه ویژه به ترون و تون کوین)
COINS = {
    "90": {"sym": "BTC", "fa": "بیت کوین"},
    "80": {"sym": "ETH", "fa": "اتریوم"},
    "2710": {"sym": "BNB", "fa": "بایننس"},
    "48543": {"sym": "SOL", "fa": "سولانا"},
    "58": {"sym": "XRP", "fa": "ریپل"},
    "2": {"sym": "DOGE", "fa": "دوج کوین"},
    "257": {"sym": "ADA", "fa": "کاردانو"},
    "44097": {"sym": "LINK", "fa": "چین لینک"},
    "2713": {"sym": "TRX", "fa": "ترون"},
    "43770": {"sym": "TON", "fa": "تون کوین"}
}

# اتصال به دیتابیس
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
cached_gold_price = None
last_gold_time = 0
user_states = {} 

# ----------------- توابع دریافت قیمت -----------------
def get_crypto_prices():
    global cached_data, last_fetch_time
    current_time = time.time()
    if cached_data and (current_time - last_fetch_time < CACHE_DURATION): return cached_data
    ids = ",".join(COINS.keys())
    url = f"https://api.coinlore.net/api/ticker/?id={ids}"
    try:
        response = requests.get(url, timeout=10)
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
    if cached_toman_rate > 0 and (current_time - last_toman_time < 60): return cached_toman_rate
    try:
        res = requests.get("https://api.wallex.ir/v1/otc/markets", timeout=5).json()
        rate = float(res['result']['USDTTMN']['stats']['lastPrice'])
        if rate > 1000:
            cached_toman_rate = rate; last_toman_time = current_time; return rate
    except: pass
    try:
        res = requests.get("https://apiv2.nobitex.ir/v3/orderbook/USDTIRT", timeout=5).json()
        rate = float(res['lastTradePrice']) / 10
        cached_toman_rate = rate; last_toman_time = current_time; return rate
    except: return 60000

def get_gold_price():
    global cached_gold_price, last_gold_time
    current_time = time.time()
    if cached_gold_price and (current_time - last_gold_time < 300): return cached_gold_price
    try:
        # دریافت قیمت طلای 18 عیار از TGJU
        res = requests.get("https://api.tgju.org/v1/market/indicator/summary-table-data/geram18", timeout=5).json()
        price = float(res['data'][0]['value'].replace(',', ''))
        cached_gold_price = price
        last_gold_time = current_time
        return price
    except:
        return None

def build_price_message():
    global last_fetch_time, BOT_USERNAME
    data = get_crypto_prices()
    usd_rate = get_toman_price()
    gold_rate = get_gold_price()

    if not data: return "⚠️ متأسفانه در حال حاضر امکان دریافت قیمت‌ها وجود ندارد."
    
    message = "📊 <b>قیمت لحظه‌ای ۱۰ ارز دیجیتال برتر (دلار)</b>\n\n"
    
    # دقیقاً هر 10 ارز چک میشن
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
        else:
            # اگر API ارز رو برنگردوند، باز هم توی لیست نوشته میشه تا تعداد کم نشه
            message += f"<b>{info['sym']}</b> | در حال دریافت...\n\n"

    # اضافه کردن دلار و طلا به انتهای پیام
    message += "➖➖➖➖➖➖➖➖\n"
    message += f"💵 <b>دلار آمریکا</b> | {usd_rate:,.0f} تومان\n"
    if gold_rate:
        message += f"🥇 <b>طلای ۱۸ عیار (گرم)</b> | {gold_rate:,.0f} تومان\n"
    else:
        message += f"🥇 <b>طلای ۱۸ عیار (گرم)</b> | نامشخص\n"
    message += "➖➖➖➖➖➖➖➖\n\n"

    time_str = datetime.fromtimestamp(last_fetch_time).strftime('%H:%M:%S') if last_fetch_time > 0 else "نامشخص"
    message += f"🕒 <i>آخرین بروزرسانی: {time_str}</i>\n🌐 <i>منبع: CoinLore, Wallex, TGJU</i>"
    if BOT_USERNAME: message += f"\n\n👉 <a href='https://t.me/{BOT_USERNAME}'><b>ورود به ربات</b></a>"
    return message

def build_hot_coin_message():
    data = get_crypto_prices()
    if not data: return "⚠️ دیتایی نیست."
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

# ----------------- متن‌ها و پنل‌ها -----------------
def main_panel(user_id):
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("💰 قیمت لحظه‌ای", callback_data="crypto_prices"),
        types.InlineKeyboardButton("🔄 به‌روزرسانی", callback_data="refresh_crypto")
    )
    markup.row(types.InlineKeyboardButton("🔥💱 تبدیل لحظه‌ای به تومان 💱🔥", callback_data="convert_menu"))
    markup.add(
        types.InlineKeyboardButton("👤 حساب کاربری من", callback_data="my_profile"),
        types.InlineKeyboardButton("🛒 بازار آگهی‌ها", callback_data="market_menu"),
        types.InlineKeyboardButton("🎁 جایزه", callback_data="referral_menu"),
        types.InlineKeyboardButton("📊 Market Index", callback_data="market_index"),
        types.InlineKeyboardButton("📜 قوانین", callback_data="rules"),
        types.InlineKeyboardButton("📖 راهنما", callback_data="guide"), # دکمه راهنما اضافه شد
        types.InlineKeyboardButton("📞 پشتیبانی", callback_data="support"),
        types.InlineKeyboardButton("📢 تبلیغات", callback_data="advertise")
    )
    if str(user_id) == str(ADMIN_USER_ID):
        markup.add(types.InlineKeyboardButton("📣 ارسال پیام همگانی", callback_data="admin_broadcast"))
        markup.add(types.InlineKeyboardButton("📊 آمار کاربران", callback_data="admin_stats"))
    return markup

def back_menu(callback_data="back_to_main"):
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("🔙 برگشت", callback_data=callback_data))
    return markup

# 👇 دکمه‌های تبدیل (اضافه شدن دلار)
def convert_coin_panel():
    markup = types.InlineKeyboardMarkup(row_width=2)
    for coin_id, info in COINS.items():
        markup.add(types.InlineKeyboardButton(f"{info['fa']} ({info['sym']})", callback_data=f"conv_{coin_id}"))
    # اضافه کردن دلار به دکمه‌های تبدیل
    markup.add(types.InlineKeyboardButton("دلار آمریکا (USD)", callback_data="conv_usd"))
    markup.add(types.InlineKeyboardButton("🔙 برگشت", callback_data="back_to_main"))
    return markup

def market_panel():
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(
        types.InlineKeyboardButton("📝 ثبت آگهی جدید", callback_data="create_ad"),
        types.InlineKeyboardButton("📋 مشاهده تمام آگهی‌ها", callback_data="view_ads"),
        types.InlineKeyboardButton("📂 آگهی‌های من", callback_data="my_ads"),
        types.InlineKeyboardButton("🔙 برگشت به منو", callback_data="back_to_main")
    )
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

# ----------------- هندلرهای اصلی -----------------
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
                    
                    new_invite_count = ref_user.get("invites", 0) + 1
                    if new_invite_count % 5 == 0:
                        token_link = f"TOKEN-{''.join(random.choices(string.ascii_uppercase + string.digits, k=6))}"
                        db['tokens'].insert_one({"owner": referrer_id, "token": token_link, "used": False})
                        try:
                            bot.send_message(int(referrer_id), f"🎉 <b>تبریک!</b>\n\nشما ۵ نفر را دعوت کردید.\n🎁 توکن تبلیغات رایگان شما:\n<code>{token_link}</code>\n\nبرای استفاده به پشتیبانی <b>@{ADMIN_USERNAME}</b> پیام دهید.", parse_mode="HTML")
                        except: pass
        users_col.insert_one(new_user)

    if not is_user_member(user_id):
        send_join_warning(message.chat.id)
        return
        
    welcome_caption = f"سلام {message.from_user.first_name} عزیز! 👋\n\nبه دنیای <b>تستون</b> خوش آمدی! 🚀\nدستیار هوشمند و لحظه‌ای بازار کریپتو در خدمت شماست.\n\nاز منوی زیر برای ناوبری استفاده کن:"
    try: bot.send_photo(chat_id=message.chat.id, photo=WELCOME_IMAGE_URL, caption=welcome_caption, parse_mode="HTML", reply_markup=main_panel(user_id))
    except: bot.send_message(message.chat.id, welcome_caption, parse_mode="HTML", reply_markup=main_panel(user_id))

@bot.callback_query_handler(func=lambda call: True)
def callback(call):
    global last_fetch_time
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
        # ----------------- بخش مدیریت -----------------
        if call.data == "admin_stats":
            if str(user_id) == str(ADMIN_USER_ID):
                total_users = len(list(users_col.find({})))
                total_invites = sum(u.get("invites", 0) for u in users_col.find({}))
                total_tokens = len(list(db['tokens'].find({})))
                stats_text = (
                    "📊 <b>آمار کاربران ربات</b>\n\n"
                    f"👥 تعداد کل کاربران: <b>{total_users}</b> نفر\n"
                    f"🤝 تعداد کل دعوت‌های موفق: <b>{total_invites}</b> نفر\n"
                    f"🎁 تعداد توکن‌های صادر شده: <b>{total_tokens}</b> عدد\n\n"
                    "<i>* این آمار بر اساس دیتابیس فعلی ربات به‌روزرسانی می‌شود.</i>"
                )
                bot.edit_message_text(stats_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=back_menu())
            else:
                bot.answer_callback_query(call.id, "❌ شما دسترسی به این بخش ندارید.", show_alert=True)
            return

        if call.data == "admin_broadcast":
            if str(user_id) == str(ADMIN_USER_ID):
                user_states[user_id] = 'waiting_for_broadcast'
                bot.edit_message_text(
                    "📣 <b>ارسال پیام همگانی</b>\n\nلطفاً پیام مورد نظر خود را ارسال کنید.\n\n⚠️ برای انصراف دستور /cancel را بزنید.",
                    chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML",
                    reply_markup=types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("🔙 انصراف", callback_data="back_to_main"))
                )
            else: bot.answer_callback_query(call.id, "❌ دسترسی ندارید.", show_alert=True)
            return

        # ----------------- بخش حساب کاربری -----------------
        if call.data == "my_profile":
            user = users_col.find_one({"user_id": user_id_str})
            invites = user.get("invites", 0) if user else 0
            ads_count = ads_col.count_documents({"user_id": user_id_str})
            profile_text = f"👤 <b>پروفایل کاربری شما</b>\n\n🆔 آیدی: <code>{user_id}</code>\n📛 نام: {call.from_user.first_name}\n🤝 دعوت‌ها: <b>{invites}</b> نفر\n📝 آگهی‌ها: <b>{ads_count}</b> عدد"
            bot.edit_message_text(profile_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=back_menu())

        # ----------------- بخش راهنما (متن رسمی) -----------------
        elif call.data == "guide":
            guide_text = (
                "📖 <b>راهنمای جامع ربات تستون</b>\n\n"
                "به ربات تستون خوش آمدید. شما می‌توانید از طریق دکمه‌های زیر به تمامی امکانات دسترسی داشته باشید:\n\n"
                "🔹 <b>قیمت لحظه‌ای:</b> مشاهده قیمت ۱۰ ارز دیجیتال برتر، نرخ لحظه‌ای دلار و طلای ۱۸ عیار به همراه درصد تغییرات و مارکت‌کپ.\n\n"
                "🔹 <b>تبدیل:</b> محاسبه دقیق و لحظه‌ای ارزش هر ارز دیجیتال یا دلار به تومان (با نرخ لحظه‌ای صرافی).\n\n"
                "🔹 <b>بازار آگهی‌ها:</b> ثبت آگهی خرید یا فروش برای ارزهای دیجیتال. آگهی شما پس از تایید مدیریت در لیست قرار می‌گیرد. پس از معامله، از طریق بخش «آگهی‌های من» می‌توانید آگهی خود را بردارید.\n\n"
                "🔹 <b>جایزه:</b> با دعوت از دوستان خود، پس از هر ۵ نفر، یک توکن تبلیغات رایگان دریافت کنید.\n\n"
                "🔹 <b>شاخص بازار (Market Index):</b> مشاهده وضعیت کلی احساسات بازار (ترس یا طمع).\n\n"
                "برای بازگشت به منوی اصلی از دکمه «🔙 برگشت» استفاده کنید."
            )
            bot.edit_message_text(guide_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=back_menu())

        # ----------------- بخش بازار آگهی -----------------
        elif call.data == "market_menu":
            bot.edit_message_text("🛒 <b>بازار آگهی‌های تستون</b>\n\nاز طریق دکمه‌های زیر آگهی‌های خود را ثبت یا مشاهده کنید.", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=market_panel())
            
        elif call.data == "view_ads" or call.data == "my_ads":
            query = {"status": "approved"}
            if call.data == "my_ads": query = {"user_id": user_id_str}
                
            ads = list(ads_col.find(query).sort("_id", -1).limit(10))
            if not ads:
                bot.edit_message_text("📭 در حال حاضر هیچ آگهی فعالی وجود ندارد.", chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=market_panel())
                return
            
            text = "📋 <b>لیست آگهی‌ها:</b>\n\n"
            markup = types.InlineKeyboardMarkup(row_width=1)
            
            for ad in ads:
                type_fa = "🟢 خرید" if ad['type'] == "buy" else "🔴 فروش"
                text += f"{type_fa} | <b>{ad['coin']}</b>\n💰 مقدار: {ad['amount']} | قیمت: {ad['price']}\n📝 توضیحات: {ad['desc']}\n👤 ثبت‌کننده: @{ad.get('username', 'ندارد')}\n➖➖➖➖➖➖➖➖\n"
                if ad['user_id'] == user_id_str or str(user_id) == str(ADMIN_USER_ID):
                    markup.add(types.InlineKeyboardButton(f"🗑 برداشتن آگهی {ad['coin']}", callback_data=f"del_ad_{ad['_id']}"))
            
            markup.add(types.InlineKeyboardButton("🔙 برگشت", callback_data="market_menu"))
            bot.edit_message_text(text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=markup)

        elif call.data.startswith("del_ad_"):
            ad_id = call.data.split("_")[2]
            ad = ads_col.find_one({"_id": ObjectId(ad_id)})
            if ad:
                if ad['user_id'] == user_id_str or str(user_id) == str(ADMIN_USER_ID):
                    ads_col.delete_one({"_id": ObjectId(ad_id)})
                    bot.answer_callback_query(call.id, "✅ آگهی برداشته شد.", show_alert=True)
                    call.data = "view_ads"; callback(call)
                else: bot.answer_callback_query(call.id, "❌ دسترسی ندارید.", show_alert=True)

        elif call.data == "create_ad":
            user_states[user_id] = {"state": "ad_type"}
            markup = types.InlineKeyboardMarkup()
            markup.add(types.InlineKeyboardButton("🟢 خرید", callback_data="ad_buy"), types.InlineKeyboardButton("🔴 فروش", callback_data="ad_sell"))
            bot.edit_message_text("📝 <b>ثبت آگهی جدید</b>\n\nآیا قصد خرید دارید یا فروش؟", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=markup)
            
        elif call.data in ["ad_buy", "ad_sell"]:
            ad_type = "buy" if call.data == "ad_buy" else "sell"
            user_states[user_id] = {"state": "ad_coin", "type": ad_type}
            bot.edit_message_text("سکه یا ارز مورد نظر خود را بنویسید (مثلاً: USDT، BTC، TON):", chat_id=call.message.chat.id, message_id=call.message.message_id, reply_markup=back_menu("market_menu"))
            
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

        # ----------------- بخش‌های قبلی -----------------
        elif call.data == "crypto_prices" or call.data == "refresh_crypto":
            if call.data == "refresh_crypto": last_fetch_time = 0 
            try: bot.edit_message_text(build_price_message(), chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=main_panel(user_id), disable_web_page_preview=True)
            except Exception as e:
                if "message is not modified" not in str(e): pass
            
        elif call.data == "rules":
            rules = (
                "📜 <b>قوانین ربات تستون</b>\n\n"
                "1- ربات هر 1 دقیقه آپدیت می‌شود 🔁\n\n"
                "2- مدیریت هیچ مسئولیتی در قبال ترید شما ندارد 🔴\n\n"
                "3- در بازار آگهی‌ها، مسئولیت معامله با خود شماست. کلاهبرداری = مسدودی 🚫\n\n"
                "4- تیم تستون بات هیچگونه مسئولیتی در قبال معاملات ارزی شما به واسطه آگهی‌های فروش ندارد، پیشنهاد می‌شود معامله را بعد از دیدن آگهی به واسطه یک فرد معتبر و واسطه معتبر انجام دهید ⚠️\n\n"
                "5- بعد از خرید یا فروش، آگهی خرید یا آگهی فروش خود را بردارید 🗑\n\n"
                "6- آگهی شما نیاز به تأیید مدیریت دارد و بعد از تایید در لیست آگهی‌ها قرار می‌گیرد ✅"
            )
            bot.edit_message_text(rules, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=back_menu())

        elif call.data == "referral_menu":
            user = users_col.find_one({"user_id": user_id_str})
            invites = user.get("invites", 0) if user else 0
            try: bot_info_username = bot.get_me().username
            except: bot_info_username = ""
            ref_link = f"https://t.me/{bot_info_username}?start={user_id}"
            to_next = 5 - (invites % 5) if invites % 5 != 0 else 5
            ref_text = f"🎁 <b>دعوت از دوستان</b>\n\n👥 دعوت موفق: <b>{invites}</b>\n🎯 تا جایزه بعدی: <b>{to_next}</b> نفر\n\nبا دعوت ۵ نفر، توکن تبلیغ رایگان بگیرید!\n\n🔗 <code>{ref_link}</code>"
            bot.edit_message_text(ref_text, chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=back_menu())

        elif call.data == "market_index":
            try:
                res = requests.get("https://api.alternative.me/fng/", timeout=5).json()
                val = res['data'][0]['value']; classification = res['data'][0]['value_classification']
                fa_class = {"Extreme Fear":"ترس شدید","Fear":"ترس","Neutral":"خنثی","Greed":"طمع","Extreme Greed":"طمع شدید"}.get(classification, classification)
                bot.edit_message_text(f"📊 <b>Market Index</b>\n\nمقدار: <b>{val}</b> از ۱۰۰\nوضعیت: <b>{fa_class}</b>", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=back_menu())
            except: bot.answer_callback_query(call.id, "❌ خطا در دریافت شاخص بازار", show_alert=True)

        elif call.data == "support":
            bot.edit_message_text("📞 <b>ارتباط با پشتیبانی</b>\n\nبرای ارتباط با پشتیبانی لطفاً با آیدی زیر ارتباط برقرار کنید .\n\n" f"👤 @{ADMIN_USERNAME}", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=back_menu())

        elif call.data == "advertise":
            bot.edit_message_text("📢 <b>تبلیغات</b>\n\nبرای ثبت تبلیغ در ربات به صورت جوین اجباری با آیدی زیر در پی وی ارتباط برقرار کنید.\n\n" f"👤 @{ADMIN_USERNAME}", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=back_menu())

        elif call.data == "convert_menu":
            bot.edit_message_text("💱 <b>مبدل لحظه‌ای</b>\n\nارز مورد نظر را انتخاب کنید:", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=convert_coin_panel())
            
        # 👇 هندلر تبدیل دلار
        elif call.data == "conv_usd":
            user_states[user_id] = {"state": "convert", "coin_id": "usd"}
            bot.edit_message_text("💱 <b>تبدیل دلار آمریکا</b>\n\nمقدار دلار را بنویسید (مثلاً: 100):", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=back_menu())

        elif call.data.startswith("conv_"):
            coin_id = call.data.split("_")[1]
            coin_info = COINS.get(coin_id)
            if not coin_info: return
            user_states[user_id] = {"state": "convert", "coin_id": coin_id}
            bot.edit_message_text(f"💱 <b>تبدیل {coin_info['fa']}</b>\n\nمقدار را بنویسید (مثلاً: 8):", chat_id=call.message.chat.id, message_id=call.message.message_id, parse_mode="HTML", reply_markup=back_menu())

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
    user_id_str = str(user_id)

    if message.text == "/cancel" and str(user_id) == str(ADMIN_USER_ID):
        if user_id in user_states: del user_states[user_id]
        bot.reply_to(message, "❌ عملیات لغو شد.", reply_markup=main_panel(user_id))
        return

    if user_id in user_states and user_states[user_id] == 'waiting_for_broadcast':
        if str(user_id) == str(ADMIN_USER_ID):
            bot.reply_to(message, "⏳ در حال ارسال پیام...")
            success = 0; failed = 0
            for u in list(users_col.find({})):
                try:
                    bot.copy_message(chat_id=u['user_id'], from_chat_id=message.chat.id, message_id=message.message_id)
                    success += 1; time.sleep(0.05) 
                except: failed += 1
            bot.reply_to(message, f"✅ <b>پایان ارسال!</b>\n📬 موفق: {success}\n🚫 ناموفق: {failed}", parse_mode="HTML", reply_markup=main_panel(user_id))
            del user_states[user_id]
        return

    if user_id in user_states and isinstance(user_states[user_id], dict):
        state = user_states[user_id].get("state")
        
        if state == "ad_coin":
            user_states[user_id]["coin"] = message.text.upper()
            user_states[user_id]["state"] = "ad_amount"
            bot.reply_to(message, "مقدار مورد نظر را وارد کنید:", reply_markup=back_menu("market_menu"))
        elif state == "ad_amount":
            user_states[user_id]["amount"] = message.text
            user_states[user_id]["state"] = "ad_price"
            bot.reply_to(message, "قیمت پیشنهادی (تومان)؟", reply_markup=back_menu("market_menu"))
        elif state == "ad_price":
            user_states[user_id]["price"] = message.text
            user_states[user_id]["state"] = "ad_desc"
            bot.reply_to(message, "یک توضیح کوتاه بنویسید:", reply_markup=back_menu("market_menu"))
        elif state == "ad_desc":
            ad_data = user_states[user_id]
            ad_data.update({"desc": message.text, "user_id": user_id_str, "username": message.from_user.username or "ندارد", "status": "pending", "date": datetime.now()})
            result = ads_col.insert_one(ad_data)
            ad_id = str(result.inserted_id)
            type_fa = "خرید" if ad_data['type'] == "buy" else "فروش"
            admin_msg = f"📝 <b>آگهی جدید (در انتظار تایید)</b>\n\nنوع: {type_fa}\nارز: {ad_data['coin']}\nمقدار: {ad_data['amount']}\nقیمت: {ad_data['price']}\nتوضیحات: {ad_data['desc']}\nیوزرنیم: @{ad_data['username']}"
            markup = types.InlineKeyboardMarkup().add(types.InlineKeyboardButton("✅ تایید", callback_data=f"approve_ad_{ad_id}"), types.InlineKeyboardButton("❌ رد", callback_data=f"reject_ad_{ad_id}"))
            bot.send_message(ADMIN_USER_ID, admin_msg, reply_markup=markup)
            bot.reply_to(message, "✅ آگهی ثبت و در انتظار تایید است.", reply_markup=main_panel(user_id))
            del user_states[user_id]
            
        elif state == "convert":
            coin_id = user_states[user_id]["coin_id"]
            try:
                amount = float(message.text)
                usd_rate = get_toman_price()
                
                # محاسبه تبدیل دلار
                if coin_id == "usd":
                    total_toman = amount * usd_rate
                    bot.reply_to(message, f"✅ <b>نتیجه تبدیل:</b>\n\n💵 مقدار: <b>{amount:,.2f}</b> دلار\n💶 نرخ دلار: <b>{usd_rate:,.0f} تومان</b>\n➖➖➖➖➖➖➖➖\n💰 معادل تومانی: <b>{total_toman:,.0f} تومان</b>", parse_mode="HTML", reply_markup=main_panel(user_id))
                    del user_states[user_id]
                    return

                # محاسبه تبدیل ارزهای دیجیتال
                coin_info = COINS[coin_id]
                prices = get_crypto_prices()
                if coin_id in prices:
                    coin_usd = float(prices[coin_id]['price_usd'])
                    total_toman = amount * coin_usd * usd_rate
                    bot.reply_to(message, f"✅ <b>نتیجه تبدیل:</b>\n\n💎 مقدار: <b>{amount:,.4f}</b> {coin_info['fa']}\n💵 قیمت دلاری: <b>${coin_usd:,.4f}</b>\n💶 نرخ دلار: <b>{usd_rate:,.0f} تومان</b>\n➖➖➖➖➖➖➖➖\n💰 معادل تومانی: <b>{total_toman:,.0f} تومان</b>", parse_mode="HTML", reply_markup=main_panel(user_id))
                else: bot.reply_to(message, "⚠️ قیمت در دسترس نیست.", reply_markup=main_panel(user_id))
            except ValueError: bot.reply_to(message, "❌ لطفاً فقط عدد وارد کنید.", reply_markup=main_panel(user_id))
            del user_states[user_id]
        return

    if not is_user_member(user_id): send_join_warning(message.chat.id)
    else: bot.reply_to(message, "برای استفاده از ربات، از دکمه‌ها استفاده کنید یا /start را بزنید 😊", reply_markup=main_panel(user_id))

if __name__ == '__main__':
    keep_alive()
    threading.Thread(target=auto_post_prices, daemon=True).start()
    print("✅ ربات با موفقیت روشن شد...")
    bot.infinity_polling()
