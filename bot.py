import telebot
from telebot import types
from keep_alive import keep_alive
import os
import time
import re
import secrets
import threading
from html import escape
from pymongo import MongoClient
from bson.objectid import ObjectId

TOKEN = os.environ.get("TELEGRAM_TOKEN")
if not TOKEN:
    raise RuntimeError("TELEGRAM_TOKEN not set")

bot = telebot.TeleBot(TOKEN)

MONGO_URI = os.environ.get("MONGO_URI")
if not MONGO_URI:
    raise RuntimeError("MONGO_URI not set")

ADMIN_USER_ID = 8204160976
ADMIN_USERNAME = "Spider_ff1"

try:
    client = MongoClient(
        MONGO_URI,
        serverSelectionTimeoutMS=30000,
        connectTimeoutMS=30000,
        socketTimeoutMS=30000,
        tlsAllowInvalidCertificates=True
    )
    db = client['testhon_bot']
    giveaways_col = db['giveaways']
    participants_col = db['giveaway_participants']
    users_col = db['giveaway_users']
    settings_col = db['bot_settings']
    print("✅ MongoDB connected")
except Exception as e:
    raise RuntimeError(f"MongoDB error: {e}")

BOT_USERNAME = ""
user_states = {}
_mode_cache = {"value": None, "time": 0}
_MODE_CACHE_TTL = 5


def get_admin_only_mode():
    """خواندن حالت تست از دیتابیس با کش ۵ ثانیه‌ای."""
    now = time.time()
    if _mode_cache["value"] is not None and now - _mode_cache["time"] < _MODE_CACHE_TTL:
        return _mode_cache["value"]
    try:
        doc = settings_col.find_one({"_id": "admin_only_mode"})
        value = bool(doc.get("value", True)) if doc else True
    except Exception:
        value = True
    _mode_cache["value"] = value
    _mode_cache["time"] = now
    return value


def set_admin_only_mode(value):
    """ذخیره حالت تست در دیتابیس."""
    value = bool(value)
    settings_col.update_one(
        {"_id": "admin_only_mode"},
        {"$set": {"value": value, "updated_at": time.time(), "updated_by": str(ADMIN_USER_ID)}},
        upsert=True
    )
    _mode_cache["value"] = value
    _mode_cache["time"] = time.time()


def is_user_allowed(user_id):
    """چک دسترسی: اگه حالت تست فعاله، فقط ادمین."""
    if str(user_id) == str(ADMIN_USER_ID):
        return True
    return not get_admin_only_mode()


def notify_not_allowed(user_id):
    """پیام به کاربر بلاک شده."""
    try:
        bot.send_message(
            user_id,
            "🚧 <b>ربات موقتاً در حال تست است</b>\n\n"
            "لطفاً بعداً مراجعه کنید. 🙏",
            parse_mode="HTML"
        )
    except Exception:
        pass


def safe_text(v):
    return escape(str(v if v is not None else ""))


def get_bot_username():
    global BOT_USERNAME
    if BOT_USERNAME:
        return BOT_USERNAME
    for _ in range(3):
        try:
            BOT_USERNAME = bot.get_me().username
            return BOT_USERNAME
        except Exception as e:
            print(f"Error getting username: {e}")
            time.sleep(1)
    return ""


def check_membership(user_id, channels):
    if not channels:
        return True, []
    failed = []
    for ch in channels:
        try:
            ch_clean = ch if ch.startswith('@') else '@' + ch
            member = bot.get_chat_member(ch_clean, user_id)
            if member.status not in ('member', 'administrator', 'creator'):
                failed.append(ch_clean)
        except Exception as e:
            print(f"Membership error {ch}: {e}")
            failed.append(ch_clean)
    return len(failed) == 0, failed


def check_bot_is_admin(channel):
    try:
        ch_clean = channel if channel.startswith('@') else '@' + channel
        bot_me = bot.get_me()
        bot_member = bot.get_chat_member(ch_clean, bot_me.id)
        if bot_member.status in ('administrator', 'creator'):
            return True, None
        return False, "ربات در این کانال ادمین نیست"
    except Exception:
        return False, "دسترسی به کانال ممکن نیست"


def format_time_left(seconds):
    if seconds <= 0:
        return "پایان یافته"
    days = int(seconds // 86400)
    hours = int((seconds % 86400) // 3600)
    minutes = int((seconds % 3600) // 60)
    parts = []
    if days > 0:
        parts.append(f"{days} روز")
    if hours > 0:
        parts.append(f"{hours} ساعت")
    if minutes > 0 and days == 0:
        parts.append(f"{minutes} دقیقه")
    if not parts:
        parts.append(f"{int(seconds)} ثانیه")
    return " و ".join(parts)


def parse_duration(text):
    patterns = {'ثانیه': 1, 'دقیقه': 60, 'ساعت': 3600, 'روز': 86400, 'هفته': 604800}
    text = text.strip().lower()
    for word, mult in patterns.items():
        if word in text:
            m = re.search(r'(\d+)', text)
            if m:
                return int(m.group(1)) * mult
    m = re.search(r'^(\d+)$', text)
    if m:
        return int(m.group(1)) * 60
    return None


def get_prize_emoji(prize_type):
    return {"nft": "🖼", "ton": "💎", "usdt": "💵", "gift": "🎁", "custom": "🏆"}.get(prize_type, "🎁")


def get_prize_label(prize_type):
    return {"nft": "NFT", "ton": "تون (TON)", "usdt": "تتر (USDT)", "gift": "گیفت تلگرام", "custom": "جایزه دلخواه"}.get(prize_type, "جایزه")


def save_user(user):
    users_col.update_one(
        {"user_id": str(user.id)},
        {"$set": {
            "user_id": str(user.id),
            "first_name": user.first_name,
            "username": user.username,
            "last_seen": time.time()
        }},
        upsert=True
    )


def clear_state(user_id):
    user_states.pop(user_id, None)


def get_state(user_id):
    return user_states.get(user_id)


def build_giveaway_text(gw):
    now = time.time()
    ends_at = gw.get('ends_at', 0)
    time_left = max(0, ends_at - now)
    participants_count = participants_col.count_documents({"giveaway_id": str(gw['_id'])})
    total_tickets = gw.get('total_tickets', 0)
    emoji = get_prize_emoji(gw['prize_type'])
    text = f"{emoji} <b>قرعه‌کشی</b>\n\n"
    text += f"🎁 <b>جایزه:</b> {safe_text(gw.get('prize_text', ''))}\n\n"
    status = gw.get('status', 'active')
    if status == 'active':
        text += f"⏰ <b>زمان باقی‌مانده:</b> {format_time_left(time_left)}\n"
    elif status == 'ended':
        text += "🔚 <b>این قرعه‌کشی پایان یافته</b>\n"
    elif status == 'cancelled':
        text += "❌ <b>این قرعه‌کشی لغو شده</b>\n"
    text += f"👥 <b>شرکت‌کنندگان:</b> {participants_count} نفر\n"
    text += f"🎫 <b>مجموع تیکت‌ها:</b> {total_tickets}\n"
    if gw.get('num_winners', 1) > 1:
        text += f"🏆 <b>تعداد برنده:</b> {gw['num_winners']} نفر\n"
    if gw.get('required_channels') and status == 'active':
        text += "\n⚠️ <b>شرایط شرکت:</b>\n"
        for ch in gw['required_channels']:
            text += f"  • عضویت در {ch}\n"
    if status == 'active':
        text += "\n<i>برای شرکت روی دکمه زیر بزنید</i>"
    return text


def build_giveaway_buttons(gw):
    bot_username = get_bot_username()
    markup = types.InlineKeyboardMarkup(row_width=1)
    if gw.get('status') == 'active' and bot_username:
        markup.add(types.InlineKeyboardButton(
            f"🎯 شرکت در قرعه‌کشی (🎫 {gw.get('min_tickets', 1)} تیکت)",
            url=f"https://t.me/{bot_username}?start=join_{gw['_id']}"
        ))
        markup.add(types.InlineKeyboardButton(
            "🎁 دعوت دوستان (+1 تیکت)",
            url=f"https://t.me/{bot_username}?start=ref_{gw['_id']}"
        ))
    return markup


def post_giveaway_to_channel(gw):
    try:
        ch_clean = gw['channel'] if gw['channel'].startswith('@') else '@' + gw['channel']
        sent = bot.send_message(
            ch_clean,
            build_giveaway_text(gw),
            parse_mode="HTML",
            reply_markup=build_giveaway_buttons(gw),
            disable_web_page_preview=True
        )
        return True, sent.message_id, None
    except Exception as e:
        return False, None, str(e)


def update_giveaway_post(gw):
    try:
        if not gw.get('channel_message_id'):
            return False
        ch_clean = gw['channel'] if gw['channel'].startswith('@') else '@' + gw['channel']
        bot.edit_message_text(
            build_giveaway_text(gw),
            chat_id=ch_clean,
            message_id=gw['channel_message_id'],
            parse_mode="HTML",
            reply_markup=build_giveaway_buttons(gw),
            disable_web_page_preview=True
        )
        return True
    except Exception as e:
        print(f"Update post error: {e}")
        return False


def select_winners(giveaway_id, num_winners):
    participants = list(participants_col.find({"giveaway_id": str(giveaway_id)}))
    if not participants:
        return []
    num_winners = min(num_winners, len(participants))
    winners = []
    pool = list(participants)
    for _ in range(num_winners):
        if not pool:
            break
        total = sum(p.get('tickets', 1) for p in pool)
        if total <= 0:
            break
        roll = secrets.randbelow(total)
        running = 0
        selected = 0
        for i, p in enumerate(pool):
            running += p.get('tickets', 1)
            if roll < running:
                selected = i
                break
        winners.append(pool.pop(selected))
    return winners


def finalize_giveaway(gw):
    giveaway_id = str(gw['_id'])
    if gw.get('status') != 'active':
        return
    winners = select_winners(giveaway_id, gw.get('num_winners', 1))
    giveaways_col.update_one(
        {"_id": gw['_id']},
        {"$set": {
            "status": "ended",
            "ended_at": time.time(),
            "winners": [w['user_id'] for w in winners]
        }}
    )
    winners_text = ""
    if winners:
        winners_text = "\n\n🏆 <b>برندگان:</b>\n"
        for i, w in enumerate(winners, 1):
            name = w.get('first_name', 'کاربر')
            username = w.get('username')
            tickets = w.get('tickets', 1)
            if username:
                winners_text += f"{i}. <a href='tg://user?id={w['user_id']}'>{safe_text(name)}</a> (@{safe_text(username)}) - 🎫 {tickets}\n"
            else:
                winners_text += f"{i}. <a href='tg://user?id={w['user_id']}'>{safe_text(name)}</a> - 🎫 {tickets}\n"
    else:
        winners_text = "\n\n😔 <b>هیچ شرکت‌کننده‌ای نبود</b>"
    try:
        ch_clean = gw['channel'] if gw['channel'].startswith('@') else '@' + gw['channel']
        gw_updated = giveaways_col.find_one({"_id": gw['_id']})
        text = build_giveaway_text(gw_updated) + winners_text
        bot.edit_message_text(
            text,
            chat_id=ch_clean,
            message_id=gw.get('channel_message_id'),
            parse_mode="HTML",
            disable_web_page_preview=True
        )
    except Exception as e:
        print(f"Final edit error: {e}")
    for w in winners:
        try:
            notification = (
                f"🎉 <b>تبریک!</b>\n\n"
                f"شما در قرعه‌کشی <b>{safe_text(gw.get('prize_text', ''))}</b> برنده شدید!\n\n"
                f"📞 برای دریافت جایزه با ادمین کانال <b>{safe_text(gw['channel'])}</b> در ارتباط باشید.\n\n"
                f"🏆 <i>ربات قرعه‌کشی تستون</i>"
            )
            bot.send_message(int(w['user_id']), notification, parse_mode="HTML")
        except Exception as e:
            print(f"Winner notify error {w['user_id']}: {e}")


def giveaway_scheduler():
    while True:
        try:
            now = time.time()
            ended = list(giveaways_col.find({
                "status": "active",
                "ends_at": {"$lte": now}
            }))
            for gw in ended:
                try:
                    finalize_giveaway(gw)
                except Exception as e:
                    print(f"Finalize error {gw['_id']}: {e}")
        except Exception as e:
            print(f"Scheduler error: {e}")
        time.sleep(30)


def main_menu(user_id):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add("🎁 ساخت قرعه‌کشی", "📋 قرعه‌کشی‌های من")
    markup.add("📖 راهنما", "📞 پشتیبانی")
    if str(user_id) == str(ADMIN_USER_ID):
        markup.add("📊 آمار کلی", "⚙️ حالت ربات")
    return markup


def prize_type_menu():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("🖼 NFT", callback_data="pt_nft"),
        types.InlineKeyboardButton("💎 تون", callback_data="pt_ton"),
    )
    markup.add(
        types.InlineKeyboardButton("💵 تتر", callback_data="pt_usdt"),
        types.InlineKeyboardButton("🎁 گیفت تلگرام", callback_data="pt_gift"),
    )
    markup.add(types.InlineKeyboardButton("🏆 جایزه دلخواه", callback_data="pt_custom"))
    markup.add(types.InlineKeyboardButton("❌ لغو", callback_data="cancel_wizard"))
    return markup


def duration_menu():
    markup = types.InlineKeyboardMarkup(row_width=3)
    markup.add(
        types.InlineKeyboardButton("⚡ 1 دقیقه تست", callback_data="dur_60"),
        types.InlineKeyboardButton("1 ساعت", callback_data="dur_3600"),
        types.InlineKeyboardButton("6 ساعت", callback_data="dur_21600"),
    )
    markup.add(
        types.InlineKeyboardButton("12 ساعت", callback_data="dur_43200"),
        types.InlineKeyboardButton("24 ساعت", callback_data="dur_86400"),
        types.InlineKeyboardButton("3 روز", callback_data="dur_259200"),
    )
    markup.add(
        types.InlineKeyboardButton("7 روز", callback_data="dur_604800"),
        types.InlineKeyboardButton("✏️ دلخواه", callback_data="dur_custom"),
    )
    markup.add(types.InlineKeyboardButton("❌ لغو", callback_data="cancel_wizard"))
    return markup


def min_tickets_menu():
    markup = types.InlineKeyboardMarkup(row_width=4)
    markup.add(
        types.InlineKeyboardButton("1 🎫", callback_data="mt_1"),
        types.InlineKeyboardButton("2 🎫", callback_data="mt_2"),
        types.InlineKeyboardButton("5 🎫", callback_data="mt_5"),
        types.InlineKeyboardButton("10 🎫", callback_data="mt_10"),
    )
    markup.add(types.InlineKeyboardButton("❌ لغو", callback_data="cancel_wizard"))
    return markup


def winners_menu():
    markup = types.InlineKeyboardMarkup(row_width=4)
    markup.add(
        types.InlineKeyboardButton("1 نفر", callback_data="wn_1"),
        types.InlineKeyboardButton("2 نفر", callback_data="wn_2"),
        types.InlineKeyboardButton("3 نفر", callback_data="wn_3"),
        types.InlineKeyboardButton("5 نفر", callback_data="wn_5"),
    )
    markup.add(types.InlineKeyboardButton("❌ لغو", callback_data="cancel_wizard"))
    return markup


def confirm_menu():
    markup = types.InlineKeyboardMarkup(row_width=2)
    markup.add(
        types.InlineKeyboardButton("✅ تایید و ارسال", callback_data="confirm_wizard"),
        types.InlineKeyboardButton("❌ لغو", callback_data="cancel_wizard"),
    )
    return markup


def channel_check_menu(channels):
    markup = types.InlineKeyboardMarkup(row_width=1)
    for ch in channels:
        ch_clean = ch if ch.startswith('@') else '@' + ch
        markup.add(types.InlineKeyboardButton(
            f"📢 عضویت در {ch_clean}",
            url=f"https://t.me/{ch_clean.lstrip('@')}"
        ))
    markup.add(types.InlineKeyboardButton("✅ عضو شدم", callback_data="recheck_membership"))
    markup.add(types.InlineKeyboardButton("❌ لغو", callback_data="cancel_join"))
    return markup


def mode_menu():
    current = get_admin_only_mode()
    markup = types.InlineKeyboardMarkup(row_width=1)
    if current:
        markup.add(types.InlineKeyboardButton(
            "🔓 غیرفعال کردن حالت تست (باز کردن برای همه)",
            callback_data="mode_off"
        ))
    else:
        markup.add(types.InlineKeyboardButton(
            "🔒 فعال کردن حالت تست (فقط ادمین)",
            callback_data="mode_on"
        ))
    markup.add(types.InlineKeyboardButton("🔄 بروزرسانی", callback_data="mode_refresh"))
    return markup


def mode_status_text():
    current = get_admin_only_mode()
    if current:
        status = "🔒 <b>حالت تست: فعال</b>\n\n"
        status += "در این حالت فقط <b>شما (ادمین)</b> می‌توانید از ربات استفاده کنید.\n"
        status += "تمام کاربران دیگر بلاک هستند."
    else:
        status = "🔓 <b>حالت تست: غیرفعال</b>\n\n"
        status += "ربات برای <b>همه کاربران</b> باز است."
    return status


@bot.message_handler(commands=['mode'])
def cmd_mode(message):
    user_id = message.from_user.id
    save_user(message.from_user)
    if str(user_id) != str(ADMIN_USER_ID):
        notify_not_allowed(user_id)
        return
    args = (message.text or "").split()
    if len(args) >= 2:
        arg = args[1].lower()
        if arg in ('on', 'فعال', 'true', '1'):
            set_admin_only_mode(True)
            bot.send_message(
                user_id,
                "🔒 <b>حالت تست فعال شد!</b>\n\n"
                "از این لحظه فقط شما (ادمین) به ربات دسترسی دارید.\n"
                "بقیه کاربران بلاک شده‌اند.",
                parse_mode="HTML",
                reply_markup=main_menu(user_id)
            )
            return
        elif arg in ('off', 'غیرفعال', 'false', '0'):
            set_admin_only_mode(False)
            bot.send_message(
                user_id,
                "🔓 <b>حالت تست غیرفعال شد!</b>\n\n"
                "از این لحظه ربات برای <b>همه کاربران</b> باز است.",
                parse_mode="HTML",
                reply_markup=main_menu(user_id)
            )
            return
        else:
            bot.send_message(
                user_id,
                "❌ دستور نامعتبر.\n\n"
                "استفاده درست:\n"
                "<code>/mode on</code> — فعال کردن حالت تست\n"
                "<code>/mode off</code> — غیرفعال کردن حالت تست",
                parse_mode="HTML"
            )
            return
    bot.send_message(
        user_id,
        mode_status_text() + "\n\n💡 برای تغییر، از دکمه‌های زیر استفاده کنید یا از دستور:\n"
        "<code>/mode on</code>\n"
        "<code>/mode off</code>",
        parse_mode="HTML",
        reply_markup=mode_menu()
    )


@bot.message_handler(commands=['start'])
def start(message):
    user_id = message.from_user.id
    save_user(message.from_user)
    if not is_user_allowed(user_id):
        notify_not_allowed(user_id)
        return
    args = (message.text or "").split()
    if len(args) > 1:
        payload = args[1]
        if payload.startswith("join_"):
            handle_join_link(message, payload[5:])
            return
        if payload.startswith("ref_"):
            parts = payload[4:].split("_")
            if len(parts) == 2:
                handle_ref_link(message, parts[0], parts[1])
                return
    welcome = (
        f"سلام {safe_text(message.from_user.first_name)} عزیز! 👋\n\n"
        "به <b>ربات قرعه‌کشی تستون</b> خوش آمدید! 🎁\n\n"
        "🎯 اینجا می‌تونید قرعه‌کشی‌های NFT، تون، تتر و گیفت برگزار کنید.\n\n"
        "از منوی زیر شروع کنید:"
    )
    bot.send_message(user_id, welcome, parse_mode="HTML", reply_markup=main_menu(user_id))


def handle_join_link(message, giveaway_id):
    user_id = message.from_user.id
    try:
        gw = giveaways_col.find_one({"_id": ObjectId(giveaway_id)})
    except Exception:
        gw = None
    if not gw:
        bot.send_message(user_id, "❌ این قرعه‌کشی وجود ندارد.", reply_markup=main_menu(user_id))
        return
    if gw.get('status') != 'active' or gw.get('ends_at', 0) < time.time():
        bot.send_message(user_id, "❌ این قرعه‌کشی به پایان رسیده یا لغو شده.", reply_markup=main_menu(user_id))
        return
    ok, failed = check_membership(user_id, gw.get('required_channels', []))
    if not ok:
        user_states[user_id] = {"join_giveaway_id": giveaway_id}
        text = "⚠️ <b>برای شرکت، ابتدا در کانال‌های زیر عضو شوید:</b>\n\n"
        for ch in failed:
            text += f"  • {ch}\n"
        text += "\nپس از عضویت، روی دکمه «✅ عضو شدم» بزنید."
        bot.send_message(user_id, text, parse_mode="HTML", reply_markup=channel_check_menu(failed))
        return
    add_participant(user_id, message.from_user, gw)


def handle_ref_link(message, giveaway_id, referrer_id):
    user_id = message.from_user.id
    if str(user_id) == str(referrer_id):
        bot.send_message(user_id, "😊 نمی‌تونید خودتون رو معرفی کنید!", reply_markup=main_menu(user_id))
        return
    try:
        gw = giveaways_col.find_one({"_id": ObjectId(giveaway_id)})
    except Exception:
        gw = None
    if not gw:
        bot.send_message(user_id, "❌ این قرعه‌کشی وجود ندارد.", reply_markup=main_menu(user_id))
        return
    if gw.get('status') != 'active' or gw.get('ends_at', 0) < time.time():
        bot.send_message(user_id, "❌ این قرعه‌کشی به پایان رسیده.", reply_markup=main_menu(user_id))
        return
    existing = participants_col.find_one({"giveaway_id": giveaway_id, "user_id": str(user_id)})
    if existing:
        bot.send_message(user_id, "✅ شما قبلاً در این قرعه‌کشی شرکت کرده‌اید.", reply_markup=main_menu(user_id))
        return
    referrer = participants_col.find_one({"giveaway_id": giveaway_id, "user_id": str(referrer_id)})
    if not referrer:
        handle_join_link(message, giveaway_id)
        return
    ok, failed = check_membership(user_id, gw.get('required_channels', []))
    if not ok:
        user_states[user_id] = {"join_giveaway_id": giveaway_id, "referred_by": str(referrer_id)}
        text = "⚠️ <b>برای شرکت، ابتدا در کانال‌های زیر عضو شوید:</b>\n\n"
        for ch in failed:
            text += f"  • {ch}\n"
        text += "\nپس از عضویت، روی دکمه «✅ عضو شدم» بزنید."
        bot.send_message(user_id, text, parse_mode="HTML", reply_markup=channel_check_menu(failed))
        return
    process_referral(user_id, message.from_user, gw, str(referrer_id))


def add_participant(user_id, user, gw, referred_by=None):
    giveaway_id = str(gw['_id'])
    existing = participants_col.find_one({"giveaway_id": giveaway_id, "user_id": str(user_id)})
    if existing:
        tickets = existing.get('tickets', 1)
        total_tickets = gw.get('total_tickets', 0)
        participants_count = participants_col.count_documents({"giveaway_id": giveaway_id})
        chance = (tickets / total_tickets * 100) if total_tickets > 0 else 0
        text = (
            f"✅ <b>شما قبلاً در این قرعه‌کشی شرکت کرده‌اید!</b>\n\n"
            f"🎫 <b>تیکت‌های شما:</b> {tickets}\n"
            f"👥 <b>شرکت‌کنندگان:</b> {participants_count}\n"
            f"📊 <b>شانس برد:</b> {chance:.1f}%\n\n"
            f"💡 برای تیکت بیشتر، دوستان خود را دعوت کنید:"
        )
        bot_username = get_bot_username()
        ref_link = f"https://t.me/{bot_username}?start=ref_{giveaway_id}_{user_id}"
        markup = types.InlineKeyboardMarkup(row_width=1)
        markup.add(types.InlineKeyboardButton("🎁 دعوت دوستان (+1 تیکت)", url=ref_link))
        bot.send_message(user_id, text, parse_mode="HTML", reply_markup=markup)
        return False
    min_tickets = gw.get('min_tickets', 1)
    participants_col.insert_one({
        "giveaway_id": giveaway_id,
        "user_id": str(user_id),
        "first_name": user.first_name,
        "username": user.username,
        "tickets": min_tickets,
        "joined_at": time.time(),
        "referred_by": referred_by
    })
    giveaways_col.update_one({"_id": gw['_id']}, {"$inc": {"total_tickets": min_tickets}})
    gw_updated = giveaways_col.find_one({"_id": gw['_id']})
    update_giveaway_post(gw_updated)
    total_tickets = gw_updated.get('total_tickets', 0)
    participants_count = participants_col.count_documents({"giveaway_id": giveaway_id})
    chance = (min_tickets / total_tickets * 100) if total_tickets > 0 else 0
    text = (
        f"🎉 <b>با موفقیت در قرعه‌کشی شرکت کردید!</b>\n\n"
        f"🎫 <b>تیکت‌های شما:</b> {min_tickets}\n"
        f"👥 <b>شرکت‌کنندگان:</b> {participants_count}\n"
        f"📊 <b>شانس برد:</b> {chance:.1f}%\n\n"
        f"💡 برای تیکت بیشتر، دوستان خود را دعوت کنید:"
    )
    bot_username = get_bot_username()
    ref_link = f"https://t.me/{bot_username}?start=ref_{giveaway_id}_{user_id}"
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(types.InlineKeyboardButton("🎁 دعوت دوستان (+1 تیکت)", url=ref_link))
    bot.send_message(user_id, text, parse_mode="HTML", reply_markup=markup)
    return True


def process_referral(user_id, user, gw, referrer_id):
    giveaway_id = str(gw['_id'])
    referrer = participants_col.find_one({"giveaway_id": giveaway_id, "user_id": str(referrer_id)})
    if not referrer:
        add_participant(user_id, user, gw)
        return
    added = add_participant(user_id, user, gw, referred_by=str(referrer_id))
    if added:
        participants_col.update_one(
            {"giveaway_id": giveaway_id, "user_id": str(referrer_id)},
            {"$inc": {"tickets": 1}}
        )
        giveaways_col.update_one({"_id": gw['_id']}, {"$inc": {"total_tickets": 1}})
        try:
            bot.send_message(
                int(referrer_id),
                f"🎉 <b>یک نفر با لینک شما وارد قرعه‌کشی شد!</b>\n\n"
                f"👤 {safe_text(user.first_name)}\n"
                f"🎫 <b>+1 تیکت</b> به شما اضافه شد.",
                parse_mode="HTML"
            )
        except Exception as e:
            print(f"Notify referrer error: {e}")


@bot.callback_query_handler(func=lambda c: True)
def handle_callback(call):
    user_id = call.from_user.id
    data = call.data

    if data in ("mode_on", "mode_off", "mode_refresh"):
        if str(user_id) != str(ADMIN_USER_ID):
            try:
                bot.answer_callback_query(call.id, "⛔ فقط ادمین", show_alert=True)
            except Exception:
                pass
            return
        if data == "mode_on":
            set_admin_only_mode(True)
            bot.answer_callback_query(call.id, "🔒 حالت تست فعال شد")
        elif data == "mode_off":
            set_admin_only_mode(False)
            bot.answer_callback_query(call.id, "🔓 حالت تست غیرفعال شد")
        else:
            bot.answer_callback_query(call.id, "🔄 بروزرسانی شد")
        try:
            bot.edit_message_text(
                mode_status_text() + "\n\n💡 برای تغییر، از دکمه‌های زیر استفاده کنید یا از دستور:\n"
                "<code>/mode on</code>\n"
                "<code>/mode off</code>",
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                parse_mode="HTML",
                reply_markup=mode_menu()
            )
        except Exception:
            pass
        return

    if not is_user_allowed(user_id):
        try:
            bot.answer_callback_query(call.id, "🚧 ربات موقتاً در حال تست است", show_alert=True)
        except Exception:
            pass
        return

    if data == "cancel_wizard" or data == "cancel_join":
        clear_state(user_id)
        bot.answer_callback_query(call.id, "لغو شد")
        try:
            bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception:
            pass
        bot.send_message(user_id, "❌ عملیات لغو شد.", reply_markup=main_menu(user_id))
        return

    if data == "recheck_membership":
        state = get_state(user_id)
        if not state or not state.get('join_giveaway_id'):
            bot.answer_callback_query(call.id, "لطفاً از کانال روی دکمه شرکت بزنید", show_alert=True)
            return
        giveaway_id = state['join_giveaway_id']
        try:
            gw = giveaways_col.find_one({"_id": ObjectId(giveaway_id)})
        except Exception:
            gw = None
        if not gw:
            bot.answer_callback_query(call.id, "قرعه‌کشی یافت نشد", show_alert=True)
            clear_state(user_id)
            return
        if gw.get('status') != 'active' or gw.get('ends_at', 0) < time.time():
            bot.answer_callback_query(call.id, "این قرعه‌کشی به پایان رسیده", show_alert=True)
            clear_state(user_id)
            return
        ok, failed = check_membership(user_id, gw.get('required_channels', []))
        if not ok:
            bot.answer_callback_query(call.id, f"❌ هنوز عضو نشده‌اید در: {', '.join(failed)}", show_alert=True)
            return
        referred_by = state.get('referred_by')
        clear_state(user_id)
        try:
            bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception:
            pass
        if referred_by:
            process_referral(user_id, call.from_user, gw, referred_by)
        else:
            add_participant(user_id, call.from_user, gw)
        bot.answer_callback_query(call.id, "✅ تایید شد")
        return

    if data.startswith("pt_"):
        prize_type = data[3:]
        state = get_state(user_id)
        if not state or state.get('state') != 'create_prize_type':
            bot.answer_callback_query(call.id, "این مرحله منقضی شده")
            return
        state['prize_type'] = prize_type
        state['state'] = 'create_prize_text'
        bot.edit_message_text(
            f"✅ نوع جایزه: {get_prize_emoji(prize_type)} {get_prize_label(prize_type)}\n\n"
            f"📝 <b>جایزه و توضیحات را بنویسید:</b>\n"
            f"مثال: <code>1 عدد تون - قابل قبول در Fragment</code>",
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            parse_mode="HTML"
        )
        bot.answer_callback_query(call.id)
        return

    if data.startswith("dur_"):
        val = data[4:]
        state = get_state(user_id)
        if not state or state.get('state') != 'create_duration':
            bot.answer_callback_query(call.id, "این مرحله منقضی شده")
            return
        if val == "custom":
            state['state'] = 'create_duration_custom'
            bot.edit_message_text(
                "⏰ <b>مدت زمان دلخواه را بنویسید:</b>\n"
                "مثال: <code>2 روز</code> یا <code>5 ساعت</code>",
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                parse_mode="HTML"
            )
            bot.answer_callback_query(call.id)
            return
        state['duration_seconds'] = int(val)
        state['state'] = 'create_channels'
        bot.edit_message_text(
            f"⏰ مدت زمان: <b>{format_time_left(int(val))}</b>\n\n"
            "📢 <b>کانال‌های جوین اجباری (اختیاری):</b>\n"
            "با فاصله یا کاما جدا کنید.\n"
            "مثال: <code>@ch1 @ch2</code>\n\n"
            "یا /skip بزنید تا جوین اجباری نداشته باشید.",
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            parse_mode="HTML"
        )
        bot.answer_callback_query(call.id)
        return

    if data.startswith("mt_"):
        val = int(data[3:])
        state = get_state(user_id)
        if not state or state.get('state') != 'create_min_tickets':
            bot.answer_callback_query(call.id, "این مرحله منقضی شده")
            return
        state['min_tickets'] = val
        state['state'] = 'create_winners'
        bot.edit_message_text(
            f"🎫 حداقل تیکت: <b>{val}</b>\n\n"
            "🏆 <b>تعداد برنده‌ها:</b>",
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            parse_mode="HTML",
            reply_markup=winners_menu()
        )
        bot.answer_callback_query(call.id)
        return

    if data.startswith("wn_"):
        val = int(data[3:])
        state = get_state(user_id)
        if not state or state.get('state') != 'create_winners':
            bot.answer_callback_query(call.id, "این مرحله منقضی شده")
            return
        state['num_winners'] = val
        state['state'] = 'create_confirm'
        emoji = get_prize_emoji(state['prize_type'])
        label = get_prize_label(state['prize_type'])
        channels_str = "، ".join(state.get('required_channels', [])) or "ندارد"
        confirm_text = (
            f"📋 <b>تایید اطلاعات قرعه‌کشی</b>\n\n"
            f"📢 <b>کانال:</b> {safe_text(state['channel'])}\n"
            f"{emoji} <b>نوع جایزه:</b> {safe_text(label)}\n"
            f"📝 <b>جایزه:</b> {safe_text(state['prize_text'])}\n"
            f"⏰ <b>مدت زمان:</b> {format_time_left(state['duration_seconds'])}\n"
            f"📢 <b>جوین اجباری:</b> {safe_text(channels_str)}\n"
            f"🎫 <b>حداقل تیکت:</b> {state['min_tickets']}\n"
            f"🏆 <b>تعداد برنده:</b> {state['num_winners']}\n\n"
            f"تایید می‌کنید؟"
        )
        bot.edit_message_text(
            confirm_text,
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            parse_mode="HTML",
            reply_markup=confirm_menu()
        )
        bot.answer_callback_query(call.id)
        return

    if data == "confirm_wizard":
        state = get_state(user_id)
        if not state or state.get('state') != 'create_confirm':
            bot.answer_callback_query(call.id, "این مرحله منقضی شده")
            return
        bot.edit_message_text(
            "⏳ در حال ایجاد قرعه‌کشی...",
            chat_id=call.message.chat.id,
            message_id=call.message.message_id
        )
        gw_data = {
            "owner_id": str(user_id),
            "channel": state['channel'],
            "prize_type": state['prize_type'],
            "prize_text": state['prize_text'],
            "duration_seconds": state['duration_seconds'],
            "required_channels": state.get('required_channels', []),
            "min_tickets": state['min_tickets'],
            "num_winners": state['num_winners'],
            "status": "active",
            "created_at": time.time(),
            "ends_at": time.time() + state['duration_seconds'],
            "total_tickets": 0,
            "winners": []
        }
        result = giveaways_col.insert_one(gw_data)
        gw_id = result.inserted_id
        gw_data['_id'] = gw_id
        ok, message_id, error = post_giveaway_to_channel(gw_data)
        if not ok:
            bot.edit_message_text(
                f"❌ خطا در ارسال به کانال:\n<code>{safe_text(error)}</code>\n\n"
                "مطمئن شوید ربات در کانال ادمین است.",
                chat_id=call.message.chat.id,
                message_id=call.message.message_id,
                parse_mode="HTML"
            )
            giveaways_col.delete_one({"_id": gw_id})
            clear_state(user_id)
            return
        giveaways_col.update_one({"_id": gw_id}, {"$set": {"channel_message_id": message_id}})
        clear_state(user_id)
        success_text = (
            f"✅ <b>قرعه‌کشی با موفقیت ایجاد شد!</b>\n\n"
            f"📍 به کانال {safe_text(state['channel'])} ارسال شد.\n\n"
            f"⏰ پایان: {format_time_left(state['duration_seconds'])} دیگر\n\n"
            f"می‌توانید از بخش «قرعه‌کشی‌های من» مدیریت کنید."
        )
        bot.edit_message_text(
            success_text,
            chat_id=call.message.chat.id,
            message_id=call.message.message_id,
            parse_mode="HTML"
        )
        bot.send_message(user_id, "🎁 منوی اصلی:", reply_markup=main_menu(user_id))
        bot.answer_callback_query(call.id, "✅ ایجاد شد")
        return

    if data.startswith("del_gw_"):
        gw_id = data[7:]
        try:
            gw = giveaways_col.find_one({"_id": ObjectId(gw_id)})
        except Exception:
            gw = None
        if not gw:
            bot.answer_callback_query(call.id, "یافت نشد")
            return
        if gw.get('owner_id') != str(user_id) and str(user_id) != str(ADMIN_USER_ID):
            bot.answer_callback_query(call.id, "دسترسی ندارید", show_alert=True)
            return
        giveaways_col.update_one({"_id": gw['_id']}, {"$set": {"status": "cancelled"}})
        gw_updated = giveaways_col.find_one({"_id": gw['_id']})
        update_giveaway_post(gw_updated)
        bot.answer_callback_query(call.id, "لغو شد", show_alert=True)
        bot.edit_message_text(
            "❌ قرعه‌کشی لغو شد.",
            chat_id=call.message.chat.id,
            message_id=call.message.message_id
        )
        return

    if data.startswith("end_gw_"):
        gw_id = data[7:]
        try:
            gw = giveaways_col.find_one({"_id": ObjectId(gw_id)})
        except Exception:
            gw = None
        if not gw:
            bot.answer_callback_query(call.id, "یافت نشد")
            return
        if gw.get('owner_id') != str(user_id) and str(user_id) != str(ADMIN_USER_ID):
            bot.answer_callback_query(call.id, "دسترسی ندارید", show_alert=True)
            return
        giveaways_col.update_one({"_id": gw['_id']}, {"$set": {"ends_at": time.time()}})
        bot.answer_callback_query(call.id, "پایان زودهنگام اعمال شد", show_alert=True)
        bot.edit_message_text(
            "⏰ پایان زودهنگام اعمال شد. برنده به زودی انتخاب می‌شود...",
            chat_id=call.message.chat.id,
            message_id=call.message.message_id
        )
        return

    bot.answer_callback_query(call.id)


@bot.message_handler(func=lambda m: True)
def handle_message(message):
    user_id = message.from_user.id
    text = (message.text or "").strip()
    save_user(message.from_user)

    if not is_user_allowed(user_id):
        notify_not_allowed(user_id)
        return

    if text == "❌ لغو":
        clear_state(user_id)
        bot.send_message(user_id, "❌ عملیات لغو شد.", reply_markup=main_menu(user_id))
        return

    state = get_state(user_id)

    if not state:
        if text == "🎁 ساخت قرعه‌کشی":
            user_states[user_id] = {"state": "create_channel"}
            bot.send_message(
                user_id,
                "📢 <b>یوزرنیم کانال برگزاری را بنویسید:</b>\n\n"
                "مثال: <code>@my_channel</code>\n\n"
                "⚠️ ربات باید در این کانال <b>ادمین</b> باشد.",
                parse_mode="HTML",
                reply_markup=types.ReplyKeyboardMarkup(resize_keyboard=True).add("❌ لغو")
            )
            return
        if text == "📋 قرعه‌کشی‌های من":
            handle_my_giveaways(message)
            return
        if text == "📖 راهنما":
            handle_help(message)
            return
        if text == "📞 پشتیبانی":
            bot.send_message(
                user_id,
                f"📞 <b>پشتیبانی</b>\n\n👤 @{ADMIN_USERNAME}",
                parse_mode="HTML",
                reply_markup=main_menu(user_id)
            )
            return
        if text == "📊 آمار کلی" and str(user_id) == str(ADMIN_USER_ID):
            handle_global_stats(message)
            return
        if text == "⚙️ حالت ربات" and str(user_id) == str(ADMIN_USER_ID):
            bot.send_message(
                user_id,
                mode_status_text() + "\n\n💡 برای تغییر، از دکمه‌های زیر استفاده کنید یا از دستور:\n"
                "<code>/mode on</code>\n"
                "<code>/mode off</code>",
                parse_mode="HTML",
                reply_markup=mode_menu()
            )
            return
        bot.send_message(user_id, "از منوی زیر استفاده کنید:", reply_markup=main_menu(user_id))
        return

    state_name = state.get('state')

    if state_name == "create_channel":
        channel = text
        if not channel.startswith('@'):
            channel = '@' + channel
        ok, error = check_bot_is_admin(channel)
        if not ok:
            bot.send_message(
                user_id,
                f"❌ {error}\n\nلطفاً ربات را در کانال ادمین کنید و دوباره امتحان کنید.",
                reply_markup=types.ReplyKeyboardMarkup(resize_keyboard=True).add("❌ لغو")
            )
            return
        state['channel'] = channel
        state['state'] = 'create_prize_type'
        bot.send_message(
            user_id,
            f"✅ کانال <b>{safe_text(channel)}</b> تایید شد.\n\n"
            "🎁 <b>نوع جایزه:</b>",
            parse_mode="HTML",
            reply_markup=prize_type_menu()
        )
        return

    if state_name == "create_prize_text":
        if len(text) > 500:
            bot.send_message(user_id, "❌ متن خیلی طولانی (حداکثر ۵۰۰ کاراکتر).")
            return
        state['prize_text'] = text
        state['state'] = 'create_duration'
        bot.send_message(
            user_id,
            f"📝 جایزه ثبت شد.\n\n⏰ <b>مدت زمان قرعه‌کشی:</b>",
            parse_mode="HTML",
            reply_markup=duration_menu()
        )
        return

    if state_name == "create_duration_custom":
        seconds = parse_duration(text)
        if not seconds:
            bot.send_message(
                user_id,
                "❌ زمان نامعتبر.\nمثال: <code>30 دقیقه</code>، <code>2 ساعت</code>، <code>1 روز</code>",
                parse_mode="HTML"
            )
            return
        state['duration_seconds'] = seconds
        state['state'] = 'create_channels'
        bot.send_message(
            user_id,
            f"⏰ مدت: <b>{format_time_left(seconds)}</b>\n\n"
            "📢 <b>کانال‌های جوین اجباری (اختیاری):</b>\n"
            "با فاصله یا کاما جدا کنید. مثال: <code>@ch1 @ch2</code>\n\n"
            "یا /skip بزنید تا جوین اجباری نداشته باشید.",
            parse_mode="HTML",
            reply_markup=types.ReplyKeyboardMarkup(resize_keyboard=True).add("❌ لغو")
        )
        return

    if state_name == "create_channels":
        if text == "/skip" or text.lower() == "skip":
            state['required_channels'] = []
        else:
            channels = []
            for part in text.replace(',', ' ').split():
                part = part.strip()
                if not part:
                    continue
                if not part.startswith('@'):
                    part = '@' + part
                channels.append(part)
            state['required_channels'] = channels
        state['state'] = 'create_min_tickets'
        channels_str = "، ".join(state['required_channels']) or "ندارد"
        bot.send_message(
            user_id,
            f"📢 جوین اجباری: {safe_text(channels_str)}\n\n"
            "🎫 <b>حداقل تیکت برای شرکت:</b>",
            parse_mode="HTML",
            reply_markup=min_tickets_menu()
        )
        return

    clear_state(user_id)
    bot.send_message(user_id, "منوی اصلی:", reply_markup=main_menu(user_id))


def handle_my_giveaways(message):
    user_id = message.from_user.id
    giveaways = list(giveaways_col.find({"owner_id": str(user_id)}).sort("created_at", -1).limit(10))
    if not giveaways:
        bot.send_message(
            user_id,
            "📭 شما هنوز قرعه‌کشی نساخته‌اید.\n\nاز «🎁 ساخت قرعه‌کشی» شروع کنید.",
            reply_markup=main_menu(user_id)
        )
        return
    for gw in giveaways:
        participants_count = participants_col.count_documents({"giveaway_id": str(gw['_id'])})
        total_tickets = gw.get('total_tickets', 0)
        status_emoji = {"active": "🟢", "ended": "🔴", "cancelled": "❌"}.get(gw.get('status', 'active'), "❓")
        time_left = gw.get('ends_at', 0) - time.time()
        time_str = format_time_left(time_left) if time_left > 0 else "پایان یافته"
        emoji = get_prize_emoji(gw['prize_type'])
        text = (
            f"{status_emoji} <b>قرعه‌کشی: {emoji} {safe_text(gw.get('prize_text', '')[:60])}</b>\n\n"
            f"📢 کانال: {safe_text(gw['channel'])}\n"
            f"⏰ زمان: {time_str}\n"
            f"👥 شرکت‌کنندگان: {participants_count}\n"
            f"🎫 مجموع تیکت‌ها: {total_tickets}\n"
        )
        markup = types.InlineKeyboardMarkup(row_width=2)
        if gw.get('status') == 'active':
            markup.add(
                types.InlineKeyboardButton("⏰ پایان زودهنگام", callback_data=f"end_gw_{gw['_id']}"),
                types.InlineKeyboardButton("❌ لغو", callback_data=f"del_gw_{gw['_id']}")
            )
        bot.send_message(user_id, text, parse_mode="HTML", reply_markup=markup if markup.keyboard else None)
    bot.send_message(user_id, "📋 منوی اصلی:", reply_markup=main_menu(user_id))


def handle_help(message):
    text = (
        "📖 <b>راهنمای ربات قرعه‌کشی تستون</b>\n\n"
        "🔹 <b>ساخت قرعه‌کشی:</b>\n"
        "از «🎁 ساخت قرعه‌کشی» استفاده کنید.\n\n"
        "🔹 <b>شرکت در قرعه‌کشی:</b>\n"
        "از کانال روی دکمه «🎯 شرکت در قرعه‌کشی» بزنید.\n\n"
        "🔹 <b>تیکت بیشتر:</b>\n"
        "با دعوت دوستان، هر نفر <b>+1 تیکت</b>.\n\n"
        "🔹 <b>انتخاب برنده:</b>\n"
        "تصادفی و بر اساس تعداد تیکت‌ها.\n\n"
        "🔹 <b>اطلاع‌رسانی:</b>\n"
        "برنده در کانال و چت خصوصی اعلام می‌شود.\n\n"
        "⚠️ <b>نکته:</b> ربات فقط برنده را انتخاب می‌کند. تحویل جایزه با ادمین کانال است."
    )
    bot.send_message(message.from_user.id, text, parse_mode="HTML", reply_markup=main_menu(message.from_user.id))


def handle_global_stats(message):
    total_giveaways = giveaways_col.count_documents({})
    active_giveaways = giveaways_col.count_documents({"status": "active"})
    total_participants = participants_col.count_documents({})
    total_tickets = sum(gw.get('total_tickets', 0) for gw in giveaways_col.find({}))
    mode_now = "🔒 فعال (فقط ادمین)" if get_admin_only_mode() else "🔓 غیرفعال (همه کاربرا)"
    text = (
        f"📊 <b>آمار کلی</b>\n\n"
        f"🎁 کل قرعه‌کشی‌ها: <b>{total_giveaways}</b>\n"
        f"🟢 فعال: <b>{active_giveaways}</b>\n"
        f"👥 شرکت‌کنندگان: <b>{total_participants}</b>\n"
        f"🎫 مجموع تیکت‌ها: <b>{total_tickets}</b>\n\n"
        f"⚙️ <b>حالت ربات:</b> {mode_now}\n"
    )
    bot.send_message(message.from_user.id, text, parse_mode="HTML", reply_markup=main_menu(message.from_user.id))


if __name__ == '__main__':
    get_bot_username()
    threading.Thread(target=giveaway_scheduler, daemon=True).start()
    keep_alive()
    print("✅ Giveaway bot started")
    bot.infinity_polling(skip_pending=True)
