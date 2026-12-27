(() => {
    "use strict";

    const tg = window.Telegram?.WebApp;

    if (tg) {
        tg.ready();
        tg.expand();

        try {
            tg.setHeaderColor("#050b1c");
            tg.setBackgroundColor("#050b1c");
        } catch (e) {}
    }

    const $ = id => document.getElementById(id);

    const state = {
        user: null,
        tab: "mine",
        rankType: "normal",
        timer: null,
        busy: false
    };

    const initData = tg?.initData || "";

    const fmt = n =>
        Number(n || 0).toLocaleString("fa-IR");

    const show = (id, yes = true) =>
        $(id)?.classList.toggle("hidden", !yes);

    function toast(message) {
        const el = document.createElement("div");

        el.className = "toast";
        el.textContent = message;

        $("toast-container").appendChild(el);

        setTimeout(() => el.remove(), 3200);
    }

    async function api(path, extra = {}) {
        const res = await fetch(path, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                initData,
                ...extra
            })
        });

        let data = {};

        try {
            data = await res.json();
        } catch (e) {}

        if (!res.ok) {
            const map = {
                unauthorized: "اعتبار ورود تلگرام تأیید نشد.",
                user_not_found: "حساب کاربری پیدا نشد.",
                bot_disabled: "ربات موقتاً غیرفعال است.",
                already_mining: "یک جلسه ماینینگ در حال اجراست.",
                collect_first: "ابتدا پاداش جلسه قبلی را جمع‌آوری کن.",
                daily_limit: "سقف جلسات امروز تکمیل شده است.",
                not_finished: "هنوز زمان ماینینگ تمام نشده است.",
                insufficient: "امتیاز کافی نیست.",
                max_level: "به بالاترین سطح رسیده‌ای.",
                no_boxes_left: "صندوق روزانه دیگری باقی نمانده است.",
                invalid_wallet: "آدرس ولت معتبر نیست."
            };

            throw new Error(
                map[data.error] ||
                data.error ||
                "خطا در ارتباط با سرور"
            );
        }

        return data;
    }

    function setText(id, value) {
        if ($(id)) {
            $(id).textContent = value;
        }
    }

    function switchTab(tab) {
        state.tab = tab;

        document.querySelectorAll(".tab-page").forEach(x => {
            x.classList.toggle(
                "active",
                x.id === "tab-" + tab
            );
        });

        document.querySelectorAll(".bottom-nav button").forEach(x => {
            x.classList.toggle(
                "active",
                x.dataset.tab === tab
            );
        });

        if (tab === "upgrade") loadUpgrade();
        if (tab === "rewards") loadRewards();
        if (tab === "rank") loadRank();
        if (tab === "profile") loadProfile();
    }

    document.querySelectorAll(".bottom-nav button").forEach(b => {
        b.addEventListener("click", () => {
            switchTab(b.dataset.tab);
        });
    });

    async function refreshUser() {
        const u = await api("/api/user");

        state.user = u;

        setText("user-name", u.first_name || "کاربر");
        setText("level-num", u.mining_level);
        setText("balance", fmt(u.points));

        setText(
            "balance-ton",
            (
                Number(u.points || 0) /
                Number(u.points_per_ton || 8000)
            ).toFixed(4) + " TON"
        );

        setText("rate-value", fmt(u.rate));

        setText(
            "sessions-text",
            `${fmt(u.sessions_today)}/${fmt(u.max_sessions)}`
        );

        setText("streak-value", fmt(u.streak_days));
        setText("est-value-num", fmt(u.est_points));

        setText(
            "sessions-limit-label",
            `${u.max_sessions} جلسه`
        );

        const pct = u.upgrade_cost
            ? Math.min(
                100,
                Math.floor((u.points / u.upgrade_cost) * 100)
            )
            : 100;

        setText("upgrade-progress-text", pct + "%");

        if ($("level-bar")) {
            $("level-bar").style.width = pct + "%";
        }

        const mining = u.state === "mining";
        const ready = u.state === "ready";

        const limit =
            u.sessions_today >= u.max_sessions &&
            !mining &&
            !ready;

        show("btn-start", !mining && !ready && !limit);
        show("btn-collect", ready);
        show("idle-message", !mining && !ready && !limit);
        show("sessions-limit", limit);
        show("mining-progress", mining);

        setText(
            "scene-caption",
            mining
                ? "⚒ دستگاه در حال استخراج است"
                : ready
                    ? "✦ پاداش آماده جمع‌آوری"
                    : "⛏ آماده استخراج"
        );

        setText(
            "mining-state-label",
            mining
                ? "ماینینگ در حال انجام است"
                : ready
                    ? "جلسه به پایان رسیده"
                    : "ماینر آماده شروع است"
        );

        show("admin-btn", !!u.is_admin);

        if (!u.bot_enabled && !u.is_admin) {
            show("maintenance-screen", true);
        } else {
            show("maintenance-screen", false);
        }

        if (mining) {
            startTimer(u.mining_start, u.mining_end);
        } else {
            clearInterval(state.timer);

            setText(
                "time-remaining",
                ready ? "آماده جمع‌آوری" : "04:00:00"
            );

            setText(
                "mining-percent",
                ready ? "100%" : "0%"
            );

            if ($("mining-fill")) {
                $("mining-fill").style.width =
                    ready ? "100%" : "0%";
            }
        }
    }

    function startTimer(start, end) {
        clearInterval(state.timer);

        const total = Math.max(1, end - start);

        const tick = () => {
            const left = Math.max(
                0,
                end - Date.now() / 1000
            );

            const elapsed = total - left;

            const p = Math.min(
                100,
                elapsed / total * 100
            );

            const h = Math.floor(left / 3600);
            const m = Math.floor(left % 3600 / 60);
            const s = Math.floor(left % 60);

            setText(
                "time-remaining",
                [h, m, s]
                    .map(x => String(x).padStart(2, "0"))
                    .join(":")
            );

            setText(
                "mining-percent",
                Math.floor(p) + "%"
            );

            if ($("mining-fill")) {
                $("mining-fill").style.width = p + "%";
            }

            if (left <= 0) {
                clearInterval(state.timer);

                refreshUser().catch(e => {
                    toast(e.message);
                });
            }
        };

        tick();

        state.timer = setInterval(tick, 1000);
    }

    $("btn-start").addEventListener("click", async () => {
        try {
            const r = await api("/api/start");

            toast("ماینینگ شروع شد!");

            await refreshUser();
        } catch (e) {
            toast(e.message);
        }
    });

    $("btn-collect").addEventListener("click", async () => {
        try {
            const r = await api("/api/collect");

            toast(
                ` ${fmt(r.points_earned)} امتیاز دریافت کردی`
            );

            await refreshUser();
        } catch (e) {
            toast(e.message);
        }
    });

    async function loadUpgrade() {
        try {
            const u = state.user || await api("/api/user");

            const box = $("upgrade-card-section");

            box.innerHTML = "";

            if (u.upgrade_cost) {
                box.innerHTML = `
                    <div class="card">
                        <h3>🚀 ارتقای سطح ماینر</h3>

                        <p>
                            با ارتقا، سرعت استخراجت افزایش پیدا می‌کند.
                        </p>

                        <div class="card-row">
                            <span>
                                سطح بعدی:
                                <b>${u.mining_level + 1}</b>
                            </span>

                            <span class="price">
                                ${fmt(u.upgrade_cost)} امتیاز
                            </span>
                        </div>

                        <p>
                            سرعت پایه بعدی:
                            ${fmt(u.upgrade_next_rate)}
                            امتیاز در ساعت
                        </p>

                        <button
                            class="small-btn"
                            id="upgrade-buy"
                            ${u.points < u.upgrade_cost ? "disabled" : ""}
                        >
                            ارتقای ماینر
                        </button>
                    </div>
                `;

                $("upgrade-buy").onclick = async () => {
                    try {
                        await api("/api/upgrade");

                        toast("سطح ماینر ارتقا یافت");

                        await refreshUser();

                        loadUpgrade();
                    } catch (e) {
                        toast(e.message);
                    }
                };
            } else {
                box.innerHTML = `
                    <div class="card">
                        <h3>👑 بالاترین سطح</h3>

                        <p>
                            ماینر تو به حداکثر سطح رسیده است.
                        </p>
                    </div>
                `;
            }

            const eq = await api("/api/equipment");

            $("equipment-list").innerHTML =
                eq.items.map(x => `
                    <div class="card">
                        <div class="card-row">
                            <h3>${x.emoji} ${x.name}</h3>

                            <b class="price">
                                +${x.bonus}%
                            </b>
                        </div>

                        <p>
                            افزایش دائمی سرعت استخراج
                        </p>

                        <div class="card-row">
                            <span class="price">
                                ${fmt(x.price)} امتیاز
                            </span>

                            <button
                                class="small-btn eq-buy"
                                data-id="${x.id}"
                                ${x.owned || !x.can_afford ? "disabled" : ""}
                            >
                                ${x.owned ? "خریداری شده" : "خرید تجهیزات"}
                            </button>
                        </div>
                    </div>
                `).join("");

            document.querySelectorAll(".eq-buy").forEach(b => {
                b.onclick = async () => {
                    try {
                        await api("/api/equipment/buy", {
                            equipment_id: b.dataset.id
                        });

                        toast("تجهیزات با موفقیت خریداری شد");

                        await refreshUser();

                        loadUpgrade();
                    } catch (e) {
                        toast(e.message);
                    }
                };
            });

        } catch (e) {
            $("upgrade-card-section").innerHTML = `
                <div class="card">${e.message}</div>
            `;
        }
    }

    async function loadRewards() {
        try {
            const [box, missions] = await Promise.all([
                api("/api/luckybox"),
                api("/api/missions")
            ]);

            $("luckybox-section").innerHTML = `
                <div class="card">
                    <h3>🎁 صندوق شانس روزانه</h3>

                    <p>
                        با باز کردن صندوق، امتیاز تصادفی دریافت می‌کنی.
                    </p>

                    <div class="card-row">
                        <span>
                            صندوق‌های استفاده‌شده:
                            ${box.boxes_today}/${box.max_boxes}
                        </span>

                        <b class="price">
                            ۳۰ تا ۸۰۰ امتیاز
                        </b>
                    </div>

                    <button
                        class="small-btn"
                        id="open-box"
                        ${!box.can_open ? "disabled" : ""}
                    >
                        باز کردن صندوق
                    </button>
                </div>
            `;

            $("open-box").onclick = async () => {
                try {
                    const r = await api("/api/luckybox/open");

                    toast(
                        `🎉 ${fmt(r.reward)} امتیاز برنده شدی`
                    );

                    await refreshUser();

                    loadRewards();
                } catch (e) {
                    toast(e.message);
                }
            };

            $("missions-list").innerHTML =
                missions.missions.map(m => `
                    <div class="card card-row">
                        <div>
                            <h3>${m.emoji} ${m.name}</h3>

                            <p>
                                پاداش:
                                ${fmt(m.reward)} امتیاز
                            </p>
                        </div>

                        <b>
                            ${m.done ? "✅ انجام شد" : "⏳ در انتظار"}
                        </b>
                    </div>
                `).join("") +

                (
                    missions.all_done
                        ? `
                            <div class="card">
                                🏆 همه مأموریت‌ها تکمیل شد؛
                                ۲۰۰ امتیاز جایزه گرفتی.
                            </div>
                        `
                        : ""
                );

        } catch (e) {
            $("luckybox-section").innerHTML = `
                <div class="card">${e.message}</div>
            `;
        }
    }

    async function loadRank() {
        try {
            const [r, ref] = await Promise.all([
                api("/api/leaderboard"),
                api("/api/referral")
            ]);

            const list = r[state.rankType] || [];

            $("lb-list").innerHTML = list.length
                ? list.map(x => `
                    <div class="rank-row">
                        <div class="rank-no">
                            ${x.rank}
                        </div>

                        <div class="rank-name">
                            ${x.name}
                            ${x.is_me ? " (شما)" : ""}
                            ${x.tier_emoji || ""}
                        </div>

                        <div class="rank-points">
                            ${fmt(x.points)} امتیاز
                        </div>
                    </div>
                `).join("")
                : `
                    <div class="card">
                        هنوز اطلاعاتی برای رتبه‌بندی ثبت نشده است.
                    </div>
                `;

            $("referral-section").innerHTML = `
                <div class="card">
                    <h3>لینک دعوت اختصاصی</h3>

                    <p>
                        با دعوت دوستان، طبق قوانین ربات امتیاز دریافت کن.
                    </p>

                    <div class="card-row">
                        <span>
                            دعوت‌شده‌ها:
                            ${fmt(ref.total_refs)}
                        </span>

                        <span>
                            امروز:
                            ${fmt(ref.refs_today)}/${ref.daily_limit}
                        </span>
                    </div>

                    <input
                        class="input"
                        id="ref-link"
                        readonly
                        value="${ref.ref_link || "لینک در دسترس نیست"}"
                    >

                    <button
                        class="small-btn"
                        id="copy-ref"
                    >
                        کپی لینک دعوت
                    </button>
                </div>
            `;

            $("copy-ref").onclick = async () => {
                try {
                    await navigator.clipboard.writeText(
                        ref.ref_link
                    );

                    toast("لینک کپی شد");
                } catch (e) {
                    $("ref-link").select();

                    document.execCommand("copy");

                    toast("لینک کپی شد");
                }
            };

        } catch (e) {
            $("lb-list").innerHTML = `
                <div class="card">${e.message}</div>
            `;
        }
    }

    document.querySelectorAll(".lb-tab").forEach(b => {
        b.addEventListener("click", () => {
            state.rankType = b.dataset.type;

            document.querySelectorAll(".lb-tab").forEach(x => {
                x.classList.toggle("active", x === b);
            });

            loadRank();
        });
    });

    async function loadProfile() {
        try {
            const u = await api("/api/user");

            const ach = u.achievements || [];

            $("profile-section").innerHTML = `
                <div class="card">
                    <h3>👤 ${u.first_name || "کاربر"}</h3>

                    <p>
                        شناسه: ${u.user_id}
                    </p>

                    <div class="card-row">
                        <span>سطح ماینر</span>
                        <b>${u.mining_level}</b>
                    </div>

                    <div class="card-row">
                        <span>موجودی امتیاز</span>
                        <b class="price">
                            ${fmt(u.points)}
                        </b>
                    </div>

                    <div class="card-row">
                        <span>کل جلسات</span>
                        <b>${fmt(u.total_sessions)}</b>
                    </div>

                    <div class="card-row">
                        <span>کل امتیاز استخراج‌شده</span>
                        <b>${fmt(u.total_mined)}</b>
                    </div>

                    <div class="card-row">
                        <span>تجهیزات</span>
                        <b>${u.equipment_count}</b>
                    </div>

                    <div class="card-row">
                        <span>وضعیت VIP</span>
                        <b>
                            ${
                                u.vip_info
                                    ? u.vip_info.emoji + " " + u.vip_info.name
                                    : "ندارد"
                            }
                        </b>
                    </div>

                    ${
                        u.vip_info
                            ? `
                                <p>
                                    اعتبار باقی‌مانده:
                                    ${u.vip_info.expires_in_days}
                                    روز
                                </p>
                            `
                            : ""
                    }

                    <button
                        class="small-btn"
                        id="withdraw-open"
                    >
                        درخواست برداشت TON
                    </button>
                </div>

                <div class="card">
                    <h3>🏅 دستاوردها</h3>

                    <div class="stack">
                        ${
                            ach.map(a => `
                                <div class="card-row">
                                    <span>
                                        ${a.emoji} ${a.name}
                                    </span>

                                    <b>
                                        ${a.owned ? "✅" : "🔒"}
                                    </b>
                                </div>
                            `).join("")
                        }
                    </div>
                </div>
            `;

            $("withdraw-open").onclick = () => {
                show("withdraw-modal", true);

                $("withdraw-wallet").value = "";

                show("withdraw-error", false);
            };

        } catch (e) {
            $("profile-section").innerHTML = `
                <div class="card">${e.message}</div>
            `;
        }
    }

    $("withdraw-close-btn").onclick = () => {
        show("withdraw-modal", false);
    };

    $("withdraw-submit").onclick = async () => {
        const wallet = $("withdraw-wallet").value.trim();

        try {
            await api("/api/withdraw", {
                wallet
            });

            show("withdraw-modal", false);

            toast(
                "درخواست برداشت ثبت شد و در انتظار بررسی است."
            );

            await refreshUser();

        } catch (e) {
            setText("withdraw-error", e.message);

            show("withdraw-error", true);
        }
    };

    $("admin-btn").onclick = () => {
        show("admin-modal", true);
    };

    $("admin-close-btn").onclick = () => {
        show("admin-modal", false);
    };

    async function updateAdminModal() {
        const enabled =
            state.user?.bot_enabled !== false;

        setText(
            "admin-bot-status",
            enabled
                ? "✅ ربات روشن است"
                : "🔴 ربات خاموش است"
        );

        setText(
            "admin-toggle-btn",
            enabled
                ? "🔴 خاموش کردن ربات"
                : "🟢 روشن کردن ربات"
        );
    }

    $("admin-btn").addEventListener(
        "click",
        updateAdminModal
    );

    $("admin-toggle-btn").onclick = async () => {
        try {
            const enabled =
                state.user?.bot_enabled === false;

            await api("/api/admin/toggle_bot", {
                enabled
            });

            toast(
                enabled
                    ? "ربات روشن شد"
                    : "ربات خاموش شد"
            );

            await refreshUser();

            updateAdminModal();

        } catch (e) {
            toast(e.message);
        }
    };

    $("maintenance-retry").onclick = async () => {
        try {
            await refreshUser();
        } catch (e) {
            toast(e.message);
        }
    };

    async function init() {
        if (!initData) {
            $("loading").innerHTML = `
                <p>
                    برای استفاده، مینی‌اپ را از داخل تلگرام باز کن.
                </p>
            `;

            return;
        }

        try {
            await refreshUser();

            show("loading", false);

        } catch (e) {
            $("loading").innerHTML = `
                <p>${e.message}</p>
            `;
        }
    }

    init();

})();
