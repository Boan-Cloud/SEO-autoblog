"""로컬 전용 원고 작성 화면. 실행: uvicorn app.main:app --host 127.0.0.1 --port 8000"""
import json
import logging
import re
import threading
from pathlib import Path

import anthropic
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .checks import check
from .claude_cli import CliError
from .generate import TEMPLATES, backend, generate, progress

ROOT = Path(__file__).resolve().parent.parent
DRAFTS = ROOT / "drafts"
NAME = re.compile(r"[0-9A-Za-z가-힣][0-9A-Za-z가-힣 ._()-]{0,100}\.md")

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
# 다른 웹사이트가 이 서버를 호출하지 못하도록 Host를 제한합니다(DNS rebinding 방지).
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
busy = threading.Lock()  # 중복 클릭으로 과금이 두 번 되지 않도록 한 번에 한 건만 생성


def own_page(x_autoblog: str = Header(default="")):
    """사용자 정의 헤더를 요구하면 외부 사이트의 요청은 브라우저가 막습니다."""
    if x_autoblog != "1":
        raise HTTPException(403, "허용되지 않은 요청입니다.")


class GenerateRequest(BaseModel):
    article: str = Field(min_length=10, max_length=50000)
    template: str


class CheckRequest(BaseModel):
    text: str
    template: str | None = None


class SaveRequest(BaseModel):
    name: str
    text: str
    overwrite: bool = False


def draft_path(name):
    if not NAME.fullmatch(name):
        raise HTTPException(400, "파일 이름은 한글, 영문, 숫자로 시작하고 .md로 끝나야 합니다.")
    return DRAFTS / name


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/logo.png")
def logo():
    return FileResponse(ROOT / "BOANCLOUD Logo.png", media_type="image/png")


@app.post("/api/generate", dependencies=[Depends(own_page)])
def api_generate(body: GenerateRequest):
    if body.template not in TEMPLATES:
        raise HTTPException(400, "알 수 없는 템플릿입니다.")
    if not busy.acquire(blocking=False):
        raise HTTPException(409, "이미 생성 중입니다.")

    def stream():
        try:
            for event in generate(body.article, body.template):
                if event["type"] == "done":
                    yield json.dumps(progress("check", "skills.md 금지 표현·실명·분량·CVE 형식 점검 중"), ensure_ascii=False) + "\n"
                    event["issues"] = check(event["draft"], body.template)
                    found = len(event["issues"])
                    yield json.dumps(progress("check", f"점검 완료: {found}건 발견" if found else "점검 완료: 문제 없음"), ensure_ascii=False) + "\n"
                yield json.dumps(event, ensure_ascii=False) + "\n"
        except anthropic.AuthenticationError:
            yield error_line("API 인증에 실패했습니다. API 키 또는 로그인을 확인하세요.")
        except anthropic.PermissionDeniedError as e:
            yield error_line(f"권한이 없습니다: {e.message}")
        except anthropic.RateLimitError:
            yield error_line("사용량 제한에 걸렸습니다. 잠시 후 다시 시도하세요.")
        except anthropic.APIStatusError as e:
            yield error_line(f"API 오류({e.status_code}): {e.message}")
        except anthropic.APIConnectionError:
            yield error_line("API에 연결하지 못했습니다. 네트워크를 확인하세요.")
        except CliError as e:
            yield error_line(str(e))
        except Exception as e:
            logging.exception("generate failed")
            yield error_line(f"생성 실패: {e}")
        finally:
            busy.release()

    return StreamingResponse(stream(), media_type="application/x-ndjson")


def error_line(message):
    return json.dumps({"type": "error", "message": message}, ensure_ascii=False) + "\n"


@app.get("/api/backend", dependencies=[Depends(own_page)])
def api_backend():
    if backend() == "cli":
        return {"backend": "cli", "label": "Claude Code 플랜 사용량"}
    return {"backend": "api", "label": "Claude API 키 (Console 청구)"}


NAVER_BLOCKED = "네이버가 AI·자동 접속을 차단하고 있어 현재 사용할 수 없습니다."


@app.get("/api/targets", dependencies=[Depends(own_page)])
def api_targets():
    """시작 화면의 채널 탭. 계정 값은 내보내지 않고 설정 여부만 알려 줍니다."""
    from cms.session import has_credentials

    ready = has_credentials()
    return {
        "blog": {"label": "네이버 블로그 (blog)", "enabled": False, "reason": NAVER_BLOCKED},
        "pogo": {"label": "CMS 접속 (pogo)", "enabled": ready,
                 "reason": "" if ready else ".env에 POGO_ID와 POGO_PW를 넣고 서버를 다시 켜 주세요."},
    }


@app.post("/api/targets/{target}/check", dependencies=[Depends(own_page)])
def api_target_check(target: str):
    if target == "blog":
        raise HTTPException(403, NAVER_BLOCKED)
    if target != "pogo":
        raise HTTPException(404, "알 수 없는 채널입니다.")
    from cms.session import LoginError, check_login

    try:
        return check_login()
    except LoginError as e:
        raise HTTPException(401, str(e))
    except Exception as e:
        logging.exception("pogo check failed")
        raise HTTPException(502, f"CMS 접속 확인 실패: {type(e).__name__}")


cms_busy = threading.Lock()  # CMS에는 한 번에 한 건만 올립니다(더블클릭 중복 방지)


class CmsSubmitRequest(BaseModel):
    text: str = Field(min_length=10, max_length=200000)
    template: str = "news_b"     # 템플릿으로 채널(보안이슈/시큐어코딩)을 정합니다
    force: bool = False          # 같은 본문을 이미 올렸어도 다시 올림(사용자가 토스트의 버튼을 눌렀을 때만)
    dry_run: bool = False        # 입력만 해 보고 저장하지 않음(시험용, 화면에는 없음)
    draft_name: str | None = None


@app.post("/api/cms/submit", dependencies=[Depends(own_page)])
def api_cms_submit(body: CmsSubmitRequest):
    """pogo에 새 글 1건을 바로 추가합니다. 제목·카테고리·태그는 기본값으로 올리고 CMS에서 고칩니다.
    '저장' 버튼(drafts 파일 저장)과는 별개의 동작입니다."""
    from cms.publish import can_publish, defaults_for, find_duplicate, stream_publish, validate

    if not can_publish():
        raise HTTPException(400, ".env에 POGO_ID와 POGO_PW를 넣고 서버를 다시 켜 주세요.")
    d = defaults_for(body.template, body.draft_name)
    problem = validate(d["channel"], d["title"], d["category"], d["tags"], body.text)
    if problem:
        raise HTTPException(400, problem)
    issues = check(body.text)  # 올리는 것을 막지는 않고, 완료 알림에 건수만 알려 줍니다
    duplicate = find_duplicate(d["channel"], body.text)
    if duplicate and not body.dry_run and not body.force:
        raise HTTPException(409, {"code": "duplicate", "message": "같은 본문을 이미 올렸습니다.", "entry": duplicate})
    if not cms_busy.acquire(blocking=False):
        raise HTTPException(409, {"code": "busy", "message": "이미 CMS에 올리는 중입니다."})

    def stream():
        try:
            # 제목은 Claude가 원고를 읽고 짓습니다. 실패하면 파일 이름 기반 임시 제목으로 올립니다.
            from cms.publish import OPTIONS
            from .titles import suggest_title

            yield json.dumps({"type": "cms", "detail": "Claude가 제목을 짓는 중"}, ensure_ascii=False) + "\n"
            title = suggest_title(body.text, d["channel"], OPTIONS[d["channel"]]["title_max"])
            if title and not validate(d["channel"], title, d["category"], d["tags"], body.text):
                d["title"] = title
                yield json.dumps({"type": "cms", "detail": f"제목: {title}"}, ensure_ascii=False) + "\n"
            else:
                title = None
                yield json.dumps({"type": "cms", "detail": f"제목을 짓지 못해 임시 제목을 씁니다: {d['title']}"}, ensure_ascii=False) + "\n"
            for event in stream_publish(body.text, d["channel"], d["title"], d["category"], d["tags"],
                                        dry_run=body.dry_run, source_name=body.draft_name):
                if event.get("type") == "cms_done":
                    event["issues"] = len(issues)
                    event["title"] = d["title"]
                    event["title_temp"] = title is None
                    event["channel_label"] = d["channel"]
                yield json.dumps(event, ensure_ascii=False) + "\n"
        finally:
            cms_busy.release()

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.post("/api/check", dependencies=[Depends(own_page)])
def api_check(body: CheckRequest):
    return check(body.text, body.template)


@app.get("/api/drafts", dependencies=[Depends(own_page)])
def list_drafts():
    return sorted((p.name for p in DRAFTS.glob("*.md")), reverse=True)


@app.get("/api/drafts/{name}", dependencies=[Depends(own_page)])
def read_draft(name: str):
    path = draft_path(name)
    if not path.is_file():
        raise HTTPException(404, "파일이 없습니다.")
    return {"text": path.read_text(encoding="utf-8-sig")}


@app.post("/api/drafts", dependencies=[Depends(own_page)])
def save_draft(body: SaveRequest):
    path = draft_path(body.name)
    if path.exists() and not body.overwrite:
        raise HTTPException(409, "같은 이름의 파일이 있습니다.")
    DRAFTS.mkdir(exist_ok=True)
    path.write_text(body.text, encoding="utf-8", newline="\n")
    return {"saved": body.name}
