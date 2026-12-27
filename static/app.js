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
    upgrade_next_rate: null,
    points_per_ton: 8000,
    min_withdrawal: 800,
    session_hours: 4,
    is_admin: false,
    bot_enabled: true,
    streak_days: 0,
    total_sessions: 0,
    total_mined: 0,
    equipment_count: 0,
    mgram_tasks_count: 0,
    achievements: [],
    referral_count: 0,
    refs_today: 0,
    daily_referral_limit: 50,
    vip_info: null,
};

let currentTab = 'mine';
let countdownInterval = null;
let pollingInterval = null;
let currentLbType = 'normal';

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

// ==================== HEADER UPDATE ====================
function updateHeader() {
    document.getElementById('balance').textContent = fa(userState.points);
    const tonVal = userState.points / userState.points_per_ton;
    document.getElementById('balance-ton').textContent = tonVal.toFixed(4) + ' TON';
    document.getElementById('level-num').textContent = fa(userState.mining_level);
}

// ==================== MINE TAB ====================
function updateMineUI() {
    document.getElementById('rate-value').textContent = fa(Math.round(userState.rate));
    document.getElementById('sessions-text').textContent =
        `${fa(userState.sessions_today)}/${fa(userState.max_sessions)}`;
    const sessionsPct = userState.max_sessions > 0
        ? (userState.sessions_today / userState.max_sessions) * 100 : 0;
    document.getElementById('sessions-bar').style.width = Math.min(100, sessionsPct) + '%';

    if (userState.upgrade_cost) {
        const pct = Math.min(100, (userState.points / userState.upgrade_cost) * 100);
        document.getElementById('level-bar').style.width = pct + '%';
        document.getElementById('upgrade-progress-text').textContent =
            Math.min(100, Math.round(pct)) + '٪';
    } else {
        document.getElementById('level-bar').style.width = '100%';
        document.getElementById('upgrade-progress-text').textContent = 'حداکثر';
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
        updateMineUI();
        updateHeader();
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
    updateMineUI();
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
    updateMineUI();
    updateHeader();
}

// ==================== UPGRADE TAB ====================
async function loadUpgradeTab() {
    renderUpgradeCard();
    loadEquipment();
}

function renderUpgradeCard() {
    const section = document.getElementById('upgrade-card-section');
    if (!userState.upgrade_cost) {
        section.innerHTML = `
            <div class="upgrade-card">
                <div class="current-level">سطح فعلی</div>
                <div class="level-big">L${fa(userState.mining_level)}</div>
                <div class="rate-now">⚡ ${fa(Math.round(userState.rate))} امتیاز/ساعت</div>
                <div class="upgrade-next">👑 به حداکثر سطح رسیدی!</div>
            </div>
        `;
        return;
    }
    const canAfford = userState.points >= userState.upgrade_cost;
    section.innerHTML = `
        <div class="upgrade-card">
            <div class="current-level">سطح فعلی</div>
            <div class="level-big">L${fa(userState.mining_level)}</div>
            <div class="rate-now">⚡ ${fa(Math.round(userState.rate))} امتیاز/ساعت</div>
            <div class="upgrade-next">🚀 بعدی: L${fa(userState.mining_level + 1)} — ${fa(userState.upgrade_next_rate || 0)} امتیاز/ساعت</div>
            <button class="upgrade-btn" id="btn-upgrade-do" ${canAfford ? '' : 'disabled'}>
                ⬆️ ارتقا به L${fa(userState.mining_level + 1)} — ${fa(userState.upgrade_cost)} امتیاز
            </button>
            ${!canAfford ? `<div style="font-size:11px;color:#ff4757;margin-top:6px;">${fa(userState.upgrade_cost - userState.points)} امتیاز دیگر نیاز داری</div>` : ''}
        </div>
    `;
    const btn = document.getElementById('btn-upgrade-do');
    if (btn) btn.addEventListener('click', handleUpgrade);
}

async function handleUpgrade() {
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
    updateHeader();
    renderUpgradeCard();
    updateMineUI();
}

async function loadEquipment() {
    const list = document.getElementById('equipment-list');
    list.innerHTML = '<div class="loading-inline">در حال بارگذاری...</div>';

    const result = await api('/api/equipment');
    if (result.error) {
        list.innerHTML = '<div class="loading-inline">خطا در بارگذاری</div>';
        return;
    }

    let html = '';
    if (result.discount > 0) {
        html += `<div style="text-align:center;font-size:12px;color:#00ff88;margin:8px 14px;">🎁 تخفیف VIP فعال: ${fa(result.discount)}٪</div>`;
    }

    for (const item of result.items) {
        let btnClass = 'equip-btn';
        let btnText = `${fa(item.price)} امتیاز`;
        let btnDisabled = '';

        if (item.owned) {
            btnClass += ' owned';
            btnText = '✅ خریداری شده';
            btnDisabled = 'disabled';
        } else if (!item.can_afford) {
            btnClass += ' cant-afford';
            btnDisabled = 'disabled';
        }

        html += `
            <div class="equip-card ${item.owned ? 'owned' : ''}">
                <div class="equip-icon">${item.emoji}</div>
                <div class="equip-info">
                    <div class="equip-name">${item.name}</div>
                    <div class="equip-bonus">+${fa(item.bonus)}% سرعت ماین</div>
                </div>
                <button class="${btnClass}" data-eq-id="${item.id}" ${btnDisabled}>${btnText}</button>
            </div>
        `;
    }

    list.innerHTML = html;
    list.querySelectorAll('.equip-btn:not(.owned):not(.cant-afford)').forEach(btn => {
        btn.addEventListener('click', () => handleBuyEquipment(btn.dataset.eqId));
    });
}

async function handleBuyEquipment(eqId) {
    tg.HapticFeedback?.impactOccurred('light');
    const result = await api('/api/equipment/buy', { equipment_id: eqId });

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

    userState.points = result.points;
    showToast(`✅ ${result.equipment_name} خریداری شد!`, 'success');
    tg.HapticFeedback?.notificationOccurred('success');

    updateHeader();
    loadEquipment();
    await refreshUser();
    renderUpgradeCard();
}

// ==================== REWARDS TAB ====================
async function loadRewardsTab() {
    loadLuckyBox();
    loadMissions();
}

async function loadLuckyBox() {
    const section = document.getElementById('luckybox-section');
    section.innerHTML = '<div class="loading-inline">در حال بارگذاری...</div>';

    const result = await api('/api/luckybox');
    if (result.error) {
        section.innerHTML = '<div class="loading-inline">خطا</div>';
        return;
    }

    const canOpen = result.can_open;
    const boxText = canOpen
        ? '🎁 آماده باز کردن'
        : '⏳ فردا دوباره بیا';

    section.innerHTML = `
        <div class="luckybox-card">
            <div class="luckybox-icon">🎁</div>
            <div class="luckybox-title">صندوق شانس روزانه</div>
            <div class="luckybox-info">
                امروز: ${fa(result.boxes_today)}/${fa(result.max_boxes)} صندوق
                <br>
                جایزه: ${fa(30)} تا ${fa(800)} امتیاز
            </div>
            <button class="luckybox-open-btn" id="lucky-open-btn" ${canOpen ? '' : 'disabled'}>
                ${boxText}
            </button>
            <div class="luckybox-reward hidden" id="luckybox-reward"></div>
        </div>
    `;

    const openBtn = document.getElementById('lucky-open-btn');
    if (openBtn && canOpen) {
        openBtn.addEventListener('click', handleOpenLuckyBox);
    }
}

async function handleOpenLuckyBox() {
    tg.HapticFeedback?.impactOccurred('medium');
    const btn = document.getElementById('lucky-open-btn');
    btn.disabled = true;
    btn.textContent = '⏳ باز کردن...';

    const result = await api('/api/luckybox/open');
    if (result.error) {
        if (result.error === 'bot_disabled') {
            showToast('🛠 ربات موقتاً در حال تعمیر است', 'info');
            await refreshUser();
            checkBotStatus();
            return;
        }
        showToast('❌ ' + errorMessage(result.error), 'error');
        btn.disabled = false;
        btn.textContent = '🎁 باز کردن';
        return;
    }

    const rewardEl = document.getElementById('luckybox-reward');
    rewardEl.classList.remove('hidden');
    rewardEl.textContent = `🎉 +${fa(result.reward)} امتیاز!`;

    userState.points = result.total_points;
    updateHeader();

    showToast(`🎁 +${fa(result.reward)} امتیاز!`, 'success');
    tg.HapticFeedback?.notificationOccurred('success');

    celebrateCollect(result.reward);
    loadLuckyBox();
}

async function loadMissions() {
    const list = document.getElementById('missions-list');
    list.innerHTML = '<div class="loading-inline">در حال بارگذاری...</div>';

    const result = await api('/api/missions');
    if (result.error) {
        list.innerHTML = '<div class="loading-inline">خطا</div>';
        return;
    }

    let html = '';
    for (const m of result.missions) {
        html += `
            <div class="mission-item ${m.done ? 'done' : ''}">
                <div class="mission-check">${m.done ? '✅' : '⬜'}</div>
                <div class="mission-info">
                    <div class="mission-name">${m.emoji} ${m.name}</div>
                    <div class="mission-reward">+${fa(m.reward)} امتیاز</div>
                </div>
            </div>
        `;
    }

    html += `
        <div class="mission-bonus ${result.all_done ? 'done' : ''}">
            ${result.all_done ? '🎉 بونوس تکمیل همه دریافت شد!' : `🎁 بونوس تکمیل همه: +${fa(result.bonus)} امتیاز`}
        </div>
    `;

    list.innerHTML = html;
}

// ==================== RANK TAB ====================
async function loadRankTab() {
    loadLeaderboard();
    loadReferral();
}

async function loadLeaderboard() {
    const list = document.getElementById('lb-list');
    list.innerHTML = '<div class="loading-inline">در حال بارگذاری...</div>';

    const result = await api('/api/leaderboard');
    if (result.error) {
        list.innerHTML = '<div class="loading-inline">خطا</div>';
        return;
    }

    const users = result[currentLbType] || [];
    if (users.length === 0) {
        list.innerHTML = '<div class="loading-inline">هنوز کسی امتیازی کسب نکرده</div>';
        return;
    }

    let html = '';
    for (const u of users) {
        const medal = u.rank === 1 ? '🥇' : u.rank === 2 ? '🥈' : u.rank === 3 ? '🥉' : `${fa(u.rank)}.`;
        const tierEmoji = u.tier_emoji || '';
        html += `
            <div class="lb-row ${u.is_me ? 'me' : ''}">
                <div class="lb-medal">${medal}</div>
                <div class="lb-name">${tierEmoji} ${u.name}</div>
                <div class="lb-points">${fa(u.points)}</div>
            </div>
        `;
    }
    list.innerHTML = html;
}

document.querySelectorAll('.lb-tab').forEach(btn => {
    btn.addEventListener('click', () => {
        document.querySelectorAll('.lb-tab').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        currentLbType = btn.dataset.type;
        loadLeaderboard();
    });
});

async function loadReferral() {
    const section = document.getElementById('referral-section');
    section.innerHTML = '<div class="loading-inline">در حال بارگذاری...</div>';

    const result = await api('/api/referral');
    if (result.error) {
        section.innerHTML = '<div class="loading-inline">خطا</div>';
        return;
    }

    section.innerHTML = `
        <div class="referral-card">
            <div class="referral-link" id="ref-link">${result.ref_link || 'لینک آماده نیست'}</div>
            <button class="referral-btn" id="btn-copy-ref">📋 کپی لینک</button>
            <button class="referral-btn" id="btn-share-ref">📤 اشتراک‌گذاری</button>
            <div class="referral-stats">
                <div class="referral-stat">
                    <div class="referral-stat-value">${fa(result.total_refs)}</div>
                    <div class="referral-stat-label">کل دعوت‌ها</div>
                </div>
                <div class="referral-stat">
                    <div class="referral-stat-value">${fa(result.refs_today)}/${fa(result.daily_limit)}</div>
                    <div class="referral-stat-label">امروز</div>
                </div>
                <div class="referral-stat">
                    <div class="referral-stat-value">+${fa(result.points_per_referral)}</div>
                    <div class="referral-stat-label">هر دعوت</div>
                </div>
            </div>
        </div>
    `;

    document.getElementById('btn-copy-ref').addEventListener('click', () => {
        if (result.ref_link) {
            navigator.clipboard.writeText(result.ref_link).then(() => {
                showToast('✅ لینک کپی شد!', 'success');
            }).catch(() => {
                showToast('❌ خطا در کپی', 'error');
            });
        }
    });

    document.getElementById('btn-share-ref').addEventListener('click', () => {
        if (result.ref_link) {
            const shareUrl = `https://t.me/share/url?url=${encodeURIComponent(result.ref_link)}&text=${encodeURIComponent('⛏️ با این لینک بیا و ماینر TON بساز!')}`;
            tg.openTelegramLink(shareUrl);
        }
    });
}

// ==================== PROFILE TAB ====================
async function loadProfileTab() {
    const section = document.getElementById('profile-section');
    section.innerHTML = '<div class="loading-inline">در حال بارگذاری...</div>';

    await refreshUser();

    let html = '';

    // Profile card
    html += `
        <div class="profile-card">
            <div class="profile-header">
                <div class="profile-avatar">⛏️</div>
                <div>
                    <div class="profile-name">${userState.first_name || 'کاربر'}</div>
                    <div class="profile-username">سطح L${fa(userState.mining_level)}</div>
                </div>
            </div>
            <div class="stats-grid">
                <div class="stat-box">
                    <div class="stat-box-value">${fa(userState.total_sessions)}</div>
                    <div class="stat-box-label">کل جلسات</div>
                </div>
                <div class="stat-box">
                    <div class="stat-box-value">${fa(userState.total_mined)}</div>
                    <div class="stat-box-label">مجموع ماین</div>
                </div>
                <div class="stat-box">
                    <div class="stat-box-value">${fa(userState.streak_days)}</div>
                    <div class="stat-box-label">استریک روز</div>
                </div>
                <div class="stat-box">
                    <div class="stat-box-value">${fa(userState.equipment_count)}</div>
                    <div class="stat-box-label">تجهیزات</div>
                </div>
                <div class="stat-box">
                    <div class="stat-box-value">${fa(userState.mgram_tasks_count)}</div>
                    <div class="stat-box-label">تسک MGRAM</div>
                </div>
                <div class="stat-box">
                    <div class="stat-box-value">${fa(userState.referral_count)}</div>
                    <div class="stat-box-label">دعوت‌ها</div>
                </div>
            </div>
        </div>
    `;

    // VIP section
    if (userState.vip_info) {
        const v = userState.vip_info;
        html += `
            <div class="vip-badge">
                <div class="vip-badge-title">${v.emoji} VIP ${v.name}</div>
                <div class="vip-badge-info">
                    ⏳ ${fa(v.expires_in_days)} روز باقی‌مانده<br>
                    ⚡ ×${v.speed_mult} سرعت ماین<br>
                    💎 +${fa(v.daily_bonus)} پاداش روزانه<br>
                    📈 ${fa(v.daily_sessions)} جلسه در روز
                </div>
            </div>
        `;
    }

    // Achievements
    html += `<div class="section-title">🏆 دستاوردها</div><div class="profile-card">`;
    for (const ach of userState.achievements || []) {
        html += `
            <div class="ach-item ${ach.owned ? 'owned' : ''}">
                <div class="ach-emoji">${ach.emoji}</div>
                <div class="ach-info">
                    <div class="ach-name">${ach.name}</div>
                    <div class="ach-desc">${ach.desc}</div>
                </div>
                <div class="ach-reward">+${fa(ach.reward)}</div>
            </div>
        `;
    }
    html += `</div>`;

    // Withdraw section
    const canWithdraw = userState.points >= userState.min_withdrawal;
    const needMore = userState.min_withdrawal - userState.points;
    html += `
        <div class="withdraw-section">
            <div class="withdraw-title">💸 درخواست برداشت</div>
            <div class="withdraw-info">
                💰 امتیاز فعلی: <b>${fa(userState.points)}</b><br>
                💎 معادل: <b>${(userState.points / userState.points_per_ton).toFixed(4)} TON</b><br>
                📌 حداقل برداشت: ${fa(userState.min_withdrawal)} امتیاز (0.1 TON)
            </div>
            <button class="withdraw-btn" id="btn-withdraw-open" ${canWithdraw ? '' : 'disabled'}>
                ${canWithdraw ? '💸 درخواست برداشت 0.1 TON' : `❌ ${fa(needMore)} امتیاز دیگر نیاز داری`}
            </button>
        </div>
    `;

    section.innerHTML = html;

    const wBtn = document.getElementById('btn-withdraw-open');
    if (wBtn && canWithdraw) {
        wBtn.addEventListener('click', openWithdrawModal);
    }
}

// ==================== WITHDRAW MODAL ====================
function openWithdrawModal() {
    document.getElementById('withdraw-modal').classList.remove('hidden');
    document.getElementById('withdraw-wallet').value = '';
    document.getElementById('withdraw-error').classList.add('hidden');
}

function closeWithdrawModal() {
    document.getElementById('withdraw-modal').classList.add('hidden');
}

async function handleWithdrawSubmit() {
    const wallet = document.getElementById('withdraw-wallet').value.trim();
    const errorEl = document.getElementById('withdraw-error');
    const btn = document.getElementById('withdraw-submit');

    errorEl.classList.add('hidden');

    if (wallet.length < 20) {
        errorEl.textContent = '❌ آدرس ولت معتبر نیست (حداقل ۲۰ کاراکتر)';
        errorEl.classList.remove('hidden');
        return;
    }

    btn.disabled = true;
    btn.textContent = '⏳ در حال ارسال...';

    const result = await api('/api/withdraw', { wallet });
    if (result.error) {
        if (result.error === 'bot_disabled') {
            errorEl.textContent = '🛠 ربات موقتاً در حال تعمیر است';
        } else if (result.error === 'invalid_wallet') {
            errorEl.textContent = '❌ آدرس ولت معتبر نیست';
        } else if (result.error === 'insufficient') {
            errorEl.textContent = '❌ امتیاز کافی ندارید';
        } else {
            errorEl.textContent = '❌ ' + errorMessage(result.error);
        }
        errorEl.classList.remove('hidden');
        btn.disabled = false;
        btn.textContent = 'تایید و ارسال درخواست';
        return;
    }

    userState.points = result.points;
    closeWithdrawModal();
    showToast('✅ درخواست ثبت شد! منتظر تایید مدیریت', 'success');
    tg.HapticFeedback?.notificationOccurred('success');
    updateHeader();
    loadProfileTab();
}

// ==================== ADMIN ====================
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
        showToast('🔴 ربات خاموش شد', 'info');
    }
    tg.HapticFeedback?.notificationOccurred('success');
    btn.disabled = false;
}

async function retryAfterMaintenance() {
    tg.HapticFeedback?.impactOccurred('light');
    const ok = await refreshUser();
    if (ok) {
        checkBotStatus();
        if (currentTab === 'mine') updateMineUI();
        updateHeader();
        if (userState.bot_enabled) {
            showToast('✅ ربات دوباره فعال شد', 'success');
        }
    }
}

// ==================== TAB SWITCHING ====================
function switchTab(tabName) {
    if (tabName === currentTab) {
        // Reload current tab
        reloadCurrentTab();
        return;
    }

    currentTab = tabName;

    document.querySelectorAll('.tab-page').forEach(p => p.classList.remove('active'));
    document.getElementById('tab-' + tabName).classList.add('active');

    document.querySelectorAll('.bottom-nav button').forEach(b => b.classList.remove('active'));
    document.querySelector(`.bottom-nav button[data-tab="${tabName}"]`).classList.add('active');

    tg.HapticFeedback?.impactOccurred('light');

    reloadCurrentTab();
}

function reloadCurrentTab() {
    if (currentTab === 'mine') {
        updateMineUI();
    } else if (currentTab === 'upgrade') {
        loadUpgradeTab();
    } else if (currentTab === 'rewards') {
        loadRewardsTab();
    } else if (currentTab === 'rank') {
        loadRankTab();
    } else if (currentTab === 'profile') {
        loadProfileTab();
    }
}

// ==================== EFFECTS ====================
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
        'already_owned': 'قبلاً خریداری شده',
        'no_boxes_left': 'سقف صندوق‌های امروز پر شده',
        'invalid_wallet': 'آدرس ولت معتبر نیست',
        'invalid': 'درخواست نامعتبر',
        'not_found': 'پیدا نشد',
    };
    return messages[code] || code;
}

async function refreshUser() {
    const data = await api('/api/user');
    if (data.error) return false;
    userState = { ...userState, ...data };
    return true;
}

// ==================== INIT ====================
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
    updateHeader();
    updateMineUI();
    checkBotStatus();

    // Bottom nav
    document.querySelectorAll('.bottom-nav button').forEach(btn => {
        btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    });

    // Mine buttons
    document.getElementById('btn-start').addEventListener('click', handleStart);
    document.getElementById('btn-collect').addEventListener('click', handleCollect);

    // Admin buttons
    document.getElementById('admin-btn').addEventListener('click', openAdminModal);
    document.getElementById('admin-close-btn').addEventListener('click', closeAdminModal);
    document.getElementById('admin-toggle-btn').addEventListener('click', handleToggleBot);

    // Withdraw modal
    document.getElementById('withdraw-close-btn').addEventListener('click', closeWithdrawModal);
    document.getElementById('withdraw-submit').addEventListener('click', handleWithdrawSubmit);

    // Maintenance retry
    document.getElementById('maintenance-retry').addEventListener('click', retryAfterMaintenance);

    // Click outside modals to close
    document.getElementById('admin-modal').addEventListener('click', (e) => {
        if (e.target.id === 'admin-modal') closeAdminModal();
    });
    document.getElementById('withdraw-modal').addEventListener('click', (e) => {
        if (e.target.id === 'withdraw-modal') closeWithdrawModal();
    });

    // Visibility change
    document.addEventListener('visibilitychange', async () => {
        if (!document.hidden) {
            await refreshUser();
            checkBotStatus();
            updateHeader();
            if (currentTab === 'mine') updateMineUI();
        }
    });

    // Polling every 30s
    pollingInterval = setInterval(async () => {
        if (document.hidden) return;
        const ok = await refreshUser();
        if (ok) {
            checkBotStatus();
            updateHeader();
            if (userState.state !== 'mining' && currentTab === 'mine') {
                updateMineUI();
            }
        }
    }, 30000);

    // Sparkles while mining
    setInterval(() => {
        if (userState.state === 'mining' && userState.bot_enabled && currentTab === 'mine') {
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
