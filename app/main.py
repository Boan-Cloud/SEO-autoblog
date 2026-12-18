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
