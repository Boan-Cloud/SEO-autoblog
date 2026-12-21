"""skills.md §2.7 마크다운 원고를 CKEditor 5에 넣을 HTML로 바꿉니다.

단독 실행: python -m cms.md_to_html drafts/파일.md
"""
import re
import sys
from pathlib import Path

from markdown_it import MarkdownIt

# html=False: 원고 안의 HTML 태그는 실행하지 않고 글자로 둡니다(skills.md §2.6 HTML 금지).
_md = MarkdownIt("commonmark", {"html": False}).enable("table")


def convert(markdown):
    html = _md.render(markdown)
    # GFM 표 → CKEditor 5 표 구조
    html = re.sub(r"<table>", '<figure class="table"><table>', html)
    html = re.sub(r"</table>", "</table></figure>", html)
    # §2.7 "URL 원문 단독 줄" → 링크
    html = re.sub(r"<p>(https?://[^\s<]+)</p>", r'<p><a href="\1">\1</a></p>', html)
    return html.strip()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for path in sys.argv[1:]:
        print(convert(Path(path).read_text(encoding="utf-8-sig")))
