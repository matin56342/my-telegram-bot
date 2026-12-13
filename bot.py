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
import inspect
from html import escape
from urllib.parse import urlparse
from types import SimpleNamespace
from pymongo import MongoClient
from bson.objectid import ObjectId

TOKEN = os.environ.get("TELEGRAM_TOKEN")
if not TOKEN:
    raise RuntimeError("متغیر TELEGRAM_TOKEN تنظیم نشده است.")

bot = telebot.TeleBot(TOKEN)

MONGO_URI = os.environ.get("MONGO_URI")
if not MONGO_URI:
    raise RuntimeError("متغیر MONGO_URI تنظیم نشده است.")

REQUIRED_CHANNELS = ("@testhon_arz", "@testhonNFT")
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
    price_ad_col = db['settings']  # تنظیمات تبلیغات
    sponsor_col = db['sponsors']  # درخواست‌ها و اسپانسرهای کانال ارز
    print("✅ اتصال به دیتابیس با موفقیت انجام شد.")
except Exception as e:
    raise RuntimeError(f"خطا در اتصال به دیتابیس: {e}")

CACHE_DURATION = 60
cached_data = None
last_fetch_time = 0
cached_toman_rate = 0
last_toman_time = 0
last_toman_source = ""
user_states = {}
pending_price_ad_text = {}
SPONSOR_PRICE_STARS = 10
SPONSOR_DURATION_SECONDS = 3 * 24 * 60 * 60


# =====================================================
# ابزارهای عمومی
# =====================================================

def safe_text(value):
    return escape(str(value if value is not None else ""))


def user_has_pin(user_id_str):
    user = users_col.find_one({"user_id": str(user_id_str)})
    return bool(user and user.get("sub_expiry", 0) > time.time())


def is_crypto_ad_query(base=None):
    query = dict(base or {})
    query["$or"] = [
        {"category": "crypto"},
        {"category": {"$exists": False}},
        {"category": None}
    ]
    return query


def is_user_member(user_id):
    """برای باز شدن ربات، عضویت کاربر در هر دو کانال الزامی است."""
    allowed_statuses = ("member", "administrator", "creator")

    for channel_username in REQUIRED_CHANNELS:
        try:
            member = bot.get_chat_member(channel_username, user_id)
            if member.status not in allowed_statuses:
                return False
        except Exception as e:
            print(f"⚠️ خطا در بررسی عضویت {channel_username}: {e}")
            return False

    return True


def send_join_warning(chat_id):
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(
        colored_button(
            "📢 عضویت در کانال تستون ارز",
            url="https://t.me/testhon_arz"
        ),
        colored_button(
            "📢 عضویت در کانال تستون NFT",
            url="https://t.me/testhonNFT"
        ),
        colored_button(
            "✅ عضو شدم",
            callback_data="check_join"
        )
    )
    bot.send_message(
        chat_id,
        "⚠️ برای استفاده از ربات، ابتدا در هر دو کانال زیر عضو شوید و سپس «عضو شدم» را بزنید.",
        reply_markup=markup
    )


# =====================================================
# دریافت قیمت ارزهای دیجیتال
# =====================================================

def get_crypto_prices():
    global cached_data, last_fetch_time
    current_time = time.time()

    if cached_data and current_time - last_fetch_time < CACHE_DURATION:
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
# دریافت نرخ دلار به تومان
# =====================================================

def get_toman_price(force_refresh=False):
    """دریافت نرخ دلار بازار آزاد تهران؛ ابتدا NerkhAra و سپس والکس و نوبیتکس.

    در صورت قطع همه منابع، آخرین نرخ موفق حفظ می‌شود و زمان دریافت آن
    تغییر نمی‌کند تا در پیام ربات به‌عنوان نرخ قدیمی مشخص شود.
    """
    global cached_toman_rate, last_toman_time, last_toman_source

    now = time.time()
    if (not force_refresh and cached_toman_rate > 0
            and now - last_toman_time < CACHE_DURATION):
        return cached_toman_rate

    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; TesthonBot/1.0)",
        "Accept": "application/json",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache"
    }

    # منبع اول: NerkhAra؛ نرخ دلار بازار آزاد تهران، واحد IRT یعنی تومان.
    try:
        url = "https://nerkhara.com/api/v1/latest/usd.json"
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
        payload = response.json()
        item = payload.get("item") or {}
        rate_value = item.get("price")

        if rate_value is not None:
            rate = float(rate_value)
            if (1000 < rate < 10000000
                    and item.get("unit") == "IRT"
                    and not item.get("stale", True)):
                cached_toman_rate = rate
                last_toman_time = time.time()
                last_toman_source = "NerkhAra (بازار آزاد تهران)"
                print(f"✅ نرخ دلار بازار آزاد از NerkhAra: {rate:,.0f} تومان")
                return rate

        print("⚠️ نرخ NerkhAra قدیمی یا نامعتبر است.")
    except Exception as e:
        print(f"❌ خطای NerkhAra در دریافت نرخ دلار: {type(e).__name__}: {e}")

    # منبع دوم: والکس؛ نماد USDTTMN بر حسب تومان.
    try:
        url = "https://api.wallex.ir/v1/otc/markets"
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
        payload = response.json()
        result = payload.get("result") or {}
        symbols = result.get("symbols") or {}
        market = symbols.get("USDTTMN") or result.get("USDTTMN")

        if market is None and isinstance(symbols, list):
            market = next((x for x in symbols if x.get("symbol") == "USDTTMN"), None)
        if market is None and isinstance(result, list):
            market = next((x for x in result if x.get("symbol") == "USDTTMN"), None)

        stats = (market or {}).get("stats") or {}
        rate_value = stats.get("lastPrice") or (market or {}).get("lastPrice")

        if rate_value is not None:
            rate = float(rate_value)
            if 1000 < rate < 10000000:
                cached_toman_rate = rate
                last_toman_time = time.time()
                last_toman_source = "Wallex (USDT)"
                print(f"✅ نرخ تتر از والکس: {rate:,.0f} تومان")
                return rate

        print("⚠️ نرخ معتبر USDTTMN در پاسخ والکس پیدا نشد.")
    except Exception as e:
        print(f"❌ خطای والکس در دریافت نرخ دلار: {type(e).__name__}: {e}")

    # منبع سوم: نوبیتکس؛ قیمت USDTIRT ریالی است و به تومان تبدیل می‌شود.
    try:
        url = "https://apiv2.nobitex.ir/v3/orderbook/USDTIRT"
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
        payload = response.json()

        if payload.get("status") not in (None, "ok"):
            raise ValueError(f"وضعیت پاسخ نوبیتکس: {payload.get('status')}")

        rate_value = payload.get("lastTradePrice")
        if rate_value is None:
            bids = payload.get("bids") or []
            asks = payload.get("asks") or []
            if bids and asks:
                rate_value = (float(bids[0][0]) + float(asks[0][0])) / 2

        if rate_value is not None:
            rate = float(rate_value) / 10.0
            if 1000 < rate < 10000000:
                cached_toman_rate = rate
                last_toman_time = time.time()
                last_toman_source = "Nobitex (USDT)"
                print(f"✅ نرخ تتر از نوبیتکس: {rate:,.0f} تومان")
                return rate

        print("⚠️ قیمت USDTIRT در پاسخ نوبیتکس معتبر نبود.")
    except Exception as e:
        print(f"❌ خطای نوبیتکس در دریافت نرخ دلار: {type(e).__name__}: {e}")

    # اگر همه منابع قطع بودند، نرخ قبلی را بدون تغییر زمان دریافت برگردان.
    if cached_toman_rate > 0:
        age = int(time.time() - last_toman_time) if last_toman_time else -1
        print(f"⚠️ همه منابع ناموفق بودند؛ نرخ ذخیره‌شده نمایش داده می‌شود. سن نرخ: {age} ثانیه")
        return cached_toman_rate

    print("❌ دریافت نرخ دلار از تمام منابع ناموفق بود و نرخ ذخیره‌شده‌ای وجود ندارد.")
    return 0


def active_sponsors():
    now = datetime.now()
    sponsor_col.update_many(
        {"status": "approved", "expires_at": {"$lte": now}},
        {"$set": {"status": "expired"}}
    )
    return list(sponsor_col.find({"status": "approved", "expires_at": {"$gt": now}}))


def choose_sponsor():
    sponsors = active_sponsors()
    if not sponsors:
        return None
    last_id_doc = price_ad_col.find_one({"_id": "last_sponsor_rotation"}) or {}
    last_id = last_id_doc.get("sponsor_id")
    choices = [item for item in sponsors if str(item.get("_id")) != str(last_id)]
    if not choices:
        choices = sponsors
    chosen = random.choice(choices)
    price_ad_col.update_one(
        {"_id": "last_sponsor_rotation"},
        {"$set": {"sponsor_id": str(chosen["_id"])}}, upsert=True
    )
    return chosen


def send_sponsor_review_to_admin(sponsor):
    markup = types.InlineKeyboardMarkup(row_width=2)
    sid = str(sponsor["_id"])
    markup.add(
        colored_button("✅ تأیید اسپانسر", callback_data=f"sponsor_approve_{sid}"),
        colored_button("❌ رد اسپانسر", callback_data=f"sponsor_reject_{sid}")
    )
    bot.send_message(
        ADMIN_USER_ID,
        "📥 <b>درخواست اسپانسری جدید</b>\n\n"
        f"👤 کاربر: <code>{safe_text(sponsor.get('user_id'))}</code>\n"
        f"📝 متن تبلیغ: <b>{safe_text(sponsor.get('text'))}</b>\n"
        f"🔗 لینک: {safe_text(sponsor.get('link'))}\n"
        "💳 پرداخت: ۱۰ استارز | مدت پس از تأیید: ۳ روز",
        parse_mode="HTML", reply_markup=markup, disable_web_page_preview=True
    )


# =====================================================
# ساخت پیام قیمت لحظه‌ای
# =====================================================

def build_price_message():
    global last_fetch_time, BOT_USERNAME
    data = get_crypto_prices()
    usd_rate = get_toman_price(force_refresh=True)

    message = f"📊 <b>قیمت لحظه‌ای {len(COINS)} ارز دیجیتال برتر (دلار)</b>\n\n"

    for coin_id, info in COINS.items():
        if coin_id in data:
            item = data[coin_id]
            try:
                price = float(item['price_usd']) if item['price_usd'] else 0.0
                change = float(item['percent_change_24h']) if item['percent_change_24h'] else 0.0
                market_cap = float(item['market_cap_usd']) if item['market_cap_usd'] else 0.0
            except Exception:
                price, change, market_cap = 0.0, 0.0, 0.0

            if change > 0:
                change_icon, sign = "🟢", "+"
            elif change < 0:
                change_icon, sign = "🔴", ""
            else:
                change_icon, sign = "⚪", ""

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
        message += f"💵 <b>دلار/تتر</b> | {usd_rate:,.0f} تومان\n"
        if last_toman_time:
            rate_age = int(time.time() - last_toman_time)
            message += f"🔎 <i>منبع: {safe_text(last_toman_source or 'نامشخص')} | سن نرخ: {rate_age} ثانیه</i>\n"
        if not last_toman_time or time.time() - last_toman_time > CACHE_DURATION:
            message += "⚠️ <i>دریافت نرخ تازه ناموفق بود؛ نرخ قبلی نمایش داده شده است.</i>\n"
    else:
        message += "💵 <b>دلار آمریکا</b> | ❌ دریافت ناموفق\n"

    message += "🥇 <b>طلای ۱۸ عیار (گرم)</b> | \n"
    message += "➖➖➖➖➖➖➖➖\n\n"
    time_str = (
        datetime.fromtimestamp(last_fetch_time).strftime('%H:%M:%S')
        if last_fetch_time > 0 else "نامشخص"
    )
    message += f"🕒 <i>آخرین بروزرسانی: {time_str}</i>\n"
    message += "🌐 <i>قیمت ارزهای دیجیتال: CoinLore | نرخ دلار: NerkhAra، Wallex، Nobitex (به‌ترتیب اولویت)</i>"

    if BOT_USERNAME:
        message += (
            f"\n\n👉 <a href='https://t.me/{BOT_USERNAME}'>"
            f"<b>ورود به ربات</b></a>"
        )

    # نمایش یک اسپانسر فعال در هر پیام قیمت؛ ترتیب متن و لینک ثابت و خواناست.
    try:
        sponsor = choose_sponsor()
        if sponsor:
            sponsor_text = (sponsor.get("text") or "").strip()
            sponsor_link = (sponsor.get("link") or "").strip()
            message += "\n\n<b>اسپانسر 🔻🔻🔻🔻🔻</b>\n\n"
            message += f"<b>{escape(sponsor_text)}</b>"
            if sponsor_link:
                message += f"\n\n<b><a href=\"{escape(sponsor_link, quote=True)}\">{escape(sponsor_link)}</a></b>"
        else:
            # تبلیغ قدیمی مدیریت تا وقتی اسپانسر پرداختی فعال نشده، حفظ می‌شود.
            legacy = price_ad_col.find_one({"_id": "price_list_ad"}) or {}
            old_text = (legacy.get("text") or "").strip()
            old_link = (legacy.get("link") or "").strip()
            if old_text:
                message += "\n\n<b>اسپانسر 🔻🔻🔻🔻🔻</b>\n\n"
                message += f"<b>{escape(old_text)}</b>"
                if old_link:
                    message += f"\n\n<b><a href=\"{escape(old_link, quote=True)}\">{escape(old_link)}</a></b>"
    except Exception as ad_error:
        print(f"⚠️ خطا در خواندن اسپانسرها: {ad_error}")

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
            except Exception:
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
    except Exception:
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


# =====================================================
# کیبوردها
# =====================================================

def colored_button(text, *args, **kwargs):
    """ساخت دکمه شیشه‌ای رنگی؛ در صورت پشتیبانی نسخه کتابخانه."""
    label = str(text)
    if any(word in label for word in ("تأیید", "عضو شدم", "ارتباط با فروشنده", "ثبت")):
        style = "success"
    elif any(word in label for word in ("رد", "حذف", "برداشتن", "انصراف", "لغو")):
        style = "danger"
    else:
        style = "primary"
    try:
        parameters = inspect.signature(types.InlineKeyboardButton.__init__).parameters
        supports_style = "style" in parameters or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in parameters.values()
        )
    except (TypeError, ValueError):
        supports_style = False
    if supports_style and "style" not in kwargs:
        kwargs["style"] = style
    try:
        return types.InlineKeyboardButton(text, *args, **kwargs)
    except (TypeError, ValueError):
        kwargs.pop("style", None)
        return types.InlineKeyboardButton(text, *args, **kwargs)


_MENU_CALLBACK_TEXT = {}


def _inline_text_panel(rows):
    """ساخت دکمه‌های شیشه‌ای زیر پیام با شناسه کوتاه callback."""
    markup = types.InlineKeyboardMarkup(row_width=2)
    for row in rows:
        buttons = []
        for label in row:
            callback_key = str(len(_MENU_CALLBACK_TEXT))
            _MENU_CALLBACK_TEXT[callback_key] = label
            buttons.append(colored_button(
                label, callback_data="menu:" + callback_key
            ))
        markup.row(*buttons)
    return markup


def reply_main_panel(user_id):
    rows = [
        ["💰 قیمت لحظه‌ای", "🔄 به‌روزرسانی"],
        ["👤 حساب کاربری من", "🏪 فروشگاه تستون"],
        ["🎁 جایزه", "📊 Market Index"],
        ["📜 قوانین", "📖 راهنما"],
        ["📞 پشتیبانی", "📢 تبلیغات"],
        ["🔥💱 تبدیل لحظه‌ای به تومان 💱🔥"]
    ]
    if str(user_id) == str(ADMIN_USER_ID):
        rows.append(["📣 ارسال پیام همگانی", "📊 آمار کاربران"])
        rows.append(["✏️ تبلیغ انتهای لیست قیمت", "📥 صندوق اسپانسرها"])
    return _inline_text_panel(rows)


def reply_shop_panel():
    return _inline_text_panel([
        ["🪙 فروشگاه ارز", "🎁 فروشگاه NFT"],
        ["🔙 برگشت به منو"]
    ])


def reply_currency_shop_panel():
    return _inline_text_panel([
        ["💰 فروش ارز", "🛒 خرید ارز"],
        ["📋 لیست آگهی‌های ارز", "📂 آگهی‌های ارز من"],
        ["⭐ خرید اشتراک پین (20 استارز)"],
        ["🔙 برگشت به فروشگاه"]
    ])


def reply_nft_shop_panel():
    return _inline_text_panel([
        ["➕ فروش NFT"],
        ["🖼 لیست آگهی‌های NFT", "📂 آگهی‌های NFT من"],
        ["⭐ خرید اشتراک پین (20 استارز)"],
        ["🔙 برگشت به فروشگاه"]
    ])


def reply_cancel_panel():
    return _inline_text_panel([["🔙 انصراف و بازگشت"]])


def inline_convert_panel():
    markup = types.InlineKeyboardMarkup(row_width=2)
    for coin_id, info in COINS.items():
        markup.add(colored_button(
            f"{info['fa']} ({info['sym']})",
            callback_data=f"conv_{coin_id}"
        ))
    markup.add(colored_button(
        "دلار آمریکا (USD)",
        callback_data="conv_usd"
    ))
    markup.add(colored_button(
        "🔙 برگشت",
        callback_data="back_to_main_inline"
    ))
    return markup


# =====================================================
# پرداخت اشتراک پین با تلگرام استارز
# =====================================================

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
    payment = message.successful_payment
    payload = payment.invoice_payload or ""
    if payload.startswith("sponsor_channel:"):
        try:
            paid_amount = int(payment.total_amount)
            if payment.currency != "XTR" or paid_amount != SPONSOR_PRICE_STARS:
                bot.reply_to(message, "❌ اطلاعات پرداخت اسپانسری معتبر نیست. با مدیریت تماس بگیرید.")
                return
            sponsor_col.insert_one({
                "user_id": user_id_str,
                "username": message.from_user.username or "ندارد",
                "status": "awaiting_text",
                "paid_stars": paid_amount,
                "telegram_charge_id": payment.telegram_payment_charge_id,
                "created_at": datetime.now()
            })
            user_states[message.from_user.id] = "sponsor_text"
            bot.reply_to(message, "✅ پرداخت ۱۰ استارز ثبت شد.\n\nحالا متن تبلیغ را در یک پیام بفرست؛ متن چندخطی هم پذیرفته می‌شود.", reply_markup=reply_cancel_panel())
        except Exception as payment_error:
            print(f"Sponsor payment handling error: {payment_error}")
            bot.reply_to(message, "پرداخت دریافت شد، اما ثبت درخواست با خطا روبه‌رو شد. لطفاً با مدیریت تماس بگیرید.")
        return
    expiry = time.time() + (30 * 24 * 60 * 60)
    users_col.update_one(
        {"user_id": user_id_str},
        {"$set": {"sub_expiry": expiry}},
        upsert=True
    )
    bot.reply_to(
        message,
        "🎉 <b>تبریک!</b>\n\nاشتراک پین شما برای ۳۰ روز فعال شد. آگهی‌های ارز و NFT شما با فعال بودن اشتراک، در ابتدای فهرست نمایش داده می‌شوند.",
        parse_mode="HTML",
        reply_markup=reply_shop_panel()
    )


# =====================================================
# شروع و عضویت کانال
# =====================================================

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
        args = (message.text or "").split()
        if len(args) > 1:
            referrer_id = args[1]
            if referrer_id != user_id_str:
                ref_user = users_col.find_one({"user_id": referrer_id})
                if ref_user:
                    new_user["invited_by"] = referrer_id
                    users_col.update_one(
                        {"user_id": referrer_id},
                        {"$inc": {"invites": 1}}
                    )
                    if (ref_user.get("invites", 0) + 1) % 5 == 0:
                        token_link = "TOKEN-" + ''.join(
                            random.choices(string.ascii_uppercase + string.digits, k=6)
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
                        except Exception:
                            pass
        users_col.insert_one(new_user)

    if not is_user_member(user_id):
        send_join_warning(message.chat.id)
        return

    welcome_caption = (
        f"سلام {safe_text(message.from_user.first_name)} عزیز! 👋\n\n"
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
    except Exception:
        bot.send_message(
            message.chat.id,
            welcome_caption,
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )


# =====================================================
# کال‌بک‌ها
# =====================================================

@bot.callback_query_handler(func=lambda call: True)
def callback(call):
    global last_fetch_time, last_toman_time
    user_id = call.from_user.id
    user_id_str = str(user_id)

    if call.data.startswith("menu:"):
        callback_key = call.data.split(":", 1)[1]
        selected_text = _MENU_CALLBACK_TEXT.get(callback_key)
        if selected_text is None:
            bot.answer_callback_query(call.id, "این دکمه منقضی شده؛ منو را دوباره باز کنید.")
            return
        admin_only_buttons = {
            "📣 ارسال پیام همگانی",
            "📊 آمار کاربران",
            "✏️ تبلیغ انتهای لیست قیمت",
            "📥 صندوق اسپانسرها",
        }
        if selected_text in admin_only_buttons and str(user_id) != str(ADMIN_USER_ID):
            bot.answer_callback_query(call.id, "⛔ این گزینه فقط برای مدیریت کانال فعال است.", show_alert=True)
            return
        try:
            bot.answer_callback_query(call.id)
        except Exception:
            pass
        synthetic_message = SimpleNamespace(
            from_user=call.from_user,
            chat=call.message.chat,
            message_id=call.message.message_id,
            text=selected_text
        )
        fallback(synthetic_message)
        return

    if call.data == "check_join":
        if is_user_member(user_id):
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            # call.message.from_user شناسه ربات است؛ کاربر واقعی call.from_user است.
            welcome_caption = (
                f"سلام {safe_text(call.from_user.first_name)} عزیز! 👋\n\n"
                "به دنیای <b>تستون</b> خوش آمدی! 🚀\n"
                "از منوی پایین صفحه استفاده کن:"
            )
            try:
                bot.send_photo(
                    chat_id=call.message.chat.id,
                    photo=WELCOME_IMAGE_URL,
                    caption=welcome_caption,
                    parse_mode="HTML",
                    reply_markup=reply_main_panel(user_id)
                )
            except Exception:
                bot.send_message(
                    call.message.chat.id,
                    welcome_caption,
                    parse_mode="HTML",
                    reply_markup=reply_main_panel(user_id)
                )
        else:
            bot.answer_callback_query(
                call.id, "❌ شما هنوز عضو نشده‌اید!", show_alert=True
            )
        return

    if not is_user_member(user_id):
        bot.answer_callback_query(
            call.id, "⚠️ ابتدا در کانال عضو شوید.", show_alert=True
        )
        return

    try:
        if call.data == "back_to_main_inline":
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            bot.send_message(
                call.message.chat.id,
                "📋 منوی اصلی:",
                reply_markup=reply_main_panel(user_id)
            )

        elif call.data == "promo_channel":
            bot.answer_callback_query(call.id)
            bot.send_invoice(
                call.message.chat.id,
                title="اسپانسری کانال ارز",
                description="نمایش تبلیغ در انتهای لیست قیمت کانال ارز به مدت ۳ روز پس از تأیید مدیریت.",
                invoice_payload=f"sponsor_channel:{user_id}:{int(time.time())}",
                provider_token="", currency="XTR",
                prices=[types.LabeledPrice(label="اسپانسری ۳ روزه", amount=SPONSOR_PRICE_STARS)]
            )

        elif call.data == "promo_main":
            bot.answer_callback_query(call.id)
            bot.send_message(call.message.chat.id, "جهت هماهنگی اسپانسری ربات به آیدی زیر پیام دهید:\n\n<b>@spider_ff1</b>", parse_mode="HTML")

        elif call.data.startswith("sponsor_approve_") or call.data.startswith("sponsor_reject_"):
            if str(user_id) != str(ADMIN_USER_ID):
                bot.answer_callback_query(call.id, "فقط مدیریت دسترسی دارد.", show_alert=True)
                return
            approve = call.data.startswith("sponsor_approve_")
            sponsor_id = call.data.split("sponsor_approve_", 1)[1] if approve else call.data.split("sponsor_reject_", 1)[1]
            try:
                sponsor = sponsor_col.find_one({"_id": ObjectId(sponsor_id), "status": "pending"})
            except Exception:
                sponsor = None
            if not sponsor:
                bot.answer_callback_query(call.id, "درخواست پیدا نشد یا قبلاً بررسی شده است.", show_alert=True)
                return
            if approve:
                now = datetime.now()
                sponsor_col.update_one({"_id": ObjectId(sponsor_id)}, {"$set": {"status": "approved", "approved_at": now, "expires_at": datetime.fromtimestamp(time.time() + SPONSOR_DURATION_SECONDS)}})
                result = "تأیید شد؛ تا ۳ روز در چرخش تبلیغات قرار گرفت."
                user_note = "تبلیغ اسپانسری شما تأیید شد و به مدت ۳ روز در چرخش لیست قیمت قرار گرفت."
            else:
                sponsor_col.update_one({"_id": ObjectId(sponsor_id)}, {"$set": {"status": "rejected", "rejected_at": datetime.now()}})
                result = "رد شد."
                user_note = "درخواست اسپانسری شما توسط مدیریت تأیید نشد. برای پیگیری با @spider_ff1 تماس بگیرید."
            bot.edit_message_text(result, chat_id=call.message.chat.id, message_id=call.message.message_id)
            try:
                bot.send_message(int(sponsor["user_id"]), user_note)
            except Exception:
                pass
            bot.answer_callback_query(call.id, "انجام شد.")

        elif call.data == "promo_inbox":
            if str(user_id) != str(ADMIN_USER_ID):
                bot.answer_callback_query(call.id, "فقط مدیریت دسترسی دارد.", show_alert=True)
                return
            pending = list(sponsor_col.find({"status": "pending"}).sort("created_at", 1).limit(20))
            bot.answer_callback_query(call.id)
            if not pending:
                bot.send_message(call.message.chat.id, "📥 صندوق اسپانسرها خالی است.")
            else:
                for item in pending:
                    send_sponsor_review_to_admin(item)

        elif call.data.startswith("conv_"):
            coin_id = call.data.split("_", 1)[1]
            if coin_id == "usd":
                title = "💱 <b>تبدیل دلار آمریکا</b>\n\nمقدار دلار را بنویسید (مثلاً: 100):"
            else:
                coin_info = COINS.get(coin_id)
                if not coin_info:
                    bot.answer_callback_query(call.id, "ارز نامعتبر است.")
                    return
                title = f"💱 <b>تبدیل {coin_info['fa']}</b>\n\nمقدار را بنویسید (مثلاً: 8):"
            user_states[user_id] = {"state": "convert", "coin_id": coin_id}
            bot.edit_message_text(
                title,
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                parse_mode="HTML"
            )

        elif call.data.startswith(("approve_ad_", "reject_ad_", "approve_nft_", "reject_nft_")):
            if str(user_id) != str(ADMIN_USER_ID):
                bot.answer_callback_query(call.id, "دسترسی ندارید.", show_alert=True)
                return

            action, kind, ad_id = call.data.split("_", 2)
            ad = shop_col.find_one({"_id": ObjectId(ad_id)})
            if not ad:
                bot.answer_callback_query(call.id, "آگهی پیدا نشد.", show_alert=True)
                return

            status = "approved" if action == "approve" else "rejected"
            shop_col.update_one(
                {"_id": ObjectId(ad_id)},
                {"$set": {"status": status}}
            )
            bot.edit_message_text(
                "✅ آگهی تأیید شد." if status == "approved" else "❌ آگهی رد شد.",
                chat_id=call.message.chat.id,
                message_id=call.message.message_id
            )
            try:
                if status == "approved":
                    notice = "✅ آگهی شما تأیید و در فروشگاه منتشر شد."
                else:
                    notice = "❌ آگهی شما توسط مدیریت تأیید نشد."
                bot.send_message(
                    int(ad["user_id"]),
                    notice,
                    reply_markup=reply_nft_shop_panel() if ad.get("category") == "nft" else reply_currency_shop_panel()
                )
            except Exception:
                pass

        elif call.data.startswith("del_ad_") or call.data.startswith("del_nft_"):
            ad_id = call.data.split("_", 2)[2]
            ad = shop_col.find_one({"_id": ObjectId(ad_id)})
            if ad:
                if ad.get("user_id") == user_id_str or str(user_id) == str(ADMIN_USER_ID):
                    shop_col.delete_one({"_id": ObjectId(ad_id)})
                    bot.answer_callback_query(
                        call.id, "✅ آگهی با موفقیت حذف شد.", show_alert=True
                    )
                    try:
                        bot.delete_message(call.message.chat.id, call.message.message_id)
                    except Exception:
                        pass
                else:
                    bot.answer_callback_query(
                        call.id, "❌ دسترسی ندارید.", show_alert=True
                    )

        elif call.data.startswith("contact_nft_"):
            ad_id = call.data.split("_", 2)[2]
            ad = shop_col.find_one({
                "_id": ObjectId(ad_id),
                "category": "nft",
                "status": "approved"
            })
            if not ad:
                bot.answer_callback_query(call.id, "این آگهی دیگر در دسترس نیست.", show_alert=True)
                return
            seller_id = str(ad.get("user_id"))
            if seller_id == user_id_str:
                bot.answer_callback_query(call.id, "این آگهی متعلق به شماست.", show_alert=True)
                return
            buyer_username = call.from_user.username
            seller_username = ad.get("username") or ""
            bot.send_message(
                int(seller_id),
                "📩 <b>یک خریدار به آگهی NFT شما علاقه‌مند شده است.</b>\n"
                f"نام کاربری خریدار: @{safe_text(buyer_username or 'ندارد')}\n"
                f"آگهی: <b>{safe_text(ad.get('name', 'NFT'))}</b>\n"
                "برای ادامه، از طریق تلگرام با خریدار ارتباط بگیرید.",
                parse_mode="HTML"
            )
            seller_contact = f"@{seller_username}" if seller_username else f"شناسه تلگرام: <code>{seller_id}</code>"
            bot.send_message(
                call.message.chat.id,
                "📨 درخواست ارتباط برای فروشنده ارسال شد.\n"
                f"راه ارتباطی فروشنده: {seller_contact}\n\n"
                "⚠️ پرداخت و انتقال NFT خارج از ربات و مستقیماً بین خریدار و فروشنده انجام می‌شود.",
                parse_mode="HTML"
            )
            bot.answer_callback_query(call.id, "درخواست ارتباط ارسال شد.")

    except Exception as e:
        print(f"Callback Error: {e}")
        try:
            bot.answer_callback_query(call.id, "خطایی رخ داد. دوباره تلاش کنید.")
        except Exception:
            pass


# =====================================================
# پیام‌های اصلی و منوها
# =====================================================

@bot.message_handler(func=lambda m: True)
def fallback(message):
    user_id = message.from_user.id
    user_id_str = str(user_id)
    text = message.text or ""

    if text == "/cancel" or text == "🔙 انصراف و بازگشت":
        user_states.pop(user_id, None)
        pending_price_ad_text.pop(user_id, None)
        bot.reply_to(
            message,
            "❌ عملیات لغو شد.",
            reply_markup=reply_main_panel(user_id)
        )
        return

    if not is_user_member(user_id):
        send_join_warning(message.chat.id)
        return

    state_data = user_states.get(user_id)

    if isinstance(state_data, dict):
        state = state_data.get("state")

        if state == "shop_coin":
            state_data["coin"] = text.upper()
            state_data["state"] = "shop_amount"
            bot.reply_to(message, "مقدار مورد نظر را وارد کنید:", reply_markup=reply_cancel_panel())
            return

        elif state == "shop_amount":
            state_data["amount"] = text
            state_data["state"] = "shop_price"
            bot.reply_to(message, "قیمت پیشنهادی (تومان) برای هر واحد چقدر است؟", reply_markup=reply_cancel_panel())
            return

        elif state == "shop_price":
            state_data["price"] = text
            state_data["state"] = "shop_desc"
            bot.reply_to(message, "یک توضیح کوتاه (مثلاً روش پرداخت و شرایط) بنویسید:", reply_markup=reply_cancel_panel())
            return

        elif state == "shop_desc":
            ad_data = dict(state_data)
            ad_data.update({
                "category": "crypto",
                "desc": text,
                "user_id": user_id_str,
                "username": message.from_user.username or "ندارد",
                "status": "pending",
                "date": datetime.now(),
                "is_pinned": user_has_pin(user_id_str)
            })
            ad_data.pop("state", None)
            result = shop_col.insert_one(ad_data)
            ad_id = str(result.inserted_id)
            type_fa = "فروش" if ad_data.get("type") == "sell" else "خرید"
            admin_msg = (
                f"📝 <b>آگهی جدید ارز (در انتظار تأیید)</b>\n\n"
                f"نوع: {type_fa}\n"
                f"دارایی: {safe_text(ad_data.get('coin'))}\n"
                f"مقدار: {safe_text(ad_data.get('amount'))}\n"
                f"قیمت: {safe_text(ad_data.get('price'))}\n"
                f"توضیحات: {safe_text(ad_data.get('desc'))}\n"
                f"یوزرنیم: @{safe_text(ad_data.get('username'))}\n"
                f"📌 وضعیت پین: {'فعال' if ad_data['is_pinned'] else 'عادی'}"
            )
            markup = types.InlineKeyboardMarkup()
            markup.add(
                colored_button("✅ تأیید", callback_data=f"approve_ad_{ad_id}"),
                colored_button("❌ رد", callback_data=f"reject_ad_{ad_id}")
            )
            bot.send_message(ADMIN_USER_ID, admin_msg, parse_mode="HTML", reply_markup=markup)
            bot.reply_to(
                message,
                "✅ آگهی ارز شما ثبت شد و پس از بررسی مدیریت منتشر می‌شود.",
                reply_markup=reply_currency_shop_panel()
            )
            user_states.pop(user_id, None)
            return

        elif state == "nft_link":
            if not text.startswith("https://t.me/nft/"):
                bot.reply_to(message, "❌ لطفاً لینک معتبر NFT تلگرام را ارسال کنید که با https://t.me/nft/ شروع شود.", reply_markup=reply_cancel_panel())
                return
            state_data["link"] = text
            state_data["state"] = "nft_price"
            bot.reply_to(message, "💰 قیمت NFT را وارد کنید (مثلاً 2 TON یا 50 USDT):", reply_markup=reply_cancel_panel())
            return

        elif state == "nft_price":
            state_data["price"] = text
            state_data["state"] = "nft_desc"
            bot.reply_to(message, "📝 توضیحات کوتاه NFT را وارد کنید:", reply_markup=reply_cancel_panel())
            return

        elif state == "nft_desc":
            ad_data = dict(state_data)
            ad_data.update({
                "category": "nft",
                "desc": text,
                "user_id": user_id_str,
                "username": message.from_user.username or "ندارد",
                "status": "pending",
                "date": datetime.now(),
                "is_pinned": user_has_pin(user_id_str)
            })
            ad_data.pop("state", None)
            result = shop_col.insert_one(ad_data)
            ad_id = str(result.inserted_id)
            admin_msg = (
                "🖼 <b>آگهی NFT جدید (در انتظار تأیید)</b>\n\n"
                f"لینک: {safe_text(ad_data.get('link'))}\n"
                f"قیمت: {safe_text(ad_data.get('price'))}\n"
                f"توضیحات: {safe_text(ad_data.get('desc'))}\n"
                f"فروشنده: @{safe_text(ad_data.get('username'))}\n"
                f"📌 وضعیت پین: {'فعال' if ad_data['is_pinned'] else 'عادی'}"
            )
            markup = types.InlineKeyboardMarkup()
            markup.add(
                colored_button("✅ تأیید NFT", callback_data=f"approve_nft_{ad_id}"),
                colored_button("❌ رد NFT", callback_data=f"reject_nft_{ad_id}")
            )
            bot.send_message(ADMIN_USER_ID, admin_msg, parse_mode="HTML", reply_markup=markup, disable_web_page_preview=False)
            bot.reply_to(message, "✅ آگهی NFT شما ثبت شد و پس از بررسی مدیریت منتشر می‌شود.", reply_markup=reply_nft_shop_panel())
            user_states.pop(user_id, None)
            return

        elif state == "convert":
            coin_id = state_data["coin_id"]
            try:
                amount = float(text.replace(",", ""))
                if amount <= 0:
                    raise ValueError

                usd_rate = get_toman_price()
                if usd_rate <= 0:
                    bot.reply_to(
                        message,
                        "❌ در حال حاضر دریافت نرخ دلار امکان‌پذیر نیست. لطفاً کمی بعد دوباره تلاش کنید.",
                        reply_markup=reply_main_panel(user_id)
                    )
                    user_states.pop(user_id, None)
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
                else:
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
                        bot.reply_to(message, "⚠️ قیمت در دسترس نیست.", reply_markup=reply_main_panel(user_id))
            except (ValueError, KeyError):
                bot.reply_to(message, "❌ لطفاً یک عدد معتبر و مثبت وارد کنید.", reply_markup=reply_main_panel(user_id))
            user_states.pop(user_id, None)
            return

    # ثبت درخواست اسپانسری کاربران پس از پرداخت موفق ۱۰ استارز
    if user_states.get(user_id) in ("sponsor_text", "sponsor_link"):
        state = user_states.get(user_id)
        value = (message.text or "").strip()
        if state == "sponsor_text":
            if not value or len(value) > 2500:
                bot.reply_to(message, "متن تبلیغ باید بین ۱ تا ۲۵۰۰ نویسه باشد. دوباره بفرست.", reply_markup=reply_cancel_panel())
                return
            sponsor_col.update_one(
                {"user_id": user_id_str, "status": "awaiting_text"},
                {"$set": {"text": value, "status": "awaiting_link"}}
            )
            user_states[user_id] = "sponsor_link"
            bot.reply_to(message, "متن دریافت شد. حالا لینک کانال را در یک پیام جداگانه بفرست (با https://t.me/...).", reply_markup=reply_cancel_panel())
            return
        if state == "sponsor_link":
            link = value.strip("<>")
            parsed = urlparse(link)
            if parsed.scheme not in ("http", "https") or not parsed.netloc or any(ch.isspace() for ch in link):
                bot.reply_to(message, "لینک معتبر نیست؛ لینک کامل کانال را با https:// بفرست.", reply_markup=reply_cancel_panel())
                return
            sponsor_col.update_one(
                {"user_id": user_id_str, "status": "awaiting_link"},
                {"$set": {"link": link, "status": "pending", "submitted_at": datetime.now()}}
            )
            sponsor = sponsor_col.find_one({"user_id": user_id_str, "status": "pending"}, sort=[("created_at", -1)])
            if sponsor:
                send_sponsor_review_to_admin(sponsor)
            user_states.pop(user_id, None)
            bot.reply_to(message, "✅ درخواست اسپانسری برای مدیریت ارسال شد. پس از بررسی نتیجه به شما اطلاع داده می‌شود.", reply_markup=reply_main_panel(user_id))
            return

    # ثبت تبلیغ انتهای لیست در دو مرحله؛ فقط مدیر کانال دسترسی دارد.
    if str(user_id) == str(ADMIN_USER_ID) and user_states.get(user_id) in (
        'waiting_for_price_ad_text', 'waiting_for_price_ad_link'
    ):
        ad_input = (message.text or "").strip()

        if ad_input == "/remove_ad":
            try:
                price_ad_col.delete_one({"_id": "price_list_ad"})
                pending_price_ad_text.pop(user_id, None)
                bot.reply_to(message, "✅ تبلیغ انتهای لیست حذف شد.", reply_markup=reply_main_panel(user_id))
            except Exception as ad_error:
                print(f"❌ خطا در حذف تبلیغ انتهای لیست: {ad_error}")
                bot.reply_to(message, "❌ حذف تبلیغ انجام نشد. دوباره تلاش کن.", reply_markup=reply_main_panel(user_id))
            user_states.pop(user_id, None)
            return

        if user_states.get(user_id) == 'waiting_for_price_ad_text':
            # متن می‌تواند چندخطی باشد؛ فقط فاصله‌های حاشیه‌ای حذف می‌شوند.
            clean_lines = [line.rstrip() for line in ad_input.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
            ad_text = "\n".join(clean_lines).strip()
            if not ad_text:
                bot.reply_to(message, "⚠️ متن تبلیغ خالی است. متن تبلیغ را در یک پیام بفرست.", reply_markup=reply_cancel_panel())
                return
            if len(ad_text) > 2500:
                bot.reply_to(message, "❌ متن تبلیغ خیلی طولانی است. حداکثر ۲۵۰۰ کاراکتر ارسال کن.", reply_markup=reply_cancel_panel())
                return
            pending_price_ad_text[user_id] = ad_text
            user_states[user_id] = 'waiting_for_price_ad_link'
            bot.reply_to(
                message,
                "✅ متن تبلیغ دریافت شد.\n\nحالا لینک کانال را در یک پیام جداگانه بفرست (مثلاً https://t.me/YourChannel).\nبرای انصراف /cancel و برای حذف تبلیغ فعلی /remove_ad را بفرست.",
                reply_markup=reply_cancel_panel()
            )
            return

        if user_states.get(user_id) == 'waiting_for_price_ad_link':
            ad_link = ad_input.strip().strip("<>")
            parsed_link = urlparse(ad_link)
            if parsed_link.scheme not in ("http", "https") or not parsed_link.netloc or any(ch.isspace() for ch in ad_link):
                bot.reply_to(
                    message,
                    "⚠️ لینک معتبر نیست. لطفاً لینک کامل کانال را با https:// یا http:// بفرست.",
                    reply_markup=reply_cancel_panel()
                )
                return
            ad_text = pending_price_ad_text.get(user_id, "")
            if not ad_text:
                user_states[user_id] = 'waiting_for_price_ad_text'
                bot.reply_to(message, "متن تبلیغ پیدا نشد؛ لطفاً ابتدا متن تبلیغ را بفرست.", reply_markup=reply_cancel_panel())
                return
            try:
                price_ad_col.update_one(
                    {"_id": "price_list_ad"},
                    {"$set": {"text": ad_text, "link": ad_link, "updated_at": datetime.now()}},
                    upsert=True
                )
                bot.reply_to(
                    message,
                    "✅ تبلیغ ذخیره شد. از ارسال بعدی، متن و لینک با فاصله مناسب در انتهای لیست قیمت نمایش داده می‌شوند.",
                    reply_markup=reply_main_panel(user_id)
                )
            except Exception as ad_error:
                print(f"❌ خطا در ذخیره تبلیغ انتهای لیست: {ad_error}")
                bot.reply_to(message, "❌ ذخیره تبلیغ انجام نشد. دوباره تلاش کن.", reply_markup=reply_main_panel(user_id))
            pending_price_ad_text.pop(user_id, None)
            user_states.pop(user_id, None)
            return

    # حالت ارسال پیام همگانی مدیر
    if user_states.get(user_id) == 'waiting_for_broadcast' and str(user_id) == str(ADMIN_USER_ID):
        bot.reply_to(message, "⏳ در حال ارسال پیام... لطفاً صبر کنید.")
        success = 0
        failed = 0
        for u in list(users_col.find({})):
            try:
                bot.copy_message(
                    chat_id=int(u['user_id']),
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
        user_states.pop(user_id, None)
        return

    # ----------------- دکمه‌های منوی اصلی -----------------

    if text == "💰 قیمت لحظه‌ای":
        bot.reply_to(
            message, build_price_message(), parse_mode="HTML",
            reply_markup=reply_main_panel(user_id), disable_web_page_preview=True
        )

    elif text == "🔄 به‌روزرسانی":
        global last_fetch_time, last_toman_time
        last_fetch_time = 0
        last_toman_time = 0
        get_toman_price(force_refresh=True)
        bot.reply_to(
            message, build_price_message(), parse_mode="HTML",
            reply_markup=reply_main_panel(user_id), disable_web_page_preview=True
        )

    elif text == "🔥💱 تبدیل لحظه‌ای به تومان 💱🔥":
        bot.reply_to(
            message,
            "💱 <b>مبدل لحظه‌ای</b>\n\nارز مورد نظر را انتخاب کنید:",
            parse_mode="HTML",
            reply_markup=inline_convert_panel()
        )

    elif text == "👤 حساب کاربری من":
        user = users_col.find_one({"user_id": user_id_str})
        invites = user.get("invites", 0) if user else 0
        ads_count = shop_col.count_documents({"user_id": user_id_str})
        sub_status = "✅ فعال" if user and user.get("sub_expiry", 0) > time.time() else "❌ غیرفعال"
        profile_text = (
            f"👤 <b>پروفایل کاربری شما</b>\n\n"
            f"🆔 آیدی: <code>{user_id}</code>\n"
            f"📛 نام: {safe_text(message.from_user.first_name)}\n"
            f"🤝 دعوت‌ها: <b>{invites}</b> نفر\n"
            f"📝 آگهی‌ها: <b>{ads_count}</b> عدد\n"
            f"⭐ اشتراک پین: <b>{sub_status}</b>"
        )
        bot.reply_to(message, profile_text, parse_mode="HTML", reply_markup=reply_main_panel(user_id))

    # ----------------- فروشگاه اصلی -----------------

    elif text == "🏪 فروشگاه تستون":
        shop_text = (
            "🏪 <b>به فروشگاه تستون خوش آمدید!</b>\n\n"
            "در فروشگاه ارز می‌توانید آگهی خرید یا فروش دارایی‌های دیجیتال ثبت کنید. "
            "در فروشگاه NFT نیز فروشندگان می‌توانند NFT خود را معرفی کنند و خریداران مستقیماً با فروشنده ارتباط بگیرند.\n\n"
            "💡 پس از تأیید مدیریت، آگهی در فهرست مربوط به خودش نمایش داده می‌شود.\n\n"
            "📌 <b>اشتراک پین:</b>\n"
            "با خرید اشتراک ۳۰ روزه پین (۲۰ استارز تلگرام)، آگهی‌های ارز و NFT شما در ابتدای فهرست مربوطه نمایش داده می‌شوند.\n\n"
            "از منوی زیر انتخاب کنید:"
        )
        bot.reply_to(message, shop_text, parse_mode="HTML", reply_markup=reply_shop_panel())

    elif text == "🪙 فروشگاه ارز":
        bot.reply_to(
            message, "🪙 <b>فروشگاه ارز</b>\n\nیکی از گزینه‌های زیر را انتخاب کنید:",
            parse_mode="HTML", reply_markup=reply_currency_shop_panel()
        )

    elif text == "🎁 فروشگاه NFT":
        bot.reply_to(
            message, "🎁 <b>فروشگاه NFT</b>\n\nبرای ثبت آگهی یا مشاهده NFTها یکی از گزینه‌ها را انتخاب کنید:",
            parse_mode="HTML", reply_markup=reply_nft_shop_panel()
        )

    # ----------------- ثبت آگهی ارز -----------------

    elif text == "💰 فروش ارز" or text == "🛒 خرید ارز":
        ad_type = "sell" if text == "💰 فروش ارز" else "buy"
        user_states[user_id] = {"state": "shop_coin", "type": ad_type}
        bot.reply_to(
            message,
            "نام دارایی مورد نظر را بنویسید (مثلاً: USDT، BTC، TON):",
            reply_markup=reply_cancel_panel()
        )

    # ----------------- ثبت آگهی NFT -----------------

    elif text == "➕ فروش NFT":
        user_states[user_id] = {"state": "nft_link"}
        bot.reply_to(
            message,
            "🔗 لطفاً لینک NFT تلگرام خود را ارسال کنید (لینک باید با https://t.me/nft/ شروع شود):",
            reply_markup=reply_cancel_panel()
        )

    # ----------------- خرید اشتراک پین -----------------

    elif text == "⭐ خرید اشتراک پین (20 استارز)":
        prices = [types.LabeledPrice(label="اشتراک پین یک ماهه", amount=20)]
        bot.send_invoice(
            chat_id=message.chat.id,
            title="اشتراک پین فروشگاه",
            description="اشتراک ۳۰ روزه برای نمایش آگهی‌های ارز و NFT در ابتدای فهرست.",
            invoice_payload="pin_sub_payload",
            provider_token="",
            currency="XTR",
            prices=prices
        )

    # ----------------- فهرست آگهی‌های ارز -----------------

    elif text in ("📋 لیست آگهی‌های ارز", "📂 آگهی‌های ارز من"):
        if text == "📂 آگهی‌های ارز من":
            query = is_crypto_ad_query({"user_id": user_id_str})
        else:
            query = is_crypto_ad_query({"status": "approved"})

        ads = list(
            shop_col.find(query).sort([("is_pinned", -1), ("_id", -1)]).limit(15)
        )
        if not ads:
            bot.reply_to(message, "📭 در حال حاضر آگهی ارزی وجود ندارد.", reply_markup=reply_currency_shop_panel())
        else:
            heading = "📂 <b>آگهی‌های ارز شما:</b>" if text == "📂 آگهی‌های ارز من" else "📋 <b>آگهی‌های فروشگاه ارز:</b>"
            bot.reply_to(message, heading, parse_mode="HTML", reply_markup=reply_currency_shop_panel())
            for ad in ads:
                type_fa = "🟢 خرید" if ad.get("type") == "buy" else "🔴 فروش"
                pin_tag = "📌 <b>[پین شده]</b>\n" if ad.get("is_pinned") else ""
                ad_text = (
                    f"{pin_tag}{type_fa} | <b>{safe_text(ad.get('coin'))}</b>\n"
                    f"💰 مقدار: {safe_text(ad.get('amount'))} | قیمت: {safe_text(ad.get('price'))} تومان\n"
                    f"📝 توضیحات: {safe_text(ad.get('desc'))}\n"
                    f"👤 ثبت‌کننده: @{safe_text(ad.get('username', 'ندارد'))}"
                )
                markup = types.InlineKeyboardMarkup()
                if ad.get("user_id") == user_id_str or str(user_id) == str(ADMIN_USER_ID):
                    markup.add(colored_button(
                        "🗑 برداشتن آگهی",
                        callback_data=f"del_ad_{ad['_id']}"
                    ))
                bot.send_message(message.chat.id, ad_text, parse_mode="HTML", reply_markup=markup)

    # ----------------- فهرست آگهی‌های NFT -----------------

    elif text in ("🖼 لیست آگهی‌های NFT", "📂 آگهی‌های NFT من"):
        query = {"category": "nft"}
        if text == "📂 آگهی‌های NFT من":
            query["user_id"] = user_id_str
        else:
            query["status"] = "approved"

        ads = list(
            shop_col.find(query).sort([("is_pinned", -1), ("_id", -1)]).limit(15)
        )
        if not ads:
            bot.reply_to(message, "📭 در حال حاضر آگهی NFT وجود ندارد.", reply_markup=reply_nft_shop_panel())
        else:
            heading = "📂 <b>آگهی‌های NFT شما:</b>" if text == "📂 آگهی‌های NFT من" else "🖼 <b>فهرست آگهی‌های NFT:</b>"
            bot.reply_to(message, heading, parse_mode="HTML", reply_markup=reply_nft_shop_panel())
            for ad in ads:
                pin_tag = "📌 <b>[پین شده]</b>\n" if ad.get("is_pinned") else ""
                nft_text = (
                    f"{pin_tag}🖼 <b>آگهی NFT</b>\n"
                    f"💰 قیمت: {safe_text(ad.get('price'))}\n"
                    f"📝 توضیحات: {safe_text(ad.get('desc'))}\n"
                    f"👤 فروشنده: @{safe_text(ad.get('username', 'ندارد'))}\n\n"
                    f"{safe_text(ad.get('link'))}"
                )
                markup = types.InlineKeyboardMarkup()
                if ad.get("user_id") == user_id_str or str(user_id) == str(ADMIN_USER_ID):
                    markup.add(colored_button("🗑 حذف آگهی", callback_data=f"del_nft_{ad['_id']}"))
                elif ad.get("status") == "approved":
                    markup.add(colored_button("📩 ارتباط با فروشنده", callback_data=f"contact_nft_{ad['_id']}"))
                bot.send_message(
                    message.chat.id, nft_text, parse_mode="HTML",
                    reply_markup=markup, disable_web_page_preview=False
                )

    # ----------------- جایزه و دعوت دوستان -----------------

    elif text == "🎁 جایزه":
        user = users_col.find_one({"user_id": user_id_str})
        invites = user.get("invites", 0) if user else 0
        try:
            bot_info_username = bot.get_me().username
        except Exception:
            bot_info_username = ""
        ref_link = f"https://t.me/{bot_info_username}?start={user_id}"
        to_next = 5 - (invites % 5) if invites % 5 != 0 else 5
        ref_text = (
            f"🎁 <b>دعوت از دوستان</b>\n\n"
            f"👥 دعوت موفق: <b>{invites}</b>\n"
            f"🎯 تا جایزه بعدی: <b>{to_next}</b> نفر\n\n"
            f"با دعوت ۵ نفر، توکن تبلیغات رایگان بگیرید!\n\n"
            f"🔗 <code>{safe_text(ref_link)}</code>"
        )
        bot.reply_to(message, ref_text, parse_mode="HTML", reply_markup=reply_main_panel(user_id))

    # ----------------- Market Index -----------------

    elif text == "📊 Market Index":
        try:
            res = requests.get("https://api.alternative.me/fng/", timeout=5).json()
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
                f"📊 <b>Market Index</b>\n\nمقدار: <b>{val}</b> از ۱۰۰\nوضعیت: <b>{safe_text(fa_class)}</b>",
                parse_mode="HTML",
                reply_markup=reply_main_panel(user_id)
            )
        except Exception:
            bot.reply_to(message, "❌ خطا در دریافت شاخص بازار", reply_markup=reply_main_panel(user_id))

    # ----------------- قوانین -----------------

    elif text == "📜 قوانین":
        rules = (
            "📜 <b>قوانین ربات تستون</b>\n\n"
            "1- قیمت‌ها و اطلاعات بازار ممکن است با تأخیر یا خطا همراه باشند؛ پیش از هر تصمیم، اطلاعات را بررسی کنید. 🔁\n\n"
            "2- مدیریت هیچ مسئولیتی در قبال توافق‌ها و معاملات کاربران ندارد. 🔴\n\n"
            "3- در فروشگاه ارز و NFT، مسئولیت بررسی طرف معامله و توافق نهایی بر عهده خود کاربران است. 🚫\n\n"
            "4- ربات واسطه پرداخت، نگهداری دارایی یا تضمین‌کننده انجام معامله NFT نیست؛ پرداخت و انتقال مستقیماً میان خریدار و فروشنده انجام می‌شود. ⚠️\n\n"
            "5- پس از انجام معامله یا پایان اعتبار آگهی، آگهی خود را حذف کنید. 🗑\n\n"
            "6- آگهی‌ها پیش از انتشار نیاز به تأیید مدیریت دارند. ✅\n\n"
            "7- پیش از خرید NFT، اصالت، مالکیت، شبکه، لینک و آدرس مقصد را مستقل بررسی کنید."
        )
        bot.reply_to(message, rules, parse_mode="HTML", reply_markup=reply_main_panel(user_id))

    # ----------------- راهنما -----------------

    elif text == "📖 راهنما":
        guide_text = (
            "📖 <b>راهنمای جامع ربات تستون</b>\n\n"
            "🔹 <b>قیمت لحظه‌ای:</b> مشاهده قیمت ۱۱ ارز دیجیتال و نرخ دلار.\n\n"
            "🔹 <b>تبدیل:</b> محاسبه ارزش تقریبی ارز دیجیتال یا دلار به تومان.\n\n"
            "🔹 <b>فروشگاه ارز:</b> برای ثبت آگهی خرید یا فروش، گزینه مربوط را انتخاب کنید، دارایی، مقدار، قیمت و توضیحات را وارد کنید. آگهی پس از تأیید مدیریت نمایش داده می‌شود.\n\n"
            "🔹 <b>فروشگاه NFT:</b> برای فروش NFT، لینک معتبر تلگرام که با https://t.me/nft/ شروع می‌شود، قیمت و توضیحات را ارسال کنید. پس از تأیید، آگهی در فهرست NFT قرار می‌گیرد و خریداران می‌توانند از طریق دکمه ارتباط با فروشنده با شما تماس بگیرند.\n\n"
            "🔹 <b>خرید NFT با ارز دیجیتال:</b> آگهی را بررسی کنید و از طریق دکمه ارتباط با فروشنده، درباره شبکه، قیمت، اصالت و روش انتقال توافق کنید. پرداخت و انتقال NFT مستقیماً بین خریدار و فروشنده و خارج از ربات انجام می‌شود. پیش از پرداخت، مالکیت و جزئیات انتقال را بررسی کنید.\n\n"
            "🔹 <b>اشتراک پین:</b> با پرداخت ۲۰ استارز تلگرام، اشتراک ۳۰ روزه فعال می‌شود و آگهی‌های ارز و NFT شما در ابتدای فهرست مربوطه قرار می‌گیرند.\n\n"
            "🔹 <b>جایزه:</b> با دعوت از دوستان، پس از هر ۵ دعوت موفق، توکن تبلیغات رایگان دریافت کنید."
        )
        bot.reply_to(message, guide_text, parse_mode="HTML", reply_markup=reply_main_panel(user_id))

    # ----------------- پشتیبانی و تبلیغات -----------------

    elif text == "📞 پشتیبانی":
        bot.reply_to(
            message,
            f"📞 <b>ارتباط با پشتیبانی</b>\n\nبرای ارتباط با پشتیبانی لطفاً با آیدی زیر ارتباط برقرار کنید:\n\n👤 @{ADMIN_USERNAME}",
            parse_mode="HTML",
            reply_markup=reply_main_panel(user_id)
        )

    elif text == "📢 تبلیغات":
        promo_markup = types.InlineKeyboardMarkup(row_width=1)
        promo_markup.add(
            colored_button("⭐ اسپانسری کانال ارز (۱۰ استارز / ۳ روز)", callback_data="promo_channel"),
            colored_button("📣 اسپانسری ربات اصلی", callback_data="promo_main")
        )
        bot.reply_to(message, "📢 <b>بخش اسپانسری تستون</b>\n\nیکی از گزینه‌های زیر را انتخاب کنید:", parse_mode="HTML", reply_markup=promo_markup)

    # ----------------- بخش مدیریت -----------------

    elif text == "📊 آمار کاربران" and str(user_id) == str(ADMIN_USER_ID):
        eligible_users = []
        for registered_user in users_col.find({}, {"user_id": 1, "invites": 1}):
            try:
                if is_user_member(int(registered_user.get("user_id"))):
                    eligible_users.append(registered_user)
            except Exception:
                continue
        total_users = len(eligible_users)
        total_invites = sum(u.get("invites", 0) for u in eligible_users)
        total_tokens = db['tokens'].count_documents({})
        stats_text = (
            f"📊 <b>آمار کاربران ربات</b>\n\n"
            f"👥 کل کاربران: <b>{total_users}</b> نفر\n"
            f"🤝 کل دعوت‌ها: <b>{total_invites}</b> نفر\n"
            f"🎁 توکن‌های صادر شده: <b>{total_tokens}</b> عدد"
        )
        bot.reply_to(message, stats_text, parse_mode="HTML", reply_markup=reply_main_panel(user_id))

    elif text == "📣 ارسال پیام همگانی" and str(user_id) == str(ADMIN_USER_ID):
        user_states[user_id] = 'waiting_for_broadcast'
        bot.reply_to(
            message,
            "📣 <b>ارسال پیام همگانی</b>\n\nلطفاً پیام خود را ارسال کنید.\n\n⚠️ برای انصراف دستور /cancel را بزنید.",
            parse_mode="HTML",
            reply_markup=reply_cancel_panel()
        )

    elif text == "📥 صندوق اسپانسرها" and str(user_id) == str(ADMIN_USER_ID):
        pending_sponsors = list(sponsor_col.find({"status": "pending"}).sort("created_at", 1).limit(20))
        if not pending_sponsors:
            bot.reply_to(message, "📥 صندوق اسپانسرها خالی است.", reply_markup=reply_main_panel(user_id))
        else:
            bot.reply_to(message, f"📥 تعداد درخواست‌های در انتظار: {len(pending_sponsors)}", reply_markup=reply_main_panel(user_id))
            for sponsor_item in pending_sponsors:
                send_sponsor_review_to_admin(sponsor_item)

    elif text == "✏️ تبلیغ انتهای لیست قیمت" and str(user_id) == str(ADMIN_USER_ID):
        user_states[user_id] = 'waiting_for_price_ad_text'
        pending_price_ad_text.pop(user_id, None)
        current_ad = price_ad_col.find_one({"_id": "price_list_ad"}) or {}
        current_text = current_ad.get("text", "")
        current_link = current_ad.get("link", "")
        prompt = (
            "✏️ <b>ثبت تبلیغ انتهای لیست قیمت</b>\n\n"
            "مرحله اول: متن تبلیغ را در یک پیام بفرست. لازم نیست قالب یا تعداد فاصله‌های خاصی رعایت کنی؛ متن چندخطی هم پذیرفته می‌شود.\n\n"
            "بعد از دریافت متن، لینک کانال را جداگانه از تو می‌خواهم.\n"
            "برای حذف تبلیغ فعلی /remove_ad و برای انصراف /cancel را بفرست.\n\n"
            + (
                "📝 <b>متن فعلی:</b>\n" + escape(current_text)
                + ("\n\n🔗 " + escape(current_link) if current_link else "")
                if current_text else "ℹ️ هنوز تبلیغی ثبت نشده است."
            )
        )
        bot.reply_to(message, prompt, parse_mode="HTML", reply_markup=reply_cancel_panel())

    elif text == "🔙 برگشت به فروشگاه":
        user_states.pop(user_id, None)
        bot.reply_to(message, "🏪 انتخاب بخش فروشگاه:", reply_markup=reply_shop_panel())

    elif text == "🔙 برگشت به منو":
        user_states.pop(user_id, None)
        bot.reply_to(message, "📋 منوی اصلی:", reply_markup=reply_main_panel(user_id))


# =====================================================
# اجرای ربات
# =====================================================

if __name__ == '__main__':
    keep_alive()
    try:
        bot.set_my_commands([
            types.BotCommand("start", "🚀 شروع / راه‌اندازی ربات"),
            types.BotCommand("menu", "📋 نمایش منوی اصلی")
        ])
        # نمایش فهرست فرمان‌ها از دکمه منوی تلگرام؛ در کلاینت‌های پشتیبانی‌شده.
        try:
            bot.set_chat_menu_button(menu_button=types.MenuButtonCommands())
        except Exception as menu_error:
            print(f"⚠️ تنظیم دکمه منوی فرمان‌ها انجام نشد: {menu_error}")
    except Exception as command_error:
        print(f"⚠️ ثبت فرمان‌های ربات انجام نشد: {command_error}")

    threading.Thread(target=auto_post_prices, daemon=True).start()
    print("✅ ربات با موفقیت روشن شد...")
    bot.infinity_polling(skip_pending=True)
