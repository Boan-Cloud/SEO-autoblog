"""CMS(pogo) 로그인. 계정은 로컬 .env의 POGO_ID / POGO_PW에서 읽습니다.

계정 값은 화면·로그·파일에 남기지 않습니다. 로그인 후 쿠키만 .auth/cms.json에 저장합니다.
"""
import os
import re
from pathlib import Path
from urllib.parse import urlparse

from app.generate import load_env

ROOT = Path(__file__).resolve().parent.parent
AUTH = ROOT / ".auth" / "cms.json"
BASE = os.environ.get("CMS_BASE_URL", "https://www.boancloud.co.kr").rstrip("/")
LOGIN_WAIT_MS = 10 * 60 * 1000


class LoginError(RuntimeError):
    pass


def credentials():
    load_env()
    return os.environ.get("POGO_ID", "").strip(), os.environ.get("POGO_PW", "")


def has_credentials():
    user, password = credentials()
    return bool(user and password)


def on_login_page(page):
    return "/login/" in urlparse(page.url).path


def ensure_login(page, wait_manual=False, target_path=None):
    """로그인 화면이면 .env 계정으로 로그인합니다. 계정이 없고 wait_manual이면 사람이 창에서 로그인하길 기다립니다."""
    if not on_login_page(page):
        return
    user, password = credentials()
    if user and password:
        page.fill('input[name="username"]', user)
        page.fill('input[name="password"]', password)
        page.press('input[name="password"]', "Enter")
        page.wait_for_load_state("load")
        if on_login_page(page):
            raise LoginError("CMS 로그인에 실패했습니다. .env의 POGO_ID / POGO_PW를 확인하세요.")
    elif wait_manual:
        print("브라우저 창에서 CMS에 로그인해 주세요. (최대 10분 대기)", flush=True)
        pattern = re.compile(target_path or r"^/pogo/")
        page.wait_for_url(lambda u: "/login/" not in urlparse(u).path and bool(pattern.match(urlparse(u).path)),
                          timeout=LOGIN_WAIT_MS)
    else:
        raise LoginError(".env에 POGO_ID / POGO_PW가 없습니다.")
    AUTH.parent.mkdir(exist_ok=True)
    page.context.storage_state(path=str(AUTH))


def check_login():
    """화면 없이 CMS 관리자 첫 화면에 접속해 로그인 여부를 확인합니다. 저장·수정은 하지 않습니다."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            context = browser.new_context(storage_state=str(AUTH) if AUTH.exists() else None)
            page = context.new_page()
            page.goto(f"{BASE}/pogo/", timeout=30000)
            reused = not on_login_page(page)
            ensure_login(page)
            return {"ok": True, "url": page.url, "title": page.title().strip(), "session_reused": reused}
        finally:
            browser.close()


if __name__ == "__main__":
    import json
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(json.dumps(check_login(), ensure_ascii=False))
    except LoginError as e:
        raise SystemExit(f"실패: {e}")
