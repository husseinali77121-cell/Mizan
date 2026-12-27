"""الحفظ في ملف data/data.json جوه ريبو البرنامج نفسه على GitHub (Contents API).

لو مفيش GITHUB_TOKEN في الـ secrets، بيحفظ في ملف محلي (للتجربة على الكمبيوتر).
"""
from __future__ import annotations

import base64
import copy
import json
import os
from pathlib import Path

import requests

API = "https://api.github.com"

# الريبو public: رسالة الـ commit لازم متكشفش أي حاجة عن البيانات (مبالغ/بنود/صلاة).
# كل حفظ بيستخدم نفس الرسالة الثابتة دي.
COMMIT_MESSAGE = "update data"


class SaveConflict(Exception):
    pass


class KeyError_(Exception):
    pass


def _fernet(secret: str):
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=b"mizan-data-v1", iterations=390_000)
    return Fernet(base64.urlsafe_b64encode(kdf.derive(secret.encode("utf-8"))))


class Store:
    """data_key: لو موجود، الملف بيتحفظ مشفّر (Fernet/AES) — ينفع الريبو يبقى public."""

    def __init__(self, token: str | None, repo: str | None, branch: str = "main",
                 path: str = "data/data.json", data_key: str | None = None):
        self.token, self.repo, self.branch, self.path = token, repo, branch or "main", path
        self.sha: str | None = None
        self.remote = bool(token and repo)
        self.local_file = Path(__file__).parent / path
        self.encrypted = bool(data_key)
        self._f = _fernet(data_key) if data_key else None

    # -------------------------------------------------------------- encryption
    def _encode(self, data: dict) -> str:
        if not self._f:
            return json.dumps(data, ensure_ascii=False, indent=1)
        token = self._f.encrypt(json.dumps(data, ensure_ascii=False).encode("utf-8")).decode()
        return json.dumps({"encrypted": "fernet-pbkdf2-v1", "data": token}, indent=1)

    def _decode(self, raw: bytes) -> dict:
        obj = json.loads(raw.decode("utf-8"))
        if isinstance(obj, dict) and obj.get("encrypted"):
            if not self._f:
                raise KeyError_("ملف البيانات مشفّر ومفيش DATA_KEY في الـ Secrets")
            from cryptography.fernet import InvalidToken
            try:
                return json.loads(self._f.decrypt(obj["data"].encode()).decode("utf-8"))
            except InvalidToken:
                raise KeyError_("مفتاح التشفير (DATA_KEY) غلط — مش قادر أفك ملف البيانات") from None
        return obj

    # -------------------------------------------------------------- github
    def _h(self):
        return {"Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28"}

    def _url(self):
        return f"{API}/repos/{self.repo}/contents/{self.path}"

    def load(self) -> dict | None:
        if not self.remote:
            if self.local_file.exists():
                return self._decode(self.local_file.read_bytes())
            return None
        r = requests.get(self._url(), headers=self._h(), params={"ref": self.branch}, timeout=20)
        if r.status_code == 404:
            self.sha = None
            return None
        r.raise_for_status()
        j = r.json()
        if j.get("content"):
            raw = base64.b64decode(j["content"])
        else:  # ملف أكبر من 1MB — نجيبه raw
            rr = requests.get(j["download_url"], headers=self._h(), timeout=30)
            rr.raise_for_status()
            raw = rr.content
        data = self._decode(raw)
        self.sha = j["sha"]  # بعد ما القراءة تنجح بس: الـ sha لازم يفضل بتاع النسخة اللي معانا
        return data

    def save(self, data: dict, message: str | None = None) -> None:
        """يحفظ البيانات. `message` بيتجاهل عمداً — رسالة الـ commit دايماً COMMIT_MESSAGE."""
        text = self._encode(data)
        if not self.remote:
            self.local_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.local_file.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, self.local_file)
            return
        body = {"message": COMMIT_MESSAGE, "branch": self.branch,
                "content": base64.b64encode(text.encode("utf-8")).decode()}
        if self.sha:
            body["sha"] = self.sha
        r = requests.put(self._url(), headers=self._h(), json=body, timeout=30)
        if is_conflict(r.status_code, r.text):
            raise SaveConflict(f"GitHub {r.status_code}: {r.text[:300]}")
        if r.status_code >= 400:
            raise RuntimeError(f"GitHub {r.status_code}: {r.text[:300]}")
        self.sha = r.json()["content"]["sha"]


def is_conflict(status: int, text: str) -> bool:
    """409 = الملف اتغيّر على GitHub (sha قديم) مهما كان نص الرد.
    422 = conflict بس لو الرد بيتكلم عن الـ sha (مثلاً "sha" wasn't supplied / does not match)."""
    if status == 409:
        return True
    return status == 422 and "sha" in (text or "").lower()


class Ledger:
    """البيانات المحفوظة فعلاً على GitHub + التعديلات اللي لسه متحفظتش.

    `saved`   = آخر نسخة GitHub أكّدها (وهي نفسها النسخة اللي `store.sha` بيشاور عليها).
    `pending` = تعديلات فشل حفظها، بالترتيب. بتفضل هنا لحد ما الحفظ ينجح، وبتتعاد كلها
                مع أول حفظ جاي — فمفيش تعديل بيضيع لو جهاز تاني حفظ في النص.
    كل op لازم ينفع يتطبق مرتين من غير ما يتكرر (المصروف ليه id)، لأن الحفظ ممكن يكون
    وصل GitHub والرد هو اللي ضاع.
    """

    def __init__(self, store: Store, normalize=lambda d: d, check=lambda d: None):
        self.store, self.normalize, self.check = store, normalize, check
        self.saved: dict = normalize(None)
        self.loaded = False
        self.pending: list[tuple[str, object]] = []

    def load(self) -> None:
        """يجيب أحدث نسخة. التعديلات اللي لسه متحفظتش بتفضل في pending."""
        data = self.store.load()
        self.check(data)          # ملف مش بتاعنا = خطأ يبان، مش بيانات فاضية يتحفظ فوقها
        self.saved = self.normalize(data)
        self.loaded = True

    def view(self) -> dict:
        """اللي المفروض يظهر على الشاشة: المحفوظ + اللي لسه متحفظش."""
        db = copy.deepcopy(self.saved)
        for _, op in self.pending:
            op(db)
        return db

    def add(self, op, label: str) -> None:
        """يسجّل التعديل ويحاول يحفظه مع أي تعديل قديم مستني. لو فشل، الاستثناء بيطلع
        والتعديل بيفضل في pending."""
        self.pending.append((label, op))
        self.flush()

    def flush(self) -> None:
        if not self.pending:
            return
        if not self.loaded:
            raise RuntimeError("البيانات لسه متقرتش من GitHub")
        db = self.view()
        try:
            self.store.save(db)
        except SaveConflict:
            fresh = self.store.load()
            if fresh is None:
                raise RuntimeError("ملف البيانات مش ظاهر على GitHub") from None
            self.check(fresh)
            # لازم saved يتحدّث مع الـ sha: لو الحفظ التاني فشل، اللي بعده ميكتبش
            # نسخة قديمة فوق اللي الجهاز التاني سجّله
            self.saved = self.normalize(fresh)
            db = self.view()
            self.store.save(db)
        self.saved = db
        self.pending = []
