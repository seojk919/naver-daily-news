import os, json, re, html, smtplib, ssl
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
from email.utils import parsedate_to_datetime
from email.message import EmailMessage
from urllib.request import Request, urlopen
from urllib.parse import urlencode

KST = ZoneInfo("Asia/Seoul")
KEYWORDS = ["음식물처리기렌탈", "음식물처리기", "휴렉", "미닉스", "스마트카라"]

def collect(start, end):
    seen, titles, articles = set(), set(), []
    for keyword in KEYWORDS:
        for offset in range(1, 1000, 100):
            params = urlencode(dict(query=keyword, display=100, start=offset, sort="date"))
            req = Request("https://naveropenapi.apigw.ntruss.com/search/v1/news?" + params, headers={
                "X-NCP-APIGW-API-KEY-ID": os.environ["NAVER_CLIENT_ID"],
                "X-NCP-APIGW-API-KEY": os.environ["NAVER_CLIENT_SECRET"]})
            with urlopen(req, timeout=30) as response:
                items = json.load(response)["items"]
            for item in items:
                date = parsedate_to_datetime(item["pubDate"]).astimezone(KST)
                if not start <= date < end:
                    continue
                title = html.unescape(re.sub(r"<[^>]+>", "", item["title"]))
                link = item.get("originallink") or item["link"]
                key = re.sub(r"\W+", "", title).lower()
                if link in seen or key in titles:
                    continue
                seen.add(link)
                titles.add(key)
                from urllib.parse import urlsplit
                source = urlsplit(link).hostname or "매체 미확인"
                articles.append((date, title, source, link))
            if len(items) < 100 or parsedate_to_datetime(items[-1]["pubDate"]).astimezone(KST) < start:
                break
        else:
            print("Warning: search pagination limit reached")
    return sorted(articles, reverse=True)

def main():
    now = datetime.now(KST)
    end = datetime.combine(now.date(), time(9, 30), KST)
    if os.environ.get("MANUAL_RUN") == "true":
        end = now
    start = end - timedelta(days=3 if end.weekday() == 0 else 1)
    test = os.environ.get("TEST_ONLY") == "true"
    if test:
        body = "테스트 알림입니다. 평일 오전 9시 30분 뉴스 브리핑이 예정되어 있습니다."
    else:
        articles = collect(start, end)
        body = f"조회 기간: {start:%Y-%m-%d %H:%M} ~ {end:%Y-%m-%d %H:%M} (KST)\n\n"
        body += "\n".join(f"{title} | {source} | {link}" for _, title, source, link in articles) or "신규 기사 없음"
    msg = EmailMessage()
    msg["Subject"] = ("[테스트] " if test else "") + f"음식물처리기 데일리 뉴스 {now:%Y-%m-%d}"
    msg["From"] = os.environ["GMAIL_ADDRESS"]
    msg["To"] = os.environ["RECIPIENT_EMAIL"]
    msg.set_content(body)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=30) as smtp:
        smtp.login(os.environ["GMAIL_ADDRESS"], os.environ["GMAIL_APP_PASSWORD"])
        smtp.send_message(msg)
    print("Email submitted successfully")

if __name__ == "__main__":
    main()
