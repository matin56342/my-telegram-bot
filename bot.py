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
    client = MongoClient(
        MONGO_URI,
        serverSelectionTimeoutMS=30000,
        connectTimeoutMS=30000,
        socketTimeoutMS=30000,
        tlsAllowInvalidCertificates=True
    )

    db = client['testhon_bot']
    users_col = db['users']
    shop_col = db['ads']

    print("✅ اتصال به دیتابیس با موفقیت انجام شد.")

except Exception as e:
    print(f"❌ خطا در اتصال به دیتابیس: {e}")


CACHE_DURATION = 60

cached_data = None
last_fetch_time = 0

cached_toman_rate = 0
last_toman_time = 0
last_toman_source = ""

user_states = {}


# =====================================================
# دریافت قیمت ارزهای دیجیتال
# =====================================================

def get_crypto_prices():

    global cached_data, last_fetch_time

    current_time = time.time()

    if cached_data and (current_time - last_fetch_time < CACHE_DURATION):
        return cached_data

    ids = ",".join(COINS.keys())

    url = f"https://api.coinlore.net/api/ticker/?id={ids}"

    try:

        response = requests.get(url, timeout=15)
        response.raise_for_status()

        data = response.json()

        result = {str(item['id']): item for item in data}

        cached_data = result
        last_fetch_time = current_time

        return result

    except Exception as e:

        print(f"❌ خطا در دریافت قیمت ارزها: {e}")

        return cached_data if cached_data else {}


# =====================================================
# دریافت نرخ دلار به تومان - اصلاح شده
# =====================================================

def get_toman_price(force_refresh=False):

    global cached_toman_rate
    global last_toman_time
    global last_toman_source

    current_time = time.time()

    # استفاده از کش در صورت معتبر بودن
    if (
        not force_refresh
        and cached_toman_rate > 0
        and current_time - last_toman_time < CACHE_DURATION
    ):

        return cached_toman_rate

    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json"
    }

    # -------------------------------------------------
    # منبع اول: والکس
    # -------------------------------------------------

    try:

        url = "https://api.wallex.ir/v1/otc/markets"

        response = requests.get(
            url,
            headers=headers,
            timeout=10
        )

        response.raise_for_status()

        res = response.json()

        result = res.get("result", {})

        # ساختار صحیح اطلاعات بازار در والکس
        symbols = result.get("symbols", {})

        market = symbols.get("USDTTMN")

        # پشتیبانی از ساختارهای احتمالی دیگر پاسخ
        if not market:
            market = result.get("USDTTMN", {})

        if not market and isinstance(result, list):

            for item in result:

                if item.get("symbol") == "USDTTMN":
                    market = item
                    break

        if market:

            stats = market.get("stats", {})

            rate_value = stats.get("lastPrice")

            if rate_value is not None:

                rate = float(rate_value)

                if 1000 < rate < 10000000:

                    cached_toman_rate = rate
                    last_toman_time = time.time()
                    last_toman_source = "Wallex"

                    print(
                        f"✅ نرخ دلار از والکس دریافت شد: "
                        f"{rate:,.0f} تومان"
                    )

                    return rate

        print("⚠️ نرخ دلار در پاسخ والکس پیدا نشد.")

    except Exception as e:

        print(f"❌ خطای دریافت نرخ از والکس: {e}")

    # -------------------------------------------------
    # منبع دوم: نوبیتکس
    # -------------------------------------------------

    try:

        url = "https://apiv2.nobitex.ir/v3/orderbook/USDTIRT"

        response = requests.get(
            url,
            headers=headers,
            timeout=10
        )

        response.raise_for_status()

        res = response.json()

        rate_value = res.get("lastTradePrice")

        if rate_value is not None:

            # قیمت نوبیتکس به ریال است.
            # تبدیل ریال به تومان با تقسیم بر 10
            rate = float(rate_value) / 10

            if 1000 < rate < 10000000:

                cached_toman_rate = rate
                last_toman_time = time.time()
                last_toman_source = "Nobitex"

                print(
                    f"✅ نرخ دلار از نوبیتکس دریافت شد: "
                    f"{rate:,.0f} تومان"
                )

                return rate

        print("⚠️ نرخ دلار در پاسخ نوبیتکس معتبر نیست.")

    except Exception as e:

        print(f"❌ خطای دریافت نرخ از نوبیتکس: {e}")

    # -------------------------------------------------
    # اگر هر دو منبع قطع بودند
    # -------------------------------------------------

    if cached_toman_rate > 0:

        print(
            "⚠️ دریافت نرخ جدید ناموفق بود؛ "
            "از آخرین نرخ ذخیره‌شده استفاده می‌شود."
        )

        return cached_toman_rate

    print("❌ دریافت نرخ دلار از هیچ منبعی موفق نبود.")

    return 0


# =====================================================
# ساخت پیام قیمت لحظه‌ای
# =====================================================

def build_price_message():

    global last_fetch_time, BOT_USERNAME

    data = get_crypto_prices()

    usd_rate = get_toman_price()

    if not data:
        data = {}

    message = (
        f"📊 <b>قیمت لحظه‌ای {len(COINS)} ارز دیجیتال برتر (دلار)</b>\n\n"
    )

    for coin_id, info in COINS.items():

        if coin_id in data:

            item = data[coin_id]

            try:

                price = float(item['price_usd']) if item['price_usd'] else 0.0

                change = float(item['percent_change_24h']) if item['percent_change_24h'] else 0.0

                market_cap = float(item['market_cap_usd']) if item['market_cap_usd'] else 0.0

            except:

                price, change, market_cap = 0.0, 0.0, 0.0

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
                f"<b>{info['sym']}</b> | {price_str}\n"
                f"   تغییر ۲۴س: {change_icon} {sign}{change:.2f}%\n"
                f"   مارکت‌کپ: {mcap_str}\n\n"
            )

        else:

            message += f"<b>{info['sym']}</b> | دریافت ناموفق\n\n"

    message += "➖➖➖➖➖➖➖➖\n"

    if usd_rate > 0:

        message += f"💵 <b>دلار آمریکا</b> | {usd_rate:,.0f} تومان\n"

        # مشخص کردن قدیمی بودن نرخ ذخیره‌شده
        if time.time() - last_toman_time > CACHE_DURATION:

            message += "⚠️ <i>نرخ جدید دریافت نشد؛ آخرین نرخ ذخیره‌شده نمایش داده شده است.</i>\n"

    else:

        message += "💵 <b>دلار آمریکا</b> | ❌ دریافت ناموفق\n"

    message += f"🥇 <b>طلای ۱۸ عیار (گرم)</b> | \n"

    message += "➖➖➖➖➖➖➖➖\n\n"

    time_str = (
        datetime.fromtimestamp(last_fetch_time).strftime('%H:%M:%S')
        if last_fetch_time > 0
        else "نامشخص"
    )

    message += f"🕒 <i>آخرین بروزرسانی: {time_str}</i>\n"

    message += "🌐 <i>منبع: CoinLore, Wallex, Nobitex</i>"

    if BOT_USERNAME:

        message += (
            f"\n\n👉 <a href='https://t.me/{BOT_USERNAME}'>"
            f"<b>ورود به ربات</b></a>"
        )

    return message


# =====================================================
# داغ‌ترین ارز بازار
# =====================================================

def build_hot_coin_message():

    data = get_crypto_prices()

    if not data:

        return "⚠️ دیتایی برای تحلیل وجود ندارد."

    hottest = None
    max_change = -999

    for coin_id, info in COINS.items():

        if coin_id in data:

            try:

                change = float(data[coin_id]['percent_change_24h'])

                if change > max_change:

                    max_change = change

                    hottest = {
                        "fa": info['fa'],
                        "sym": info['sym'],
                        "price": float(data[coin_id]['price_usd']),
                        "change": change
                    }

            except:

                continue

    if not hottest:

        return "⚠️ ارزی پیدا نشد."

    msg = (
        f"🔥 <b>داغ‌ترین ارز بازار</b> 🔥\n\n"
        f"🚀 ارز: <b>{hottest['fa']} ({hottest['sym']})</b>\n"
        f"💵 قیمت: <b>${hottest['price']:,.4f}</b>\n"
        f"📈 رشد: <b>{hottest['change']:.2f}%</b> 🟢\n\n"
    )

    if BOT_USERNAME:

        msg += (
            f"👉 <a href='https://t.me/{BOT_USERNAME}'>"
            f"<b>ورود به ربات</b></a>"
        )

    return msg


# =====================================================
# ارسال خودکار قیمت‌ها
# =====================================================

def auto_post_prices():

    global BOT_USERNAME

    try:

        if not BOT_USERNAME:

            BOT_USERNAME = bot.get_me().username

    except:

        pass

    minute_counter = 0

    while True:

        try:

            bot.send_message(
                AUTO_POST_CHANNEL,
                build_price_message(),
                parse_mode="HTML",
                disable_web_page_preview=True
            )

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

            print(f"❌ خطا در ارسال خودکار: {e}")

        time.sleep(60)


# ----------------- کیبوردهای اصلی (پایین صفحه) -----------------

def reply_main_panel(user_id):

    markup = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=2
    )

    markup.add(
        "💰 قیمت لحظه‌ای", "🔄 به‌روزرسانی",
        "👤 حساب کاربری من", "🏪 فروشگاه تستون",
        "🎁 جایزه", "📊 Market Index",
        "📜 قوانین", "📖 راهنما",
        "📞 پشتیبانی", "📢 تبلیغات"
    )

    markup.row("🔥💱 تبدیل لحظه‌ای به تومان 💱🔥")

    if str(user_id) == str(ADMIN_USER_ID):

        markup.add(
            "📣 ارسال پیام همگانی",
            "📊 آمار کاربران"
        )

    return markup


def reply_shop_panel():

    markup = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        row_width=2
    )

    markup.add(
        "💰 فروش ارز", "🛒 خرید ارز",
        "📋 لیست سفارش‌ها", "📂 سفارش‌های من",
        "⭐ خرید اشتراک پین (20 استارز)",
        "🔙 برگشت به منو"
    )

    return markup


def reply_cancel_panel():

    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)

    markup.add("🔙 انصراف و بازگشت")

    return markup


# منوی تبدیل شیشه‌ای

def inline_convert_panel():

    markup = types.InlineKeyboardMarkup(row_width=2)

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


def is_user_member(user_id):

    try:

        member = bot.get_chat_member(CHANNEL_USERNAME, user_id)

        return member.status in ['member', 'administrator', 'creator']

    except:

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


# ----------------- هندلرهای پرداخت استارز -----------------

@bot.pre_checkout_query_handler(func=lambda query: True)
def checkout(pre_checkout_query):

    bot.answer_pre_checkout_query(
        pre_checkout_query.id,
        ok=True,
        error_message="پرداخت با خطا مواجه شد."
    )


@bot.message_handler(content_types=['successful_payment'])
def got_payment(message):

    user_id_str = str(message.from_user.id)

    # 30 روز اشتراک

    expiry = time.time() + (30 * 24 * 60 * 60)

    users_col.update_one(
        {"user_id": user_id_str},
        {"$set": {"sub_expiry": expiry}}
    )

    bot.reply_to(
        message,
        "🎉 <b>تبریک!</b>\n\nاشتراک پین شما با موفقیت فعال شد. از این پس تمام سفارش‌های (خرید/فروش) شما به صورت خودکار در بالای فروشگاه قرار می‌گیرند.",
        parse_mode="HTML",
        reply_markup=reply_shop_panel()
    )


# ----------------- هندلرهای اصلی -----------------

@bot.message_handler(commands=['start', 'menu'])
def start(message):

    user_id = message.from_user.id
    user_id_str = str(user_id)

    user = users_col.find_one({"user_id": user_id_str})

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

                    if (ref_user.get("invites", 0) + 1) % 5 == 0:

                        token_link = (
                            f"TOKEN-{''.join(random.choices(string.ascii_uppercase + string.digits, k=6))}"
                        )

                        db['tokens'].insert_one({
                            "owner": referrer_id,
                            "token": token_link,
                            "used": False
                        })

                        try:

                            bot.send_message(
                                int(referrer_id),
                                f"🎉 <b>تبریک!</b>\n\nشما ۵ نفر را دعوت کردید.\n🎁 توکن تبلیغات رایگان شما:\n<code>{token_link}</code>\n\nبرای استفاده به پشتیبانی <b>@{ADMIN_USERNAME}</b> پیام دهید.",
                                parse_mode="HTML"
                            )

                        except:

                            pass

        users_col.insert_one(new_user)

    if not is_user_member(user_id):

        send_join_warning(message.chat.id)

        return

    welcome_caption = (
        f"سلام {message.from_user.first_name} عزیز! 👋\n\n"
        "به دنیای <b>تستون</b> خوش آمدی! 🚀\n"
        "از منوی پایین صفحه استفاده کن:"
    )

    try:

        bot.send_photo(
            chat_id=message.chat.id,
            photo=WELCOME_IMAGE_URL,
            caption=welcome_caption,
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )

    except:

        bot.send_message(
            message.chat.id,
            welcome_caption,
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )


# ----------------- کال‌بک‌ها -----------------

@bot.callback_query_handler(func=lambda call: True)
def callback(call):

    global last_fetch_time, last_toman_time

    user_id = call.from_user.id
    user_id_str = str(user_id)

    if call.data == "check_join":

        if is_user_member(user_id):

            try:

                bot.delete_message(
                    call.message.chat.id,
                    call.message.message_id
                )

            except:

                pass

            start(call.message)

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

    try:

        if call.data == "back_to_main_inline":

            try:

                bot.delete_message(
                    call.message.chat.id,
                    call.message.message_id
                )

            except:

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
                "💱 <b>تبدیل دلار آمریکا</b>\n\nمقدار دلار را بنویسید (مثلاً: 100):",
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
                f"💱 <b>تبدیل {coin_info['fa']}</b>\n\nمقدار را بنویسید (مثلاً: 8):",
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                parse_mode="HTML"
            )

        elif call.data.startswith("approve_ad_"):

            if str(user_id) == str(ADMIN_USER_ID):

                ad_id = call.data.split("_")[2]

                shop_col.update_one(
                    {"_id": ObjectId(ad_id)},
                    {"$set": {"status": "approved"}}
                )

                ad = shop_col.find_one({"_id": ObjectId(ad_id)})

                bot.edit_message_text(
                    "✅ سفارش تایید شد و در فروشگاه منتشر شد.",
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id
                )

                try:

                    bot.send_message(
                        int(ad['user_id']),
                        f"✅ سفارش شما برای {ad['coin']} توسط مدیریت تایید و در فروشگاه منتشر شد.",
                        reply_markup=reply_shop_panel()
                    )

                except:

                    pass

        elif call.data.startswith("reject_ad_"):

            if str(user_id) == str(ADMIN_USER_ID):

                ad_id = call.data.split("_")[2]

                shop_col.update_one(
                    {"_id": ObjectId(ad_id)},
                    {"$set": {"status": "rejected"}}
                )

                ad = shop_col.find_one({"_id": ObjectId(ad_id)})

                bot.edit_message_text(
                    "❌ سفارش رد شد.",
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id
                )

                try:

                    bot.send_message(
                        int(ad['user_id']),
                        f"❌ متأسفانه سفارش شما برای {ad['coin']} توسط مدیریت رد شد.",
                        reply_markup=reply_shop_panel()
                    )

                except:

                    pass

        elif call.data.startswith("del_ad_"):

            ad_id = call.data.split("_")[2]

            ad = shop_col.find_one({
                "_id": ObjectId(ad_id)
            })

            if ad:

                if ad['user_id'] == user_id_str or str(user_id) == str(ADMIN_USER_ID):

                    shop_col.delete_one({
                        "_id": ObjectId(ad_id)
                    })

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

                    except:

                        pass

                else:

                    bot.answer_callback_query(
                        call.id,
                        "❌ دسترسی ندارید.",
                        show_alert=True
                    )

    except Exception as e:

        print(f"Callback Error: {e}")


# ----------------- پیام‌های اصلی و منوها -----------------

@bot.message_handler(func=lambda m: True)
def fallback(message):

    user_id = message.from_user.id
    user_id_str = str(user_id)
    text = message.text

    if text == "/cancel" or text == "🔙 انصراف و بازگشت":

        if user_id in user_states:
            del user_states[user_id]

        bot.reply_to(
            message,
            "❌ عملیات لغو شد.",
            reply_markup=reply_main_panel(user_id)
        )

        return

    # بررسی وضعیت‌ها (تبدیل، ثبت سفارش و...)

    if user_id in user_states and isinstance(user_states[user_id], dict):

        state = user_states[user_id].get("state")

        if state == "shop_coin":

            user_states[user_id]["coin"] = text.upper()

            user_states[user_id]["state"] = "shop_amount"

            bot.reply_to(
                message,
                "مقدار مورد نظر را وارد کنید:",
                reply_markup=reply_cancel_panel()
            )

        elif state == "shop_amount":

            user_states[user_id]["amount"] = text

            user_states[user_id]["state"] = "shop_price"

            bot.reply_to(
                message,
                "قیمت پیشنهادی (تومان) برای هر واحد چقدر است؟",
                reply_markup=reply_cancel_panel()
            )

        elif state == "shop_price":

            user_states[user_id]["price"] = text

            user_states[user_id]["state"] = "shop_desc"

            bot.reply_to(
                message,
                "یک توضیح کوتاه (مثلاً روش پرداخت، شرایط) بنویسید:",
                reply_markup=reply_cancel_panel()
            )

        elif state == "shop_desc":

            ad_data = user_states[user_id]

            ad_data.update({
                "desc": text,
                "user_id": user_id_str,
                "username": message.from_user.username or "ندارد",
                "status": "pending",
                "date": datetime.now()
            })

            # بررسی اشتراک کاربر برای پین شدن

            user_db = users_col.find_one({
                "user_id": user_id_str
            })

            is_pinned = False

            if user_db and user_db.get("sub_expiry", 0) > time.time():

                is_pinned = True

            ad_data["is_pinned"] = is_pinned

            result = shop_col.insert_one(ad_data)

            ad_id = str(result.inserted_id)

            type_fa = "فروش" if ad_data['type'] == "sell" else "خرید"

            admin_msg = (
                f"📝 <b>سفارش جدید (در انتظار تایید)</b>\n\n"
                f"نوع: {type_fa}\n"
                f"دارایی: {ad_data['coin']}\n"
                f"مقدار: {ad_data['amount']}\n"
                f"قیمت: {ad_data['price']}\n"
                f"توضیحات: {ad_data['desc']}\n"
                f"یوزرنیم: @{ad_data['username']}\n"
                f"📌 وضعیت پین: {'فعال (اشتراک)' if is_pinned else 'عادی'}"
            )

            markup = types.InlineKeyboardMarkup().add(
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
                reply_markup=markup
            )

            bot.reply_to(
                message,
                "✅ سفارش شما ثبت شد و در انتظار تایید مدیریت است.",
                reply_markup=reply_shop_panel()
            )

            del user_states[user_id]

        elif state == "convert":

            coin_id = user_states[user_id]["coin_id"]

            try:

                amount = float(text)

                if amount <= 0:
                    raise ValueError

                # دریافت نرخ دلار

                usd_rate = get_toman_price()

                # اگر نرخ دلار در دسترس نبود، محاسبه انجام نشود

                if usd_rate <= 0:

                    bot.reply_to(
                        message,
                        "❌ در حال حاضر دریافت نرخ دلار امکان‌پذیر نیست.\n\nلطفاً چند لحظه دیگر دوباره تلاش کنید.",
                        reply_markup=reply_main_panel(user_id)
                    )

                    del user_states[user_id]

                    return

                if coin_id == "usd":

                    total_toman = amount * usd_rate

                    bot.reply_to(
                        message,
                        f"✅ <b>نتیجه تبدیل:</b>\n\n"
                        f"💵 مقدار: <b>{amount:,.2f}</b> دلار\n"
                        f"💶 نرخ دلار: <b>{usd_rate:,.0f} تومان</b>\n"
                        f"➖➖➖➖➖➖➖➖\n"
                        f"💰 معادل تومانی: <b>{total_toman:,.0f} تومان</b>",
                        parse_mode="HTML",
                        reply_markup=reply_main_panel(user_id)
                    )

                    del user_states[user_id]

                    return

                coin_info = COINS[coin_id]

                prices = get_crypto_prices()

                if coin_id in prices:

                    coin_usd = float(prices[coin_id]['price_usd'])

                    total_toman = amount * coin_usd * usd_rate

                    bot.reply_to(
                        message,
                        f"✅ <b>نتیجه تبدیل:</b>\n\n"
                        f"💎 مقدار: <b>{amount:,.4f}</b> {coin_info['fa']}\n"
                        f"💵 قیمت دلاری: <b>${coin_usd:,.4f}</b>\n"
                        f"💶 نرخ دلار: <b>{usd_rate:,.0f} تومان</b>\n"
                        f"➖➖➖➖➖➖➖➖\n"
                        f"💰 معادل تومانی: <b>{total_toman:,.0f} تومان</b>",
                        parse_mode="HTML",
                        reply_markup=reply_main_panel(user_id)
                    )

                else:

                    bot.reply_to(
                        message,
                        "⚠️ قیمت در دسترس نیست.",
                        reply_markup=reply_main_panel(user_id)
                    )

            except ValueError:

                bot.reply_to(
                    message,
                    "❌ لطفاً فقط عدد وارد کنید.",
                    reply_markup=reply_main_panel(user_id)
                )

            del user_states[user_id]

        return

    # ----------------- دکمه‌های منوی اصلی -----------------

    if text == "💰 قیمت لحظه‌ای":

        bot.reply_to(
            message,
            build_price_message(),
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id),
            disable_web_page_preview=True
        )

    elif text == "🔄 به‌روزرسانی":

        last_fetch_time = 0
        last_toman_time = 0

        # دریافت مجدد قیمت‌ها و نرخ دلار

        get_toman_price(force_refresh=True)

        bot.reply_to(
            message,
            build_price_message(),
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id),
            disable_web_page_preview=True
        )

    elif text == "🔥💱 تبدیل لحظه‌ای به تومان 💱🔥":

        bot.reply_to(
            message,
            "💱 <b>مبدل لحظه‌ای</b>\n\nارز مورد نظر را انتخاب کنید:",
            parse_mode="HTML",
            reply_markup=inline_convert_panel()
        )

    elif text == "👤 حساب کاربری من":

        user = users_col.find_one({
            "user_id": user_id_str
        })

        invites = user.get("invites", 0) if user else 0

        ads_count = shop_col.count_documents({
            "user_id": user_id_str
        })

        sub_status = (
            "✅ فعال"
            if user and user.get("sub_expiry", 0) > time.time()
            else "❌ غیرفعال"
        )

        profile_text = (
            f"👤 <b>پروفایل کاربری شما</b>\n\n"
            f"🆔 آیدی: <code>{user_id}</code>\n"
            f"📛 نام: {message.from_user.first_name}\n"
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

    # ----------------- بخش فروشگاه -----------------

    elif text == "🏪 فروشگاه تستون":

        shop_text = (
            "🏪 <b>به فروشگاه تستون خوش آمدید!</b>\n\n"
            "در اینجا می‌توانید ارزهای دیجیتال، تتر و حتی <b>استارز تلگرام</b> را با بهترین قیمت خرید و فروش کنید.\n\n"
            "💡 <b>چطور کار می‌کند؟</b>\n"
            "شما سفارش خرید یا فروش خود را ثبت می‌کنید. پس از تایید مدیریت، سفارش شما در لیست نمایش داده می‌شود تا سایر کاربران آن را ببینند و با شما معامله کنند.\n\n"
            "📌 <b>قابلیت ویژه (پین کردن):</b>\n"
            "با خرید اشتراک پین (20 استارز)، تمام سفارش‌های شما همیشه در بالای لیست قرار می‌گیرند تا دیده‌شدن شما چند برابر شود!\n\n"
            "از منوی زیر انتخاب کنید:"
        )

        bot.reply_to(
            message,
            shop_text,
            parse_mode="HTML",
            reply_markup=reply_shop_panel()
        )

    elif text == "💰 فروش ارز" or text == "🛒 خرید ارز":

        ad_type = "sell" if text == "💰 فروش ارز" else "buy"

        user_states[user_id] = {
            "state": "shop_coin",
            "type": ad_type
        }

        bot.reply_to(
            message,
            "نام دارایی مورد نظر را بنویسید (مثلاً: USDT، BTC، TON، یا <b>استارز</b>):",
            parse_mode="HTML",
            reply_markup=reply_cancel_panel()
        )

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
            description="با خرید این اشتراک، تمام سفارش‌های شما در بالای فروشگاه قرار می‌گیرد.",
            invoice_payload="pin_sub_payload",
            provider_token="",
            currency="XTR",
            prices=prices
        )

    elif text == "📋 لیست سفارش‌ها" or text == "📂 سفارش‌های من":

        if text == "📂 سفارش‌های من":

            query = {
                "user_id": user_id_str
            }

        else:

            query = {
                "status": "approved"
            }

        # مرتب‌سازی: اول پین شده‌ها، بعد تاریخ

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

            if text == "📋 لیست سفارش‌ها":

                bot.reply_to(
                    message,
                    "📋 <b>لیست سفارش‌های فروشگاه:</b>",
                    reply_markup=reply_shop_panel()
                )

            else:

                bot.reply_to(
                    message,
                    "📂 <b>سفارش‌های شما:</b>",
                    reply_markup=reply_shop_panel()
                )

            for ad in ads:

                type_fa = "🟢 خرید" if ad['type'] == "buy" else "🔴 فروش"

                pin_tag = (
                    "📌 <b>[پین شده]</b>\n"
                    if ad.get("is_pinned")
                    else ""
                )

                ad_text = (
                    f"{pin_tag}"
                    f"{type_fa} | <b>{ad['coin']}</b>\n"
                    f"💰 مقدار: {ad['amount']} | قیمت: {ad['price']} تومان\n"
                    f"📝 توضیحات: {ad['desc']}\n"
                    f"👤 ثبت‌کننده: @{ad.get('username', 'ندارد')}"
                )

                markup = types.InlineKeyboardMarkup()

                if ad['user_id'] == user_id_str or str(user_id) == str(ADMIN_USER_ID):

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

    # ----------------- بخش‌های دیگر -----------------

    elif text == "🎁 جایزه":

        user = users_col.find_one({
            "user_id": user_id_str
        })

        invites = user.get("invites", 0) if user else 0

        try:

            bot_info_username = bot.get_me().username

        except:

            bot_info_username = ""

        ref_link = f"https://t.me/{bot_info_username}?start={user_id}"

        to_next = (
            5 - (invites % 5)
            if invites % 5 != 0
            else 5
        )

        ref_text = (
            f"🎁 <b>دعوت از دوستان</b>\n\n"
            f"👥 دعوت موفق: <b>{invites}</b>\n"
            f"🎯 تا جایزه بعدی: <b>{to_next}</b> نفر\n\n"
            f"با دعوت ۵ نفر، توکن تبلیغات رایگان بگیرید!\n\n"
            f"🔗 <code>{ref_link}</code>"
        )

        bot.reply_to(
            message,
            ref_text,
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )

    elif text == "📊 Market Index":

        try:

            res = requests.get(
                "https://api.alternative.me/fng/",
                timeout=5
            ).json()

            val = res['data'][0]['value']

            classification = res['data'][0]['value_classification']

            fa_class = {
                "Extreme Fear": "ترس شدید",
                "Fear": "ترس",
                "Neutral": "خنثی",
                "Greed": "طمع",
                "Extreme Greed": "طمع شدید"
            }.get(classification, classification)

            bot.reply_to(
                message,
                f"📊 <b>Market Index</b>\n\nمقدار: <b>{val}</b> از ۱۰۰\nوضعیت: <b>{fa_class}</b>",
                parse_mode="HTML",
                reply_markup=reply_main_panel(user_id)
            )

        except:

            bot.reply_to(
                message,
                "❌ خطا در دریافت شاخص بازار",
                reply_markup=reply_main_panel(user_id)
            )

    elif text == "📜 قوانین":

        rules = (
            "📜 <b>قوانین ربات تستون</b>\n\n"
            "1- ربات هر 1 دقیقه آپدیت می‌شود 🔁\n\n"
            "2- مدیریت هیچ مسئولیتی در قبال ترید شما ندارد 🔴\n\n"
            "3- در فروشگاه، مسئولیت معامله با خود شماست. کلاهبرداری = مسدودی 🚫\n\n"
            "4- تیم تستون بات هیچگونه مسئولیتی در قبال معاملات شما ندارد ⚠️\n\n"
            "5- بعد از خرید یا فروش، سفارش خود را بردارید 🗑\n\n"
            "6- سفارش شما نیاز به تأیید مدیریت دارد ✅"
        )

        bot.reply_to(
            message,
            rules,
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )

    elif text == "📖 راهنما":

        guide_text = (
            "📖 <b>راهنمای جامع ربات تستون</b>\n\n"
            "🔹 <b>قیمت لحظه‌ای:</b> مشاهده قیمت ۱۱ ارز دیجیتال برتر، نرخ لحظه‌ای دلار.\n\n"
            "🔹 <b>تبدیل:</b> محاسبه دقیق ارزش هر ارز دیجیتال یا دلار به تومان.\n\n"
            "🔹 <b>فروشگاه تستون:</b> ثبت سفارش خرید/فروش ارز و استارز. با خرید اشتراک پین، سفارش‌هایتان همیشه بالا می‌ماند.\n\n"
            "🔹 <b>جایزه:</b> با دعوت از دوستان، پس از هر ۵ نفر، توکن تبلیغات رایگان بگیرید."
        )

        bot.reply_to(
            message,
            guide_text,
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )

    elif text == "📞 پشتیبانی":

        bot.reply_to(
            message,
            f"📞 <b>ارتباط با پشتیبانی</b>\n\nبرای ارتباط با پشتیبانی لطفاً با آیدی زیر ارتباط برقرار کنید .\n\n👤 @{ADMIN_USERNAME}",
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )

    elif text == "📢 تبلیغات":

        bot.reply_to(
            message,
            f"📢 <b>تبلیغات</b>\n\nبرای ثبت تبلیغ در ربات با آیدی زیر در پی وی ارتباط برقرار کنید.\n\n👤 @{ADMIN_USERNAME}",
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )

    # ----------------- بخش مدیریت -----------------

    elif text == "📊 آمار کاربران" and str(user_id) == str(ADMIN_USER_ID):

        total_users = len(list(users_col.find({})))

        total_invites = sum(
            u.get("invites", 0)
            for u in users_col.find({})
        )

        total_tokens = len(list(db['tokens'].find({})))

        stats_text = (
            f"📊 <b>آمار کاربران ربات</b>\n\n"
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

    elif text == "📣 ارسال پیام همگانی" and str(user_id) == str(ADMIN_USER_ID):

        user_states[user_id] = 'waiting_for_broadcast'

        bot.reply_to(
            message,
            "📣 <b>ارسال پیام همگانی</b>\n\nلطفاً پیام خود را ارسال کنید.\n\n⚠️ برای انصراف دستور /cancel را بزنید.",
            parse_mode="HTML",
            reply_markup=reply_cancel_panel()
        )

    elif user_id in user_states and user_states[user_id] == 'waiting_for_broadcast' and str(user_id) == str(ADMIN_USER_ID):

        bot.reply_to(
            message,
            "⏳ در حال ارسال پیام... لطفاً صبر کنید."
        )

        success = 0
        failed = 0

        for u in list(users_col.find({})):

            try:

                target_id = int(u['user_id'])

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
            f"✅ <b>پایان ارسال!</b>\n\n📬 موفق: {success}\n🚫 ناموفق: {failed}",
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )

        del user_states[user_id]

    elif text == "🔙 برگشت به منو":

        if user_id in user_states:
            del user_states[user_id]

        bot.reply_to(
            message,
            "📋 منوی اصلی:",
            reply_markup=reply_main_panel(user_id)
        )

    elif not is_user_member(user_id):

        send_join_warning(message.chat.id)


# =====================================================
# اجرای ربات
# =====================================================

if __name__ == '__main__':

    keep_alive()

    threading.Thread(
        target=auto_post_prices,
        daemon=True
    ).start()

    print("✅ ربات با موفقیت روشن شد...")

    bot.infinity_polling()
