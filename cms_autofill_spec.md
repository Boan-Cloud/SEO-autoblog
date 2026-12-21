# CMS 게시물 폼 자동 입력 명세

대상: 보안클라우드 관리자 `https://www.boancloud.co.kr/pogo/` (Django 관리자 + Unfold 테마 + django-ckeditor-5)
근거: `news/si_post_change.html`, `news/sc_post_add.html`, `news/sc_post_change.html` 스냅샷
구현: `cms/fill_post.py`(폼 입력), `cms/md_to_html.py`(원고 변환)

> `news/si_post_add.html`은 빈 파일(0바이트)이었습니다. 보안이슈 추가 화면은 보안이슈 수정 화면과 시큐어코딩 추가 화면으로 추론했습니다.

## 1. 화면과 폼

| 채널 | 추가 | 수정 | 제목 최대 길이 |
|---|---|---|---|
| 보안이슈 `si` | `/pogo/security_issues/post/add/` | `/pogo/security_issues/post/{N}/change/` | 50자 |
| 시큐어코딩 `sc` | `/pogo/secure_coding/post/add/` | `/pogo/secure_coding/post/{N}/change/` | 100자 |

- 폼: `<form id="post_form" method="post" enctype="multipart/form-data" novalidate>`. `action`이 없어 현재 주소로 전송합니다.
- `novalidate`라 브라우저는 필수값을 검사하지 않고 서버가 검사합니다.
- 로그인: 아이디·비밀번호 폼 `/pogo/login/?next=…`. 로그아웃은 `POST /pogo/logout/`입니다.

## 2. 필드

| 필드 | 선택자 | 위젯 | 필수 | 추가 화면 | 수정 화면 |
|---|---|---|---|---|---|
| 제목 | `#post_form #id_title` (`title`) | text | 예 | 빈 값 | 기존 제목이 들어 있음 |
| Hook text | `#id_hook_text` (`hook_text`) | text, 최대 100자 | 아니오 | **비워 둠** | 기존 값 유지(시큐어코딩 글에는 값이 있는 경우가 있음) |
| 본문 | `#id_content` (`content`) | 숨김 textarea + CKEditor 5 클래식 | 예 | 빈 값 | 기존 HTML 본문. 교체는 `--replace-body`일 때만 |
| 썸네일 | `#id_head_image` (`head_image`) | file, `accept="image/*"`, 숨김 | 아니오(서버 확인 필요) | 빈 값 | 기존 이미지 유지. 새 파일을 고르면 교체, `head_image-clear`("취소")를 체크하면 삭제 |
| 작성자 | `#id_author` (`author`) | select, 옵션 `gsko` 하나 | 예 | 선택 표시 없음 | `gsko` 선택됨 |
| 카테고리 | `#id_category` (`category`) | select | 예 | "Select value" | 기존 값 선택됨 |
| 태그 | `#id_tags` (`tags`) | 다중 select → Django SelectFilter2 좌우 목록(`#id_tags_from` → `#id_tags_to`) | 아니오 | 선택 없음 | 기존 태그 선택됨 |

### 카테고리·태그 라벨
옵션 값(숫자)은 DB마다 달라 하드코딩하지 않습니다. 라벨로 찾되 **공백은 무시**하고 비교합니다.

| 채널 | 카테고리 | 태그 |
|---|---|---|
| 보안이슈 | `보안 이슈`, `보안 장비` (화면 라벨에 띄어쓰기 있음) | `시큐어코딩`, `방화벽`, `악성코드`, `보안 컨설팅`, `해킹사고` |
| 시큐어코딩 | `SW 개발보안`, `입력데이터 검증 및 표현`, `보안 기능`, `시간 및 상태`, `에러처리`, `코드오류`, `캡슐화`, `API 오용` | `시큐어코딩` |

- 화면에 카테고리·태그 추가 팝업 링크가 있지만, 스크립트는 **새 항목을 만들지 않습니다.** 목록에 없는 라벨을 받으면 중단합니다.

## 3. 보안·폼 제약
- CSRF: `#post_form` 안의 `csrfmiddlewaretoken`을 씁니다. 헤더의 로그아웃 폼에도 같은 이름이 있으니 범위를 꼭 `#post_form`으로 제한합니다. 쿠키 이름은 `csrftoken`입니다.
- 저장 버튼: `_save`(저장 후 목록), `_continue`(저장 후 수정 화면), `_addanother`(저장 후 새 글). 자동화는 `_continue`만 씁니다.
- 누르지 않는 것: 삭제 링크 `/post/{N}/delete/`, 작성자·카테고리 옆의 변경·삭제 아이콘(`change_id_*`, `delete_id_*`).
- 스냅샷 HTML에는 실제 CSRF 토큰이 들어 있어 저장소에 올리지 않습니다(`.gitignore`).

## 4. 본문(CKEditor) 넣기
- 기존 본문은 HTML이고 편집기에 마크다운 기능이 없습니다. 원고를 `cms/md_to_html.py`로 HTML로 바꾼 뒤 넣습니다.
- `#post_form .ck-editor__editable` 요소의 `ckeditorInstance.setData(html)`로 넣고, `getData()` 결과를 숨김 textarea 값과 맞춥니다.

| 원고(skills.md §2.7) | HTML |
|---|---|
| `##`, `###` | `h2`, `h3` |
| `**굵게**`, `*기울임*`, `***핵심 메시지***` | `strong`, `em`, `em > strong` |
| `>` 인용 | `blockquote` |
| 번호·글머리 목록 | `ol`, `ul` |
| ` ```java ` | `pre > code.language-java` |
| GFM 표 | `figure.table > table` |
| `---` | `hr` (편집기가 지원하지 않으면 지워질 수 있음) |
| URL 단독 줄 | `a` 링크 |

- 원고 안의 HTML 태그는 실행하지 않고 글자로 둡니다.

## 5. 실행 방법
처음 한 번:
```powershell
.\.venv\Scripts\python -m pip install -r requirements-cms.txt
.\.venv\Scripts\python -m playwright install chromium
```

검수 모드(기본, 저장하지 않음):
```powershell
.\.venv\Scripts\python -m cms.fill_post --channel si --md drafts\파일.md --title "제목" --category "보안 이슈" --tags 방화벽
```
브라우저가 열리고 필드가 채워집니다. 화면을 확인한 뒤 직접 저장하거나 창을 닫습니다.

- 처음 실행하면 로그인 화면이 나옵니다. 열린 브라우저 창에서 직접 로그인하면 세션이 `.auth/cms.json`에 저장되어 다음부터는 생략됩니다. 비밀번호는 저장하지 않습니다.
- `--submit`: 채운 뒤 "저장 및 편집 계속"을 **한 번만** 누르고, 저장된 값을 다시 읽어 `cms/runs/*.json`에 기록합니다. `--yes`를 함께 주면 확인 질문을 생략합니다.
- 수정: `--post-id N`. 수정 전 값을 기록하고, 본문은 `--replace-body`가 있을 때만 바꿉니다.
- 썸네일: `--thumbnail 이미지경로`.
- 제목·카테고리·태그는 편집자가 정하는 값이라 인자로 받습니다. 제목이 채널 최대 길이를 넘으면 실행 전에 중단합니다.
- 다른 주소의 CMS를 쓰려면 환경 변수 `CMS_BASE_URL`을 지정합니다.

## 6. 확인 필요
- 보안이슈 추가 화면 원본(`si_post_add.html`이 빈 파일)
- 썸네일이 서버에서 필수인지
- 공개/비공개 설정: 폼에 해당 필드가 없어 저장하면 바로 사이트에 노출될 수 있음
- 구분선(`hr`)이 편집기에서 유지되는지
- 카테고리·태그 추가 권한
