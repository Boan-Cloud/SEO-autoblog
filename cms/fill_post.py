"""CMS(Django 관리자 /pogo/) 게시물 폼 자동 입력. 명세: cms_autofill_spec.md

기본은 검수 모드입니다. 필드를 채운 뒤 브라우저를 열어 둔 채 멈추고, 저장은 사람이 합니다.
--submit을 주면 '저장 및 편집 계속(_continue)'을 한 번만 누르고 저장 결과를 다시 읽어 대조합니다.

예) python -m cms.fill_post --channel si --md drafts/x.md --title "제목" --category "보안 이슈" --tags 방화벽
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from .md_to_html import convert
from .session import AUTH, BASE, LoginError, ensure_login

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "cms" / "runs"
CHANNELS = {  # 채널: (앱 경로, 제목 maxlength) — HTML 스냅샷 기준
    "si": ("security_issues", 50),
    "sc": ("secure_coding", 100),
}
AUTHOR = "gsko"


class FillError(RuntimeError):
    pass


def norm(text):
    return re.sub(r"\s+", "", text or "")


def option_value(page, select_css, label):
    """라벨(공백 무시)로 옵션 값을 찾습니다. 없으면 중단합니다(새 항목은 만들지 않음).
    select_css에 쉼표로 여러 select를 주면 각각의 option을 모두 봅니다."""
    option_css = ", ".join(f"{s.strip()} option" for s in select_css.split(","))
    options = page.eval_on_selector_all(option_css, "els => els.map(e => [e.value, e.textContent.trim()])")
    for value, text in options:
        if value and norm(text) == norm(label):
            return value, text
    raise FillError(f"{select_css}에 '{label}' 항목이 없습니다. 있는 항목: {[t for v, t in options if v]}")


def wait_for_form(page, app, wait_manual=True):
    """로그인 화면이면 .env 계정(POGO_ID/POGO_PW)으로 로그인합니다. 계정이 없으면 wait_manual일 때만 사람이 창에서 로그인하길 기다립니다."""
    try:
        ensure_login(page, wait_manual=wait_manual, target_path=rf"^/pogo/{app}/post/(add|\d+/change)/$")
    except LoginError as e:
        raise FillError(str(e))
    page.wait_for_selector("#post_form .ck-editor__editable", timeout=30000)


def fill(page, args, app, html):
    form = "#post_form"
    page.fill(f"{form} #id_title", args.title)
    if not args.post_id:
        page.fill(f"{form} #id_hook_text", "")  # 규칙: 추가할 때 Hook text는 비움. 수정할 때는 기존 값 유지
    page.select_option(f"{form} #id_author", value=option_value(page, f"{form} #id_author", AUTHOR)[0])
    page.select_option(f"{form} #id_category", value=option_value(page, f"{form} #id_category", args.category)[0])

    if args.tags is not None:
        if page.query_selector("#id_tags_from"):  # SelectFilter2 이중 목록
            for tag in args.tags:
                value, _ = option_value(page, "#id_tags_from, #id_tags_to", tag)
                if page.query_selector(f'#id_tags_from option[value="{value}"]'):
                    page.dblclick(f'#id_tags_from option[value="{value}"]')
        else:
            values = [option_value(page, f"{form} #id_tags", t)[0] for t in args.tags]
            page.select_option(f"{form} #id_tags", value=values)

    if args.post_id and not args.replace_body:
        pass  # 수정 화면에서는 --replace-body 없이 본문을 바꾸지 않습니다.
    else:
        page.evaluate(
            """html => {
                const el = document.querySelector('#post_form .ck-editor__editable');
                el.ckeditorInstance.setData(html);
                const data = el.ckeditorInstance.getData();
                const ta = document.querySelector('#post_form #id_content');
                if (ta.value !== data) ta.value = data;  // 동기화 보강
            }""",
            html,
        )
    if args.thumbnail:
        page.set_input_files(f"{form} #id_head_image", args.thumbnail)


def read_back(page):
    return page.evaluate(
        """() => {
            const f = document.querySelector('#post_form');
            const sel = s => { const o = f.querySelector(s); return o && o.selectedOptions[0] ? o.selectedOptions[0].textContent.trim() : null; };
            const tagBox = document.querySelector('#id_tags_to') || f.querySelector('#id_tags');
            const tags = [...tagBox.options].filter(o => tagBox.id === 'id_tags_to' || o.selected).map(o => o.textContent.trim());
            const ed = f.querySelector('.ck-editor__editable');
            const body = ed && ed.ckeditorInstance ? ed.ckeditorInstance.getData() : f.querySelector('#id_content').value;
            return {
                title: f.querySelector('#id_title').value,
                hook_text: f.querySelector('#id_hook_text').value,
                author: sel('#id_author'), category: sel('#id_category'), tags,
                body_chars: body.length,
                body_tags: Object.fromEntries(['h2','h3','strong','em','blockquote','ol','ul','pre','table','hr','a'].map(t => [t, (body.match(new RegExp('<' + t + '[ >]', 'g')) || []).length])),
                errors: [...document.querySelectorAll('.errornote, .errorlist li')].map(e => e.textContent.trim()),
            };
        }"""
    )


def click_save_and_record(page, context, run):
    """'저장 및 편집 계속'을 한 번만 누르고 저장 결과를 다시 읽어 run에 담고 cms/runs/에 기록합니다. 기록 파일 경로를 돌려줍니다."""
    page.click('#post_form button[name="_continue"]')  # 한 번만 클릭(중복 글 방지)
    page.wait_for_load_state("load")
    match = re.search(r"/post/(\d+)/change/", page.url)
    run["after_url"] = page.url
    if page.query_selector("#post_form .ck-editor__editable"):
        page.wait_for_timeout(1000)
        run["saved"] = read_back(page)
    run["messages"] = [e.inner_text().strip() for e in page.query_selector_all(".messagelist li, [role=alert]")]
    run["post_id"] = int(match.group(1)) if match else None
    RUNS.mkdir(exist_ok=True)
    out = RUNS / f"{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    context.storage_state(path=str(AUTH))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--channel", choices=CHANNELS, required=True)
    p.add_argument("--post-id", type=int, help="수정할 글 번호. 없으면 새 글 추가")
    p.add_argument("--md", required=True, help="원고 마크다운 파일")
    p.add_argument("--title", required=True)
    p.add_argument("--category", required=True)
    p.add_argument("--tags", nargs="*", default=None, help="태그 라벨. 생략하면 건드리지 않음")
    p.add_argument("--thumbnail", help="썸네일 이미지 파일")
    p.add_argument("--replace-body", action="store_true", help="수정 화면에서 본문 교체 허용")
    p.add_argument("--submit", action="store_true", help="'저장 및 편집 계속'을 한 번 누름")
    p.add_argument("--yes", action="store_true", help="--submit 확인 질문 생략")
    args = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    app, title_max = CHANNELS[args.channel]
    if len(args.title) > title_max:
        raise SystemExit(f"제목이 {len(args.title)}자입니다. {args.channel} 최대 {title_max}자")
    html = convert(Path(args.md).read_text(encoding="utf-8-sig"))
    if not html:
        raise SystemExit("본문이 비어 있습니다.")
    url = f"{BASE}/pogo/{app}/post/{f'{args.post_id}/change' if args.post_id else 'add'}/"

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False)
        context = browser.new_context(storage_state=str(AUTH) if AUTH.exists() else None)
        page = context.new_page()
        page.goto(url)
        wait_for_form(page, app)

        run = {"url": url, "input": {k: v for k, v in vars(args).items() if k != "yes"}}
        if args.post_id:  # 수정 전 값 백업
            run["before"] = read_back(page)
        fill(page, args, app, html)
        run["filled"] = read_back(page)
        print(json.dumps(run["filled"], ensure_ascii=False, indent=2), flush=True)

        if not args.submit:
            print("검수 모드: 브라우저에서 확인 후 직접 저장하세요. 창을 닫으면 종료합니다.", flush=True)
            page.wait_for_event("close", timeout=0)
            return
        if not args.yes and input("저장 및 편집 계속을 누를까요? (yes) ").strip() != "yes":
            raise SystemExit("저장하지 않았습니다.")

        out = click_save_and_record(page, context, run)
        print(json.dumps({k: run.get(k) for k in ("post_id", "after_url", "messages", "saved")}, ensure_ascii=False, indent=2))
        print(f"기록: {out}")
        browser.close()
        if not run["post_id"]:
            raise SystemExit("저장 결과를 확인하지 못했습니다. 화면의 오류를 확인하세요.")


if __name__ == "__main__":
    try:
        main()
    except FillError as e:
        raise SystemExit(f"중단: {e}")
