const tg = window.Telegram.WebApp;
tg.expand();
tg.ready();
try {
    tg.setHeaderColor('#0a0e27');
    tg.setBackgroundColor('#0a0e27');
} catch (e) {}

const initData = tg.initData || '';
const tgUser = tg.initDataUnsafe?.user || {};

let userState = {
    points: 0,
    mining_level: 1,
    rate: 10,
    state: 'idle',
    mining_start: null,
    mining_end: null,
    sessions_today: 0,
    max_sessions: 6,
    est_points: 40,
    upgrade_cost: 300,
    points_per_ton: 8000,
    min_withdrawal: 800,
    session_hours: 4,
    is_admin: false,
    bot_enabled: true,
};
let countdownInterval = null;
let pollingInterval = null;

async function api(endpoint, extra = {}) {
    try {
        const res = await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ initData, ...extra })
        });
        return await res.json();
    } catch (e) {
        console.error('API error:', e);
        return { error: 'network' };
    }
}

function fa(num) {
    try {
        return Number(num).toLocaleString('fa-IR');
    } catch (e) {
        return String(num);
    }
}

function updateUI() {
    document.getElementById('balance').textContent = fa(userState.points);
    const tonVal = userState.points / userState.points_per_ton;
    document.getElementById('balance-ton').textContent = tonVal.toFixed(4) + ' TON';
    document.getElementById('level-num').textContent = fa(userState.mining_level);
    document.getElementById('rate-value').textContent = fa(Math.round(userState.rate));
    document.getElementById('sessions-text').textContent =
        `${fa(userState.sessions_today)}/${fa(userState.max_sessions)}`;
    const sessionsPct = userState.max_sessions > 0
        ? (userState.sessions_today / userState.max_sessions) * 100
        : 0;
    document.getElementById('sessions-bar').style.width = Math.min(100, sessionsPct) + '%';

    if (userState.upgrade_cost) {
        const pct = Math.min(100, (userState.points / userState.upgrade_cost) * 100);
        document.getElementById('level-bar').style.width = pct + '%';
        document.getElementById('upgrade-progress-text').textContent =
            Math.min(100, Math.round(pct)) + '٪';
        document.getElementById('upgrade-label').textContent =
            `ارتقا به L${userState.mining_level + 1} — ${fa(userState.upgrade_cost)}`;
    } else {
        document.getElementById('level-bar').style.width = '100%';
        document.getElementById('upgrade-progress-text').textContent = 'حداکثر';
        document.getElementById('upgrade-label').textContent = 'حداکثر سطح';
    }

    const miner = document.getElementById('miner');
    const progressSection = document.getElementById('mining-progress');
    const estSection = document.getElementById('est-points');
    const btnStart = document.getElementById('btn-start');
    const btnCollect = document.getElementById('btn-collect');
    const idleMsg = document.getElementById('idle-message');
    const limitMsg = document.getElementById('sessions-limit');

    miner.classList.remove('idle', 'active');
    progressSection.classList.add('hidden');
    estSection.classList.add('hidden');
    btnStart.classList.add('hidden');
    btnCollect.classList.add('hidden');
    idleMsg.classList.add('hidden');
    limitMsg.classList.add('hidden');

    if (userState.state === 'idle') {
        if (userState.sessions_today >= userState.max_sessions) {
            miner.classList.add('idle');
            limitMsg.classList.remove('hidden');
            btnStart.classList.remove('hidden');
            btnStart.disabled = true;
            btnStart.querySelector('span:last-child').textContent = 'سقف روزانه پر شد';
        } else {
            miner.classList.add('idle');
            idleMsg.classList.remove('hidden');
            btnStart.classList.remove('hidden');
            btnStart.disabled = false;
            btnStart.querySelector('span:last-child').textContent = 'شروع ماینینگ';
        }
    } else if (userState.state === 'mining') {
        miner.classList.add('active');
        progressSection.classList.remove('hidden');
        startCountdown();
        updateCountdown();
    } else if (userState.state === 'ready') {
        miner.classList.add('idle');
        document.getElementById('est-value-num').textContent = fa(userState.est_points);
        estSection.classList.remove('hidden');
        btnCollect.classList.remove('hidden');
    }
}

function updateCountdown() {
    if (!userState.mining_end) return;
    const now = Date.now() / 1000;
    const remaining = Math.max(0, userState.mining_end - now);
    const total = userState.mining_end - userState.mining_start;
    const progress = total > 0 ? ((total - remaining) / total) * 100 : 0;

    document.getElementById('mining-fill').style.width = progress + '%';

    const hours = Math.floor(remaining / 3600);
    const minutes = Math.floor((remaining % 3600) / 60);
    const seconds = Math.floor(remaining % 60);

    let timeText = '';
    if (hours > 0) timeText = `${fa(hours)} ساعت و ${fa(minutes)} دقیقه`;
    else if (minutes > 0) timeText = `${fa(minutes)} دقیقه و ${fa(seconds)} ثانیه`;
    else timeText = `${fa(seconds)} ثانیه`;

    document.getElementById('time-remaining').textContent = timeText;

    if (remaining <= 0) {
        userState.state = 'ready';
        stopCountdown();
        updateUI();
        showToast('✅ جلسه تمام شد! می‌تونی جمع کنی', 'success');
        tg.HapticFeedback?.notificationOccurred('success');
    }
}

function startCountdown() {
    stopCountdown();
    countdownInterval = setInterval(updateCountdown, 1000);
}

function stopCountdown() {
    if (countdownInterval) {
        clearInterval(countdownInterval);
        countdownInterval = null;
    }
}

async function handleStart() {
    tg.HapticFeedback?.impactOccurred('medium');
    const btn = document.getElementById('btn-start');
    btn.disabled = true;

    const result = await api('/api/start');

    if (result.error) {
        if (result.error === 'bot_disabled') {
            showToast('🛠 ربات موقتاً در حال تعمیر است', 'info');
            await refreshUser();
            checkBotStatus();
            btn.disabled = false;
            return;
        }
        showToast('❌ ' + errorMessage(result.error), 'error');
        btn.disabled = false;
        return;
    }

    userState.state = 'mining';
    userState.mining_start = result.mining_start;
    userState.mining_end = result.mining_end;
    userState.sessions_today = result.sessions_today;

    showToast('⛏️ ماینینگ شروع شد!', 'success');
    updateUI();
}

async function handleCollect() {
    tg.HapticFeedback?.notificationOccurred('success');
    const btn = document.getElementById('btn-collect');
    btn.disabled = true;

    const result = await api('/api/collect');

    if (result.error) {
        if (result.error === 'bot_disabled') {
            showToast('🛠 ربات موقتاً در حال تعمیر است', 'info');
            await refreshUser();
            checkBotStatus();
            btn.disabled = false;
            return;
        }
        showToast('❌ ' + errorMessage(result.error), 'error');
        btn.disabled = false;
        return;
    }

    const earned = result.points_earned;
    userState.points = result.total_points;
    userState.state = 'idle';
    userState.mining_start = null;
    userState.mining_end = null;

    celebrateCollect(earned);
    showToast(`🎉 +${fa(earned)} امتیاز!`, 'success');
    updateUI();
}

async function handleUpgrade() {
    if (!userState.upgrade_cost) {
        showToast('👑 به حداکثر سطح رسیدی!', 'info');
        return;
    }
    if (userState.points < userState.upgrade_cost) {
        const need = userState.upgrade_cost - userState.points;
        showToast(`❌ ${fa(need)} امتیاز دیگر نیاز داری`, 'error');
        return;
    }

    tg.HapticFeedback?.impactOccurred('medium');
    const result = await api('/api/upgrade');

    if (result.error) {
        if (result.error === 'bot_disabled') {
            showToast('🛠 ربات موقتاً در حال تعمیر است', 'info');
            await refreshUser();
            checkBotStatus();
            return;
        }
        showToast('❌ ' + errorMessage(result.error), 'error');
        return;
    }

    userState.mining_level = result.new_level;
    userState.points = result.points;

    showToast(`⬆️ به L${fa(result.new_level)} ارتقا یافتی!`, 'success');
    tg.HapticFeedback?.notificationOccurred('success');

    await refreshUser();
    updateUI();
}

function celebrateCollect(points) {
    const el = document.createElement('div');
    el.className = 'floating-reward';
    el.textContent = `+${fa(points)}`;
    el.style.left = '50%';
    el.style.top = '45%';
    document.body.appendChild(el);
    setTimeout(() => el.remove(), 2500);

    document.body.classList.add('shake');
    setTimeout(() => document.body.classList.remove('shake'), 500);

    for (let i = 0; i < 40; i++) {
        spawnConfetti(i);
    }
}

function spawnConfetti(idx) {
    const colors = ['#ffd700', '#00ff88', '#00d4ff', '#9d4edd', '#ff4757'];
    const el = document.createElement('div');
    el.className = 'confetti';
    el.style.left = Math.random() * 100 + '%';
    el.style.top = '30%';
    el.style.background = colors[idx % colors.length];
    el.style.animationDelay = (Math.random() * 0.4) + 's';
    el.style.animationDuration = (2 + Math.random()) + 's';
    el.style.borderRadius = Math.random() > 0.5 ? '50%' : '2px';
    document.body.appendChild(el);
    setTimeout(() => el.remove(), 3000);
}

function spawnSparkles(cx, cy) {
    const container = document.getElementById('sparkles');
    for (let i = 0; i < 6; i++) {
        const s = document.createElement('div');
        s.className = 'sparkle';
        s.style.left = (cx + Math.random() * 40 - 20) + 'px';
        s.style.top = (cy + Math.random() * 40 - 20) + 'px';
        const angle = Math.random() * Math.PI * 2;
        const dist = 30 + Math.random() * 40;
        s.style.setProperty('--tx', Math.cos(angle) * dist + 'px');
        s.style.setProperty('--ty', Math.sin(angle) * dist + 'px');
        container.appendChild(s);
        setTimeout(() => s.remove(), 1000);
    }
}

function showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.textContent = message;
    container.appendChild(toast);
    requestAnimationFrame(() => toast.classList.add('show'));
    setTimeout(() => {
        toast.classList.remove('show');
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}

function errorMessage(code) {
    const messages = {
        'already_mining': 'در حال ماینینگ هستید',
        'collect_first': 'اول جلسه فعلی رو جمع‌آوری کن',
        'daily_limit': 'سقف جلسات امروز پر شده',
        'insufficient': 'امتیاز کافی ندارید',
        'max_level': 'به حداکثر سطح رسیدی',
        'not_finished': 'هنوز جلسه تموم نشده',
        'no_session': 'جلسه‌ای وجود نداره',
        'unauthorized': 'خطای احراز هویت',
        'user_not_found': 'کاربر پیدا نشد',
        'network': 'خطای شبکه',
        'bot_disabled': 'ربات موقتاً خاموش است',
        'forbidden': 'دسترسی ندارید',
    };
    return messages[code] || code;
}

async function refreshUser() {
    const data = await api('/api/user');
    if (data.error) return false;
    userState = { ...userState, ...data };
    return true;
}

// ============ ADMIN & MAINTENANCE ============
function checkBotStatus() {
    if (userState.bot_enabled === false && !userState.is_admin) {
        showMaintenance();
    } else {
        hideMaintenance();
    }
    updateAdminButton();
}

function showMaintenance() {
    document.getElementById('maintenance-screen').classList.remove('hidden');
}

function hideMaintenance() {
    document.getElementById('maintenance-screen').classList.add('hidden');
}

function updateAdminButton() {
    const btn = document.getElementById('admin-btn');
    if (userState.is_admin) {
        btn.classList.remove('hidden');
    } else {
        btn.classList.add('hidden');
    }
}

function openAdminModal() {
    document.getElementById('admin-modal').classList.remove('hidden');
    updateAdminModal();
}

function closeAdminModal() {
    document.getElementById('admin-modal').classList.add('hidden');
}

function updateAdminModal() {
    const statusEl = document.getElementById('admin-bot-status');
    const btnEl = document.getElementById('admin-toggle-btn');

    if (userState.bot_enabled) {
        statusEl.className = 'admin-status on';
        statusEl.textContent = '✅ ربات روشن است';
        btnEl.className = 'admin-toggle-btn off';
        btnEl.textContent = '🔴 خاموش کردن ربات';
    } else {
        statusEl.className = 'admin-status off';
        statusEl.textContent = '🔴 ربات خاموش است';
        btnEl.className = 'admin-toggle-btn on';
        btnEl.textContent = '🟢 روشن کردن ربات';
    }
}

async function handleToggleBot() {
    const btn = document.getElementById('admin-toggle-btn');
    const newState = !userState.bot_enabled;
    btn.disabled = true;
    btn.textContent = '⏳ در حال اعمال...';

    const result = await api('/api/admin/toggle_bot', { enabled: newState });

    if (result.error) {
        showToast('❌ ' + errorMessage(result.error), 'error');
        btn.disabled = false;
        updateAdminModal();
        return;
    }

    userState.bot_enabled = result.enabled;
    updateAdminModal();

    if (result.enabled) {
        showToast('🟢 ربات روشن شد', 'success');
    } else {
        showToast('🔴 ربات خاموش شد - همه متوقف شدند', 'info');
    }

    tg.HapticFeedback?.notificationOccurred('success');
    btn.disabled = false;
}

async function retryAfterMaintenance() {
    tg.HapticFeedback?.impactOccurred('light');
    const ok = await refreshUser();
    if (ok) {
        checkBotStatus();
        updateUI();
        if (userState.bot_enabled) {
            showToast('✅ ربات دوباره فعال شد', 'success');
        }
    }
}

// ============ INIT ============
async function init() {
    if (tgUser.first_name) {
        document.getElementById('user-name').textContent = tgUser.first_name;
    }

    const ok = await refreshUser();
    if (!ok) {
        document.getElementById('loading').innerHTML =
            '<div class="error-text">❌ خطا در بارگذاری<br>لطفاً دوباره باز کن</div>';
        return;
    }

    document.getElementById('loading').classList.add('hidden');
    updateUI();
    checkBotStatus();

    // Regular buttons
    document.getElementById('btn-start').addEventListener('click', handleStart);
    document.getElementById('btn-collect').addEventListener('click', handleCollect);
    document.getElementById('btn-upgrade').addEventListener('click', handleUpgrade);

    // Admin buttons
    document.getElementById('admin-btn').addEventListener('click', openAdminModal);
    document.getElementById('admin-close-btn').addEventListener('click', closeAdminModal);
    document.getElementById('admin-toggle-btn').addEventListener('click', handleToggleBot);

    // Maintenance retry
    document.getElementById('maintenance-retry').addEventListener('click', retryAfterMaintenance);

    // Click outside modal to close
    document.getElementById('admin-modal').addEventListener('click', (e) => {
        if (e.target.id === 'admin-modal') closeAdminModal();
    });

    // Visibility change - refresh on return
    document.addEventListener('visibilitychange', async () => {
        if (!document.hidden) {
            await refreshUser();
            checkBotStatus();
            updateUI();
        }
    });

    // Polling every 30s
    pollingInterval = setInterval(async () => {
        if (document.hidden) return;
        const ok = await refreshUser();
        if (ok) {
            checkBotStatus();
            if (userState.state !== 'mining') {
                updateUI();
            }
        }
    }, 30000);

    // Sparkles while mining
    setInterval(() => {
        if (userState.state === 'mining' && userState.bot_enabled) {
            const miner = document.getElementById('miner');
            const rect = miner.getBoundingClientRect();
            spawnSparkles(
                rect.left + rect.width / 2 + (Math.random() - 0.5) * 80,
                rect.top + rect.height / 2 + (Math.random() - 0.5) * 80
            );
        }
    }, 500);
}

init();
