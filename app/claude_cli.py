"""Claude Code CLI(`claude -p`)로 원고를 생성합니다. Claude Code에 로그인한 플랜 사용량을 씁니다.

본인 PC에서 본인 계정으로만 사용합니다.
"""
import json
import os
import shutil
import subprocess

from .generate import DRAFT_MARK, ROOT, progress, short, split_output, tool_progress
TIMEOUT = 900  # 초


class CliError(RuntimeError):
    pass


def find_claude():
    path = shutil.which("claude")
    if not path:
        raise CliError("Claude Code(claude 명령)를 찾지 못했습니다. 설치 후 `claude`를 실행해 /login으로 로그인하세요.")
    return path


def generate_cli(prompt, urls=()):
    env = dict(os.environ)
    # API 키가 남아 있으면 Claude Code가 플랜 대신 API로 과금하므로 하위 프로세스에서 제거합니다.
    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        env.pop(key, None)
    command = [
    find_claude(), "-p",
    "--model", "claude-sonnet-5-5",
    "--output-format", "stream-json", "--verbose",
    "--allowedTools", "WebSearch", "WebFetch",
    ]
    yield progress(None, "Claude Code 실행 (claude-sonnet-5-5, 플랜 사용량)")
    process = subprocess.Popen(
        command, cwd=ROOT, env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace",
    )
    # 프롬프트가 길어 명령줄 대신 표준 입력으로 보냅니다.
    process.stdin.write(prompt)
    process.stdin.close()

    result = None
    search = fetch = 0
    try:
        for line in process.stdout:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = event.get("type")
            if kind == "assistant":
                for block in event.get("message", {}).get("content", []):
                    btype = block.get("type")
                    if btype == "tool_use":
                        name = block.get("name")
                        search += name == "WebSearch"
                        fetch += name == "WebFetch"
                        yield tool_progress(name, block.get("input"), urls)
                    elif btype == "thinking" and block.get("thinking"):
                        yield progress(None, f"검토: {short(block['thinking'])}")
                    elif btype == "text" and block.get("text", "").strip():
                        if DRAFT_MARK in block["text"]:
                            yield progress("write", "출처 확인을 마치고 원고 본문 작성 완료")
                        else:
                            yield progress(None, f"메모: {short(block['text'])}")
            elif kind == "user":
                for block in event.get("message", {}).get("content", []):
                    if isinstance(block, dict) and block.get("type") == "tool_result" and block.get("is_error"):
                        yield progress(None, f"도구 오류: {short(block.get('content', ''), 100)}")
            elif event.get("type") == "result":
                result = event
        process.wait(timeout=TIMEOUT)
    finally:
        if process.poll() is None:
            process.kill()

    if result is None:
        error = process.stderr.read().strip()
        raise CliError(f"Claude Code 실행 실패(코드 {process.returncode}): {error[:500] or '출력 없음'}")
    if result.get("is_error"):
        raise CliError(f"Claude Code 오류: {str(result.get('result', ''))[:500]}")

    u = result.get("usage") or {}
    usage = {
        "input": u.get("input_tokens", 0), "output": u.get("output_tokens", 0),
        "cache_read": u.get("cache_read_input_tokens", 0), "cache_write": u.get("cache_creation_input_tokens", 0),
        "search": search, "fetch": fetch,
    }
    draft, memo = split_output(result.get("result", ""))
    yield progress("write", f"원고 {len(draft):,}자 완성 · 검색 {search}회, 조회 {fetch}회")
    yield {"type": "done", "draft": draft, "memo": memo, "usage": usage, "warning": "", "backend": "cli"}
