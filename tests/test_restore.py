"""الاسترجاع من نسخة احتياطية: ملف غلط يترفض من غير ما يمسح حاجة. كل البيانات هنا مخترعة."""
import json

import pytest

import logic as L
from storage import Ledger, SaveConflict


def _db(*amounts, prefix="e"):
    d = L.empty_db()
    d["settings"]["salary"] = 9000
    d["expenses"] = [{"id": f"{prefix}{i}", "amount": float(a), "cat": "food", "date": f"2026-12-{i + 1:02d}",
                      "note": "", "ts": "10:00"} for i, a in enumerate(amounts)]
    d["cycles"] = {"2026-12-01": {"salary": 9000.0, "confirmed": True, "extras": [{"id": "x", "amount": 50.0}]}}
    d["prayers"] = {"2026-12-02": [1, 1, 0, 0, 1]}
    return d


def _raw(x):
    return json.dumps(x, ensure_ascii=False, indent=1).encode("utf-8")


def test_a_real_backup_comes_back_as_it_was():
    d = _db(10, 20.5)
    assert L.read_backup(_raw(d)) == d
    assert L.read_backup(b"\xef\xbb\xbf" + _raw(d)) == d          # اتفتح واتحفظ في Notepad
    assert L.read_backup(_raw(L.empty_db()))["expenses"] == []


def _broken(**change):
    d = _db(10, 20)
    d["expenses"][1].update(change)
    return d


@pytest.mark.parametrize("raw", [
    b"", b"   ", b"not json", b"\xff\xfe\x00", b"null", b"[]", b"{}", b"5", b'"text"',
    _raw({"name": "package", "version": "1.0"}), _raw([{"id": "a", "amount": 5}]),
    _raw({"expenses": []}), _raw({"settings": {}}), _raw({"expenses": {}, "settings": {}}),
    _raw({"expenses": [], "settings": {"categories": []}}),
    _raw({"encrypted": "fernet-pbkdf2-v1", "data": "xxxx"}),
    _raw(_broken(amount="20")), _raw(_broken(amount=None)), _raw(_broken(amount=True)), _raw(_broken(amount=float("nan"))),
    _raw(_broken(date="20/12/2026")), _raw(_broken(date=None)), _raw(_broken(cat=None)), _raw(_broken(id="e0")),
    _raw({**_db(1), "cycles": []}), _raw({**_db(1), "cycles": {"x": {}}}), _raw({**_db(1), "prayers": {"2026-12-01": 5}}),
])
def test_any_other_file_is_refused_with_a_reason(raw):
    with pytest.raises(L.BadData) as e:
        L.read_backup(raw)
    assert str(e.value)


def test_an_older_backup_without_the_newer_parts_is_accepted():
    d = _db(10)
    del d["cycles"], d["prayers"], d["settings"]["savings_target"]
    got = L.read_backup(_raw(d))
    assert got["cycles"] == {} and got["prayers"] == {} and got["settings"]["savings_target"] == 0


def test_what_the_restore_would_erase_is_counted():
    now, old = _db(10, 20, 30), _db(10)
    assert [e["amount"] for e in L.lost_by_restore(now, old)] == [20, 30]
    assert L.lost_by_restore(old, now) == []


class _Shared:
    """ملف واحد على GitHub لجهازين (بيرفض الحفظ لو النسخة قديمة)."""

    def __init__(self, data):
        self.data, self.ver = data, 0

    def device(self):
        hub = self

        class Dev:
            seen = None

            def load(self):
                self.seen = hub.ver
                return json.loads(json.dumps(hub.data))

            def save(self, d):
                if self.seen != hub.ver:
                    raise SaveConflict("409")
                hub.data, hub.ver = json.loads(json.dumps(d)), hub.ver + 1
                self.seen = hub.ver
        led = Ledger(Dev(), L.normalize_db, L.check_loaded)
        led.load()
        return led


def test_an_expense_saved_by_another_device_meanwhile_survives_the_restore():
    hub = _Shared(_db(10, 20))
    a, b = hub.device(), hub.device()
    known = {e["id"] for e in a.view()["expenses"]}
    b.add(lambda d: d["expenses"].append({**_db(77)["expenses"][0], "id": "late"}), "x")
    a.add(lambda d: L.restore_into(d, _db(10), known), "استرجاع")
    assert sorted(e["amount"] for e in hub.data["expenses"]) == [10, 77]


@pytest.mark.parametrize("bad", [[1, 2], {"name": "x"}, "text", {"expenses": 5}])
def test_a_wrong_file_on_github_is_an_error_not_an_empty_month(bad):
    hub = _Shared(bad)
    with pytest.raises(L.BadData):
        hub.device()
    assert hub.data == bad


@pytest.mark.parametrize("fine", [None, {}, _db(5)])
def test_new_and_normal_files_still_load(fine):
    assert _Shared(fine).device().loaded
