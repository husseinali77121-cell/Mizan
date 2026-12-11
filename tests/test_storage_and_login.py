import json

import pytest

import logic
import storage
from storage import COMMIT_MESSAGE, SaveConflict, Store, is_conflict, save_with_retry


class Resp:
    def __init__(self, status, payload=None, text=None):
        self.status_code = status
        self._payload = payload or {}
        self.text = text if text is not None else json.dumps(self._payload)

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def remote_store():
    s = Store("tok", "o/r")
    s.sha = "old"
    return s


def test_commit_message_is_fixed_and_generic(monkeypatch):
    sent = []

    def put(url, headers=None, json=None, timeout=None):
        sent.append(json)
        return Resp(201, {"content": {"sha": "new"}})

    monkeypatch.setattr(storage.requests, "put", put)
    s = remote_store()
    s.save({"expenses": [{"amount": 200, "cat": "groceries"}]}, "مصروف 200 groceries")
    s.save({"x": 1})
    assert [b["message"] for b in sent] == [COMMIT_MESSAGE, COMMIT_MESSAGE]
    assert COMMIT_MESSAGE == "update data"
    assert s.sha == "new"


@pytest.mark.parametrize("status,text,expected", [
    (409, '{"message":"data/data.json does not match abc"}', True),
    (409, "", True),
    (422, '{"message":"Invalid request.\\n\\n\\"sha\\" wasn\'t supplied."}', True),
    (422, '{"message":"content is not valid Base64"}', False),
    (500, "sha", False),
])
def test_is_conflict(status, text, expected):
    assert is_conflict(status, text) is expected


def test_409_without_sha_text_raises_conflict(monkeypatch):
    monkeypatch.setattr(storage.requests, "put",
                        lambda *a, **k: Resp(409, text='{"message":"Conflict"}'))
    with pytest.raises(SaveConflict):
        remote_store().save({})


def test_422_other_error_is_not_conflict(monkeypatch):
    monkeypatch.setattr(storage.requests, "put",
                        lambda *a, **k: Resp(422, text='{"message":"bad content"}'))
    with pytest.raises(RuntimeError):
        remote_store().save({})


class FakeStore:
    def __init__(self, fail_times, remote):
        self.fail_times, self.remote_db, self.saved, self.loads = fail_times, remote, [], 0

    def save(self, data, message=None):
        if self.fail_times:
            self.fail_times -= 1
            raise SaveConflict("409")
        self.saved.append(json.loads(json.dumps(data)))

    def load(self):
        self.loads += 1
        return json.loads(json.dumps(self.remote_db))


def add(x):
    def op(d):
        if x not in d["items"]:
            d["items"].append(x)
    return op


def test_retry_once_after_conflict_merges_onto_fresh_copy():
    fs = FakeStore(1, {"items": ["from-other-device"]})
    out = save_with_retry(fs, {"items": []}, add("mine"))
    assert fs.loads == 1
    assert out == {"items": ["from-other-device", "mine"]} == fs.saved[-1]


def test_second_conflict_raises_and_keeps_pending_edit():
    fs = FakeStore(2, {"items": []})
    local = {"items": []}
    with pytest.raises(SaveConflict):
        save_with_retry(fs, local, add("mine"))
    assert local == {"items": ["mine"]}
    assert fs.saved == []


def test_login_token_roundtrip_and_expiry():
    now = 1_800_000_000
    tok = logic.make_login_token("pw", now)
    assert logic.check_login_token(tok, "pw", now)
    assert logic.check_login_token(tok, "pw", now + 29 * 86400)
    assert not logic.check_login_token(tok, "pw", now + 31 * 86400)
    assert not logic.check_login_token(tok, "other-pw", now)


def test_login_token_tamper_and_garbage():
    now = 1_800_000_000
    tok = logic.make_login_token("pw", now)
    issued, sig = tok.split(".")
    assert not logic.check_login_token(f"{int(issued) + 86400 * 60}.{sig}", "pw", now + 86400 * 60)
    for bad in ["", "abc", "1.2.3", None, "x.y"]:
        assert not logic.check_login_token(bad, "pw", now)
