import os
import json
import hmac
import hashlib
import time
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
settings_col = db["ref_settings"]
admins_col = db["ref_admins"]

IRAN_TZ = timezone(timedelta(hours=3, minutes=30))

MINING_SESSION_HOURS = 4
BASE_SESSIONS_PER_DAY = 6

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
    "silver": {"speed_mult": 1.5, "daily_sessions": 7, "upgrade_discount": 0},
    "gold": {"speed_mult": 2.0, "daily_sessions": 8, "upgrade_discount": 15},
    "diamond": {"speed_mult": 2.5, "daily_sessions": 10, "upgrade_discount": 30},
}

DAILY_MISSIONS = [
    ("start_mining", 30),
    ("collect_3", 80),
    ("open_box", 20),
    ("refer_1", 100),
    ("view_leaderboard", 15),
    ("view_profile", 10),
]

POINTS_PER_TON = 8000
MIN_WITHDRAWAL_POINTS = 800


def get_today_str():
    return datetime.now(IRAN_TZ).strftime("%Y-%m-%d")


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
    for m_id, m_r in DAILY_MISSIONS:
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


def bot_blocked_response():
    """چک می‌کنه آیا ربات برای این کاربر بسته است"""
    return jsonify({'error': 'bot_disabled'}), 503


@app.route('/')
def index():
    return "TON Mining Empire is running!"


@app.route('/miniapp')
def miniapp():
    return send_from_directory('static', 'index.html')


@app.route('/static/<path:path>')
def serve_static(path):
    return send_from_directory('static', path)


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
    if level < len(MINER_LEVELS):
        upgrade_cost = MINER_LEVELS[level - 1][2]
        vip_ok, vip_tier = has_active_vip(user)
        disc = VIP_TIERS[vip_tier].get("upgrade_discount", 0) if vip_ok else 0
        if upgrade_cost:
            upgrade_cost = int(upgrade_cost * (100 - disc) / 100)

    return jsonify({
        'user_id': uid,
        'first_name': user.get('first_name', 'کاربر'),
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
        'vip_tier': user.get('vip_tier'),
        'vip_expires': user.get('vip_expires', 0),
        'streak_days': user.get('streak_days', 0),
        'total_sessions': user.get('total_sessions', 0),
        'total_mined': user.get('total_mined', 0),
        'points_per_ton': POINTS_PER_TON,
        'min_withdrawal': MIN_WITHDRAWAL_POINTS,
        'session_hours': MINING_SESSION_HOURS,
        'is_admin': is_admin(uid),
        'bot_enabled': is_bot_enabled(),
    })


@app.route('/api/start', methods=['POST'])
def api_start():
    data = request.json or {}
    user_info = validate_init_data(data.get('initData', ''))
    if not user_info:
        return jsonify({'error': 'unauthorized'}), 401
    uid = str(user_info.get('id'))
    if not is_bot_enabled() and not is_admin(uid):
        return bot_blocked_response()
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
        return bot_blocked_response()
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

    now_dt = datetime.now(IRAN_TZ)
    days_since_sat = (now_dt.weekday() - 5) % 7
    week_start = (now_dt - timedelta(days=days_since_sat)).replace(hour=0, minute=0, second=0, microsecond=0)
    week_key = week_start.strftime("%Y-%m-%d")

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


@app.route('/api/upgrade', methods=['POST'])
def api_upgrade():
    data = request.json or {}
    user_info = validate_init_data(data.get('initData', ''))
    if not user_info:
        return jsonify({'error': 'unauthorized'}), 401
    uid = str(user_info.get('id'))
    if not is_bot_enabled() and not is_admin(uid):
        return bot_blocked_response()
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
    print(f"[ADMIN] bot_enabled set to {new_state} by {uid}")
    return jsonify({
        'success': True,
        'enabled': new_state
    })


def run():
    port = int(os.environ.get("PORT", 8080))
    app.run(host='0.0.0.0', port=port)


def keep_alive():
    t = Thread(target=run)
    t.start()
