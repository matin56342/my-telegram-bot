import os
import time
import random
import requests
from datetime import datetime, timedelta, timezone
from html import escape

import telebot
from telebot import types
from pymongo import MongoClient
from bson.objectid import ObjectId
from keep_alive import keep_alive

from mgram_helper import (
    get_sponsor_tasks,
    check_sponsor_tasks,
    build_tasks_keyboard,
    mgram_client,
)

# -------------------- تنظیمات --------------------
TOKEN = os.environ.get("TELEGRAM_TOKEN")
MONGO_URI = os.environ.get("MONGO_URI")
if not TOKEN:
    raise RuntimeError("TELEGRAM_TOKEN not set")
if not MONGO_URI:
    raise RuntimeError("MONGO_URI not set")

bot = telebot.TeleBot(TOKEN)

OWNER_USER_ID = 8204160976
OWNER_USERNAME = "SPIDER_FF1"

DEFAULT_REQUIRED_CHANNELS = ["@testhon_arz", "@testhon_ton"]
WITHDRAWAL_CHANNEL = "@testhon_ton"

# --- اقتصاد امتیاز ---
POINTS_PER_TON = 1000
MIN_WITHDRAWAL_TON = 0.1
MAX_WITHDRAWAL_TON = 0.1
MIN_WITHDRAWAL_POINTS = 100

# --- امتیازهای روزانه ---
POINTS_CHECKIN = 5
POINTS_CHECKIN_DAY7 = 20
POINTS_QUIZ = 15
SPIN_REWARDS = [5, 8, 10, 10, 12, 15, 20]
POINTS_MGRAM_TASK = 5
MGRAM_DAILY_TASK_LIMIT = 4
POINTS_PER_REFERRAL = 5
DAILY_REFERRAL_LIMIT = 20

# --- شرط‌بندی فوتبال ---
BET_AMOUNTS = [10, 20, 30]
DAILY_BET_LIMIT = 3
BET_WIN_MULTIPLIER = 2
BET_FEE_PERCENT = 5

# بانک سوالات کوییز
QUIZ_BANK = [
    {"q": "ارز دیجیتال TON متعلق به کدام شبکه است؟",
     "options": ["اتریوم", "تلگرام (The Open Network)", "بایننس اسمارت چین", "سولانا"],
     "correct": 1},
    {"q": "واحد کوچک‌ترین بخش ارز TON چه نام دارد؟",
     "options": ["Satoshi", "Wei", "NanoTON", "Lamport"],
     "correct": 2},
    {"q": "تلگرام در کدام سال شبکه TON را معرفی کرد؟",
     "options": ["2017", "2018", "2020", "2022"],
     "correct": 1},
    {"q": "کیف پول معروف برای نگهداری TON کدام است؟",
     "options": ["MetaMask", "Tonkeeper", "Trust Wallet", "Exodus"],
     "correct": 1},
    {"q": "کدام پروتکل استیکینگ TON شناخته‌شده‌تر است؟",
     "options": ["Lido", "Tonstakers", "Rocket Pool", "Marinade"],
     "correct": 1},
    {"q": "بلاک‌چین TON از چه مکانیزم اجماعی استفاده می‌کند؟",
     "options": ["Proof of Work", "Proof of Stake", "Delegated PoS", "Byzantine Fault Tolerant PoS"],
     "correct": 3},
    {"q": "عبارت UQ در آدرس ولت TON نشان‌دهنده چیست؟",
     "options": ["نوع آدرس (غیرقابل‌بازگشت)", "شبکه تست", "کیف پول سرد", "قرارداد هوشمند"],
     "correct": 0},
    {"q": "کدام ربات تلگرامی بر پایه TON محبوب شد و توکن Notcoin را معرفی کرد؟",
     "options": ["Hamster Kombat", "Notcoin", "Catizen", "Yescoin"],
     "correct": 1},
    {"q": "واحد محاسبه کارمزد شبکه TON چیست؟",
     "options": ["Gas", "TON", "Jetton", "NanoTON"],
     "correct": 1},
    {"q": "در TON، توکن‌های روی شبکه چه نامیده می‌شوند؟",
     "options": ["ERC-20", "BEP-20", "Jettons", "SPL"],
     "correct": 2},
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
admins_col = db["ref_admins"]
daily_checks_col = db["daily_checks"]
spins_col = db["spins"]
quizzes_col = db["quizzes"]
mgram_logs_col = db["mgram_task_logs"]
football_bets_col = db["football_bets"]

user_states = {}
admin_reply_state = {}
BOT_USERNAME = ""

IRAN_TZ = timezone(timedelta(hours=3, minutes=30))

# خط جداکننده مدرن
DIV = "━━━━━━━━━━━━━━━"


# -------------------- ابزارهای کمکی --------------------
def esc(v):
    return escape(str(v if v is not None else ""))


def is_owner(uid):
    return str(uid) == str(OWNER_USER_ID)


def is_admin(uid):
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
    """
    دکمه مدرن با رنگ‌بندی شیشه‌ای:
    - success = 🟢 سبز
    - danger  = 🔴 قرمز
    - warning = 🟡 زرد
    - primary = 🔵 آبی
    """
    emoji_map = {
        "success": "🟢",
        "danger": "🔴",
        "warning": "🟡",
        "primary": "🔵",
    }
    prefix = emoji_map.get(color, "")
    styled_text = f"{prefix} {text}" if prefix else text
    try:
        return types.InlineKeyboardButton(styled_text, callback_data=callback_data, style=color)
    except TypeError:
        return types.InlineKeyboardButton(styled_text, callback_data=callback_data)


def url_button(text, url, color="primary"):
    """دکمه لینک با رنگ‌بندی شیشه‌ای"""
    emoji_map = {
        "success": "🟢",
        "danger": "🔴",
        "warning": "🟡",
        "primary": "🔵",
    }
    prefix = emoji_map.get(color, "")
    styled_text = f"{prefix} {text}" if prefix else text
    try:
        return types.InlineKeyboardButton(styled_text, url=url, style=color)
    except TypeError:
        return types.InlineKeyboardButton(styled_text, url=url)


def get_today_str():
    return datetime.now(IRAN_TZ).strftime("%Y-%m-%d")


def get_yesterday_str():
    return (datetime.now(IRAN_TZ) - timedelta(days=1)).strftime("%Y-%m-%d")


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


def get_ton_price_usd():
    try:
        r = requests.get(
            "https://api.coingecko.com/api/v3/simple/price?ids=the-open-network&vs_currencies=usd",
            timeout=5
        )
        data = r.json()
        return data.get("the-open-network", {}).get("usd")
    except Exception:
        return None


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
        f"🛠 <b>ربات موقتاً در حال به‌روزرسانی است.</b>\n\n"
        f"{DIV}\n"
        f"در حال حاضر امکان استفاده از خدمات وجود ندارد.\n"
        f"لطفاً کمی بعد دوباره مراجعه کنید. 🌱"
    )


# -------------------- منوی اصلی --------------------
def main_menu_keyboard(user_id):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        types.KeyboardButton("📅 چک‌این روزانه"),
        types.KeyboardButton("🎰 چرخ شانس"),
        types.KeyboardButton("🧠 کوییز روزانه"),
        types.KeyboardButton("⚽ شرط‌بندی فوتبال"),
        types.KeyboardButton("📢 تسک‌های درآمدی"),
        types.KeyboardButton("💎 امتیاز و برداشت"),
        types.KeyboardButton("📈 قیمت TON"),
        types.KeyboardButton("👥 دعوت دوستان"),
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
    text = (
        f"🔒 <b>برای استفاده از ربات، ابتدا در کانال‌های زیر عضو شوید:</b>\n\n"
        f"{DIV}\n"
    )
    for ch in failed_channels:
        text += f"  • {esc(ch)}\n"
    text += f"\n💡 پس از عضویت، دکمه «بررسی عضویت» را بزنید."
    kb = types.InlineKeyboardMarkup(row_width=1)
    for ch in failed_channels:
        kb.add(url_button(f"📢 عضویت در {ch}", f"https://t.me/{ch.lstrip('@')}", "primary"))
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
            "last_seen": time.time(),
            "total_quizzes_correct": 0,
            "total_spins": 0,
            "total_mgram_tasks": 0,
            "total_points_earned": 0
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
    if amount == 0:
        return
    inc_fields = {"points": amount}
    if amount > 0:
        inc_fields["total_points_earned"] = amount
    users_col.update_one(
        {"user_id": str(uid)},
        {
            "$inc": inc_fields,
            "$setOnInsert": {
                "first_name": "مدیریت" if is_owner(uid) else "",
                "username": "",
                "referred_by": None,
                "referred_credited": True,
                "joined_at": time.time(),
                "last_seen": time.time(),
                "total_quizzes_correct": 0,
                "total_spins": 0,
                "total_mgram_tasks": 0
            }
        },
        upsert=True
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
        users_col.update_one({"user_id": uid}, {"$set": {"referred_credited": True}})
        return False
    referrer = get_user(referrer_id)
    if not referrer:
        users_col.update_one({"user_id": uid}, {"$set": {"referred_credited": True}})
        return False

    today = get_today_str()
    today_count = referrals_col.count_documents({"referrer_id": str(referrer_id), "date": today})
    if today_count >= DAILY_REFERRAL_LIMIT:
        users_col.update_one({"user_id": uid}, {"$set": {"referred_credited": True}})
        return False

    referrals_col.insert_one({
        "referrer_id": str(referrer_id),
        "referred_id": uid,
        "date": today,
        "points": POINTS_PER_REFERRAL,
        "created_at": time.time()
    })
    add_points(referrer_id, POINTS_PER_REFERRAL)
    users_col.update_one({"user_id": uid}, {"$set": {"referred_credited": True}})

    try:
        new_points = get_user(referrer_id).get("points", 0)
        bot.send_message(
            int(referrer_id),
            f"🎉 <b>یک زیرمجموعه جدید!</b>\n\n"
            f"{DIV}\n"
            f"👤 کاربر جدید با لینک شما عضو شد.\n"
            f"💰 <b>+{POINTS_PER_REFERRAL} امتیاز</b> به حساب شما اضافه شد.\n"
            f"📊 مجموع امتیازات: <b>{new_points}</b>\n"
            f"💎 معادل تون: <b>{new_points / POINTS_PER_TON:.4f} TON</b>",
            parse_mode="HTML"
        )
    except Exception:
        pass
    return True


# -------------------- چک‌این روزانه --------------------
def show_daily_checkin(chat_id, uid):
    today = get_today_str()
    existing = daily_checks_col.find_one({"user_id": str(uid), "date": today})

    if existing:
        text = (
            f"📅 <b>چک‌این روزانه</b>\n\n"
            f"{DIV}\n"
            f"✅ شما امروز چک‌این کرده‌اید!\n"
            f"💰 امتیاز امروز: <b>+{existing.get('points', 0)}</b>\n"
            f"🔥 استریک فعلی: <b>{existing.get('streak', 1)}</b> روز\n\n"
            f"⏳ فردا دوباره سر بزن تا استریک‌ات ادامه پیدا کند!"
        )
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))
        return

    yesterday = get_yesterday_str()
    yesterday_check = daily_checks_col.find_one({"user_id": str(uid), "date": yesterday})

    if yesterday_check:
        new_streak = yesterday_check.get("streak", 1) + 1
    else:
        new_streak = 1

    reward = POINTS_CHECKIN_DAY7 if (new_streak % 7 == 0) else POINTS_CHECKIN
    daily_checks_col.insert_one({
        "user_id": str(uid),
        "date": today,
        "streak": new_streak,
        "points": reward,
        "created_at": time.time()
    })
    add_points(uid, reward)

    bonus_text = ""
    if new_streak % 7 == 0:
        bonus_text = f"\n🎁 <b>جایزه استریک ۷ روزه:</b> +{POINTS_CHECKIN_DAY7} امتیاز!"

    text = (
        f"📅 <b>چک‌این روزانه</b>\n\n"
        f"{DIV}\n"
        f"✅ چک‌این موفق!\n"
        f"💰 <b>+{reward} امتیاز</b> به حساب شما اضافه شد.\n"
        f"🔥 استریک فعلی: <b>{new_streak}</b> روز{bonus_text}\n\n"
        f"📊 امتیاز کل: <b>{get_user(uid).get('points', 0)}</b>"
    )
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


# -------------------- چرخ شانس --------------------
def show_lucky_spin(chat_id, uid):
    today = get_today_str()
    existing = spins_col.find_one({"user_id": str(uid), "date": today})
    if existing:
        text = (
            f"🎰 <b>چرخ شانس روزانه</b>\n\n"
            f"{DIV}\n"
            f"⏳ امروز از چرخ شانس استفاده کرده‌اید!\n"
            f"🎁 جایزه امروز: <b>+{existing.get('reward', 0)} امتیاز</b>\n\n"
            f"فردا دوباره شانس خود را امتحان کنید!"
        )
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))
        return

    reward = random.choice(SPIN_REWARDS)
    spins_col.insert_one({
        "user_id": str(uid),
        "date": today,
        "reward": reward,
        "created_at": time.time()
    })
    add_points(uid, reward)
    users_col.update_one({"user_id": str(uid)}, {"$inc": {"total_spins": 1}})

    text = (
        f"🎰 <b>چرخ شانس</b>\n\n"
        f"{DIV}\n"
        f"🎉 مبارک باشد!\n"
        f"🎁 جایزه شما: <b>+{reward} امتیاز</b>\n\n"
        f"📊 امتیاز کل: <b>{get_user(uid).get('points', 0)}</b>"
    )
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


# -------------------- کوییز روزانه --------------------
def show_daily_quiz(chat_id, uid):
    today = get_today_str()
    existing = quizzes_col.find_one({"user_id": str(uid), "date": today})
    if existing:
        status = "✅ درست" if existing.get("correct") else "❌ غلط"
        text = (
            f"🧠 <b>کوییز روزانه</b>\n\n"
            f"{DIV}\n"
            f"شما امروز به کوییز پاسخ داده‌اید.\n"
            f"نتیجه: {status}\n\n"
            f"📅 فردا کوییز جدید در انتظار شماست!"
        )
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))
        return

    q_idx = int(today.replace("-", "")) % len(QUIZ_BANK)
    q = QUIZ_BANK[q_idx]

    text = (
        f"🧠 <b>کوییز روزانه</b>\n\n"
        f"{DIV}\n"
        f"❓ <b>{esc(q['q'])}</b>\n\n"
        f"💡 پاسخ درست = <b>+{POINTS_QUIZ} امتیاز</b>\n\n"
        f"👇 گزینه صحیح را انتخاب کنید:"
    )
    kb = types.InlineKeyboardMarkup(row_width=2)
    for i, opt in enumerate(q["options"]):
        kb.add(ui_button(f"{'ABCD'[i]}) {opt}", f"quiz_ans:{q_idx}:{i}", "primary"))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


# -------------------- شرط‌بندی فوتبال --------------------
def show_football_betting(chat_id, uid):
    today = get_today_str()
    today_bets = football_bets_col.count_documents({"user_id": str(uid), "date": today})
    remaining_bets = max(0, DAILY_BET_LIMIT - today_bets)

    if remaining_bets == 0:
        bot.send_message(
            chat_id,
            f"⚽ <b>شرط‌بندی فوتبال</b>\n\n"
            f"{DIV}\n"
            f"❌ سهمیه امروز شما تکمیل شده است ({DAILY_BET_LIMIT} شرط در روز).\n\n"
            f"📅 فردا دوباره شانس خود را امتحان کنید!",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(uid)
        )
        return

    user = get_user(uid)
    points = user.get("points", 0) if user else 0
    if points < min(BET_AMOUNTS):
        bot.send_message(
            chat_id,
            f"⚽ <b>شرط‌بندی فوتبال</b>\n\n"
            f"{DIV}\n"
            f"❌ امتیاز کافی ندارید.\n"
            f"حداقل امتیاز برای شرط‌بندی: <b>{min(BET_AMOUNTS)}</b>\n"
            f"💰 امتیاز فعلی شما: <b>{points}</b>",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(uid)
        )
        return

    text = (
        f"⚽ <b>شرط‌بندی فوتبال</b>\n\n"
        f"{DIV}\n"
        f"🎯 <b>قوانین:</b>\n"
        f"  • پیش‌بینی: گل می‌شود یا نمی‌شود\n"
        f"  • در صورت برد: مبلغ شرط <b>× 2</b> (منهای ۵٪ کارمزد)\n"
        f"  • در صورت باخت: کل مبلغ شرط از دست می‌رود\n"
        f"  • سقف روزانه: <b>{DAILY_BET_LIMIT}</b> شرط\n\n"
        f"📊 سهمیه امروز: <b>{remaining_bets}</b> از <b>{DAILY_BET_LIMIT}</b>\n"
        f"💰 امتیاز فعلی شما: <b>{points}</b>\n\n"
        f"👇 <b>مبلغ شرط را انتخاب کنید:</b>"
    )
    kb = types.InlineKeyboardMarkup(row_width=3)
    for amt in BET_AMOUNTS:
        if points >= amt:
            kb.add(ui_button(f"{amt} امتیاز", f"bet_amount:{amt}", "success"))
        else:
            kb.add(ui_button(f"{amt} امتیاز", f"bet_insufficient:{amt}", "danger"))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


# -------------------- تسک‌های MGRAM --------------------
def show_mgram_tasks_section(chat_id, uid):
    tasks = get_sponsor_tasks(uid)
    if not tasks:
        text = (
            f"📢 <b>تسک‌های درآمدی</b>\n\n"
            f"{DIV}\n"
            f"⏳ در حال حاضر تسک فعالی برای شما وجود ندارد.\n"
            f"لطفاً کمی بعد دوباره سر بزنید.\n\n"
            f"💡 در این بخش با انجام تسک‌های تبلیغاتی، هم امتیاز می‌گیرید و هم از رشد ربات حمایت می‌کنید."
        )
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))
        return

    today = get_today_str()
    done_today = mgram_logs_col.count_documents({"user_id": str(uid), "date": today})
    remaining = max(0, MGRAM_DAILY_TASK_LIMIT - done_today)

    text = (
        f"📢 <b>تسک‌های درآمدی MGRAM</b>\n\n"
        f"{DIV}\n"
        f"💡 هر تسک تاییدشده = <b>+{POINTS_MGRAM_TASK} امتیاز</b>\n"
        f"📊 سهمیه امروز شما: <b>{done_today}/{MGRAM_DAILY_TASK_LIMIT}</b>\n\n"
        f"👇 روی لینک‌های زیر عضو شوید، سپس دکمه «بررسی تسک‌ها» را بزنید:"
    )
    kb = build_tasks_keyboard(tasks, "mgram_daily")
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


# -------------------- قیمت TON --------------------
def show_ton_price(chat_id, uid):
    price = get_ton_price_usd()
    user = get_user(uid) or {}
    points = user.get("points", 0)
    ton_value = points / POINTS_PER_TON

    if price:
        text = (
            f"📈 <b>قیمت لحظه‌ای TON</b>\n\n"
            f"{DIV}\n"
            f"💵 قیمت: <b>{price:.4f} دلار</b>\n\n"
            f"💰 <b>امتیاز شما:</b> {points}\n"
            f"💎 <b>معادل TON:</b> {ton_value:.4f} TON\n"
            f"💵 <b>ارزش دلاری:</b> {ton_value * price:.4f} دلار"
        )
    else:
        text = (
            f"📈 <b>قیمت TON</b>\n\n"
            f"{DIV}\n"
            f"⚠️ در حال حاضر دریافت قیمت ممکن نیست.\n"
            f"لطفاً کمی بعد دوباره امتحان کنید.\n\n"
            f"💰 امتیاز شما: <b>{points}</b>\n"
            f"💎 معادل TON: <b>{ton_value:.4f} TON</b>"
        )
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


# -------------------- دعوت دوستان --------------------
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
        f"👥 <b>دعوت دوستان</b>\n\n"
        f"{DIV}\n"
        f"🔗 <b>لینک اختصاصی شما:</b>\n"
        f"<code>{esc(ref_link)}</code>\n\n"
        f"📊 <b>آمار شما:</b>\n"
        f"  • کل دعوت‌ها: <b>{total_count}</b> نفر\n"
        f"  • امروز: <b>{today_count}</b> از <b>{DAILY_REFERRAL_LIMIT}</b> نفر\n"
        f"  • 💰 امتیاز فعلی: <b>{points}</b>\n\n"
        f"💡 هر عضو جدید = <b>+{POINTS_PER_REFERRAL} امتیاز</b>\n"
        f"⚠️ سقف روزانه: <b>{DAILY_REFERRAL_LIMIT}</b> نفر"
    )
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(url_button(
        "📤 اشتراک‌گذاری لینک",
        f"https://t.me/share/url?url={ref_link}&text=🎁 با این لینک عضو شو و امتیاز بگیر!",
        "primary"
    ))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


# -------------------- امتیاز و برداشت --------------------
def show_free_ton_section(chat_id, uid):
    user = get_user(uid)
    if not user:
        bot.send_message(chat_id, "❌ خطا.", reply_markup=main_menu_keyboard(uid))
        return
    points = user.get("points", 0)
    ton_value = points / POINTS_PER_TON
    text = (
        f"💎 <b>امتیاز و برداشت</b>\n\n"
        f"{DIV}\n"
        f"💰 <b>امتیاز فعلی:</b> {points}\n"
        f"💎 <b>معادل تون:</b> {ton_value:.4f} TON\n\n"
        f"📌 <b>قوانین برداشت:</b>\n"
        f"  • حداقل امتیاز: <b>{MIN_WITHDRAWAL_POINTS}</b> ({MIN_WITHDRAWAL_TON} TON)\n"
        f"  • حداکثر در هر بار: <b>{MAX_WITHDRAWAL_TON} TON</b>\n"
        f"  • پس از درخواست، مدیریت ولت شما را بررسی و تون را واریز می‌کند\n\n"
    )
    kb = types.InlineKeyboardMarkup(row_width=1)
    if points >= MIN_WITHDRAWAL_POINTS:
        text += "✅ <b>شما می‌توانید برداشت کنید!</b>"
        kb.add(ui_button(f"💸 برداشت {MIN_WITHDRAWAL_TON} TON", "withdraw_start", "success"))
    else:
        remaining = MIN_WITHDRAWAL_POINTS - points
        text += f"❌ <b>امتیاز کافی ندارید.</b>\n<b>{remaining}</b> امتیاز دیگر نیاز دارید."
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


# -------------------- حساب کاربری --------------------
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

    last_check = daily_checks_col.find_one({"user_id": str(uid)}, sort=[("created_at", -1)])
    streak = last_check.get("streak", 0) if last_check else 0

    quizzes_correct = user.get("total_quizzes_correct", 0)
    spins_count = user.get("total_spins", 0)
    mgram_tasks_count = user.get("total_mgram_tasks", 0)

    username = f"@{esc(user['username'])}" if user.get("username") else "ندارد"
    joined_date = datetime.fromtimestamp(user.get("joined_at", 0)).strftime("%Y-%m-%d")

    text = (
        f"👤 <b>حساب کاربری</b>\n\n"
        f"{DIV}\n"
        f"🆔 آیدی: <code>{uid}</code>\n"
        f"📛 نام: {esc(user.get('first_name', tg_user.first_name))}\n"
        f"🔗 یوزرنیم: {username}\n"
        f"📅 تاریخ عضویت: {joined_date}\n\n"
        f"{DIV}\n"
        f"💰 <b>امتیاز فعلی:</b> {points}\n"
        f"💎 <b>معادل تون:</b> {points / POINTS_PER_TON:.4f} TON\n\n"
        f"📊 <b>فعالیت‌ها:</b>\n"
        f"  🔥 استریک: <b>{streak}</b> روز\n"
        f"  🧠 کوییز درست: <b>{quizzes_correct}</b>\n"
        f"  🎰 چرخش‌ها: <b>{spins_count}</b>\n"
        f"  📢 تسک‌های تاییدشده: <b>{mgram_tasks_count}</b>\n"
        f"  👥 دعوت‌ها: <b>{total_refs}</b> نفر\n"
        f"  💸 مجموع برداشت: <b>{total_withdrawn:.4f} TON</b>"
    )
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


# -------------------- پشتیبانی و راهنما --------------------
def show_support_section(chat_id, uid):
    user_states[uid] = {"flow": "support"}
    bot.send_message(
        chat_id,
        f"📞 <b>ارتباط با پشتیبانی</b>\n\n"
        f"{DIV}\n"
        f"لطفاً پیام خود را بنویسید تا برای مدیریت ارسال شود.\n\n"
        f"👤 <b>مدیریت:</b> @{OWNER_USERNAME}\n"
        f"⚠️ پیام شما به صورت ناشناس برای مدیریت ارسال می‌شود.",
        parse_mode="HTML",
        reply_markup=support_cancel_keyboard()
    )


def show_guide_section(chat_id, uid):
    channels = get_required_channels()
    channels_str = "، ".join(channels) if channels else "هیچ کانالی تنظیم نشده"
    text = (
        f"📖 <b>راهنمای کامل ربات</b>\n\n"
        f"{DIV}\n\n"
        f"📅 <b>۱. چک‌این روزانه</b>\n"
        f"  • روزانه <b>+{POINTS_CHECKIN} امتیاز</b>\n"
        f"  • روز هفتم استریک: <b>+{POINTS_CHECKIN_DAY7} امتیاز</b>\n\n"
        f"🧠 <b>۲. کوییز روزانه</b>\n"
        f"  • پاسخ درست: <b>+{POINTS_QUIZ} امتیاز</b>\n\n"
        f"🎰 <b>۳. چرخ شانس</b>\n"
        f"  • روزانه یک بار، جایزه <b>{min(SPIN_REWARDS)} تا {max(SPIN_REWARDS)} امتیاز</b>\n\n"
        f"⚽ <b>۴. شرط‌بندی فوتبال</b>\n"
        f"  • مبلغ شرط: <b>{'، '.join(str(a) for a in BET_AMOUNTS)} امتیاز</b>\n"
        f"  • پیش‌بینی: گل می‌شود / گل نمی‌شود\n"
        f"  • برد: ضربدر <b>{BET_WIN_MULTIPLIER}</b> (منهای <b>{BET_FEE_PERCENT}٪</b> کارمزد)\n"
        f"  • باخت: از دست رفتن کل مبلغ شرط\n"
        f"  • سقف روزانه: <b>{DAILY_BET_LIMIT}</b> شرط\n\n"
        f"📢 <b>۵. تسک‌های درآمدی MGRAM</b>\n"
        f"  • هر تسک تاییدشده: <b>+{POINTS_MGRAM_TASK} امتیاز</b>\n"
        f"  • سقف روزانه: <b>{MGRAM_DAILY_TASK_LIMIT}</b> تسک\n\n"
        f"👥 <b>۶. دعوت دوستان</b>\n"
        f"  • هر عضو جدید: <b>+{POINTS_PER_REFERRAL} امتیاز</b>\n"
        f"  • سقف روزانه: <b>{DAILY_REFERRAL_LIMIT}</b> نفر\n\n"
        f"{DIV}\n\n"
        f"💎 <b>قوانین برداشت:</b>\n"
        f"  • <b>{POINTS_PER_TON} امتیاز = 1 TON</b>\n"
        f"  • حداقل برداشت: <b>{MIN_WITHDRAWAL_POINTS} امتیاز</b> ({MIN_WITHDRAWAL_TON} TON)\n"
        f"  • پس از تایید مدیریت، تون واریز می‌شود\n\n"
        f"{DIV}\n\n"
        f"📞 <b>پشتیبانی:</b> @{OWNER_USERNAME}\n"
        f"📢 <b>کانال‌های اجباری:</b> {esc(channels_str)}"
    )
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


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
        f"{DIV}\n"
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
            f"{DIV}\n"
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
    today_checkins = daily_checks_col.count_documents({"date": today})
    today_spins = spins_col.count_documents({"date": today})
    today_quizzes = quizzes_col.count_documents({"date": today})
    today_mgram = mgram_logs_col.count_documents({"date": today})
    today_bets = football_bets_col.count_documents({"date": today})
    today_bet_fees = sum(b.get("fee", 0) for b in football_bets_col.find({"date": today}))

    bot_state = "🟢 روشن" if is_bot_enabled() else "🔴 خاموش"
    channels = get_required_channels()
    channels_str = "، ".join(channels) if channels else "هیچ"
    admins = get_admins()

    text = (
        f"📊 <b>آمار کاربران ربات</b>\n\n"
        f"{DIV}\n\n"
        f"🤖 <b>وضعیت ربات:</b> {bot_state}\n"
        f"📢 <b>کانال‌های اجباری:</b> {esc(channels_str)}\n"
        f"👑 <b>تعداد ادمین‌ها:</b> {len(admins) + 1}\n\n"
        f"{DIV}\n\n"
        f"👥 <b>کاربران:</b>\n"
        f"  • کل کاربران: <b>{total_users}</b>\n"
        f"  • کاربران ۲۴ ساعت اخیر: <b>{today_users}</b>\n\n"
        f"📅 <b>فعالیت امروز:</b>\n"
        f"  • چک‌این: <b>{today_checkins}</b>\n"
        f"  • چرخش شانس: <b>{today_spins}</b>\n"
        f"  • کوییز: <b>{today_quizzes}</b>\n"
        f"  • تسک MGRAM: <b>{today_mgram}</b>\n"
        f"  • شرط‌بندی فوتبال: <b>{today_bets}</b> (کارمزد: {today_bet_fees})\n"
        f"  • دعوت: <b>{today_referrals}</b>\n\n"
        f"{DIV}\n\n"
        f"💰 <b>امتیازات:</b>\n"
        f"  • کل در گردش: <b>{total_points}</b>\n"
        f"  • معادل تون: <b>{total_points / POINTS_PER_TON:.4f} TON</b>\n\n"
        f"💸 <b>درخواست‌های برداشت:</b>\n"
        f"  • در انتظار: <b>{pending}</b>\n"
        f"  • تایید شده: <b>{approved}</b>\n"
        f"  • لغو شده: <b>{rejected}</b>\n"
        f"  • مجموع پرداختی: <b>{total_paid:.4f} TON</b>"
    )
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(chat_id))


def show_channels_management(chat_id):
    channels = get_required_channels()
    text = f"📢 <b>مدیریت کانال‌های جوین اجباری</b>\n\n{DIV}\n\n"
    if not channels:
        text += "هیچ کانالی تنظیم نشده است.\n"
    else:
        text += "📋 <b>کانال‌های فعلی:</b>\n"
        for i, ch in enumerate(channels, 1):
            text += f"  {i}. {esc(ch)}\n"
    text += "\n💡 برای افزودن یا حذف کانال، از دکمه‌های زیر استفاده کنید."
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(ui_button("➕ افزودن کانال جدید", "admin_add_channel", "success"))
    for ch in channels:
        kb.add(ui_button(f"🗑 حذف {ch}", f"admin_del_channel:{ch}", "danger"))
    kb.add(ui_button("🔙 بازگشت", "admin_back_to_menu", "primary"))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


def show_admins_management(chat_id):
    admins = get_admins()
    text = (
        f"👤 <b>مدیریت ادمین‌ها</b>\n\n"
        f"{DIV}\n\n"
        f"👑 <b>مالک اصلی:</b>\n"
        f"<a href='tg://user?id={OWNER_USER_ID}'>@{OWNER_USERNAME}</a> "
        f"(<code>{OWNER_USER_ID}</code>)\n\n"
    )
    if admins:
        text += f"📋 <b>ادمین‌های فعلی ({len(admins)}):</b>\n"
        for adm in admins:
            uid = adm.get("user_id", "")
            name = adm.get("first_name", "نامشخص")
            text += f"  • <a href='tg://user?id={uid}'>{esc(name)}</a> (<code>{uid}</code>)\n"
    else:
        text += "هیچ ادمین اضافه‌شده‌ای وجود ندارد.\n"
    text += (
        f"\n{DIV}\n\n"
        f"💡 <b>راهنما:</b>\n"
        f"  • ادمین‌ها به پنل مدیریت دسترسی دارند\n"
        f"  • فقط مالک اصلی می‌تواند ادمین اضافه/حذف کند\n"
        f"  • بعد از افزودن، ادمین باید یک‌بار /start کند"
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
        f"📢 <b>پیام همگانی</b>\n\n"
        f"{DIV}\n"
        f"لطفاً پیام خود را ارسال کنید.\n\n"
        f"📎 انواع پیام مجاز: متن، عکس، ویدیو، فایل، ویس، استیکر و...\n\n"
        f"⚠️ پیام برای <b>همه کاربران ربات</b> ارسال می‌شود.\n"
        f"⏳ ممکن است چند دقیقه طول بکشد.\n\n"
        f"🛑 برای لغو: /cancel یا دکمه «لغو»",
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
        f"{DIV}\n\n"
        f"📊 <b>آمار:</b>\n"
        f"  • کل کاربران: <b>{total}</b>\n"
        f"  • موفق: <b>{success}</b>\n"
        f"  • ناموفق: <b>{failed}</b>"
    )
    bot.send_message(message.chat.id, report, parse_mode="HTML", reply_markup=main_menu_keyboard(OWNER_USER_ID))


# -------------------- /start --------------------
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
        f"به <b>ربات درآمد روزانه TON</b> خوش آمدید! 🚀\n\n"
        f"{DIV}\n\n"
        f"💡 <b>چطور روزانه امتیاز بگیرم؟</b>\n\n"
        f"  📅 چک‌این روزانه: <b>+{POINTS_CHECKIN}</b>\n"
        f"  🧠 کوییز روزانه: <b>+{POINTS_QUIZ}</b>\n"
        f"  🎰 چرخ شانس: <b>+{min(SPIN_REWARDS)} تا {max(SPIN_REWARDS)}</b>\n"
        f"  ⚽ شرط‌بندی فوتبال: <b>تا ۳ بار در روز</b>\n"
        f"  📢 تسک‌های درآمدی: تا <b>+{MGRAM_DAILY_TASK_LIMIT * POINTS_MGRAM_TASK}</b>\n"
        f"  👥 دعوت دوستان: <b>+{POINTS_PER_REFERRAL}</b> به ازای هر نفر\n\n"
        f"{DIV}\n\n"
        f"💎 <b>{MIN_WITHDRAWAL_POINTS} امتیاز = {MIN_WITHDRAWAL_TON} TON</b>\n\n"
        f"👇 <b>از منوی زیر شروع کنید:</b>"
    )
    bot.send_message(
        message.chat.id,
        welcome,
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(uid)
    )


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


# -------------------- پیام‌های متنی --------------------
@bot.message_handler(func=lambda m: True, content_types=["text"])
def message_handler(message):
    uid = message.from_user.id
    text = (message.text or "").strip()
    save_user(message.from_user)

    if user_states.get(uid, {}).get("flow") == "broadcast":
        if text in ("❌ لغو", "/cancel"):
            user_states.pop(uid, None)
            bot.send_message(uid, "🛑 ارسال پیام همگانی لغو شد.", reply_markup=main_menu_keyboard(uid))
            return
        do_broadcast(message)
        return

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
            if state.get("flow") == "withdraw":
                refund = state.get("points_deducted", MIN_WITHDRAWAL_POINTS)
                add_points(uid, refund)
                user_states.pop(uid, None)
                show_main_menu(message.chat.id, uid, f"🛑 عملیات لغو شد و {refund} امتیاز به حساب شما برگشت.")
                return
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
    if text == "📅 چک‌این روزانه":
        show_daily_checkin(message.chat.id, uid)
    elif text == "🎰 چرخ شانس":
        show_lucky_spin(message.chat.id, uid)
    elif text == "🧠 کوییز روزانه":
        show_daily_quiz(message.chat.id, uid)
    elif text == "⚽ شرط‌بندی فوتبال":
        show_football_betting(message.chat.id, uid)
    elif text == "📢 تسک‌های درآمدی":
        show_mgram_tasks_section(message.chat.id, uid)
    elif text == "💎 امتیاز و برداشت":
        show_free_ton_section(message.chat.id, uid)
    elif text == "📈 قیمت TON":
        show_ton_price(message.chat.id, uid)
    elif text == "👥 دعوت دوستان":
        show_referral_section(message.chat.id, uid)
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


# -------------------- افزودن ادمین --------------------
def handle_add_admin_input(message, state):
    uid = message.from_user.id
    if not is_owner(uid):
        user_states.pop(uid, None)
        return
    text = (message.text or "").strip()

    if not text.isdigit():
        bot.reply_to(
            message,
            "❌ لطفاً فقط <b>آیدی عددی</b> کاربر را ارسال کنید.\nمثال: <code>123456789</code>",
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
            f"⚠️ ادمین جدید باید یک بار /start کند.",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(uid)
        )
        try:
            bot.send_message(
                target_uid,
                "🎉 <b>شما به عنوان ادمین ربات انتخاب شدید!</b>\n\nبرای دسترسی به پنل مدیریت، دستور /start را بزنید.",
                parse_mode="HTML"
            )
        except Exception:
            pass
    else:
        bot.reply_to(message, f"❌ {esc(msg)}", reply_markup=main_menu_keyboard(uid))


# -------------------- برداشت --------------------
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
            f"{DIV}\n"
            f"💰 مقدار: <b>{amount} TON</b>\n"
            f"📍 ولت: <code>{esc(wallet)}</code>\n\n"
            f"⏳ در انتظار تایید مدیریت...",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(uid)
        )
        return


# -------------------- پشتیبانی --------------------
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
            f"{DIV}\n"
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


# -------------------- افزودن کانال --------------------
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
    except Exception:
        bot.reply_to(
            message,
            f"❌ <b>خطا در دسترسی به کانال {esc(channel)}</b>\n\n"
            f"  • آیدی اشتباه است\n  • ربات ادمین نیست\n  • کانال وجود ندارد",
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
        f"✅ <b>کانال {esc(channel)} اضافه شد!</b>",
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(uid)
    )


# -------------------- Callback Handler --------------------
@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call):
    uid = call.from_user.id
    data = call.data or ""

    if not is_bot_enabled() and not is_admin(uid):
        bot.answer_callback_query(call.id, "ربات موقتاً خاموش است.", show_alert=True)
        return

    # ---------- شرط‌بندی: انتخاب مبلغ ----------
    if data.startswith("bet_amount:"):
        try:
            amt = int(data.split(":", 1)[1])
        except ValueError:
            bot.answer_callback_query(call.id, "❌ درخواست نامعتبر.", show_alert=True)
            return
        if amt not in BET_AMOUNTS:
            bot.answer_callback_query(call.id, "❌ مبلغ نامعتبر.", show_alert=True)
            return

        today = get_today_str()
        today_bets = football_bets_col.count_documents({"user_id": str(uid), "date": today})
        if today_bets >= DAILY_BET_LIMIT:
            bot.answer_callback_query(call.id, "❌ سهمیه امروز شما تکمیل شده!", show_alert=True)
            return

        user = get_user(uid)
        if not user or user.get("points", 0) < amt:
            bot.answer_callback_query(call.id, "❌ امتیاز کافی ندارید!", show_alert=True)
            return

        bot.answer_callback_query(call.id)
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.add(
            ui_button("گل می‌شود", f"bet_go:{amt}:goal", "success"),
            ui_button("گل نمی‌شود", f"bet_go:{amt}:no_goal", "danger"),
        )
        try:
            bot.edit_message_text(
                f"⚽ <b>شرط‌بندی فوتبال</b>\n\n"
                f"{DIV}\n"
                f"💰 مبلغ شرط: <b>{amt} امتیاز</b>\n\n"
                f"🎯 <b>پیش‌بینی خود را انتخاب کنید:</b>\n"
                f"  🟢 گل می‌شود\n"
                f"  🔴 گل نمی‌شود\n\n"
                f"🏆 در صورت برد: <b>{amt * BET_WIN_MULTIPLIER} امتیاز</b>\n"
                f"✂️ کارمزد: {BET_FEE_PERCENT}٪ از مبلغ برد\n"
                f"💸 در صورت باخت: از دست رفتن <b>{amt} امتیاز</b>",
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                parse_mode="HTML",
                reply_markup=kb
            )
        except Exception:
            bot.send_message(call.message.chat.id, "خطا در ویرایش پیام.", reply_markup=kb)
        return

    if data.startswith("bet_insufficient:"):
        bot.answer_callback_query(call.id, "❌ امتیاز کافی برای این مبلغ ندارید!", show_alert=True)
        return

    # ---------- شرط‌بندی: ثبت نهایی ----------
    if data.startswith("bet_go:"):
        parts = data.split(":")
        if len(parts) != 3:
            bot.answer_callback_query(call.id, "❌ درخواست نامعتبر.", show_alert=True)
            return
        try:
            amt = int(parts[1])
        except ValueError:
            bot.answer_callback_query(call.id, "❌ مبلغ نامعتبر.", show_alert=True)
            return
        choice = parts[2]
        if amt not in BET_AMOUNTS or choice not in ("goal", "no_goal"):
            bot.answer_callback_query(call.id, "❌ درخواست نامعتبر.", show_alert=True)
            return

        today = get_today_str()
        today_bets = football_bets_col.count_documents({"user_id": str(uid), "date": today})
        if today_bets >= DAILY_BET_LIMIT:
            bot.answer_callback_query(call.id, "❌ سهمیه امروز شما تکمیل شده!", show_alert=True)
            return

        # کسر امتیاز کاربر (تا مشخص شدن نتیجه، امتیاز معلق می‌ماند)
        if not deduct_points(uid, amt):
            bot.answer_callback_query(call.id, "❌ امتیاز کافی ندارید!", show_alert=True)
            return

        # تعیین نتیجه (۵۰/۵۰)
        result = random.choice(["goal", "no_goal"])
        won = (choice == result)

        total_win = 0
        fee = 0
        payout = 0

        choice_label = "⚽ گل می‌شود" if choice == "goal" else "🚫 گل نمی‌شود"
        result_label = "⚽ گل شد" if result == "goal" else "🚫 گل نشد"
        user_name = call.from_user.first_name or "کاربر"

        if won:
            # کاربر برد → مبلغ 2x منهای 5% به کاربر، 5% به مدیریت
            total_win = amt * BET_WIN_MULTIPLIER
            fee = int(round(total_win * BET_FEE_PERCENT / 100))
            payout = total_win - fee
            add_points(uid, payout)
            add_points(OWNER_USER_ID, fee)
        else:
            # کاربر باخت → کل مبلغ شرط به مدیریت
            add_points(OWNER_USER_ID, amt)

        # ثبت در دیتابیس
        football_bets_col.insert_one({
            "user_id": str(uid),
            "first_name": user_name,
            "username": call.from_user.username or "",
            "amount": amt,
            "choice": choice,
            "result": result,
            "won": won,
            "total_win": total_win,
            "fee": fee,
            "payout": payout,
            "date": today,
            "created_at": time.time()
        })

        try:
            bot.edit_message_reply_markup(
                call.message.chat.id,
                call.message.message_id,
                reply_markup=None
            )
        except Exception:
            pass

        new_points = get_user(uid).get("points", 0)

        # پیام به کاربر
        if won:
            user_text = (
                f"🎉 <b>تبریک! شما برنده شدید!</b>\n\n"
                f"{DIV}\n"
                f"⚽ نتیجه مسابقه: {result_label}\n"
                f"🎯 انتخاب شما: {choice_label}\n"
                f"💰 مبلغ شرط: <b>{amt} امتیاز</b>\n"
                f"🏆 مبلغ برنده شده (×2): <b>{total_win} امتیاز</b>\n"
                f"✂️ کارمزد ۵٪: <b>{fee} امتیاز</b> (از امتیاز شما کم شد)\n"
                f"✅ مبلغ واریزی به حساب شما: <b>{payout} امتیاز</b>\n\n"
                f"📊 امتیاز فعلی شما: <b>{new_points}</b>"
            )
            bot.answer_callback_query(call.id, f"✅ برنده شدید! +{payout} امتیاز")
        else:
            user_text = (
                f"❌ <b>متأسفانه باختید!</b>\n\n"
                f"{DIV}\n"
                f"⚽ نتیجه مسابقه: {result_label}\n"
                f"🎯 انتخاب شما: {choice_label}\n"
                f"💸 <b>{amt} امتیاز</b> از حساب شما کم شد.\n\n"
                f"📊 امتیاز فعلی شما: <b>{new_points}</b>\n\n"
                f"🍀 شانس خود را فردا دوباره امتحان کنید!"
            )
            bot.answer_callback_query(call.id, "❌ متأسفانه باختید!")

        bot.send_message(call.message.chat.id, user_text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))

        # پیام به مدیریت
        if won and fee > 0:
            try:
                bot.send_message(
                    OWNER_USER_ID,
                    f"💰 <b>کارمزد شرط‌بندی (۵٪ از برد کاربر)</b>\n\n"
                    f"{DIV}\n"
                    f"👤 کاربر برنده: {esc(user_name)} (<code>{uid}</code>)\n"
                    f"🏆 مبلغ کل برد: <b>{total_win} امتیاز</b>\n"
                    f"📊 کارمزد ۵٪: <b>{fee} امتیاز</b>\n\n"
                    f"✅ مقدار امتیاز کارمزد به شما اضافه شد.",
                    parse_mode="HTML"
                )
            except Exception as e:
                print(f"Error notifying admin fee: {e}")
        elif not won:
            try:
                bot.send_message(
                    OWNER_USER_ID,
                    f"💸 <b>امتیاز کسر شده کاربر در شرط‌بندی</b>\n\n"
                    f"{DIV}\n"
                    f"👤 کاربر: {esc(user_name)} (<code>{uid}</code>)\n"
                    f"💰 مبلغ شرط: <b>{amt} امتیاز</b>\n"
                    f"📊 نتیجه: باخت کاربر\n\n"
                    f"✅ مقدار امتیاز به حساب شما اضافه شد.",
                    parse_mode="HTML"
                )
            except Exception as e:
                print(f"Error notifying admin bet loss: {e}")
        return

    if data.startswith("mgram_check:"):
        parts = data.split(":", 2)
        task_ids_str = parts[1] if len(parts) > 1 else ""
        action_code = parts[2] if len(parts) > 2 else ""

        task_ids = [int(x) for x in task_ids_str.split(",") if x.strip().isdigit()]
        if not task_ids:
            bot.answer_callback_query(call.id, "❌ خطا در شناسه تسک.", show_alert=True)
            return

        today = get_today_str()
        done_today = mgram_logs_col.count_documents({"user_id": str(uid), "date": today})
        remaining = max(0, MGRAM_DAILY_TASK_LIMIT - done_today)

        if remaining == 0:
            bot.answer_callback_query(
                call.id,
                f"⚠️ سهمیه امروز شما تکمیل شده ({MGRAM_DAILY_TASK_LIMIT} تسک). فردا دوباره امتحان کنید!",
                show_alert=True
            )
            return

        verified_new = 0
        total_awarded = 0
        for tid in task_ids:
            if verified_new >= remaining:
                break
            already = mgram_logs_col.find_one({
                "user_id": str(uid),
                "date": today,
                "task_id": str(tid)
            })
            if already:
                continue
            if check_sponsor_tasks(uid, [tid]):
                mgram_logs_col.insert_one({
                    "user_id": str(uid),
                    "date": today,
                    "task_id": str(tid),
                    "points": POINTS_MGRAM_TASK,
                    "created_at": time.time()
                })
                add_points(uid, POINTS_MGRAM_TASK)
                users_col.update_one({"user_id": str(uid)}, {"$inc": {"total_mgram_tasks": 1}})
                verified_new += 1
                total_awarded += POINTS_MGRAM_TASK

        if total_awarded > 0:
            bot.answer_callback_query(call.id, f"✅ {verified_new} تسک تایید شد! +{total_awarded} امتیاز")
            try:
                bot.edit_message_reply_markup(
                    call.message.chat.id,
                    call.message.message_id,
                    reply_markup=None,
                )
            except Exception:
                pass
            bot.send_message(
                call.message.chat.id,
                f"🎉 <b>{verified_new} تسک با موفقیت انجام شد!</b>\n\n"
                f"💰 <b>+{total_awarded} امتیاز</b> به حساب شما اضافه شد.\n"
                f"📊 امتیاز کل: <b>{get_user(uid).get('points', 0)}</b>",
                parse_mode="HTML",
                reply_markup=main_menu_keyboard(uid)
            )
        else:
            bot.answer_callback_query(
                call.id,
                "❌ هنوز تسک‌ها تایید نشده‌اند. لطفاً ابتدا در کانال‌ها عضو شوید.",
                show_alert=True
            )
        return

    if data.startswith("quiz_ans:"):
        parts = data.split(":")
        if len(parts) != 3:
            bot.answer_callback_query(call.id, "❌ درخواست نامعتبر.", show_alert=True)
            return
        q_idx = int(parts[1])
        opt_idx = int(parts[2])
        today = get_today_str()

        existing = quizzes_col.find_one({"user_id": str(uid), "date": today})
        if existing:
            bot.answer_callback_query(call.id, "⚠️ شما امروز قبلاً پاسخ داده‌اید.", show_alert=True)
            return

        q = QUIZ_BANK[q_idx] if 0 <= q_idx < len(QUIZ_BANK) else None
        if not q:
            bot.answer_callback_query(call.id, "❌ سوال پیدا نشد.", show_alert=True)
            return

        is_correct = (opt_idx == q["correct"])
        quizzes_col.insert_one({
            "user_id": str(uid),
            "date": today,
            "q_idx": q_idx,
            "chosen": opt_idx,
            "correct": is_correct,
            "created_at": time.time()
        })

        if is_correct:
            add_points(uid, POINTS_QUIZ)
            users_col.update_one({"user_id": str(uid)}, {"$inc": {"total_quizzes_correct": 1}})
            result_text = (
                f"✅ <b>پاسخ درست!</b>\n\n"
                f"{DIV}\n"
                f"💰 <b>+{POINTS_QUIZ} امتیاز</b> به حساب شما اضافه شد.\n"
                f"📊 امتیاز کل: <b>{get_user(uid).get('points', 0)}</b>"
            )
            bot.answer_callback_query(call.id, f"✅ درست! +{POINTS_QUIZ} امتیاز")
        else:
            correct_opt = q["options"][q["correct"]]
            result_text = (
                f"❌ <b>پاسخ غلط بود!</b>\n\n"
                f"{DIV}\n"
                f"✅ پاسخ درست: <b>{esc(correct_opt)}</b>\n\n"
                f"📅 فردا کوییز جدید در انتظار شماست!"
            )
            bot.answer_callback_query(call.id, "❌ پاسخ غلط بود.")

        try:
            bot.edit_message_text(
                result_text,
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                parse_mode="HTML"
            )
        except Exception:
            bot.send_message(call.message.chat.id, result_text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))
        return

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
            f"{DIV}\n"
            f"✅ <b>{MIN_WITHDRAWAL_POINTS} امتیاز</b> کسر شد.\n\n"
            f"📝 <b>مقدار تون موردنظر را وارد کنید:</b>\n"
            f"  • دقیقاً: <b>{MIN_WITHDRAWAL_TON} TON</b>\n\n"
            f"⚠️ فقط عدد وارد کنید (مثال: <code>0.1</code>)",
            parse_mode="HTML",
            reply_markup=withdraw_cancel_keyboard()
        )
        return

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
            f"📩 <b>پاسخ به کاربر</b> <code>{target_uid}</code>\n\nلطفاً پاسخ خود را بنویسید.",
            parse_mode="HTML"
        )
        return

    if data == "admin_add_channel":
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "⛔ دسترسی ندارید.", show_alert=True)
            return
        user_states[uid] = {"flow": "add_channel"}
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            f"📢 <b>افزودن کانال جدید</b>\n\n{DIV}\n\nآیدی کانال را ارسال کنید:\nمثال: <code>@mychannel</code>\n\n⚠️ ربات باید ادمین باشد.\n\nبرای لغو: /cancel",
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
            bot.answer_callback_query(call.id, "✅ کانال حذف شد.")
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

    if data == "owner_add_admin":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "⛔ فقط مالک اصلی.", show_alert=True)
            return
        user_states[OWNER_USER_ID] = {"flow": "add_admin"}
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            f"👤 <b>افزودن ادمین جدید</b>\n\n{DIV}\n\nآیدی عددی کاربر را ارسال کنید.\nمثال: <code>123456789</code>\n\nبرای لغو: /cancel",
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
                    f"{DIV}\n"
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
                    f"{DIV}\n"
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


# -------------------- فایل‌های غیرمتنی (پیام همگانی) --------------------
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
        print("✅ Daily Task & Earnings Bot started")
        bot.infinity_polling(skip_pending=True)
    except KeyboardInterrupt:
        print("Bot stopped")
