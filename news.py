import os, json, re, html, smtplib, ssl
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
from email.utils import parsedate_to_datetime
from email.message import EmailMessage
from urllib.request import Request, urlopen
from urllib.parse import urlencode

KST = ZoneInfo("Asia/Seoul")
KEYWORDS = ["음식물처리기렌탈", "음식물처리기", "음처기", "휴렉", "위닉스", "미닉스", "스마트카라"]

PRODUCT = r"음식물\s*(?:쓰레기\s*)?(?:처리기|분쇄기|건조기|감량기|처리\s*기기)|음처기|스마트카라|휴렉\s*(?:히어로|음식물)|미닉스\s*(?:더\s*플렌더|더\s*플렌더 프로)|주방용\s*오물분쇄기"
BRANDS = r"휴렉|위닉스|미닉스|스마트카라"
CORPORATE_RISK = r"파산|부도|회생절차|사업\s*철수|폐업|공급\s*중단|서비스\s*중단|인수합병|기업\s*매각"
TOPICS = [
    ("제품 문제·안전", r"리콜|화재|폭발|고장|결함|불량|악취|피해|민원|안전사고|소비자원|환불|불법|인증\s*취소|판매\s*중단|AS\s*문제"),
    ("기업·공급 리스크", CORPORATE_RISK),
    ("신제품·기술", r"신제품|신모델|출시|신기술|특허|론칭|런칭|신기능"),
    ("소비자 반응·사용 경험", r"후기|만족도|불만|선호|사용기|사용\s*경험|소음|전기료|편의성|설문|조사"),
    ("판매·시장 동향", r"판매량|판매\s*증가|완판|인기|수요|시장\s*규모|시장\s*성장|점유율|매출"),
    ("가격·렌탈·프로모션", r"렌탈|구독|할인|프로모션|가격|지원금|보조금|구매\s*지원"),
    ("기업·제품 정책", r"투자|실적|소송|제재|협약|제휴|인증|규제|공급|수출"),
]

def relevant(title, description):
    combined = title + " " + description
    if re.search(PRODUCT, combined):
        if re.search(r"수거차량|처리시설|처리장|공공처리|바이오가스|사료화|퇴비화|종량제|배출량|수거\s*정책", title) and not re.search(r"가정용|주방용|렌탈|구매|제품|모델|지원금|보조금", combined):
            return False
        return True
    return bool(re.search(BRANDS, title) and re.search(CORPORATE_RISK, combined))

def classify(title, description):
    for label, pattern in TOPICS:
        if re.search(pattern, title + " " + description):
            return label
    return "기타 제품 동향"

def summarize(articles):
    if not articles:
        return "상품 판매 판단에 활용할 신규 관련 기사가 확인되지 않았습니다."
    angles = {
        "제품 문제·안전": "해당 모델의 공식 리콜·인증·AS 현황을 확인하고 판매 보류 필요성을 검토",
        "기업·공급 리스크": "해당 브랜드의 공급 지속성과 사후관리 가능성을 점검",
        "신제품·기술": "신규 렌탈 상품 후보의 기능·가격·차별성을 비교",
        "소비자 반응·사용 경험": "기사에 언급된 사용 경험을 상품 선정과 광고 소구점 검토에 활용",
        "판매·시장 동향": "보도된 수요 신호를 실제 판매량과 검색 추이로 검증",
        "가격·렌탈·프로모션": "헬로렌탈의 가격 및 렌탈 조건 경쟁력을 비교",
        "기업·제품 정책": "상품 공급 및 구매 조건에 미치는 영향을 확인",
        "기타 제품 동향": "상품 판매에 미치는 영향을 추가 확인",
    }
    ordered = [label for label, _ in TOPICS] + ["기타 제품 동향"]
    label = next(label for label in ordered if any(a[4] == label for a in articles))
    headline = next(a[1] for a in articles if a[4] == label)
    return f"오늘의 핵심은 ‘{headline}’ 보도로, 헬로렌탈은 {angles[label]}할 필요가 있으며 실제 소비자 여론과 판매 전망은 별도 검증이 필요합니다."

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
                if not relevant(title, description):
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
        for label in [x[0] for x in TOPICS] + ["기타 제품 동향"]:
            rows = [f"{title} | {source} | {link}" for _, title, source, link, topic in articles if topic == label]
            if rows:
                body += f"[{label}]\n" + "\n".join(rows) + "\n\n"
        if not articles:
            body += "신규 기사 없음\n\n"
        body += "[오늘의 핵심 한 줄 | 헬로렌탈 상품 전략]\n" + summarize(articles)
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
