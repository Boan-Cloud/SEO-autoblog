# 원고 작성 웹사이트 실행 방법

## 처음 한 번
1. python.org에서 Python 3.10 이상을 설치합니다. 설치 화면에서 "Add python.exe to PATH"를 체크합니다.
2. Claude Console(platform.claude.com)에서 결제 수단과 월 지출 한도를 설정합니다. claude.ai 구독과는 별도입니다.
3. 인증은 `ant auth login`(브라우저 로그인) 또는 API 키 중 하나를 씁니다. API 키를 쓰면 Windows의 "계정의 환경 변수 편집"에서 `ANTHROPIC_API_KEY`를 추가합니다. 키를 파일이나 채팅에 적지 않습니다.
4. 새 PowerShell 창을 열고 이 폴더에서 실행합니다. 이미 `.venv` 폴더가 있으면 이 단계는 건너뜁니다.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

## 실행
```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
브라우저에서 http://127.0.0.1:8000 을 엽니다. 종료는 Ctrl+C입니다.

## 참고
- "원고 생성"을 누를 때마다 API 요금이 발생합니다. 화면 아래 검증 메모에 토큰과 검색 횟수가 표시됩니다.
- 규칙 점검만 따로 실행: `.\.venv\Scripts\python -m app.checks drafts\파일.md`
- 피해 기업 실명 목록은 `app\companies.txt`에서 관리합니다.
