"""CMS에 올릴 때 쓸 글 제목을 Claude가 원고를 읽고 짓습니다.

원고 생성(generate.py)은 skills.md에 따라 제목을 쓰지 않으므로(제목은 에디터 담당), 올리는 순간에만 별도로 호출합니다.
생성과 같은 백엔드(cli: Claude Code 플랜 / api: API 키)를 씁니다. 실패하면 None을 돌려주고 호출한 쪽이 임시 제목을 씁니다.
"""
import os
import re
import subprocess

from .generate import MODEL, ROOT, backend

CLI_MODEL = "claude-sonnet-5-5"
TIMEOUT = 120  # 초
EXAMPLES = [
    "시스코 ASA·FTD 취약점 CVE-2026-131524 긴급 업데이트 권고",
    "PHP 보안 릴리스 정리와 서버 점검 방법",
]
KINDS = {
    "si": "보안이슈(보안 뉴스·취약점 대응 글)",
    "sc": "시큐어코딩(개발보안 항목 해설 연재 글)",
}


def prompt(markdown, channel, max_len, retry_over=None):
    extra = f"\n이전에 지은 제목이 {retry_over}자로 너무 길었습니다. 더 짧게 지으세요." if retry_over else ""
    return (
        f"아래 원고는 보안클라우드 홈페이지 '{KINDS[channel]}' 게시판에 올릴 글입니다. 이 글의 제목 하나를 지으세요.\n"
        f"- 한국어, 공백 포함 {max_len}자 이내(가능하면 {max_len - 10}자 이내).\n"
        "- 글의 핵심(제품·취약점 번호·주제)이 드러나게 쓰고, 과장·낚시 표현·물음표·따옴표·마침표를 쓰지 않습니다.\n"
        "- 문의 유도 문구, '보안클라우드' 외의 회사명, 피해 기업명은 쓰지 않습니다.\n"
        f"- 제목 스타일 예: {' / '.join(EXAMPLES)}\n"
        "- 도구를 쓰지 않고 원고만 보고 짓습니다.\n"
        f"- 답변은 제목 한 줄만 씁니다. 설명·번호·머리말 금지.{extra}\n\n"
        f"<article>\n{markdown}\n</article>"
    )


def clean(text):
    """모델 답변에서 제목 한 줄만 뽑습니다."""
    for line in (text or "").splitlines():
        line = re.sub(r"^\s*(#+|[-*]|\d+[.)]|제목\s*[:：])\s*", "", line).strip().strip("\"'“”‘’`").strip()
        if line:
            return line.rstrip(".。")
    return ""


def _ask_api(text):
    import anthropic

    response = anthropic.Anthropic().messages.create(
        model=MODEL,
        max_tokens=1000,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": text}],
        timeout=TIMEOUT,
    )
    return "".join(b.text for b in response.content if b.type == "text")


def _ask_cli(text):
    from .claude_cli import find_claude

    env = dict(os.environ)
    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):  # 플랜 사용량으로 과금되도록 제거
        env.pop(key, None)
    done = subprocess.run(
        [find_claude(), "-p", "--model", CLI_MODEL, "--output-format", "text"],
        input=text, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT,
    )
    if done.returncode != 0:
        raise RuntimeError("claude 실행 실패")
    return done.stdout


def suggest_title(markdown, channel, max_len):
    """제목 문자열, 만들지 못했거나 길이를 못 맞추면 None."""
    ask = _ask_cli if backend() == "cli" else _ask_api
    over = None
    for _ in range(2):
        try:
            title = clean(ask(prompt(markdown, channel, max_len, over)))
        except Exception:  # 키·경로가 섞일 수 있어 예외 내용은 쓰지 않습니다.
            return None
        if title and len(title) <= max_len:
            return title
        over = len(title) or None
    return None
