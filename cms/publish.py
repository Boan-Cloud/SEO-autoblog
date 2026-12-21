"""웹 화면의 'CMS에 올리기'. 마크다운 원고로 pogo에 새 글 1건을 추가합니다.

중복 방지: 같은 채널·같은 본문은 cms/runs/uploaded.json(올린 기록)에 남기고, 다시 올리려 하면 막습니다.
저장 버튼(drafts 파일 저장)과는 연결되어 있지 않습니다.
"""
import hashlib
import json
import queue
import re
import threading
import time
from types import SimpleNamespace

from playwright.sync_api import sync_playwright

from .fill_post import AUTHOR, CHANNELS, RUNS, FillError, click_save_and_record, fill, read_back, wait_for_form
from .md_to_html import convert
from .session import AUTH, BASE, LoginError, has_credentials

LEDGER = RUNS / "uploaded.json"
ledger_lock = threading.Lock()

# CMS 화면의 라벨(spec 참고). 올리는 순간 실제 화면에서 다시 대조하며, 없으면 중단합니다.
OPTIONS = {
    "si": {
        "label": "보안이슈", "title_max": CHANNELS["si"][1],
        "categories": ["보안 이슈", "보안 장비"],
        "tags": ["시큐어코딩", "방화벽", "악성코드", "보안 컨설팅", "해킹사고"],
    },
    "sc": {
        "label": "시큐어코딩", "title_max": CHANNELS["sc"][1],
        "categories": ["SW 개발보안", "입력데이터 검증 및 표현", "보안 기능", "시간 및 상태", "에러처리", "코드오류", "캡슐화", "API 오용"],
        "tags": ["시큐어코딩"],
    },
}


# 버튼 한 번으로 올릴 때 쓰는 기본값. 제목·카테고리·태그는 올린 뒤 CMS에서 수정합니다.
TEMPLATE_CHANNEL = {"news_a": "si", "news_b": "si", "blog": "sc"}
DEFAULTS = {
    "si": {"category": "보안 이슈", "tags": []},
    "sc": {"category": "SW 개발보안", "tags": ["시큐어코딩"]},
}


def defaults_for(template, draft_name):
    """템플릿으로 채널을 정하고, 제목은 파일 이름에서 임시로 만듭니다(예: 2026-12-21-ARTEX.md → [임시] ARTEX)."""
    channel = TEMPLATE_CHANNEL.get(template, "si")
    base = re.sub(r"\.md$", "", (draft_name or "").strip(), flags=re.I)
    base = re.sub(r"^\d{4}-\d{2}-\d{2}-?", "", base)
    base = re.sub(r"[-_]+", " ", base).strip()
    title = f"[임시] {base}" if base else "[임시] 제목 수정 필요"
    return {
        "channel": channel,
        "title": title[: OPTIONS[channel]["title_max"]],
        "category": DEFAULTS[channel]["category"],
        "tags": list(DEFAULTS[channel]["tags"]),
    }


def norm(text):
    return re.sub(r"\s+", "", text or "")


def can_publish():
    return has_credentials() or AUTH.exists()


def content_key(channel, html):
    return hashlib.sha256(f"{channel}\n{html}".encode("utf-8")).hexdigest()


def read_ledger():
    try:
        return json.loads(LEDGER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_ledger(key, entry):
    with ledger_lock:
        data = read_ledger()
        data[key] = entry
        RUNS.mkdir(exist_ok=True)
        LEDGER.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def find_duplicate(channel, markdown):
    """이미 올렸거나 올리는 중 결과를 알 수 없는 같은 본문이 있으면 그 기록을 돌려줍니다."""
    entry = read_ledger().get(content_key(channel, convert(markdown)))
    return entry


def validate(channel, title, category, tags, markdown):
    """문제가 있으면 사유 문자열, 없으면 None."""
    if channel not in OPTIONS:
        return "알 수 없는 채널입니다."
    opt = OPTIONS[channel]
    if not title.strip():
        return "제목을 입력하세요."
    if len(title) > opt["title_max"]:
        return f"제목이 {len(title)}자입니다. {opt['label']}는 {opt['title_max']}자까지입니다."
    if norm(category) not in [norm(c) for c in opt["categories"]]:
        return f"카테고리 '{category}'는 {opt['label']}에 없습니다."
    allowed = [norm(t) for t in opt["tags"]]
    for tag in tags:
        if norm(tag) not in allowed:
            return f"태그 '{tag}'는 {opt['label']}에 없습니다."
    if not convert(markdown):
        return "본문이 비어 있습니다."
    return None


def mismatches(want, got):
    """입력하려던 값과 화면에서 다시 읽은 값을 대조합니다."""
    problems = []
    if got["title"] != want["title"]:
        problems.append("제목")
    if norm(got["category"]) != norm(want["category"]):
        problems.append("카테고리")
    if sorted(norm(t) for t in got["tags"]) != sorted(norm(t) for t in want["tags"]):
        problems.append("태그")
    if got["author"] != AUTHOR:
        problems.append("작성자")
    if got["hook_text"]:
        problems.append("Hook text")
    if got["body_chars"] < 50:
        problems.append("본문")
    if got["errors"]:
        problems.append("폼 오류: " + "; ".join(got["errors"]))
    return problems


def _publish(markdown, channel, title, category, tags, dry_run, source_name):
    app, _ = CHANNELS[channel]
    html = convert(markdown)
    key = content_key(channel, html)
    url = f"{BASE}/pogo/{app}/post/add/"
    args = SimpleNamespace(title=title, post_id=None, category=category, tags=tags, replace_body=True, thumbnail=None)
    want = {"title": title, "category": category, "tags": tags}

    yield {"type": "cms", "detail": "브라우저를 열고 CMS에 접속하는 중"}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            context = browser.new_context(storage_state=str(AUTH) if AUTH.exists() else None)
            page = context.new_page()
            page.goto(url, timeout=30000)
            wait_for_form(page, app, wait_manual=False)
            yield {"type": "cms", "detail": "추가 화면에 입력하는 중 (제목, 카테고리, 태그, 본문)"}
            fill(page, args, app, html)
            filled = read_back(page)
            problems = mismatches(want, filled)
            if problems:
                raise FillError("입력한 값이 화면에서 다르게 읽혔습니다: " + ", ".join(problems) + ". 저장하지 않았습니다.")
            yield {"type": "cms", "detail": f"입력 확인 완료 (본문 {filled['body_chars']:,}자)"}

            if dry_run:
                yield {"type": "cms_done", "dry_run": True, "filled": filled}
                return

            write_ledger(key, {"status": "submitting", "channel": channel, "title": title, "draft": source_name,
                               "time": time.strftime("%Y-%m-%d %H:%M:%S")})
            yield {"type": "cms", "detail": "저장 및 편집 계속 클릭 (1회)"}
            run = {"url": url, "input": {"channel": channel, "title": title, "category": category, "tags": tags,
                                         "source": "web", "draft": source_name}, "filled": filled}
            out = click_save_and_record(page, context, run)
            post_id = run.get("post_id")
            if not post_id:
                raise FillError("저장 결과를 확인하지 못했습니다. CMS 목록에서 글이 생겼는지 확인한 뒤 필요하면 삭제하세요. "
                                "같은 본문은 다시 올리기 전에 확인을 요구합니다.")
            change_url = f"{BASE}/pogo/{app}/post/{post_id}/change/"
            write_ledger(key, {"status": "saved", "post_id": post_id, "url": change_url, "channel": channel, "title": title,
                               "draft": source_name, "time": time.strftime("%Y-%m-%d %H:%M:%S")})
            saved = run.get("saved") or {}
            yield {"type": "cms_done", "dry_run": False, "post_id": post_id, "url": change_url,
                   "saved": saved, "mismatch": mismatches(want, saved) if saved else ["저장 후 값을 읽지 못함"],
                   "record": out.name}
        finally:
            browser.close()


def stream_publish(markdown, channel, title, category, tags, dry_run=False, source_name=None):
    """Playwright는 만든 스레드에서만 쓸 수 있어 전용 스레드에서 실행하고 이벤트만 넘겨받습니다."""
    events = queue.Queue()
    done = object()

    def worker():
        try:
            for event in _publish(markdown, channel, title, category, tags, dry_run, source_name):
                events.put(event)
        except (FillError, LoginError) as e:
            events.put({"type": "error", "message": str(e)})
        except Exception as e:  # 계정·경로 등이 섞일 수 있어 예외 문구 대신 종류만 보여 줍니다.
            events.put({"type": "error", "message": f"CMS 입력 중 오류({type(e).__name__}). 글이 생겼는지 CMS 목록에서 확인하세요."})
        finally:
            events.put(done)

    threading.Thread(target=worker, daemon=True).start()
    while True:
        event = events.get()
        if event is done:
            return
        yield event
