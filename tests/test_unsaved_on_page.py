"""الصفحة نفسها مع GitHub وهمي: المصروف يبان محفوظ لما يتحفظ فعلاً بس، وميضيعش لو الحفظ فشل."""
import base64
import hashlib
import json
from pathlib import Path

import pytest
import requests

import logic
import storage

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = str(Path(__file__).resolve().parent.parent / "app.py")
KEY = "test-key"


class Reply:
    def __init__(self, status, payload=None):
        self.status_code, self._p = status, payload or {}
        self.text = json.dumps(self._p)

    def json(self):
        return self._p

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


class Hub:
    """ملف واحد على GitHub. fail_puts = عدد مرات الحفظ اللي تفشل، lose_reply = يتحفظ والرد يضيع."""

    def __init__(self):
        db = logic.empty_db()
        db["settings"]["salary"] = 10000
        self.online, self.fail_puts, self.lose_reply = True, 0, False
        self.raw = storage.Store("t", "o/r", data_key=KEY)._encode(db).encode()

    def sha(self):
        return hashlib.sha1(self.raw).hexdigest()

    def get(self, url, **k):
        if not self.online:
            raise requests.ConnectionError("no network")
        return Reply(200, {"sha": self.sha(), "content": base64.b64encode(self.raw).decode()})

    def put(self, url, json=None, **k):
        if not self.online:
            raise requests.ConnectionError("no network")
        if json.get("sha") != self.sha():
            return Reply(409)
        if self.fail_puts:
            self.fail_puts -= 1
            return Reply(502)
        self.raw = base64.b64decode(json["content"])
        if self.lose_reply:
            self.lose_reply = False
            raise requests.ReadTimeout("reply lost")
        return Reply(200, {"content": {"sha": self.sha()}})

    def data(self):
        return storage.Store("t", "o/r", data_key=KEY)._decode(self.raw)

    def amounts(self):
        return sorted(e["amount"] for e in self.data()["expenses"])


@pytest.fixture
def hub(monkeypatch):
    h = Hub()
    monkeypatch.setattr(storage.requests, "get", h.get)
    monkeypatch.setattr(storage.requests, "put", h.put)
    return h


def open_page():
    at = AppTest.from_file(APP, default_timeout=60)
    at.secrets.update(GITHUB_TOKEN="t", GITHUB_REPO="o/r", DATA_KEY=KEY)
    return at.run()


def press(at, label):
    next(b for b in at.button if b.label == label).click()
    at.run()
    assert not at.exception
    return at


def quick(at, text):
    at.text_input[0].set_value(text)
    return press(at, "سجّل")


def detailed(at, amount):
    next(n for n in at.number_input if n.label == "المبلغ").set_value(amount)
    return press(at, "➕ سجّل المصروف")


def text(at):
    return "\n".join(m.value for m in at.markdown)


def unsaved(at):
    return [e.value for e in at.error if "لسه متحفظش" in e.value]


@pytest.mark.parametrize("enter", [lambda at: quick(at, "111 أكل"), lambda at: detailed(at, 111)])
def test_failed_save_says_so_at_once_and_next_save_keeps_it(hub, enter):
    a, b = open_page(), open_page()
    hub.online = False
    enter(a)
    assert len(unsaved(a)) == 1 and "111" in unsaved(a)[0] and not a.success
    assert "⏳ لسه متحفظش" in text(a) and hub.amounts() == []

    hub.online = True
    quick(b, "50 تاكسي")
    quick(a, "222 دوا")
    assert hub.amounts() == [50, 111, 222]
    assert not unsaved(a) and "⏳" not in text(a) and len(a.success) == 1


def test_retry_button(hub):
    a = open_page()
    hub.online = False
    quick(a, "111 أكل")
    press(a, "🔄 احفظ دلوقتي")
    assert unsaved(a) and hub.amounts() == []
    hub.online = True
    press(a, "🔄 احفظ دلوقتي")
    assert not unsaved(a) and hub.amounts() == [111]


def test_saved_but_reply_lost_is_not_counted_twice(hub):
    a = open_page()
    hub.lose_reply = True
    quick(a, "111 أكل")
    assert unsaved(a) and hub.amounts() == [111]
    press(a, "🔄 احفظ دلوقتي")
    assert not unsaved(a) and hub.amounts() == [111]


def test_failure_right_after_a_conflict_does_not_erase_the_other_device(hub):
    a, b = open_page(), open_page()
    quick(b, "50 تاكسي")
    hub.fail_puts = 1  # a: تعارض، بعدين قراءة ناجحة، بعدين الحفظ التاني يفشل
    quick(a, "111 أكل")
    assert unsaved(a)
    quick(a, "222 دوا")
    assert hub.amounts() == [50, 111, 222]


def test_refresh_from_github_keeps_what_is_not_saved_yet(hub):
    a, b = open_page(), open_page()
    hub.online = False
    quick(a, "111 أكل")
    hub.online = True
    quick(b, "50 تاكسي")
    press(a, "🔄 تحديث من GitHub")
    assert unsaved(a) and "111" in text(a) and "50" in text(a)
    press(a, "🔄 احفظ دلوقتي")
    assert hub.amounts() == [50, 111]


def test_failed_delete_and_extra_income_are_flagged_and_kept(hub):
    a = open_page()
    quick(a, "111 أكل")
    hub.online = False
    next(b for b in a.button if (b.key or "").startswith("del_")).click()
    a.run()
    assert "حذف مصروف" in unsaved(a)[0]
    a.number_input(key="xa").set_value(700)
    press(a, "➕ أضف الدخل")
    assert "دخل إضافي" in unsaved(a)[0]
    hub.online = True
    press(a, "🔄 احفظ دلوقتي")
    db = hub.data()
    assert db["expenses"] == []
    assert [x["amount"] for c in db["cycles"].values() for x in c.get("extras", [])] == [700]


def test_home_figures_move_with_the_expense(hub):
    a = open_page()
    quick(a, "500 أكل")
    assert "<small>صرفت</small><b>500 ج.م</b>" in text(a)
    assert "<small>فاضل معاك</small><b>9,500 ج.م</b>" in text(a)
    assert "مصروفات الفترة (500 ج.م)" in text(a)
    assert a.success and "9,500" in a.success[0].value
    a.run()
    assert not a.success  # رسالة النجاح مرة واحدة، متتكررش مع كل ضغطة


def test_page_open_during_the_update_reads_the_file_again(hub):
    """الصفحة المفتوحة من النسخة اللي فاتت معاها db من غير ledger: ممنوع تكتب ملف فاضي."""
    b = open_page()
    quick(b, "50 تاكسي")
    a = AppTest.from_file(APP, default_timeout=60)
    a.secrets.update(GITHUB_TOKEN="t", GITHUB_REPO="o/r", DATA_KEY=KEY)
    old = storage.Store("t", "o/r", data_key=KEY)
    a.session_state["db"], a.session_state["store"] = logic.normalize_db(old.load()), old
    a.run()
    quick(a, "111 أكل")
    assert hub.amounts() == [50, 111] and hub.data()["settings"]["salary"] == 10000


# ── الاسترجاع من نسخة احتياطية ──
RESTORE = "⚠️ استبدل البيانات الحالية بالنسخة دي"


def upload(at, raw):
    at.file_uploader[0].upload("backup.json", raw, "application/json")
    at.run()
    assert not at.exception
    return at


@pytest.mark.parametrize("raw", [b"", b"{}", b"[]", b'{"name": "other", "version": "1"}'])
def test_a_wrong_backup_file_changes_nothing(hub, raw):
    a = open_page()
    quick(a, "111 أكل")
    upload(a, raw)
    assert any("مترفض" in e.value for e in a.error)
    assert RESTORE not in [b.label for b in a.button]
    assert hub.amounts() == [111] and hub.data()["settings"]["salary"] == 10000


def test_restoring_an_older_backup_asks_before_erasing(hub):
    a = open_page()
    quick(a, "111 أكل")
    backup = json.dumps(hub.data()).encode()
    quick(a, "222 دوا")
    upload(a, backup)
    button = next(b for b in a.button if b.label == RESTORE)
    assert button.disabled and any("1 مصروف" in w.value for w in a.warning)
    next(c for c in a.checkbox if "امسح" in c.label).check()
    a.run()
    press(a, RESTORE)
    assert hub.amounts() == [111]


def test_restoring_what_is_missing_needs_no_question(hub):
    a = open_page()
    quick(a, "111 أكل")
    backup = json.dumps(hub.data()).encode()
    next(b for b in a.button if (b.key or "").startswith("del_")).click()
    a.run()
    assert hub.amounts() == []
    upload(a, backup)
    press(a, RESTORE)
    assert hub.amounts() == [111]
