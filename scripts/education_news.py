"""교육부 보도자료 공개 목록에서 제목, 발표일, 자료 번호만 가져온다."""
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from html import unescape
import json
from pathlib import Path
import re
import sys
import time
from urllib.request import Request, urlopen

KST = timezone(timedelta(hours=9))
LIST = "https://www.moe.go.kr/boardCnts/listRenew.do?boardID=294&m=020402&s=moe"
BRIEFING = "https://www.korea.kr/briefing/pressReleaseList.do?repCodeType=%EC%A0%95%EB%B6%80%EB%B6%80%EC%B2%98&repCode=A00002&pWiseMinistry=ministryNews"
ID = re.compile(r"""goView\(\s*['"]294['"]\s*,\s*['"](\d{4,10})['"]""")
DATE = re.compile(r"20\d\d-\d\d-\d\d")


class Releases(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []
        self.row = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row, self.seq, self.title = [], None, ""
        elif tag == "a" and self.row is not None:
            a = dict(attrs)
            match = ID.search(a.get("onclick") or "")
            if match:
                self.seq = match[1]
                self.title = " ".join((a.get("title") or "").split())

    def handle_data(self, data):
        if self.row is not None:
            self.row.append(data.strip())

    def handle_endtag(self, tag):
        if tag != "tr" or self.row is None:
            return
        published = next((s for s in self.row if DATE.fullmatch(s)), None)
        if self.seq and published and 4 <= len(self.title) <= 180:
            self.items.append(dict(seq=self.seq, date=published, title=self.title))
        self.row = None


def briefing_rows(html):
    rows = []
    for seq, contents in re.findall(r'<a\s+href="/briefing/pressReleaseView\.do\?newsId=(\d{9})&[^"]*"[^>]*>(.*?)</a>', html, re.S):
        source = re.search(r'<span class="source">\s*<span>(20\d\d-\d\d-\d\d)</span>\s*<span>교육부</span>', contents)
        title = re.search(r'<strong>(.*?)</strong>', contents, re.S)
        if source and title:
            name = " ".join(unescape(re.sub('<[^>]+>', '', title[1])).split())
            if 4 <= len(name) <= 180:
                rows.append(dict(seq=seq, date=source[1], title=name, origin="briefing"))
    return rows


def read_page(page, briefing=False):
    url = BRIEFING if briefing else LIST + (f"&page={page}" if page != 1 else "")
    for attempt in range(2):
        try:
            with urlopen(Request(url, headers={"User-Agent": "SuncoachSlide/1.0 (+https://kksuney1-svg.github.io/suncoach-slide/)"}), timeout=15) as response:
                html = response.read(2_500_000).decode("utf-8")
                if briefing:
                    rows = briefing_rows(html)
                else:
                    parser = Releases()
                    parser.feed(html)
                    parser.close()
                    rows = parser.items
                if len(rows) < 3:
                    raise ValueError("교육부 게시판의 보도자료 목록을 읽지 못했습니다.")
                return rows
        except (OSError, ValueError):
            if attempt == 1:
                raise
            time.sleep(3 * (attempt + 1))


def update(previous=None):
    now = datetime.now(KST)
    records = {}
    fallback = False
    for page in range(1, 4):
        try:
            rows = read_page(page)
        except (OSError, ValueError):
            if page > 1:
                break
            print("교육부 직접 연결 지연. 정책브리핑에서 교육부 발표를 확인합니다.")
            rows = read_page(1, briefing=True)
            fallback = True
        for row in rows:
            if now.date() - timedelta(days=60) <= date.fromisoformat(row["date"]) <= now.date():
                records[row["seq"]] = row
        if fallback:
            break
        time.sleep(0.5)
    if len(records) < 3:
        raise ValueError("최근 자료가 부족합니다.")
    if previous and (fallback or len(records) < 25):
        # 대체 목록의 게시가 늦어도 기존 발표를 잃지 않는다.
        for item in previous["items"]:
            if now.date() - timedelta(days=60) <= date.fromisoformat(item["date"]) <= now.date():
                records.setdefault(item["seq"], item)
    items = sorted(records.values(), key=lambda row: (row["date"], int(row["seq"])), reverse=True)
    unique = {}
    for item in items:
        key = (item["date"], re.sub(r"\W+", "", item["title"]))
        if key not in unique or not item.get("origin"):
            unique[key] = item
    return {"checked": now.isoformat(timespec="seconds"), "fallback": fallback,
            "items": list(unique.values())[:30]}


if __name__ == "__main__":
    old = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    news = update(json.loads(old.read_text(encoding="utf-8")) if old and old.exists() else None)
    Path(sys.argv[1]).write_text(json.dumps(news, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(news["checked"], len(news["items"]), news["items"][0]["seq"])
