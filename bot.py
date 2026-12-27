import os
import time
import random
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

POINTS_PER_TON = 8000
MIN_WITHDRAWAL_POINTS = 800
MIN_WITHDRAWAL_TON = 0.1
MAX_WITHDRAWAL_TON = 0.1

MINING_SESSION_HOURS = 4
BASE_SESSIONS_PER_DAY = 6

POINTS_MGRAM_TASK = 10
MGRAM_DAILY_TASK_LIMIT = 10

MINER_LEVELS = [
    (1, 10, 300),
    (2, 16, 1200),
    (3, 26, 4500),
    (4, 42, 15000),
    (5, 68, 60000),
    (6, 110, 250000),
    (7, 180, None),
]

EQUIPMENT = [
    ("pickaxe", "کلنگ دستی", "🔧", 10, 200),
    ("hammer", "چکش برقی", "🔨", 20, 800),
    ("drill", "دستگاه حفاری", "⚙️", 30, 3000),
    ("excavator", "بیل مکانیکی", "🏗️", 40, 12000),
    ("bulldozer", "بولدوزر", "🚜", 55, 40000),
    ("factory", "کارخانه", "🏭", 75, 150000),
]

VIP_TIERS = {
    "silver": {
        "name": "نقره‌ای", "emoji": "🥈", "price": 50000, "days": 30,
        "speed_mult": 1.5, "daily_sessions": 7, "daily_bonus": 50,
        "daily_boxes": 2, "upgrade_discount": 0,
    },
    "gold": {
        "name": "طلایی", "emoji": "🥇", "price": 120000, "days": 90,
        "speed_mult": 2.0, "daily_sessions": 8, "daily_bonus": 100,
        "daily_boxes": 3, "upgrade_discount": 15,
    },
    "diamond": {
        "name": "الماس", "emoji": "💎", "price": 200000, "days": 180,
        "speed_mult": 2.5, "daily_sessions": 10, "daily_bonus": 200,
        "daily_boxes": 5, "upgrade_discount": 30,
    },
}

LUCKY_BOX_REWARDS = [
    (30, 40), (60, 30), (120, 15), (300, 10), (800, 5),
]

DAILY_MISSIONS = [
    ("start_mining", "شروع ماینینگ", "⛏️", 30),
    ("collect_3", "۳ جلسه جمع‌آوری", "📦", 80),
    ("open_box", "باز کردن صندوق شانس", "🎁", 20),
    ("refer_1", "دعوت ۱ نفر", "👥", 100),
    ("view_leaderboard", "مشاهده لیدربرد", "🏆", 15),
    ("view_profile", "مشاهده پروفایل", "👤", 10),
]

ACHIEVEMENTS = {
    "first_session": ("🥉", "معدن‌کار تازه‌کار", "اولین جلسه ماین", 50),
    "10_sessions": ("🥈", "معدن‌کار فعال", "۱۰ جلسه ماین", 200),
    "100_sessions": ("🥇", "استاد معدن", "۱۰۰ جلسه ماین", 1000),
    "millionaire": ("💎", "میلیونر", "۱ میلیون امتیاز ماین", 5000),
    "streak_7": ("🔥", "پایدار", "۷ روز متوالی ماین", 500),
    "emperor": ("👑", "امپراتور", "رسیدن به L7", 50000),
}

POINTS_PER_REFERRAL = 10
DAILY_REFERRAL_LIMIT = 50
POINTS_PER_REFERRAL_L2 = 20

DIV = "━━━━━━━━━━━━━━━"
IRAN_TZ = timezone(timedelta(hours=3, minutes=30))

MINIAPP_URL = "https://my-telegram-bot-d4lm.onrender.com/miniapp"

# -------------------- دیتابیس --------------------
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
missions_col = db["missions"]
vip_requests_col = db["vip_requests"]
mgram_logs_col = db["mgram_task_logs"]

user_states = {}
admin_reply_state = {}
BOT_USERNAME = ""


# -------------------- ابزارها --------------------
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
        "user_id": str(uid), "first_name": first_name,
        "added_at": time.time(), "added_by": str(OWNER_USER_ID)
    })
    return True, "ادمین اضافه شد."


def remove_admin(uid):
    if is_owner(uid):
        return False, "مالک اصلی قابل حذف نیست."
    r = admins_col.delete_one({"user_id": str(uid)})
    return (True, "ادمین حذف شد.") if r.deleted_count > 0 else (False, "ادمین پیدا نشد.")


def get_bot_username():
    global BOT_USERNAME
    if not BOT_USERNAME:
        BOT_USERNAME = bot.get_me().username or ""
    return BOT_USERNAME


def ui_button(text, cb_data, color="primary"):
    emoji_map = {"success": "🟢", "danger": "🔴", "warning": "🟡", "primary": "🔵"}
    prefix = emoji_map.get(color, "")
    styled = f"{prefix} {text}" if prefix else text
    return types.InlineKeyboardButton(styled, callback_data=cb_data)


def url_button(text, url, color="primary"):
    emoji_map = {"success": "🟢", "danger": "🔴", "warning": "🟡", "primary": "🔵"}
    prefix = emoji_map.get(color, "")
    styled = f"{prefix} {text}" if prefix else text
    return types.InlineKeyboardButton(styled, url=url)


def webapp_button(text="🎮 ورود به Mini App"):
    """دکمه WebApp - اگه کتابخانه پشتیبانی نکرد None برمی‌گردونه"""
    try:
        return types.InlineKeyboardButton(
            text,
            web_app=types.WebAppInfo(url=MINIAPP_URL)
        )
    except Exception as e:
        print(f"WebApp button error: {e}")
        return None


def get_today_str():
    return datetime.now(IRAN_TZ).strftime("%Y-%m-%d")


def get_yesterday_str():
    return (datetime.now(IRAN_TZ) - timedelta(days=1)).strftime("%Y-%m-%d")


def get_week_key():
    now = datetime.now(IRAN_TZ)
    days_since_sat = (now.weekday() - 5) % 7
    week_start = (now - timedelta(days=days_since_sat)).replace(hour=0, minute=0, second=0, microsecond=0)
    return week_start.strftime("%Y-%m-%d")


def is_valid_ton_wallet(addr):
    addr = (addr or "").strip()
    return 20 <= len(addr) <= 100 and " " not in addr


def normalize_channel(ch):
    ch = (ch or "").strip()
    if not ch:
        return ""
    return ch if ch.startswith("@") else "@" + ch


# -------------------- تنظیمات داینامیک --------------------
def get_setting(key, default=None):
    s = settings_col.find_one({"_id": key})
    return s.get("value", default) if s else default


def set_setting(key, value):
    settings_col.update_one(
        {"_id": key},
        {"$set": {"value": value, "updated_at": time.time()}},
        upsert=True
    )


def get_required_channels():
    v = get_setting("required_channels")
    return v if isinstance(v, list) else list(DEFAULT_REQUIRED_CHANNELS)


def set_required_channels(channels):
    set_setting("required_channels", list(channels))


def is_bot_enabled():
    return get_setting("bot_enabled", True)


def set_bot_enabled(enabled):
    set_setting("bot_enabled", bool(enabled))


def get_card_number():
    return get_setting("card_number", "6037-XXXX-XXXX-XXXX")


def get_card_name():
    return get_setting("card_name", "SPIDER_FF1")


def maintenance_msg():
    return f"🛠 <b>ربات موقتاً در حال به‌روزرسانی است.</b>\n\n{DIV}\nلطفاً کمی بعد دوباره مراجعه کنید. 🌱"


# -------------------- منوی اصلی --------------------
def main_menu_keyboard(user_id):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        types.KeyboardButton("⛏️ معدن"),
        types.KeyboardButton("📈 ارتقای ماینر"),
        types.KeyboardButton("🏭 تجهیزات"),
        types.KeyboardButton("📢 تسک‌های درآمدی"),
        types.KeyboardButton("📅 ماموریت‌ها"),
        types.KeyboardButton("🎁 صندوق شانس"),
        types.KeyboardButton("💸 برداشت"),
        types.KeyboardButton("👑 VIP"),
        types.KeyboardButton("🏆 لیدربرد"),
        types.KeyboardButton("👥 دعوت"),
        types.KeyboardButton("👤 پروفایل"),
        types.KeyboardButton("📖 راهنما"),
        types.KeyboardButton("📞 پشتیبانی"),
    )
    if is_owner(user_id):
        kb.add(
            types.KeyboardButton("📊 آمار کاربران"),
            types.KeyboardButton("📢 کانال‌ها"),
            types.KeyboardButton("🎫 مدیریت VIP"),
            types.KeyboardButton("👤 ادمین‌ها"),
            types.KeyboardButton("📢 پیام همگانی"),
            types.KeyboardButton("⚙️ تنظیمات"),
            types.KeyboardButton("🔴 خاموش کردن ربات" if is_bot_enabled() else "🟢 روشن کردن ربات"),
        )
    elif is_admin(user_id):
        kb.add(
            types.KeyboardButton("📊 آمار کاربران"),
            types.KeyboardButton("📢 کانال‌ها"),
            types.KeyboardButton("🎫 مدیریت VIP"),
            types.KeyboardButton("⚙️ تنظیمات"),
            types.KeyboardButton("🔴 خاموش کردن ربات" if is_bot_enabled() else "🟢 روشن کردن ربات"),
        )
    return kb


def cancel_kb():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(types.KeyboardButton("❌ لغو"))
    return kb


def show_main_menu(chat_id, uid, text="🏠 منوی اصلی:"):
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


# -------------------- بررسی عضویت --------------------
def is_member(uid):
    channels = get_required_channels()
    if not channels:
        return True, []
    failed = []
    for ch in channels:
        try:
            m = bot.get_chat_member(ch, uid)
            if m.status not in ("member", "administrator", "creator"):
                failed.append(ch)
        except Exception:
            failed.append(ch)
    return not failed, failed


def show_join_message(chat_id, failed):
    text = f"🔒 <b>برای استفاده از ربات، ابتدا در کانال‌های زیر عضو شوید:</b>\n\n{DIV}\n"
    for ch in failed:
        text += f"  • {esc(ch)}\n"
    text += "\n💡 پس از عضویت، دکمه «بررسی عضویت» را بزنید."
    kb = types.InlineKeyboardMarkup(row_width=1)
    for ch in failed:
        kb.add(url_button(f"📢 عضویت در {ch}", f"https://t.me/{ch.lstrip('@')}", "primary"))
    kb.add(ui_button("بررسی عضویت", "check_membership", "success"))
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
            "mining_level": 1,
            "mining_start": None,
            "mining_end": None,
            "sessions_today": 0,
            "sessions_date": "",
            "collected_today": 0,
            "collected_date": "",
            "total_sessions": 0,
            "total_mined": 0,
            "weekly_points": 0,
            "weekly_key": "",
            "last_mining_day": "",
            "streak_days": 0,
            "equipment": [],
            "achievements": [],
            "lucky_box_date": "",
            "lucky_box_count": 0,
            "vip_tier": None,
            "vip_expires": 0,
            "daily_bonus_date": "",
            "refs_today": 0,
            "refs_date": "",
            "total_mgram_tasks": 0,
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
    users_col.update_one(
        {"user_id": str(uid)},
        {"$inc": {"points": amount}},
        upsert=True
    )


def deduct_points(uid, amount):
    u = get_user(uid)
    if not u or u.get("points", 0) < amount:
        return False
    users_col.update_one({"user_id": str(uid)}, {"$inc": {"points": -amount}})
    return True


def has_active_vip(user):
    tier = user.get("vip_tier")
    if not tier or tier not in VIP_TIERS:
        return False, None
    if user.get("vip_expires", 0) > time.time():
        return True, tier
    return False, None


# -------------------- دعوت --------------------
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
        "created_at": time.time()
    })
    add_points(referrer_id, POINTS_PER_REFERRAL)
    users_col.update_one({"user_id": uid}, {"$set": {"referred_credited": True}})

    if referrer.get("refs_date") != today:
        users_col.update_one({"user_id": str(referrer_id)}, {"$set": {"refs_today": 1, "refs_date": today}})
    else:
        users_col.update_one({"user_id": str(referrer_id)}, {"$inc": {"refs_today": 1}})

    complete_mission(referrer_id, "refer_1")

    level2_referrer = referrer.get("referred_by")
    if level2_referrer and str(level2_referrer) != uid:
        if get_user(level2_referrer):
            add_points(level2_referrer, POINTS_PER_REFERRAL_L2)

    try:
        new_pts = get_user(referrer_id).get("points", 0)
        bot.send_message(
            int(referrer_id),
            f"🎉 <b>یک زیرمجموعه جدید!</b>\n\n{DIV}\n"
            f"👤 کاربر جدید با لینک شما عضو شد.\n"
            f"💰 <b>+{POINTS_PER_REFERRAL} امتیاز</b> به شما اضافه شد.\n"
            f"📊 مجموع امتیاز: <b>{new_pts}</b>",
            parse_mode="HTML"
        )
    except Exception:
        pass
    return True


# -------------------- ماموریت‌ها --------------------
def complete_mission(uid, mission_id):
    today = get_today_str()
    if missions_col.find_one({"user_id": str(uid), "date": today, "mission_id": mission_id}):
        return False

    reward = None
    for m_id, m_name, m_emoji, m_r in DAILY_MISSIONS:
        if m_id == mission_id:
            reward = m_r
            break
    if reward is None:
        return False

    missions_col.insert_one({
        "user_id": str(uid),
        "date": today,
        "mission_id": mission_id,
        "reward": reward,
        "created_at": time.time()
    })
    add_points(uid, reward)

    done_count = missions_col.count_documents({
        "user_id": str(uid),
        "date": today,
        "mission_id": {"$ne": "_all_done"}
    })
    if done_count >= len(DAILY_MISSIONS):
        if not missions_col.find_one({"user_id": str(uid), "date": today, "mission_id": "_all_done"}):
            missions_col.insert_one({
                "user_id": str(uid),
                "date": today,
                "mission_id": "_all_done",
                "reward": 200,
                "created_at": time.time()
            })
            add_points(uid, 200)
            try:
                bot.send_message(
                    int(uid),
                    f"🎉 <b>همه ماموریت‌های امروز تکمیل شد!</b>\n\n"
                    f"{DIV}\n🎁 <b>+۲۰۰ امتیاز</b> بونوس گرفتی!\n"
                    f"📊 امتیاز فعلی: <b>{get_user(uid).get('points', 0)}</b>",
                    parse_mode="HTML"
                )
            except Exception:
                pass
    return True


def show_missions(chat_id, uid):
    today = get_today_str()
    done_ids = [m["mission_id"] for m in missions_col.find({"user_id": str(uid), "date": today})]
    all_done = "_all_done" in done_ids

    text = f"📅 <b>ماموریت‌های روزانه</b>\n\n{DIV}\n\n"
    for m_id, m_name, m_emoji, m_reward in DAILY_MISSIONS:
        if m_id in done_ids:
            text += f"✅ {m_emoji} {m_name} — <b>+{m_reward}</b>\n"
        else:
            text += f"⬜ {m_emoji} {m_name} — <b>+{m_reward}</b>\n"

    text += f"\n{DIV}\n"
    if all_done:
        text += "🎉 <b>همه ماموریت‌ها تکمیل شده!</b>"
    else:
        done_count = len([m for m in done_ids if m != "_all_done"])
        text += f"📊 پیشرفت: <b>{done_count}/{len(DAILY_MISSIONS)}</b>\n"
        text += f"🎁 بونوس تکمیل همه: <b>+۲۰۰ امتیاز</b>"

    text += f"\n\n🕐 ریست: هر روز ساعت ۰۰:۰۰"
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


# -------------------- تسک‌های MGRAM --------------------
def show_mgram_tasks(chat_id, uid):
    if not mgram_client:
        bot.send_message(
            chat_id,
            f"📢 <b>تسک‌های درآمدی</b>\n\n{DIV}\n\n"
            f"⚠️ در حال حاضر بخش تسک‌ها غیرفعال است.\n"
            f"لطفاً کمی بعد دوباره سر بزن.",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(uid)
        )
        return

    tasks = get_sponsor_tasks(uid)
    if not tasks:
        bot.send_message(
            chat_id,
            f"📢 <b>تسک‌های درآمدی</b>\n\n{DIV}\n\n"
            f"⏳ در حال حاضر تسک فعالی برای شما وجود ندارد.\n"
            f"لطفاً کمی بعد دوباره سر بزن.",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(uid)
        )
        return

    today = get_today_str()
    done_today = mgram_logs_col.count_documents({"user_id": str(uid), "date": today})
    remaining = max(0, MGRAM_DAILY_TASK_LIMIT - done_today)

    if remaining == 0:
        bot.send_message(
            chat_id,
            f"📢 <b>تسک‌های درآمدی</b>\n\n{DIV}\n\n"
            f"❌ <b>سهمیه امروز تکمیل شده!</b>\n\n"
            f"📊 امروز: <b>{done_today}/{MGRAM_DAILY_TASK_LIMIT}</b> تسک\n"
            f"🕐 ریست: ۰۰:۰۰ نیمه‌شب ایران\n\n"
            f"فردا دوباره سر بزن!",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(uid)
        )
        return

    text = (
        f"📢 <b>تسک‌های درآمدی</b>\n\n{DIV}\n\n"
        f"💡 هر تسک تاییدشده = <b>+{POINTS_MGRAM_TASK} امتیاز</b>\n"
        f"📊 سهمیه امروز: <b>{done_today}/{MGRAM_DAILY_TASK_LIMIT}</b> تسک\n\n"
        f"👇 روی لینک‌های زیر عضو شوید، سپس دکمه <b>«بررسی تسک‌ها»</b> را بزنید:"
    )
    kb = build_tasks_keyboard(tasks)
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


# -------------------- ماینینگ (با Mini App) --------------------
def calculate_rate(user):
    level = user.get("mining_level", 1)
    if level < 1 or level > len(MINER_LEVELS):
        level = 1
    base = MINER_LEVELS[level - 1][1]
    eq_list = user.get("equipment", [])
    eq_bonus = sum(e[3] for e in EQUIPMENT if e[0] in eq_list)
    vip_ok, vip_tier = has_active_vip(user)
    vip_mult = VIP_TIERS[vip_tier]["speed_mult"] if vip_ok else 1.0
    return base * (1 + eq_bonus / 100) * vip_mult


def get_max_sessions(user):
    vip_ok, vip_tier = has_active_vip(user)
    return VIP_TIERS[vip_tier]["daily_sessions"] if vip_ok else BASE_SESSIONS_PER_DAY


def show_mining(chat_id, uid):
    user = get_user(uid)
    if not user:
        return
    now = time.time()
    ms = user.get("mining_start")
    me = user.get("mining_end")
    today = get_today_str()

    sessions_today = user.get("sessions_today", 0) if user.get("sessions_date") == today else 0
    max_sessions = get_max_sessions(user)
    rate = calculate_rate(user)

    webapp_btn = webapp_button("🎮 ورود به Mini App")

    # --- در حال ماین ---
    if ms and me and now < me:
        elapsed = now - ms
        total = me - ms
        progress_pct = int(min(100, (elapsed / total) * 100))
        bars = "█" * (progress_pct // 5) + "░" * (20 - progress_pct // 5)
        remaining = int(me - now)
        hours = remaining // 3600
        minutes = (remaining % 3600) // 60
        est_pts = int(rate * MINING_SESSION_HOURS)

        text = (
            f"⛏️ <b>معدن مجازی</b>\n\n{DIV}\n\n"
            f"⚙️ <b>ماینر در حال کار است...</b>\n"
            f"⏳ زمان باقی‌مانده: <b>{hours}س {minutes}د</b>\n\n"
            f"📊 پیشرفت:\n<code>{bars}</code> {progress_pct}%\n\n"
            f"💰 امتیاز تخمینی: <b>{est_pts}</b>\n"
            f"⚡ نرخ فعلی: <b>{rate:.1f} امتیاز/ساعت</b>\n\n"
            f"💡 برای تجربه کامل با انیمیشن:"
        )
        kb = types.InlineKeyboardMarkup(row_width=1)
        if webapp_btn:
            kb.add(webapp_btn)
        bot.send_message(
            chat_id, text, parse_mode="HTML",
            reply_markup=kb if webapp_btn else main_menu_keyboard(uid)
        )
        return

    # --- آماده جمع‌آوری ---
    if ms and me and now >= me:
        pts = int(rate * MINING_SESSION_HOURS)
        text = (
            f"⛏️ <b>معدن مجازی</b>\n\n{DIV}\n\n"
            f"✅ <b>جلسه ماینینگ تمام شد!</b>\n\n"
            f"💰 امتیاز آماده جمع‌آوری: <b>{pts}</b>\n"
            f"⚡ نرخ فعلی: <b>{rate:.1f} امتیاز/ساعت</b>\n"
            f"📊 سطح ماینر: <b>L{user.get('mining_level', 1)}</b>\n\n"
            f"👇 برای دریافت امتیاز:"
        )
        kb = types.InlineKeyboardMarkup(row_width=1)
        if webapp_btn:
            kb.add(webapp_btn)
        kb.add(ui_button(f"جمع‌آوری {pts} امتیاز", "mining_collect", "success"))
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)
        return

    # --- سقف روزانه پر شده ---
    if sessions_today >= max_sessions:
        text = (
            f"⛏️ <b>معدن مجازی</b>\n\n{DIV}\n\n"
            f"❌ <b>سقف جلسات امروز تکمیل شد!</b>\n\n"
            f"📊 امروز: <b>{sessions_today}/{max_sessions}</b> جلسه\n"
            f"🕐 ریست: ۰۰:۰۰ نیمه‌شب ایران\n\n"
            f"💡 با VIP می‌تونی جلسات بیشتری داشته باشی!"
        )
        kb = types.InlineKeyboardMarkup(row_width=1)
        if webapp_btn:
            kb.add(webapp_btn)
        bot.send_message(
            chat_id, text, parse_mode="HTML",
            reply_markup=kb if webapp_btn else main_menu_keyboard(uid)
        )
        return

    # --- آماده شروع ---
    est_pts = int(rate * MINING_SESSION_HOURS)
    text = (
        f"⛏️ <b>معدن مجازی</b>\n\n{DIV}\n\n"
        f"🚀 <b>ماینر آماده کار است!</b>\n\n"
        f"⚡ نرخ فعلی: <b>{rate:.1f} امتیاز/ساعت</b>\n"
        f"📊 سطح ماینر: <b>L{user.get('mining_level', 1)}</b>\n"
        f"⏱️ مدت جلسه: <b>{MINING_SESSION_HOURS} ساعت</b>\n"
        f"💰 درآمد هر جلسه: <b>{est_pts} امتیاز</b>\n\n"
        f"📊 امروز: <b>{sessions_today}/{max_sessions}</b> جلسه استفاده شده\n\n"
        f"💡 برای تجربه کامل با انیمیشن، Mini App را باز کن یا مستقیم شروع کن:"
    )
    kb = types.InlineKeyboardMarkup(row_width=1)
    if webapp_btn:
        kb.add(webapp_btn)
    kb.add(ui_button("شروع ماینینگ", "mining_start", "success"))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


def start_mining(uid):
    user = get_user(uid)
    if not user:
        return False, "کاربر پیدا نشد"
    now = time.time()
    if user.get("mining_start") and user.get("mining_end") and now < user["mining_end"]:
        return False, "در حال ماینینگ"
    if user.get("mining_end") and now >= user["mining_end"]:
        return False, "اول جلسه فعلی رو جمع‌آوری کن"

    today = get_today_str()
    sessions_today = user.get("sessions_today", 0) if user.get("sessions_date") == today else 0
    max_sessions = get_max_sessions(user)
    if sessions_today >= max_sessions:
        return False, "سقف جلسات امروز تکمیل شده"

    users_col.update_one(
        {"user_id": str(uid)},
        {"$set": {
            "mining_start": now,
            "mining_end": now + MINING_SESSION_HOURS * 3600,
            "sessions_today": sessions_today + 1,
            "sessions_date": today,
        }}
    )
    complete_mission(uid, "start_mining")
    return True, "شروع شد"


def collect_mining(uid):
    user = get_user(uid)
    if not user:
        return False, "کاربر پیدا نشد", 0
    now = time.time()
    ms = user.get("mining_start")
    me = user.get("mining_end")
    if not ms or not me:
        return False, "جلسه‌ای وجود ندارد", 0
    if now < me:
        return False, "هنوز تمام نشده", 0

    rate = calculate_rate(user)
    pts = int(rate * MINING_SESSION_HOURS)
    add_points(uid, pts)

    today = get_today_str()
    week_key = get_week_key()
    yesterday = get_yesterday_str()

    update = {"mining_start": None, "mining_end": None}
    inc = {"total_sessions": 1, "total_mined": pts}

    if user.get("weekly_key") != week_key:
        update["weekly_points"] = pts
        update["weekly_key"] = week_key
    else:
        inc["weekly_points"] = pts

    last_day = user.get("last_mining_day", "")
    if last_day == yesterday:
        new_streak = user.get("streak_days", 0) + 1
    elif last_day == today:
        new_streak = user.get("streak_days", 0)
    else:
        new_streak = 1
    update["last_mining_day"] = today
    update["streak_days"] = new_streak

    if user.get("collected_date") != today:
        update["collected_today"] = 1
        update["collected_date"] = today
    else:
        inc["collected_today"] = 1

    users_col.update_one({"user_id": str(uid)}, {"$set": update, "$inc": inc})

    fresh = get_user(uid)
    if fresh.get("collected_today", 0) >= 3:
        complete_mission(uid, "collect_3")

    check_achievements(uid)
    return True, "collected", pts


# -------------------- دستاوردها --------------------
def check_achievements(uid):
    user = get_user(uid)
    if not user:
        return
    owned = user.get("achievements", [])
    new_ones = []

    checks = [
        ("first_session", lambda u: u.get("total_sessions", 0) >= 1),
        ("10_sessions", lambda u: u.get("total_sessions", 0) >= 10),
        ("100_sessions", lambda u: u.get("total_sessions", 0) >= 100),
        ("millionaire", lambda u: u.get("total_mined", 0) >= 1000000),
        ("streak_7", lambda u: u.get("streak_days", 0) >= 7),
        ("emperor", lambda u: u.get("mining_level", 1) >= 7),
    ]
    for ach_id, fn in checks:
        if ach_id not in owned and fn(user):
            new_ones.append(ach_id)
            emoji, name, desc, reward = ACHIEVEMENTS[ach_id]
            add_points(uid, reward)
            try:
                bot.send_message(
                    int(uid),
                    f"🏆 <b>دستاورد جدید!</b>\n\n{DIV}\n"
                    f"{emoji} <b>{name}</b>\n"
                    f"📝 {desc}\n"
                    f"🎁 <b>+{reward} امتیاز</b> جایزه گرفتی!",
                    parse_mode="HTML"
                )
            except Exception:
                pass
    if new_ones:
        users_col.update_one(
            {"user_id": str(uid)},
            {"$addToSet": {"achievements": {"$each": new_ones}}}
        )


# -------------------- ارتقای ماینر --------------------
def show_upgrade_miner(chat_id, uid):
    user = get_user(uid)
    if not user:
        return
    level = user.get("mining_level", 1)
    _, cur_rate, cost = MINER_LEVELS[level - 1]
    vip_ok, vip_tier = has_active_vip(user)
    discount = VIP_TIERS[vip_tier]["upgrade_discount"] if vip_ok else 0

    text = (
        f"📈 <b>ارتقای ماینر</b>\n\n{DIV}\n\n"
        f"📊 سطح فعلی: <b>L{level}</b>\n"
        f"⚡ نرخ فعلی: <b>{cur_rate} امتیاز/ساعت</b>\n"
    )
    if discount > 0:
        text += f"🎁 تخفیف VIP: <b>{discount}٪</b>\n"

    if cost is None:
        text += f"\n👑 <b>به حداکثر سطح رسیدی!</b>"
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))
        return

    final_cost = int(cost * (100 - discount) / 100)
    next_rate = MINER_LEVELS[level][1]

    text += (
        f"\n{DIV}\n"
        f"🚀 <b>ارتقا به L{level + 1}:</b>\n"
        f"  ⚡ نرخ جدید: <b>{next_rate} امتیاز/ساعت</b>\n"
    )
    if discount > 0:
        text += f"  💰 هزینه با تخفیف: <b>{final_cost}</b> (اصلی: {cost})\n"
    else:
        text += f"  💰 هزینه: <b>{final_cost}</b> امتیاز\n"
    text += f"\n💰 امتیاز فعلی تو: <b>{user.get('points', 0)}</b>"

    kb = types.InlineKeyboardMarkup(row_width=1)
    if user.get("points", 0) >= final_cost:
        kb.add(ui_button(f"ارتقا به L{level + 1} ({final_cost} امتیاز)", "miner_upgrade", "success"))
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)
    else:
        need = final_cost - user.get("points", 0)
        text += f"\n\n❌ <b>{need}</b> امتیاز دیگر نیاز داری."
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


def do_upgrade_miner(uid):
    user = get_user(uid)
    if not user:
        return False, "کاربر پیدا نشد"
    level = user.get("mining_level", 1)
    if level >= len(MINER_LEVELS):
        return False, "حداکثر سطح"
    cost = MINER_LEVELS[level - 1][2]
    if cost is None:
        return False, "حداکثر سطح"
    vip_ok, vip_tier = has_active_vip(user)
    discount = VIP_TIERS[vip_tier]["upgrade_discount"] if vip_ok else 0
    final_cost = int(cost * (100 - discount) / 100)
    if user.get("points", 0) < final_cost:
        return False, "امتیاز کافی نداری"
    users_col.update_one(
        {"user_id": str(uid)},
        {"$inc": {"points": -final_cost, "mining_level": 1}}
    )
    check_achievements(uid)
    return True, f"به L{level + 1} ارتقا یافتی!"


# -------------------- تجهیزات --------------------
def show_equipment(chat_id, uid):
    user = get_user(uid)
    if not user:
        return
    owned = user.get("equipment", [])
    vip_ok, vip_tier = has_active_vip(user)
    discount = VIP_TIERS[vip_tier]["upgrade_discount"] if vip_ok else 0

    total_bonus = sum(e[3] for e in EQUIPMENT if e[0] in owned)
    text = (
        f"🏭 <b>تجهیزات معدن</b>\n\n{DIV}\n\n"
        f"📊 بونوس فعلی: <b>+{total_bonus}%</b>\n"
    )
    if discount > 0:
        text += f"🎁 تخفیف VIP: <b>{discount}٪</b>\n"
    text += f"💰 امتیاز فعلی: <b>{user.get('points', 0)}</b>\n\n{DIV}\n\n"

    kb = types.InlineKeyboardMarkup(row_width=1)
    for eq_id, eq_name, emoji, bonus, price in EQUIPMENT:
        final_price = int(price * (100 - discount) / 100)
        if eq_id in owned:
            text += f"✅ {emoji} {eq_name} — <b>+{bonus}%</b> (خریداری شده)\n"
        else:
            text += f"{emoji} {eq_name} — <b>+{bonus}%</b> — قیمت: <b>{final_price}</b>\n"
            if user.get("points", 0) >= final_price:
                kb.add(ui_button(f"خرید {eq_name} ({final_price})", f"eq_buy:{eq_id}", "success"))
            else:
                kb.add(ui_button(f"{eq_name} — ناموجود ({final_price})", f"eq_insufficient:{eq_id}", "danger"))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


def buy_equipment(uid, eq_id):
    user = get_user(uid)
    if not user:
        return False, "کاربر پیدا نشد"
    eq = next((e for e in EQUIPMENT if e[0] == eq_id), None)
    if not eq:
        return False, "تجهیز پیدا نشد"
    if eq_id in user.get("equipment", []):
        return False, "قبلاً خریداری شده"
    vip_ok, vip_tier = has_active_vip(user)
    discount = VIP_TIERS[vip_tier]["upgrade_discount"] if vip_ok else 0
    final_price = int(eq[4] * (100 - discount) / 100)
    if user.get("points", 0) < final_price:
        return False, "امتیاز کافی نداری"
    users_col.update_one(
        {"user_id": str(uid)},
        {"$inc": {"points": -final_price}, "$addToSet": {"equipment": eq_id}}
    )
    return True, f"{eq[1]} خریداری شد!"


# -------------------- صندوق شانس --------------------
def show_lucky_box(chat_id, uid):
    user = get_user(uid)
    if not user:
        return
    today = get_today_str()
    vip_ok, vip_tier = has_active_vip(user)
    max_boxes = VIP_TIERS[vip_tier]["daily_boxes"] if vip_ok else 1
    boxes_today = user.get("lucky_box_count", 0) if user.get("lucky_box_date") == today else 0

    text = (
        f"🎁 <b>صندوق شانس روزانه</b>\n\n{DIV}\n\n"
        f"🎯 <b>جوایز ممکن:</b>\n"
        f"  🥉 ۳۰ امتیاز (۴۰٪)\n"
        f"  🥈 ۶۰ امتیاز (۳۰٪)\n"
        f"  🥇 ۱۲۰ امتیاز (۱۵٪)\n"
        f"  💎 ۳۰۰ امتیاز (۱۰٪)\n"
        f"  👑 ۸۰۰ امتیاز (۵٪)\n\n"
        f"📊 امروز: <b>{boxes_today}/{max_boxes}</b> صندوق\n"
    )
    if vip_ok:
        text += f"👑 با VIP {VIP_TIERS[vip_tier]['name']}: <b>{max_boxes}</b> صندوق در روز!\n"

    kb = types.InlineKeyboardMarkup(row_width=1)
    if boxes_today < max_boxes:
        kb.add(ui_button("باز کردن صندوق", "lucky_open", "success"))
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)
    else:
        text += f"\n🕐 فردا دوباره سر بزن!"
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


def open_lucky_box(uid):
    user = get_user(uid)
    if not user:
        return False, "کاربر پیدا نشد", 0
    today = get_today_str()
    vip_ok, vip_tier = has_active_vip(user)
    max_boxes = VIP_TIERS[vip_tier]["daily_boxes"] if vip_ok else 1
    boxes_today = user.get("lucky_box_count", 0) if user.get("lucky_box_date") == today else 0
    if boxes_today >= max_boxes:
        return False, "سقف صندوق‌های امروز", 0

    roll = random.randint(1, 100)
    cumulative = 0
    reward = 30
    for pts, chance in LUCKY_BOX_REWARDS:
        cumulative += chance
        if roll <= cumulative:
            reward = pts
            break

    add_points(uid, reward)
    users_col.update_one(
        {"user_id": str(uid)},
        {"$set": {"lucky_box_date": today, "lucky_box_count": boxes_today + 1}}
    )
    complete_mission(uid, "open_box")
    return True, "opened", reward


# -------------------- لیدربرد --------------------
def show_leaderboard(chat_id, uid):
    week_key = get_week_key()
    top_all = list(users_col.find({"weekly_key": week_key}).sort("weekly_points", -1).limit(10))
    vip_users = list(users_col.find({
        "weekly_key": week_key,
        "vip_tier": {"$ne": None},
        "vip_expires": {"$gt": time.time()}
    }).sort("weekly_points", -1).limit(10))

    text = f"🏆 <b>لیدربرد هفتگی</b>\n\n{DIV}\n"
    text += f"📅 ریست: شنبه ۰۰:۰۰ (به وقت ایران)\n\n"

    text += f"🥇 <b>لیدربرد عادی:</b>\n"
    if not top_all:
        text += "  هنوز کسی امتیازی کسب نکرده\n"
    else:
        for i, u in enumerate(top_all, 1):
            medal = ["🥇", "🥈", "🥉"][i - 1] if i <= 3 else f"{i}."
            name = esc(u.get("first_name", "کاربر"))[:20]
            pts = u.get("weekly_points", 0)
            bold = "✅ " if str(u["user_id"]) == str(uid) else ""
            text += f"  {medal} {bold}{name} — <b>{pts}</b>\n"

    text += f"\n👑 <b>لیدربرد VIP:</b>\n"
    if not vip_users:
        text += "  هنوز کاربر VIP فعالی امتیازی نگرفته\n"
    else:
        for i, u in enumerate(vip_users, 1):
            medal = ["🥇", "🥈", "🥉"][i - 1] if i <= 3 else f"{i}."
            name = esc(u.get("first_name", "کاربر"))[:20]
            pts = u.get("weekly_points", 0)
            tier_emoji = VIP_TIERS.get(u.get("vip_tier"), {}).get("emoji", "👑")
            bold = "✅ " if str(u["user_id"]) == str(uid) else ""
            text += f"  {medal} {bold}{tier_emoji} {name} — <b>{pts}</b>\n"

    text += f"\n{DIV}\n\n"
    text += f"🎁 <b>جوایز عادی:</b>\n"
    text += f"  🥇 ۸۰۰ | 🥈 ۴۰۰ | 🥉 ۲۰۰\n"
    text += f"\n💎 <b>جوایز VIP:</b>\n"
    text += f"  🥇 ۱,۲۰۰ | 🥈 ۸۰۰ | 🥉 ۵۰۰"

    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))
    complete_mission(uid, "view_leaderboard")


# -------------------- VIP --------------------
def show_vip(chat_id, uid):
    user = get_user(uid)
    if not user:
        return
    vip_ok, vip_tier = has_active_vip(user)

    text = f"👑 <b>VIP — اشتراک ویژه</b>\n\n{DIV}\n\n"

    if vip_ok:
        t = VIP_TIERS[vip_tier]
        expires_in = int((user.get("vip_expires", 0) - time.time()) / 86400)
        text += f"✅ <b>اشتراک فعال:</b> {t['emoji']} {t['name']}\n"
        text += f"⏳ باقی‌مانده: <b>{expires_in}</b> روز\n\n"
        text += f"<b>مزایای فعلی:</b>\n"
        text += f"  ⚡ ×{t['speed_mult']} سرعت ماین\n"
        text += f"  📈 {t['daily_sessions']} جلسه در روز\n"
        text += f"  💎 +{t['daily_bonus']} پاداش روزانه\n"
        text += f"  🎁 {t['daily_boxes']} صندوق در روز\n"
        if t['upgrade_discount'] > 0:
            text += f"  🎯 {t['upgrade_discount']}٪ تخفیف ارتقا/تجهیزات\n"
        text += f"\n{DIV}\n\n"
    else:
        text += "🚀 <b>با VIP سرعت ماینینگت رو چند برابر کن!</b>\n\n"

    text += "<b>💎 پلن‌های موجود:</b>\n\n"
    for tier_key, t in VIP_TIERS.items():
        text += f"{t['emoji']} <b>{t['name']}</b> — <b>{t['price']:,}</b> تومن ({t['days']} روز)\n"
        text += f"  ⚡ ×{t['speed_mult']} | 📈 {t['daily_sessions']} جلسه | 💎 +{t['daily_bonus']} روزانه\n"
        if t['upgrade_discount'] > 0:
            text += f"  🎯 {t['upgrade_discount']}٪ تخفیف\n"
        text += "\n"

    text += f"{DIV}\n\n💳 <b>پرداخت کارت‌به‌کارت:</b>\n"
    text += f"  شماره کارت: <code>{esc(get_card_number())}</code>\n"
    text += f"  به نام: <b>{esc(get_card_name())}</b>\n\n"
    text += "👇 برای خرید، پلن مورد نظر را انتخاب کن:"

    kb = types.InlineKeyboardMarkup(row_width=1)
    for tier_key, t in VIP_TIERS.items():
        kb.add(ui_button(f"{t['emoji']} {t['name']} — {t['price']:,} تومن", f"vip_buy:{tier_key}", "success"))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


# -------------------- دعوت --------------------
def show_referral(chat_id, uid):
    user = get_user(uid)
    if not user:
        return
    bot_username = get_bot_username()
    ref_link = f"https://t.me/{bot_username}?start=ref_{uid}"
    today = get_today_str()
    refs_today = user.get("refs_today", 0) if user.get("refs_date") == today else 0
    total_refs = referrals_col.count_documents({"referrer_id": str(uid)})

    text = (
        f"👥 <b>دعوت دوستان</b>\n\n{DIV}\n\n"
        f"🔗 <b>لینک اختصاصی شما:</b>\n"
        f"<code>{esc(ref_link)}</code>\n\n"
        f"📊 <b>آمار:</b>\n"
        f"  • کل دعوت‌ها: <b>{total_refs}</b>\n"
        f"  • امروز: <b>{refs_today}</b> از <b>{DAILY_REFERRAL_LIMIT}</b>\n"
        f"  • 💰 امتیاز فعلی: <b>{user.get('points', 0)}</b>\n\n"
        f"💡 هر عضو جدید = <b>+{POINTS_PER_REFERRAL} امتیاز</b>\n"
        f"🎁 پاداش سطح ۲ = <b>+{POINTS_PER_REFERRAL_L2} امتیاز</b>\n"
        f"⚠️ سقف روزانه: <b>{DAILY_REFERRAL_LIMIT}</b> نفر"
    )
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(url_button(
        "اشتراک‌گذاری لینک",
        f"https://t.me/share/url?url={ref_link}&text=⛏️ با این لینک بیا و ماینر TON بساز!",
        "primary"
    ))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


# -------------------- برداشت --------------------
def show_treasury(chat_id, uid):
    user = get_user(uid)
    if not user:
        return
    pts = user.get("points", 0)
    ton_value = pts / POINTS_PER_TON

    text = (
        f"💸 <b>برداشت</b>\n\n{DIV}\n\n"
        f"💰 <b>امتیاز فعلی:</b> {pts}\n"
        f"💎 <b>معادل تون:</b> {ton_value:.4f} TON\n\n"
        f"{DIV}\n\n"
        f"📌 <b>قوانین برداشت:</b>\n"
        f"  • حداقل برداشت: <b>{MIN_WITHDRAWAL_POINTS} امتیاز</b> ({MIN_WITHDRAWAL_TON} TON)\n"
        f"  • هر {POINTS_PER_TON} امتیاز = ۱ TON\n"
        f"  • پرداخت دستی توسط مدیریت پس از تایید\n\n"
    )
    kb = types.InlineKeyboardMarkup(row_width=1)
    if pts >= MIN_WITHDRAWAL_POINTS:
        text += "✅ <b>می‌تونی برداشت کنی!</b>"
        kb.add(ui_button(f"برداشت {MIN_WITHDRAWAL_TON} TON", "withdraw_start", "success"))
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)
    else:
        need = MIN_WITHDRAWAL_POINTS - pts
        text += f"❌ <b>{need}</b> امتیاز دیگر تا برداشت نیاز داری."
        bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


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
    r = withdrawals_col.insert_one(data)
    return r.inserted_id


def build_withdraw_channel_text(request, status="pending"):
    labels = {"pending": "⏳ در حال انتظار", "approved": "✅ تأیید شده", "rejected": "❌ لغو شده"}
    user_link = f"<a href='tg://user?id={request['user_id']}'>{esc(request.get('first_name', 'کاربر'))}</a>"
    return (
        f"💸 <b>درخواست برداشت TON</b>\n\n{DIV}\n"
        f"👤 کاربر: {user_link}\n"
        f"🆔 آیدی: <code>{request['user_id']}</code>\n"
        f"💰 مقدار: <b>{request['amount']} TON</b>\n"
        f"📍 ولت: <code>{esc(request['wallet'])}</code>\n"
        f"📅 زمان: {datetime.fromtimestamp(request['created_at']).strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        f"📌 <b>وضعیت:</b> {labels.get(status, status)}"
    )


def post_withdrawal_to_channel(req_id):
    req = withdrawals_col.find_one({"_id": ObjectId(str(req_id))})
    if not req:
        return
    try:
        sent = bot.send_message(
            WITHDRAWAL_CHANNEL,
            build_withdraw_channel_text(req, "pending"),
            parse_mode="HTML",
            disable_web_page_preview=True
        )
        withdrawals_col.update_one(
            {"_id": req["_id"]},
            {"$set": {"channel_message_id": sent.message_id, "channel_chat_id": sent.chat.id}}
        )
    except Exception as e:
        print(f"Channel post error: {e}")


def edit_withdraw_channel(req, new_status):
    if not req.get("channel_message_id"):
        return
    try:
        bot.edit_message_text(
            build_withdraw_channel_text(req, new_status),
            chat_id=req.get("channel_chat_id", WITHDRAWAL_CHANNEL),
            message_id=req["channel_message_id"],
            parse_mode="HTML",
            disable_web_page_preview=True
        )
    except Exception as e:
        print(f"Channel edit error: {e}")


def notify_owner_withdraw(req_id):
    req = withdrawals_col.find_one({"_id": ObjectId(str(req_id))})
    if not req:
        return
    user_link = f"<a href='tg://user?id={req['user_id']}'>{esc(req.get('first_name', 'کاربر'))}</a>"
    text = (
        f"💸 <b>درخواست برداشت جدید!</b>\n\n{DIV}\n"
        f"👤 کاربر: {user_link}\n"
        f"🆔 آیدی: <code>{req['user_id']}</code>\n"
        f"💰 مقدار: <b>{req['amount']} TON</b>\n"
        f"📍 ولت: <code>{esc(req['wallet'])}</code>\n\n"
        f"👇 تایید یا رد کن:"
    )
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        ui_button("تایید", f"wstat_approve_{req['_id']}", "success"),
        ui_button("رد کردن", f"wstat_reject_{req['_id']}", "danger"),
    )
    try:
        bot.send_message(OWNER_USER_ID, text, parse_mode="HTML", reply_markup=kb)
    except Exception as e:
        print(f"Notify owner error: {e}")


# -------------------- پروفایل --------------------
def show_profile(chat_id, uid, tg_user):
    user = get_user(uid)
    if not user:
        return
    vip_ok, vip_tier = has_active_vip(user)
    vip_tag = ""
    if vip_ok:
        t = VIP_TIERS[vip_tier]
        vip_tag = f"\n{t['emoji']} VIP: <b>{t['name']}</b>"
    ach_list = user.get("achievements", [])
    ach_text = ""
    if ach_list:
        ach_text = "\n🏆 <b>دستاوردها:</b>\n"
        for ach_id in ach_list[:6]:
            if ach_id in ACHIEVEMENTS:
                e, n, _, _ = ACHIEVEMENTS[ach_id]
                ach_text += f"  {e} {n}\n"

    text = (
        f"👤 <b>پروفایل</b>\n\n{DIV}\n\n"
        f"🆔 آیدی: <code>{uid}</code>\n"
        f"📛 نام: {esc(user.get('first_name', tg_user.first_name))}\n"
        f"🔗 یوزرنیم: @{esc(user.get('username') or '—')}{vip_tag}\n\n"
        f"{DIV}\n\n"
        f"⛏️ <b>معدن:</b>\n"
        f"  📊 سطح ماینر: <b>L{user.get('mining_level', 1)}</b>\n"
        f"  ⚡ نرخ فعلی: <b>{calculate_rate(user):.1f} امتیاز/ساعت</b>\n"
        f"  📦 کل جلسات: <b>{user.get('total_sessions', 0)}</b>\n"
        f"  💎 مجموع ماین: <b>{user.get('total_mined', 0):,}</b> امتیاز\n"
        f"  🔥 استریک: <b>{user.get('streak_days', 0)}</b> روز\n\n"
        f"💰 <b>حساب:</b>\n"
        f"  💰 امتیاز فعلی: <b>{user.get('points', 0)}</b>\n"
        f"  💎 معادل TON: <b>{user.get('points', 0) / POINTS_PER_TON:.4f} TON</b>\n"
        f"  🏭 تجهیزات: <b>{len(user.get('equipment', []))}</b> از {len(EQUIPMENT)}\n"
        f"  📢 تسک‌های MGRAM: <b>{user.get('total_mgram_tasks', 0)}</b>\n"
        f"  👥 دعوت‌ها: <b>{referrals_col.count_documents({'referrer_id': str(uid)})}</b>"
        f"{ach_text}"
    )
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))
    complete_mission(uid, "view_profile")


# -------------------- راهنما و پشتیبانی --------------------
def show_guide(chat_id, uid):
    channels = get_required_channels()
    ch_str = "، ".join(channels) if channels else "هیچ"
    text = (
        f"📖 <b>راهنمای ربات</b>\n\n{DIV}\n\n"
        f"⛏️ <b>۱. معدن</b>\n"
        f"  • هر جلسه {MINING_SESSION_HOURS} ساعت طول می‌کشه\n"
        f"  • روزانه <b>{BASE_SESSIONS_PER_DAY}</b> جلسه (با VIP بیشتر)\n"
        f"  • هرچه سطح ماینر بالاتر، نرخ بیشتر\n"
        f"  • 🎮 با Mini App تجربه بهتر با انیمیشن\n\n"
        f"📈 <b>۲. ارتقای ماینر</b>\n"
        f"  • ۷ سطح (L1 تا L7)\n"
        f"  • هر سطح نرخ ماین رو افزایش می‌ده\n\n"
        f"🏭 <b>۳. تجهیزات</b>\n"
        f"  • ۶ نوع تجهیز، بونوس دائمی\n"
        f"  • مجموع بونوس تا <b>+۲۳۰٪</b>\n\n"
        f"📢 <b>۴. تسک‌های درآمدی MGRAM</b>\n"
        f"  • هر تسک تاییدشده = <b>+{POINTS_MGRAM_TASK} امتیاز</b>\n"
        f"  • سقف روزانه: <b>{MGRAM_DAILY_TASK_LIMIT}</b> تسک\n"
        f"  • عضویت در کانال‌های تبلیغاتی\n\n"
        f"📅 <b>۵. ماموریت‌ها</b>\n"
        f"  • ۶ ماموریت روزانه\n"
        f"  • تکمیل همه: <b>+۲۰۰</b> بونوس\n\n"
        f"🎁 <b>۶. صندوق شانس</b>\n"
        f"  • روزانه ۱ بار (با VIP بیشتر)\n"
        f"  • جایزه ۳۰ تا ۸۰۰ امتیاز\n\n"
        f"🏆 <b>۷. لیدربرد</b>\n"
        f"  • هفتگی، ریست شنبه ۰۰:۰۰\n"
        f"  • دو لیدربرد: عادی و VIP\n\n"
        f"👥 <b>۸. دعوت</b>\n"
        f"  • هر دعوت: <b>+{POINTS_PER_REFERRAL} امتیاز</b>\n"
        f"  • سقف روزانه: <b>{DAILY_REFERRAL_LIMIT}</b>\n"
        f"  • پاداش سطح ۲: <b>+{POINTS_PER_REFERRAL_L2}</b>\n\n"
        f"👑 <b>۹. VIP</b>\n"
        f"  • ۳ پلن: نقره‌ای، طلایی، الماس\n"
        f"  • سرعت بیشتر، جلسات بیشتر، پاداش روزانه\n\n"
        f"{DIV}\n\n"
        f"💎 <b>تبدیل به TON:</b>\n"
        f"  • <b>{POINTS_PER_TON}</b> امتیاز = ۱ TON\n"
        f"  • حداقل برداشت: <b>{MIN_WITHDRAWAL_POINTS}</b> امتیاز ({MIN_WITHDRAWAL_TON} TON)\n\n"
        f"📢 <b>کانال‌های اجباری:</b> {esc(ch_str)}"
    )
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


def show_support(chat_id, uid):
    user_states[uid] = {"flow": "support"}
    bot.send_message(
        chat_id,
        f"📞 <b>پشتیبانی</b>\n\n{DIV}\n\n"
        f"پیام خود را بنویسید تا برای مدیریت ارسال شود.\n"
        f"👤 مدیریت: @{OWNER_USERNAME}\n\n"
        f"⚠️ پیام به صورت ناشناس ارسال می‌شه.",
        parse_mode="HTML",
        reply_markup=cancel_kb()
    )


# -------------------- پنل ادمین --------------------
def show_admin_stats(chat_id):
    total_users = users_col.count_documents({})
    total_points = sum(u.get("points", 0) for u in users_col.find({}, {"points": 1}))
    total_mined = sum(u.get("total_mined", 0) for u in users_col.find({}, {"total_mined": 1}))
    today_users = users_col.count_documents({"joined_at": {"$gte": time.time() - 86400}})
    active_today = users_col.count_documents({"last_seen": {"$gte": time.time() - 86400}})
    pending_withdraw = withdrawals_col.count_documents({"status": "pending"})
    approved_withdraw = withdrawals_col.count_documents({"status": "approved"})
    total_paid = sum(w.get("amount", 0) for w in withdrawals_col.find({"status": "approved"}))
    vip_count = users_col.count_documents({"vip_expires": {"$gt": time.time()}})
    pending_vip = vip_requests_col.count_documents({"status": "pending"})
    mining_now = users_col.count_documents({"mining_end": {"$gt": time.time()}})
    today = get_today_str()
    today_mgram = mgram_logs_col.count_documents({"date": today})

    bot_state = "🟢 روشن" if is_bot_enabled() else "🔴 خاموش"
    channels = get_required_channels()
    ch_str = "، ".join(channels) if channels else "هیچ"
    admins = get_admins()

    text = (
        f"📊 <b>آمار ربات</b>\n\n{DIV}\n\n"
        f"🤖 وضعیت ربات: {bot_state}\n"
        f"📢 کانال‌ها: {esc(ch_str)}\n"
        f"👑 ادمین‌ها: {len(admins) + 1}\n\n"
        f"👥 <b>کاربران:</b>\n"
        f"  • کل: <b>{total_users}</b>\n"
        f"  • ۲۴ ساعت اخیر: <b>{today_users}</b>\n"
        f"  • فعال ۲۴ ساعت: <b>{active_today}</b>\n"
        f"  • در حال ماین: <b>{mining_now}</b>\n\n"
        f"💎 <b>VIP:</b>\n"
        f"  • فعال: <b>{vip_count}</b>\n"
        f"  • در انتظار: <b>{pending_vip}</b>\n\n"
        f"📢 <b>تسک MGRAM امروز:</b> <b>{today_mgram}</b>\n\n"
        f"💰 <b>امتیازات:</b>\n"
        f"  • در گردش: <b>{total_points:,}</b>\n"
        f"  • معادل TON: <b>{total_points / POINTS_PER_TON:.2f}</b>\n"
        f"  • کل ماین شده: <b>{total_mined:,}</b>\n\n"
        f"💸 <b>برداشت‌ها:</b>\n"
        f"  • در انتظار: <b>{pending_withdraw}</b>\n"
        f"  • تایید شده: <b>{approved_withdraw}</b>\n"
        f"  • مجموع پرداختی: <b>{total_paid:.4f} TON</b>"
    )
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(chat_id))


def show_channels_admin(chat_id):
    channels = get_required_channels()
    text = f"📢 <b>مدیریت کانال‌های اجباری</b>\n\n{DIV}\n\n"
    if not channels:
        text += "هیچ کانالی تنظیم نشده.\n"
    else:
        text += "<b>کانال‌های فعلی:</b>\n"
        for i, ch in enumerate(channels, 1):
            text += f"  {i}. {esc(ch)}\n"
    text += "\n💡 از دکمه‌های زیر استفاده کن:"
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(ui_button("افزودن کانال", "admin_add_channel", "success"))
    for ch in channels:
        kb.add(ui_button(f"حذف {ch}", f"admin_del_channel:{ch}", "danger"))
    kb.add(ui_button("بازگشت", "admin_back", "primary"))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


def show_vip_admin(chat_id):
    pending = list(vip_requests_col.find({"status": "pending"}).sort("created_at", -1))
    active = list(users_col.find({"vip_expires": {"$gt": time.time()}}))

    text = f"🎫 <b>مدیریت VIP</b>\n\n{DIV}\n\n"
    text += f"👥 کاربران VIP فعال: <b>{len(active)}</b>\n"
    text += f"⏳ درخواست‌های در انتظار: <b>{len(pending)}</b>\n\n"

    kb = types.InlineKeyboardMarkup(row_width=1)
    if pending:
        for req in pending:
            tier = VIP_TIERS.get(req.get("tier"), {})
            text += (
                f"📋 درخواست جدید:\n"
                f"  👤 {esc(req.get('first_name', 'کاربر'))} (<code>{req['user_id']}</code>)\n"
                f"  💎 {tier.get('emoji', '')} {tier.get('name', '')} — {req.get('price', 0):,} تومن\n\n"
            )
            kb.add(ui_button(
                f"تایید {req.get('first_name', 'کاربر')} — {tier.get('emoji', '')}",
                f"vip_approve:{req['_id']}",
                "success"
            ))
            kb.add(ui_button(
                f"رد {req.get('first_name', 'کاربر')}",
                f"vip_reject:{req['_id']}",
                "danger"
            ))
    kb.add(ui_button("بازگشت", "admin_back", "primary"))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


def show_admins_admin(chat_id):
    admins = get_admins()
    text = f"👤 <b>مدیریت ادمین‌ها</b>\n\n{DIV}\n\n"
    text += (
        f"👑 <b>مالک اصلی:</b>\n"
        f"<a href='tg://user?id={OWNER_USER_ID}'>@{OWNER_USERNAME}</a>\n"
        f"(<code>{OWNER_USER_ID}</code>)\n\n"
    )
    if admins:
        text += f"📋 <b>ادمین‌ها ({len(admins)}):</b>\n"
        for adm in admins:
            uid = adm.get("user_id", "")
            name = adm.get("first_name", "نامشخص")
            text += f"  • <a href='tg://user?id={uid}'>{esc(name)}</a> (<code>{uid}</code>)\n"
    else:
        text += "هیچ ادمین اضافه‌شده‌ای وجود ندارد.\n"
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(ui_button("افزودن ادمین", "owner_add_admin", "success"))
    for adm in admins:
        uid = adm.get("user_id", "")
        name = adm.get("first_name", "نامشخص")
        kb.add(ui_button(f"حذف {name}", f"owner_del_admin:{uid}", "danger"))
    kb.add(ui_button("بازگشت", "admin_back", "primary"))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


def show_settings(chat_id):
    text = (
        f"⚙️ <b>تنظیمات</b>\n\n{DIV}\n\n"
        f"💳 <b>شماره کارت:</b>\n<code>{esc(get_card_number())}</code>\n"
        f"👤 <b>نام صاحب کارت:</b> {esc(get_card_name())}\n\n"
        f"👇 برای تغییر، دکمه مناسب را بزن:"
    )
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(ui_button("تغییر شماره کارت", "settings_card_number", "warning"))
    kb.add(ui_button("تغییر نام صاحب کارت", "settings_card_name", "warning"))
    kb.add(ui_button("بازگشت", "admin_back", "primary"))
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=kb)


# -------------------- پیام همگانی --------------------
def show_broadcast_prompt(chat_id):
    user_states[OWNER_USER_ID] = {"flow": "broadcast"}
    bot.send_message(
        chat_id,
        f"📢 <b>پیام همگانی</b>\n\n{DIV}\n\nپیام خود را ارسال کن.\n\n"
        f"⚠️ برای همه کاربران ارسال می‌شود.\n"
        f"🛑 لغو: /cancel",
        parse_mode="HTML",
        reply_markup=cancel_kb()
    )


def do_broadcast(message):
    user_states.pop(OWNER_USER_ID, None)
    bot.reply_to(message, "⏳ در حال ارسال...")
    total = success = failed = 0
    for u in users_col.find({}, {"user_id": 1}):
        total += 1
        try:
            bot.copy_message(int(u["user_id"]), message.chat.id, message.message_id)
            success += 1
            time.sleep(0.05)
        except Exception:
            failed += 1
    bot.send_message(
        message.chat.id,
        f"✅ <b>ارسال پایان یافت</b>\n\n📊 کل: {total}\n✅ موفق: {success}\n❌ ناموفق: {failed}",
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(OWNER_USER_ID)
    )


# -------------------- /start --------------------
@bot.message_handler(commands=["start"])
def start_handler(message):
    uid = message.from_user.id
    parts = (message.text or "").split(maxsplit=1)
    referrer_id = None
    if len(parts) > 1:
        payload = parts[1].strip()
        if payload.startswith("ref_"):
            r = payload[4:]
            if r.isdigit() and int(r) != uid:
                referrer_id = r

    save_user(message.from_user, referrer_id)

    if not is_bot_enabled() and not is_admin(uid):
        bot.send_message(message.chat.id, maintenance_msg(), parse_mode="HTML")
        return

    member, failed = is_member(uid)
    if not member:
        show_join_message(message.chat.id, failed)
        return

    credit_referrer_if_needed(uid)

    user = get_user(uid)
    today = get_today_str()
    if user and user.get("daily_bonus_date") != today:
        vip_ok, vip_tier = has_active_vip(user)
        if vip_ok:
            bonus = VIP_TIERS[vip_tier]["daily_bonus"]
            add_points(uid, bonus)
            users_col.update_one({"user_id": str(uid)}, {"$set": {"daily_bonus_date": today}})
            try:
                bot.send_message(
                    chat_id=message.chat.id,
                    text=f"👑 <b>پاداش روزانه VIP:</b> +{bonus} امتیاز به حسابت اضافه شد!",
                    parse_mode="HTML"
                )
            except Exception:
                pass

    welcome = (
        f"🎉 <b>سلام {esc(message.from_user.first_name)} عزیز!</b>\n\n"
        f"به <b>امپراتوری معدن TON</b> خوش آمدید! ⛏️\n\n{DIV}\n\n"
        f"💡 <b>چطور درآمد کسب کنم؟</b>\n\n"
        f"  ⛏️ از بخش معدن، ماینر خودت رو فعال کن\n"
        f"  💰 هر جلسه {MINING_SESSION_HOURS} ساعته امتیاز جمع کن\n"
        f"  📈 ماینرت رو ارتقا بده تا سریع‌تر بشه\n"
        f"  🏭 تجهیزات بخر تا ضریب دائمی بگیری\n"
        f"  📢 تسک‌های MGRAM رو انجام بده (<b>+{POINTS_MGRAM_TASK}</b> هر تسک)\n"
        f"  🎁 صندوق شانس و ماموریت‌ها رو انجام بده\n"
        f"  💎 امتیازها رو به TON تبدیل کن\n\n"
        f"{DIV}\n\n"
        f"💎 <b>{POINTS_PER_TON} امتیاز = ۱ TON</b>\n"
        f"💰 <b>حداقل برداشت: {MIN_WITHDRAWAL_POINTS} امتیاز ({MIN_WITHDRAWAL_TON} TON)</b>\n\n"
        f"👇 <b>از منوی زیر شروع کن:</b>"
    )
    bot.send_message(message.chat.id, welcome, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


@bot.message_handler(commands=["menu"])
def menu_handler(message):
    uid = message.from_user.id
    save_user(message.from_user)
    if not is_bot_enabled() and not is_admin(uid):
        bot.send_message(message.chat.id, maintenance_msg(), parse_mode="HTML")
        return
    member, failed = is_member(uid)
    if not member:
        show_join_message(message.chat.id, failed)
        return
    credit_referrer_if_needed(uid)
    show_main_menu(message.chat.id, uid)


# -------------------- متن‌ها --------------------
@bot.message_handler(func=lambda m: True, content_types=["text"])
def message_handler(message):
    uid = message.from_user.id
    text = (message.text or "").strip()
    save_user(message.from_user)

    if user_states.get(uid, {}).get("flow") == "broadcast" and is_owner(uid):
        if text in ("❌ لغو", "/cancel"):
            user_states.pop(uid, None)
            bot.send_message(uid, "🛑 لغو شد.", reply_markup=main_menu_keyboard(uid))
            return
        do_broadcast(message)
        return

    if uid in admin_reply_state and is_admin(uid):
        target_uid = admin_reply_state[uid]
        try:
            bot.send_message(int(target_uid), f"📩 <b>پاسخ مدیریت:</b>\n\n{esc(text)}", parse_mode="HTML")
            bot.reply_to(message, "✅ پاسخ ارسال شد.")
        except Exception as e:
            bot.reply_to(message, f"❌ خطا: {e}")
        admin_reply_state.pop(uid, None)
        return

    if not is_bot_enabled() and not is_admin(uid):
        bot.send_message(message.chat.id, maintenance_msg(), parse_mode="HTML")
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
                show_main_menu(message.chat.id, uid, f"🛑 لغو شد و {refund} امتیاز برگشت.")
                return
            user_states.pop(uid, None)
            show_main_menu(message.chat.id, uid, "🛑 لغو شد.")
            return
        if state.get("flow") == "vip_receipt":
            bot.reply_to(message, "📸 لطفاً تصویر رسید واریز را ارسال کن (عکس یا فایل).\n\n🛑 لغو: /cancel")
            return
        if state.get("flow") == "withdraw":
            handle_withdraw_input(message, state)
            return
        if state.get("flow") == "support":
            handle_support_input(message, state)
            return
        if state.get("flow") == "add_channel":
            handle_add_channel(message, state)
            return
        if state.get("flow") == "add_admin":
            handle_add_admin(message, state)
            return
        if state.get("flow") == "settings_card":
            handle_settings_card(message, state)
            return

    if text == "⛏️ معدن":
        show_mining(message.chat.id, uid)
    elif text == "📈 ارتقای ماینر":
        show_upgrade_miner(message.chat.id, uid)
    elif text == "🏭 تجهیزات":
        show_equipment(message.chat.id, uid)
    elif text == "📢 تسک‌های درآمدی":
        show_mgram_tasks(message.chat.id, uid)
    elif text == "📅 ماموریت‌ها":
        show_missions(message.chat.id, uid)
    elif text == "🎁 صندوق شانس":
        show_lucky_box(message.chat.id, uid)
    elif text == "💸 برداشت":
        show_treasury(message.chat.id, uid)
    elif text == "👑 VIP":
        show_vip(message.chat.id, uid)
    elif text == "🏆 لیدربرد":
        show_leaderboard(message.chat.id, uid)
    elif text == "👥 دعوت":
        show_referral(message.chat.id, uid)
    elif text == "👤 پروفایل":
        show_profile(message.chat.id, uid, message.from_user)
    elif text == "📖 راهنما":
        show_guide(message.chat.id, uid)
    elif text == "📞 پشتیبانی":
        show_support(message.chat.id, uid)
    elif text == "📊 آمار کاربران" and is_admin(uid):
        show_admin_stats(message.chat.id)
    elif text == "📢 کانال‌ها" and is_admin(uid):
        show_channels_admin(message.chat.id)
    elif text == "🎫 مدیریت VIP" and is_admin(uid):
        show_vip_admin(message.chat.id)
    elif text == "👤 ادمین‌ها" and is_owner(uid):
        show_admins_admin(message.chat.id)
    elif text == "📢 پیام همگانی" and is_owner(uid):
        show_broadcast_prompt(message.chat.id)
    elif "⚙" in text and "تنظیمات" in text and is_admin(uid):
        try:
            show_settings(message.chat.id)
        except Exception as e:
            print(f"[ERROR] settings: {e}")
            bot.reply_to(message, f"❌ خطا در باز کردن تنظیمات: {e}")
    elif text == "🔴 خاموش کردن ربات" and is_admin(uid):
        set_bot_enabled(False)
        bot.reply_to(message, "🔴 ربات خاموش شد.", reply_markup=main_menu_keyboard(uid))
    elif text == "🟢 روشن کردن ربات" and is_admin(uid):
        set_bot_enabled(True)
        bot.reply_to(message, "🟢 ربات روشن شد.", reply_markup=main_menu_keyboard(uid))
    elif text == "❌ لغو":
        user_states.pop(uid, None)
        show_main_menu(message.chat.id, uid)
    else:
        bot.reply_to(message, "از دکمه‌های منو استفاده کن.", reply_markup=main_menu_keyboard(uid))


# -------------------- هندلرها --------------------
def handle_withdraw_input(message, state):
    uid = message.from_user.id
    text = (message.text or "").strip()
    step = state.get("step")

    if step == "wallet":
        wallet = text.strip()
        if not is_valid_ton_wallet(wallet):
            bot.reply_to(message, "❌ آدرس ولت معتبر نیست.", reply_markup=cancel_kb())
            return
        amount = state.get("amount", MIN_WITHDRAWAL_TON)
        pts = state.get("points_deducted", MIN_WITHDRAWAL_POINTS)
        req_id = create_withdrawal_request(uid, amount, wallet, pts)
        post_withdrawal_to_channel(req_id)
        notify_owner_withdraw(req_id)
        user_states.pop(uid, None)
        bot.reply_to(
            message,
            f"✅ <b>درخواست برداشت ثبت شد!</b>\n\n{DIV}\n"
            f"💰 مقدار: <b>{amount} TON</b>\n"
            f"📍 ولت: <code>{esc(wallet)}</code>\n\n"
            f"⏳ در انتظار تایید مدیریت...",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(uid)
        )


def handle_support_input(message, state):
    uid = message.from_user.id
    text = (message.text or "").strip()
    if len(text) > 2000:
        bot.reply_to(message, "❌ پیام خیلی طولانی است.")
        return
    support_col.insert_one({
        "user_id": str(uid),
        "first_name": message.from_user.first_name or "",
        "username": message.from_user.username,
        "message": text,
        "created_at": time.time()
    })
    user_states.pop(uid, None)
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(ui_button("پاسخ", f"support_reply_{uid}", "success"))
    try:
        bot.send_message(
            OWNER_USER_ID,
            f"📞 <b>پیام جدید پشتیبانی</b>\n\n{DIV}\n"
            f"👤 {esc(message.from_user.first_name or 'کاربر')} (<code>{uid}</code>)\n\n"
            f"💬 {esc(text)}",
            parse_mode="HTML",
            reply_markup=kb
        )
    except Exception:
        pass
    bot.reply_to(message, "✅ پیام ارسال شد.", reply_markup=main_menu_keyboard(uid))


def handle_add_channel(message, state):
    uid = message.from_user.id
    if not is_admin(uid):
        user_states.pop(uid, None)
        return
    text = (message.text or "").strip()
    channel = normalize_channel(text)
    if not channel or len(channel) < 5:
        bot.reply_to(message, "❌ آیدی نامعتبر.\nمثال: <code>@mychannel</code>", parse_mode="HTML", reply_markup=cancel_kb())
        return
    try:
        bot_me = bot.get_me()
        m = bot.get_chat_member(channel, bot_me.id)
        if m.status not in ("administrator", "creator"):
            bot.reply_to(message, f"❌ ربات در {esc(channel)} ادمین نیست.", parse_mode="HTML", reply_markup=cancel_kb())
            return
    except Exception:
        bot.reply_to(message, f"❌ خطا در دسترسی به {esc(channel)}.", parse_mode="HTML", reply_markup=cancel_kb())
        return
    channels = get_required_channels()
    if channel in channels:
        bot.reply_to(message, "⚠️ از قبل وجود دارد.", reply_markup=cancel_kb())
        return
    channels.append(channel)
    set_required_channels(channels)
    user_states.pop(uid, None)
    bot.reply_to(message, f"✅ کانال {esc(channel)} اضافه شد.", parse_mode="HTML", reply_markup=main_menu_keyboard(uid))


def handle_add_admin(message, state):
    uid = message.from_user.id
    if not is_owner(uid):
        user_states.pop(uid, None)
        return
    text = (message.text or "").strip()
    if not text.isdigit():
        bot.reply_to(message, "❌ آیدی عددی وارد کن.", reply_markup=cancel_kb())
        return
    target = int(text)
    if target == OWNER_USER_ID:
        bot.reply_to(message, "❌ مالک اصلی از قبل ادمین است.", reply_markup=cancel_kb())
        return
    fname = "نامشخص"
    try:
        u = bot.get_chat(target)
        fname = u.first_name or "نامشخص"
    except Exception:
        pass
    ok, msg = add_admin(target, fname)
    user_states.pop(uid, None)
    if ok:
        bot.reply_to(
            message,
            f"✅ <b>{esc(msg)}</b>\n\n👤 {esc(fname)} (<code>{target}</code>)\n\n"
            f"⚠️ ادمین جدید باید یک‌بار /start بزند.",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(uid)
        )
        try:
            bot.send_message(target, "🎉 <b>شما ادمین شدید!</b>\n\n/start بزن.", parse_mode="HTML")
        except Exception:
            pass
    else:
        bot.reply_to(message, f"❌ {esc(msg)}", reply_markup=main_menu_keyboard(uid))


def handle_settings_card(message, state):
    uid = message.from_user.id
    if not is_admin(uid):
        user_states.pop(uid, None)
        return
    text = (message.text or "").strip()
    if len(text) < 4:
        bot.reply_to(message, "❌ مقدار نامعتبر. حداقل ۴ کاراکتر.", reply_markup=cancel_kb())
        return
    key = state.get("key")
    try:
        if key == "card_number":
            set_setting("card_number", text)
        elif key == "card_name":
            set_setting("card_name", text)
        user_states.pop(uid, None)
        bot.reply_to(message, "✅ تنظیمات ذخیره شد.", reply_markup=main_menu_keyboard(uid))
    except Exception as e:
        print(f"[ERROR] settings save: {e}")
        bot.reply_to(message, f"❌ خطا: {e}", reply_markup=main_menu_keyboard(uid))


# -------------------- رسید VIP --------------------
@bot.message_handler(
    content_types=['photo', 'video', 'document'],
    func=lambda m: user_states.get(m.from_user.id, {}).get("flow") == "vip_receipt"
)
def handle_vip_receipt_media(message):
    uid = message.from_user.id
    state = user_states.get(uid)
    if not state:
        return
    tier = state.get("tier")
    if tier not in VIP_TIERS:
        user_states.pop(uid, None)
        bot.reply_to(message, "❌ خطا. دوباره از منوی VIP تلاش کن.", reply_markup=main_menu_keyboard(uid))
        return
    t = VIP_TIERS[tier]

    req_data = {
        "user_id": str(uid),
        "first_name": message.from_user.first_name or "کاربر",
        "username": message.from_user.username,
        "tier": tier,
        "price": t["price"],
        "status": "pending",
        "created_at": time.time(),
    }
    req_id = vip_requests_col.insert_one(req_data).inserted_id
    user_states.pop(uid, None)

    bot.reply_to(
        message,
        f"✅ <b>رسید دریافت شد!</b>\n\n{DIV}\n"
        f"💎 پلن: {t['emoji']} <b>{t['name']}</b>\n"
        f"💰 مبلغ: <b>{t['price']:,}</b> تومن\n\n"
        f"⏳ منتظر تایید مدیریت...",
        parse_mode="HTML",
        reply_markup=main_menu_keyboard(uid)
    )

    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        ui_button("تایید", f"vip_approve:{req_id}", "success"),
        ui_button("رد", f"vip_reject:{req_id}", "danger")
    )
    try:
        bot.send_message(
            OWNER_USER_ID,
            f"🎫 <b>درخواست VIP جدید!</b>\n\n{DIV}\n"
            f"👤 {esc(message.from_user.first_name or 'کاربر')}\n"
            f"🆔 <code>{uid}</code>\n"
            f"💎 {t['emoji']} <b>{t['name']}</b> — <b>{t['price']:,}</b> تومن\n\n"
            f"📸 رسید پیوست شده در پیام بعدی 👇",
            parse_mode="HTML",
            reply_markup=kb
        )
        bot.forward_message(OWNER_USER_ID, message.chat.id, message.message_id)
    except Exception as e:
        print(f"VIP receipt forward error: {e}")


# -------------------- Callback Handler --------------------
@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call):
    uid = call.from_user.id
    data = call.data or ""

    if not is_bot_enabled() and not is_admin(uid):
        bot.answer_callback_query(call.id, "ربات موقتاً خاموش است.", show_alert=True)
        return

    # تسک MGRAM
    if data.startswith("mgram_check:"):
        try:
            task_ids_str = data.split(":", 1)[1]
        except IndexError:
            bot.answer_callback_query(call.id, "❌ خطا.", show_alert=True)
            return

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
                f"⚠️ سهمیه امروز تکمیل شده ({MGRAM_DAILY_TASK_LIMIT} تسک). فردا دوباره امتحان کن!",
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
            bot.answer_callback_query(call.id, f"✅ {verified_new} تسک! +{total_awarded} امتیاز")
            try:
                bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
            except Exception:
                pass
            new_pts = get_user(uid).get("points", 0)
            bot.send_message(
                call.message.chat.id,
                f"🎉 <b>{verified_new} تسک با موفقیت انجام شد!</b>\n\n{DIV}\n"
                f"💰 <b>+{total_awarded} امتیاز</b> به حسابت اضافه شد.\n"
                f"📊 امتیاز فعلی: <b>{new_pts}</b>\n"
                f"💎 معادل: <b>{new_pts / POINTS_PER_TON:.4f} TON</b>",
                parse_mode="HTML",
                reply_markup=main_menu_keyboard(uid)
            )
        else:
            bot.answer_callback_query(
                call.id,
                "❌ تسک‌ها هنوز تایید نشدن. ابتدا در کانال‌ها عضو شو.",
                show_alert=True
            )
        return

    if data == "check_membership":
        member, failed = is_member(uid)
        if not member:
            bot.answer_callback_query(call.id, "❌ هنوز عضو نشدی!", show_alert=True)
            return
        save_user(call.from_user)
        credit_referrer_if_needed(uid)
        bot.answer_callback_query(call.id, "✅ تایید شد!")
        try:
            bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception:
            pass
        show_main_menu(call.message.chat.id, uid, "🎉 <b>خوش آمدی!</b>")
        return

    if data == "mining_start":
        ok, msg = start_mining(uid)
        if ok:
            bot.answer_callback_query(call.id, "✅ ماینینگ شروع شد!")
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            show_mining(call.message.chat.id, uid)
        else:
            bot.answer_callback_query(call.id, f"❌ {msg}", show_alert=True)
        return

    if data == "mining_collect":
        ok, msg, pts = collect_mining(uid)
        if ok:
            bot.answer_callback_query(call.id, f"✅ {pts} امتیاز جمع شد!")
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            new_pts = get_user(uid).get("points", 0)
            text = (
                f"🎉 <b>جمع‌آوری موفق!</b>\n\n{DIV}\n\n"
                f"💰 <b>+{pts} امتیاز</b> به حسابت اضافه شد.\n"
                f"📊 امتیاز فعلی: <b>{new_pts}</b>\n"
                f"💎 معادل: <b>{new_pts / POINTS_PER_TON:.4f} TON</b>"
            )
            kb = types.InlineKeyboardMarkup(row_width=1)
            kb.add(ui_button("شروع ماینینگ بعدی", "mining_start", "success"))
            webapp_btn = webapp_button()
            if webapp_btn:
                kb.add(webapp_btn)
            bot.send_message(call.message.chat.id, text, parse_mode="HTML", reply_markup=kb)
        else:
            bot.answer_callback_query(call.id, f"❌ {msg}", show_alert=True)
        return

    if data == "miner_upgrade":
        ok, msg = do_upgrade_miner(uid)
        if ok:
            bot.answer_callback_query(call.id, f"✅ {msg}")
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            show_upgrade_miner(call.message.chat.id, uid)
        else:
            bot.answer_callback_query(call.id, f"❌ {msg}", show_alert=True)
        return

    if data.startswith("eq_buy:"):
        eq_id = data.split(":", 1)[1]
        ok, msg = buy_equipment(uid, eq_id)
        if ok:
            bot.answer_callback_query(call.id, f"✅ {msg}")
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            show_equipment(call.message.chat.id, uid)
        else:
            bot.answer_callback_query(call.id, f"❌ {msg}", show_alert=True)
        return

    if data.startswith("eq_insufficient:"):
        bot.answer_callback_query(call.id, "❌ امتیاز کافی نداری!", show_alert=True)
        return

    if data == "lucky_open":
        ok, msg, reward = open_lucky_box(uid)
        if ok:
            bot.answer_callback_query(call.id, f"🎁 +{reward} امتیاز!")
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            new_pts = get_user(uid).get("points", 0)
            text = (
                f"🎁 <b>صندوق باز شد!</b>\n\n{DIV}\n\n"
                f"🎉 جایزه: <b>+{reward} امتیاز</b>\n"
                f"📊 امتیاز فعلی: <b>{new_pts}</b>"
            )
            bot.send_message(call.message.chat.id, text, parse_mode="HTML", reply_markup=main_menu_keyboard(uid))
        else:
            bot.answer_callback_query(call.id, f"❌ {msg}", show_alert=True)
        return

    if data == "withdraw_start":
        user = get_user(uid)
        if not user or user.get("points", 0) < MIN_WITHDRAWAL_POINTS:
            bot.answer_callback_query(call.id, "❌ امتیاز کافی نداری!", show_alert=True)
            return
        if not deduct_points(uid, MIN_WITHDRAWAL_POINTS):
            bot.answer_callback_query(call.id, "❌ خطا!", show_alert=True)
            return
        bot.answer_callback_query(call.id, "✅ امتیاز کسر شد.")
        user_states[uid] = {
            "flow": "withdraw",
            "step": "wallet",
            "amount": MIN_WITHDRAWAL_TON,
            "points_deducted": MIN_WITHDRAWAL_POINTS
        }
        bot.send_message(
            call.message.chat.id,
            f"💎 <b>برداشت TON</b>\n\n{DIV}\n\n"
            f"✅ <b>{MIN_WITHDRAWAL_POINTS} امتیاز</b> کسر شد.\n\n"
            f"📍 <b>آدرس ولت TON خود را وارد کن:</b>\n"
            f"مثال: <code>UQ...</code> یا <code>EQ...</code>\n\n"
            f"🛑 لغو: /cancel",
            parse_mode="HTML",
            reply_markup=cancel_kb()
        )
        return

    if data.startswith("vip_buy:"):
        tier = data.split(":", 1)[1]
        if tier not in VIP_TIERS:
            bot.answer_callback_query(call.id, "❌ پلن نامعتبر.", show_alert=True)
            return
        t = VIP_TIERS[tier]
        user_states[uid] = {"flow": "vip_receipt", "tier": tier}
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            f"👑 <b>خرید VIP — {t['emoji']} {t['name']}</b>\n\n{DIV}\n\n"
            f"💰 مبلغ: <b>{t['price']:,}</b> تومن\n"
            f"⏱️ مدت: <b>{t['days']}</b> روز\n\n"
            f"💳 <b>شماره کارت:</b>\n<code>{esc(get_card_number())}</code>\n"
            f"👤 <b>به نام:</b> {esc(get_card_name())}\n\n"
            f"📸 <b>پس از واریز، تصویر رسید را در همین چت ارسال کن.</b>\n\n"
            f"🛑 لغو: /cancel",
            parse_mode="HTML",
            reply_markup=cancel_kb()
        )
        return

    if data.startswith("vip_approve:"):
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "⛔ دسترسی ندارید.", show_alert=True)
            return
        try:
            req_id = data.split(":", 1)[1]
            req = vip_requests_col.find_one({"_id": ObjectId(req_id)})
            if not req:
                bot.answer_callback_query(call.id, "❌ پیدا نشد.", show_alert=True)
                return
            if req.get("status") != "pending":
                bot.answer_callback_query(call.id, "❌ قبلاً پردازش شده.", show_alert=True)
                return
            tier = req.get("tier")
            if tier not in VIP_TIERS:
                bot.answer_callback_query(call.id, "❌ پلن نامعتبر.", show_alert=True)
                return
            t = VIP_TIERS[tier]
            expires = time.time() + t["days"] * 86400
            users_col.update_one(
                {"user_id": str(req["user_id"])},
                {"$set": {"vip_tier": tier, "vip_expires": expires}}
            )
            vip_requests_col.update_one(
                {"_id": req["_id"]},
                {"$set": {"status": "approved", "processed_at": time.time()}}
            )
            bot.answer_callback_query(call.id, "✅ تایید شد!")
            try:
                bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
            except Exception:
                pass
            try:
                bot.send_message(
                    int(req["user_id"]),
                    f"🎉 <b>VIP فعال شد!</b>\n\n{DIV}\n\n"
                    f"{t['emoji']} <b>{t['name']}</b>\n"
                    f"⏱️ مدت: <b>{t['days']}</b> روز\n"
                    f"⚡ ×{t['speed_mult']} سرعت ماین\n\n"
                    f"همین الان می‌تونی از مزایا استفاده کنی!",
                    parse_mode="HTML"
                )
            except Exception:
                pass
        except Exception as e:
            bot.answer_callback_query(call.id, f"❌ خطا: {e}", show_alert=True)
        return

    if data.startswith("vip_reject:"):
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "⛔ دسترسی ندارید.", show_alert=True)
            return
        try:
            req_id = data.split(":", 1)[1]
            req = vip_requests_col.find_one({"_id": ObjectId(req_id)})
            if req:
                vip_requests_col.update_one(
                    {"_id": req["_id"]},
                    {"$set": {"status": "rejected", "processed_at": time.time()}}
                )
            bot.answer_callback_query(call.id, "❌ رد شد.")
            try:
                bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
            except Exception:
                pass
            if req:
                try:
                    bot.send_message(
                        int(req["user_id"]),
                        "❌ <b>درخواست VIP رد شد.</b>\n\nبرای پیگیری: @" + OWNER_USERNAME,
                        parse_mode="HTML"
                    )
                except Exception:
                    pass
        except Exception as e:
            bot.answer_callback_query(call.id, f"❌ خطا: {e}", show_alert=True)
        return

    if data.startswith("support_reply_"):
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "⛔ دسترسی ندارید.", show_alert=True)
            return
        try:
            target = data.split("_")[2]
        except IndexError:
            bot.answer_callback_query(call.id, "❌ خطا.", show_alert=True)
            return
        admin_reply_state[uid] = target
        bot.answer_callback_query(call.id, "📩 حالت پاسخ فعال شد.")
        bot.send_message(call.message.chat.id, f"📩 پاسخ به <code>{target}</code> — بنویسید:", parse_mode="HTML")
        return

    if data == "admin_add_channel":
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "⛔", show_alert=True)
            return
        user_states[uid] = {"flow": "add_channel"}
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "📢 آیدی کانال را ارسال کن:\nمثال: <code>@mychannel</code>\n\n⚠️ ربات باید ادمین باشد.", parse_mode="HTML", reply_markup=cancel_kb())
        return

    if data.startswith("admin_del_channel:"):
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "⛔", show_alert=True)
            return
        ch = data.split(":", 1)[1]
        channels = get_required_channels()
        if ch in channels:
            channels.remove(ch)
            set_required_channels(channels)
            bot.answer_callback_query(call.id, "✅ حذف شد.")
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            show_channels_admin(call.message.chat.id)
        else:
            bot.answer_callback_query(call.id, "❌ پیدا نشد.", show_alert=True)
        return

    if data == "admin_back":
        bot.answer_callback_query(call.id)
        try:
            bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception:
            pass
        show_main_menu(call.message.chat.id, uid)
        return

    if data == "owner_add_admin":
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "⛔", show_alert=True)
            return
        user_states[OWNER_USER_ID] = {"flow": "add_admin"}
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "👤 آیدی عددی کاربر را ارسال کن:\nمثال: <code>123456789</code>", parse_mode="HTML", reply_markup=cancel_kb())
        return

    if data.startswith("owner_del_admin:"):
        if not is_owner(uid):
            bot.answer_callback_query(call.id, "⛔", show_alert=True)
            return
        target = data.split(":", 1)[1]
        ok, msg = remove_admin(target)
        if ok:
            bot.answer_callback_query(call.id, "✅ حذف شد.")
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            show_admins_admin(call.message.chat.id)
        else:
            bot.answer_callback_query(call.id, f"❌ {msg}", show_alert=True)
        return

    if data == "settings_card_number":
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "⛔", show_alert=True)
            return
        user_states[uid] = {"flow": "settings_card", "key": "card_number"}
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "💳 شماره کارت جدید را ارسال کن:", reply_markup=cancel_kb())
        return

    if data == "settings_card_name":
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "⛔", show_alert=True)
            return
        user_states[uid] = {"flow": "settings_card", "key": "card_name"}
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, "👤 نام صاحب کارت جدید را ارسال کن:", reply_markup=cancel_kb())
        return

    if data.startswith("wstat_"):
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "⛔", show_alert=True)
            return
        parts = data.split("_")
        if len(parts) != 3:
            bot.answer_callback_query(call.id, "❌", show_alert=True)
            return
        action, req_id = parts[1], parts[2]
        try:
            req = withdrawals_col.find_one({"_id": ObjectId(req_id)})
        except Exception:
            req = None
        if not req:
            bot.answer_callback_query(call.id, "❌ پیدا نشد.", show_alert=True)
            return
        if req.get("status") != "pending":
            bot.answer_callback_query(call.id, "❌ قبلاً پردازش شده.", show_alert=True)
            return

        if action == "approve":
            withdrawals_col.update_one(
                {"_id": req["_id"]},
                {"$set": {"status": "approved", "processed_at": time.time(), "processed_by": str(uid)}}
            )
            edit_withdraw_channel(req, "approved")
            bot.answer_callback_query(call.id, "✅ تایید شد.")
            try:
                bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
            except Exception:
                pass
            try:
                bot.send_message(
                    int(req["user_id"]),
                    f"✅ <b>واریز تون تایید شد!</b>\n\n{DIV}\n"
                    f"💰 مقدار: <b>{req['amount']} TON</b>\n"
                    f"📍 ولت: <code>{esc(req['wallet'])}</code>\n\n"
                    f"🎉 تون به ولتت واریز شد.",
                    parse_mode="HTML"
                )
            except Exception:
                pass

        elif action == "reject":
            withdrawals_col.update_one(
                {"_id": req["_id"]},
                {"$set": {"status": "rejected", "processed_at": time.time(), "processed_by": str(uid)}}
            )
            pts = req.get("points_deducted", MIN_WITHDRAWAL_POINTS)
            add_points(req["user_id"], pts)
            edit_withdraw_channel(req, "rejected")
            bot.answer_callback_query(call.id, "❌ رد شد و امتیاز برگشت.")
            try:
                bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
            except Exception:
                pass
            try:
                bot.send_message(
                    int(req["user_id"]),
                    f"❌ <b>درخواست برداشت رد شد.</b>\n\n{DIV}\n"
                    f"🔄 <b>{pts} امتیاز</b> به حسابت برگشت.\n\n"
                    f"پیگیری: @{OWNER_USERNAME}",
                    parse_mode="HTML"
                )
            except Exception:
                pass
        return

    bot.answer_callback_query(call.id)


# -------------------- مدیا برای همگانی --------------------
@bot.message_handler(
    content_types=['photo', 'video', 'document', 'audio', 'voice', 'sticker', 'animation', 'video_note'],
    func=lambda m: user_states.get(m.from_user.id, {}).get("flow") == "broadcast" and is_owner(m.from_user.id)
)
def broadcast_media(message):
    do_broadcast(message)


# -------------------- اجرا --------------------
if __name__ == "__main__":
    try:
        get_bot_username()
        keep_alive()
        print("✅ TON Mining Empire Bot started")
        bot.infinity_polling(skip_pending=True)
    except KeyboardInterrupt:
        print("Bot stopped")
