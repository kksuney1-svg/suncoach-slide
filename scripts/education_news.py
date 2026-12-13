"""교육부 보도자료 공개 목록에서 제목, 발표일, 자료 번호만 가져온다."""
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
import time
from urllib.request import Request, urlopen

KST = timezone(timedelta(hours=9))
LIST = "https://www.moe.go.kr/boardCnts/listRenew.do?boardID=294&m=020402&s=moe"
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


def read_page(page):
    url = LIST + (f"&page={page}" if page != 1 else "")
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={"User-Agent": "SuncoachSlide/1.0 (+https://kksuney1-svg.github.io/suncoach-slide/)"}), timeout=22) as response:
                parser = Releases()
                parser.feed(response.read(2_500_000).decode("utf-8"))
                parser.close()
                if len(parser.items) < 3:
                    raise ValueError("교육부 게시판의 보도자료 목록을 읽지 못했습니다.")
                return parser.items
        except (OSError, ValueError):
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))


def update():
    now = datetime.now(KST)
    records = {}
    for page in range(1, 4):
        try:
            rows = read_page(page)
        except (OSError, ValueError):
            if page == 1:
                raise
            break
        for row in rows:
            if now.date() - timedelta(days=60) <= date.fromisoformat(row["date"]) <= now.date():
                records[row["seq"]] = row
        time.sleep(0.5)
    items = sorted(records.values(), key=lambda row: (row["date"], int(row["seq"])), reverse=True)
    if len(items) < 3:
        raise ValueError("최신 보도자료가 부족해 이전 목록을 유지합니다.")
    return {"checked": now.isoformat(timespec="seconds"), "items": items}


if __name__ == "__main__":
    news = update()
    Path(sys.argv[1]).write_text(json.dumps(news, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(news["checked"], len(news["items"]), news["items"][0]["seq"])
