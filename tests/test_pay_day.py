"""يوم القبض: التغيير بيمشي لقدام بس، وأيام 29 و30 و31 شغالة. الأرقام متألفة."""
import json
import random
from datetime import date, timedelta

import pytest

import logic as L

T = date(2026, 12, 20)


def db(day=1):
    d = L.empty_db()
    d["settings"].update(salary=10000, pay_day=day, savings_target=0)
    for m in (9, 10, 11, 12):
        for dd, amt in ((2, 100), (14, 200), (26, 400)):
            if (m, dd) <= (12, 20):
                d["expenses"].append({"id": f"{m}-{dd}", "amount": amt, "cat": "food", "date": f"2026-{m:02}-{dd:02}", "note": ""})
        d["cycles"][L.cycle_for(date(2026, m, 15), day)[0].isoformat()] = {"salary": 9000 + m, "confirmed": True}
    return d


def past(d, today=T):
    return {s: (a["end"], a["spent"], a["income"], a["status"]) for s in L.cycles_with_data(d)
            for a in [L.analyze(d, today, s)] if a["finished"]}


@pytest.mark.parametrize("day,end", [(25, date(2026, 12, 24)), (5, date(2027, 1, 4)), (28, date(2026, 12, 27)), (31, date(2026, 12, 30))])
def test_old_months_stay_and_the_current_one_ends_at_the_nearest_new_pay_day(day, end):
    d = db()
    before = past(d)
    L.change_pay_day(d, day, T)
    assert past(d) == before and len(before) == 3
    a = L.analyze(d, T)
    assert (a["start"], a["end"], a["income"]) == (date(2026, 12, 1), end, 9012)
    s, e = L.cycle_for(end + timedelta(days=1), L.pay_rules(d))
    assert s == end + timedelta(days=1) and s.day == day


def test_back_to_the_first_day_leaves_nothing_behind():
    d = db()
    clean = json.dumps(d, sort_keys=True)
    L.change_pay_day(d, 25, T)
    L.change_pay_day(d, 10, T)
    L.change_pay_day(d, 1, T)
    assert json.dumps(d, sort_keys=True) == clean


def test_the_day_was_wrong_from_the_start():
    d = db()
    L.change_pay_day(d, 25, T, old_months=True)
    assert L.pay_rules(d) == [{"day": 25}]
    nov = L.analyze(d, T, date(2026, 11, 26))
    assert (nov["start"], nov["end"], nov["income"]) == (date(2026, 11, 25), date(2026, 12, 24), 9012)
    assert L.analyze(d, T, date(2026, 11, 1))["income"] == 9011           # مرتب كل شهر مع شهره


def test_every_day_is_in_one_period_whatever_was_changed():
    rnd = random.Random(7)
    for _ in range(150):
        d = db(rnd.randint(1, 31))
        now = T
        for _ in range(rnd.randint(1, 5)):
            now += timedelta(days=rnd.randint(0, 70))
            frozen = past(d, now)
            L.change_pay_day(d, rnd.randint(1, 31), now)
            assert frozen.items() <= past(d, now).items()      # فترة دلوقتي ممكن تقفل بدري، والقديم مايتغيّرش
        rules, day = L.pay_rules(d), date(2026, 8, 1)
        s, e = L.cycle_for(day, rules)
        while day < date(2028, 3, 1):
            assert L.cycle_for(day, rules) == (s, e) and s <= day <= e
            day += timedelta(days=1)
            if day > e:
                assert 14 <= (e - s).days + 1 <= 47, (s, e, rules)
                s, e = L.cycle_for(day, rules)
                assert s == day
        assert L.read_backup(json.dumps(d).encode())["settings"] == d["settings"]


@pytest.mark.parametrize("day,starts", [(31, [(1, 31), (2, 28), (3, 31), (4, 30)]), (30, [(1, 30), (2, 28), (3, 30), (4, 30)]), (29, [(1, 29), (2, 28), (3, 29), (4, 29)])])
def test_the_last_days_of_the_month(day, starts):
    for (m, dd), (m2, d2) in zip(starts, starts[1:]):
        s = date(2027, m, dd)
        assert L.cycle_for(s, day) == (s, date(2027, m2, d2) - timedelta(days=1))
        assert L.cycle_for(s - timedelta(days=1), day)[1] == s - timedelta(days=1)
    assert L.cycle_for(date(2028, 2, 29), 31)[0] == date(2028, 2, 29)


def test_a_file_from_before_this_version_reads_the_same():
    d = db(10)
    assert "pay_days" not in d["settings"]
    assert L.cycle_for(T, L.pay_rules(d)) == (date(2026, 12, 10), date(2027, 1, 9))
    # مرتب اتسجل بحدود قديمة (يوم القبض اتغيّر قبل كده): لسه بيتقري مع فترته
    d["cycles"] = {"2026-12-12": {"salary": 7000, "confirmed": True}}
    assert L.analyze(d, T)["income"] == 7000 and L.cycle_key(d, T) == "2026-12-12"


def test_broken_pay_days_are_refused_in_a_backup():
    d = db()
    d["settings"]["pay_days"] = [{"day": 1}, {"day": 25, "from": "غلط"}]
    with pytest.raises(L.BadData):
        L.read_backup(json.dumps(d).encode())


# ---------------------------------------------------------------- الصفحة نفسها
from test_unsaved_on_page import KEY, Hub, hub, open_page, press, quick  # noqa: E402,F401
import storage  # noqa: E402


def set_day(at, day, redo=False):
    next(n for n in at.number_input if n.label.startswith("يوم القبض")).set_value(day)
    if redo:
        next(c for c in at.checkbox if "غلط من الأول" in c.label).check()
    return press(at, "💾 حفظ")


def test_changing_the_pay_day_on_the_page_keeps_old_months(hub, monkeypatch):  # noqa: F811
    hub.raw = storage.Store("t", "o/r", data_key=KEY)._encode(db()).encode()
    now = date.today()
    was = past(hub.data(), now)
    at = open_page()
    at = set_day(at, 31)
    d = hub.data()
    assert d["settings"]["pay_day"] == 31 and was.items() <= past(d, now).items()
    assert any("يوم القبض بقى 31" in s.value for s in at.success)
    at = set_day(open_page(), 25, redo=True)
    assert "pay_days" not in hub.data()["settings"] and L.analyze(hub.data(), now, date(2026, 10, 26))["start"] == date(2026, 10, 25)


def test_quick_entry_on_the_page(hub):  # noqa: F811
    at = quick(open_page(), "٢ كيلو تفاح ١٢٠")
    assert hub.amounts() == [120] and not at.warning
    at = quick(at, "2 كيلو تفاح")
    assert hub.amounts() == [120] and any("المبلغ كمان" in e.value for e in at.error)
    at = quick(at, "100 أكل 40 تاكسي")
    assert hub.amounts() == [100, 120] and any("أكتر من رقم" in w.value for w in at.warning)


def test_the_rent_of_a_month_is_saved_whole_from_the_page(hub):  # noqa: F811
    at = quick(open_page(), "ايجار 3500 شهر 1")
    assert hub.amounts() == [3500] and not at.warning
    at = quick(at, "عيش 20 رغيف 10")
    assert 10 in hub.amounts() and any("فسجّلت 10 ج.م" in w.value for w in at.warning)
