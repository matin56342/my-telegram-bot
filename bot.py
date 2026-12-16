import os
import re
import time
import secrets
import threading
from html import escape

import telebot
from telebot import types
from pymongo import MongoClient
from bson.objectid import ObjectId
from keep_alive import keep_alive

TOKEN = os.environ.get("TELEGRAM_TOKEN")
MONGO_URI = os.environ.get("MONGO_URI")
if not TOKEN:
    raise RuntimeError("TELEGRAM_TOKEN not set")
if not MONGO_URI:
    raise RuntimeError("MONGO_URI not set")

bot = telebot.TeleBot(TOKEN)
ADMIN_USER_ID = 8204160976
ADMIN_USERNAME = "SPIDER_FF1"
GLOBAL_REQUIRED_CHANNELS = ["@testhon_arz", "@Win_Ton_Ch"]

DEFAULT_ANNOUNCEMENT_TEXT = (
    "🎉 <b>قرعه‌کشی جدید!</b>\n\n"
    "فرصتت رو از دست نده، با شرکت در این قرعه‌کشی شانست رو برای برنده شدن امتحان کن! 🏆\n\n"
    "🎯 برای شرکت، روی دکمه «شرکت در قرعه‌کشی» زیر پیام بزن و اگر عضویت اجباری بود، در کانال‌ها عضو شو.\n"
    "🎟️ با دعوت دوستان یا خرید تیکت، شانست رو بیشتر کن!\n\n"
    "⏰ فرصت محدود، پس عجله کن! 🚀"
)

client = MongoClient(
    MONGO_URI,
    serverSelectionTimeoutMS=30000,
    connectTimeoutMS=30000,
    socketTimeoutMS=30000,
    tlsAllowInvalidCertificates=True
)
db = client["testhon_bot"]
giveaways_col = db["giveaways_v2"]
participants_col = db["giveaway_participants_v2"]
users_col = db["giveaway_users_v2"]
settings_col = db["bot_settings_v2"]

user_states = {}
BOT_USERNAME = ""


def ui_button(text, callback_data, color="primary"):
    try:
        return types.InlineKeyboardButton(text, callback_data=callback_data, style=color)
    except TypeError:
        return types.InlineKeyboardButton(text, callback_data=callback_data)


def url_button(text, url, color="primary"):
    try:
        return types.InlineKeyboardButton(text, url=url, style=color)
    except TypeError:
        return types.InlineKeyboardButton(text, url=url)


def ui_keyboard(rows, include_back=True):
    kb = types.InlineKeyboardMarkup(row_width=2)
    for row in rows:
        buttons = []
        for item in row:
            if isinstance(item, tuple):
                label, color = item
            else:
                label, color = item, "primary"
            callback = {"🔴 خاموش کردن ربات": "admin_bot_off", "🟢 روشن کردن ربات": "admin_bot_on"}.get(label, "ui|" + label)
            buttons.append(ui_button(label, callback, color))
        if buttons:
            kb.row(*buttons)
    if include_back:
        kb.row(ui_button("🔙 بازگشت به صفحه اصلی", "ui_back", "danger"))
    return kb


def esc(value):
    return escape(str(value if value is not None else ""))


def get_bot_username():
    global BOT_USERNAME
    if not BOT_USERNAME:
        BOT_USERNAME = bot.get_me().username or ""
    return BOT_USERNAME


def save_user(user):
    users_col.update_one(
        {"user_id": str(user.id)},
        {"$set": {
            "user_id": str(user.id),
            "first_name": user.first_name or "",
            "username": user.username,
            "last_seen": time.time()
        }},
        upsert=True
    )


def is_admin(user_id):
    return str(user_id) == str(ADMIN_USER_ID)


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


def main_menu(user_id):
    rows = [
        [("🎁 ساخت قرعه‌کشی", "success"), ("🗂 مدیریت قرعه‌کشی‌های من", "primary")],
        [("🏆 قرعه‌کشی‌های برگزارشده", "success"), ("👤 حساب کاربری", "primary")],
        [("📖 راهنما", "primary"), ("📞 پشتیبانی", "danger")],
        [("📣 اسپانسری و تبلیغات", "success")]
    ]
    if is_admin(user_id):
        rows.append([("📊 آمار کلی", "primary")])
        status_label = "🟢 روشن کردن ربات" if not is_bot_enabled() else "🔴 خاموش کردن ربات"
        status_color = "success" if not is_bot_enabled() else "danger"
        rows.append([(status_label, status_color)])
    return ui_keyboard(rows, include_back=False)


def clear_state(user_id):
    user_states.pop(user_id, None)


def state_of(user_id):
    return user_states.get(user_id)


def parse_duration(value):
    value = (value or "").strip().lower()
    match = re.fullmatch(r"(\d+)\s*(ثانیه|دقیقه|ساعت|روز|هفته)?", value)
    if not match:
        return None
    number = int(match.group(1))
    unit = match.group(2) or "دقیقه"
    multiplier = {
        "ثانیه": 1, "دقیقه": 60, "ساعت": 3600,
        "روز": 86400, "هفته": 604800
    }[unit]
    seconds = number * multiplier
    return seconds if seconds > 0 else None


def duration_text(seconds):
    seconds = max(0, int(seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days} روز")
    if hours:
        parts.append(f"{hours} ساعت")
    if minutes:
        parts.append(f"{minutes} دقیقه")
    if secs and not parts:
        parts.append(f"{secs} ثانیه")
    return " و ".join(parts) if parts else "کمتر از یک دقیقه"


def parse_limit(value, allow_infinite=True):
    value = (value or "").strip().lower()
    if allow_infinite and value in ("بی‌نهایت", "بینهایت", "نامحدود", "∞", "0"):
        return None
    if not value.isdigit():
        return False
    number = int(value)
    return number if number > 0 else False


def normalize_channel(channel):
    channel = (channel or "").strip()
    if not channel:
        return ""
    return channel if channel.startswith("@") else "@" + channel


def check_membership(user_id, channels):
    failed = []
    for channel in channels or []:
        try:
            member = bot.get_chat_member(channel, user_id)
            if member.status not in ("member", "administrator", "creator"):
                failed.append(channel)
        except Exception as exc:
            print("membership check:", channel, exc)
            failed.append(channel)
    return not failed, failed


def channel_join_keyboard(channels):
    kb = types.InlineKeyboardMarkup(row_width=1)
    for channel in channels:
        kb.add(types.InlineKeyboardButton(
            f"عضویت در {channel}",
            url=f"https://t.me/{channel.lstrip('@')}"
        ))
    kb.add(ui_button("✅ بررسی عضویت", "join_recheck", "success"))
    kb.add(ui_button("🔙 بازگشت به صفحه اصلی", "ui_back", "danger"))
    return kb


def get_giveaway(giveaway_id):
    try:
        return giveaways_col.find_one({"_id": ObjectId(str(giveaway_id))})
    except Exception:
        return None


def participant_count(giveaway_id):
    return participants_col.count_documents({"giveaway_id": str(giveaway_id)})


def challenge_label(gw):
    challenge = gw.get("challenge", "random")
    if challenge == "hybrid":
        ref_n = int(gw.get("referral_winners", 1))
        rnd_n = int(gw.get("random_winners", 1))
        return f"قرعه ترکیبی ({ref_n} رفرال + {rnd_n} رندوم)"
    if challenge == "referrals":
        return "بیشترین رفرال"
    return "قرعه‌کشی شانسی"


def build_giveaway_text(gw):
    gid = str(gw["_id"])
    count = participant_count(gid)
    min_people = gw.get("min_participants")
    max_people = gw.get("max_participants")
    minimum = str(min_people) if min_people is not None else "بدون حداقل"
    maximum = str(max_people) if max_people is not None else "نامحدود"
    remaining = max(0, gw.get("ends_at", time.time()) - time.time())
    status_labels = {
        "active": "🟢 در حال ثبت‌نام",
        "ended": "🏁 پایان یافته",
        "cancelled": "❌ لغو شده",
        "not_started": "⚠️ به حداقل نفرات نرسید"
    }
    prize = esc(gw.get("prize_text", ""))
    text = (
        f"🎁 <b>{esc(gw['title'])}</b>\n\n"
        f"🏆 <b>جایزه:</b> {prize}\n"
        f"🎯 <b>نوع چالش:</b> {challenge_label(gw)}\n"
        f"👥 <b>شرکت‌کنندگان:</b> {count}\n"
        f"📉 <b>حداقل نفرات:</b> {minimum}\n"
        f"📈 <b>حداکثر نفرات:</b> {maximum}\n"
        f"🏅 <b>تعداد برنده:</b> {gw['num_winners']}\n"
        f"⏳ <b>زمان باقی‌مانده:</b> {duration_text(remaining)}\n"
    )
    if gw.get("required_channels"):
        text += "\n🔒 <b>عضویت اجباری:</b>\n"
        text += "\n".join(f"• {esc(ch)}" for ch in gw["required_channels"]) + "\n"
    if gw.get("ticket_system_enabled") and gw.get("status") == "active" and gw.get("challenge") != "hybrid":
        text += "\n🎟️ <b>امکان خرید تیکت با استارز تلگرام</b>\n"
    if gw.get("status") == "active":
        text += "\nبرای شرکت از دکمه‌های زیر استفاده کنید."
    else:
        text += f"\n<b>وضعیت:</b> {status_labels.get(gw.get('status'), gw.get('status'))}"
        if gw.get("challenge") == "hybrid" and (gw.get("referral_winner_ids") or gw.get("random_winner_ids")):
            ref_ids = gw.get("referral_winner_ids") or []
            rnd_ids = gw.get("random_winner_ids") or []
            if ref_ids:
                text += "\n\n🏆 <b>برندگان بر اساس رفرال:</b>\n"
                for i, wid in enumerate(ref_ids, 1):
                    p = participants_col.find_one({"giveaway_id": gid, "user_id": str(wid)}) or {}
                    name = esc(p.get("first_name") or "کاربر")
                    refs = p.get("referrals", 0)
                    text += f"{i}. <a href='tg://user?id={wid}'>{name}</a> ({refs} رفرال)\n"
            if rnd_ids:
                text += "\n🎲 <b>برندگان شانسی:</b>\n"
                for i, wid in enumerate(rnd_ids, 1):
                    p = participants_col.find_one({"giveaway_id": gid, "user_id": str(wid)}) or {}
                    name = esc(p.get("first_name") or "کاربر")
                    text += f"{i}. <a href='tg://user?id={wid}'>{name}</a>\n"
        elif gw.get("winners"):
            text += "\n\n🏆 <b>برندگان:</b>\n"
            for index, winner_id in enumerate(gw["winners"], 1):
                p = participants_col.find_one({
                    "giveaway_id": gid, "user_id": str(winner_id)
                }) or {}
                name = esc(p.get("first_name") or "کاربر")
                text += f"{index}. <a href='tg://user?id={winner_id}'>{name}</a>\n"
    return text


def giveaway_keyboard(gw, user_id=None):
    kb = types.InlineKeyboardMarkup(row_width=1)
    gid = str(gw["_id"])
    count = participant_count(gid)
    kb.add(ui_button(f"👥 شرکت‌کنندگان: {count} نفر", f"count_{gid}", "primary"))
    if gw.get("status") == "active":
        username = get_bot_username()
        kb.add(url_button(
            "🎯 شرکت در قرعه‌کشی",
            f"https://t.me/{username}?start=join_{gid}", "success"
        ))
    return kb


def post_giveaway(gw):
    sent = bot.send_message(
        gw["channel"],
        build_giveaway_text(gw),
        parse_mode="HTML",
        reply_markup=giveaway_keyboard(gw),
        disable_web_page_preview=True
    )
    giveaways_col.update_one(
        {"_id": gw["_id"]},
        {"$set": {"channel_message_id": sent.message_id}}
    )
    return sent.message_id


def update_giveaway_post(gw):
    if not gw:
        return
    text = (gw.get("announcement_text", "").strip() + "\n\n" if gw.get("announcement_text") else "") + build_giveaway_text(gw)
    posts = gw.get("channel_message_ids") or ([{"chat_id": gw.get("channel"), "message_id": gw.get("channel_message_id")}] if gw.get("channel_message_id") else [])
    for post in posts:
        try:
            bot.edit_message_text(text, chat_id=post["chat_id"], message_id=post["message_id"], parse_mode="HTML", reply_markup=giveaway_keyboard(gw), disable_web_page_preview=True)
        except Exception as exc:
            print("edit giveaway post:", exc)


def add_participant(gw, user, referred_by=None):
    gid = str(gw["_id"])
    uid = str(user.id)
    existing = participants_col.find_one({"giveaway_id": gid, "user_id": uid})
    if existing:
        return False, "شما قبلاً در این قرعه‌کشی شرکت کرده‌اید."
    current = participant_count(gid)
    maximum = gw.get("max_participants")
    if maximum is not None and current >= maximum:
        return False, "ظرفیت این قرعه‌کشی تکمیل شده است."
    if gw.get("status") != "active" or gw.get("ends_at", 0) <= time.time():
        return False, "ثبت‌نام این قرعه‌کشی به پایان رسیده است."

    participants_col.insert_one({
        "giveaway_id": gid,
        "user_id": uid,
        "first_name": user.first_name or "کاربر",
        "username": user.username,
        "tickets": 1,
        "referrals": 0,
        "referral_tickets": 0,
        "referred_by": referred_by,
        "joined_at": time.time()
    })

    if referred_by and referred_by != uid:
        referrer = participants_col.find_one({"giveaway_id": gid, "user_id": str(referred_by)})
        if referrer:
            cap = gw.get("referral_cap")
            current_referral_tickets = int(referrer.get("referral_tickets", 0))
            if cap is None or current_referral_tickets < int(cap):
                participants_col.update_one(
                    {"giveaway_id": gid, "user_id": str(referred_by)},
                    {"$inc": {"referrals": 1, "referral_tickets": 1, "tickets": 1}}
                )
                try:
                    refreshed_referrer = participants_col.find_one(
                        {"giveaway_id": gid, "user_id": str(referred_by)}
                    ) or {}
                    bot.send_message(
                        int(referred_by),
                        f"🎉 یک نفر با لینک اختصاصی شما وارد قرعه‌کشی «{esc(gw.get('title', ''))}» شد.\n"
                        f"🎟️ یک تیکت به شما اضافه شد.\n"
                        f"📊 مجموع تیکت‌های شما در این قرعه‌کشی: {refreshed_referrer.get('tickets', 1)}",
                        parse_mode="HTML"
                    )
                except Exception as exc:
                    print("referral notification:", referred_by, exc)
        else:
            print(f"referral not credited: referrer {referred_by} is not a participant in giveaway {gid}")
    updated = get_giveaway(gid)
    update_giveaway_post(updated)
    return True, "ثبت‌نام شما با موفقیت انجام شد! 🎉"


def choose_winners(gw):
    gid = str(gw["_id"])
    people = list(participants_col.find({"giveaway_id": gid}))
    if not people:
        return []
    challenge = gw.get("challenge", "random")

    if challenge == "referrals":
        number = min(int(gw.get("num_winners", 1)), len(people))
        people.sort(key=lambda p: (p.get("referrals", 0), p.get("tickets", 1)), reverse=True)
        return people[:number]

    if challenge == "hybrid":
        ref_wanted = int(gw.get("referral_winners", 1))
        rnd_wanted = int(gw.get("random_winners", 1))
        ref_wanted = max(0, ref_wanted)
        rnd_wanted = max(0, rnd_wanted)

        ref_pool = sorted(
            people,
            key=lambda p: (p.get("referrals", 0), p.get("tickets", 1)),
            reverse=True
        )
        referral_winners = ref_pool[:min(ref_wanted, len(ref_pool))]
        referral_ids = {str(p["user_id"]) for p in referral_winners}

        remaining = [p for p in people if str(p["user_id"]) not in referral_ids]
        random_winners = []
        pool = remaining[:]
        for _ in range(min(rnd_wanted, len(pool))):
            if not pool:
                break
            total = sum(max(1, int(p.get("tickets", 1))) for p in pool)
            if total <= 0:
                break
            roll = secrets.randbelow(total)
            cursor = 0
            for idx, person in enumerate(pool):
                cursor += max(1, int(person.get("tickets", 1)))
                if roll < cursor:
                    random_winners.append(person)
                    pool.pop(idx)
                    break
        return referral_winners + random_winners

    number = min(int(gw.get("num_winners", 1)), len(people))
    winners = []
    pool = people[:]
    for _ in range(number):
        if not pool:
            break
        total = sum(max(1, int(p.get("tickets", 1))) for p in pool)
        if total <= 0:
            break
        roll = secrets.randbelow(total)
        cursor = 0
        for index, person in enumerate(pool):
            cursor += max(1, int(person.get("tickets", 1)))
            if roll < cursor:
                winners.append(person)
                pool.pop(index)
                break
    return winners


def finish_giveaway(gw, force=False):
    gid = str(gw["_id"])
    if gw.get("status") != "active":
        return
    count = participant_count(gid)
    minimum = gw.get("min_participants")
    if minimum is not None and count < minimum:
        giveaways_col.update_one(
            {"_id": gw["_id"]},
            {"$set": {"status": "not_started", "ended_at": time.time(), "winners": []}}
        )
        final_gw = get_giveaway(gid)
        update_giveaway_post(final_gw)
        participants = list(participants_col.find({"giveaway_id": gid}))
        for person in participants:
            try:
                bot.send_message(int(person["user_id"]),
                    f"قرعه‌کشی «{esc(gw['title'])}» به حداقل تعداد شرکت‌کننده نرسید و برگزار نشد.",
                    parse_mode="HTML")
            except Exception:
                pass
        return

    winners = choose_winners(gw)
    winner_ids = [p["user_id"] for p in winners]
    update_fields = {
        "status": "ended",
        "ended_at": time.time(),
        "winners": winner_ids
    }
    if gw.get("challenge") == "hybrid":
        ref_count = min(int(gw.get("referral_winners", 1)), len(winners))
        update_fields["referral_winner_ids"] = [p["user_id"] for p in winners[:ref_count]]
        update_fields["random_winner_ids"] = [p["user_id"] for p in winners[ref_count:]]
    giveaways_col.update_one({"_id": gw["_id"]}, {"$set": update_fields})

    organizer_username = (gw.get("owner_username") or "").lstrip("@")
    organizer_id = str(gw.get("owner_id", ""))
    if organizer_username:
        organizer_contact = f"<a href='https://t.me/{esc(organizer_username)}'>@{esc(organizer_username)}</a>"
    elif organizer_id:
        organizer_contact = f"<a href='tg://user?id={esc(organizer_id)}'>پیام خصوصی برگزارکننده</a>"
    else:
        organizer_contact = "اطلاعات تماس برگزارکننده ثبت نشده است."

    if gw.get("challenge") == "hybrid":
        ref_winners = winners[:int(gw.get("referral_winners", 1))]
        rnd_winners = winners[int(gw.get("referral_winners", 1)):]
        winner_lines = ""
        if ref_winners:
            winner_lines += "🏆 <b>برندگان بر اساس رفرال:</b>\n"
            winner_lines += "\n".join(
                f"{i}. <a href='tg://user?id={p['user_id']}'>{esc(p.get('first_name', 'کاربر'))}</a> ({p.get('referrals', 0)} رفرال)"
                for i, p in enumerate(ref_winners, 1)
            )
            winner_lines += "\n"
        if rnd_winners:
            winner_lines += "\n🎲 <b>برندگان شانسی:</b>\n"
            winner_lines += "\n".join(
                f"{i}. <a href='tg://user?id={p['user_id']}'>{esc(p.get('first_name', 'کاربر'))}</a>"
                for i, p in enumerate(rnd_winners, 1)
            )
        if not winner_lines:
            winner_lines = "برنده‌ای انتخاب نشد."
    else:
        winner_lines = "\n".join(
            f"{i}. <a href='tg://user?id={p['user_id']}'>{esc(p.get('first_name', 'کاربر'))}</a>"
            for i, p in enumerate(winners, 1)
        ) or "برنده‌ای انتخاب نشد."

    announcement = (
        f"🏁 <b>قرعه‌کشی «{esc(gw['title'])}» به پایان رسید.</b>\n\n"
        f"{winner_lines}\n\n"
        f"📩 <b>دریافت جایزه از برگزارکننده:</b> {organizer_contact}"
    )
    stats_kb = types.InlineKeyboardMarkup(row_width=1)
    stats_kb.add(ui_button("📊 آمار کاربران قرعه‌کشی", f"stats_{gid}_0", "primary"))
    for destination in (gw.get("channels") or [gw.get("channel")]):
        try:
            bot.send_message(
                destination, announcement, parse_mode="HTML",
                reply_markup=stats_kb, disable_web_page_preview=True
            )
        except Exception as exc:
            print("winner channel announcement:", destination, exc)

    participants = list(participants_col.find({"giveaway_id": gid}))
    winner_set = set(winner_ids)
    for person in participants:
        try:
            if person["user_id"] in winner_set:
                if gw.get("challenge") == "hybrid":
                    ref_winner_ids = {str(p["user_id"]) for p in winners[:int(gw.get("referral_winners", 1))]}
                    if person["user_id"] in ref_winner_ids:
                        win_type = "🏆 برنده بر اساس بیشترین رفرال"
                    else:
                        win_type = "🎲 برنده شانسی"
                    message = (
                        f"🎉 <b>تبریک! شما برنده شدید!</b>\n\n"
                        f"شما در قرعه‌کشی «{esc(gw['title'])}» برنده شدید. {win_type}\n\n"
                        f"<b>لیست برندگان:</b>\n{winner_lines}\n\n"
                        f"📩 برای دریافت جایزه به برگزارکننده پیام بدهید: {organizer_contact}"
                    )
                else:
                    message = (
                        f"🎉 <b>تبریک! شما برنده شدید!</b>\n\n"
                        f"شما در قرعه‌کشی «{esc(gw['title'])}» برنده شدید. 🏆\n\n"
                        f"<b>لیست برندگان:</b>\n{winner_lines}\n\n"
                        f"📩 برای دریافت جایزه به برگزارکننده پیام بدهید: {organizer_contact}"
                    )
            else:
                message = (
                    f"نتیجه قرعه‌کشی «{esc(gw['title'])}» اعلام شد.\n"
                    "این بار برنده نشدید؛ ممنون که شرکت کردید. 🌷\n\n"
                    f"<b>لیست برندگان:</b>\n{winner_lines}"
                )
            bot.send_message(int(person["user_id"]), message, parse_mode="HTML")
        except Exception as exc:
            print("participant result notification:", person.get("user_id"), exc)

    final_gw = get_giveaway(gid)
    update_giveaway_post(final_gw)


def giveaway_scheduler():
    while True:
        try:
            now = time.time()
            due = list(giveaways_col.find({"status": "active", "ends_at": {"$lte": now}}))
            for gw in due:
                finish_giveaway(gw)
        except Exception as exc:
            print("scheduler:", exc)
        time.sleep(15)


def ask_step(chat_id, text, markup=None):
    if markup is None:
        markup = ui_keyboard([], include_back=False)
    try:
        markup.row(ui_button("⬅️ مرحله قبل", "create_prev", "primary"),
                   ui_button("❌ لغو", "create_cancel", "danger"))
    except Exception:
        markup = ui_keyboard([[ ("⬅️ مرحله قبل", "primary"), ("❌ لغو", "danger") ]], include_back=False)
    bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=markup)


def _build_confirm_summary(state):
    ticket_line = ""
    if state.get("challenge") != "hybrid":
        ticket_line = f"سیستم خرید تیکت: {'فعال ✅' if state.get('ticket_enabled') else 'غیرفعال ❌'}\n"
    return (
        "📋 <b>بررسی اطلاعات قرعه‌کشی</b>\n\n"
        f"نام: {esc(state['title'])}\n"
        f"زمان: {duration_text(state['duration'])}\n"
        f"جایزه: {esc(state['prize_text'])}\n"
        f"حداقل نفرات: {state['min_participants'] if state['min_participants'] is not None else 'بی‌نهایت'}\n"
        f"حداکثر نفرات: {state['max_participants'] if state['max_participants'] is not None else 'بی‌نهایت'}\n"
        f"کانال‌های قفل: {', '.join(state['required_channels']) or 'ندارد'}\n"
        f"نوع چالش: {_challenge_state_label(state)}\n"
        f"تعداد کل برنده: {state['num_winners']}\n"
        f"سقف رفرال: {state['referral_cap'] if state['referral_cap'] is not None else 'بی‌نهایت'}\n"
        f"{ticket_line}"
        f"کانال‌های انتشار: {', '.join(state.get('publish_channels', [])) or 'ندارد'}\n\n"
        "برای ساخت، «✅ تایید» را بزنید."
    )


def _challenge_state_label(state):
    challenge = state.get("challenge", "random")
    if challenge == "hybrid":
        return f"قرعه ترکیبی ({state.get('referral_winners', 1)} رفرال + {state.get('random_winners', 1)} رندوم)"
    if challenge == "referrals":
        return "بیشترین رفرال"
    return "رندوم"


def go_to_previous_creation_step(user_id, call):
    state = state_of(user_id)
    if not state or state.get("flow") != "create":
        bot.answer_callback_query(call.id, "فرآیند ساخت فعالی وجود ندارد.", show_alert=True)
        return
    step = state.get("step", "title")
    previous = {
        "duration": "title", "duration_manual": "duration",
        "prize": "duration", "prize_text": "prize",
        "prize_custom": "prize", "min": "prize_text",
        "max": "min", "min_manual": "min", "max_manual": "max",
        "lock_count": "max", "lock_count_manual": "lock_count",
        "challenge": "channel", "winners": "challenge",
        "winners_manual": "winners", "ref_cap": "winners",
        "ref_cap_manual": "ref_cap", "publish_count": "ref_cap",
        "channel_name": "publish_count", "ticket_enabled": "channel_name",
        "announce_text": "ticket_enabled",
        "confirm": "announce_text",
        "hybrid_referral_winners": "challenge",
        "hybrid_referral_winners_manual": "hybrid_referral_winners",
        "hybrid_random_winners": "hybrid_referral_winners",
        "hybrid_random_winners_manual": "hybrid_random_winners"
    }
    if step == "channel":
        idx = int(state.get("channel_index", 0))
        if idx > 0:
            state["channel_index"] = idx - 1
            if state.get("required_channels"):
                state["required_channels"].pop()
            state["step"] = "channel"
            prompt = f"یوزرنیم کانال شماره {idx} از {state.get('lock_count', 0)} را دوباره وارد کنید؛ مثال: <code>@mychannel</code>."
            bot.answer_callback_query(call.id)
            ask_step(call.message.chat.id, prompt)
            return
        target = "lock_count"
    else:
        target = previous.get(step)
        if step == "announce_text" and state.get("challenge") == "hybrid":
            target = "channel_name"
    if not target:
        bot.answer_callback_query(call.id, "در اولین مرحله هستید.")
        return
    state["step"] = target
    bot.answer_callback_query(call.id)
    if target == "title":
        prompt = "🎁 <b>نام قرعه‌کشی را وارد کنید:</b>\n\nمثال: <code>قرعه‌کشی گیفت تلگرام</code>، <code>قرعه‌کشی تون</code> یا <code>قرعه‌کشی جایزه نقدی</code>"
        ask_step(call.message.chat.id, prompt)
    elif target == "channel_name":
        channels = state.get("publish_channels", [])
        if channels:
            channels.pop()
        state["channel_index"] = len(channels)
        ask_step(call.message.chat.id, f"📢 <b>آیدی مقصد شماره {len(channels) + 1} از {state.get('publish_count', 1)} را بفرستید.</b>\nربات باید در این کانال یا گروه ادمین باشد.")
    elif target == "prize_text":
        prize = state.get("prize_type")
        examples = {
            "TON": "💎 <b>مقدار جایزه تون (TON) را وارد کنید.</b>\nمثال: <code>1 تون</code> یا <code>0.1 تون</code>.",
            "NFT": "🖼 <b>نوع NFT جایزه، تعداد و توضیحات آن را وارد کنید.</b>",
            "Telegram Stars": "⭐ <b>مقدار جایزه استارز را وارد کنید.</b>\nمثال: <code>10 استارز</code> یا <code>20 استارز</code>."
        }
        ask_step(call.message.chat.id, examples.get(prize, "توضیحات جایزه را وارد کنید."))
    else:
        ask_create_step(user_id, state)


def start_creation(message):
    user_id = message.from_user.id
    user_states[user_id] = {"flow": "create", "step": "title"}
    ask_step(
        user_id,
        "🎁 <b>نام قرعه‌کشی را وارد کنید:</b>\n\n"
        "مثال: <code>قرعه‌کشی گیفت تلگرام</code>، "
        "<code>قرعه‌کشی تون</code> یا <code>قرعه‌کشی جایزه نقدی</code>",
        ui_keyboard([[ ("❌ لغو", "danger") ]], include_back=True)
    )


def duration_choices():
    return ui_keyboard([["30 دقیقه", "1 ساعت"], ["6 ساعت", "12 ساعت"],
                        ["24 ساعت", "3 روز"], ["7 روز", ("✏️ وارد کردن دستی", "primary")],
                        [("❌ لغو", "danger")]])


def prize_choices():
    return ui_keyboard([["💎 تون", "🖼 NFT"], ["⭐ استارز تلگرام", ("🎁 جایزه دلخواه", "primary")],
                        [("❌ لغو", "danger")]])


def challenge_choices():
    return ui_keyboard([[ ("🎲 انتخاب رندوم بر اساس شانس", "success") ],
                        [ ("👥 بیشترین تعداد رفرال", "primary") ],
                        [ ("🔀 قرعه ترکیبی (رفرال + رندوم)", "primary") ],
                        [ ("❌ لغو", "danger") ]])


def ticket_system_choices():
    return ui_keyboard([[("✅ بله", "success"), ("❌ خیر", "danger")]])


def numeric_choices(kind):
    if kind == "lock_count":
        vals = ["0", "1", "2", "3", "5", "10", "20"]
    elif kind == "winners":
        vals = ["1", "2", "3", "5", "10", "20", "50", "100"]
    else:
        vals = ["1", "5", "10", "20", "25", "50", "100", "بی‌نهایت"]
    rows = [vals[i:i+3] for i in range(0, len(vals), 3)]
    rows.append([("✏️ تایپ دستی", "primary"), ("❌ لغو", "danger")])
    return ui_keyboard(rows)


def hybrid_count_choices():
    return ui_keyboard([["1", "2", "3", "5", "10"],
                        [("✏️ تایپ دستی", "primary"), ("❌ لغو", "danger")]])


def ask_create_step(user_id, state):
    step = state["step"]
    prompts = {
        "duration": ("⏳ <b>مدت زمان قرعه‌کشی را انتخاب کنید.</b>\n"
                     "برای زمان دلخواه، گزینه تایپ دستی را بزنید و مقدار را همراه واحد وارد کنید؛ "
                     "مثلاً <code>1 دقیقه</code>، <code>1 ساعت</code> یا <code>1 روز</code>.\n"
                     "حتماً یکی از واژه‌های «دقیقه»، «ساعت» یا «روز» را بعد از عدد بنویسید.", duration_choices()),
        "min": ("👥 <b>حداقل تعداد شرکت‌کننده برای برگزار شدن قرعه‌کشی؟</b>", numeric_choices("limit")),
        "max": ("👥 <b>حداکثر تعداد شرکت‌کننده؟</b>", numeric_choices("limit")),
        "lock_count": ("🔒 <b>چند کانال جوین اجباری داشته باشد؟</b>\n⚠️ ربات باید در تمام کانال‌های جوین اجباری ادمین باشد.", numeric_choices("lock_count")),
        "challenge": (
            "🎯 <b>نوع چالش را انتخاب کنید:</b>\n\n"
            "🎲 <b>رندوم:</b> انتخاب برنده بر اساس شانس (تیکت‌ها).\n"
            "👥 <b>بیشترین رفرال:</b> برنده(ها) کسانی که بیشترین رفرال را دارند.\n"
            "🔀 <b>ترکیبی:</b> هم برنده بیشترین رفرال و هم برنده شانسی (هر دو با هم اعلام می‌شوند).",
            challenge_choices()
        ),
        "winners": ("🏆 <b>تعداد برنده‌ها چند نفر باشد؟</b>", numeric_choices("winners")),
        "hybrid_referral_winners": (
            "🔀 <b>قرعه ترکیبی (رفرال + رندوم)</b>\n\n"
            "در این نوع قرعه‌کشی دو دسته برنده جداگانه انتخاب می‌شوند:\n"
            "• 🏆 <b>برندگان بر اساس رفرال:</b> افرادی که بیشترین تعداد رفرال را دارند\n"
            "• 🎲 <b>برندگان شانسی:</b> انتخاب تصادفی از بین بقیه شرکت‌کننده‌ها (به‌جز برندگان رفرال)\n\n"
            "⚠️ برندگان شانسی از بین کسانی انتخاب می‌شوند که برنده رفرال نشده‌اند (بدون تکرار).\n\n"
            "🏆 <b>چند نفر به عنوان برنده بر اساس رفرال انتخاب شوند؟</b>",
            hybrid_count_choices()
        ),
        "hybrid_random_winners": (
            "🎲 <b>چند نفر به صورت شانسی برنده شوند؟</b>\n\n"
            "این افراد از بین بقیه شرکت‌کننده‌ها (به‌جز برندگان رفرال) به صورت رندوم انتخاب می‌شوند.",
            hybrid_count_choices()
        ),
        "ref_cap": ("👥 <b>حداکثر رفرالِ دارای تیکت برای هر نفر؟</b>\n"
                    "هر رفرال معتبر تا سقف تعیین‌شده، یک تیکت به معرف می‌دهد.", numeric_choices("limit")),
        "publish_count": ("📢 <b>قرعه‌کشی در چند کانال اعلام شود؟</b>\nربات باید در تمام کانال‌ها یا گروه‌های انتخابی ادمین باشد.", ui_keyboard([[str(i) for i in range(1, 6)], [str(i) for i in range(6, 11)]])),
        "ticket_enabled": (
            "🎟️ <b>سیستم خرید تیکت</b>\n\n"
            "آیا می‌خواهید شرکت‌کنندگان بتوانند با پرداخت <b>استارز تلگرام</b> تیکت بیشتری بخرند؟\n\n"
            "✅ <b>بله:</b> شرکت‌کنندگان می‌توانند تیکت بخرند و شانس بردشان را افزایش دهند.\n"
            "❌ <b>خیر:</b> تیکت‌ها فقط از طریق دعوت دوستان قابل کسب هستند.",
            ticket_system_choices()
        ),
        "announce_text": (
            "📝 <b>متن دلخواه اعلام قرعه‌کشی را بفرستید.</b>\n"
            "یا دکمه «متن پیشنهادی ربات» را بزنید تا متن معرفی خودکار استفاده شود.",
            ui_keyboard([[ ("متن پیشنهادی ربات", "primary") ]], include_back=False)
        ),
        "confirm": (
            "📋 <b>برای ساخت روی «✅ تایید» بزنید یا از گزینه لغو استفاده کنید.</b>",
            ui_keyboard([[ ("✅ تایید", "success") ]], include_back=False)
        )
    }
    prompt, markup = prompts[step]
    ask_step(user_id, prompt, markup or ui_keyboard([[ ("❌ لغو", "danger") ]]))


def handle_creation_message(message, state):
    uid = message.from_user.id
    text = (message.text or "").strip()
    step = state["step"]

    if step == "title":
        if not text or len(text) > 80:
            ask_step(uid, "نام قرعه‌کشی باید بین ۱ تا ۸۰ کاراکتر باشد.")
            return
        state["title"] = text
        state["step"] = "duration"
        ask_create_step(uid, state)
        return

    if step == "duration":
        if text == "✏️ وارد کردن دستی":
            ask_step(uid, "⏳ <b>مدت قرعه‌کشی را وارد کنید.</b>\n\n"
                     "مقدار را همراه واحد بنویسید؛ برای مثال: <code>1 دقیقه</code>، <code>1 ساعت</code> یا <code>1 روز</code>.\n"
                     "حتماً بعد از عدد، واژه دقیقه، ساعت یا روز را وارد کنید.")
            state["step"] = "duration_manual"
            return
        seconds = parse_duration(text)
        if not seconds or seconds < 60:
            ask_step(uid, "زمان واردشده معتبر نیست. نمونه‌ها: <code>30 دقیقه</code>، <code>1 ساعت</code> یا <code>1 روز</code>.")
            return
        state["duration"] = seconds
        state["step"] = "prize"
        ask_step(uid, "🎁 <b>نوع جایزه را انتخاب کنید:</b>", prize_choices())
        return

    if step == "duration_manual":
        seconds = parse_duration(text)
        if not seconds or seconds < 60:
            ask_step(uid, "زمان واردشده معتبر نیست. نمونه صحیح: <code>1 دقیقه</code>، <code>1 ساعت</code> یا <code>1 روز</code>.\n"
                     "واحد زمان را حتماً بعد از عدد بنویسید.")
            return
        state["duration"] = seconds
        state["step"] = "prize"
        ask_step(uid, "🎁 <b>نوع جایزه را انتخاب کنید:</b>", prize_choices())
        return

    if step == "prize":
        mapping = {
            "💎 تون": "TON",
            "🖼 NFT": "NFT",
            "⭐ استارز تلگرام": "Telegram Stars"
        }
        if text == "🎁 جایزه دلخواه":
            state["prize_type"] = "custom"
            state["step"] = "prize_custom"
            ask_step(uid, "🎁 <b>مقدار و نوع جایزه دلخواه را مشخص کنید.</b>\n\n"
                     "برای مثال: <code>1 عدد اکانت بازی</code> یا <code>100 هزار تومان پول</code>.")
            return
        if text not in mapping:
            ask_step(uid, "لطفاً یکی از انواع جایزه را از دکمه‌های زیر انتخاب کنید.", prize_choices())
            return
        state["prize_type"] = mapping[text]
        state["step"] = "prize_text"
        if text == "💎 تون":
            prompt = ("💎 <b>مقدار جایزه تون (TON) را وارد کنید.</b>\n\n"
                      "برای مثال: <code>1 تون</code> یا <code>0.1 تون</code>.")
        elif text == "🖼 NFT":
            prompt = ("🖼 <b>نوع NFT جایزه و تعداد آن را مشخص کنید و توضیح دهید.</b>\n\n"
                      "برای مثال: <code>2 عدد NFT از مجموعه ...</code>.")
        else:
            prompt = ("⭐ <b>مقدار جایزه استارز تلگرام را مشخص کنید.</b>\n\n"
                      "برای مثال: <code>10 استارز</code> یا <code>20 استارز</code>.")
        ask_step(uid, prompt)
        return

    if step == "prize_custom":
        if not text or len(text) > 250:
            ask_step(uid, "توضیح جایزه باید بین ۱ تا ۲۵۰ کاراکتر باشد؛ لطفاً دوباره وارد کنید.")
            return
        state["prize_text"] = text
        state["step"] = "min"
        ask_create_step(uid, state)
        return

    if step == "prize_text":
        if not text or len(text) > 250:
            ask_step(uid, "توضیح جایزه باید بین ۱ تا ۲۵۰ کاراکتر باشد.")
            return
        state["prize_text"] = text
        state["step"] = "min"
        ask_create_step(uid, state)
        return

    if step in ("min", "max", "ref_cap"):
        if text == "✏️ تایپ دستی":
            state["step"] = step + "_manual"
            ask_step(uid, "عدد موردنظر را تایپ کنید؛ برای بی‌نهایت بنویسید «بی‌نهایت».", ui_keyboard([[ ("❌ لغو", "danger") ]]))
            return
        value = parse_limit(text)
        if value is False:
            ask_step(uid, "عدد مثبت یا «بی‌نهایت» وارد کنید.")
            return
        if step == "min":
            state["min_participants"] = value
            state["step"] = "max"
        elif step == "max":
            state["max_participants"] = value
            minimum = state.get("min_participants")
            if value is not None and minimum is not None and value < minimum:
                ask_step(uid, "حداکثر نمی‌تواند از حداقل کمتر باشد. دوباره وارد کنید.")
                return
            state["step"] = "lock_count"
        else:
            state["referral_cap"] = value
            state["step"] = "publish_count"
            ask_create_step(uid, state)
            return
        ask_create_step(uid, state)
        return

    if step in ("min_manual", "max_manual", "ref_cap_manual"):
        original_step = step[:-7]
        value = parse_limit(text)
        if value is False:
            ask_step(uid, "عدد مثبت یا «بی‌نهایت» وارد کنید.")
            return
        state["step"] = original_step
        if original_step == "min":
            state["min_participants"] = value
            state["step"] = "max"
        elif original_step == "max":
            minimum = state.get("min_participants")
            if value is not None and minimum is not None and value < minimum:
                state["step"] = "max_manual"
                ask_step(uid, "حداکثر نمی‌تواند از حداقل کمتر باشد؛ دوباره وارد کنید.")
                return
            state["max_participants"] = value
            state["step"] = "lock_count"
        else:
            state["referral_cap"] = value
            state["step"] = "publish_count"
            ask_create_step(uid, state)
            return
        ask_create_step(uid, state)
        return

    if step == "lock_count":
        if text == "✏️ تایپ دستی":
            state["step"] = "lock_count_manual"
            ask_step(uid, "تعداد کانال را بین ۰ تا ۲۰ وارد کنید.", ui_keyboard([[ ("❌ لغو", "danger") ]]))
            return
        if not text.isdigit() or not 0 <= int(text) <= 20:
            ask_step(uid, "تعداد کانال باید عددی بین ۰ تا ۲۰ باشد.")
            return
        state["lock_count"] = int(text)
        state["required_channels"] = []
        if state["lock_count"] == 0:
            state["step"] = "challenge"
            ask_create_step(uid, state)
        else:
            state["step"] = "channel"
            state["channel_index"] = 0
            ask_step(uid, "یوزرنیم کانال شماره ۱ را وارد کنید؛ مثال: <code>@mychannel</code>.")
        return

    if step == "lock_count_manual":
        if not text.isdigit() or not 0 <= int(text) <= 20:
            ask_step(uid, "تعداد کانال باید بین ۰ تا ۲۰ باشد.")
            return
        state["lock_count"] = int(text)
        state["required_channels"] = []
        if state["lock_count"] == 0:
            state["step"] = "challenge"
            ask_create_step(uid, state)
        else:
            state["step"] = "channel"
            state["channel_index"] = 0
            ask_step(uid, "یوزرنیم کانال شماره ۱ را وارد کنید؛ مثال: <code>@mychannel</code>.")
        return

    if step == "channel":
        channel = normalize_channel(text)
        if not re.fullmatch(r"@[A-Za-z0-9_]{5,}", channel):
            ask_step(uid, "یوزرنیم کانال معتبر نیست؛ مانند <code>@mychannel</code> وارد کنید.")
            return
        if channel in state["required_channels"]:
            ask_step(uid, "این کانال قبلاً ثبت شده؛ یوزرنیم کانال دیگری را وارد کنید.")
            return
        state["required_channels"].append(channel)
        state["channel_index"] += 1
        if state["channel_index"] < state["lock_count"]:
            ask_step(uid, f"یوزرنیم کانال شماره {state['channel_index'] + 1} از {state['lock_count']} را وارد کنید.")
        else:
            state["step"] = "challenge"
            ask_create_step(uid, state)
        return

    if step == "challenge":
        if text == "🎲 انتخاب رندوم بر اساس شانس":
            state["challenge"] = "random"
            state["step"] = "winners"
        elif text == "👥 بیشترین تعداد رفرال":
            state["challenge"] = "referrals"
            state["step"] = "winners"
        elif text == "🔀 قرعه ترکیبی (رفرال + رندوم)":
            state["challenge"] = "hybrid"
            state["step"] = "hybrid_referral_winners"
        else:
            ask_step(uid, "یکی از سه نوع چالش را انتخاب کنید.", challenge_choices())
            return
        ask_create_step(uid, state)
        return

    if step == "hybrid_referral_winners":
        if text == "✏️ تایپ دستی":
            state["step"] = "hybrid_referral_winners_manual"
            ask_step(uid, "تعداد برندگان بر اساس رفرال را بین ۱ تا ۱۰۰ وارد کنید.", ui_keyboard([[ ("❌ لغو", "danger") ]]))
            return
        if not text.isdigit() or not 1 <= int(text) <= 100:
            ask_step(uid, "تعداد برندگان رفرال باید عددی بین ۱ تا ۱۰۰ باشد.")
            return
        state["referral_winners"] = int(text)
        state["step"] = "hybrid_random_winners"
        ask_create_step(uid, state)
        return

    if step == "hybrid_referral_winners_manual":
        if not text.isdigit() or not 1 <= int(text) <= 100:
            ask_step(uid, "تعداد برندگان رفرال باید بین ۱ تا ۱۰۰ باشد.")
            return
        state["referral_winners"] = int(text)
        state["step"] = "hybrid_random_winners"
        ask_create_step(uid, state)
        return

    if step == "hybrid_random_winners":
        if text == "✏️ تایپ دستی":
            state["step"] = "hybrid_random_winners_manual"
            ask_step(uid, "تعداد برندگان شانسی را بین ۱ تا ۱۰۰ وارد کنید.", ui_keyboard([[ ("❌ لغو", "danger") ]]))
            return
        if not text.isdigit() or not 1 <= int(text) <= 100:
            ask_step(uid, "تعداد برندگان شانسی باید عددی بین ۱ تا ۱۰۰ باشد.")
            return
        state["random_winners"] = int(text)
        state["num_winners"] = state["referral_winners"] + state["random_winners"]
        state["step"] = "ref_cap"
        ask_create_step(uid, state)
        return

    if step == "hybrid_random_winners_manual":
        if not text.isdigit() or not 1 <= int(text) <= 100:
            ask_step(uid, "تعداد برندگان شانسی باید بین ۱ تا ۱۰۰ باشد.")
            return
        state["random_winners"] = int(text)
        state["num_winners"] = state["referral_winners"] + state["random_winners"]
        state["step"] = "ref_cap"
        ask_create_step(uid, state)
        return

    if step == "winners":
        if text == "✏️ تایپ دستی":
            state["step"] = "winners_manual"
            ask_step(uid, "تعداد برنده‌ها را بین ۱ تا ۱۰۰ وارد کنید.", ui_keyboard([[ ("❌ لغو", "danger") ]]))
            return
        if not text.isdigit() or not 1 <= int(text) <= 100:
            ask_step(uid, "تعداد برنده باید عددی بین ۱ تا ۱۰۰ باشد.")
            return
        state["num_winners"] = int(text)
        state["step"] = "ref_cap"
        ask_create_step(uid, state)
        return

    if step == "winners_manual":
        if not text.isdigit() or not 1 <= int(text) <= 100:
            ask_step(uid, "تعداد برنده باید بین ۱ تا ۱۰۰ باشد.")
            return
        state["num_winners"] = int(text)
        state["step"] = "ref_cap"
        ask_create_step(uid, state)
        return

    if step == "publish_count":
        if not text.isdigit() or not 1 <= int(text) <= 10:
            ask_step(uid, "تعداد کانال را از دکمه‌های ۱ تا ۱۰ انتخاب کنید.", ask_create_step_markup(state))
            return
        state["publish_count"] = int(text)
        state["publish_channels"] = []
        state["channel_index"] = 0
        state["step"] = "channel_name"
        ask_step(uid, "📢 <b>آیدی کانال یا گروه شماره ۱ را بفرستید.</b>\nمثال: <code>@mychannel</code> یا شناسه عددی.\n\n⚠️ ربات باید در کانال یا گروه موردنظر ادمین باشد.")
        return

    if step == "channel_name":
        channel = normalize_channel(text)
        if not (re.fullmatch(r"@[A-Za-z0-9_]{5,}", channel) or re.fullmatch(r"-100\d+", channel)):
            ask_step(uid, "آیدی معتبر بفرستید؛ مانند <code>@mychannel</code> یا شناسه عددی گروه/کانال.")
            return
        if channel in state["publish_channels"]:
            ask_step(uid, "این مقصد قبلاً ثبت شده؛ آیدی دیگری بفرستید.")
            return
        state["publish_channels"].append(channel)
        state["channel_index"] += 1
        if state["channel_index"] < state["publish_count"]:
            ask_step(uid, f"📢 <b>آیدی مقصد شماره {state['channel_index'] + 1} از {state['publish_count']} را بفرستید.</b>\nربات باید در آن ادمین باشد.")
        else:
            if state.get("challenge") == "hybrid":
                state["ticket_enabled"] = False
                state["step"] = "announce_text"
            else:
                state["step"] = "ticket_enabled"
            ask_create_step(uid, state)
        return

    if step == "ticket_enabled":
        if text == "✅ بله":
            state["ticket_enabled"] = True
        elif text == "❌ خیر":
            state["ticket_enabled"] = False
        else:
            ask_step(uid, "لطفاً یکی از گزینه‌های بله یا خیر را انتخاب کنید.", ticket_system_choices())
            return
        state["step"] = "announce_text"
        ask_create_step(uid, state)
        return

    if step == "announce_text":
        if text == "متن پیشنهادی ربات":
            state["announcement_text"] = DEFAULT_ANNOUNCEMENT_TEXT
        elif not text or len(text) > 1500:
            ask_step(uid, "متن باید بین ۱ تا ۱۵۰۰ کاراکتر باشد؛ یا متن پیشنهادی ربات را انتخاب کنید.", ui_keyboard([[ ("متن پیشنهادی ربات", "primary") ]], include_back=False))
            return
        else:
            state["announcement_text"] = esc(text)
        state["channel"] = state["publish_channels"][0] if state.get("publish_channels") else ""
        state["step"] = "confirm"
        ask_step(uid, _build_confirm_summary(state), ui_keyboard([[ ("✅ تایید", "success") ]], include_back=False))
        return

    if step == "confirm":
        if text == "✅ تایید":
            create_giveaway(message, state)
        else:
            ask_step(uid, "برای ساخت روی «✅ تایید» بزنید یا از گزینه لغو استفاده کنید.", ui_keyboard([[ ("✅ تایید", "success") ]], include_back=False))
        return

    if step == "ref_cap":
        return


def ask_create_step_markup(state):
    return ui_keyboard([[str(i) for i in range(1, 6)], [str(i) for i in range(6, 11)]])


def create_giveaway(message, state):
    uid = message.from_user.id
    channels = state.get("publish_channels") or [state.get("channel")]
    channel = channels[0]
    for required_channel in list(dict.fromkeys(GLOBAL_REQUIRED_CHANNELS + (state.get("required_channels", []) or []))):
        try:
            required_member = bot.get_chat_member(required_channel, bot.get_me().id)
            if required_member.status not in ("administrator", "creator"):
                ask_step(uid, f"ربات باید در کانال جوین اجباری {esc(required_channel)} ادمین باشد.")
                return
        except Exception:
            ask_step(uid, f"دسترسی ربات به کانال جوین اجباری {esc(required_channel)} ممکن نیست؛ آیدی و ادمین بودن ربات را بررسی کنید.")
            return
    for destination in channels:
        try:
            bot_member = bot.get_chat_member(destination, bot.get_me().id)
            if bot_member.status not in ("administrator", "creator"):
                ask_step(uid, f"ربات باید در مقصد {esc(destination)} ادمین باشد.")
                return
        except Exception:
            ask_step(uid, f"دسترسی به {esc(destination)} ممکن نیست؛ آیدی و ادمین بودن ربات را بررسی کنید.")
            return

    now = time.time()
    data = {
        "owner_id": str(uid),
        "owner_username": getattr(message.from_user, "username", None),
        "owner_first_name": getattr(message.from_user, "first_name", "") or "",
        "title": state["title"],
        "channel": channel,
        "channels": channels,
        "channel_message_ids": [],
        "announcement_text": state.get("announcement_text", ""),
        "duration": state["duration"],
        "created_at": now,
        "ends_at": now + state["duration"],
        "prize_type": state["prize_type"],
        "prize_text": state["prize_text"],
        "min_participants": state["min_participants"],
        "max_participants": state["max_participants"],
        "required_channels": state["required_channels"],
        "challenge": state["challenge"],
        "num_winners": state["num_winners"],
        "referral_cap": state["referral_cap"],
        "ticket_system_enabled": bool(state.get("ticket_enabled", False)) and state.get("challenge") != "hybrid",
        "status": "active",
        "winners": [],
        "broadcast_count": 0
    }
    if state.get("challenge") == "hybrid":
        data["referral_winners"] = int(state.get("referral_winners", 1))
        data["random_winners"] = int(state.get("random_winners", 1))
    result = giveaways_col.insert_one(data)
    data["_id"] = result.inserted_id
    posted = []
    try:
        for destination in channels:
            sent = bot.send_message(destination, (data.get("announcement_text", "").strip() + "\n\n" if data.get("announcement_text") else "") + build_giveaway_text(data), parse_mode="HTML", reply_markup=giveaway_keyboard(data), disable_web_page_preview=True)
            posted.append({"chat_id": destination, "message_id": sent.message_id})
        giveaways_col.update_one({"_id": result.inserted_id}, {"$set": {"channel_message_ids": posted}})
        data["channel_message_ids"] = posted
    except Exception as exc:
        for post in posted:
            try:
                bot.delete_message(post["chat_id"], post["message_id"])
            except Exception:
                pass
        giveaways_col.delete_one({"_id": result.inserted_id})
        ask_step(uid, f"❌ ارسال قرعه‌کشی به یکی از مقصدها انجام نشد:\n<code>{esc(exc)}</code>")
        return
    clear_state(uid)
    ask_step(uid, "✅ قرعه‌کشی ساخته و در کانال منتشر شد.", main_menu(uid))


def list_my_giveaways(message):
    uid = str(message.from_user.id)
    items = list(giveaways_col.find({"owner_id": uid}).sort("created_at", -1).limit(30))
    if not items:
        bot.send_message(message.chat.id, "هنوز قرعه‌کشی‌ای نساخته‌اید.", reply_markup=main_menu(uid))
        return
    for gw in items:
        kb = types.InlineKeyboardMarkup(row_width=2)
        if gw.get("status") == "active":
            kb.add(
                ui_button("📨 پیام به شرکت‌کنندگان", f"manage_msg_{gw['_id']}", "primary"),
                ui_button("❌ لغو قرعه‌کشی", f"manage_cancel_{gw['_id']}", "danger")
            )
            kb.add(ui_button("⏱ تغییر زمان باقی‌مانده", f"manage_time_{gw['_id']}", "primary"))
        kb.add(ui_button("🔙 بازگشت به صفحه اصلی", "ui_back", "danger"))
        bot.send_message(message.chat.id, build_giveaway_text(gw),
                         parse_mode="HTML", reply_markup=kb if kb.keyboard else None)


def broadcast_to_participants(gw, text):
    gid = str(gw["_id"])
    participants = participants_col.find({"giveaway_id": gid})
    sent = 0
    for person in participants:
        try:
            bot.send_message(int(person["user_id"]), text)
            sent += 1
        except Exception as exc:
            print("broadcast error:", person.get("user_id"), exc)
    return sent


def list_public_giveaways(message):
    items = list(giveaways_col.find({"status": "active"}).sort("created_at", -1).limit(20))
    if not items:
        bot.send_message(message.chat.id, "در حال حاضر قرعه‌کشی فعالی وجود ندارد.",
                         reply_markup=main_menu(message.from_user.id))
        return
    for gw in items:
        bot.send_message(
            message.chat.id,
            build_giveaway_text(gw),
            parse_mode="HTML",
            reply_markup=giveaway_keyboard(gw),
            disable_web_page_preview=True
        )


def show_account(message):
    uid = str(message.from_user.id)
    user = users_col.find_one({"user_id": uid}) or {}
    joined = list(participants_col.find({"user_id": uid}).sort("joined_at", -1).limit(20))
    active = []
    for item in joined:
        gw = get_giveaway(item["giveaway_id"])
        if gw and gw.get("status") == "active":
            active.append(gw)
    username = f"@{esc(user['username'])}" if user.get("username") else "ندارد"
    text = (
        "👤 <b>حساب کاربری</b>\n\n"
        f"🆔 شناسه: <code>{uid}</code>\n"
        f"👤 نام: {esc(user.get('first_name', message.from_user.first_name))}\n"
        f"🔗 یوزرنیم: {username}\n"
        f"🎁 تعداد کل شرکت‌ها: {len(joined)}\n"
        f"🟢 قرعه‌کشی‌های فعال: {len(active)}\n"
    )
    bot.send_message(message.chat.id, text, parse_mode="HTML", reply_markup=main_menu(message.from_user.id))
    for gw in active:
        bot.send_message(message.chat.id, build_giveaway_text(gw), parse_mode="HTML",
                         reply_markup=ui_keyboard([], include_back=True))


def build_join_keyboard(gw, giveaway_id, uid):
    keyboard = None
    if gw.get("ticket_system_enabled") and gw.get("challenge") != "hybrid":
        keyboard = types.InlineKeyboardMarkup(row_width=1)
        keyboard.add(ui_button("🎟️ خرید تیکت", f"buyticket_{giveaway_id}", "success"))
    return keyboard


def join_giveaway(message, giveaway_id, referrer_id=None):
    uid = str(message.from_user.id)
    gw = get_giveaway(giveaway_id)
    if not gw:
        bot.send_message(message.chat.id, "این قرعه‌کشی پیدا نشد.")
        return
    if gw.get("status") != "active":
        bot.send_message(message.chat.id, "ثبت‌نام این قرعه‌کشی بسته شده است.")
        return
    if referrer_id == uid:
        referrer_id = None
    required = list(dict.fromkeys(GLOBAL_REQUIRED_CHANNELS + (gw.get("required_channels", []) or [])))
    ok, failed = check_membership(message.from_user.id, required)
    if not ok:
        user_states[message.from_user.id] = {
            "flow": "join", "giveaway_id": giveaway_id, "referrer_id": referrer_id
        }
        bot.send_message(
            message.chat.id,
            "برای شرکت ابتدا در کانال‌های زیر عضو شوید:\n" + "\n".join(f"• {x}" for x in failed),
            reply_markup=channel_join_keyboard(failed)
        )
        return
    success, result_text = add_participant(gw, message.from_user, referrer_id)
    if success:
        personal_link = f"https://t.me/{get_bot_username()}?start=ref_{giveaway_id}_{uid}"
        result_text += f"\n\n👥 <b>لینک اختصاصی رفرال شما:</b>\n<code>{esc(personal_link)}</code>"
    keyboard = build_join_keyboard(gw, giveaway_id, uid)
    bot.send_message(message.chat.id, result_text, parse_mode="HTML", reply_markup=keyboard)


def process_start_payload(message, payload):
    if payload.startswith("join_"):
        join_giveaway(message, payload[5:])
        return True
    if payload.startswith("refpanel_"):
        gid = payload[len("refpanel_"):]
        gw = get_giveaway(gid)
        if not gw:
            bot.send_message(message.chat.id, "این قرعه‌کشی پیدا نشد.")
            return True
        personal_link = f"https://t.me/{get_bot_username()}?start=ref_{gid}_{message.from_user.id}"
        bot.send_message(
            message.chat.id,
            f"👥 <b>لینک اختصاصی دعوت دوستان برای «{esc(gw['title'])}»:</b>\n\n"
            f"<code>{esc(personal_link)}</code>\n\n"
            "هر دعوت معتبر، یک تیکت به شما اضافه می‌کند.",
            parse_mode="HTML",
            reply_markup=types.InlineKeyboardMarkup().add(
                types.InlineKeyboardButton("🎁 شرکت در قرعه‌کشی", url=f"https://t.me/{get_bot_username()}?start=join_{gid}")
            )
        )
        return True
    if payload.startswith("ref_"):
        values = payload[4:].split("_", 1)
        if len(values) == 2 and values[0] and values[1].isdigit():
            join_giveaway(message, values[0], values[1])
            return True
    return False


@bot.message_handler(commands=["start"])
def start_handler(message):
    save_user(message.from_user)
    if not is_bot_enabled() and not is_admin(message.from_user.id):
        bot.send_message(message.chat.id, maintenance_message(), parse_mode="HTML")
        return
    parts = (message.text or "").split(maxsplit=1)
    if not is_admin(message.from_user.id):
        joined, missing = check_membership(message.from_user.id, GLOBAL_REQUIRED_CHANNELS)
        if not joined:
            user_states[message.from_user.id] = {
                "flow": "global_join",
                "pending_payload": parts[1] if len(parts) > 1 else None
            }
            bot.send_message(
                message.chat.id,
                "🔒 <b>برای استفاده از ربات، ابتدا در کانال رسمی تستون عضو شوید.</b>\n\n"
                "پس از عضویت، دکمه «بررسی عضویت» را بزنید.",
                parse_mode="HTML",
                reply_markup=channel_join_keyboard(missing)
            )
            return
    if len(parts) > 1 and process_start_payload(message, parts[1]):
        return
    welcome_text = (
        "╭━━━ 🎉 <b>به تستون خوش اومدی</b> ━━━╮\n\n"
        f"سلام <b>{esc(message.from_user.first_name)}</b> عزیز! 🌟\n"
        "به <b>ربات قرعه‌کشی تستون</b> خوش اومدی.\n\n"
        "🎁 قرعه‌کشی بساز، در مسابقه‌ها شرکت کن،\n"
        "دوستات رو دعوت کن و شانس بردت رو بیشتر کن.\n\n"
        "👇 <b>برای شروع یکی از گزینه‌های زیر رو انتخاب کن:</b>\n"
        "╰━━━━━━━━━━━━━━━━━━━━╯"
    )
    bot.send_message(
        message.chat.id,
        welcome_text,
        parse_mode="HTML",
        reply_markup=types.ReplyKeyboardRemove()
    )
    bot.send_message(
        message.chat.id,
        "🏠 <b>منوی اصلی</b>\nاز دکمه‌های شیشه‌ای زیر استفاده کنید:",
        parse_mode="HTML",
        reply_markup=main_menu(message.from_user.id)
    )


@bot.pre_checkout_query_handler(func=lambda q: True)
def pre_checkout_handler(q):
    payload = q.invoice_payload or ""
    if not payload.startswith("ticket:"):
        bot.answer_pre_checkout_query(q.id, ok=False, error_message="درخواست نامعتبر است.")
        return
    parts = payload.split(":")
    if len(parts) != 3 or not parts[2].isdigit():
        bot.answer_pre_checkout_query(q.id, ok=False, error_message="درخواست نامعتبر است.")
        return
    gw = get_giveaway(parts[1])
    if not gw:
        bot.answer_pre_checkout_query(q.id, ok=False, error_message="قرعه‌کشی پیدا نشد.")
        return
    if not gw.get("ticket_system_enabled"):
        bot.answer_pre_checkout_query(q.id, ok=False, error_message="سیستم خرید تیکت فعال نیست.")
        return
    if gw.get("challenge") == "hybrid":
        bot.answer_pre_checkout_query(q.id, ok=False, error_message="خرید تیکت برای این قرعه‌کشی فعال نیست.")
        return
    if gw.get("status") != "active":
        bot.answer_pre_checkout_query(q.id, ok=False, error_message="این قرعه‌کشی فعال نیست.")
        return
    bot.answer_pre_checkout_query(q.id, ok=True)


@bot.message_handler(content_types=['successful_payment'])
def handle_successful_payment(message):
    try:
        payload = message.successful_payment.invoice_payload or ""
        if not payload.startswith("ticket:"):
            return
        parts = payload.split(":")
        if len(parts) != 3 or not parts[2].isdigit():
            return
        gid = parts[1]
        count = int(parts[2])
        uid = str(message.from_user.id)

        gw = get_giveaway(gid)
        if not gw:
            bot.send_message(message.chat.id, "❌ خطا در پردازش پرداخت (قرعه‌کشی پیدا نشد).")
            return

        p = participants_col.find_one({"giveaway_id": gid, "user_id": uid})
        if not p:
            bot.send_message(message.chat.id, "❌ شما در این قرعه‌کشی شرکت نکرده‌اید.")
            return

        if gw.get("challenge") == "referrals":
            participants_col.update_one(
                {"giveaway_id": gid, "user_id": uid},
                {"$inc": {"tickets": count, "referrals": count}}
            )
        else:
            participants_col.update_one(
                {"giveaway_id": gid, "user_id": uid},
                {"$inc": {"tickets": count}}
            )
        giveaways_col.update_one({"_id": ObjectId(gid)}, {"$inc": {"total_tickets": count}})

        update_giveaway_post(get_giveaway(gid))

        new_p = participants_col.find_one({"giveaway_id": gid, "user_id": uid}) or {}
        kb = types.InlineKeyboardMarkup(row_width=1)
        kb.add(ui_button("🎟️ خرید تیکت بیشتر", f"buyticket_{gid}", "success"))
        extra_line = ""
        if gw.get("challenge") == "referrals":
            extra_line = f"📊 <b>مجموع رفرال شما:</b> {new_p.get('referrals', 0)}\n"
        bot.send_message(
            message.chat.id,
            f"✅ <b>پرداخت موفق!</b>\n\n"
            f"🎟️ <b>{count} تیکت</b> به شما اضافه شد.\n"
            f"📊 مجموع تیکت‌های شما: <b>{new_p.get('tickets', 0)}</b>\n"
            f"{extra_line}\n"
            f"🍀 شانس برد شما بیشتر شد!",
            parse_mode="HTML",
            reply_markup=kb
        )
    except Exception as exc:
        print("successful_payment error:", exc)


@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call):
    uid = call.from_user.id
    data = call.data or ""

    if data in ("admin_bot_off", "admin_bot_on"):
        if not is_admin(uid):
            bot.answer_callback_query(call.id, "دسترسی مدیریت ندارید.", show_alert=True)
            return
        enabled = data == "admin_bot_on"
        set_bot_enabled(enabled)
        bot.answer_callback_query(call.id, "ربات روشن شد." if enabled else "ربات خاموش شد.")
        bot.send_message(
            call.message.chat.id,
            "🟢 <b>ربات با موفقیت روشن شد.</b>" if enabled else
            "🔴 <b>ربات خاموش شد.</b>\n\nکاربران تا زمان روشن‌شدن مجدد، پیام وضعیت تعمیرات را دریافت می‌کنند.",
            parse_mode="HTML",
            reply_markup=main_menu(uid)
        )
        return

    if not is_bot_enabled() and not is_admin(uid):
        bot.answer_callback_query(call.id, "ربات موقتاً غیرفعال است.", show_alert=True)
        return

    if data == "create_prev":
        go_to_previous_creation_step(uid, call)
        return

    if data == "create_cancel":
        clear_state(uid)
        bot.answer_callback_query(call.id, "ساخت قرعه‌کشی لغو شد.")
        bot.send_message(call.message.chat.id,
                         "🛑 <b>فرآیند ساخت قرعه‌کشی لغو شد.</b>",
                         parse_mode="HTML", reply_markup=main_menu(uid))
        return

    if data == "ui_back":
        clear_state(uid)
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            "⌂ بازگشت به صفحه اصلی",
            reply_markup=types.ReplyKeyboardRemove()
        )
        bot.send_message(
            call.message.chat.id,
            "🏠 صفحه اصلی:",
            reply_markup=main_menu(uid)
        )
        return

    if data.startswith("ui|"):
        selected = data.split("|", 1)[1]
        bot.answer_callback_query(call.id)
        synthetic = type("SyntheticMessage", (), {})()
        synthetic.from_user = call.from_user
        synthetic.chat = call.message.chat
        synthetic.message_id = call.message.message_id
        synthetic.text = selected
        message_handler(synthetic)
        return

    if data.startswith("count_"):
        gid = data[6:]
        bot.answer_callback_query(call.id, f"تعداد شرکت‌کنندگان: {participant_count(gid)} نفر", show_alert=True)
        return

    if data.startswith("buyticket_"):
        if data == "buyticket_cancel":
            bot.answer_callback_query(call.id, "لغو شد.")
            try:
                bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception:
                pass
            return
        if data.startswith("buyticket_pay_"):
            parts = data.split("_")
            if len(parts) != 4:
                bot.answer_callback_query(call.id, "درخواست نامعتبر.", show_alert=True)
                return
            try:
                gid = parts[2]
                count = int(parts[3])
            except (ValueError, IndexError):
                bot.answer_callback_query(call.id, "درخواست نامعتبر.", show_alert=True)
                return
            if count < 1 or count > 10:
                bot.answer_callback_query(call.id, "تعداد نامعتبر.", show_alert=True)
                return
            gw = get_giveaway(gid)
            if not gw:
                bot.answer_callback_query(call.id, "قرعه‌کشی پیدا نشد.", show_alert=True)
                return
            if not gw.get("ticket_system_enabled"):
                bot.answer_callback_query(call.id, "سیستم خرید تیکت فعال نیست.", show_alert=True)
                return
            if gw.get("challenge") == "hybrid":
                bot.answer_callback_query(call.id, "خرید تیکت برای این قرعه‌کشی فعال نیست.", show_alert=True)
                return
            if gw.get("status") != "active":
                bot.answer_callback_query(call.id, "این قرعه‌کشی فعال نیست.", show_alert=True)
                return
            p = participants_col.find_one({"giveaway_id": gid, "user_id": str(uid)})
            if not p:
                bot.answer_callback_query(call.id, "ابتدا در قرعه‌کشی شرکت کنید.", show_alert=True)
                return
            bot.answer_callback_query(call.id)
            try:
                bot.send_invoice(
                    chat_id=call.message.chat.id,
                    title=f"🎟️ {count} تیکت",
                    description=f"خرید {count} تیکت برای قرعه‌کشی «{gw.get('title', '')}»",
                    invoice_payload=f"ticket:{gid}:{count}",
                    provider_token="",
                    currency="XTR",
                    prices=[types.LabeledPrice(label=f"{count} تیکت", amount=count)]
                )
            except Exception as exc:
                print("send_invoice error:", exc)
                bot.send_message(call.message.chat.id, "❌ خطا در ایجاد فاکتور پرداخت.")
            return
        gid = data[len("buyticket_"):]
        gw = get_giveaway(gid)
        if not gw:
            bot.answer_callback_query(call.id, "قرعه‌کشی پیدا نشد.", show_alert=True)
            return
        if not gw.get("ticket_system_enabled"):
            bot.answer_callback_query(call.id, "سیستم خرید تیکت فعال نیست.", show_alert=True)
            return
        if gw.get("challenge") == "hybrid":
            bot.answer_callback_query(call.id, "خرید تیکت برای این قرعه‌کشی فعال نیست.", show_alert=True)
            return
        if gw.get("status") != "active":
            bot.answer_callback_query(call.id, "این قرعه‌کشی فعال نیست.", show_alert=True)
            return
        p = participants_col.find_one({"giveaway_id": gid, "user_id": str(uid)})
        if not p:
            bot.answer_callback_query(call.id, "ابتدا در قرعه‌کشی شرکت کنید.", show_alert=True)
            return
        kb = types.InlineKeyboardMarkup(row_width=2)
        for i in range(1, 11):
            kb.add(ui_button(f"{i} تیکت ({i} ⭐)", f"buyticket_pay_{gid}_{i}", "primary"))
        kb.row(ui_button("❌ لغو", "buyticket_cancel", "danger"))
        bot.answer_callback_query(call.id)
        extra_info = ""
        if gw.get("challenge") == "referrals":
            extra_info = f"📊 <b>رفرال‌های فعلی شما:</b> {p.get('referrals', 0)}\n"
        bot.send_message(
            call.message.chat.id,
            f"🎟️ <b>خرید تیکت</b>\n\n"
            f"🎁 <b>قرعه‌کشی:</b> {esc(gw.get('title', ''))}\n"
            f"🎫 <b>تیکت‌های فعلی شما:</b> {p.get('tickets', 1)}\n"
            f"{extra_info}"
            f"💰 <b>قیمت هر تیکت:</b> 1 استارز ⭐\n\n"
            f"💡 <i>تیکت بیشتر = شانس بیشتر!</i>\n\n"
            f"تعداد تیکت موردنظر را انتخاب کنید:",
            parse_mode="HTML",
            reply_markup=kb
        )
        return

    if data == "join_recheck":
        state = state_of(uid)
        if state and state.get("flow") == "global_join":
            joined, missing = check_membership(uid, GLOBAL_REQUIRED_CHANNELS)
            if not joined:
                bot.answer_callback_query(call.id, "هنوز عضویت کانال تایید نشده است.", show_alert=True)
                return
            pending_payload = state.get("pending_payload")
            clear_state(uid)
            bot.answer_callback_query(call.id, "عضویت تایید شد.")
            if pending_payload:
                synthetic = type("SyntheticMessage", (), {})()
                synthetic.from_user = call.from_user
                synthetic.chat = call.message.chat
                synthetic.message_id = call.message.message_id
                synthetic.text = "/start " + pending_payload
                process_start_payload(synthetic, pending_payload)
            else:
                bot.send_message(
                    call.message.chat.id,
                    f"🎉 <b>خوش آمدی {esc(call.from_user.first_name)}!</b>\n\n"
                    "عضویتت تایید شد. حالا می‌توانی از امکانات ربات استفاده کنی.",
                    parse_mode="HTML", reply_markup=main_menu(uid)
                )
            return
        if not state or state.get("flow") != "join":
            bot.answer_callback_query(call.id, "درخواست منقضی شده است.", show_alert=True)
            return
        gw = get_giveaway(state["giveaway_id"])
        if not gw:
            clear_state(uid)
            bot.answer_callback_query(call.id, "قرعه‌کشی پیدا نشد.", show_alert=True)
            return
        required = list(dict.fromkeys(GLOBAL_REQUIRED_CHANNELS + (gw.get("required_channels", []) or [])))
        ok, failed = check_membership(uid, required)
        if not ok:
            bot.answer_callback_query(call.id, "هنوز عضویت همه کانال‌ها تایید نشده.", show_alert=True)
            return
        referrer = state.get("referrer_id")
        giveaway_id_for_kb = state["giveaway_id"]
        clear_state(uid)
        success, result_text = add_participant(gw, call.from_user, referrer)
        if success:
            personal_link = f"https://t.me/{get_bot_username()}?start=ref_{giveaway_id_for_kb}_{uid}"
            result_text += f"\n\n👥 <b>لینک اختصاصی رفرال شما:</b>\n<code>{esc(personal_link)}</code>"
        keyboard = build_join_keyboard(gw, giveaway_id_for_kb, uid)
        bot.answer_callback_query(call.id, "انجام شد")
        bot.send_message(call.message.chat.id, result_text, parse_mode="HTML", reply_markup=keyboard)
        return

    if data.startswith("stats_"):
        try:
            _, gid, page_text = data.split("_", 2)
            page = max(0, int(page_text))
        except (ValueError, TypeError):
            bot.answer_callback_query(call.id, "درخواست آمار نامعتبر است.", show_alert=True)
            return

        gw = get_giveaway(gid)
        if not gw:
            bot.answer_callback_query(call.id, "قرعه‌کشی پیدا نشد.", show_alert=True)
            return
        if str(gw.get("owner_id")) != str(uid):
            bot.answer_callback_query(call.id, "این آمار فقط برای برگزارکننده قابل مشاهده است.", show_alert=True)
            return
        if gw.get("status") not in ("ended", "not_started", "cancelled"):
            bot.answer_callback_query(call.id, "آمار نهایی پس از پایان قرعه‌کشی در دسترس است.", show_alert=True)
            return

        page_size = 12
        total = participants_col.count_documents({"giveaway_id": gid})
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = min(page, total_pages - 1)
        people = list(
            participants_col.find({"giveaway_id": gid})
            .sort([("referrals", -1), ("joined_at", 1)])
            .skip(page * page_size).limit(page_size)
        )
        total_referrals = sum(int(x.get("referrals", 0) or 0) for x in participants_col.find({"giveaway_id": gid}, {"referrals": 1}))
        lines = []
        start_number = page * page_size
        for index, person in enumerate(people, start_number + 1):
            user_id = esc(person.get("user_id", "نامشخص"))
            username = person.get("username")
            username_text = f" | @{esc(username)}" if username else ""
            name = esc(person.get("first_name", "کاربر"))
            referrals = int(person.get("referrals", 0) or 0)
            tickets = int(person.get("tickets", 1) or 1)
            lines.append(
                f"{index}) <b>{name}</b>{username_text}\n"
                f"   🆔 آیدی: <code>{user_id}</code> | 👥 رفرال: <b>{referrals}</b> | 🎟 تیکت: <b>{tickets}</b>"
            )

        status_text = {"ended": "پایان‌یافته", "not_started": "به حدنصاب نرسیده", "cancelled": "لغوشده"}.get(gw.get("status"), gw.get("status", "نامشخص"))
        report = (
            f"📊 <b>آمار نهایی قرعه‌کشی</b>\n"
            f"🎁 عنوان: <b>{esc(gw.get('title', 'بدون عنوان'))}</b>\n"
            f"📌 وضعیت: {status_text}\n"
            f"👥 تعداد کل شرکت‌کنندگان: <b>{total}</b>\n"
            f"🔗 مجموع رفرال‌های ثبت‌شده: <b>{total_referrals}</b>\n"
            f"\n<b>شرکت‌کنندگان به ترتیب تعداد رفرال:</b>\n\n"
            + ("\n\n".join(lines) if lines else "هنوز شرکت‌کننده‌ای ثبت نشده است.")
            + f"\n\nصفحه {page + 1} از {total_pages}"
        )
        nav = types.InlineKeyboardMarkup(row_width=2)
        buttons = []
        if page > 0:
            buttons.append(ui_button("⬅️ صفحه قبل", f"stats_{gid}_{page - 1}", "primary"))
        if page + 1 < total_pages:
            buttons.append(ui_button("صفحه بعد ➡️", f"stats_{gid}_{page + 1}", "primary"))
        if buttons:
            nav.row(*buttons)
        try:
            bot.send_message(uid, report, parse_mode="HTML", reply_markup=nav if buttons else None, disable_web_page_preview=True)
            bot.answer_callback_query(call.id, "آمار به پیام خصوصی شما ارسال شد.")
        except Exception as exc:
            print("send organizer giveaway stats:", exc)
            bot.answer_callback_query(call.id, "برای دریافت آمار ابتدا ربات را در خصوصی /start کنید.", show_alert=True)
        return

    if data == "change_time_back":
        state = state_of(uid) or {}
        if state.get("flow") == "change_time":
            clear_state(uid)
        bot.answer_callback_query(call.id, "به مدیریت قرعه‌کشی‌ها برگشتید.")
        bot.send_message(call.message.chat.id, "🔙 به منوی مدیریت قرعه‌کشی‌ها برگشتید.")
        list_my_giveaways(call.message)
        return

    if data.startswith("manage_"):
        pieces = data.split("_", 2)
        action = pieces[1]
        gid = pieces[2] if len(pieces) > 2 else ""
        gw = get_giveaway(gid)
        if not gw:
            bot.answer_callback_query(call.id, "قرعه‌کشی پیدا نشد.", show_alert=True)
            return
        if gw.get("owner_id") != str(uid) and not is_admin(uid):
            bot.answer_callback_query(call.id, "دسترسی ندارید.", show_alert=True)
            return
        if gw.get("status") != "active":
            bot.answer_callback_query(call.id, "این قرعه‌کشی فعال نیست.", show_alert=True)
            return

        if action == "cancel":
            giveaways_col.update_one({"_id": gw["_id"]}, {"$set": {
                "status": "cancelled", "ended_at": time.time()
            }})
            update_giveaway_post(get_giveaway(gid))
            bot.answer_callback_query(call.id, "قرعه‌کشی لغو شد.")
            bot.send_message(call.message.chat.id, "قرعه‌کشی لغو شد.")
            return

        if action == "msg":
            user_states[uid] = {"flow": "broadcast", "giveaway_id": gid}
            bot.answer_callback_query(call.id)
            bot.send_message(
                call.message.chat.id,
                f"متن پیام برای شرکت‌کنندگان قرعه‌کشی «{esc(gw['title'])}» را ارسال کنید.\n"
                f"امکان ارسال حداکثر ۵ پیام مدیریتی برای هر قرعه‌کشی وجود دارد.",
                parse_mode="HTML"
            )
            return

        if action == "time":
            user_states[uid] = {"flow": "change_time", "giveaway_id": gid}
            bot.answer_callback_query(call.id)
            back_kb = types.InlineKeyboardMarkup()
            back_kb.add(ui_button("⬅️ برگشت به منوی مدیریت", "change_time_back", "danger"))
            bot.send_message(
                call.message.chat.id,
                "زمان باقی‌مانده جدید را وارد کنید.\nمثال: <code>30 دقیقه</code> یا <code>1 ساعت</code>.\n\nاگر منصرف شدید، دکمه برگشت را بزنید تا به منوی مدیریت قرعه‌کشی‌ها برگردید.",
                parse_mode="HTML",
                reply_markup=back_kb
            )
            return

    bot.answer_callback_query(call.id)


@bot.message_handler(func=lambda message: True, content_types=["text"])
def message_handler(message):
    uid = message.from_user.id
    text = (message.text or "").strip()
    save_user(message.from_user)

    if text in ("🔴 خاموش کردن ربات", "🟢 روشن کردن ربات") and is_admin(uid):
        enabled = text == "🟢 روشن کردن ربات"
        set_bot_enabled(enabled)
        bot.send_message(
            message.chat.id,
            "🟢 <b>ربات با موفقیت روشن شد.</b>" if enabled else
            "🔴 <b>ربات خاموش شد.</b>\n\nکاربران تا زمان روشن‌شدن مجدد، پیام وضعیت تعمیرات را دریافت می‌کنند.",
            parse_mode="HTML", reply_markup=main_menu(uid)
        )
        return

    if not is_bot_enabled() and not is_admin(uid):
        bot.send_message(message.chat.id, maintenance_message(), parse_mode="HTML")
        return

    if text == "❌ لغو":
        previous_state = state_of(uid) or {}
        flow = previous_state.get("flow")
        clear_state(uid)
        if flow == "create":
            cancel_text = (
                "🛑 <b>فرآیند ساخت قرعه‌کشی لغو شد.</b>\n\n"
                "قرعه‌کشی جدیدی ساخته یا در کانال منتشر نشد.\n"
                "هر زمان خواستی، می‌توانی دوباره از صفحه اصلی شروع کنی."
            )
        elif flow == "broadcast":
            cancel_text = "🛑 <b>ارسال پیام به شرکت‌کنندگان لغو شد.</b>\n\nپیامی ارسال نشد."
        elif flow == "change_time":
            cancel_text = "🛑 <b>تغییر زمان قرعه‌کشی لغو شد.</b>\n\nزمان قبلی بدون تغییر باقی ماند."
        else:
            cancel_text = "🛑 <b>عملیات جاری لغو شد.</b>\n\nبه صفحه اصلی برگشتی."
        bot.send_message(message.chat.id, cancel_text, parse_mode="HTML",
                         reply_markup=main_menu(uid))
        return

    state = state_of(uid)
    if state:
        if state.get("flow") == "create":
            handle_creation_message(message, state)
            return

        if state.get("flow") == "broadcast":
            gw = get_giveaway(state["giveaway_id"])
            if not gw or (gw.get("owner_id") != str(uid) and not is_admin(uid)):
                clear_state(uid)
                bot.send_message(message.chat.id, "دسترسی یا قرعه‌کشی معتبر نیست.")
                return
            used = int(gw.get("broadcast_count", 0))
            if used >= 5:
                clear_state(uid)
                bot.send_message(message.chat.id, "سقف ۵ پیام برای این قرعه‌کشی تکمیل شده است.")
                return
            sent = broadcast_to_participants(gw, text)
            giveaways_col.update_one({"_id": gw["_id"]}, {"$inc": {"broadcast_count": 1}})
            clear_state(uid)
            bot.send_message(message.chat.id, f"پیام برای {sent} شرکت‌کننده ارسال شد. ({used + 1}/5)")
            return

        if state.get("flow") == "change_time":
            gw = get_giveaway(state["giveaway_id"])
            if not gw or (gw.get("owner_id") != str(uid) and not is_admin(uid)):
                clear_state(uid)
                bot.send_message(message.chat.id, "قرعه‌کشی معتبر نیست.")
                return
            seconds = parse_duration(text)
            if not seconds or seconds < 60:
                bot.send_message(message.chat.id, "زمان نامعتبر است؛ حداقل ۱ دقیقه وارد کنید.")
                return
            giveaways_col.update_one(
                {"_id": gw["_id"]},
                {"$set": {"ends_at": time.time() + seconds}}
            )
            clear_state(uid)
            update_giveaway_post(get_giveaway(state["giveaway_id"]))
            bot.send_message(message.chat.id, f"زمان باقی‌مانده روی {duration_text(seconds)} تنظیم شد.")
            return

    if text == "🎁 ساخت قرعه‌کشی":
        start_creation(message)
    elif text == "🗂 مدیریت قرعه‌کشی‌های من":
        list_my_giveaways(message)
    elif text == "🏆 قرعه‌کشی‌های برگزارشده":
        list_public_giveaways(message)
    elif text == "👤 حساب کاربری":
        show_account(message)
    elif text == "📖 راهنما":
        bot.send_message(
            message.chat.id,
            "📚 <b>راهنمای ربات قرعه‌کشی تستون</b>\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            "🎁 <b>۱. ساخت قرعه‌کشی</b>\n"
            "از گزینه ساخت قرعه‌کشی وارد مراحل شو و نام، زمان، جایزه، حداقل و حداکثر شرکت‌کننده، کانال‌های عضویت اجباری، نوع چالش، تعداد برنده‌ها و سقف رفرال را مشخص کن. در پایان کانال انتشار، فعال‌سازی خرید تیکت و متن اعلام را وارد و اطلاعات را تأیید کن.\n\n"
            "🎯 <b>انواع چالش:</b>\n"
            "• 🎲 <b>رندوم:</b> انتخاب برنده بر اساس شانس (تیکت‌ها).\n"
            "• 👥 <b>بیشترین رفرال:</b> برنده(ها) کسانی که بیشترین رفرال را دارند.\n"
            "• 🔀 <b>ترکیبی:</b> هم برنده بیشترین رفرال و هم برنده شانسی (هر دو با هم اعلام می‌شوند). خرید تیکت در این نوع غیرفعال است.\n\n"
            "🎟️ <b>سیستم خرید تیکت:</b>\n"
            "اگر برگزارکننده فعال کرده باشد، شرکت‌کنندگان می‌توانند با پرداخت استارز تلگرام، تیکت بیشتری بخرند و شانس بردشان را افزایش دهند. هر تیکت = 1 استارز.\n"
            "• در چالش رندوم: خرید تیکت فقط شانس برد را افزایش می‌دهد.\n"
            "• در چالش بیشترین رفرال: خرید تیکت هم رفرال و هم شانس برد را افزایش می‌دهد.\n\n"
            "👥 <b>۲. شرکت در قرعه‌کشی</b>\n"
            "از بخش قرعه‌کشی‌های برگزارشده، یک مورد فعال را انتخاب و دکمه شرکت را بزن. اگر عضویت در کانال‌هایی اجباری باشد، ابتدا عضو شو و سپس عضویتت را بررسی کن.\n\n"
            "🔗 <b>۳. دعوت دوستان و تیکت</b>\n"
            "پس از شرکت، لینک اختصاصی دعوت را دریافت می‌کنی. هر دعوت معتبر تا سقف تعیین‌شده توسط برگزارکننده، یک تیکت به معرف اضافه می‌کند.\n\n"
            "🏆 <b>۴. اعلام نتیجه و دریافت جایزه</b>\n"
            "پس از پایان، نتیجه در کانال منتشر و برای شرکت‌کنندگان پیام خصوصی ارسال می‌شود. برنده پیام تبریک و راه ارتباط با برگزارکننده برای دریافت جایزه را دریافت می‌کند.\n\n"
            "🗂 <b>۵. مدیریت قرعه‌کشی‌های من</b>\n"
            "قرعه‌کشی‌های خودت را مشاهده کن، آن‌ها را لغو کن، زمان باقی‌مانده را تغییر بده یا حداکثر ۵ بار برای شرکت‌کنندگان پیام گروهی بفرست.\n\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "💡 <i>برای جابه‌جایی از دکمه‌های شیشه‌ای استفاده کن؛ دکمه بازگشت تو را به صفحه اصلی می‌برد.</i>",
            parse_mode="HTML", reply_markup=main_menu(uid)
        )
    elif text == "📣 اسپانسری و تبلیغات":
        bot.send_message(
            message.chat.id,
            "📣 <b>تبلیغات و اسپانسری در تستون</b>\n\n"
            "با معرفی کسب‌وکار، کانال یا خدمات خود در ربات تستون، پیام تبلیغاتی‌تان را به مخاطبان مرتبط نمایش دهید.\n\n"
            "🔒 <b>تبلیغات جوین اجباری:</b> معرفی کانال شما در بخش عضویت اجباری قرعه‌کشی‌ها.\n"
            "📢 <b>اسپانسری عمومی:</b> معرفی برند، خدمات، کانال یا پروژه شما در بخش‌های تبلیغاتی ربات.\n\n"
            "برای هماهنگی، تعرفه و ثبت سفارش، مستقیماً به مدیریت پیام دهید:\n"
            "👤 <a href='https://t.me/spider_ff1'>@spider_ff1</a>\n\n"
            "لطفاً موضوع تبلیغ، لینک مقصد و توضیحات موردنظر را در پیام خود ارسال کنید.",
            parse_mode="HTML", disable_web_page_preview=True,
            reply_markup=main_menu(uid)
        )
    elif text == "📞 پشتیبانی":
        bot.send_message(
            message.chat.id,
            f"📞 <b>پشتیبانی</b>\n\n👤 @{ADMIN_USERNAME}",
            parse_mode="HTML", reply_markup=main_menu(uid)
        )
    elif text == "📊 آمار کلی" and is_admin(uid):
        bot.send_message(
            message.chat.id,
            f"قرعه‌کشی‌ها: {giveaways_col.count_documents({})}\n"
            f"فعال: {giveaways_col.count_documents({'status': 'active'})}\n"
            f"کاربران ثبت‌شده: {users_col.count_documents({})}",
            reply_markup=main_menu(uid)
        )
    else:
        bot.send_message(message.chat.id, "از دکمه‌های منوی اصلی استفاده کنید.", reply_markup=main_menu(uid))


if __name__ == "__main__":
    try:
        get_bot_username()
        threading.Thread(target=giveaway_scheduler, daemon=True).start()
        keep_alive()
        print("✅ Giveaway bot started")
        bot.infinity_polling(skip_pending=True)
    except KeyboardInterrupt:
        print("Bot stopped")
