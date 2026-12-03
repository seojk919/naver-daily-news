import os, json, re, html, smtplib, ssl
from difflib import SequenceMatcher
from pathlib import Path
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

CATEGORIES = [
    ("음식물처리기", KEYWORDS, PRODUCT, BRANDS),
    ("로봇청소기", ["로봇청소기", "로봇 청소기"], r"로봇\s*청소기|로보락|로봇\s*물걸레", r"로보락|LG|엘지|다이슨"),
    ("냉장고", ["냉장고"], r"냉장고", r"삼성|LG|엘지"),
    ("김치냉장고", ["김치냉장고", "김치 냉장고"], r"김치\s*냉장고|딤채", r"LG|엘지|삼성|미닉스|락앤락|큐밍"),
    ("TV(UHD-TV)", ["UHD TV", "UHD-TV", "4K TV", "TV 신제품", "TV 렌탈", "OLED TV", "QLED TV"], r"(?:UHD|4K|8K|OLED|QLED|LCD|LED|스마트|미니LED)\s*[- ]?\s*TV|(?:삼성|LG|엘지|가전|프리미엄|대형)\s*TV|텔레비전|TV\s*(?:신제품|렌탈|구독|출시|판매|할인|시장|패널|화질|리콜|고장)", r"LG|엘지|삼성"),
    ("공기청정기", ["공기청정기", "공기 청정기"], r"공기\s*청정기|공기\s*청정\s*제품", r"LG|엘지|삼성|다이슨|위닉스"),
    ("안마의자", ["안마의자", "마사지 의자"], r"안마\s*의자|마사지\s*의자|헬스케어\s*안마|바디프렌드", r"브람스|누하스|코지마|세라젬"),
]

def relevant(title, description):
    combined = title + " " + description
    if re.search(PRODUCT, combined):
        if re.search(r"수거차량|처리시설|처리장|공공처리|바이오가스|사료화|퇴비화|종량제|배출량|수거\s*정책", title) and not re.search(r"가정용|주방용|렌탈|구매|제품|모델|지원금|보조금", combined):
            return False
        return True
    return bool(re.search(BRANDS, title) and re.search(CORPORATE_RISK, combined))

DIRECT = {
    "음식물처리기": PRODUCT,
    "로봇청소기": r"로봇\s*청소기|로봇\s*물걸레\s*청소기",
    "냉장고": r"냉장고",
    "김치냉장고": r"김치\s*냉장고|딤채",
    "TV(UHD-TV)": r"(?<![A-Za-z])TV(?![A-Za-z])|텔레비전",
    "공기청정기": r"공기\s*청정기",
    "안마의자": r"안마\s*의자|마사지\s*의자",
}
OFF_TOPIC = r"게임|인크리멘탈|로봇팔|로봇\s*팔|휴머노이드|산업용\s*로봇|브랜드\s*체험공간|어나더\s*캠퍼스|방송\s*편성|예능|드라마|시청률|OTT|냉장고를\s*부탁해"
PRODUCT_ACTION = r"출시|신제품|신형|신모델|모델|판매|구매|렌탈|구독|할인|행사|프로모션|가격|수요|시장|점유율|리콜|결함|고장|불량|화재|안전|인증|소음|성능|기능|사용|후기|만족|불만|비교|추천|수리|서비스|지원금|보조금|필터|흡입|세척|화질|패널|냉각|용량|공급|생산|수출|전기료|에너지|특허|기술"
def focused(name, title, description, brands):
    direct = DIRECT[name]
    if name == "TV(UHD-TV)":
        if re.search(r"TV\s*플러스|TV\s*Plus|\bFAST\b|숏폼|콘텐츠|컨텐츠|무료\s*방송|채널\s*(?:추가|확대|편성)|OTT|드라마|예능|시청률|프로그램\s*편성", title, re.I):
            return False
        if not re.search(r"신제품|신형|신모델|출시|판매|구매|렌탈|구독|할인|가격|프로모션|수요|시장|점유율|출하|리콜|결함|고장|불량|화재|안전|화질|패널|해상도|디스플레이|생산|공급|수출|관세|전기료|에너지|성능|기술|비교|추천|후기|소비자|완판", title, re.I) and not re.search(CORPORATE_RISK, title):
            return False
    if re.search(r'나눔\s*냉장고|공유\s*냉장고|냉장고\s*자리\s*없|실온\s*간편식|냉장고\s*없이|라면.*기부|기부.*라면|식품\s*나눔', title):
        return False
    if re.search(r'간편식|밀키트|레시피|식재료|도시락|반찬|라면|떡볶이|기부|나눔', title) and not re.search(r'냉장고.{0,20}(?:출시|신제품|렌탈|구독|리콜|결함|화재|판매)|음식물\s*처리기|김치\s*냉장고.{0,20}(?:출시|완판|판매)', title):
        return False
    if re.search(brands, title, re.I) and re.search(CORPORATE_RISK, title):
        return True
    if re.search(OFF_TOPIC, title, re.I) and not re.search(direct, title, re.I):
        return False
    if name == "TV(UHD-TV)" and re.search(r"방송|예능|드라마|시청률|OTT|프로그램|채널|출연", title) and not re.search(r"UHD|4K|OLED|QLED|화질|패널|TV\s*(?:판매|렌탈|구독|신제품|출시)", title, re.I):
        return False
    if name == "음식물처리기" and not relevant(title, description):
        return False
    if name == "냉장고":
        title = re.sub(r"김치\s*냉장고|딤채", "", title)
        description = re.sub(r"김치\s*냉장고|딤채", "", description)
    return bool(re.search(direct, title, re.I) and re.search(PRODUCT_ACTION, title + " " + description, re.I) or
                re.search(direct, description, re.I) and re.search(PRODUCT_ACTION, title, re.I) and
                re.search(brands, title, re.I) and not re.search(OFF_TOPIC, title, re.I) and
                re.search(r"신제품|신모델|리콜|결함|판매\s*중단|할인|프로모션|출시|렌탈|구독", title))

def norm(s):
    return re.sub(r"[\W_]+", "", s.lower())

def grams(s):
    s = norm(s)
    return {s[i:i+3] for i in range(max(0, len(s)-2))}

def duplicate(title, description, previous_title, previous_description):
    a, b = norm(title), norm(previous_title)
    # Match co-branded card campaigns even when headlines use different wording.
    for brand in ("코지마", "브람스", "누하스", "세라젬", "바디프렌드", "쿠쿠", "LG", "삼성"):
        for issuer in ("신한", "국민", "KB국민", "삼성", "현대", "롯데", "하나", "우리", "BC", "농협"):
            def card_event(t):
                return brand.lower() in t.lower() and re.search(issuer + r"\s*(?:제휴\s*)?카드", t, re.I) and re.search(r"제휴|할인|출시|선봬|렌탈|구독|혜택", t)
            if card_event(title) and card_event(previous_title):
                if not (bool(re.search(r"종료|중단|변경|연장", title)) != bool(re.search(r"종료|중단|변경|연장", previous_title))):
                    return True
    event_patterns = [r'초도\s*물량|완판|전량\s*소진', r'연말\s*패키지|잘잘잘', r'화재|불이\s*나|발화', r'폭발']
    anchors = [r'미닉스', r'어글리어스', r'쿠쿠', r'고메큐브', r'부산', r'로보락']
    update = r'리콜|조사\s*결과|원인\s*규명|판매\s*중단|보상\s*발표|수사\s*결과'
    if not (bool(re.search(update, title)) != bool(re.search(update, previous_title))):
        for event in event_patterns:
            if re.search(event, title) and re.search(event, previous_title) and any(re.search(anchor, title) and re.search(anchor, previous_title) for anchor in anchors):
                if len(grams(title) & grams(previous_title)) >= 3:
                    return True
    if a == b or (min(len(a), len(b)) >= 16 and (a in b or b in a)):
        return True
    if SequenceMatcher(None, a, b, autojunk=False).ratio() >= .66:
        return True
    x, y = grams(title), grams(previous_title)
    if x and y and len(x & y) / min(len(x), len(y)) >= .68:
        return True
    x, y = grams(description), grams(previous_description)
    if len(x) >= 25 and len(y) >= 25 and len(x & y) / min(len(x), len(y)) >= .75:
        return True
    # Distinctive named campaign/event repeated across differently worded headlines.
    for phrase in re.findall(r"['‘“「\"]([^'’”」\"]{5,40})['’”」\"]", title):
        if norm(phrase) in b and len(grams(title) & grams(previous_title)) >= 5:
            return True
    return False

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

def collect(start, end, category):
    name, keywords, pattern, brands = category
    if name != "음식물처리기":
        brand_names = brands.split("|")
        product = "TV" if name == "TV(UHD-TV)" else name
        keywords = keywords + [f"{brand} {product}" for brand in brand_names]
    seen, titles, articles = set(), set(), []
    fingerprints = []
    for keyword in dict.fromkeys(keywords):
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
                matches = focused(name, title, description, brands)
                if matches and any(duplicate(title, description, t, d) for t, d in fingerprints):
                    matches = False
                if not matches:
                    seen.discard(link)
                    titles.discard(key)
                    continue
                fingerprints.append((title, description))
                articles.append((date, title, source, link, classify(title, description)))
            if len(items) < 100 or parsedate_to_datetime(items[-1]["pubDate"]).astimezone(KST) < start:
                break
        else:
            print("Warning: search pagination limit reached")
    priority = {label: i for i, (label, _) in enumerate(TOPICS)}
    def rank(article):
        date, title, _, _, topic = article
        brand_rank = 0 if re.search(brands, title, re.I) else 1
        if name == "공기청정기" and re.search(r"LG|엘지", title, re.I):
            brand_rank = -1
        return (priority.get(topic, len(TOPICS)), brand_rank, -date.timestamp())
    return sorted(articles, key=rank)

def main():
    now = datetime.now(KST)
    end = datetime.combine(now.date(), time(8, 0), KST)
    if os.environ.get("MANUAL_RUN") == "true":
        end = now
    start = end - timedelta(days=3 if end.weekday() == 0 else 1)
    test = os.environ.get("TEST_ONLY") == "true"
    history_path = Path(".news-history/sent.json")
    history = []
    if history_path.exists():
        history = json.loads(history_path.read_text(encoding="utf-8"))
    cutoff = (now - timedelta(days=14)).isoformat()
    history = [h for h in history if h["sent"] >= cutoff]
    new_history = []
    if test:
        body = "테스트 알림입니다. 평일 오전 8시 뉴스 브리핑이 예정되어 있습니다."
    else:
        body = f"조회 기간: {start:%Y-%m-%d %H:%M} ~ {end:%Y-%m-%d %H:%M} (KST)\n\n"
        all_articles = []
        mailed_links = set()
        mailed_titles = []
        for index, category in enumerate(CATEGORIES, 1):
            name = category[0]
            body += f"{'=' * 35}\n{index}. {name}\n{'=' * 35}\n"
            try:
                articles = collect(start, end, category)
            except Exception as exc:
                print(f"Search failed for {name}: {type(exc).__name__}")
                body += "뉴스 조회 실패: 해당 품목의 결과를 확인할 수 없습니다.\n\n"
                continue
            unique_articles = []
            for article in articles:
                _, title, _, link, _ = article
                if link in mailed_links or any(duplicate(title, '', t, '') for t in mailed_titles) or any(h['link'] == link or duplicate(title, '', h['title'], '') for h in history):
                    continue
                new_history.append({'sent': now.isoformat(), 'title': title, 'link': link})
                mailed_links.add(link)
                mailed_titles.append(title)
                unique_articles.append(article)
            articles = unique_articles
            all_articles.extend(articles)
            for label in [x[0] for x in TOPICS] + ["기타 제품 동향"]:
                rows = [f"{title} | {link}" for _, title, source, link, topic in articles if topic == label]
                if rows:
                    body += f"[{label}]\n" + "\n".join(rows) + "\n\n"
            if not articles:
                body += "신규 관련 기사 없음\n\n"
            body += "[품목별 핵심 한 줄]\n" + summarize(articles) + "\n\n"
        body += "[오늘의 종합 핵심 | 헬로렌탈 상품 전략]\n" + (summarize(all_articles) if all_articles else "수집된 관련 기사가 없으며, 조회 실패 품목은 별도 확인이 필요합니다.")
    msg = EmailMessage()
    msg["Subject"] = ("[테스트] " if test else "") + f"헬로렌탈 가전 7개 품목 데일리 뉴스 {now:%Y-%m-%d}"
    msg["From"] = os.environ["GMAIL_ADDRESS"]
    msg["To"] = os.environ["RECIPIENT_EMAIL"]
    msg.set_content(body)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=30) as smtp:
        smtp.login(os.environ["GMAIL_ADDRESS"], os.environ["GMAIL_APP_PASSWORD"])
        smtp.send_message(msg)
    if not test:
        history_path.parent.mkdir(parents=True, exist_ok=True)
        history_path.write_text(json.dumps(history + new_history, ensure_ascii=False), encoding="utf-8")
    print("Email submitted successfully")

if __name__ == "__main__":
    main()
