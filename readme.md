# 원고 작성 웹사이트 실행 방법

## 처음 한 번
1. Python 3.10 이상이 필요합니다. 이미 `.venv`가 만들어져 있는 경우 2번은 건너뛰어도 됩니다.
2. 새로 설치하는 경우 이 폴더에서 실행합니다.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

3. 원고 생성 방식을 아래 둘 중 하나로 준비합니다.

## 원고 생성 방식

### 방식 A: Claude Code 플랜 사용량 (기본)
claude.ai 플랜(Pro, Max 등) 사용량으로 원고를 만듭니다. 별도 API 요금이 없습니다.

1. Claude Code를 설치합니다(설치 방법: https://code.claude.com/docs).
2. 새 PowerShell 창에서 `claude`를 실행하고 `/login`으로 플랜 계정에 로그인합니다. 로그인되면 `/exit`로 나옵니다.
3. 새 PowerShell 창에서 `claude --version`이 동작하는지 확인합니다. 웹사이트는 이 `claude` 명령을 호출합니다.

- 웹사이트가 `claude -p`를 실행하고, Claude Code의 웹 검색·웹 조회만 허용합니다.
- 실행할 때 API 키 환경 변수를 넘기지 않으므로 항상 플랜 사용량으로 처리됩니다.
- 플랜 한도를 평소 Claude Code·claude.ai 사용과 함께 씁니다. 원고를 많이 만들면 다른 작업에 쓸 한도가 줄어듭니다.
- 본인 PC에서 본인 계정으로만 사용합니다. 다른 사람에게 이 웹사이트를 제공하지 않습니다.

### 방식 B: Claude API 키 (Console 청구)
1. Claude Console(platform.claude.com)에서 API 키를 발급하고, 결제 수단과 월 지출 한도를 설정합니다.
2. `.env`를 만들고 `ANTHROPIC_API_KEY=` 뒤에 키를 붙여넣습니다. 서버가 시작할 때 이 파일을 읽습니다.
   - `.env`는 `.gitignore`로 제외되어 있습니다. 본인 키가 외부로 노출되지 않게 주의하세요.
- API 사용료는 claude.ai 구독과 별개로 Console 조직에 청구됩니다.

### 방식 고르기
`.env`에 `AUTOBLOG_BACKEND=cli` 또는 `AUTOBLOG_BACKEND=api`를 적습니다. 적지 않으면 `ANTHROPIC_API_KEY`가 있을 때 B, 없을 때 A를 씁니다. 현재 방식은 화면 오른쪽 위에 표시됩니다.

## 실행
```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
브라우저에서 http://127.0.0.1:8000 을 엽니다. 종료는 Ctrl+C입니다. `app` 폴더의 파이썬 코드나 `.env`를 바꾸면 서버를 다시 켜야 합니다.

## 사용
- "원문 기사 링크"에 기사 URL을 넣습니다. 여러 개면 한 줄에 하나씩 넣습니다. Claude가 링크를 직접 열어 읽고, 벤더 권고·NVD·KISA 같은 1차 출처를 찾아 확인합니다.
- 로그인이 필요하거나 자동 접근을 막는 사이트는 열리지 않을 수 있습니다. 이때는 기사 본문을 그대로 붙여넣습니다.
- "원고 생성"을 누를 때마다 방식 A는 플랜 사용량, 방식 B는 API 요금이 나갑니다. 검증 메모 아래에 토큰과 검색·조회 횟수가 표시됩니다.
- 규칙 점검만 따로 실행: `.\.venv\Scripts\python -m app.checks drafts\파일.md`
- 피해 기업 실명 목록은 `app\companies.txt`에서 관리합니다.
