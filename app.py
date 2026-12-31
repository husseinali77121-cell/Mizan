"""ميزان — متابعة المرتب والمصروفات والصلاة."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import logic as L
from storage import Ledger, SaveConflict, Store

st.set_page_config(page_title="ميزان", page_icon="🌙", layout="centered",
                   initial_sidebar_state="collapsed")

TZ = ZoneInfo("Africa/Cairo")
COLORS = ["#0f766e", "#f59e0b", "#3b82f6", "#ef4444", "#8b5cf6", "#10b981", "#ec4899",
          "#64748b", "#14b8a6", "#f97316", "#6366f1", "#84cc16"]
STATUS = {"good": ("#166534", "#dcfce7", "#16a34a"), "warn": ("#92400e", "#fef3c7", "#f59e0b"),
          "bad": ("#991b1b", "#fee2e2", "#dc2626"), "none": ("#334155", "#f1f5f9", "#94a3b8")}


def today() -> date:
    return datetime.now(TZ).date()


def secret(k, default=None):
    try:
        return st.secrets.get(k, default)
    except Exception:
        return default


def wide(fn, *a, **k):
    """زرار بعرض الشاشة — متوافق مع إصدارات Streamlit القديمة والجديدة."""
    try:
        return fn(*a, width="stretch", **k)
    except TypeError:
        return fn(*a, use_container_width=True, **k)


def chart(fig, key):
    fig.update_layout(margin=dict(l=8, r=8, t=30, b=8), font=dict(family="Cairo"),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    try:
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, key=key)
    except TypeError:
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False}, key=key)


# ================================================================== style
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;800&display=swap');
html, body, [class*="css"], .stMarkdown, p, label, input, textarea, button, select,
[data-testid="stMetricValue"], [data-testid="stMetricLabel"] {font-family:'Cairo',sans-serif !important;}
[data-testid="stAppViewContainer"] .block-container {direction:rtl; padding-top:4rem; max-width:760px;}
[data-testid="stMainBlockContainer"] {padding-top:4rem;}
header[data-testid="stHeader"] {background:rgba(255,255,255,.92); backdrop-filter:blur(6px);}
[data-testid="stMarkdownContainer"], .stMetric, label {text-align:right;}
.js-plotly-plot, [data-testid="stDataFrame"], [data-testid="stDataEditor"] {direction:ltr;}
.stTabs [data-baseweb="tab-list"] {gap:2px; overflow-x:auto;}
.stTabs [data-baseweb="tab"] {padding:6px 10px; font-weight:600;}
.card {border-radius:16px; padding:14px 16px; margin:6px 0 10px;}
.verdict h3 {margin:0 0 4px; font-size:1.25rem;}
.verdict p {margin:0; line-height:1.7;}
.kpis {display:grid; grid-template-columns:repeat(2,1fr); gap:8px; margin:6px 0 12px;}
.kpi {background:#f8fafc; border:1px solid #e2e8f0; border-radius:14px; padding:10px 12px;}
.kpi small {color:#64748b; display:block; font-size:.8rem;}
.kpi b {font-size:1.2rem;}
.bar {position:relative; height:16px; background:#e2e8f0; border-radius:10px; overflow:visible; margin:18px 0 4px;}
.bar .fill {height:100%; border-radius:10px;}
.bar .mark {position:absolute; top:-6px; width:3px; height:28px; background:#0f172a; border-radius:2px;}
.bar .mark span {position:absolute; top:-20px; transform:translateX(50%); right:0; font-size:.7rem; white-space:nowrap; color:#0f172a;}
.muted {color:#64748b; font-size:.85rem;}
.exp-day {font-weight:700; margin:12px 0 2px; color:#0f766e;}
.grid28 {display:grid; grid-template-columns:repeat(7,1fr); gap:5px; direction:rtl;}
.grid28 div {aspect-ratio:1; border-radius:8px; display:flex; align-items:center; justify-content:center; font-size:.75rem; color:#0f172a;}
.hero {background:linear-gradient(135deg,#0f766e,#115e59); color:#fff; border-radius:18px; padding:14px 16px; margin-bottom:10px;}
.hero b {font-size:1.05rem;} .hero small {opacity:.85;}
@media (max-width:640px){ .kpi b{font-size:1.05rem;} }
</style>
""", unsafe_allow_html=True)


# ================================================================== auth
def gate():
    pw = secret("APP_PASSWORD")
    if not pw or st.session_state.get("auth"):
        return
    tok = st.query_params.get("k")
    if tok and L.check_login_token(tok, pw):
        st.session_state.auth = True
        return
    st.markdown("<div class='hero'><b>🌙 ميزان</b><br><small>مرتبك ومصروفك وصلاتك</small></div>",
                unsafe_allow_html=True)
    with st.form("login"):
        p = st.text_input("كلمة السر", type="password")
        remember = st.checkbox("افتكرني على الجهاز ده ٣٠ يوم (احفظ الصفحة في المفضلة بعد الدخول)", value=True)
        if wide(st.form_submit_button, "دخول"):
            if p == pw:
                st.session_state.auth = True
                if remember:
                    st.query_params["k"] = L.make_login_token(pw)
                st.rerun()
            else:
                st.error("كلمة السر غلط")
    st.stop()


gate()


# ================================================================== data
def get_store() -> Store:
    if "store" not in st.session_state:
        st.session_state.store = Store(secret("GITHUB_TOKEN"), secret("GITHUB_REPO"),
                                       secret("GITHUB_BRANCH", "main"),
                                       secret("DATA_PATH", "data/data.json"),
                                       secret("DATA_KEY") or secret("APP_PASSWORD"))
    return st.session_state.store


def get_ledger() -> Ledger:
    if "ledger" not in st.session_state:
        st.session_state.pop("store", None)  # صفحة كانت مفتوحة وقت تحديث البرنامج
        st.session_state.ledger = Ledger(get_store(), L.normalize_db, L.check_loaded)
    return st.session_state.ledger


def load_db(force=False):
    if force or not get_ledger().loaded:
        try:
            get_ledger().load()
            st.session_state.pop("load_error", None)
        except Exception as e:  # noqa: BLE001
            st.session_state.load_error = str(e)
        st.session_state.db = get_ledger().view()
    return st.session_state.db


def _save(run) -> bool:
    """ينفّذ حفظ. النجاح = GitHub أكّد إنه حفظ كل حاجة، والفشل بيفضل باين فوق لحد ما يتحفظ."""
    try:
        run()
        st.session_state.pop("save_error", None)
        st.toast("✅ اتحفظ")
        return True
    except SaveConflict:
        st.session_state.save_error = "الملف اتغيّر من جهاز تاني أثناء الحفظ"
        return False
    except Exception as e:  # noqa: BLE001
        st.session_state.save_error = str(e)
        return False
    finally:
        st.session_state.db = get_ledger().view()


def apply(op, label: str) -> bool:
    """يطبّق التعديل ويحفظه في الريبو فوراً، ومعاه أي تعديل قديم لسه متحفظش.
    `label` للعرض هنا بس — مش بيتبعت لـ GitHub (رسالة الـ commit ثابتة: storage.COMMIT_MESSAGE)."""
    return _save(lambda: get_ledger().add(op, label))


def add_expense(e: dict) -> None:
    """يسجّل مصروف ويعيد رسم الصفحة كلها، علشان الأرقام والتحذير يبقوا على آخر وضع."""
    def op(d, e=e):
        if not any(x["id"] == e["id"] for x in d["expenses"]):
            d["expenses"].append(dict(e))
    if apply(op, f"مصروف {L.money(e['amount'])} على {L.cat_name(db, e['cat'])}"):
        left = L.analyze(st.session_state.db, T)["cash_left"]
        st.session_state.saved_msg = (
            f"اتسجل {L.money(e['amount'])} على {L.cat_name(db, e['cat'])} "
            f"يوم {L.ar_date(L.d_(e['date']))} — فاضل معاك {L.money(left)}")
    st.rerun()


db = load_db()
T = today()
S = db["settings"]

if get_ledger().pending:
    st.error("❌ لسه متحفظش على GitHub: " + "، ".join(lbl for lbl, _ in get_ledger().pending)
             + f". موجود في الصفحة دي بس، فما تقفلهاش ولا تكتبه تاني. ({st.session_state.get('save_error', '')})")
    if wide(st.button, "🔄 احفظ دلوقتي", key="retry_save"):
        _save(get_ledger().flush)
        st.rerun()
if st.session_state.get("load_error"):
    # ممنوع نكمّل: أي حفظ دلوقتي هيكتب ملف فاضي فوق بياناتك الحقيقية
    st.error(f"⚠️ معرفتش أقرا البيانات: {st.session_state.load_error}")
    if wide(st.button, "🔄 حاول تاني"):
        st.session_state.pop("load_error", None)
        load_db(force=True)
        st.rerun()
    st.stop()
if not get_store().remote:
    st.warning("وضع تجربة: مفيش GITHUB_TOKEN في الـ Secrets، فالبيانات بتتحفظ محلياً بس.")
elif not get_store().encrypted:
    st.warning("⚠️ ملف البيانات مش مشفّر — لو الريبو public حط DATA_KEY في الـ Secrets.")


# ================================================================== onboarding
if not S.get("salary"):
    st.markdown("<div class='hero'><b>🌙 أهلاً بيك في ميزان</b><br>"
                "<small>خطوة واحدة: قولّي مرتبك وبتقبض يوم كام.</small></div>", unsafe_allow_html=True)
    with st.form("onboard"):
        sal = st.number_input("مرتبك الشهري (ج.م)", min_value=0.0, step=500.0, format="%.0f")
        pday = st.number_input("بتقبض يوم كام في الشهر؟ (31 = آخر يوم في الشهر)", min_value=1, max_value=31, value=1)
        sav = st.number_input("عايز توفر كام كل شهر؟ (اختياري)", min_value=0.0, step=100.0, format="%.0f")
        if wide(st.form_submit_button, "ابدأ ✅"):
            if sal <= 0:
                st.error("اكتب المرتب الأول")
            else:
                def op(d, sal=sal, pday=pday, sav=sav):
                    d["settings"].update(salary=float(sal), pay_day=int(pday), savings_target=float(sav))
                    cs, _ = L.cycle_for(T, int(pday))
                    d["cycles"].setdefault(cs.isoformat(), {}).update(salary=float(sal), confirmed=True)
                apply(op, "إعداد أول مرة")
                st.rerun()
    st.stop()


# ================================================================== widgets
def verdict_card(a):
    fg, bg, _ = STATUS[a["status"]]
    st.markdown(f"<div class='card verdict' style='background:{bg};color:{fg}'>"
                f"<h3>{a['title']}</h3><p>{a['msg']}</p></div>", unsafe_allow_html=True)


def kpis(a):
    items = [("الدخل", L.money(a["income"])), ("صرفت", L.money(a["spent"])),
             ("فاضل معاك", L.money(a["cash_left"]))]
    if a["finished"]:
        items.append(("وفرت", L.money(a["income"] - a["spent"])))
    else:
        items.append(("تقدر تصرف في اليوم", L.money(a["daily_allow"])))
    html = "".join(f"<div class='kpi'><small>{k}</small><b>{v}</b></div>" for k, v in items)
    st.markdown(f"<div class='kpis'>{html}</div>", unsafe_allow_html=True)


def pace_bar(a):
    if a["spendable"] <= 0:
        return
    pct = min(100, a["spent"] / a["spendable"] * 100)
    t = a["elapsed"] / a["total_days"] * 100
    color = STATUS[a["status"]][2]
    st.markdown(
        f"<div class='bar'><div class='fill' style='width:{pct:.1f}%;background:{color};"
        f"margin-right:0;margin-left:auto'></div>"
        f"<div class='mark' style='right:{t:.1f}%'><span>النهارده</span></div></div>"
        f"<div class='muted'>صرفت {pct:.0f}% من ميزانية الصرف ({L.money(a['spendable'])}) — "
        f"وعدّى {t:.0f}% من الشهر (يوم {a['elapsed']} من {a['total_days']})</div>",
        unsafe_allow_html=True)


def donut(a, key):
    rows = [r for r in a["cats"] if r["spent"] > 0]
    if not rows:
        st.info("لسه مفيش مصروفات في الفترة دي.")
        return
    fig = go.Figure(go.Pie(labels=[r["name"] for r in rows], values=[r["spent"] for r in rows],
                           hole=0.58, sort=False, direction="clockwise",
                           marker=dict(colors=COLORS * 3), textinfo="percent",
                           hovertemplate="%{label}<br>%{value:,.0f} ج.م<extra></extra>"))
    fig.update_layout(height=300, showlegend=True, legend=dict(orientation="h", y=-0.15),
                      annotations=[dict(text=f"<b>{round(a['spent']):,}</b><br>ج.م",
                                        showarrow=False, font_size=16)])
    chart(fig, f"donut_{key}")


def cat_table(a):
    for r in a["cats"]:
        line = f"**{r['name']}** — {L.money(r['spent'])}"
        if r["spent"]:
            line += f" <span class='muted'>({r['share']:.0f}%)</span>"
        if r["fixed"]:
            line += " <span class='muted'>· ثابت</span>"
        st.markdown(line, unsafe_allow_html=True)
        if r["budget"] > 0:
            ratio = r["spent"] / r["budget"]
            st.progress(min(1.0, ratio),
                        text=("🔴 " if r["over"] else "") + f"{ratio:.0%} من ميزانيته ({L.money(r['budget'])})")


def daily_chart(a):
    if not a["daily"]:
        return
    xs = [d for d, _ in a["daily"]]
    ys = [v for _, v in a["daily"]]
    colors = ["#dc2626" if a["ideal_daily"] > 0 and v > a["ideal_daily"] * 1.5 else "#0f766e" for v in ys]
    fig = go.Figure(go.Bar(x=xs, y=ys, marker_color=colors, name="مصروف اليوم",
                           hovertemplate="%{x|%d/%m}<br>%{y:,.0f} ج.م<extra></extra>"))
    if a["ideal_daily"] > 0:
        fig.add_trace(go.Scatter(x=xs, y=[a["ideal_daily"]] * len(xs), mode="lines",
                                 name="المعدل المثالي", line=dict(color="#f59e0b", dash="dash")))
    fig.update_layout(height=260, showlegend=True, legend=dict(orientation="h", y=1.15),
                      xaxis=dict(tickformat="%d/%m"), yaxis=dict(title=None))
    chart(fig, "daily")
    st.caption("المصاريف الثابتة (إيجار/فواتير) مش داخلة في الرسم ده. العمود الأحمر = يوم صرفت فيه أكتر من مرة ونص المعدل.")


# ================================================================== tabs
tab_home, tab_add, tab_pray, tab_hist, tab_set = st.tabs(
    ["🏠 الرئيسية", "➕ مصروف", "🕌 الصلاة", "📅 الشهور", "⚙️ الإعدادات"])

A = L.analyze(db, T)
cur_key = L.cycle_key(db, A["start"])

# ------------------------------------------------------------------ home
with tab_home:
    st.markdown(f"<div class='hero'><b>{L.ar_date(T)} {T.year}</b><br>"
                f"<small>{L.hijri(T)} · الفترة: {L.cycle_label(A['start'], A['end'])}"
                f" · فاضل {A['days_left']} يوم على القبض</small></div>", unsafe_allow_html=True)

    if not A["confirmed"]:
        st.markdown("<div class='card' style='background:#ecfeff;color:#155e75'>"
                    "<b>💰 قبضت؟</b> أكّد مرتب الفترة دي (لو اتغير عدّله).</div>",
                    unsafe_allow_html=True)
        with st.form("confirm_salary"):
            sal = st.number_input("مرتب الفترة دي", min_value=0.0, step=100.0, format="%.0f",
                                  value=float(A["salary"] or S["salary"]))
            if wide(st.form_submit_button, "✅ سجّل المرتب"):
                def op(d, sal=sal, k=cur_key):
                    d["cycles"].setdefault(k, {}).update(salary=float(sal), confirmed=True)
                apply(op, f"مرتب فترة {cur_key}")
                st.rerun()

    verdict_card(A)
    kpis(A)
    pace_bar(A)
    if A["tips"]:
        st.markdown("#### 💡 ملاحظات")
        for t in A["tips"]:
            st.markdown(f"- {t}")
    st.markdown("#### صرفت على إيه؟")
    donut(A, "home")
    with st.expander("تفاصيل البنود والميزانيات", expanded=False):
        cat_table(A)
    st.markdown("#### المصروف يوم بيوم")
    daily_chart(A)

    pst = L.prayer_stats(db, T)
    st.markdown(f"<div class='card' style='background:#f0fdfa;color:#134e4a'>🕌 صلوات النهارده: "
                f"<b>{pst['today']}/5</b> · الأسبوع {pst['week_pct']:.0f}% · "
                f"🔥 {pst['streak']} يوم كامل ورا بعض</div>", unsafe_allow_html=True)

# ------------------------------------------------------------------ add expense
with tab_add:
    if st.session_state.get("saved_msg"):
        st.success(st.session_state.pop("saved_msg"))
        if two := st.session_state.pop("two_amounts", None):
            st.warning(f"كان فيه أكتر من رقم، فسجّلت {two} على إنه المبلغ. لو مش هو، احذفه من تحت واكتبه تاني.")
    cats = S["categories"]
    ids = [c["id"] for c in cats]

    st.markdown("##### ⚡ سجّل بسرعة")
    with st.form("quick", clear_on_submit=True):
        q = st.text_input("اكتب المبلغ والبند", placeholder="مثال: 150 أكل · تاكسي 60 امبارح · 300 صيدلية",
                          label_visibility="collapsed")
        if wide(st.form_submit_button, "سجّل"):
            e = L.parse_quick(q, db, T)
            if not e or e["amount"] <= 0:
                st.error("اكتب المبلغ كمان، زي: 2 كيلو تفاح 120" if any(c.isdigit() for c in q) else "اكتب رقم المبلغ")
            else:
                if L.quick_amounts(q)[1]:
                    st.session_state.two_amounts = L.money(e["amount"])
                e["ts"] = datetime.now(TZ).isoformat(timespec="seconds")
                add_expense(e)

    st.markdown("##### 📝 أو بالتفصيل")
    with st.form("add_exp", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            amount = st.number_input("المبلغ", min_value=0.0, step=5.0, format="%.0f",
                                     value=None, placeholder="0")
        with c2:
            when = st.date_input("اليوم", value=T, format="DD/MM/YYYY")
        cat = st.selectbox("البند", ids, format_func=lambda i: L.cat_name(db, i))
        note = st.text_input("ملاحظة (اختياري)")
        if wide(st.form_submit_button, "➕ سجّل المصروف", type="primary"):
            if not amount or amount <= 0:
                st.error("اكتب المبلغ")
            else:
                e = {"id": L.new_id(), "amount": float(amount), "cat": cat,
                     "date": when.isoformat(), "note": note.strip(),
                     "ts": datetime.now(TZ).isoformat(timespec="seconds")}
                add_expense(e)

    with st.expander("💵 دخل إضافي في الفترة دي (مكافأة، شغل جانبي...)"):
        rec = db["cycles"].get(cur_key, {})
        for x in rec.get("extras", []):
            cc1, cc2 = st.columns([5, 1])
            cc1.markdown(f"{L.money(x['amount'])} — {x.get('note') or ''} "
                         f"<span class='muted'>{L.ar_date(L.d_(x['date']))}</span>",
                         unsafe_allow_html=True)
            if cc2.button("🗑", key=f"delx_{x['id']}"):
                def op(d, xid=x["id"], k=cur_key):
                    r = d["cycles"].setdefault(k, {})
                    r["extras"] = [y for y in r.get("extras", []) if y["id"] != xid]
                apply(op, "حذف دخل إضافي")
                st.rerun()
        with st.form("extra", clear_on_submit=True):
            xa = st.number_input("المبلغ", min_value=0.0, step=50.0, format="%.0f", value=None,
                                 key="xa", placeholder="0")
            xn = st.text_input("من إيه؟", key="xn")
            if wide(st.form_submit_button, "➕ أضف الدخل"):
                if xa and xa > 0:
                    x = {"id": L.new_id(), "amount": float(xa), "note": xn.strip(), "date": T.isoformat()}

                    def op(d, x=x, k=cur_key):
                        r = d["cycles"].setdefault(k, {})
                        r.setdefault("extras", [])
                        if not any(y["id"] == x["id"] for y in r["extras"]):
                            r["extras"].append(x)
                    apply(op, "دخل إضافي")
                    st.rerun()

    st.markdown("---")
    st.markdown(f"##### مصروفات الفترة ({L.money(A['spent'])})")
    flt = st.selectbox("عرض", ["الكل"] + ids,
                       format_func=lambda i: "كل البنود" if i == "الكل" else L.cat_name(db, i))
    exps = sorted(L.analyze(st.session_state.db, T)["expenses"],
                  key=lambda e: (e["date"], e.get("ts", "")), reverse=True)
    if flt != "الكل":
        exps = [e for e in exps if e["cat"] == flt]
    if not exps:
        st.caption("مفيش مصروفات.")
    last_day = None
    on_github = {x["id"] for x in get_ledger().saved["expenses"]}
    for e in exps:
        if e["date"] != last_day:
            last_day = e["date"]
            day_total = sum(x["amount"] for x in exps if x["date"] == last_day)
            st.markdown(f"<div class='exp-day'>{L.ar_date(L.d_(last_day))} · {L.money(day_total)}</div>",
                        unsafe_allow_html=True)
        c1, c2 = st.columns([6, 1])
        note = f" — {e['note']}" if e.get("note") else ""
        if e["id"] not in on_github:
            note += " · ⏳ لسه متحفظش"
        c1.markdown(f"{L.cat_name(db, e['cat'])}: **{L.money(e['amount'])}**{note}")
        if c2.button("🗑", key=f"del_{e['id']}", help="حذف"):
            def op(d, eid=e["id"]):
                d["expenses"] = [x for x in d["expenses"] if x["id"] != eid]
            apply(op, "حذف مصروف")
            st.rerun()

# ------------------------------------------------------------------ prayers
with tab_pray:
    pd_ = st.date_input("اليوم", value=T, max_value=T, format="DD/MM/YYYY", key="pray_day")
    st.markdown(f"<div class='hero'><b>{L.ar_date(pd_)}</b><br><small>{L.hijri(pd_)}</small></div>",
                unsafe_allow_html=True)
    day_vals = L.prayer_day(db, pd_)

    def toggle_prayer(i, dkey, wkey):
        val = 1 if st.session_state[wkey] else 0

        def op(d):
            cur = (list(d["prayers"].get(dkey, [0] * 5)) + [0] * 5)[:5]
            cur[i] = val
            d["prayers"][dkey] = cur
        apply(op, f"صلاة {L.PRAYERS[i]} {dkey}")

    for i, name in enumerate(L.PRAYERS):
        wkey = f"pr_{pd_.isoformat()}_{i}"
        st.checkbox(f"{'✅' if day_vals[i] else '⬜'}  {name}", value=bool(day_vals[i]), key=wkey,
                    on_change=toggle_prayer, args=(i, pd_.isoformat(), wkey))

    ps = L.prayer_stats(st.session_state.db, T)
    st.markdown(
        f"<div class='kpis'><div class='kpi'><small>النهارده</small><b>{ps['today']}/5</b></div>"
        f"<div class='kpi'><small>🔥 أيام كاملة ورا بعض</small><b>{ps['streak']}</b></div>"
        f"<div class='kpi'><small>آخر 7 أيام</small><b>{ps['week_pct']:.0f}%</b></div>"
        f"<div class='kpi'><small>الشهر ده</small><b>{ps['month_pct']:.0f}%</b></div></div>",
        unsafe_allow_html=True)

    st.markdown("##### آخر 4 أسابيع")
    shades = {0: "#f1f5f9", 1: "#ccfbf1", 2: "#99f6e4", 3: "#5eead4", 4: "#2dd4bf", 5: "#0f766e"}
    cells = "".join(
        f"<div title='{L.ar_date(d)}: {n}/5' style='background:{shades[n]};"
        f"{'color:#fff;' if n == 5 else ''}{'outline:2px solid #0f172a;' if d == T else ''}'>{d.day}</div>"
        for d, n in ps["grid"])
    st.markdown(f"<div class='grid28'>{cells}</div>"
                "<div class='muted' style='margin-top:6px'>كل ما اللون يغمق = صلوات أكتر · الأخضر الغامق = الخمسة</div>",
                unsafe_allow_html=True)

    st.markdown("##### كل صلاة في آخر 30 يوم")
    for p in ps["per"]:
        st.progress(p["pct"] / 100, text=f"{p['name']}: {p['done']}/30")
    weakest = min(ps["per"], key=lambda p: p["done"])
    if weakest["done"] < 30 and any(p["done"] for p in ps["per"]):
        st.info(f"أكتر صلاة بتفوتك: **{weakest['name']}** — حاول تحط لها منبه.")

# ------------------------------------------------------------------ history
with tab_hist:
    starts = L.cycles_with_data(db)
    if not starts:
        st.info("لسه مفيش شهور مسجلة.")
    else:
        rows = []
        for s0 in starts:
            a = L.analyze(db, T, s0)
            rows.append({"start": s0, "a": a})
        fig = go.Figure()
        labels = [L.ar_date(r["start"], False) for r in reversed(rows)]
        fig.add_trace(go.Bar(x=labels, y=[r["a"]["income"] for r in reversed(rows)],
                             name="الدخل", marker_color="#99f6e4"))
        fig.add_trace(go.Bar(x=labels, y=[r["a"]["spent"] for r in reversed(rows)],
                             name="المصروف", marker_color="#0f766e"))
        fig.update_layout(barmode="group", height=260, legend=dict(orientation="h", y=1.15))
        chart(fig, "months")

        icons = {"good": "✅", "warn": "⚠️", "bad": "❌", "none": "➖"}
        pick = st.selectbox("اختار الفترة", range(len(rows)),
                            format_func=lambda i: f"{icons[rows[i]['a']['status']]} "
                                                  f"{L.cycle_label(rows[i]['a']['start'], rows[i]['a']['end'])}")
        a = rows[pick]["a"]
        verdict_card(a)
        kpis(a)
        donut(a, f"h{pick}")
        cat_table(a)

        # مقارنة البنود عبر الشهور
        if len(rows) > 1:
            st.markdown("##### البنود عبر الشهور")
            table = {}
            for r in rows[:6]:
                col = L.ar_date(r["start"], False)
                for c in r["a"]["cats"]:
                    table.setdefault(c["name"], {})[col] = round(c["spent"])
            st.dataframe(pd.DataFrame(table).T.fillna(0).astype(int), height=320, key="cat_months")

        csv = pd.DataFrame([{"التاريخ": e["date"], "البند": L.cat_name(db, e["cat"]),
                             "المبلغ": e["amount"], "ملاحظة": e.get("note", "")}
                            for e in sorted(db["expenses"], key=lambda e: e["date"])])
        if not csv.empty:
            wide(st.download_button, "⬇️ نزّل كل المصروفات Excel/CSV",
                 csv.to_csv(index=False).encode("utf-8-sig"), "mizan_expenses.csv", "text/csv")

# ------------------------------------------------------------------ settings
with tab_set:
    st.markdown("##### الأساسيات")
    if st.session_state.get("saved_pay"):
        st.success(st.session_state.pop("saved_pay"))
    with st.form("settings"):
        sal = st.number_input("المرتب الشهري الافتراضي", min_value=0.0, step=500.0, format="%.0f",
                              value=float(S["salary"]))
        pday = st.number_input("يوم القبض (31 = آخر يوم في الشهر)", min_value=1, max_value=31,
                               value=min(max(1, int(S["pay_day"])), 31))
        sav = st.number_input("هدف الادخار الشهري", min_value=0.0, step=100.0, format="%.0f",
                              value=float(S.get("savings_target", 0)))
        cur_sal = st.number_input(f"مرتب الفترة الحالية ({L.cycle_label(A['start'], A['end'])})",
                                  min_value=0.0, step=100.0, format="%.0f", value=float(A["salary"]))
        st.caption("تغيير يوم القبض بيمشي من الفترة الجاية، والشهور اللي فاتت بتفضل زي ما هي.")
        redo = st.checkbox("يوم القبض كان غلط من الأول: قسّم الشهور القديمة عليه كمان", value=False)
        if wide(st.form_submit_button, "💾 حفظ"):
            def op(d, sal=sal, pday=pday, sav=sav, cur_sal=cur_sal, redo=redo, was=A["start"]):
                d["settings"].update(salary=float(sal), savings_target=float(sav))
                # المرتب المكتوب هو مرتب الفترة اللي اسمها ظاهر جنبه، فبيتسجل عليها قبل ما الحدود تتغيّر
                d["cycles"].setdefault(L.cycle_key(d, was), {}).update(salary=float(cur_sal), confirmed=True)
                L.change_pay_day(d, int(pday), T, old_months=redo)
            if apply(op, "تعديل الإعدادات") and int(pday) != int(S["pay_day"]):
                cs, ce = L.cycle_for(T, L.pay_rules(st.session_state.db))
                st.session_state.saved_pay = f"يوم القبض بقى {int(pday)}. الفترة الحالية: {L.cycle_label(cs, ce)}."
            st.rerun()

    st.markdown("##### البنود والميزانيات")
    st.caption("الميزانية اختيارية (0 = من غير حد). **ثابت** = مصروف بيتدفع مرة في الشهر زي الإيجار، "
               "بيتحجز من الأول ومش بيدخل في حساب معدل الصرف اليومي.")
    cdf = pd.DataFrame(S["categories"])[["id", "icon", "name", "budget", "fixed"]]
    edited = st.data_editor(
        cdf, num_rows="dynamic", hide_index=True, key="cat_editor",
        column_order=["icon", "name", "budget", "fixed"],
        column_config={"icon": st.column_config.TextColumn("رمز", width="small"),
                       "name": st.column_config.TextColumn("البند", required=True),
                       "budget": st.column_config.NumberColumn("الميزانية", min_value=0, step=50, format="%d"),
                       "fixed": st.column_config.CheckboxColumn("ثابت")})
    if wide(st.button, "💾 حفظ البنود"):
        new = []
        for _, r in edited.iterrows():
            name = str(r.get("name") or "").strip()
            if not name or name == "nan":
                continue
            cid = r.get("id")
            cid = cid if isinstance(cid, str) and cid else L.new_id()
            budget = r.get("budget")
            icon = r.get("icon")
            icon = str(icon).strip() if isinstance(icon, str) else ""
            new.append({"id": cid, "icon": icon, "name": name,
                        "budget": float(budget) if pd.notna(budget) else 0.0,
                        "fixed": bool(r.get("fixed")) if pd.notna(r.get("fixed")) else False})
        if new:
            def op(d, new=new):
                d["settings"]["categories"] = new
            apply(op, "تعديل البنود")
            st.rerun()

    st.markdown("##### البيانات")
    store = get_store()
    st.caption(f"الحفظ: {'📦 ' + store.repo + ' / ' + store.path if store.remote else 'محلي'}"
               f"{' · 🔒 مشفّر' if store.encrypted else ''}")
    c1, c2 = st.columns(2)
    if c1.button("🔄 تحديث من GitHub", help="لو سجّلت من جهاز تاني"):
        load_db(force=True)
        st.rerun()
    c2.download_button("⬇️ نسخة احتياطية", json.dumps(db, ensure_ascii=False, indent=1).encode("utf-8"),
                       f"mizan_backup_{T.isoformat()}.json", "application/json")
    up = st.file_uploader("استرجاع من نسخة احتياطية (JSON)", type=["json"])
    if up is not None:
        try:
            restored = L.read_backup(up.getvalue())
        except L.BadData as e:
            restored = None
            st.error(f"⛔ الملف مترفض: {e}. بياناتك زي ما هي، ماتغيّرش فيها حاجة.")
        if restored:
            lost = L.lost_by_restore(db, restored)
            st.info(f"النسخة فيها {L.backup_summary(restored)}.  \nالمتسجّل دلوقتي {L.backup_summary(db)}.")
            sure = True
            if lost:
                st.warning(f"⚠️ {len(lost)} مصروف متسجّل دلوقتي ومش في النسخة (بإجمالي "
                           f"{L.money(sum(float(e['amount']) for e in lost))}) هيتمسح. "
                           "نزّل نسخة احتياطية من الزرار اللي فوق قبل ما تكمّل.")
                # المفتاح فيه العدد: لو اتسجّل مصروف بعد التأكيد، التأكيد بيتطلب من جديد
                sure = st.checkbox(f"أيوه، امسح الـ {len(lost)} مصروف دول", key=f"restore_ok_{len(lost)}")
            if st.button("⚠️ استبدل البيانات الحالية بالنسخة دي", disabled=not sure) and sure:
                def op(d, restored=restored, known={e["id"] for e in db["expenses"]}):
                    L.restore_into(d, restored, known)
                apply(op, "استرجاع نسخة احتياطية")
                st.rerun()
