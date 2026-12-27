import os
import json
import hmac
import hashlib
import time
import random
import requests
from urllib.parse import parse_qsl
from datetime import datetime, timedelta, timezone
from threading import Thread

from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from pymongo import MongoClient

app = Flask(__name__, static_folder='static')
CORS(app)

BOT_TOKEN = os.environ.get("TELEGRAM_TOKEN")
MONGO_URI = os.environ.get("MONGO_URI")
OWNER_USER_ID = "8204160976"
WITHDRAWAL_CHANNEL = "@testhon_ton"

client = MongoClient(
    MONGO_URI,
    serverSelectionTimeoutMS=30000,
    connectTimeoutMS=30000,
    socketTimeoutMS=30000,
    tlsAllowInvalidCertificates=True
)
db = client["testhon_bot"]
users_col = db["ref_users"]
missions_col = db["missions"]
referrals_col = db["ref_referrals"]
settings_col = db["ref_settings"]
admins_col = db["ref_admins"]
withdrawals_col = db["ref_withdrawals"]

IRAN_TZ = timezone(timedelta(hours=3, minutes=30))

MINING_SESSION_HOURS = 4
BASE_SESSIONS_PER_DAY = 6

MINER_LEVELS = [
    (1, 10, 300), (2, 16, 1200), (3, 26, 4500),
    (4, 42, 15000), (5, 68, 60000), (6, 110, 250000), (7, 180, None),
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

LUCKY_BOX_REWARDS = [(30, 40), (60, 30), (120, 15), (300, 10), (800, 5)]

POINTS_PER_TON = 8000
MIN_WITHDRAWAL_POINTS = 800
MIN_WITHDRAWAL_TON = 0.1


def get_today_str():
    return datetime.now(IRAN_TZ).strftime("%Y-%m-%d")


def get_week_key():
    now = datetime.now(IRAN_TZ)
    days_since_sat = (now.weekday() - 5) % 7
    week_start = (now - timedelta(days=days_since_sat)).replace(hour=0, minute=0, second=0, microsecond=0)
    return week_start.strftime("%Y-%m-%d")


def is_admin(uid):
    if str(uid) == OWNER_USER_ID:
        return True
    return admins_col.find_one({"user_id": str(uid)}) is not None


def is_bot_enabled():
    s = settings_col.find_one({"_id": "bot_enabled"})
    return s.get("value", True) if s else True


def set_bot_enabled(enabled):
    settings_col.update_one(
        {"_id": "bot_enabled"},
        {"$set": {"value": bool(enabled), "updated_at": time.time()}},
        upsert=True
    )


def validate_init_data(init_data):
    try:
        if not init_data or not BOT_TOKEN:
            return None
        parsed = dict(parse_qsl(init_data))
        hash_check = parsed.pop('hash', None)
        if not hash_check:
            return None
        data_check_string = '\n'.join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        computed_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
        if computed_hash != hash_check:
            return None
        return json.loads(parsed.get('user', '{}'))
    except Exception as e:
        print(f"Auth error: {e}")
        return None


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


def has_active_vip(user):
    tier = user.get("vip_tier")
    if not tier or tier not in VIP_TIERS:
        return False, None
    if user.get("vip_expires", 0) > time.time():
        return True, tier
    return False, None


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


def complete_mission(uid, mission_id):
    today = get_today_str()
    if missions_col.find_one({"user_id": str(uid), "date": today, "mission_id": mission_id}):
        return False
    reward = None
    for m_id, _, _, m_r in DAILY_MISSIONS:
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
    return True


def send_telegram(chat_id, text, parse_mode="HTML", reply_markup=None):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {"chat_id": chat_id, "text": text, "parse_mode": parse_mode}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    try:
        return requests.post(url, json=payload, timeout=5).json()
    except Exception as e:
        print(f"send_telegram error: {e}")
        return None


def get_user_by_id(uid):
    return users_col.find_one({"user_id": str(uid)})


@app.route('/')
def index():
    return "TON Mining Empire is running!"


@app.route('/miniapp')
def miniapp():
    return send_from_directory('static', 'index.html')


@app.route('/static/<path:path>')
def serve_static(path):
    return send_from_directory('static', path)


# ==================== USER API ====================
@app.route('/api/user', methods=['POST'])
def api_user():
    data = request.json or {}
    user_info = validate_init_data(data.get('initData', ''))
    if not user_info:
        return jsonify({'error': 'unauthorized'}), 401
    uid = str(user_info.get('id'))
    user = get_user(uid)
    if not user:
        return jsonify({'error': 'user_not_found'}), 404

    now = time.time()
    ms = user.get("mining_start")
    me = user.get("mining_end")

    if ms and me:
        state = "mining" if now < me else "ready"
    else:
        state = "idle"

    today = get_today_str()
    sessions_today = user.get("sessions_today", 0) if user.get("sessions_date") == today else 0
    max_sessions = get_max_sessions(user)
    rate = calculate_rate(user)
    est_pts = int(rate * MINING_SESSION_HOURS)

    level = user.get("mining_level", 1)
    upgrade_cost = None
    upgrade_next_rate = None
    if level < len(MINER_LEVELS):
        upgrade_cost = MINER_LEVELS[level - 1][2]
        upgrade_next_rate = MINER_LEVELS[level][1]
        vip_ok, vip_tier = has_active_vip(user)
        disc = VIP_TIERS[vip_tier].get("upgrade_discount", 0) if vip_ok else 0
        if upgrade_cost:
            upgrade_cost = int(upgrade_cost * (100 - disc) / 100)

    # Achievements
    owned_achievements = user.get("achievements", [])
    achievements_list = []
    for ach_id, (emoji, name, desc, reward) in ACHIEVEMENTS.items():
        achievements_list.append({
            "id": ach_id,
            "emoji": emoji,
            "name": name,
            "desc": desc,
            "reward": reward,
            "owned": ach_id in owned_achievements,
        })

    # Referral stats
    ref_count = referrals_col.count_documents({"referrer_id": uid})
    refs_today = user.get("refs_today", 0) if user.get("refs_date") == today else 0

    # VIP info
    vip_ok, vip_tier = has_active_vip(user)
    vip_info = None
    if vip_ok:
        t = VIP_TIERS[vip_tier]
        expires_in = int((user.get("vip_expires", 0) - now) / 86400)
        vip_info = {
            "tier": vip_tier,
            "name": t["name"],
            "emoji": t["emoji"],
            "expires_in_days": expires_in,
            "speed_mult": t["speed_mult"],
            "daily_bonus": t["daily_bonus"],
            "daily_sessions": t["daily_sessions"],
            "upgrade_discount": t["upgrade_discount"],
        }

    return jsonify({
        'user_id': uid,
        'first_name': user.get('first_name', 'کاربر'),
        'username': user.get('username', ''),
        'points': user.get('points', 0),
        'mining_level': level,
        'rate': round(rate, 2),
        'state': state,
        'mining_start': ms,
        'mining_end': me,
        'sessions_today': sessions_today,
        'max_sessions': max_sessions,
        'est_points': est_pts,
        'upgrade_cost': upgrade_cost,
        'upgrade_next_rate': upgrade_next_rate,
        'vip_tier': user.get('vip_tier'),
        'vip_expires': user.get('vip_expires', 0),
        'vip_info': vip_info,
        'streak_days': user.get('streak_days', 0),
        'total_sessions': user.get('total_sessions', 0),
        'total_mined': user.get('total_mined', 0),
        'equipment_count': len(user.get('equipment', [])),
        'mgram_tasks_count': user.get('total_mgram_tasks', 0),
        'points_per_ton': POINTS_PER_TON,
        'min_withdrawal': MIN_WITHDRAWAL_POINTS,
        'session_hours': MINING_SESSION_HOURS,
        'is_admin': is_admin(uid),
        'bot_enabled': is_bot_enabled(),
        'achievements': achievements_list,
        'referral_count': ref_count,
        'refs_today': refs_today,
        'daily_referral_limit': 50,
    })


# ==================== MINING ====================
@app.route('/api/start', methods=['POST'])
def api_start():
    data = request.json or {}
    user_info = validate_init_data(data.get('initData', ''))
    if not user_info:
        return jsonify({'error': 'unauthorized'}), 401
    uid = str(user_info.get('id'))
    if not is_bot_enabled() and not is_admin(uid):
        return jsonify({'error': 'bot_disabled'}), 503
    user = get_user(uid)
    if not user:
        return jsonify({'error': 'user_not_found'}), 404

    now = time.time()
    if user.get("mining_start") and user.get("mining_end") and now < user["mining_end"]:
        return jsonify({'error': 'already_mining'}), 400
    if user.get("mining_end") and now >= user["mining_end"]:
        return jsonify({'error': 'collect_first'}), 400

    today = get_today_str()
    sessions_today = user.get("sessions_today", 0) if user.get("sessions_date") == today else 0
    max_sessions = get_max_sessions(user)
    if sessions_today >= max_sessions:
        return jsonify({'error': 'daily_limit'}), 400

    users_col.update_one(
        {"user_id": uid},
        {"$set": {
            "mining_start": now,
            "mining_end": now + MINING_SESSION_HOURS * 3600,
            "sessions_today": sessions_today + 1,
            "sessions_date": today,
        }}
    )
    complete_mission(uid, "start_mining")
    fresh = get_user(uid)
    return jsonify({
        'success': True,
        'mining_start': fresh["mining_start"],
        'mining_end': fresh["mining_end"],
        'sessions_today': sessions_today + 1,
    })


@app.route('/api/collect', methods=['POST'])
def api_collect():
    data = request.json or {}
    user_info = validate_init_data(data.get('initData', ''))
    if not user_info:
        return jsonify({'error': 'unauthorized'}), 401
    uid = str(user_info.get('id'))
    if not is_bot_enabled() and not is_admin(uid):
        return jsonify({'error': 'bot_disabled'}), 503
    user = get_user(uid)
    if not user:
        return jsonify({'error': 'user_not_found'}), 404

    now = time.time()
    ms = user.get("mining_start")
    me = user.get("mining_end")
    if not ms or not me:
        return jsonify({'error': 'no_session'}), 400
    if now < me:
        return jsonify({'error': 'not_finished'}), 400

    rate = calculate_rate(user)
    pts = int(rate * MINING_SESSION_HOURS)
    add_points(uid, pts)

    today = get_today_str()
    yesterday = (datetime.now(IRAN_TZ) - timedelta(days=1)).strftime("%Y-%m-%d")
    week_key = get_week_key()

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

    users_col.update_one({"user_id": uid}, {"$set": update, "$inc": inc})

    fresh = get_user(uid)
    if fresh.get("collected_today", 0) >= 3:
        complete_mission(uid, "collect_3")

    return jsonify({
        'success': True,
        'points_earned': pts,
        'total_points': fresh.get('points', 0),
    })


# ==================== UPGRADE ====================
@app.route('/api/upgrade', methods=['POST'])
def api_upgrade():
    data = request.json or {}
    user_info = validate_init_data(data.get('initData', ''))
    if not user_info:
        return jsonify({'error': 'unauthorized'}), 401
    uid = str(user_info.get('id'))
    if not is_bot_enabled() and not is_admin(uid):
        return jsonify({'error': 'bot_disabled'}), 503
    user = get_user(uid)
    if not user:
        return jsonify({'error': 'user_not_found'}), 404

    level = user.get("mining_level", 1)
    if level >= len(MINER_LEVELS):
        return jsonify({'error': 'max_level'}), 400
    cost = MINER_LEVELS[level - 1][2]
    if cost is None:
        return jsonify({'error': 'max_level'}), 400

    vip_ok, vip_tier = has_active_vip(user)
    discount = VIP_TIERS[vip_tier].get("upgrade_discount", 0) if vip_ok else 0
    final_cost = int(cost * (100 - discount) / 100)

    if user.get("points", 0) < final_cost:
        return jsonify({'error': 'insufficient'}), 400

    users_col.update_one(
        {"user_id": uid},
        {"$inc": {"points": -final_cost, "mining_level": 1}}
    )
    fresh = get_user(uid)
    return jsonify({
        'success': True,
        'new_level': level + 1,
        'points': fresh.get('points', 0),
    })


# ==================== EQUIPMENT ====================
@app.route('/api/equipment', methods=['POST'])
def api_equipment():
    data = request.json or {}
    user_info = validate_init_data(data.get('initData', ''))
    if not user_info:
        return jsonify({'error': 'unauthorized'}), 401
    uid = str(user_info.get('id'))
    user = get_user(uid)
    if not user:
        return jsonify({'error': 'user_not_found'}), 404

    owned = user.get("equipment", [])
    vip_ok, vip_tier = has_active_vip(user)
    discount = VIP_TIERS[vip_tier].get("upgrade_discount", 0) if vip_ok else 0

    items = []
    for eq_id, eq_name, emoji, bonus, price in EQUIPMENT:
        final_price = int(price * (100 - discount) / 100)
        items.append({
            "id": eq_id,
            "name": eq_name,
            "emoji": emoji,
            "bonus": bonus,
            "price": final_price,
            "original_price": price,
            "owned": eq_id in owned,
            "can_afford": user.get("points", 0) >= final_price,
        })

    return jsonify({
        "items": items,
        "total_bonus": sum(e[3] for e in EQUIPMENT if e[0] in owned),
        "discount": discount,
        "points": user.get("points", 0),
    })


@app.route('/api/equipment/buy', methods=['POST'])
def api_equipment_buy():
    data = request.json or {}
    user_info = validate_init_data(data.get('initData', ''))
    if not user_info:
        return jsonify({'error': 'unauthorized'}), 401
    uid = str(user_info.get('id'))
    if not is_bot_enabled() and not is_admin(uid):
        return jsonify({'error': 'bot_disabled'}), 503

    eq_id = data.get('equipment_id')
    if not eq_id:
        return jsonify({'error': 'invalid'}), 400

    user = get_user(uid)
    if not user:
        return jsonify({'error': 'user_not_found'}), 404

    eq = next((e for e in EQUIPMENT if e[0] == eq_id), None)
    if not eq:
        return jsonify({'error': 'not_found'}), 404

    if eq_id in user.get("equipment", []):
        return jsonify({'error': 'already_owned'}), 400

    vip_ok, vip_tier = has_active_vip(user)
    discount = VIP_TIERS[vip_tier].get("upgrade_discount", 0) if vip_ok else 0
    final_price = int(eq[4] * (100 - discount) / 100)

    if user.get("points", 0) < final_price:
        return jsonify({'error': 'insufficient'}), 400

    users_col.update_one(
        {"user_id": uid},
        {"$inc": {"points": -final_price}, "$addToSet": {"equipment": eq_id}}
    )
    fresh = get_user(uid)
    return jsonify({
        'success': True,
        'equipment_id': eq_id,
        'equipment_name': eq[1],
        'points': fresh.get('points', 0),
    })


# ==================== MISSIONS ====================
@app.route('/api/missions', methods=['POST'])
def api_missions():
    data = request.json or {}
    user_info = validate_init_data(data.get('initData', ''))
    if not user_info:
        return jsonify({'error': 'unauthorized'}), 401
    uid = str(user_info.get('id'))

    today = get_today_str()
    done_ids = [m["mission_id"] for m in missions_col.find({"user_id": uid, "date": today})]

    missions = []
    for m_id, m_name, m_emoji, m_reward in DAILY_MISSIONS:
        missions.append({
            "id": m_id,
            "name": m_name,
            "emoji": m_emoji,
            "reward": m_reward,
            "done": m_id in done_ids,
        })

    # Mark view_profile as done when user opens this
    complete_mission(uid, "view_profile")

    return jsonify({
        "missions": missions,
        "all_done": "_all_done" in done_ids,
        "bonus": 200,
    })


# ==================== LUCKY BOX ====================
@app.route('/api/luckybox', methods=['POST'])
def api_luckybox():
    data = request.json or {}
    user_info = validate_init_data(data.get('initData', ''))
    if not user_info:
        return jsonify({'error': 'unauthorized'}), 401
    uid = str(user_info.get('id'))
    user = get_user(uid)
    if not user:
        return jsonify({'error': 'user_not_found'}), 404

    today = get_today_str()
    vip_ok, vip_tier = has_active_vip(user)
    max_boxes = VIP_TIERS[vip_tier]["daily_boxes"] if vip_ok else 1
    boxes_today = user.get("lucky_box_count", 0) if user.get("lucky_box_date") == today else 0

    return jsonify({
        "boxes_today": boxes_today,
        "max_boxes": max_boxes,
        "can_open": boxes_today < max_boxes,
        "rewards_preview": [r[0] for r in LUCKY_BOX_REWARDS],
    })


@app.route('/api/luckybox/open', methods=['POST'])
def api_luckybox_open():
    data = request.json or {}
    user_info = validate_init_data(data.get('initData', ''))
    if not user_info:
        return jsonify({'error': 'unauthorized'}), 401
    uid = str(user_info.get('id'))
    if not is_bot_enabled() and not is_admin(uid):
        return jsonify({'error': 'bot_disabled'}), 503

    user = get_user(uid)
    if not user:
        return jsonify({'error': 'user_not_found'}), 404

    today = get_today_str()
    vip_ok, vip_tier = has_active_vip(user)
    max_boxes = VIP_TIERS[vip_tier]["daily_boxes"] if vip_ok else 1
    boxes_today = user.get("lucky_box_count", 0) if user.get("lucky_box_date") == today else 0

    if boxes_today >= max_boxes:
        return jsonify({'error': 'no_boxes_left'}), 400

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
        {"user_id": uid},
        {"$set": {"lucky_box_date": today, "lucky_box_count": boxes_today + 1}}
    )
    complete_mission(uid, "open_box")

    fresh = get_user(uid)
    return jsonify({
        'success': True,
        'reward': reward,
        'total_points': fresh.get('points', 0),
        'boxes_today': boxes_today + 1,
        'max_boxes': max_boxes,
    })


# ==================== LEADERBOARD ====================
@app.route('/api/leaderboard', methods=['POST'])
def api_leaderboard():
    data = request.json or {}
    user_info = validate_init_data(data.get('initData', ''))
    if not user_info:
        return jsonify({'error': 'unauthorized'}), 401
    uid = str(user_info.get('id'))

    week_key = get_week_key()

    top_normal = list(users_col.find({"weekly_key": week_key}).sort("weekly_points", -1).limit(10))
    top_vip = list(users_col.find({
        "weekly_key": week_key,
        "vip_tier": {"$ne": None},
        "vip_expires": {"$gt": time.time()}
    }).sort("weekly_points", -1).limit(10))

    def serialize(users, with_tier=False):
        result = []
        for i, u in enumerate(users, 1):
            item = {
                "rank": i,
                "name": u.get("first_name", "کاربر")[:20],
                "points": u.get("weekly_points", 0),
                "is_me": str(u["user_id"]) == uid,
            }
            if with_tier:
                tier = u.get("vip_tier")
                item["tier"] = tier
                item["tier_emoji"] = VIP_TIERS.get(tier, {}).get("emoji", "👑") if tier else ""
            result.append(item)
        return result

    complete_mission(uid, "view_leaderboard")

    return jsonify({
        "normal": serialize(top_normal),
        "vip": serialize(top_vip, with_tier=True),
        "week_key": week_key,
    })


# ==================== REFERRAL ====================
@app.route('/api/referral', methods=['POST'])
def api_referral():
    data = request.json or {}
    user_info = validate_init_data(data.get('initData', ''))
    if not user_info:
        return jsonify({'error': 'unauthorized'}), 401
    uid = str(user_info.get('id'))

    user = get_user(uid)
    if not user:
        return jsonify({'error': 'user_not_found'}), 404

    today = get_today_str()
    refs_today = user.get("refs_today", 0) if user.get("refs_date") == today else 0
    total_refs = referrals_col.count_documents({"referrer_id": uid})

    # Get bot username
    bot_username = ""
    try:
        r = requests.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getMe", timeout=5)
        data_me = r.json()
        if data_me.get("ok"):
            bot_username = data_me["result"].get("username", "")
    except Exception as e:
        print(f"getMe error: {e}")

    ref_link = f"https://t.me/{bot_username}?start=ref_{uid}" if bot_username else ""

    return jsonify({
        "ref_link": ref_link,
        "bot_username": bot_username,
        "total_refs": total_refs,
        "refs_today": refs_today,
        "daily_limit": 50,
        "points_per_referral": 10,
        "points_per_referral_l2": 20,
    })


# ==================== WITHDRAW ====================
@app.route('/api/withdraw', methods=['POST'])
def api_withdraw():
    data = request.json or {}
    user_info = validate_init_data(data.get('initData', ''))
    if not user_info:
        return jsonify({'error': 'unauthorized'}), 401
    uid = str(user_info.get('id'))
    if not is_bot_enabled() and not is_admin(uid):
        return jsonify({'error': 'bot_disabled'}), 503

    wallet = (data.get('wallet') or '').strip()
    if len(wallet) < 20 or len(wallet) > 100 or ' ' in wallet:
        return jsonify({'error': 'invalid_wallet'}), 400

    user = get_user(uid)
    if not user:
        return jsonify({'error': 'user_not_found'}), 404

    if user.get("points", 0) < MIN_WITHDRAWAL_POINTS:
        return jsonify({'error': 'insufficient'}), 400

    # Deduct points
    users_col.update_one({"user_id": uid}, {"$inc": {"points": -MIN_WITHDRAWAL_POINTS}})

    # Create request
    req_data = {
        "user_id": uid,
        "first_name": user.get("first_name", "کاربر"),
        "username": user.get("username"),
        "amount": MIN_WITHDRAWAL_TON,
        "wallet": wallet,
        "points_deducted": MIN_WITHDRAWAL_POINTS,
        "status": "pending",
        "created_at": time.time(),
        "processed_at": None,
        "processed_by": None,
        "channel_message_id": None,
        "channel_chat_id": None,
    }
    req_id = withdrawals_col.insert_one(req_data).inserted_id

    # Post to channel
    channel_text = (
        f"💸 <b>درخواست برداشت TON</b>\n\n"
        f"━━━━━━━━━━━━━━━\n"
        f"👤 کاربر: {user.get('first_name', 'کاربر')}\n"
        f"🆔 آیدی: <code>{uid}</code>\n"
        f"💰 مقدار: <b>{MIN_WITHDRAWAL_TON} TON</b>\n"
        f"📍 ولت: <code>{wallet}</code>\n\n"
        f"📌 <b>وضعیت:</b> ⏳ در حال انتظار"
    )
    send_telegram(WITHDRAWAL_CHANNEL, channel_text)

    # Notify owner
    owner_text = (
        f"💸 <b>درخواست برداشت جدید (از Mini App)!</b>\n\n"
        f"━━━━━━━━━━━━━━━\n"
        f"👤 کاربر: {user.get('first_name', 'کاربر')}\n"
        f"🆔 آیدی: <code>{uid}</code>\n"
        f"💰 مقدار: <b>{MIN_WITHDRAWAL_TON} TON</b>\n"
        f"📍 ولت: <code>{wallet}</code>\n\n"
        f"👇 برای تایید به ربات برو و روی 💸 وضعیت برداشت بزن"
    )
    send_telegram(OWNER_USER_ID, owner_text)

    fresh = get_user(uid)
    return jsonify({
        "success": True,
        "points": fresh.get("points", 0),
        "request_id": str(req_id),
    })


# ==================== ADMIN ====================
@app.route('/api/admin/toggle_bot', methods=['POST'])
def api_admin_toggle_bot():
    data = request.json or {}
    user_info = validate_init_data(data.get('initData', ''))
    if not user_info:
        return jsonify({'error': 'unauthorized'}), 401
    uid = str(user_info.get('id'))
    if not is_admin(uid):
        return jsonify({'error': 'forbidden'}), 403

    if 'enabled' in data:
        new_state = bool(data['enabled'])
    else:
        new_state = not is_bot_enabled()

    set_bot_enabled(new_state)
    print(f"[ADMIN] bot_enabled = {new_state} by {uid}")
    return jsonify({'success': True, 'enabled': new_state})


def run():
    port = int(os.environ.get("PORT", 8080))
    app.run(host='0.0.0.0', port=port)


def keep_alive():
    t = Thread(target=run)
    t.start()
