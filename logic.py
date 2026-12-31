"""منطق البرنامج (بدون Streamlit) — حسابات الفترة والمصروفات والحكم والصلاة."""
from __future__ import annotations

import calendar
import hashlib
import hmac
import json
import math
import re
import time
import uuid
from datetime import date, timedelta

LOGIN_TOKEN_DAYS = 30


def make_login_token(password: str, now: float | None = None) -> str:
    """توكن "افتكرني" اللي بيتحط في اللينك: وقت الإصدار + HMAC بكلمة السر. صالح LOGIN_TOKEN_DAYS يوم."""
    issued = int(time.time() if now is None else now)
    sig = hmac.new(password.encode("utf-8"), f"mizan-login:{issued}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"{issued}.{sig}"


def check_login_token(token: str, password: str, now: float | None = None,
                      max_days: int = LOGIN_TOKEN_DAYS) -> bool:
    try:
        issued_s, sig = str(token).split(".", 1)
        issued = int(issued_s)
    except (ValueError, TypeError):
        return False
    expected = make_login_token(password, issued).split(".", 1)[1]
    if not hmac.compare_digest(sig, expected):
        return False
    now = time.time() if now is None else now
    return -300 <= now - issued <= max_days * 86400


PRAYERS = ["الفجر", "الظهر", "العصر", "المغرب", "العشاء"]

AR_DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو",
             "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
HIJRI_MONTHS = ["محرم", "صفر", "ربيع الأول", "ربيع الآخر", "جمادى الأولى", "جمادى الآخرة",
                "رجب", "شعبان", "رمضان", "شوال", "ذو القعدة", "ذو الحجة"]

DEFAULT_CATEGORIES = [
    {"id": "food", "icon": "🍔", "name": "أكل وشرب", "budget": 0, "fixed": False},
    {"id": "groceries", "icon": "🛒", "name": "طلبات البيت", "budget": 0, "fixed": False},
    {"id": "transport", "icon": "🚗", "name": "مواصلات", "budget": 0, "fixed": False},
    {"id": "home", "icon": "🏠", "name": "إيجار وسكن", "budget": 0, "fixed": True},
    {"id": "bills", "icon": "💡", "name": "فواتير ونت وموبايل", "budget": 0, "fixed": True},
    {"id": "health", "icon": "💊", "name": "صحة ودوا", "budget": 0, "fixed": False},
    {"id": "clothes", "icon": "👕", "name": "لبس", "budget": 0, "fixed": False},
    {"id": "fun", "icon": "🎉", "name": "خروج وترفيه", "budget": 0, "fixed": False},
    {"id": "family", "icon": "🎁", "name": "أهل وهدايا", "budget": 0, "fixed": False},
    {"id": "charity", "icon": "🤲", "name": "صدقة وزكاة", "budget": 0, "fixed": False},
    {"id": "edu", "icon": "📚", "name": "تعليم وكورسات", "budget": 0, "fixed": False},
    {"id": "other", "icon": "📦", "name": "أخرى", "budget": 0, "fixed": False},
]

KEYWORDS = {
    "food": ["أكل", "اكل", "فطار", "فطور", "غدا", "غداء", "عشا", "عشاء", "مطعم", "قهوة", "قهوه",
             "شاي", "سندوتش", "فول", "طعمية", "كشري", "بيتزا", "حلويات", "عصير", "كافيه"],
    "groceries": ["سوبر", "سوبرماركت", "طلبات", "خضار", "خضاروات", "فاكهة", "لحمة", "لحمه",
                  "فراخ", "بقالة", "عيش", "رز", "زيت", "منظفات"],
    "transport": ["مواصلات", "تاكسي", "اوبر", "أوبر", "uber", "بنزين", "مترو", "ميكروباص",
                  "توك", "عربية", "عربيه", "كريم", "سولار", "ركنة"],
    "home": ["إيجار", "ايجار", "سكن", "صيانة"],
    "bills": ["كهربا", "كهرباء", "مية", "مياه", "غاز", "نت", "انترنت", "إنترنت", "موبايل",
              "رصيد", "فاتورة", "فاتوره", "باقة", "باقه"],
    "health": ["دوا", "دواء", "صيدلية", "صيدليه", "دكتور", "كشف", "تحاليل", "أشعة"],
    "clothes": ["لبس", "هدوم", "جزمة", "جزمه", "قميص", "بنطلون", "شنطة"],
    "fun": ["خروج", "خروجة", "سينما", "فسحة", "فسحه", "نادي", "مصيف", "رحلة"],
    "family": ["هدية", "هديه", "أهل", "اهل", "والدة", "ماما", "بابا", "اخويا", "أختي", "اختي"],
    "charity": ["صدقة", "صدقه", "زكاة", "زكاه", "تبرع"],
    "edu": ["كورس", "كتاب", "كتب", "دروس", "دورة", "اشتراك"],
}

_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")


# ------------------------------------------------------------------ helpers
def new_id() -> str:
    return uuid.uuid4().hex[:10]


def empty_db() -> dict:
    return {
        "version": 1,
        "settings": {"salary": 0, "pay_day": 1, "savings_target": 0,
                     "categories": [dict(c) for c in DEFAULT_CATEGORIES]},
        "cycles": {},
        "expenses": [],
        "prayers": {},
    }


def normalize_db(db: dict | None) -> dict:
    base = empty_db()
    if not isinstance(db, dict):
        return base
    for k, v in base.items():
        db.setdefault(k, v)
    s = db["settings"]
    for k, v in base["settings"].items():
        s.setdefault(k, v)
    if not s["categories"]:
        s["categories"] = [dict(c) for c in DEFAULT_CATEGORIES]
    return db


class BadData(ValueError):
    """ملف مش بيانات ميزان (أو فيه حاجة بايظة). الرسالة بتتعرض للمستخدم زي ما هي."""


def check_loaded(db) -> None:
    """ملف البيانات المقري من GitHub: لو فيه حاجة ومش بيانات ميزان، مايتعاملش كأنه فاضي
    (أول حفظ بعدها كان هيكتب فوقه)."""
    if db and not (isinstance(db, dict) and isinstance(db.get("expenses", []), list)
                   and isinstance(db.get("settings", {}), dict) and ("expenses" in db or "settings" in db)):
        raise BadData("ملف البيانات اللي على GitHub مش بيانات ميزان")


def _is_number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _is_day(x) -> bool:
    try:
        return isinstance(x, str) and bool(date.fromisoformat(x))
    except ValueError:
        return False


def read_backup(raw: bytes) -> dict:
    """يقرا نسخة احتياطية نزلت من البرنامج، ويرفض أي ملف تاني قبل ما يلمس البيانات.

    كان أي ملف JSON بيتقبل: اللي ناقص بيتكمّل بقيم فاضية، فملف غلط كان بيمسح كل المصروفات من غير رسالة.
    """
    try:
        d = json.loads(raw.decode("utf-8-sig"))
    except ValueError:                      # UnicodeDecodeError و JSONDecodeError من نفس النوع
        raise BadData("الملف فاضي أو مش JSON سليم") from None
    if isinstance(d, dict) and d.get("encrypted"):
        raise BadData("ده ملف البيانات المشفّر بتاع GitHub، مش النسخة اللي بتنزل من زرار «نسخة احتياطية»")
    if not isinstance(d, dict) or not isinstance(d.get("expenses"), list) or not isinstance(d.get("settings"), dict):
        raise BadData("ده مش نسخة احتياطية من ميزان (مفيهوش مصروفات وإعدادات)")
    s = d["settings"]
    cats = s.get("categories")
    if not isinstance(cats, list) or not cats or not all(
            isinstance(c, dict) and isinstance(c.get("id"), str) and c["id"] and isinstance(c.get("name"), str)
            and _is_number(c.get("budget", 0)) for c in cats):
        raise BadData("البنود في الملف ناقصة أو بايظة")
    if not all(_is_number(s.get(k, 0)) for k in ("salary", "pay_day", "savings_target")):
        raise BadData("المرتب أو يوم القبض في الملف مش رقم")
    rules = s.get("pay_days", [])
    if not isinstance(rules, list) or not all(
            isinstance(x, dict) and _is_number(x.get("day")) and (i == 0 or _is_day(x.get("from")) and _is_day(x.get("prev")))
            for i, x in enumerate(rules)):
        raise BadData("أيام القبض القديمة في الملف بايظة")
    bad = [i for i, e in enumerate(d["expenses"], 1)
           if not (isinstance(e, dict) and isinstance(e.get("id"), str) and e["id"] and _is_number(e.get("amount"))
                   and _is_day(e.get("date")) and isinstance(e.get("cat"), str)
                   and isinstance(e.get("note", ""), str) and isinstance(e.get("ts", ""), str))]
    if bad:
        raise BadData(f"{len(bad)} مصروف في الملف ناقص أو بايظ (أولهم رقم {bad[0]})")
    if len({e["id"] for e in d["expenses"]}) != len(d["expenses"]):
        raise BadData("فيه مصروف متكرر في الملف")
    cycles, prayers = d.get("cycles", {}), d.get("prayers", {})
    if not isinstance(cycles, dict) or not all(
            _is_day(k) and isinstance(c, dict) and _is_number(c.get("salary", 0)) and _is_number(c.get("savings_target", 0))
            and isinstance(c.get("extras", []), list)
            and all(isinstance(x, dict) and _is_number(x.get("amount", 0)) for x in c.get("extras", []))
            for k, c in cycles.items()):
        raise BadData("بيانات الشهور (المرتب والدخل الإضافي) في الملف بايظة")
    if not isinstance(prayers, dict) or not all(_is_day(k) and isinstance(v, list) for k, v in prayers.items()):
        raise BadData("بيانات الصلاة في الملف بايظة")
    d = normalize_db(d)
    for c in d["settings"]["categories"]:    # الصفحة بتقرا الخانات دي على طول
        c.setdefault("icon", ""), c.setdefault("budget", 0.0), c.setdefault("fixed", False)
    return d


def backup_summary(db: dict) -> str:
    ex = db["expenses"]
    if not ex:
        return "مفيهاش ولا مصروف"
    days = sorted(e["date"] for e in ex)
    return f"{len(ex)} مصروف بإجمالي {money(sum(float(e['amount']) for e in ex))}، من {days[0]} لحد {days[-1]}"


def lost_by_restore(db: dict, backup: dict) -> list[dict]:
    """المصروفات المتسجلة دلوقتي ومش موجودة في النسخة: دي اللي هتتمسح."""
    kept = {e["id"] for e in backup["expenses"]}
    return [e for e in db["expenses"] if e["id"] not in kept]


def restore_into(d: dict, backup: dict, known: set) -> None:
    """يحط النسخة مكان البيانات. مصروف سجّله جهاز تاني بعد التأكيد (مش في known) بيفضل."""
    ids = {e["id"] for e in backup["expenses"]}
    late = [e for e in d["expenses"] if e["id"] not in known and e["id"] not in ids]
    d.clear()
    d.update(json.loads(json.dumps(backup)))
    d["expenses"].extend(late)


def money(x: float) -> str:
    return f"{round(x):,} ج.م"


def ar_date(d: date, with_day: bool = True) -> str:
    txt = f"{d.day} {AR_MONTHS[d.month - 1]}"
    return f"{AR_DAYS[d.weekday()]} {txt}" if with_day else txt


def d_(s: str) -> date:
    return date.fromisoformat(s)


# ------------------------------------------------------------------ hijri
def _hijri_civil(g: date) -> tuple[int, int, int]:
    """التقويم الهجري الحسابي (احتياطي لو مكتبة hijridate مش موجودة)."""
    jdn = g.toordinal() + 1721425
    l = jdn - 1948440 + 10632
    n = (l - 1) // 10631
    l = l - 10631 * n + 354
    j = ((10985 - l) // 5316) * ((50 * l) // 17719) + (l // 5670) * ((43 * l) // 15238)
    l = l - ((30 - j) // 15) * ((17719 * j) // 50) - (j // 16) * ((15238 * j) // 43) + 29
    m = (24 * l) // 709
    d = l - (709 * m) // 24
    y = 30 * n + j - 30
    return y, m, d


def hijri(g: date) -> str:
    try:
        from hijridate import Gregorian  # أم القرى
        h = Gregorian(g.year, g.month, g.day).to_hijri()
        y, m, d = h.year, h.month, h.day
    except Exception:
        y, m, d = _hijri_civil(g)
    return f"{d} {HIJRI_MONTHS[m - 1]} {y}هـ"


# ------------------------------------------------------------------ cycles
def _month_cycle(d: date, day: int) -> tuple[date, date]:
    """الفترة الشهرية العادية. يوم 31 في شهر أقصر = آخر يوم فيه (المرتب بينزل آخر الشهر)."""
    p = min(max(1, int(day or 1)), 31)

    def pay_date(y, m):
        return date(y, m, min(p, calendar.monthrange(y, m)[1]))

    y, m = d.year, d.month
    if d < pay_date(y, m):
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
    return pay_date(y, m), pay_date(ny, nm) - timedelta(days=1)


def pay_rules(db: dict) -> list[dict]:
    """يوم القبض عبر الوقت: [{"day"}, {"day", "from", "prev"}...]. كل قاعدة من أول فترة بتاعتها ("from")،
    و"prev" هو بداية آخر فترة قبلها. لو اليوم ماتغيّرش قبل كده فهي قاعدة واحدة."""
    s = db["settings"]
    return s.get("pay_days") or [{"day": s.get("pay_day", 1)}]


def cycle_for(d: date, pay) -> tuple[date, date]:
    """الفترة = من يوم القبض لحد اليوم اللي قبل القبض الجاي. pay: رقم اليوم، أو pay_rules(db)."""
    rules = pay if isinstance(pay, list) else [{"day": pay}]
    i = max((k for k, x in enumerate(rules) if not x.get("from") or d_(x["from"]) <= d), default=0)
    start, end = _month_cycle(d, rules[i]["day"])
    if i + 1 < len(rules):                      # آخر فترة قبل ما يوم القبض يتغيّر: أطول أو أقصر من شهر
        nxt, prev = d_(rules[i + 1]["from"]), d_(rules[i + 1]["prev"])
        if start >= prev:
            start, end = prev, nxt - timedelta(days=1)
    return start, end


def change_pay_day(db: dict, day: int, today: date, old_months: bool = False) -> None:
    """يغيّر يوم القبض من الفترة الجاية. الشهور اللي فاتت بتفضل بحدودها ومصروفاتها وحكمها.

    الفترة الحالية بتبدأ مكانها، وبتخلص عند أقرب يوم قبض جديد لنهايتها. old_months: اليوم كان غلط من الأول،
    فالشهور القديمة كلها تتقسم عليه (ومرتب كل شهر بيروح مع شهره).
    """
    s, day = db["settings"], min(max(1, int(day)), 31)
    rules = [dict(x) for x in pay_rules(db)]
    if old_months:
        moved: dict = {}
        for k in sorted(db["cycles"]):
            rec = db["cycles"][k]
            nk = cycle_for(d_(k), day)[0].isoformat()
            if nk in moved:                      # فترتين اتلموا في واحدة: الدخل الإضافي مايضيعش
                moved[nk]["extras"] = moved[nk].get("extras", []) + rec.get("extras", [])
            else:
                moved[nk] = dict(rec)
        db["cycles"], rules = moved, [{"day": day}]
    elif day != rules[-1]["day"]:
        cs, _ = cycle_for(today, rules)
        while len(rules) > 1 and d_(rules[-1]["from"]) > cs:   # تغيير لسه مابدأش: بيتشال
            rules.pop()
        cs, ce = cycle_for(today, rules)
        if day != rules[-1]["day"]:
            old_next = ce + timedelta(days=1)
            before = _month_cycle(old_next, day)[0]
            after = _month_cycle(old_next, day)[1] + timedelta(days=1)
            near = before if before > cs and old_next - before <= after - old_next else after
            rules.append({"day": day, "from": near.isoformat(), "prev": cs.isoformat()})
    s["pay_day"] = day
    if len(rules) > 1:
        s["pay_days"] = rules
    else:
        s.pop("pay_days", None)


def cycle_key(db: dict, start: date) -> str:
    """مفتاح بيانات الفترة (المرتب والدخل الإضافي): بدايتها، أو أي يوم جواها اتسجلت بيه قبل كده."""
    cs, ce = cycle_for(start, pay_rules(db))
    if cs.isoformat() in db["cycles"]:
        return cs.isoformat()
    inside = [k for k in db["cycles"] if _is_day(k) and cs <= d_(k) <= ce]
    return min(inside, default=cs.isoformat())


def cycle_label(start: date, end: date) -> str:
    return f"{ar_date(start, False)} ← {ar_date(end, False)} {end.year}"


def cycles_with_data(db: dict) -> list[date]:
    pay = pay_rules(db)
    starts = {cycle_for(d_(e["date"]), pay)[0] for e in db["expenses"]}
    for k in db["cycles"]:
        try:
            starts.add(cycle_for(d_(k), pay)[0])
        except ValueError:
            pass
    return sorted(starts, reverse=True)


def cat_map(db: dict) -> dict:
    return {c["id"]: c for c in db["settings"]["categories"]}


def cat_name(db: dict, cid: str) -> str:
    c = cat_map(db).get(cid)
    return f"{c.get('icon', '')} {c['name']}".strip() if c else "❔ غير مصنف"


# ------------------------------------------------------------------ analysis
def analyze(db: dict, today: date, start: date | None = None) -> dict:
    s = db["settings"]
    pay = pay_rules(db)
    cs, ce = cycle_for(start or today, pay)
    total_days = (ce - cs).days + 1
    finished = today > ce
    as_of = min(max(today, cs), ce)
    elapsed = (as_of - cs).days + 1
    days_left = 0 if finished else total_days - elapsed + 1  # شامل النهارده

    rec = db["cycles"].get(cycle_key(db, cs), {})
    salary = float(rec.get("salary", s.get("salary", 0)) or 0)
    extras = sum(float(x.get("amount", 0)) for x in rec.get("extras", []))
    income = salary + extras
    saving = float(rec.get("savings_target", s.get("savings_target", 0)) or 0)
    spendable = max(0.0, income - saving)

    exps = [e for e in db["expenses"] if cs <= d_(e["date"]) <= ce]
    spent = sum(float(e["amount"]) for e in exps)

    cats = cat_map(db)
    per_cat: dict[str, float] = {}
    for e in exps:
        per_cat[e["cat"]] = per_cat.get(e["cat"], 0) + float(e["amount"])

    fixed_ids = [cid for cid, c in cats.items() if c.get("fixed")]
    fixed_spent = sum(per_cat.get(cid, 0) for cid in fixed_ids)
    fixed_reserve = sum(max(float(cats[cid].get("budget", 0) or 0), per_cat.get(cid, 0))
                        for cid in fixed_ids)
    var_spent = spent - fixed_spent
    var_budget = spendable - fixed_reserve
    avg_daily = var_spent / elapsed if elapsed else 0
    expected_var = var_budget * elapsed / total_days
    projected_total = spent if finished else avg_daily * total_days + fixed_reserve
    remaining = spendable - spent
    cash_left = income - spent
    daily_allow = max(0.0, var_budget - var_spent) / days_left if days_left else 0
    ideal_daily = var_budget / total_days if total_days else 0

    # ---- الحكم
    status, title, msg = "none", "دخّل مرتبك الأول", "سجّل مرتب الفترة دي علشان أقدر أحسبلك."
    if income > 0:
        if finished:
            saved = income - spent
            if spent > income:
                status, title = "bad", "الشهر قفل بعجز"
                msg = f"صرفت أكتر من دخلك بـ {money(spent - income)}."
            elif spent > spendable:
                status, title = "warn", "عدّى بس من غير الادخار كله"
                msg = f"وفرت {money(saved)} من هدف {money(saving)}."
            else:
                status, title = "good", "شهر ممتاز 👏"
                msg = f"وفرت {money(saved)}" + (f" (الهدف كان {money(saving)})." if saving else ".")
        elif spent > income:
            status, title = "bad", "ماشي غلط ❌"
            msg = f"صرفت أكتر من دخلك بـ {money(spent - income)} — كده بتصرف من فلوس مش موجودة."
        elif remaining < 0:
            status, title = "bad", "ماشي غلط ❌"
            msg = f"عديت ميزانية الصرف بـ {money(-remaining)} وبدأت تاكل من هدف الادخار."
        elif var_budget <= 0:
            status, title = "warn", "خلي بالك ⚠️"
            msg = "المصاريف الثابتة (إيجار/فواتير) واكلة الميزانية كلها — مفيش مساحة لمصروف يومي."
        elif projected_total > spendable * 1.05:
            status, title = "bad", "ماشي غلط ❌"
            left_var = var_budget - var_spent
            if avg_daily > 0:
                run_out = as_of + timedelta(days=int(left_var / avg_daily))
                short = (ce - run_out).days
                msg = (f"بمعدلك الحالي ({money(avg_daily)} في اليوم) فلوسك هتخلص يوم "
                       f"{ar_date(run_out)}، قبل القبض بـ {short} يوم. "
                       f"علشان تكمّل الشهر متعديش {money(daily_allow)} في اليوم.")
            else:
                msg = "المصروف أعلى من الميزانية."
        elif projected_total > spendable * 0.97:
            status, title = "warn", "ماشي على الحافة ⚠️"
            msg = (f"بالمعدل ده هتخلّص الميزانية بالظبط تقريباً. حاول تنزل لـ "
                   f"{money(daily_allow * 0.9)} في اليوم علشان يبقى معاك احتياطي.")
        else:
            status, title = "good", "ماشي صح ✅"
            msg = (f"بالمعدل ده هتقفل الشهر وموفر حوالي {money(income - projected_total)}"
                   + (f" (هدفك {money(saving)})." if saving else "."))
        if not finished and elapsed <= 3 and status != "bad":
            msg += " — لسه بدري في الشهر، الحكم هيبقى أدق بعد كام يوم."

    # ---- تفاصيل البنود
    cat_rows = []
    for cid, amt in sorted(per_cat.items(), key=lambda kv: -kv[1]):
        c = cats.get(cid, {})
        b = float(c.get("budget", 0) or 0)
        cat_rows.append({"id": cid, "name": cat_name(db, cid), "spent": amt,
                         "share": amt / spent * 100 if spent else 0, "budget": b,
                         "over": b > 0 and amt > b, "fixed": bool(c.get("fixed"))})
    for cid, c in cats.items():  # بنود ليها ميزانية ومتصرفش فيها
        if cid not in per_cat and float(c.get("budget", 0) or 0) > 0:
            cat_rows.append({"id": cid, "name": cat_name(db, cid), "spent": 0, "share": 0,
                             "budget": float(c["budget"]), "over": False,
                             "fixed": bool(c.get("fixed"))})

    # ---- نصايح
    tips = []
    for r in cat_rows:
        if r["over"]:
            tips.append(f"🔴 عديت ميزانية {r['name']} بـ {money(r['spent'] - r['budget'])}.")
        elif (not finished and r["budget"] > 0 and not r["fixed"]
              and r["spent"] >= 0.8 * r["budget"] and elapsed / total_days < 0.7):
            tips.append(f"🟠 {r['name']}: صرفت {r['spent'] / r['budget']:.0%} من ميزانيته "
                        f"وإحنا لسه في يوم {elapsed} من {total_days}.")
    var_rows = [r for r in cat_rows if not r["fixed"] and r["spent"] > 0]
    if var_rows and var_spent > 0:
        top = var_rows[0]
        share = top["spent"] / var_spent
        if share >= 0.4 and len(var_rows) > 1:
            tips.append(f"📌 {top['name']} واخد {share:.0%} من مصروفك اليومي — ده أول بند تراجعه.")
    if exps:
        big = max(exps, key=lambda e: float(e["amount"]))
        if spent and float(big["amount"]) / spent >= 0.25 and not cats.get(big["cat"], {}).get("fixed"):
            tips.append(f"💸 أكبر مصروف: {money(float(big['amount']))} على {cat_name(db, big['cat'])}"
                        f" يوم {ar_date(d_(big['date']))}.")
    prev_s, prev_e = cycle_for(cs - timedelta(days=1), pay)
    prev_cut = min(prev_s + timedelta(days=elapsed - 1), prev_e)
    prev_spent = sum(float(e["amount"]) for e in db["expenses"]
                     if prev_s <= d_(e["date"]) <= prev_cut)
    if prev_spent > 0 and not finished:
        diff = spent - prev_spent
        word = "أكتر" if diff > 0 else "أقل"
        tips.append(f"📊 لحد يوم {elapsed} صرفت {money(spent)}، الشهر اللي فات في نفس الوقت كنت "
                    f"صرفت {money(prev_spent)} ({money(abs(diff))} {word}).")

    daily = []
    d = cs
    by_day: dict[str, float] = {}
    for e in exps:
        if not cats.get(e["cat"], {}).get("fixed"):
            by_day[e["date"]] = by_day.get(e["date"], 0) + float(e["amount"])
    while d <= as_of:
        daily.append((d, by_day.get(d.isoformat(), 0.0)))
        d += timedelta(days=1)

    return dict(start=cs, end=ce, total_days=total_days, elapsed=elapsed, days_left=days_left,
                finished=finished, salary=salary, extras=extras, income=income, saving=saving,
                spendable=spendable, spent=spent, remaining=remaining, cash_left=cash_left,
                fixed_reserve=fixed_reserve, var_budget=var_budget, var_spent=var_spent,
                avg_daily=avg_daily, expected_var=expected_var, projected_total=projected_total,
                daily_allow=daily_allow, ideal_daily=ideal_daily, status=status, title=title,
                msg=msg, cats=cat_rows, tips=tips, daily=daily, expenses=exps,
                confirmed=bool(rec.get("confirmed")))


# ------------------------------------------------------------------ quick entry
# "1,500" / "1.500" / "12,000" = آلاف؛ "12.5" / "12,5" = كسور.
# "1,250.50" / "1.250,50" = آلاف وكسور مع بعض.
_AMOUNT_RE = (r"\d{1,3}(?:,\d{3})+\.\d{1,2}(?!\d)|\d{1,3}(?:\.\d{3})+,\d{1,2}(?!\d)"
              r"|\d{1,3}(?:[.,]\d{3})+(?![\d.,])|\d+(?:[.,]\d+)?")


def _to_amount(s: str) -> float:
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", s):
        return float(re.sub(r"[.,]", "", s))
    if "," in s and "." in s:
        return float(re.sub(r"[.,](?=.*[.,])", "", s).replace(",", "."))
    return float(s.replace(",", "."))


# الرقم اللي بعده وحدة ده كمية مش فلوس: "٢ كيلو تفاح ١٢٠" = 120.
_WEIGHTS = r"كيلو\w*|كجم|كغ|ك|جرام\w*|جم|لتر\w*|مل|متر"
_BULK = r"كيلو\w*|كجم|كغ|ك|لتر\w*"           # أقل من جنيه للكيلو أو اللتر مش معقول: "لحمة 400 كيلو 2" = 400
_GRAMS = r"جرام\w*|جم|مل"                    # "جبنة 500 جرام 90" واضحة
_COUNTS = (r"علب[ةه]?|كيس|[اأ]?كياس|كرتون[ةه]?|كراتين|دست[ةه]|حت[ةه]|حتت|قطع[ةه]?|رغيف|[اأ]رغف[ةه]|طبق|[اأ]طباق|زجاج[ةه]|[اإ]زاز[ةه]"
           r"|[اأ]زايز|باكو|باكيت|عبو[ةه]|مر[ةه]|مرات|فرد|[اأ]فراد|نفر|[اأ]شخاص|يوم|[اأ]يام|[اأ]سبوع|[اأ]سابيع|شهر|شهور|ساع[ةه]|ساعات"
           r"|سندوتش\w*|ساندوتش\w*|تذكر[ةه]|تذاكر|وجب[ةه]|وجبات|كوباي[ةه]|شريط|شرايط|كتاب|كتب|في المي[ةه]|%")
# كلمة بتوصف الرقم اللي بعدها كمان: "ايجار 3500 شهر 1" = شهر يناير، و"200 يوم 3" = يوم 3. الرقم الصغير بتاعها، والكبير هو الفلوس.
_NUMBERED = ((r"شهر", 12), (r"يوم", 31), (r"[اأ]سبوع", 53), (r"ساع[ةه]", 24), (r"مر[ةه]|فرد|نفر", 20))
_BREAD = r"رغيف|[اأ]رغف[ةه]"
_YEAR = r"20[2-4]\d"
_MONEY = r"ج\.?\s?م\b|جنيه\w*|جني[ةه]|ج(?!\w)|egp|le(?!\w)|l\.e"
_DAY_WORDS = ((r"(?<!\w)[اأإآ]ول\s*(?:[اأإآ]?مبارح|[اأإآ]مس)(?!\w)", 2), (r"(?<!\w)[اأإآ]?مبارح(?!\w)", 1), (r"(?<!\w)[اأإآ]مس(?!\w)", 1),
              (r"(?<!\w)(?:ال|[اأإآ])نهارد[ةه](?!\w)", 0))


def quick_amounts(text: str) -> tuple[list[tuple[float, int, int]], bool]:
    """الأرقام اللي ينفع تكون المبلغ، أرجحهم الأول: [(المبلغ، بدايته، نهايته)]، وهل فيه شك بينهم."""
    t = (text or "").translate(_AR_DIGITS)
    found, sure, gm, qty, doubt = [], [], [], [], False
    dates = [m.span() for m in re.finditer(r"(?<![\d.,])\d{1,2}\s*/\s*\d{1,2}(?:\s*/\s*\d{2,4})?(?![\d.,])", t)]      # 3/1/2027، و1/2 كيلو
    for m in re.finditer(_AMOUNT_RE, t):
        n, before, after = _to_amount(m.group()), t[:m.start()], t[m.end():]
        whole = re.sub(r"\D", "", m.group())
        if n <= 0 or len(whole) >= 9 or (len(whole) > 3 and whole[0] == "0"):      # رقم موبايل أو كود
            continue
        paid = re.match(rf"\s*(?:{_MONEY})", after, re.I)
        by = re.search(r"(?<!\w)بـ*\s*$", before)
        weight, count = (re.match(rf"\s*(?:{u})(?!\w)", after) for u in (_WEIGHTS, _COUNTS))
        dated = (re.search(r"(?<!\w)(?:رقم|سن[ةه]|عام)\s*$", before) or any(a <= m.start() < b for a, b in dates)
                 or n <= 31 and re.search(r"(?<!\w)(?:ال)?يوم\s*$", before) or n <= 12 and re.search(r"(?<!\w)(?:ال)?شهر\s*$", before)
                 or re.fullmatch(_YEAR, m.group()) and re.search(r"(?<!\w)شهر\s*\d{1,2}\s*$", before))
        if count:                                # الوحدة ممكن تكون بتاعة الرقم اللي بعدها، مش بتاعة ده
            word, rest = count.group().strip(), after[count.end():]
            nxt = re.match(rf"\s*({_AMOUNT_RE})(?!\s*(?:{_MONEY}|{_WEIGHTS}|{_COUNTS})(?!\w))", rest, re.I)
            top = next((k for w, k in _NUMBERED if re.fullmatch(w, word)), None)
            small = _to_amount(nxt.group(1)) if nxt else 0
            if 0 < small < n:
                if top and small <= top or n >= 10 * small and not re.fullmatch(_BREAD, word):
                    count = None
                doubt = doubt or n < 10 * small or bool(re.fullmatch(_BREAD, word))
        unit = (weight or count).group().strip() if weight or count else ""
        end = m.end() + (paid.end() if paid else 0)
        start = by.start() if by else m.start()
        if not by and re.match(r"\s*جم(?!\w)", after):     # "500 جم جبنة 90": جرام. و"50 جم" لوحدها: ج.م
            gm.append((n, start, end))
            paid, end = None, m.end()
        if paid or by:
            sure.append((n, start, end))
        found.append((n, start, end, bool(weight), bool(weight or count or dated)))
        if unit and not dated:
            qty.append((n, start, end, unit))
    if sure:
        sure.sort(key=lambda x: -x[0])
        return sure, len(sure) > 1 or any(n > sure[0][0] and re.fullmatch(_BULK, unit) for n, _, _, unit in qty)      # "400 كيلو 2 جنيه"
    left = [x[:3] for x in found if not x[4]]
    if left:
        left.sort(key=lambda x: -x[0])
        best = left[0][0]
        for n, a, b, unit in sorted(qty):        # الكمية أكبر من المبلغ: يمكن هي المبلغ ("لحمة 400 كيلو 2" كانت بتتسجل جنيهين)
            if re.fullmatch(_GRAMS, unit):       # "جبنة 500 جرام 90" عادي، و"لحمة 200 جرام 2" لأ
                doubt = doubt or n > 20 * best
                continue
            bulk = re.fullmatch(_BULK, unit)
            if n > best and (bulk or n >= 10 * best and not re.fullmatch(_BREAD, unit)):
                left.insert(0, (n, a, b))
            doubt = doubt or n > best or bool(bulk) and best < 3 * n and n >= 10
        # "3 قهوة 45" واضحة، و"100 أكل 40 تاكسي" لأ
        return left, doubt or len(left) > 1 and left[1][0] * 3 > left[0][0]
    if gm:
        return sorted(gm, key=lambda x: -x[0]), len(gm) > 1
    # كل الأرقام كميات: "50 علبة" ممكن تكون فلوس، و"2 كيلو" لأ
    left = [x[:3] for x in found if len(found) == 1 and (not x[3] or x[0] >= 10)]
    return left, False


def _plain(x: str) -> str:
    """من غير فرق بين أ إ ا، و ة ه، و ى ي."""
    x = re.sub("[أإآ]", "ا", str(x)).replace("ة", "ه").replace("ى", "ي")
    return re.sub("[\u064b-\u0652\u0640]", "", x).lower()


def parse_quick(text: str, db: dict, today: date) -> dict | None:
    """'150 أكل' أو 'تاكسي 60 امبارح' أو '٢ كيلو تفاح ١٢٠' → مصروف. None = مفيش مبلغ واضح."""
    t = (text or "").translate(_AR_DIGITS)
    amounts, _ = quick_amounts(t)
    if not amounts:
        return None
    amount, a, b = amounts[0]
    rest = (t[:a] + " " + t[b:]).strip()
    when = today
    for w, delta in _DAY_WORDS:
        if re.search(w, rest):
            when = today - timedelta(days=delta)
            rest = re.sub(w, " ", rest, count=1).strip()
            break
    cid = None
    low = _plain(rest)
    for c in db["settings"]["categories"]:
        name = _plain(c["name"] or "")
        if name and (name in low or any(p in low for p in name.split() if len(p) > 2)):
            cid = c["id"]
            break
    if not cid:
        ids = set(cat_map(db))
        for k, words in KEYWORDS.items():
            if k in ids and any(_plain(w) in low for w in words):
                cid = k
                break
    if not cid:
        cid = "other" if "other" in cat_map(db) else db["settings"]["categories"][-1]["id"]
    return {"id": new_id(), "amount": amount, "cat": cid, "date": when.isoformat(),
            "note": " ".join(rest.split())}


# ------------------------------------------------------------------ prayers
def prayer_day(db: dict, d: date) -> list[int]:
    v = db["prayers"].get(d.isoformat(), [0] * 5)
    return (list(v) + [0] * 5)[:5]


def prayer_stats(db: dict, today: date) -> dict:
    def cnt(d):
        return sum(1 for x in prayer_day(db, d) if x)

    week = sum(cnt(today - timedelta(days=i)) for i in range(7))
    first = today.replace(day=1)
    mdays = (today - first).days + 1
    month = sum(cnt(first + timedelta(days=i)) for i in range(mdays))
    d = today if cnt(today) == 5 else today - timedelta(days=1)
    streak = 0
    while cnt(d) == 5 and streak < 3650:
        streak += 1
        d -= timedelta(days=1)
    per = []
    for i, name in enumerate(PRAYERS):
        done = sum(1 for k in range(30) if prayer_day(db, today - timedelta(days=k))[i])
        per.append({"name": name, "done": done, "pct": done / 30 * 100})
    grid = [(today - timedelta(days=k), cnt(today - timedelta(days=k))) for k in range(27, -1, -1)]
    return dict(today=cnt(today), week_pct=week / 35 * 100, month_pct=month / (mdays * 5) * 100,
                streak=streak, per=per, grid=grid)
