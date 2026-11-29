import os, json, re, html, smtplib, ssl
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
from email.utils import parsedate_to_datetime
from email.message import EmailMessage
from urllib.request import Request, urlopen
from urllib.parse import urlencode

KST = ZoneInfo("Asia/Seoul")
KEYWORDS = ["음식물처리기렌탈", "음식물처리기", "음처기", "휴렉", "위닉스", "미닉스", "스마트카라"]

TOPICS = [
    ("제품 문제·안전", r"리콜|화재|폭발|고장|결함|불량|악취|피해|민원|안전사고|소비자원|환불|불법"),
    ("신제품·기술", r"신제품|신모델|출시|신기술|특허|공개|론칭|런칭"),
    ("기업 이슈", r"인수|합병|투자|실적|매출|적자|흑자|소송|논란|제재|협약|제휴|대표이사|상장|파산|공장|수출"),
]

def classify(title, description):
    for label, pattern in TOPICS:
        if re.search(pattern, title + " " + description):
            return label
    return "기타"

def summarize(articles):
    if not articles:
        return "조회 기간에 신규 기사가 확인되지 않았습니다."
    counts = {label: sum(a[4] == label for a in articles) for label, _ in TOPICS}
    label = max(counts, key=counts.get)
    if not counts[label]:
        return "주요 이슈 유형에 해당하는 기사가 확인되지 않았으며, 기사만으로 소비자 반응을 판단하기 어렵습니다."
    headline = next(a[1] for a in articles if a[4] == label)
    angle = {"제품 문제·안전": "안전성과 제품 신뢰도", "신제품·기술": "제품 차별화와 구매 선택지", "기업 이슈": "경쟁사 동향과 시장 변화"}[label]
    return f"이번 뉴스에서는 {label} 관련 보도({counts[label]}건, 주요 기사: ‘{headline}’)가 주목되며, {angle}를 살펴볼 필요가 있지만 실제 소비자 여론은 확인되지 않았습니다."

def collect(start, end):
    seen, titles, articles = set(), set(), []
    for keyword in KEYWORDS:
        for offset in range(1, 1000, 100):
            params = urlencode(dict(query=keyword, display=100, start=offset, sort="date"))
            req = Request("https://naverapihub.apigw.ntruss.com/search/v1/news?" + params, headers={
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
                description = html.unescape(re.sub(r"<[^>]+>", "", item.get("description", "")))
                if keyword in ("휴렉", "위닉스", "미닉스", "스마트카라") and not re.search(r"음식물\s*(?:쓰레기|처리|분쇄|건조)|음처기", title + " " + description) and classify(title, description) != "기업 이슈":
                    seen.discard(link)
                    titles.discard(key)
                    continue
                articles.append((date, title, source, link, classify(title, description)))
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
        for label in [x[0] for x in TOPICS] + ["기타"]:
            rows = [f"{title} | {source} | {link}" for _, title, source, link, topic in articles if topic == label]
            if rows:
                body += f"[{label}]\n" + "\n".join(rows) + "\n\n"
        if not articles:
            body += "신규 기사 없음\n\n"
        body += "[오늘의 핵심 한 줄]\n" + summarize(articles)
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
