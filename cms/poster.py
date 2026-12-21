"""웹 화면의 'CMS에 올리기' 버튼용. 새 게시물을 추가하고 '저장 및 편집 계속'을 한 번 누릅니다(--submit과 같은 동작).

화면 없이(headless) 실행하므로 로그인은 .env의 POGO_ID/POGO_PW 또는 저장된 세션(.auth)으로만 합니다.
"""
import json
from pathlib import Path
from types import SimpleNamespace

from playwright.sync_api import sync_playwright

from .fill_post import (AUTH, CHANNELS, RUNS, BASE, FillError, click_save_and_record, fill,
                        read_back, wait_for_form)
from .md_to_html import convert


def already_posted(channel, title):
    """같은 채널·제목으로 이미 올린 기록(cms/runs)이 있으면 글 번호를 돌려줍니다."""
    for path in sorted(RUNS.glob("*.json")) if RUNS.exists() else []:
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if run.get("post_id") and run.get("input", {}).get("channel") == channel and run["input"].get("title") == title:
            return run["post_id"]
    return None


def validate(channel, title, category, text):
    if channel not in CHANNELS:
        raise FillError("알 수 없는 채널입니다.")
    title_max = CHANNELS[channel][1]
    if not title.strip():
        raise FillError("제목을 입력하세요.")
    if len(title) > title_max:
        raise FillError(f"제목이 {len(title)}자입니다. 이 채널은 최대 {title_max}자입니다.")
    if not category.strip():
        raise FillError("카테고리를 선택하세요.")
    if not text.strip():
        raise FillError("원고가 비어 있습니다.")


def submit_new_post(channel, md_path, title, category, tags):
    """진행 상황을 ('progress', 문장)으로 내보내고, 마지막에 ('result', run dict)를 내보냅니다."""
    app, _ = CHANNELS[channel]
    html = convert(Path(md_path).read_text(encoding="utf-8-sig"))
    args = SimpleNamespace(post_id=None, title=title, category=category, tags=tags or [], thumbnail=None,
                           replace_body=False)
    url = f"{BASE}/pogo/{app}/post/add/"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            context = browser.new_context(storage_state=str(AUTH) if AUTH.exists() else None)
            page = context.new_page()
            yield "progress", "CMS 접속 중"
            page.goto(url, timeout=30000)
            wait_for_form(page, app, wait_manual=False)
            yield "progress", "제목·카테고리·태그·작성자 입력, 본문 주입 중"
            fill(page, args, app, html)
            filled = read_back(page)
            if filled["errors"]:
                raise FillError(f"입력 단계 오류: {filled['errors']}")
            yield "progress", f"입력 확인: 카테고리 {filled['category']}, 태그 {filled['tags']}, 본문 {filled['body_chars']:,}자"
            run = {"url": url, "input": {"channel": channel, "md": str(md_path), "title": title, "category": category,
                                         "tags": tags, "submit": True, "via": "web"}, "filled": filled}
            yield "progress", "'저장 및 편집 계속' 클릭 (1회)"
            click_save_and_record(page, context, run)
            yield "result", run
        finally:
            browser.close()
