"""الحفظ في ملف data/data.json جوه ريبو البرنامج نفسه على GitHub (Contents API).

لو مفيش GITHUB_TOKEN في الـ secrets، بيحفظ في ملف محلي (للتجربة على الكمبيوتر).
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path

import requests

API = "https://api.github.com"


class SaveConflict(Exception):
    pass


class Store:
    def __init__(self, token: str | None, repo: str | None, branch: str = "main",
                 path: str = "data/data.json"):
        self.token, self.repo, self.branch, self.path = token, repo, branch or "main", path
        self.sha: str | None = None
        self.remote = bool(token and repo)
        self.local_file = Path(__file__).parent / path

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
                return json.loads(self.local_file.read_text(encoding="utf-8"))
            return None
        r = requests.get(self._url(), headers=self._h(), params={"ref": self.branch}, timeout=20)
        if r.status_code == 404:
            self.sha = None
            return None
        r.raise_for_status()
        j = r.json()
        self.sha = j["sha"]
        if j.get("content"):
            raw = base64.b64decode(j["content"])
        else:  # ملف أكبر من 1MB — نجيبه raw
            rr = requests.get(j["download_url"], headers=self._h(), timeout=30)
            rr.raise_for_status()
            raw = rr.content
        return json.loads(raw.decode("utf-8"))

    def save(self, data: dict, message: str) -> None:
        text = json.dumps(data, ensure_ascii=False, indent=1)
        if not self.remote:
            self.local_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.local_file.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, self.local_file)
            return
        body = {"message": message[:120], "branch": self.branch,
                "content": base64.b64encode(text.encode("utf-8")).decode()}
        if self.sha:
            body["sha"] = self.sha
        r = requests.put(self._url(), headers=self._h(), json=body, timeout=30)
        if r.status_code in (409, 422) and "sha" in r.text.lower():
            raise SaveConflict(r.text)
        if r.status_code >= 400:
            raise RuntimeError(f"GitHub {r.status_code}: {r.text[:300]}")
        self.sha = r.json()["content"]["sha"]
