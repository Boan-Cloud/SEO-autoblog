"""skills.md 금지 사항 점검. 표준 라이브러리만 쓰며 API를 호출하지 않습니다.

단독 실행: python -m app.checks drafts/파일.md
"""
import re
import sys
from pathlib import Path

COMPANIES_FILE = Path(__file__).with_name("companies.txt")

LINE_RULES = [
    ("문의 유도 문구", r"(?<![가-힣])문의|연락\s*(주|바랍)|상담|(진단|점검)[^.\n]{0,20}(받아\s*보|해\s*보시기)|서비스를\s*(제공|지원)"),
    ("화자 표기는 '보안클라우드'", r"\(주\)|보안\s+클라우드"),
    ("'메서드'로 표기", r"메소드"),
    ("각주·참고문헌 금지", r"\[\^[^\]]*\]|참고\s*문헌"),
    ("이미지·캡션 금지", r"!\["),
    ("이모지 금지", "[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\u2B55]"),
    ("제목은 에디터가 작성", r"^#\s"),
]

LENGTH_RANGE = {"blog": (1800, 3600), "news_a": (2600, 6200), "news_b": (2600, 6200)}

CODE_BLOCK = re.compile(r"```.*?```", re.S)


def load_companies():
    if not COMPANIES_FILE.exists():
        return []
    lines = COMPANIES_FILE.read_text(encoding="utf-8-sig").splitlines()
    return [s.strip() for s in lines if s.strip() and not s.startswith("#")]


def check(text, template=None):
    """문제 목록을 [{line, rule, text}] 형태로 돌려줍니다. line 0은 원고 전체에 대한 것입니다."""
    issues = []
    companies = load_companies()
    in_code = False
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        plain = re.sub(r"`[^`]*`", "", line)

        def add(rule):
            issues.append({"line": number, "rule": rule, "text": line.strip()[:80]})

        for rule, pattern in LINE_RULES:
            if re.search(pattern, plain):
                add(rule)
        if re.search(r"</?[a-zA-Z][^>]*>", plain):
            add("HTML 태그 금지")
        for name in companies:
            if name in plain:
                add(f"실명 표기 금지: {name}")
        for found in re.findall(r"CVE[-\s_]?[\d][\d\-]*", plain, re.I):
            if not re.fullmatch(r"CVE-\d{4}-\d{4,}-?", found):
                add(f"CVE 번호 형식 확인: {found}")

    if template in LENGTH_RANGE:
        low, high = LENGTH_RANGE[template]
        length = len(CODE_BLOCK.sub("", text).strip())
        if not low <= length <= high:
            issues.append({"line": 0, "rule": f"분량 {low}~{high}자 벗어남", "text": f"현재 {length}자"})
    return issues


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for path in sys.argv[1:]:
        found = check(Path(path).read_text(encoding="utf-8-sig"))
        print(f"{path}: {len(found)}건")
        for item in found:
            print(f"  {item['line']}행 [{item['rule']}] {item['text']}")
