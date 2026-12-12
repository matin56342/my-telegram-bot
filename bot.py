import telebot
from telebot import types
from keep_alive import keep_alive

import os
import requests
import time
import html
import random
import string
import threading

from datetime import datetime
from pymongo import MongoClient
from bson.objectid import ObjectId


# ==================================================
# CONFIG
# ==================================================

TOKEN = os.environ.get("TELEGRAM_TOKEN")
MONGO_URI = os.environ.get("MONGO_URI")

if not TOKEN:
    raise ValueError("TELEGRAM_TOKEN تنظیم نشده است!")

if not MONGO_URI:
    raise ValueError("MONGO_URI تنظیم نشده است!")

bot = telebot.TeleBot(TOKEN)

CHANNEL_USERNAME = "@testhon_arz"
AUTO_POST_CHANNEL = "@testhon_arz"

ADMIN_USER_ID = 8204160976
ADMIN_USERNAME = "Spider_ff1"

WELCOME_IMAGE_URL = "https://i.ibb.co/your-image-link.jpg"

BOT_USERNAME = ""

CACHE_DURATION = 60

cached_data = None
last_fetch_time = 0

cached_toman_rate = 0
last_toman_time = 0

user_states = {}

session = requests.Session()

session.headers.update({
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json"
})


# ==================================================
# DATABASE
# ==================================================

client = MongoClient(
    MONGO_URI,
    serverSelectionTimeoutMS=30000,
    connectTimeoutMS=30000,
    socketTimeoutMS=30000,
    tlsAllowInvalidCertificates=True
)

client.admin.command("ping")

db = client["testhon_bot"]

users_col = db["users"]
shop_col = db["ads"]

print("✅ اتصال به دیتابیس برقرار شد.")


# ==================================================
# COINS
# ==================================================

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


# ==================================================
# CRYPTO PRICE API - COINLORE
# ==================================================

def get_crypto_prices():

    global cached_data, last_fetch_time

    current_time = time.time()

    if cached_data and current_time - last_fetch_time < CACHE_DURATION:
        return cached_data

    ids = ",".join(COINS.keys())

    url = f"https://api.coinlore.net/api/ticker/?id={ids}"

    try:

        response = session.get(url, timeout=15)

        response.raise_for_status()

        data = response.json()

        result = {
            str(item["id"]): item
            for item in data
        }

        if not result:
            raise ValueError("پاسخ CoinLore خالی است.")

        cached_data = result
        last_fetch_time = current_time

        print("✅ قیمت ارزها از CoinLore دریافت شد.")

        return result

    except Exception as e:

        print(f"❌ CoinLore Error: {e}")

        return cached_data or {}


# ==================================================
# DOLLAR PRICE API - WALLEX + NOBITEX
# ==================================================

def get_toman_price():

    global cached_toman_rate, last_toman_time

    current_time = time.time()

    # استفاده از کش معتبر
    if (
        cached_toman_rate > 0
        and current_time - last_toman_time < CACHE_DURATION
    ):

        return cached_toman_rate

    # ----------------------------------------------
    # SOURCE 1 - WALLEX
    # ----------------------------------------------

    try:

        url = "https://api.wallex.ir/v1/otc/markets"

        response = session.get(
            url,
            timeout=10
        )

        response.raise_for_status()

        data = response.json()

        symbols = data.get("result", {}).get("symbols", {})

        market = symbols.get("USDTTMN")

        if market:

            rate = float(
                market["stats"]["lastPrice"]
            )

            if rate > 1000:

                cached_toman_rate = rate
                last_toman_time = current_time

                print(
                    f"✅ WALLEX DOLLAR: {rate:,.0f} TOMAN"
                )

                return rate

        raise ValueError("قیمت USDTTMN در والکس پیدا نشد.")

    except Exception as e:

        print(f"⚠️ WALLEX ERROR: {e}")

    # ----------------------------------------------
    # SOURCE 2 - NOBITEX
    # ----------------------------------------------

    try:

        url = "https://apiv2.nobitex.ir/v3/orderbook/USDTIRT"

        response = session.get(
            url,
            timeout=10
        )

        response.raise_for_status()

        data = response.json()

        if data.get("status") != "ok":

            raise ValueError("پاسخ نوبیتکس معتبر نیست.")

        rate = float(
            data["lastTradePrice"]
        ) / 10

        if rate > 1000:

            cached_toman_rate = rate
            last_toman_time = current_time

            print(
                f"✅ NOBITEX DOLLAR: {rate:,.0f} TOMAN"
            )

            return rate

        raise ValueError("نرخ دریافتی نوبیتکس نامعتبر است.")

    except Exception as e:

        print(f"⚠️ NOBITEX ERROR: {e}")

    # ----------------------------------------------
    # LAST VALID PRICE
    # ----------------------------------------------

    if cached_toman_rate > 0:

        print("⚠️ استفاده از آخرین قیمت معتبر دلار.")

        return cached_toman_rate

    print("❌ دریافت قیمت دلار از منابع ناموفق بود.")

    return None


# ==================================================
# PRICE MESSAGE
# ==================================================

def build_price_message():

    global BOT_USERNAME

    data = get_crypto_prices()

    usd_rate = get_toman_price()

    message = (
        f"📊 <b>قیمت لحظه‌ای {len(COINS)} ارز دیجیتال برتر</b>\n\n"
    )

    for coin_id, info in COINS.items():

        if coin_id in data:

            item = data[coin_id]

            try:

                price = float(item["price_usd"])

                change = float(
                    item["percent_change_24h"]
                )

                market_cap = float(
                    item["market_cap_usd"]
                )

            except Exception:

                price = 0
                change = 0
                market_cap = 0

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

                price_str = f"${price:,.6f}"

            if market_cap >= 1_000_000_000:

                mcap_str = f"${market_cap / 1_000_000_000:.1f}B"

            elif market_cap >= 1_000_000:

                mcap_str = f"${market_cap / 1_000_000:.1f}M"

            else:

                mcap_str = f"${market_cap:,.0f}"

            message += (
                f"<b>{info['sym']}</b> | {price_str}\n"
                f"   تغییر ۲۴س: {change_icon} {sign}{change:.2f}%\n"
                f"   مارکت‌کپ: {mcap_str}\n\n"
            )

        else:

            message += f"<b>{info['sym']}</b> | اطلاعات موجود نیست\n\n"

    message += "➖➖➖➖➖➖➖➖\n"

    if usd_rate is not None:

        message += (
            f"💵 <b>دلار آمریکا</b> | {usd_rate:,.0f} تومان\n"
        )

    else:

        message += (
            "💵 <b>دلار آمریکا</b> | ⚠️ دریافت قیمت ناموفق\n"
        )

    message += (
        "🥇 <b>طلای ۱۸ عیار (گرم)</b> | \n"
    )

    message += "➖➖➖➖➖➖➖➖\n\n"

    time_str = (
        datetime.fromtimestamp(last_fetch_time).strftime("%H:%M:%S")
        if last_fetch_time > 0
        else "نامشخص"
    )

    message += (
        f"🕒 <i>آخرین بروزرسانی ارزها: {time_str}</i>\n"
        "🌐 <i>منبع: CoinLore, Wallex, Nobitex</i>"
    )

    if BOT_USERNAME:

        message += (
            f"\n\n👉 <a href='https://t.me/{BOT_USERNAME}'>"
            "<b>ورود به ربات</b></a>"
        )

    return message


# ==================================================
# HOT COIN
# ==================================================

def build_hot_coin_message():

    data = get_crypto_prices()

    if not data:

        return "⚠️ دیتایی برای تحلیل وجود ندارد."

    hottest = None

    max_change = -999

    for coin_id, info in COINS.items():

        if coin_id in data:

            try:

                change = float(
                    data[coin_id]["percent_change_24h"]
                )

                if change > max_change:

                    max_change = change

                    hottest = {
                        "fa": info["fa"],
                        "sym": info["sym"],
                        "price": float(data[coin_id]["price_usd"]),
                        "change": change
                    }

            except Exception:

                continue

    if not hottest:

        return "⚠️ ارزی پیدا نشد."

    msg = (
        "🔥 <b>داغ‌ترین ارز بازار</b> 🔥\n\n"
        f"🚀 ارز: <b>{hottest['fa']} ({hottest['sym']})</b>\n"
        f"💵 قیمت: <b>${hottest['price']:,.6f}</b>\n"
        f"📈 رشد: <b>{hottest['change']:.2f}%</b> 🟢\n\n"
    )

    if BOT_USERNAME:

        msg += (
            f"👉 <a href='https://t.me/{BOT_USERNAME}'>"
            "<b>ورود به ربات</b></a>"
        )

    return msg


# ==================================================
# AUTO POST
# ==================================================

def auto_post_prices():

    global BOT_USERNAME

    try:

        if not BOT_USERNAME:

            BOT_USERNAME = bot.get_me().username

    except Exception as e:

        print(f"Bot Username Error: {e}")

    minute_counter = 0

    while True:

        try:

            price_message = build_price_message()

            bot.send_message(
                AUTO_POST_CHANNEL,
                price_message,
                parse_mode="HTML",
                disable_web_page_preview=True
            )

            print("✅ قیمت‌ها در کانال ارسال شدند.")

            minute_counter += 1

            if minute_counter >= 60:

                bot.send_message(
                    AUTO_POST_CHANNEL,
                    build_hot_coin_message(),
                    parse_mode="HTML",
                    disable_web_page_preview=True
                )

                minute_counter = 0

        except Exception as e:

            print(f"❌ Auto Post Error: {e}")

        time.sleep(60)


# ==================================================
# MAIN KEYBOARD
# ==================================================

def reply_main_panel(user_id):

    markup = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=2
    )

    markup.add(
        "💰 قیمت لحظه‌ای",
        "🔄 به‌روزرسانی",
        "👤 حساب کاربری من",
        "🏪 فروشگاه تستون",
        "🎁 جایزه",
        "📊 Market Index",
        "📜 قوانین",
        "📖 راهنما",
        "📞 پشتیبانی",
        "📢 تبلیغات"
    )

    markup.row(
        "🔥💱 تبدیل لحظه‌ای به تومان 💱🔥"
    )

    if str(user_id) == str(ADMIN_USER_ID):

        markup.add(
            "📣 ارسال پیام همگانی",
            "📊 آمار کاربران"
        )

    return markup


# ==================================================
# SHOP KEYBOARD
# ==================================================

def reply_shop_panel():

    markup = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=2
    )

    markup.add(
        "💰 فروش ارز",
        "🛒 خرید ارز",
        "📋 لیست سفارش‌ها",
        "📂 سفارش‌های من",
        "⭐ خرید اشتراک پین (20 استارز)",
        "🔙 برگشت به منو"
    )

    return markup


# ==================================================
# CANCEL KEYBOARD
# ==================================================

def reply_cancel_panel():

    markup = types.ReplyKeyboardMarkup(
        resize_keyboard=True
    )

    markup.add(
        "🔙 انصراف و بازگشت"
    )

    return markup


# ==================================================
# CONVERT KEYBOARD
# ==================================================

def inline_convert_panel():

    markup = types.InlineKeyboardMarkup(
        row_width=2
    )

    for coin_id, info in COINS.items():

        markup.add(
            types.InlineKeyboardButton(
                f"{info['fa']} ({info['sym']})",
                callback_data=f"conv_{coin_id}"
            )
        )

    markup.add(
        types.InlineKeyboardButton(
            "دلار آمریکا (USD)",
            callback_data="conv_usd"
        )
    )

    markup.add(
        types.InlineKeyboardButton(
            "🔙 برگشت",
            callback_data="back_to_main_inline"
        )
    )

    return markup


# ==================================================
# MEMBERSHIP
# ==================================================

def is_user_member(user_id):

    try:

        member = bot.get_chat_member(
            CHANNEL_USERNAME,
            user_id
        )

        return member.status in [
            "member",
            "administrator",
            "creator"
        ]

    except Exception:

        return False


def send_join_warning(chat_id):

    markup = types.InlineKeyboardMarkup()

    markup.add(
        types.InlineKeyboardButton(
            "📢 عضویت در کانال",
            url=f"https://t.me/{CHANNEL_USERNAME.lstrip('@')}"
        )
    )

    markup.add(
        types.InlineKeyboardButton(
            "✅ عضو شدم",
            callback_data="check_join"
        )
    )

    bot.send_message(
        chat_id,
        "⚠️ برای استفاده از ربات، ابتدا در کانال زیر عضو شوید.",
        reply_markup=markup
    )


# ==================================================
# WELCOME
# ==================================================

def send_welcome(chat_id, user):

    welcome_caption = (
        f"سلام {html.escape(user.first_name or '')} عزیز! 👋\n\n"
        "به دنیای <b>تستون</b> خوش آمدی! 🚀\n"
        "از منوی پایین صفحه استفاده کن:"
    )

    try:

        bot.send_photo(
            chat_id=chat_id,
            photo=WELCOME_IMAGE_URL,
            caption=welcome_caption,
            parse_mode="HTML",
            reply_markup=reply_main_panel(user.id)
        )

    except Exception:

        bot.send_message(
            chat_id,
            welcome_caption,
            parse_mode="HTML",
            reply_markup=reply_main_panel(user.id)
        )


# ==================================================
# PAYMENT
# ==================================================

@bot.pre_checkout_query_handler(func=lambda query: True)
def checkout(pre_checkout_query):

    bot.answer_pre_checkout_query(
        pre_checkout_query.id,
        ok=True
    )


@bot.message_handler(content_types=["successful_payment"])
def got_payment(message):

    user_id_str = str(message.from_user.id)

    expiry = time.time() + (30 * 24 * 60 * 60)

    users_col.update_one(
        {"user_id": user_id_str},
        {"$set": {"sub_expiry": expiry}},
        upsert=True
    )

    bot.reply_to(
        message,
        "🎉 <b>تبریک!</b>\n\n"
        "اشتراک پین شما با موفقیت فعال شد.\n"
        "از این پس تمام سفارش‌های شما با قابلیت پین ثبت می‌شوند.",
        parse_mode="HTML",
        reply_markup=reply_shop_panel()
    )


# ==================================================
# START
# ==================================================

@bot.message_handler(commands=["start", "menu"])
def start(message):

    user_id = message.from_user.id

    user_id_str = str(user_id)

    user = users_col.find_one(
        {"user_id": user_id_str}
    )

    if not user:

        new_user = {
            "user_id": user_id_str,
            "first_name": message.from_user.first_name,
            "username": message.from_user.username,
            "invites": 0,
            "invited_by": None,
            "sub_expiry": 0
        }

        args = message.text.split()

        if len(args) > 1:

            referrer_id = args[1]

            if referrer_id != user_id_str:

                ref_user = users_col.find_one(
                    {"user_id": referrer_id}
                )

                if ref_user:

                    new_user["invited_by"] = referrer_id

                    users_col.update_one(
                        {"user_id": referrer_id},
                        {"$inc": {"invites": 1}}
                    )

                    new_invites = ref_user.get("invites", 0) + 1

                    if new_invites % 5 == 0:

                        token_link = (
                            "TOKEN-" +
                            "".join(
                                random.choices(
                                    string.ascii_uppercase + string.digits,
                                    k=6
                                )
                            )
                        )

                        db["tokens"].insert_one({
                            "owner": referrer_id,
                            "token": token_link,
                            "used": False
                        })

                        try:

                            bot.send_message(
                                int(referrer_id),
                                "🎉 <b>تبریک!</b>\n\n"
                                "شما ۵ نفر را دعوت کردید.\n"
                                "🎁 توکن تبلیغات رایگان شما:\n"
                                f"<code>{token_link}</code>\n\n"
                                f"برای استفاده به پشتیبانی @{ADMIN_USERNAME} پیام دهید.",
                                parse_mode="HTML"
                            )

                        except Exception:

                            pass

        users_col.insert_one(new_user)

    else:

        users_col.update_one(
            {"user_id": user_id_str},
            {
                "$set": {
                    "first_name": message.from_user.first_name,
                    "username": message.from_user.username
                }
            }
        )

    if not is_user_member(user_id):

        send_join_warning(message.chat.id)

        return

    send_welcome(
        message.chat.id,
        message.from_user
    )


# ==================================================
# CALLBACK HANDLER
# ==================================================

@bot.callback_query_handler(func=lambda call: True)
def callback(call):

    user_id = call.from_user.id

    user_id_str = str(user_id)

    try:

        if call.data == "check_join":

            if is_user_member(user_id):

                try:

                    bot.delete_message(
                        call.message.chat.id,
                        call.message.message_id
                    )

                except Exception:

                    pass

                send_welcome(
                    call.message.chat.id,
                    call.from_user
                )

            else:

                bot.answer_callback_query(
                    call.id,
                    "❌ شما هنوز عضو نشده‌اید!",
                    show_alert=True
                )

            return

        if not is_user_member(user_id):

            bot.answer_callback_query(
                call.id,
                "⚠️ ابتدا در کانال عضو شوید.",
                show_alert=True
            )

            return

        bot.answer_callback_query(call.id)

        if call.data == "back_to_main_inline":

            try:

                bot.delete_message(
                    call.message.chat.id,
                    call.message.message_id
                )

            except Exception:

                pass

            bot.send_message(
                call.message.chat.id,
                "📋 منوی اصلی:",
                reply_markup=reply_main_panel(user_id)
            )

        elif call.data == "conv_usd":

            user_states[user_id] = {
                "state": "convert",
                "coin_id": "usd"
            }

            bot.edit_message_text(
                "💱 <b>تبدیل دلار آمریکا</b>\n\n"
                "مقدار دلار را بنویسید (مثلاً: 100):",
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                parse_mode="HTML"
            )

        elif call.data.startswith("conv_"):

            coin_id = call.data.split("_")[1]

            coin_info = COINS.get(coin_id)

            if not coin_info:

                return

            user_states[user_id] = {
                "state": "convert",
                "coin_id": coin_id
            }

            bot.edit_message_text(
                f"💱 <b>تبدیل {coin_info['fa']}</b>\n\n"
                "مقدار را بنویسید (مثلاً: 8):",
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                parse_mode="HTML"
            )

        elif call.data.startswith("approve_ad_"):

            if str(user_id) == str(ADMIN_USER_ID):

                ad_id = call.data.replace("approve_ad_", "", 1)

                if not ObjectId.is_valid(ad_id):
                    return

                shop_col.update_one(
                    {"_id": ObjectId(ad_id)},
                    {"$set": {"status": "approved"}}
                )

                ad = shop_col.find_one(
                    {"_id": ObjectId(ad_id)}
                )

                bot.edit_message_text(
                    "✅ سفارش تایید شد و در فروشگاه منتشر شد.",
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id
                )

                if ad:

                    try:

                        bot.send_message(
                            int(ad["user_id"]),
                            f"✅ سفارش شما برای {html.escape(ad['coin'])} توسط مدیریت تایید شد.",
                            parse_mode="HTML",
                            reply_markup=reply_shop_panel()
                        )

                    except Exception:

                        pass

        elif call.data.startswith("reject_ad_"):

            if str(user_id) == str(ADMIN_USER_ID):

                ad_id = call.data.replace("reject_ad_", "", 1)

                if not ObjectId.is_valid(ad_id):
                    return

                shop_col.update_one(
                    {"_id": ObjectId(ad_id)},
                    {"$set": {"status": "rejected"}}
                )

                ad = shop_col.find_one(
                    {"_id": ObjectId(ad_id)}
                )

                bot.edit_message_text(
                    "❌ سفارش رد شد.",
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id
                )

                if ad:

                    try:

                        bot.send_message(
                            int(ad["user_id"]),
                            "❌ متأسفانه سفارش شما توسط مدیریت رد شد.",
                            reply_markup=reply_shop_panel()
                        )

                    except Exception:

                        pass

        elif call.data.startswith("del_ad_"):

            ad_id = call.data.replace("del_ad_", "", 1)

            if not ObjectId.is_valid(ad_id):
                return

            ad = shop_col.find_one(
                {"_id": ObjectId(ad_id)}
            )

            if ad:

                if (
                    ad["user_id"] == user_id_str
                    or str(user_id) == str(ADMIN_USER_ID)
                ):

                    shop_col.delete_one(
                        {"_id": ObjectId(ad_id)}
                    )

                    bot.answer_callback_query(
                        call.id,
                        "✅ سفارش با موفقیت برداشته شد.",
                        show_alert=True
                    )

                    try:

                        bot.delete_message(
                            call.message.chat.id,
                            call.message.message_id
                        )

                    except Exception:

                        pass

                else:

                    bot.answer_callback_query(
                        call.id,
                        "❌ دسترسی ندارید.",
                        show_alert=True
                    )

    except Exception as e:

        print(f"Callback Error: {e}")


# ==================================================
# MESSAGE HANDLER
# ==================================================

@bot.message_handler(func=lambda m: True)
def fallback(message):

    if not message.text:

        return

    user_id = message.from_user.id

    user_id_str = str(user_id)

    text = message.text

    # ----------------------------------------------
    # CANCEL
    # ----------------------------------------------

    if text in ["/cancel", "🔙 انصراف و بازگشت"]:

        user_states.pop(user_id, None)

        bot.reply_to(
            message,
            "❌ عملیات لغو شد.",
            reply_markup=reply_main_panel(user_id)
        )

        return

    # ----------------------------------------------
    # USER STATES
    # ----------------------------------------------

    if user_id in user_states:

        state_data = user_states[user_id]

        if isinstance(state_data, dict):

            state = state_data.get("state")

            # SHOP COIN

            if state == "shop_coin":

                user_states[user_id]["coin"] = text.upper()

                user_states[user_id]["state"] = "shop_amount"

                bot.reply_to(
                    message,
                    "مقدار مورد نظر را وارد کنید:",
                    reply_markup=reply_cancel_panel()
                )

                return

            # SHOP AMOUNT

            elif state == "shop_amount":

                user_states[user_id]["amount"] = text

                user_states[user_id]["state"] = "shop_price"

                bot.reply_to(
                    message,
                    "قیمت پیشنهادی (تومان) برای هر واحد چقدر است؟",
                    reply_markup=reply_cancel_panel()
                )

                return

            # SHOP PRICE

            elif state == "shop_price":

                user_states[user_id]["price"] = text

                user_states[user_id]["state"] = "shop_desc"

                bot.reply_to(
                    message,
                    "یک توضیح کوتاه بنویسید:",
                    reply_markup=reply_cancel_panel()
                )

                return

            # SHOP DESCRIPTION

            elif state == "shop_desc":

                ad_data = user_states[user_id]

                ad_data.update({
                    "desc": text,
                    "user_id": user_id_str,
                    "username": message.from_user.username or "ندارد",
                    "status": "pending",
                    "date": datetime.now()
                })

                user_db = users_col.find_one(
                    {"user_id": user_id_str}
                )

                is_pinned = False

                if (
                    user_db
                    and user_db.get("sub_expiry", 0) > time.time()
                ):

                    is_pinned = True

                ad_data["is_pinned"] = is_pinned

                result = shop_col.insert_one(ad_data)

                ad_id = str(result.inserted_id)

                type_fa = (
                    "فروش"
                    if ad_data["type"] == "sell"
                    else "خرید"
                )

                admin_msg = (
                    "📝 <b>سفارش جدید (در انتظار تایید)</b>\n\n"
                    f"نوع: {type_fa}\n"
                    f"دارایی: {html.escape(ad_data['coin'])}\n"
                    f"مقدار: {html.escape(ad_data['amount'])}\n"
                    f"قیمت: {html.escape(ad_data['price'])}\n"
                    f"توضیحات: {html.escape(ad_data['desc'])}\n"
                    f"یوزرنیم: @{html.escape(ad_data['username'])}\n"
                    f"📌 وضعیت پین: {'فعال (اشتراک)' if is_pinned else 'عادی'}"
                )

                markup = types.InlineKeyboardMarkup()

                markup.add(
                    types.InlineKeyboardButton(
                        "✅ تایید",
                        callback_data=f"approve_ad_{ad_id}"
                    ),
                    types.InlineKeyboardButton(
                        "❌ رد",
                        callback_data=f"reject_ad_{ad_id}"
                    )
                )

                bot.send_message(
                    ADMIN_USER_ID,
                    admin_msg,
                    parse_mode="HTML",
                    reply_markup=markup
                )

                bot.reply_to(
                    message,
                    "✅ سفارش شما ثبت شد و در انتظار تایید مدیریت است.",
                    reply_markup=reply_shop_panel()
                )

                del user_states[user_id]

                return

            # CONVERT

            elif state == "convert":

                coin_id = user_states[user_id]["coin_id"]

                try:

                    amount = float(
                        text.replace(",", "")
                    )

                    if amount <= 0 or amount > 1e15:
                        raise ValueError

                    usd_rate = get_toman_price()

                    if not usd_rate:

                        bot.reply_to(
                            message,
                            "⚠️ در حال حاضر نرخ معتبر دلار در دسترس نیست. لطفاً بعداً دوباره امتحان کنید.",
                            reply_markup=reply_main_panel(user_id)
                        )

                        del user_states[user_id]

                        return

                    if coin_id == "usd":

                        total_toman = amount * usd_rate

                        bot.reply_to(
                            message,
                            "✅ <b>نتیجه تبدیل:</b>\n\n"
                            f"💵 مقدار: <b>{amount:,.2f}</b> دلار\n"
                            f"💶 نرخ دلار: <b>{usd_rate:,.0f} تومان</b>\n"
                            "➖➖➖➖➖➖➖➖\n"
                            f"💰 معادل تومانی: <b>{total_toman:,.0f} تومان</b>",
                            parse_mode="HTML",
                            reply_markup=reply_main_panel(user_id)
                        )

                        del user_states[user_id]

                        return

                    coin_info = COINS[coin_id]

                    prices = get_crypto_prices()

                    if coin_id in prices:

                        coin_usd = float(
                            prices[coin_id]["price_usd"]
                        )

                        total_toman = (
                            amount * coin_usd * usd_rate
                        )

                        bot.reply_to(
                            message,
                            "✅ <b>نتیجه تبدیل:</b>\n\n"
                            f"💎 مقدار: <b>{amount:,.6f}</b> {coin_info['fa']}\n"
                            f"💵 قیمت دلاری: <b>${coin_usd:,.6f}</b>\n"
                            f"💶 نرخ دلار: <b>{usd_rate:,.0f} تومان</b>\n"
                            "➖➖➖➖➖➖➖➖\n"
                            f"💰 معادل تومانی: <b>{total_toman:,.0f} تومان</b>",
                            parse_mode="HTML",
                            reply_markup=reply_main_panel(user_id)
                        )

                    else:

                        bot.reply_to(
                            message,
                            "⚠️ قیمت ارز در دسترس نیست.",
                            reply_markup=reply_main_panel(user_id)
                        )

                except ValueError:

                    bot.reply_to(
                        message,
                        "❌ لطفاً یک عدد معتبر و مثبت وارد کنید.",
                        reply_markup=reply_main_panel(user_id)
                    )

                except Exception as e:

                    print(f"Convert Error: {e}")

                    bot.reply_to(
                        message,
                        "⚠️ خطا در محاسبه تبدیل.",
                        reply_markup=reply_main_panel(user_id)
                    )

                user_states.pop(user_id, None)

                return

        # ------------------------------------------
        # BROADCAST STATE
        # ------------------------------------------

        elif state_data == "waiting_for_broadcast":

            if str(user_id) == str(ADMIN_USER_ID):

                bot.reply_to(
                    message,
                    "⏳ در حال ارسال پیام... لطفاً صبر کنید."
                )

                success = 0

                failed = 0

                for u in list(users_col.find({})):

                    try:

                        target_id = int(u["user_id"])

                        bot.copy_message(
                            chat_id=target_id,
                            from_chat_id=message.chat.id,
                            message_id=message.message_id
                        )

                        success += 1

                        time.sleep(0.08)

                    except Exception:

                        failed += 1

                bot.reply_to(
                    message,
                    "✅ <b>پایان ارسال!</b>\n\n"
                    f"📬 موفق: {success}\n"
                    f"🚫 ناموفق: {failed}",
                    parse_mode="HTML",
                    reply_markup=reply_main_panel(user_id)
                )

                del user_states[user_id]

                return

    # ==================================================
    # MAIN MENU
    # ==================================================

    if not is_user_member(user_id):

        send_join_warning(message.chat.id)

        return

    # PRICE

    if text == "💰 قیمت لحظه‌ای":

        bot.reply_to(
            message,
            build_price_message(),
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id),
            disable_web_page_preview=True
        )

    # REFRESH

    elif text == "🔄 به‌روزرسانی":

        global cached_data
        global cached_toman_rate
        global last_fetch_time
        global last_toman_time

        cached_data = None
        cached_toman_rate = 0

        last_fetch_time = 0
        last_toman_time = 0

        bot.reply_to(
            message,
            build_price_message(),
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id),
            disable_web_page_preview=True
        )

    # CONVERT

    elif text == "🔥💱 تبدیل لحظه‌ای به تومان 💱🔥":

        bot.reply_to(
            message,
            "💱 <b>مبدل لحظه‌ای</b>\n\n"
            "ارز مورد نظر را انتخاب کنید:",
            parse_mode="HTML",
            reply_markup=inline_convert_panel()
        )

    # PROFILE

    elif text == "👤 حساب کاربری من":

        user = users_col.find_one(
            {"user_id": user_id_str}
        )

        invites = user.get("invites", 0) if user else 0

        ads_count = shop_col.count_documents(
            {"user_id": user_id_str}
        )

        sub_status = (
            "✅ فعال"
            if user and user.get("sub_expiry", 0) > time.time()
            else "❌ غیرفعال"
        )

        profile_text = (
            "👤 <b>پروفایل کاربری شما</b>\n\n"
            f"🆔 آیدی: <code>{user_id}</code>\n"
            f"📛 نام: {html.escape(message.from_user.first_name or '')}\n"
            f"🤝 دعوت‌ها: <b>{invites}</b> نفر\n"
            f"📝 سفارش‌ها: <b>{ads_count}</b> عدد\n"
            f"⭐ اشتراک پین: <b>{sub_status}</b>"
        )

        bot.reply_to(
            message,
            profile_text,
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )

    # ==================================================
    # SHOP
    # ==================================================

    elif text == "🏪 فروشگاه تستون":

        shop_text = (
            "🏪 <b>به فروشگاه تستون خوش آمدید!</b>\n\n"
            "در اینجا می‌توانید ارزهای دیجیتال، تتر و حتی "
            "<b>استارز تلگرام</b> را خرید و فروش کنید.\n\n"
            "💡 <b>چطور کار می‌کند؟</b>\n"
            "شما سفارش خرید یا فروش خود را ثبت می‌کنید. "
            "پس از تایید مدیریت، سفارش شما در لیست نمایش داده می‌شود.\n\n"
            "📌 <b>قابلیت ویژه (پین کردن):</b>\n"
            "با خرید اشتراک پین (20 استارز)، سفارش‌های شما "
            "در بالای فروشگاه قرار می‌گیرند.\n\n"
            "از منوی زیر انتخاب کنید:"
        )

        bot.reply_to(
            message,
            shop_text,
            parse_mode="HTML",
            reply_markup=reply_shop_panel()
        )

    # SELL / BUY

    elif text in ["💰 فروش ارز", "🛒 خرید ارز"]:

        ad_type = (
            "sell"
            if text == "💰 فروش ارز"
            else "buy"
        )

        user_states[user_id] = {
            "state": "shop_coin",
            "type": ad_type
        }

        bot.reply_to(
            message,
            "نام دارایی مورد نظر را بنویسید "
            "(مثلاً: USDT، BTC، TON یا استارز):",
            reply_markup=reply_cancel_panel()
        )

    # PIN SUBSCRIPTION

    elif text == "⭐ خرید اشتراک پین (20 استارز)":

        prices = [
            types.LabeledPrice(
                label="اشتراک پین یک ماهه",
                amount=20
            )
        ]

        bot.send_invoice(
            chat_id=message.chat.id,
            title="اشتراک پین فروشگاه",
            description="اشتراک ۳۰ روزه پین سفارش‌های فروشگاه",
            invoice_payload="pin_sub_payload",
            provider_token="",
            currency="XTR",
            prices=prices
        )

    # ==================================================
    # ADS LIST
    # ==================================================

    elif text in ["📋 لیست سفارش‌ها", "📂 سفارش‌های من"]:

        if text == "📂 سفارش‌های من":

            query = {
                "user_id": user_id_str
            }

        else:

            query = {
                "status": "approved"
            }

        ads = list(
            shop_col.find(query)
            .sort([
                ("is_pinned", -1),
                ("_id", -1)
            ])
            .limit(15)
        )

        if not ads:

            bot.reply_to(
                message,
                "📭 در حال حاضر هیچ سفارشی وجود ندارد.",
                reply_markup=reply_shop_panel()
            )

        else:

            bot.reply_to(
                message,
                "📋 <b>لیست سفارش‌ها:</b>",
                parse_mode="HTML",
                reply_markup=reply_shop_panel()
            )

            for ad in ads:

                type_fa = (
                    "🟢 خرید"
                    if ad["type"] == "buy"
                    else "🔴 فروش"
                )

                pin_tag = (
                    "📌 <b>[پین شده]</b>\n"
                    if ad.get("is_pinned")
                    else ""
                )

                ad_text = (
                    f"{pin_tag}"
                    f"{type_fa} | <b>{html.escape(str(ad['coin']))}</b>\n"
                    f"💰 مقدار: {html.escape(str(ad['amount']))}\n"
                    f"💵 قیمت: {html.escape(str(ad['price']))} تومان\n"
                    f"📝 توضیحات: {html.escape(str(ad['desc']))}\n"
                    f"👤 ثبت‌کننده: @{html.escape(str(ad.get('username', 'ندارد')))}"
                )

                markup = types.InlineKeyboardMarkup()

                if (
                    ad["user_id"] == user_id_str
                    or str(user_id) == str(ADMIN_USER_ID)
                ):

                    markup.add(
                        types.InlineKeyboardButton(
                            "🗑 برداشتن سفارش",
                            callback_data=f"del_ad_{ad['_id']}"
                        )
                    )

                bot.send_message(
                    message.chat.id,
                    ad_text,
                    parse_mode="HTML",
                    reply_markup=markup
                )

    # ==================================================
    # REWARDS
    # ==================================================

    elif text == "🎁 جایزه":

        user = users_col.find_one(
            {"user_id": user_id_str}
        )

        invites = user.get("invites", 0) if user else 0

        try:

            bot_info_username = bot.get_me().username

        except Exception:

            bot_info_username = ""

        ref_link = (
            f"https://t.me/{bot_info_username}?start={user_id}"
        )

        to_next = (
            5 - (invites % 5)
            if invites % 5 != 0
            else 5
        )

        ref_text = (
            "🎁 <b>دعوت از دوستان</b>\n\n"
            f"👥 دعوت موفق: <b>{invites}</b>\n"
            f"🎯 تا جایزه بعدی: <b>{to_next}</b> نفر\n\n"
            "با دعوت ۵ نفر، توکن تبلیغ رایگان بگیرید!\n\n"
            f"🔗 <code>{ref_link}</code>"
        )

        bot.reply_to(
            message,
            ref_text,
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )

    # ==================================================
    # MARKET INDEX
    # ==================================================

    elif text == "📊 Market Index":

        try:

            res = session.get(
                "https://api.alternative.me/fng/",
                timeout=10
            ).json()

            val = res["data"][0]["value"]

            classification = res["data"][0]["value_classification"]

            fa_class = {
                "Extreme Fear": "ترس شدید",
                "Fear": "ترس",
                "Neutral": "خنثی",
                "Greed": "طمع",
                "Extreme Greed": "طمع شدید"
            }.get(classification, classification)

            bot.reply_to(
                message,
                "📊 <b>Market Index</b>\n\n"
                f"مقدار: <b>{val}</b> از ۱۰۰\n"
                f"وضعیت: <b>{fa_class}</b>",
                parse_mode="HTML",
                reply_markup=reply_main_panel(user_id)
            )

        except Exception as e:

            print(f"Market Index Error: {e}")

            bot.reply_to(
                message,
                "❌ خطا در دریافت شاخص بازار.",
                reply_markup=reply_main_panel(user_id)
            )

    # ==================================================
    # RULES
    # ==================================================

    elif text == "📜 قوانین":

        rules = (
            "📜 <b>قوانین ربات تستون</b>\n\n"
            "1- ربات هر 1 دقیقه آپدیت می‌شود 🔁\n\n"
            "2- مدیریت هیچ مسئولیتی در قبال ترید شما ندارد 🔴\n\n"
            "3- در فروشگاه، مسئولیت معامله با خود شماست. 🚫\n\n"
            "4- تیم تستون بات مسئولیتی در قبال معاملات شما ندارد ⚠️\n\n"
            "5- بعد از خرید یا فروش، سفارش خود را بردارید 🗑\n\n"
            "6- سفارش شما نیاز به تأیید مدیریت دارد ✅"
        )

        bot.reply_to(
            message,
            rules,
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )

    # ==================================================
    # GUIDE
    # ==================================================

    elif text == "📖 راهنما":

        guide_text = (
            "📖 <b>راهنمای جامع ربات تستون</b>\n\n"
            "🔹 <b>قیمت لحظه‌ای:</b> مشاهده قیمت ۱۱ ارز دیجیتال و نرخ دلار.\n\n"
            "🔹 <b>تبدیل:</b> محاسبه ارزش ارز دیجیتال یا دلار به تومان.\n\n"
            "🔹 <b>فروشگاه تستون:</b> ثبت سفارش خرید و فروش ارز و استارز.\n\n"
            "🔹 <b>جایزه:</b> با دعوت از دوستان، پس از هر ۵ نفر توکن تبلیغات رایگان دریافت کنید."
        )

        bot.reply_to(
            message,
            guide_text,
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )

    # ==================================================
    # SUPPORT
    # ==================================================

    elif text == "📞 پشتیبانی":

        bot.reply_to(
            message,
            "📞 <b>ارتباط با پشتیبانی</b>\n\n"
            f"👤 @{ADMIN_USERNAME}",
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )

    # ==================================================
    # ADVERTISE
    # ==================================================

    elif text == "📢 تبلیغات":

        bot.reply_to(
            message,
            "📢 <b>تبلیغات</b>\n\n"
            "برای ثبت تبلیغ با آیدی زیر ارتباط برقرار کنید:\n\n"
            f"👤 @{ADMIN_USERNAME}",
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )

    # ==================================================
    # ADMIN STATS
    # ==================================================

    elif (
        text == "📊 آمار کاربران"
        and str(user_id) == str(ADMIN_USER_ID)
    ):

        total_users = users_col.count_documents({})

        total_invites = sum(
            u.get("invites", 0)
            for u in users_col.find({}, {"invites": 1})
        )

        total_tokens = db["tokens"].count_documents({})

        stats_text = (
            "📊 <b>آمار کاربران ربات</b>\n\n"
            f"👥 کل کاربران: <b>{total_users}</b> نفر\n"
            f"🤝 کل دعوت‌ها: <b>{total_invites}</b> نفر\n"
            f"🎁 توکن‌های صادر شده: <b>{total_tokens}</b> عدد"
        )

        bot.reply_to(
            message,
            stats_text,
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )

    # ==================================================
    # BROADCAST START
    # ==================================================

    elif (
        text == "📣 ارسال پیام همگانی"
        and str(user_id) == str(ADMIN_USER_ID)
    ):

        user_states[user_id] = "waiting_for_broadcast"

        bot.reply_to(
            message,
            "📣 <b>ارسال پیام همگانی</b>\n\n"
            "لطفاً پیام خود را ارسال کنید.\n\n"
            "برای انصراف دستور /cancel را بزنید.",
            parse_mode="HTML",
            reply_markup=reply_cancel_panel()
        )

    # ==================================================
    # BACK TO MENU
    # ==================================================

    elif text == "🔙 برگشت به منو":

        user_states.pop(user_id, None)

        bot.reply_to(
            message,
            "📋 منوی اصلی:",
            reply_markup=reply_main_panel(user_id)
        )


# ==================================================
# MAIN
# ==================================================

if __name__ == "__main__":

    keep_alive()

    threading.Thread(
        target=auto_post_prices,
        daemon=True
    ).start()

    print("====================================")
    print("✅ TESTHON BOT STARTED")
    print("✅ WALLEX API ENABLED")
    print("✅ NOBITEX API ENABLED")
    print("✅ COINLORE API ENABLED")
    print("====================================")

    bot.infinity_polling(
        skip_pending=True,
        timeout=30,
        long_polling_timeout=30
    )
