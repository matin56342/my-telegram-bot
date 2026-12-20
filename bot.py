import os
import time
from datetime import datetime
from html import escape

import telebot
from telebot import types
from pymongo import MongoClient
from bson.objectid import ObjectId
from keep_alive import keep_alive

# -------------------- تنظیمات --------------------
TOKEN = os.environ.get("TELEGRAM_TOKEN")
MONGO_URI = os.environ.get("MONGO_URI")
if not TOKEN:
    raise RuntimeError("TELEGRAM_TOKEN not set")
if not MONGO_URI:
    raise RuntimeError("MONGO_URI not set")

bot = telebot.TeleBot(TOKEN)

# مالک اصلی ربات
OWNER_USER_ID = 8204160976
OWNER_USERNAME = "SPIDER_FF1"

DEFAULT_REQUIRED_CHANNELS = ["@testhon_arz", "@testhon_ton"]
WITHDRAWAL_CHANNEL = "@testhon_ton"

POINTS_PER_REFERRAL = 1
POINTS_PER_TON = 100
MIN_WITHDRAWAL_TON = 0.1
MAX_WITHDRAWAL_TON = 0.1
MIN_WITHDRAWAL_POINTS = 10
DAILY_REFERRAL_LIMIT = 20

# 🔴 کدهای رفرال خودت رو اینجا جایگزین کن
AFFILIATE_EXCHANGES = [
    {
        "name": "نوبیتکس",
        "emoji": "🟢",
        "url": "https://nobitex.ir/register?ref=YOUR_NOBITEX_CODE",
        "description": "صرافی ایرانی - خرید TON با تومان"
    },
    {
        "name": "والکس",
        "emoji": "🔵",
        "url": "https://wallex.ir/register?ref=YOUR_WALLEX_CODE",
        "description": "صرافی ایرانی - خرید سریع TON"
    },
    {
        "name": "بیت 24",
        "emoji": "⚫",
        "url": "https://bit24.cash/register?ref=YOUR_BIT24_CODE",
        "description": "صرافی ایرانی - خرید TON"
    },
]

# -------------------- اتصال به دیتابیس --------------------
client = MongoClient(
    MONGO_URI,
    serverSelectionTimeoutMS=30000,
    connectTimeoutMS=30000,
    socketTimeoutMS=30000,
    tlsAllowInvalidCertificates=True
)
db = client["testhon_bot"]
users_col = db["ref_users"]
referrals_col = db["ref_referrals"]
withdrawals_col = db["ref_withdrawals"]
support_col = db["ref_support"]
settings_col = db["ref_settings"]
affiliate_clicks_col = db["affiliate_clicks"]
admins_col = db["ref_admins"]

user_states = {}
admin_reply_state = {}
BOT_USERNAME = ""


# -------------------- ابزارهای کمکی --------------------
def esc(v):
    return escape(str(v if v is not None else ""))


def is_owner(uid):
    return str(uid) == str(OWNER_USER_ID)


def is_admin(uid):
    """مالک اصلی یا ادمین‌های اضافه‌شده"""
    if is_owner(uid):
        return True
    return admins_col.find_one({"user_id": str(uid)}) is not None


def get_admins():
    return list(admins_col.find({}))


def add_admin(uid, first_name=""):
    if str(uid) == str(OWNER_USER_ID):
        return False, "مالک اصلی از قبل ادمین است."
    if admins_col.find_one({"user_id": str(uid)}):
        return False, "این کاربر از قبل ادمین است."
    admins_col.insert_one({
        "user_id": str(uid),
        "first_name": first_name,
        "added_at": time.time(),
        "added_by": str(OWNER_USER_ID)
    })
    return True, "ادمین با موفقیت اضافه شد."


def remove_admin(uid):
    if is_owner(uid):
        return False, "مالک اصلی قابل حذف نیست."
    result = admins_col.delete_one({"user_id": str(uid)})
    if result.deleted_count > 0:
        return True, "ادمین با موفقیت حذف شد."
    return False, "ادمین پیدا نشد."


def get_bot_username():
    global BOT_USERNAME
    if not BOT_USERNAME:
        BOT_USERNAME = bot.get_me().username or ""
    return BOT_USERNAME


def ui_button(text, callback_data, color="primary"):
    try:
        return types.InlineKeyboardButton(text, callback_data=callback_data, style=color)
    except TypeError:
        return types.InlineKeyboardButton(text, callback_data=callback_data)


def get_today_str():
    return datetime.utcnow().strftime("%Y-%m-%d")


def is_valid_ton_wallet(address):
    address = (address or "").strip()
    if len(address) < 20 or len(address) > 100:
        return False
    if " " in address:
        return False
    return True


def normalize_channel(ch):
    ch = (ch or "").strip()
    if not ch:
        return ""
    if not ch.startswith("@"):
        ch = "@" + ch
    return ch


# -------------------- تنظیمات داینامیک --------------------
def get_required_channels():
    setting = settings_col.find_one({"_id": "required_channels"})
    if setting and isinstance(setting.get("value"), list):
        return setting["value"]
    return list(DEFAULT_REQUIRED_CHANNELS)


def set_required_channels(channels):
    settings_col.update_one(
        {"_id": "required_channels"},
        {"$set": {"value": list(channels), "updated_at": time.time()}},
        upsert=True
    )


def is_bot_enabled():
    setting = settings_col.find_one({"_id": "bot_enabled"})
    return setting.get("value", True) if setting else True


def set_bot_enabled(enabled):
    settings_col.update_one(
        {"_id": "bot_enabled"},
        {"$set": {"value": bool(enabled), "updated_at": time.time()}},
        upsert=True
    )


def maintenance_message():
    return (
        "🛠 <b>ربات موقتاً در حال به‌روزرسانی است.</b>\n\n"
        "در حال حاضر امکان استفاده از خدمات وجود ندارد.\n"
        "لطفاً کمی بعد دوباره مراجعه کنید. 🌱"
    )


# -------------------- منوی اصلی --------------------
def main_menu_keyboard(user_id):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        types.KeyboardButton("👥 زیرمجموعه‌گیری"),
        types.KeyboardButton("💎 تون رایگان"),
        types.KeyboardButton("🛒 خرید TON"),
        types.KeyboardButton("👤 حساب کاربری"),
        types.KeyboardButton("📞 پشتیبانی"),
        types.KeyboardButton("📖 راهنما"),
    )
    if is_owner(user_id):
        kb.add(
            types.KeyboardButton("💸 وضعیت برداشت"),
            types.KeyboardButton("📊 آمار کاربران"),
            types.KeyboardButton("📢 مدیریت کانال‌ها"),
            types.KeyboardButton("👤 مدیریت"),
            types.KeyboardButton("📢 پیام همگانی"),
            types.KeyboardButton(
                "🔴 خاموش کردن ربات" if is_bot_enabled() else "🟢 روشن کردن ربات"
            ),
        )
    elif is_admin(user_id):
        kb.add(
            types.KeyboardButton("💸 وضعیت برداشت"),
            types.KeyboardButton("📊 آمار کاربران"),
            types.KeyboardButton("📢 مدیریت کانال‌ها"),
            types.KeyboardButton(
                "🔴 خاموش کردن ربات" if is_bot_enabled() else "🟢 روشن کردن ربات"
            ),
        )
    return kb


def withdraw_cancel_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(types.KeyboardButton("❌ لغو"))
    return kb


def support_cancel_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(types.KeyboardButton("❌ لغو"))
    return kb


def show_main_menu(chat_id, uid, text="🏠 منوی اصلی:"):
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


# -------------------- بررسی عضویت --------------------
def is_member(uid, channels=None):
    if channels is None:
        channels = get_required_channels()
    if not channels:
        return True, []
    failed = []
    for ch in channels:
        try:
            member = bot.get_chat_member(ch, uid)
            if member.status not in ("member", "administrator", "creator"):
                failed.append(ch)
        except Exception:
            failed.append(ch)
    return not failed, failed


def show_join_message(chat_id, failed_channels):
    text = "🔒 <b>برای استفاده از ربات، ابتدا در کانال‌های زیر عضو شوید:</b>\n\n"
    for ch in failed_channels:
        text += f"• {esc(ch)}\n"
    text += "\nپس از عضویت، دکمه «✅ بررسی عضویت» را بزنید."
    kb = types.InlineKeyboardMarkup(row_width=1)
    for ch in failed_channels:
        kb.add(types.InlineKeyboardButton(
            f"📢 عضویت در {ch}",
            url=f"https://t.me/{ch.lstrip('@')}"
        ))
    kb.add(ui_button("✅ بررسی عضویت", "check_membership", "success"))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


# -------------------- مدیریت کاربر --------------------
def save_user(user, referrer_id=None):
    uid = str(user.id)
    existing = users_col.find_one({"user_id": uid})
    if not existing:
        users_col.insert_one({
            "user_id": uid,
            "first_name": user.first_name or "",
            "username": user.username or "",
            "points": 0,
            "referred_by": str(referrer_id) if (referrer_id and str(referrer_id) != uid) else None,
            "referred_credited": False,
            "joined_at": time.time(),
            "last_seen": time.time()
        })
        return True
    else:
        users_col.update_one(
            {"user_id": uid},
            {"$set": {
                "first_name": user.first_name or "",
                "username": user.username or "",
                "last_seen": time.time()
            }}
        )
        return False


def get_user(uid):
    return users_col.find_one({"user_id": str(uid)})


def add_points(uid, amount):
    users_col.update_one(
        {"user_id": str(uid)},
        {"$inc": {"points": amount}}
    )


def deduct_points(uid, amount):
    user = get_user(uid)
    if not user or user.get("points", 0) < amount:
        return False
    users_col.update_one(
        {"user_id": str(uid)},
        {"$inc": {"points": -amount}}
    )
    return True


# -------------------- اعتبار زیرمجموعه --------------------
def credit_referrer_if_needed(user_id):
    uid = str(user_id)
    user = get_user(uid)
    if not user or user.get("referred_credited"):
        return False
    referrer_id = user.get("referred_by")
    if not referrer_id or str(referrer_id) == uid:
        return False
    referrer = get_user(referrer_id)
    if not referrer:
        return False

    today = get_today_str()
    today_count = referrals_col.count_documents({
        "referrer_id": str(referrer_id),
        "date": today
    })
    if today_count >= DAILY_REFERRAL_LIMIT:
        return False

    referrals_col.insert_one({
        "referrer_id": str(referrer_id),
        "referred_id": uid,
        "date": today,
        "created_at": time.time()
    })
    add_points(referrer_id, POINTS_PER_REFERRAL)
    users_col.update_one(
        {"user_id": uid},
        {"$set": {"referred_credited": True}}
    )

    try:
        new_points = get_user(referrer_id).get("points", 0)
        bot.send_message(
            int(referrer_id),
            f"🎉 <b>یک زیرمجموعه جدید!</b>\n\n"
            f"👤 کاربر جدید با لینک شما عضو شد.\n"
            f"💰 <b>+{POINTS_PER_REFERRAL} امتیاز</b> به حساب شما اضافه شد.\n"
            f"📊 مجموع امتیازات: <b>{new_points}</b>\n"
            f"💎 معادل تون: <b>{new_points / POINTS_PER_TON:.4f} TON</b>",
            parse_mode="HTML"
        )
    except Exception:
        pass
    return True


# -------------------- ثبت درخواست برداشت --------------------
def create_withdrawal_request(uid, amount, wallet, points_deducted):
    user = get_user(uid)
    data = {
        "user_id": str(uid),
        "first_name": user.get("first_name", "کاربر") if user else "کاربر",
        "username": user.get("username") if user else None,
        "amount": amount,
        "wallet": wallet,
        "points_deducted": points_deducted,
        "status": "pending",
        "created_at": time.time(),
        "processed_at": None,
        "processed_by": None,
        "channel_message_id": None,
        "channel_chat_id": None
    }
    result = withdrawals_col.insert_one(data)
    return result.inserted_id


def build_withdrawal_channel_text(request, status="pending"):
    labels = {
        "pending": "⏳ در حال انتظار",
        "approved": "✅ تأیید شده",
        "rejected": "❌ لغو شده"
    }
    user_link = f"<a href='tg://user?id={request['user_id']}'>{esc(request.get('first_name', 'کاربر'))}</a>"
    return (
        f"💸 <b>درخواست برداشت تون</b>\n\n"
        f"👤 کاربر: {user_link}\n"
        f"🆔 آیدی: <code>{request['user_id']}</code>\n"
        f"💰 مقدار: <b>{request['amount']} TON</b>\n"
        f"📍 آدرس ولت: <code>{esc(request['wallet'])}</code>\n"
        f"📅 زمان: {datetime.fromtimestamp(request['created_at']).strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        f"📌 <b>وضعیت برداشت:</b> {labels.get(status, status)}"
    )


def post_withdrawal_to_channel(request_id):
    request = withdrawals_col.find_one({"_id": ObjectId(str(request_id))})
    if not request:
        return
    try:
        sent = bot.send_message(
            WITHDRAWAL_CHANNEL,
            build_withdrawal_channel_text(request, "pending"),
            parse_mode="HTML",
            disable_web_page_preview=True
        )
        withdrawals_col.update_one(
            {"_id": request["_id"]},
            {"$set": {"channel_message_id": sent.message_id, "channel_chat_id": sent.chat.id}}
        )
    except Exception as e:
        print(f"Error posting withdrawal: {e}")


def edit_withdrawal_channel_message(request, new_status):
    if not request.get("channel_message_id"):
        return
    try:
        bot.edit_message_text(
            build_withdrawal_channel_text(request, new_status),
            chat_id=request.get("channel_chat_id", WITHDRAWAL_CHANNEL),
            message_id=request["channel_message_id"],
            parse_mode="HTML",
            disable_web_page_preview=True
        )
    except Exception as e:
        print(f"Error editing channel message: {e}")


# -------------------- بخش خرید TON (افیلیت) --------------------
def show_buy_ton_section(chat_id, uid):
    if not AFFILIATE_EXCHANGES:
        bot.send_message(chat_id, "⚠️ صرافی‌ای تنظیم نشده است.")
        return
    text = (
        f"🛒 <b>خرید TON</b>\n\n"
        f"از صرافی‌های زیر می‌توانید TON خریداری کنید:\n\n"
        f"💡 با کلیک روی هر صرافی، به صفحه ثبت‌نام با <b>لینک اختصاصی</b> هدایت می‌شوید.\n"
        f"🎁 با ثبت‌نام از این لینک‌ها، از <b>تخفیف کارمزد</b> بهره‌مند می‌شوید.\n\n"
        f"👇 <b>صرافی موردنظر را انتخاب کنید:</b>"
    )
    kb = types.InlineKeyboardMarkup(row_width=1)
    for idx, ex in enumerate(AFFILIATE_EXCHANGES):
        kb.add(ui_button(f"{ex['emoji']} {ex['name']}", f"buy_ton_{idx}", "primary"))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


# -------------------- بخش‌های کاربری --------------------
def show_referral_section(chat_id, uid):
    user = get_user(uid)
    if not user:
        bot.send_message(chat_id, "❌ خطا.", reply_markup=main_menu_keyboard(uid))
        return
    bot_username = get_bot_username()
    ref_link = f"https://t.me/{bot_username}?start=ref_{uid}"
    today = get_today_str()
    today_count = referrals_col.count_documents({"referrer_id": str(uid), "date": today})
    total_count = referrals_col.count_documents({"referrer_id": str(uid)})
    points = user.get("points", 0)

    text = (
        f"👥 <b>زیرمجموعه‌گیری</b>\n\n"
        f"🔗 <b>لینک اختصاصی شما (ثابت):</b>\n"
        f"<code>{esc(ref_link)}</code>\n\n"
        f"📊 <b>آمار شما:</b>\n"
        f"• کل زیرمجموعه‌ها: <b>{total_count}</b> نفر\n"
        f"• امروز: <b>{today_count}</b> از <b>{DAILY_REFERRAL_LIMIT}</b> نفر\n"
        f"• 💰 امتیاز فعلی: <b>{points}</b>\n"
        f"• 💎 معادل تون: <b>{points / POINTS_PER_TON:.4f} TON</b>\n\n"
        f"💡 هر عضو جدید = <b>{POINTS_PER_REFERRAL} امتیاز</b> (0.01 TON)\n"
        f"⚠️ روزانه حداکثر <b>{DAILY_REFERRAL_LIMIT}</b> نفر\n"
        f"⚠️ فقط کاربران جدید معتبر هستند."
    )
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(types.InlineKeyboardButton(
        "📤 اشتراک‌گذاری لینک",
        url=f"https://t.me/share/url?url={ref_link}&text=🎁 با این لینک عضو شو و تون رایگان بگیر!"
    ))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


def show_free_ton_section(chat_id, uid):
    user = get_user(uid)
    if not user:
        bot.send_message(chat_id, "❌ خطا.", reply_markup=main_menu_keyboard(uid))
        return
    points = user.get("points", 0)
    ton_value = points / POINTS_PER_TON
    text = (
        f"💎 <b>تون رایگان</b>\n\n"
        f"💰 <b>امتیاز فعلی:</b> {points}\n"
        f"💎 <b>معادل تون:</b> {ton_value:.4f} TON\n\n"
        f"📌 <b>قوانین برداشت:</b>\n"
        f"• حداقل امتیاز: <b>{MIN_WITHDRAWAL_POINTS}</b> ({MIN_WITHDRAWAL_TON} TON)\n"
        f"• حداکثر در هر بار: <b>{MAX_WITHDRAWAL_TON} TON</b>\n"
        f"• در هر برداشت، آدرس ولت تون شما پرسیده می‌شود\n"
        f"• پس از تایید مدیریت، تون به ولت شما واریز می‌شود\n\n"
    )
    kb = types.InlineKeyboardMarkup(row_width=1)
    if points >= MIN_WITHDRAWAL_POINTS:
        text += "✅ <b>شما می‌توانید برداشت کنید!</b>"
        kb.add(ui_button(f"💸 برداشت {MIN_WITHDRAWAL_TON} TON", "withdraw_start", "success"))
    else:
        remaining = MIN_WITHDRAWAL_POINTS - points
        text += f"❌ <b>امتیاز کافی ندارید.</b>\n<b>{remaining}</b> امتیاز دیگر نیاز دارید."
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


def show_account_section(chat_id, uid, tg_user):
    user = get_user(uid)
    if not user:
        bot.send_message(chat_id, "❌ خطا.", reply_markup=main_menu_keyboard(uid))
        return
    points = user.get("points", 0)
    total_refs = referrals_col.count_documents({"referrer_id": str(uid)})
    withdrawals = list(withdrawals_col.find({"user_id": str(uid)}))
    approved_withdrawals = [w for w in withdrawals if w.get("status") == "approved"]
    total_withdrawn = sum(w.get("amount", 0) for w in approved_withdrawals)
    username = f"@{esc(user['username'])}" if user.get("username") else "ندارد"
    joined_date = datetime.fromtimestamp(user.get("joined_at", 0)).strftime("%Y-%m-%d")

    text = (
        f"👤 <b>حساب کاربری</b>\n\n"
        f"🆔 آیدی: <code>{uid}</code>\n"
        f"📛 نام: {esc(user.get('first_name', tg_user.first_name))}\n"
        f"🔗 یوزرنیم: {username}\n"
        f"📅 تاریخ عضویت: {joined_date}\n\n"
        f"💰 <b>امتیاز فعلی:</b> {points}\n"
        f"💎 <b>معادل تون:</b> {points / POINTS_PER_TON:.4f} TON\n"
        f"👥 <b>زیرمجموعه‌ها:</b> {total_refs} نفر\n"
        f"💸 <b>مجموع برداشت‌های تایید شده:</b> {total_withdrawn:.4f} TON\n"
        f"📊 <b>تعداد درخواست‌های برداشت:</b> {len(withdrawals)}"
    )
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


def show_support_section(chat_id, uid):
    user_states[uid] = {"flow": "support"}
    bot.send_message(
        chat_id,
        f"📞 <b>ارتباط با پشتیبانی</b>\n\n"
        f"لطفاً پیام خود را بنویسید تا برای مدیریت ارسال شود.\n"
        f"👤 <b>مدیریت:</b> @{OWNER_USERNAME}\n\n"
        f"⚠️ پیام شما به صورت ناشناس برای مدیریت ارسال می‌شود.",
        parse_mode="HTML",
        reply_markup=support_cancel_keyboard()
    )


def show_guide_section(chat_id, uid):
    channels = get_required_channels()
    channels_str = "، ".join(channels) if channels else "هیچ کانالی تنظیم نشده"
    text = (
        f"📖 <b>راهنمای کامل ربات</b>\n\n"
        f"━━━━━━━━━━━━━━━━━━\n\n"
        f"👥 <b>۱. زیرمجموعه‌گیری</b>\n\n"
        f"• از بخش «زیرمجموعه‌گیری» لینک اختصاصی خود را دریافت کنید.\n"
        f"• این لینک <b>ثابت</b> است.\n"
        f"• هر کاربر <b>جدید</b> که از طریق لینک شما وارد شود، <b>{POINTS_PER_REFERRAL} امتیاز</b> می‌دهد.\n\n"
        f"⚠️ <b>نکات:</b>\n"
        f"• فقط کاربران جدید معتبرند\n"
        f"• روزانه حداکثر <b>{DAILY_REFERRAL_LIMIT}</b> زیرمجموعه\n"
        f"• نمی‌توانید خودتان را معرفی کنید\n\n"
        f"━━━━━━━━━━━━━━━━━━\n\n"
        f"💎 <b>۲. تون رایگان</b>\n\n"
        f"• <b>{POINTS_PER_TON} امتیاز = 1 TON</b>\n"
        f"• هر امتیاز = <b>0.01 TON</b>\n"
        f"• حداقل برداشت: <b>{MIN_WITHDRAWAL_POINTS} امتیاز</b> ({MIN_WITHDRAWAL_TON} TON)\n"
        f"• در هر برداشت: <b>{MAX_WITHDRAWAL_TON} TON</b>\n"
        f"• درخواست در کانال <b>@{WITHDRAWAL_CHANNEL.lstrip('@')}</b> اعلام می‌شود\n"
        f"• پس از تایید مدیریت، تون واریز می‌شود\n\n"
        f"━━━━━━━━━━━━━━━━━━\n\n"
        f"🛒 <b>۳. خرید TON</b>\n\n"
        f"• از بخش «خرید TON» می‌توانید TON را از صرافی‌های معتبر بخرید.\n"
        f"• با کلیک روی هر صرافی، به صفحه ثبت‌نام با <b>لینک اختصاصی</b> هدایت می‌شوید.\n"
        f"• ثبت‌نام از این لینک‌ها <b>تخفیف کارمزد</b> دارد.\n\n"
        f"━━━━━━━━━━━━━━━━━━\n\n"
        f"👤 <b>۴. حساب کاربری</b>\n\n"
        f"مشاهده آمار کامل حساب کاربری.\n\n"
        f"━━━━━━━━━━━━━━━━━━\n\n"
        f"📞 <b>۵. پشتیبانی</b>\n\n"
        f"ارتباط مستقیم با مدیریت <b>@{OWNER_USERNAME}</b>.\n\n"
        f"━━━━━━━━━━━━━━━━━━\n\n"
        f"⚠️ <b>قوانین:</b>\n"
        f"• استفاده از ربات = پذیرش قوانین\n"
        f"• تقلب = مسدود شدن حساب\n"
        f"• کانال‌های اجباری: {esc(channels_str)}\n"
    )
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


# -------------------- پنل مدیریت --------------------
def show_pending_withdrawals(chat_id):
    pending = list(withdrawals_col.find({"status": "pending"}).sort("created_at", -1))
    if not pending:
        bot.send_message(chat_id, "✅ هیچ درخواست برداشت در انتظاری وجود ندارد.", reply_markup=main_menu_keyboard(chat_id))
        return
    bot.send_message(chat_id, f"📋 <b>{len(pending)} درخواست در انتظار:</b>", parse_mode="HTML")
    for req in pending:
        user_link = f"<a href='tg://user?id={req['user_id']}'>{esc(req.get('first_name', 'کاربر'))}</a>"
        username_str = f"@{esc(req['username'])}" if req.get("username") else "ندارد"
        text = (
            f"💸 <b>درخواست برداشت</b>\n\n"
            f"👤 کاربر: {user_link}\n"
            f"🆔 آیدی: <code>{req['user_id']}</code>\n"
            f"🔗 یوزرنیم: {username_str}\n"
            f"💰 مقدار: <b>{req['amount']} TON</b>\n"
            f"📍 ولت: <code>{esc(req['wallet'])}</code>\n"
            f"📅 زمان: {datetime.fromtimestamp(req['created_at']).strftime('%Y-%m-%d %H:%M')}"
        )
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(
            ui_button("✅ تأیید", f"wstatus_approve_{req['_id']}", "success"),
            ui_button("❌ لغو", f"wstatus_reject_{req['_id']}", "danger"),
        )
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


def show_admin_stats(chat_id):
    total_users = users_col.count_documents({})
    total_referrals = referrals_col.count_documents({})
    total_points = sum(u.get("points", 0) for u in users_col.find({}))
    pending = withdrawals_col.count_documents({"status": "pending"})
    approved = withdrawals_col.count_documents({"status": "approved"})
    rejected = withdrawals_col.count_documents({"status": "rejected"})
    total_paid = sum(w.get("amount", 0) for w in withdrawals_col.find({"status": "approved"}))

    today = get_today_str()
    today_users = users_col.count_documents({"joined_at": {"$gte": time.time() - 86400}})
    today_referrals = referrals_col.count_documents({"date": today})

    bot_state = "🟢 روشن" if is_bot_enabled() else "🔴 خاموش"
    channels = get_required_channels()
    channels_str = "، ".join(channels) if channels else "هیچ"
    admins = get_admins()

    text = (
        f"📊 <b>آمار کاربران ربات</b>\n\n"
        f"━━━━━━━━━━━━━━━━━━\n\n"
        f"🤖 <b>وضعیت ربات:</b> {bot_state}\n"
        f"📢 <b>کانال‌های اجباری:</b> {esc(channels_str)}\n"
        f"👑 <b>تعداد ادمین‌ها:</b> {len(admins) + 1} (با مالک)\n\n"
        f"👥 <b>کاربران:</b>\n"
        f"• کل کاربران: <b>{total_users}</b>\n"
        f"• کاربران ۲۴ ساعت اخیر: <b>{today_users}</b>\n\n"
        f"🤝 <b>زیرمجموعه‌ها:</b>\n"
        f"• کل: <b>{total_referrals}</b>\n"
        f"• امروز: <b>{today_referrals}</b>\n\n"
        f"💰 <b>امتیازات:</b>\n"
        f"• کل در گردش: <b>{total_points}</b>\n"
        f"• معادل تون: <b>{total_points / POINTS_PER_TON:.4f} TON</b>\n\n"
        f"💸 <b>درخواست‌های برداشت:</b>\n"
        f"• در انتظار: <b>{pending}</b>\n"
        f"• تایید شده: <b>{approved}</b>\n"
        f"• لغو شده: <b>{rejected}</b>\n"
        f"• مجموع پرداختی: <b>{total_paid:.4f} TON</b>"
    )
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(chat_id))


def show_channels_management(chat_id):
    channels = get_required_channels()
    text = "📢 <b>مدیریت کانال‌های جوین اجباری</b>\n\n"
    if not channels:
        text += "هیچ کانالی تنظیم نشده است.\n"
    else:
        text += "📋 <b>کانال‌های فعلی:</b>\n"
        for i, ch in enumerate(channels, 1):
            text += f"{i}. {esc(ch)}\n"
    text += "\n💡 برای افزودن یا حذف کانال، از دکمه‌های زیر استفاده کنید."
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(ui_button("➕ افزودن کانال جدید", "admin_add_channel", "success"))
    for ch in channels:
        kb.add(ui_button(f"🗑 حذف {ch}", f"admin_del_channel:{ch}", "danger"))
    kb.add(ui_button("🔙 بازگشت", "admin_back_to_menu", "primary"))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


# -------------------- مدیریت ادمین‌ها (فقط مالک اصلی) --------------------
def show_admins_management(chat_id):
    admins = get_admins()
    text = (
        f"👤 <b>مدیریت ادمین‌ها</b>\n\n"
        f"━━━━━━━━━━━━━━━━━━\n\n"
        f"👑 <b>مالک اصلی:</b>\n"
        f"<a href='tg://user?id={OWNER_USER_ID}'>@{OWNER_USERNAME}</a> "
        f"(<code>{OWNER_USER_ID}</code>)\n\n"
    )
    if admins:
        text += f"📋 <b>ادمین‌های فعلی ({len(admins)}):</b>\n"
        for adm in admins:
            uid = adm.get("user_id", "")
            name = adm.get("first_name", "نامشخص")
            text += f"• <a href='tg://user?id={uid}'>{esc(name)}</a> (<code>{uid}</code>)\n"
    else:
        text += "هیچ ادمین اضافه‌شده‌ای وجود ندارد.\n"
    text += (
        f"\n━━━━━━━━━━━━━━━━━━\n\n"
        f"💡 <b>راهنما:</b>\n"
        f"• ادمین‌ها به پنل مدیریت دسترسی دارند (برداشت، آمار، کانال‌ها، خاموش/روشن)\n"
        f"• فقط مالک اصلی می‌تواند ادمین اضافه/حذف کند\n"
        f"• بعد از افزودن، ادمین باید یک‌بار /start کند تا پنل براش باز بشه"
    )
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(ui_button("➕ افزودن ادمین", "owner_add_admin", "success"))
    for adm in admins:
        uid = adm.get("user_id", "")
        name = adm.get("first_name", "نامشخص")
        kb.add(ui_button(f"🗑 حذف {name} ({uid})", f"owner_del_admin:{uid}", "danger"))
    kb.add(ui_button("🔙 بازگشت", "owner_back_to_menu", "primary"))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


# -------------------- پیام همگانی --------------------
def show_broadcast_prompt(chat_id):
    user_states[OWNER_USER_ID] = {"flow": "broadcast"}
    bot.send_message(
        chat_id,
        "📢 <b>پیام همگانی</b>\n\n"
        "لطفاً پیام خود را ارسال کنید.\n\n"
        "📎 انواع پیام مجاز: متن، عکس، ویدیو، فایل، ویس، استیکر و...\n\n"
        "⚠️ پیام برای <b>همه کاربران ربات</b> ارسال می‌شود.\n"
        "⏳ ممکن است چند دقیقه طول بکشد.\n\n"
        "🛑 برای لغو: /cancel یا دکمه «❌ لغو»",
        parse_mode="HTML",
        reply_markup=withdraw_cancel_keyboard()
    )


def do_broadcast(message):
    uid = message.from_user.id
    user_states.pop(OWNER_USER_ID, None)
    bot.reply_to(message, "⏳ در حال ارسال پیام به همه کاربران...")

    total = 0
    success = 0
    failed = 0
    all_users = list(users_col.find({}, {"user_id": 1}))

    for u in all_users:
        total += 1
        try:
            bot.copy_message(
                chat_id=int(u["user_id"]),
                from_chat_id=message.chat.id,
                message_id=message.message_id
            )
            success += 1
            time.sleep(0.05)
        except Exception:
            failed += 1

    report = (
        f"✅ <b>ارسال همگانی پایان یافت</b>\n\n"
        f"📊 <b>آمار:</b>\n"
        f"• کل کاربران: <b>{total}</b>\n"
        f"• موفق: <b>{success}</b>\n"
        f"• ناموفق: <b>{failed}</b>"
    )
    bot.send_message(message.chat.id, report, parse_mode="HTML", reply_markup=main_menu_keyboard(OWNER_USER_ID))


# -------------------- هندلر /start --------------------
@bot.message_handler(commands=["start"])
def start_handler(message):
    uid = message.from_user.id
    parts = (message.text or "").split(maxsplit=1)
    referrer_id = None
    if len(parts) > 1:
        payload = parts[1].strip()
        if payload.startswith("ref_"):
            ref_part = payload[4:]
            if ref_part.isdigit() and int(ref_part) != uid:
                referrer_id = ref_part

    save_user(message.from_user, referrer_id)

    if not is_bot_enabled() and not is_admin(uid):
        bot.send_message(message.chat.id, maintenance_message(), parse_mode="HTML")
        return

    member, failed = is_member(uid)
    if not member:
        show_join_message(message.chat.id, failed)
        return

    credit_referrer_if_needed(uid)

    welcome = (
        f"🎉 <b>سلام {esc(message.from_user.first_name)} عزیز!</b>\n\n"
        f"به <b>ربات درآمد از زیرمجموعه‌گیری</b> خوش آمدید! 🚀\n\n"
        f"━━━━━━━━━━━━━━━━━━\n\n"
        f"💡 <b>چطور درآمد کسب کنم؟</b>\n\n"
        f"👥 از بخش «زیرمجموعه‌گیری» لینک اختصاصی خود را دریافت کنید.\n"
        f"🔗 لینک را برای دوستان خود بفرستید.\n"
        f"💰 هر کاربر جدیدی که از لینک شما وارد شود، <b>{POINTS_PER_REFERRAL} امتیاز</b> می‌دهد.\n"
        f"💎 هر <b>{POINTS_PER_TON} امتیاز = 1 TON</b>\n"
        f"🎁 با رسیدن به <b>{MIN_WITHDRAWAL_POINTS} امتیاز</b>، <b>{MIN_WITHDRAWAL_TON} TON</b> برداشت کنید.\n\n"
        f"👇 <b>از منوی زیر شروع کنید:</b>"
    )
    bot.send_message(
        message.chat.id,
        welcome,
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(uid)
    )


# -------------------- هندلر /menu --------------------
@bot.message_handler(commands=["menu"])
def menu_handler(message):
    uid = message.from_user.id
    save_user(message.from_user)
    if not is_bot_enabled() and not is_admin(uid):
        bot.send_message(message.chat.id, maintenance_message(), parse_mode="HTML")
        return
    member, failed = is_member(uid)
    if not member:
        show_join_message(message.chat.id, failed)
        return
    credit_referrer_if_needed(uid)
    show_main_menu(message.chat.id, uid)


# -------------------- هندلر پیام‌های متنی --------------------
@bot.message_handler(func=lambda m: True, content_types=["text"])
def message_handler(message):
    uid = message.from_user.id
    text = (message.text or "").strip()
    save_user(message.from_user)

    # اگه مالک در حال ارسال پیام همگانی هست
    if user_states.get(uid, {}).get("flow") == "broadcast":
        if text in ("❌ لغو", "/cancel"):
            user_states.pop(uid, None)
            bot.send_message(uid, "🛑 ارسال پیام همگانی لغو شد.", reply_markup=main_menu_keyboard(uid))
            return
        do_broadcast(message)
        return

    # اگه ادمین در حال پاسخ به پیام پشتیبانی هست
    if uid in admin_reply_state and is_admin(uid):
        target_uid = admin_reply_state[uid]
        try:
            bot.send_message(
                int(target_uid),
                f"📩 <b>پاسخ مدیریت:</b>\n\n{esc(text)}",
                parse_mode="HTML"
            )
            bot.reply_to(message, "✅ پاسخ به کاربر ارسال شد.")
        except Exception as e:
            bot.reply_to(message, f"❌ خطا در ارسال پیام: {e}")
        admin_reply_state.pop(uid, None)
        return

    if not is_bot_enabled() and not is_admin(uid):
        bot.send_message(message.chat.id, maintenance_message(), parse_mode="HTML")
        return

    member, failed = is_member(uid)
    if not member:
        show_join_message(message.chat.id, failed)
        return

    state = user_states.get(uid)
    if state:
        if text in ("❌ لغو", "/cancel"):
            user_states.pop(uid, None)
            show_main_menu(message.chat.id, uid, "🛑 عملیات لغو شد.")
            return
        if state.get("flow") == "withdraw":
            handle_withdraw_input(message, state)
            return
        if state.get("flow") == "support":
            handle_support_input(message, state)
            return
        if state.get("flow") == "add_channel":
            handle_add_channel_input(message, state)
            return
        if state.get("flow") == "add_admin":
            handle_add_admin_input(message, state)
            return

    # دکمه‌های منوی اصلی
    if text == "👥 زیرمجموعه‌گیری":
        show_referral_section(message.chat.id, uid)
    elif text == "💎 تون رایگان":
        show_free_ton_section(message.chat.id, uid)
    elif text == "🛒 خرید TON":
        show_buy_ton_section(message.chat.id, uid)
    elif text == "👤 حساب کاربری":
        show_account_section(message.chat.id, uid, message.from_user)
    elif text == "📞 پشتیبانی":
        show_support_section(message.chat.id, uid)
    elif text == "📖 راهنما":
        show_guide_section(message.chat.id, uid)
    elif text == "💸 وضعیت برداشت" and is_admin(uid):
        show_pending_withdrawals(message.chat.id)
    elif text == "📊 آمار کاربران" and is_admin(uid):
        show_admin_stats(message.chat.id)
    elif text == "📢 مدیریت کانال‌ها" and is_admin(uid):
        show_channels_management(message.chat.id)
    elif text == "👤 مدیریت" and is_owner(uid):
        show_admins_management(message.chat.id)
    elif text == "📢 پیام همگانی" and is_owner(uid):
        show_broadcast_prompt(message.chat.id)
    elif text == "🔴 خاموش کردن ربات" and is_admin(uid):
        set_bot_enabled(False)
        bot.reply_to(
            message,
            "🔴 <b>ربات خاموش شد!</b>\n\nفقط ادمین‌ها دسترسی دارن.",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(uid)
        )
    elif text == "🟢 روشن کردن ربات" and is_admin(uid):
        set_bot_enabled(True)
        bot.reply_to(
            message,
            "🟢 <b>ربات روشن شد!</b>\n\nهمه کاربران دسترسی دارن.",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(uid)
        )
    elif text == "❌ لغو":
        user_states.pop(uid, None)
        show_main_menu(message.chat.id, uid)
    else:
        bot.reply_to(message, "از دکمه‌های منو استفاده کنید.", reply_markup=main_menu_keyboard(uid))


# -------------------- هندلر ورودی افزودن ادمین --------------------
def handle_add_admin_input(message, state):
    uid = message.from_user.id
    if not is_owner(uid):
        user_states.pop(uid, None)
        return
    text = (message.text or "").strip()

    if not text.isdigit():
        bot.reply_to(
            message,
            "❌ لطفاً فقط <b>آیدی عددی</b> کاربر را ارسال کنید.\n"
            "مثال: <code>123456789</code>",
            parse_mode="HTML",
            reply_markup=withdraw_cancel_keyboard()
        )
        return

    target_uid = int(text)
    if target_uid == OWNER_USER_ID:
        bot.reply_to(message, "❌ مالک اصلی از قبل ادمین است.", reply_markup=withdraw_cancel_keyboard())
        return

    first_name = "نامشخص"
    try:
        target_user = bot.get_chat(target_uid)
        first_name = target_user.first_name or "نامشخص"
    except Exception:
        pass

    success, msg = add_admin(target_uid, first_name)
    user_states.pop(uid, None)

    if success:
        bot.reply_to(
            message,
            f"✅ <b>{esc(msg)}</b>\n\n"
            f"👤 ادمین جدید: <a href='tg://user?id={target_uid}'>{esc(first_name)}</a>\n"
            f"🆔 آیدی: <code>{target_uid}</code>\n\n"
            f"⚠️ ادمین جدید باید یک بار /start کند تا پنل مدیریت براش باز بشه.",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(uid)
        )
        try:
            bot.send_message(
                target_uid,
                "🎉 <b>شما به عنوان ادمین ربات انتخاب شدید!</b>\n\n"
                "برای دسترسی به پنل مدیریت، دستور /start را بزنید.",
                parse_mode="HTML"
            )
        except Exception:
            pass
    else:
        bot.reply_to(message, f"❌ {esc(msg)}", reply_markup=main_menu_keyboard(uid))


# -------------------- هندلر ورودی برداشت --------------------
def handle_withdraw_input(message, state):
    uid = message.from_user.id
    text = (message.text or "").strip()
    step = state.get("step")

    if step == "amount":
        try:
            amount = float(text.replace(",", "").replace("٫", "."))
        except ValueError:
            bot.reply_to(message, "❌ عدد معتبر وارد کنید (مثال: <code>0.1</code>)", parse_mode="HTML", reply_markup=withdraw_cancel_keyboard())
            return
        if abs(amount - MIN_WITHDRAWAL_TON) > 0.0001:
            bot.reply_to(message, f"❌ مقدار باید دقیقاً <b>{MIN_WITHDRAWAL_TON} TON</b> باشد.", parse_mode="HTML", reply_markup=withdraw_cancel_keyboard())
            return
        state["amount"] = amount
        state["step"] = "wallet"
        user_states[uid] = state
        bot.reply_to(
            message,
            f"✅ مقدار: <b>{amount} TON</b>\n\n"
            f"📍 <b>حالا آدرس ولت تون خود را وارد کنید:</b>\n"
            f"مثال: <code>UQ...</code> یا <code>EQ...</code>",
            parse_mode="HTML",
            reply_markup=withdraw_cancel_keyboard()
        )
        return

    if step == "wallet":
        wallet = text.strip()
        if not is_valid_ton_wallet(wallet):
            bot.reply_to(message, "❌ آدرس ولت معتبر نیست.", parse_mode="HTML", reply_markup=withdraw_cancel_keyboard())
            return
        amount = state.get("amount", MIN_WITHDRAWAL_TON)
        points_deducted = state.get("points_deducted", MIN_WITHDRAWAL_POINTS)
        request_id = create_withdrawal_request(uid, amount, wallet, points_deducted)
        post_withdrawal_to_channel(request_id)
        user_states.pop(uid, None)
        bot.reply_to(
            message,
            f"✅ <b>درخواست شما ثبت شد!</b>\n\n"
            f"💰 مقدار: <b>{amount} TON</b>\n"
            f"📍 ولت: <code>{esc(wallet)}</code>\n\n"
            f"⏳ در انتظار تایید مدیریت...",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(uid)
        )
        return


# -------------------- هندلر ورودی پشتیبانی --------------------
def handle_support_input(message, state):
    uid = message.from_user.id
    text = (message.text or "").strip()

    if len(text) > 2000:
        bot.reply_to(message, "❌ پیام خیلی طولانی است (حداکثر ۲۰۰۰ کاراکتر).")
        return

    user = get_user(uid) or {}
    username = user.get("username") or message.from_user.username
    username_str = f"@{esc(username)}" if username else "ندارد"

    support_col.insert_one({
        "user_id": str(uid),
        "first_name": message.from_user.first_name or "",
        "username": username,
        "message": text,
        "created_at": time.time()
    })

    user_states.pop(uid, None)

    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(ui_button("📩 پاسخ", f"support_reply_{uid}", "success"))

    try:
        bot.send_message(
            OWNER_USER_ID,
            f"📞 <b>پیام جدید پشتیبانی</b>\n\n"
            f"👤 نام: {esc(message.from_user.first_name)}\n"
            f"🆔 آیدی: <code>{uid}</code>\n"
            f"🔗 یوزرنیم: {username_str}\n\n"
            f"💬 <b>پیام:</b>\n{esc(text)}",
            parse_mode="HTML",
            reply_markup=kb
        )
    except Exception as e:
        print(f"Error sending support to admin: {e}")

    bot.reply_to(
        message,
        "✅ <b>پیام شما برای مدیریت ارسال شد!</b>\n\nبه زودی پاسخ داده می‌شود.",
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(uid)
    )


# -------------------- هندلر ورودی افزودن کانال --------------------
def handle_add_channel_input(message, state):
    uid = message.from_user.id
    if not is_admin(uid):
        user_states.pop(uid, None)
        return
    text = (message.text or "").strip()

    channel = normalize_channel(text)
    if not channel or len(channel) < 5:
        bot.reply_to(message, "❌ آیدی کانال معتبر نیست.\nمثال: <code>@mychannel</code>", parse_mode="HTML", reply_markup=withdraw_cancel_keyboard())
        return

    try:
        bot_me = bot.get_me()
        member = bot.get_chat_member(channel, bot_me.id)
        if member.status not in ("administrator", "creator"):
            bot.reply_to(
                message,
                f"❌ <b>ربات در کانال {esc(channel)} ادمین نیست!</b>\n\nلطفاً ابتدا ربات را ادمین کنید.",
                parse_mode="HTML",
                reply_markup=withdraw_cancel_keyboard()
            )
            return
    except Exception as e:
        bot.reply_to(
            message,
            f"❌ <b>خطا در دسترسی به کانال {esc(channel)}</b>\n\n"
            f"دلایل احتمالی:\n"
            f"• آیدی کانال اشتباه است\n"
            f"• ربات در کانال ادمین نیست\n"
            f"• کانال وجود ندارد",
            parse_mode="HTML",
            reply_markup=withdraw_cancel_keyboard()
        )
        return

    channels = get_required_channels()
    if channel in channels:
        bot.reply_to(message, f"⚠️ کانال {esc(channel)} قبلاً در لیست است.", parse_mode="HTML", reply_markup=withdraw_cancel_keyboard())
        return

    channels.append(channel)
    set_required_channels(channels)
    user_states.pop(uid, None)

    bot.reply_to(
        message,
        f"✅ <b>کانال {esc(channel)} اضافه شد!</b>\n\nاز این لحظه، همه کاربران باید در این کانال هم عضو باشند.",
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(uid)
    )


# -------------------- Callback Handler --------------------
@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call):
    uid = call.from_user.id
    data = call.data or ""

    # ---------- بررسی عضویت ----------
    if data == "check_membership":
        member, failed = is_member(uid)
        if not member:
            bot.answer_callback_query(call.id, "❌ هنوز عضو همه کانال‌ها نشده‌اید!", show_alert=True)
            return
        save_user(call.from_user)
        credit_referrer_if_needed(uid)
        bot.answer_callback_query(call.id, "✅ عضویت تایید شد!")
        try:
            bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception:
            pass
        welcome = f"🎉 <b>خوش آمدی {esc(call.from_user.first_name)}!</b>\n\nبه منوی اصلی خوش آمدید:"
        show_main_menu(call.message.chat.id, uid, welcome)
        return

    # ---------- شروع برداشت ----------
    if data == "withdraw_start":
        user = get_user(uid)
        if not user or user.get("points", 0) < MIN_WITHDRAWAL_POINTS:
            bot.answer_callback_query(call.id, "❌ امتیاز کافی ندارید!", show_alert=True)
            return
        if not deduct_points(uid, MIN_WITHDRAWAL_POINTS):
            bot.answer_callback_query(call.id, "❌ خطا در کسر امتیاز!", show_alert=True)
            return
        bot.answer_callback_query(call.id, "✅ امتیاز کسر شد.")
        user_states[uid] = {
            "flow": "withdraw",
            "step": "amount",
            "points_deducted": MIN_WITHDRAWAL_POINTS
        }
        bot.send_message(
            call.message.chat.id,
            f"💎 <b>برداشت تون</b>\n\n"
            f"✅ <b>{MIN_WITHDRAWAL_POINTS} امتیاز</b> کسر شد.\n\n"
            f"📝 <b>مقدار تون موردنظر را وارد کنید:</b>\n"
            f"• حداقل و حداکثر: <b>{MIN_WITHDRAWAL_TON} TON</b>\n\n"
            f"⚠️ فقط عدد وارد کنید (مثال: <code>0.1</code>)",
            parse_mode="HTML",
            reply_markup=withdraw_cancel_keyboard()
        )
        return

    # ---------- خرید TON (افیلیت) ----------
    if data.startswith("buy_ton_"):
        try:
            idx = int(data.split("_")[2])
        except (IndexError, ValueError):
            bot.answer_callback_query(call.id, "❌ درخواست نامعتبر.", show_alert=True)
            return
        if idx < 0 or idx >= len(AFFILIATE_EXCHANGES):
            bot.answer_callback_query(call.id, "❌ صرافی پیدا نشد.", show_alert=True)
            return
        ex = AFFILIATE_EXCHANGES[idx]
        # ثبت کلیک
        try:
            affiliate_clicks_col.insert_one({
                "user_id": str(uid),
                "exchange": ex["name"],
                "clicked_at": time.time()
            })
        except Exception:
            pass
        bot.answer_callback_query(call.id, f"✅ در حال انتقال به {ex['name']}...")
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(types.InlineKeyboardButton(
            f"{ex['emoji']} رفتن به {ex['name']}",
            url=ex["url"]
        ))
        bot.send_message(
            call.message.chat.id,
            f"{ex['emoji']} <b>{ex['name']}</b>\n\n"
            f"📝 {esc(ex['description'])}\n\n"
            f"👇 برای ثبت‌نام و خرید TON، روی دکمه زیر بزنید:\n\n"
            f"🎁 با ثبت‌نام از این لینک، از <b>تخفیف کارمزد</b> بهره‌مند می‌شوید.",
            parse_mode="HTML",
            reply_markup=kb
        )
        return

    # ---------- پاسخ به پیام پشتیبانی ----------
    if data.startswith("support_reply_"):
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "⛔ دسترسی ندارید.", show_alert=True)
            return
        try:
            target_uid = data.split("_")[2]
        except IndexError:
            bot.answer_callback_query(call.id, "❌ درخواست نامعتبر.", show_alert=True)
            return
        admin_reply_state[uid] = target_uid
        bot.answer_callback_query(call.id, "📩 حالت پاسخ فعال شد.")
        bot.send_message(
            call.message.chat.id,
            f"📩 <b>پاسخ به کاربر</b> <code>{target_uid}</code>\n\n"
            f"لطفاً پاسخ خود را بنویسید. پیام شما برای کاربر ارسال می‌شود.",
            parse_mode="HTML"
        )
        return

    # ---------- مدیریت کانال‌ها ----------
    if data == "admin_add_channel":
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "⛔ دسترسی ندارید.", show_alert=True)
            return
        user_states[uid] = {"flow": "add_channel"}
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "📢 <b>افزودن کانال جدید</b>\n\n"
            "آیدی کانال را ارسال کنید:\n"
            "مثال: <code>@mychannel</code> یا <code>mychannel</code>\n\n"
            "⚠️ ربات باید در این کانال <b>ادمین</b> باشد.\n\n"
            "برای لغو: /cancel",
            parse_mode="HTML",
            reply_markup=withdraw_cancel_keyboard()
        )
        return

    if data.startswith("admin_del_channel:"):
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "⛔ دسترسی ندارید.", show_alert=True)
            return
        channel_to_delete = data.split(":", 1)[1]
        channels = get_required_channels()
        if channel_to_delete in channels:
            channels.remove(channel_to_delete)
            set_required_channels(channels)
            bot.answer_callback_query(call.id, f"✅ کانال حذف شد.")
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            show_channels_management(call.message.chat.id)
        else:
            bot.answer_callback_query(call.id, "❌ کانال پیدا نشد.", show_alert=True)
        return

    if data == "admin_back_to_menu":
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "⛔ دسترسی ندارید.", show_alert=True)
            return
        bot.answer_callback_query(call.id)
        try:
            bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception:
            pass
        show_main_menu(call.message.chat.id, uid)
        return

    # ---------- مدیریت ادمین‌ها (فقط مالک) ----------
    if data == "owner_add_admin":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "⛔ فقط مالک اصلی.", show_alert=True)
            return
        user_states[OWNER_USER_ID] = {"flow": "add_admin"}
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "👤 <b>افزودن ادمین جدید</b>\n\n"
            "لطفاً <b>آیدی عددی</b> کاربر موردنظر را ارسال کنید.\n\n"
            "💡 برای پیدا کردن آیدی عددی:\n"
            "کاربر موردنظر باید با ربات <b>@userinfobot</b> یا <b>@getmyid_bot</b> ارتباط برقرار کنه.\n\n"
            "مثال: <code>123456789</code>\n\n"
            "برای لغو: /cancel",
            parse_mode="HTML",
            reply_markup=withdraw_cancel_keyboard()
        )
        return

    if data.startswith("owner_del_admin:"):
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "⛔ فقط مالک اصلی.", show_alert=True)
            return
        target_uid = data.split(":", 1)[1]
        success, msg = remove_admin(target_uid)
        if success:
            bot.answer_callback_query(call.id, "✅ ادمین حذف شد.")
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            show_admins_management(call.message.chat.id)
            try:
                bot.send_message(
                    int(target_uid),
                    "⚠️ <b>شما از ادمین‌های ربات حذف شدید.</b>",
                    parse_mode="HTML"
                )
            except Exception:
                pass
        else:
            bot.answer_callback_query(call.id, f"❌ {msg}", show_alert=True)
        return

    if data == "owner_back_to_menu":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "⛔ فقط مالک اصلی.", show_alert=True)
            return
        bot.answer_callback_query(call.id)
        try:
            bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception:
            pass
        show_main_menu(call.message.chat.id, uid)
        return

    # ---------- تایید/رد برداشت ----------
    if data.startswith("wstatus_"):
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "⛔ دسترسی ندارید.", show_alert=True)
            return
        parts = data.split("_")
        if len(parts) != 3:
            bot.answer_callback_query(call.id, "❌ درخواست نامعتبر.", show_alert=True)
            return
        action = parts[1]
        req_id = parts[2]
        try:
            request = withdrawals_col.find_one({"_id": ObjectId(req_id)})
        except Exception:
            request = None
        if not request:
            bot.answer_callback_query(call.id, "❌ درخواست پیدا نشد.", show_alert=True)
            return
        if request.get("status") != "pending":
            bot.answer_callback_query(call.id, "❌ قبلاً پردازش شده.", show_alert=True)
            return

        if action == "approve":
            withdrawals_col.update_one(
                {"_id": request["_id"]},
                {"$set": {"status": "approved", "processed_at": time.time(), "processed_by": str(uid)}}
            )
            edit_withdrawal_channel_message(request, "approved")
            try:
                bot.send_message(
                    int(request["user_id"]),
                    f"✅ <b>واریز تون تایید شد!</b>\n\n"
                    f"💰 مقدار: <b>{request['amount']} TON</b>\n"
                    f"📍 ولت: <code>{esc(request['wallet'])}</code>\n\n"
                    f"🎉 تون به ولت شما واریز شد.",
                    parse_mode="HTML"
                )
            except Exception:
                pass
            bot.answer_callback_query(call.id, "✅ تایید شد.")
            try:
                bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
            except Exception:
                pass
            return

        if action == "reject":
            withdrawals_col.update_one(
                {"_id": request["_id"]},
                {"$set": {"status": "rejected", "processed_at": time.time(), "processed_by": str(uid)}}
            )
            points_to_refund = request.get("points_deducted", MIN_WITHDRAWAL_POINTS)
            add_points(request["user_id"], points_to_refund)
            edit_withdrawal_channel_message(request, "rejected")
            try:
                bot.send_message(
                    int(request["user_id"]),
                    f"❌ <b>درخواست برداشت شما لغو شد.</b>\n\n"
                    f"💰 مقدار: <b>{request['amount']} TON</b>\n"
                    f"🔄 <b>{points_to_refund} امتیاز</b> به حساب شما برگشت.\n\n"
                    f"برای پیگیری: @{OWNER_USERNAME}",
                    parse_mode="HTML"
                )
            except Exception:
                pass
            bot.answer_callback_query(call.id, "❌ لغو شد و امتیاز برگشت.")
            try:
                bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
            except Exception:
                pass
            return

    bot.answer_callback_query(call.id)


# -------------------- هندلر فایل‌های غیرمتنی (برای پیام همگانی) --------------------
@bot.message_handler(
    content_types=['photo', 'video', 'document', 'audio', 'voice', 'sticker', 'animation', 'video_note'],
    func=lambda m: user_states.get(m.from_user.id, {}).get("flow") == "broadcast"
)
def broadcast_media_handler(message):
    do_broadcast(message)


# -------------------- اجرای ربات --------------------
if __name__ == "__main__":
    try:
        get_bot_username()
        keep_alive()
        print("✅ Referral bot started")
        bot.infinity_polling(skip_pending=True)
    except KeyboardInterrupt:
        print("Bot stopped")
