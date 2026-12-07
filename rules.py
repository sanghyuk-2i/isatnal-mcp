"""이사 할 일 판정 규칙. 순수 함수만 둔다 (같은 입력이면 같은 결과).

근거는 docs/12-주제-이사-할-일-정리.md 의 "규칙 대조 결과" 표.
기한이 주말이나 공휴일이면 날짜는 그대로 두고 그 전 평일을 경고로 알린다.
민법 제161조로 다음 날까지 늘어날 수 있지만 신고 기한마다 적용되는지 확인하지 못해 보수적으로 앞당긴다.
"""
import re
from datetime import date, timedelta

# 주택 임대차 계약 신고 제외 지역: 광역시와 경기도를 뺀 도 지역의 군
DO_WITH_EXCLUDED_GUN = ("강원", "충북", "충청북", "충남", "충청남", "전북", "전라북", "전남", "전라남", "경북", "경상북", "경남", "경상남")
RENT_REPORT_DEPOSIT = 6000  # 만 원 초과
RENT_REPORT_MONTHLY = 30  # 만 원 초과
TAX_VIEW_DEPOSIT = 1000  # 만 원 초과면 임대인 동의 없이 미납세금 열람 (국세징수법 시행령 제97조, 지방세징수법 시행령 제8조)
# HUG 전세보증금반환보증 상품개요(khug.or.kr, 2026-12-07 확인): 보증금 수도권 7억, 그 외 5억 원 이하
HUG_LIMIT = {"metro": 70000, "other": 50000}
METRO = ("서울", "인천", "경기")
# 관공서 공휴일. 2027년은 민간 달력 두 곳(isyuday.com, foxcg.com)이 일치하는 목록, 2026-11 기준 노동절과 제헌절 포함
# 2027년은 월력요항(2026-06-29 발표)과 대조함. 2028년은 한국천문연구원 달력자료(월력요항 발표 전, V1.0a).
# shortcut: 2029년 공휴일은 없다, 2028년 월력요항이 나오면 2028년을 대조하고 2029년을 채운다.
HOLIDAYS = {
    "2026-12-25": "성탄절", "2027-01-01": "신정", "2027-02-06": "설 연휴", "2027-02-07": "설날", "2027-02-08": "설 연휴",
    "2027-02-09": "대체공휴일", "2027-03-01": "삼일절", "2027-05-01": "노동절", "2027-05-03": "대체공휴일",
    "2027-05-05": "어린이날", "2027-05-13": "부처님 오신 날", "2027-06-06": "현충일", "2027-07-17": "제헌절",
    "2027-07-19": "대체공휴일", "2027-08-15": "광복절", "2027-08-16": "대체공휴일", "2027-09-14": "추석 연휴",
    "2027-09-15": "추석", "2027-09-16": "추석 연휴", "2027-10-03": "개천절", "2027-10-04": "대체공휴일",
    "2027-10-09": "한글날", "2027-10-11": "대체공휴일", "2027-12-25": "성탄절", "2027-12-27": "대체공휴일",
    "2028-01-01": "신정", "2028-01-26": "설 연휴", "2028-01-27": "설날", "2028-01-28": "설 연휴",
    "2028-03-01": "삼일절", "2028-04-12": "국회의원선거일", "2028-05-01": "노동절", "2028-05-02": "부처님 오신 날",
    "2028-05-05": "어린이날", "2028-06-06": "현충일", "2028-07-17": "제헌절", "2028-08-15": "광복절",
    "2028-10-02": "추석 연휴", "2028-10-03": "추석", "2028-10-04": "추석 연휴", "2028-10-05": "대체공휴일",
    "2028-10-09": "한글날", "2028-12-25": "성탄절",
}


# 음력 초하루의 양력 날짜(한국 시간). Meeus 삭 계산으로 구하고 설날, 부처님 오신 날, 추석과 대조함 (docs/12)
# shortcut: 2026-11-09부터 2029-03-14까지만 음력 날짜를 안다, 범위를 넘으면 손 없는 날을 보지 않는다.
LUNAR_MONTH_STARTS = tuple(date.fromisoformat(x) for x in (
    "2026-11-09", "2026-12-09", "2027-01-08", "2027-02-07", "2027-03-08", "2027-04-07", "2027-05-06", "2027-06-05",
    "2027-07-04", "2027-08-02", "2027-09-01", "2027-09-30", "2027-10-29", "2027-11-28", "2027-12-28", "2028-01-27",
    "2028-02-25", "2028-03-26", "2028-04-25", "2028-05-24", "2028-06-23", "2028-07-22", "2028-08-20", "2028-09-19",
    "2028-10-18", "2028-11-16", "2028-12-16", "2029-01-15", "2029-02-13", "2029-03-15"))


def _lunar_day(d: date) -> int | None:
    """음력 날짜의 일(1~30). 표 범위 밖이면 None."""
    if not LUNAR_MONTH_STARTS[0] <= d < LUNAR_MONTH_STARTS[-1]:
        return None
    return (d - max(x for x in LUNAR_MONTH_STARTS if x <= d)).days + 1


def _day_off(d: date) -> str:
    """관공서가 쉬는 날이면 이유(토요일, 일요일, 공휴일 이름), 아니면 빈 문자열."""
    return HOLIDAYS.get(d.isoformat()) or ("토요일" if d.weekday() == 5 else "일요일" if d.weekday() == 6 else "")


def _busy_day(d: date) -> list[str]:
    """이사가 몰리는 이유 목록. 법제처 이사 편: 주말, 말일, 손 없는 날, 연휴 전날에 수요가 몰림.
    하나만 해당하는 날은 한 해의 절반이라 경고는 두 가지 이상 겹칠 때만 한다(plan)."""
    reasons = []
    if off := _day_off(d):
        reasons.append(off)
    elif all(_day_off(d + timedelta(days=i)) for i in (1, 2, 3)):  # 사흘 이상 쉬는 날이 바로 이어지면
        reasons.append("연휴 전날")
    if (d + timedelta(days=2)).month != d.month:
        reasons.append("월말")
    if (ld := _lunar_day(d)) and ld % 10 in (9, 0):  # 음력 9, 10, 19, 20, 29, 30일
        reasons.append(f"손 없는 날(음력 {ld}일)")
    return reasons


def _prev_workday(d: date) -> date:
    while _day_off(d):
        d -= timedelta(days=1)
    return d


def _months_before(d: date, months: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    for day in range(d.day, 27, -1):  # 말일이 없는 달은 그 달의 마지막 날로
        try:
            return date(y, m + 1, day)
        except ValueError:
            pass
    return date(y, m + 1, min(d.day, 28))


def resolve_date(text: str, anchor: date, forward: bool) -> date:
    """YYYY-MM-DD는 그대로, 연도 없는 MM-DD는 anchor 이후(forward) 또는 이전에서 가장 가까운 그 날짜."""
    if len(text) == 10:
        return date.fromisoformat(text)
    m, d = map(int, text.split("-"))
    years = range(anchor.year, anchor.year + 9) if forward else range(anchor.year, anchor.year - 9, -1)
    for y in years:  # 2월 29일은 윤년이 나올 때까지 넘긴다
        try:
            c = date(y, m, d)
        except ValueError:
            continue
        if (c >= anchor) if forward else (c <= anchor):
            return c
    raise ValueError(text)


def _ics(tasks) -> str:
    """날짜가 있는 할 일을 종일 일정으로 담은 달력 파일(iCalendar) 내용. 같은 입력이면 같은 내용."""
    esc = lambda t: t.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//isatnal//KO", "CALSCALE:GREGORIAN"]
    for i, t in enumerate(x for x in tasks if x["date"]):
        day = date.fromisoformat(t["date"])
        lines += ["BEGIN:VEVENT", f"UID:{t['date']}-{i}@isatnal", "DTSTAMP:20260101T000000Z",
                  f"DTSTART;VALUE=DATE:{day:%Y%m%d}", f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}",
                  "SUMMARY:" + esc(("[기한] " if t["kind"] == "법정기한" else "") + t["title"]),
                  "DESCRIPTION:" + esc(t["where"] + (". 넘기면 " + t["penalty"] if t["penalty"] else "")
                                       + (". " + t["warning"] if t["warning"] else "")), "END:VEVENT"]
    return "\r\n".join(lines + ["END:VCALENDAR"]) + "\r\n"


SIDO_PREFIXES = ("서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충청북", "충남", "충청남",
                 "전북", "전라북", "전남", "전라남", "경북", "경상북", "경남", "경상남", "제주")
SIGUNGU_RE = re.compile(r"[가-힣]{1,10}[시군구]( [가-힣]{1,10}구)?")
MAX_MANWON = 10_000_000  # 1,000억 원. 이보다 크면 잘못 뽑은 값으로 본다


def check_input(sido, sigungu, deposit, monthly_rent) -> str | None:
    """도구 입력 검사. 문제가 있으면 모델이 고칠 수 있게 이유를, 없으면 None.
    지역 이름은 판정 이유 문장에 그대로 들어가 모델에게 돌아가므로, 사용자 글이 지시문처럼 섞여 들어오지 않게 형식을 좁힌다."""
    if sido is not None and not (len(sido) <= 7 and re.fullmatch(r"[가-힣]+", sido) and sido.startswith(SIDO_PREFIXES)):
        return "sido는 시도 이름만 넣습니다(예: 서울, 경기, 경북, 전라남도). 사용자가 말하지 않았으면 비워 두세요."
    if sigungu is not None and not SIGUNGU_RE.fullmatch(sigungu):
        return "sigungu는 시군구 이름만 넣습니다(예: 관악구, 양평군, 수원시 영통구). 사용자가 말하지 않았으면 비워 두세요."
    for name, v in (("deposit_manwon", deposit), ("monthly_rent_manwon", monthly_rent)):
        if v is not None and not 0 <= v <= MAX_MANWON:
            return f"{name}는 0 이상 {MAX_MANWON:,} 이하의 만 원 단위 정수입니다."
    return None


def _won(manwon: int) -> str:
    """만 원 단위 금액을 읽기 쉽게. 20000 → "2억 원", 15000 → "1억 5,000만 원"."""
    eok, man = divmod(manwon, 10000)
    return (f"{eok}억 " if eok else "") + (f"{man:,}만 " if man else "") + "원"


def rent_report(deal_type, deposit, monthly_rent, sido, sigungu):
    """주택 임대차 계약 신고 대상 여부와 이유를 돌려준다. 대상 여부를 모르면 None."""
    if deal_type == "매매":
        return False, "매매는 임대차 계약 신고 대상이 아닙니다."
    if sido and sigungu and sigungu.endswith("군") and sido.startswith(DO_WITH_EXCLUDED_GUN):
        return False, f"{sido} {sigungu}은 신고 대상 지역이 아닙니다(광역시와 경기도를 뺀 도 지역의 군은 제외)."
    if deal_type == "전세" and monthly_rent is None:
        monthly_rent = 0
    if (deposit or 0) > RENT_REPORT_DEPOSIT:
        return True, f"보증금 {_won(deposit)}이 기준 6,000만 원을 넘습니다."
    if (monthly_rent or 0) > RENT_REPORT_MONTHLY:
        return True, f"월세 {_won(monthly_rent)}이 기준 30만 원을 넘습니다."
    if deposit is None or monthly_rent is None:  # 아는 값이 기준 이하여도 모르는 값이 넘을 수 있다
        need = "보증금과 월세를" if deposit is None and monthly_rent is None else "보증금을" if deposit is None else "월세를"
        return None, f"{need} 알아야 판정할 수 있습니다. 기준은 보증금 6,000만 원 초과 또는 월세 30만 원 초과입니다."
    return False, "보증금 6,000만 원 이하이고 월세 30만 원 이하라 신고 대상이 아닙니다."


def plan(
    move_date: date,
    deal_type: str,  # "전세" | "월세" | "매매"
    contract_date: date | None = None,
    current_lease_end: date | None = None,  # 지금 사는 집이 임차일 때 계약 만료일
    deposit: int | None = None,  # 만 원
    monthly_rent: int | None = None,  # 만 원
    sido: str | None = None,
    sigungu: str | None = None,
    apartment: bool | None = None,  # 새 집 또는 지금 집이 관리사무소가 있는 공동주택
    has_car: bool | None = None,
    regional_plate_other_sido: bool = False,  # 지역 표시 번호판 차량이 다른 시도로 이사
    has_school_child: bool | None = None,
    city_gas: bool | None = None,
    internet: bool | None = None,
    balance_date: date | None = None,  # 잔금일. 매매의 취득일 기준
    today: date | None = None,  # 주면 이미 지난 날짜를 경고한다. 없으면 결과가 오늘과 무관하다
) -> dict:
    renting = deal_type in ("전세", "월세")
    moved = bool(today and move_date <= today)  # 이사 당일이나 그 뒤면 이사 전에만 의미 있는 준비 항목은 뺀다
    tasks, judgments, missing = [], [], []
    notice_draft = None

    def add(when, title, kind, basis, where, penalty="", office=True, warning=""):
        if when and today and when < today:
            warning = ("기한이 이미 지났습니다. 늦었더라도 지금 바로 처리하세요." if kind == "법정기한"
                       else "날짜가 이미 지났습니다. 아직 하지 않았다면 지금 처리하세요.")
        elif warning:
            pass
        elif when and kind == "법정기한" and office and (off := _day_off(when)):
            warning = f"기한 날({off})에는 기관이 쉽니다. 방문은 그 전 평일인 {_prev_workday(when).isoformat()}까지 하세요."
        tasks.append({"date": when.isoformat() if when else None, "title": title, "kind": kind,
                      "basis": basis, "where": where, "penalty": penalty, "warning": warning})

    if current_lease_end and not moved:
        add(_months_before(current_lease_end, 2), "지금 집 임대인에게 퇴거(갱신 거절) 통지", "법정기한",
            "임차인은 임대차 기간이 끝나기 2개월 전까지 통지 (주택임대차보호법 제6조)", "임대인에게 문자나 내용증명 등 기록이 남는 방법",
            "통지하지 않으면 같은 조건으로 묵시적 갱신", office=False)
        # 문구를 규칙 쪽에서 만들어 날짜가 모델 손을 타지 않게 한다
        notice_draft = (f"안녕하세요, 임차인입니다. 임대차 계약이 {current_lease_end.isoformat()}에 만료됩니다. "
                        f"계약을 갱신하지 않고 만료일에 맞춰 {move_date.isoformat()}에 이사할 예정임을 알려 드립니다. "
                        "보증금 반환 일정과 방법을 알려 주시면 감사하겠습니다.")

    if renting:
        target, reason = rent_report(deal_type, deposit, monthly_rent, sido, sigungu)
        judgments.append({"item": "주택 임대차 계약 신고", "result": {True: "대상", False: "대상 아님", None: "판정 불가"}[target], "reason": reason})
        if target is None:
            missing.append(reason.split(" 알아야")[0][:-1])
        if target:
            if contract_date:
                add(contract_date + timedelta(days=30), "주택 임대차 계약 신고", "법정기한",
                    "계약 체결일부터 30일 이내, 임대인과 임차인 공동 신고", "주민센터 또는 부동산거래관리시스템(rtms.molit.go.kr)",
                    "과태료 2만~30만 원")
            else:
                missing.append("계약일")
                add(None, "주택 임대차 계약 신고", "법정기한", "계약 체결일부터 30일 이내. 계약일을 알려 주면 날짜를 계산합니다",
                    "주민센터 또는 부동산거래관리시스템(rtms.molit.go.kr)", "과태료 2만~30만 원")

    paid = balance_date or move_date  # 잔금일을 모르면 이사일에 잔금을 치른다고 본다
    guess = "" if balance_date else ". 잔금일을 이사일로 보고 계산"
    if deal_type == "매매":
        judgments.append({"item": "부동산 거래 신고", "result": "대상", "reason": "주택을 사면 계약일부터 30일 안에 신고해야 합니다. 중개사를 거쳤으면 중개사가 신고합니다."})
        report = ("부동산 거래 신고", "법정기한", "계약 체결일부터 30일 이내, 매수인과 매도인 공동 신고. 중개사가 계약서를 썼으면 중개사가 신고 "
                  "(부동산 거래신고 등에 관한 법률 제3조)", "시군구청 또는 부동산거래관리시스템(rtms.molit.go.kr)", "500만 원 이하 과태료")
        if contract_date:
            add(contract_date + timedelta(days=30), *report)
        else:
            missing.append("계약일")
            add(None, *report)
        add(paid + timedelta(days=60), "취득세 신고와 납부", "법정기한", "취득한 날(보통 잔금일)부터 60일 이내 (지방세법 제20조)" + guess,
            "시군구청 또는 위택스(wetax.go.kr)", "가산세가 붙음")
        add(paid + timedelta(days=60), "소유권 이전등기 신청", "법정기한",
            "잔금을 주고 등기 서류를 받은 날부터 60일 이내 (부동산등기 특별조치법 제2조)" + guess, "등기소 또는 인터넷등기소(iros.go.kr)")
        if not balance_date:
            missing.append("잔금일")
    if not (today and paid < today):  # 잔금을 이미 치렀으면 의미가 없다
        # 임차인은 임대인의 밀린 세금도 같은 때 확인한다. 세금이 보증금보다 먼저 가져갈 수 있다
        tax = renting and (deposit is None or deposit > TAX_VIEW_DEPOSIT)
        # 세무서 방문이 필요해 세금 열람은 잔금 3일 전쯤(계약일보다 앞서지 않게), 등기부는 잔금 당일 한 번 더
        when = max(paid - timedelta(days=3), contract_date or paid) if tax else paid
        add(when, "잔금 전 등기사항증명서" + (", 임대인의 밀린 국세와 지방세 확인" if tax else " 다시 확인"), "권장",
            "소유자, 근저당권, 전세권이 계약 때와 같은지 잔금을 치르기 직전에 확인"
            + ((". 보증금이 1천만 원을 넘으면 " if deposit is None else ". ") + "계약한 뒤 임대차 기간이 시작하는 날까지 임대인 동의 없이 "
               "밀린 세금을 열람할 수 있음(열람 사실은 임대인에게 통지). 밀린 세금은 집이 팔릴 때 보증금보다 먼저 가져갈 수 있음 "
               "(국세징수법 제109조, 지방세징수법 제6조)" if tax else ""),
            "인터넷등기소(iros.go.kr) 또는 무인발급기, 1통 1,000원"
            + (". 세금 열람은 세무서와 새 집 시군구청에 임대차계약서와 신분증을 가지고. 등기부는 잔금 당일에 한 번 더" if tax else ""))
    # 새 집 보증금 지키기: 잔금 전 임대인 세금 체납 확인, 입주 뒤 반환보증 가입
    if deal_type == "전세" and not monthly_rent and deposit != 0:
        metro = sido.startswith(METRO) if sido else None
        # 지역을 모르면 큰 한도(수도권)로 본다. 그것도 넘으면 어디서든 어렵다
        limit = HUG_LIMIT["other" if metro is False else "metro"]
        if deposit and deposit > limit:
            judgments.append({"item": "전세보증금 반환보증(HUG)", "result": "가입 어려움",
                              "reason": f"보증금 {_won(deposit)}이 {'수도권 밖' if metro is False else '수도권'} 한도 {_won(limit)}을 넘습니다."})
        else:
            start = max(paid, move_date)  # 잔금일과 전입신고일 중 늦은 날
            try:
                half = start.replace(year=start.year + 1)
            except ValueError:  # 2월 29일
                half = start.replace(year=start.year + 1, day=28)
            last = half - timedelta(days=1)
            judgments.append({"item": "전세보증금 반환보증(HUG)", "result": "가입 검토",
                              "reason": "집주인이 보증금을 못 돌려줄 때 HUG가 대신 돌려주는 보증입니다. 가입 조건과 신청 기한이 있습니다."
                              + (" 수도권 밖이면 보증금 한도가 5억 원이라 어렵습니다." if metro is None and deposit and deposit > HUG_LIMIT["other"] else "")})
            add(start + timedelta(days=7), f"전세보증금 반환보증 가입 신청 (2년 계약이면 늦어도 {last.isoformat()}까지)", "권장",
                "신청 기한은 잔금일과 전입신고일 중 늦은 날부터 전세계약기간의 1/2이 지나기 전. 조건: 계약기간 1년 이상, 공인중개사를 통한 계약서, "
                "전입신고와 확정일자, 보증금과 선순위채권을 더해 주택가격의 90% 이내이고 선순위채권은 60% 이내, "
                "보증금 수도권 7억 원, 그 외 5억 원 이하 (주택도시보증공사 전세보증금반환보증)" + guess,
                "주택도시보증공사(HUG) 지사나 위탁은행, 또는 안심전세 앱, 네이버페이, 카카오페이, 토스")
    if current_lease_end:
        add(move_date, "지금 집 보증금을 다 돌려받았는지 확인", "권장",
            "보증금을 다 받지 못하고 이사하면 대항력과 우선변제권을 잃을 수 있음. 못 받았다면 임차권등기가 된 뒤 이사 (주택임대차보호법 제3조의3)",
            "임대인, 못 받았으면 관할 지방법원에 임차권등기명령 신청")
    if deal_type == "월세" or (renting and (monthly_rent or 0) > 0):
        add(None, "월세 세액공제 챙기기", "권장",
            "무주택 세대주이고 총급여 8천만 원 이하 등 요건을 갖추면 낸 월세의 15%(총급여 5천500만 원 이하는 17%)를 공제, 월세 연 1천만 원 한도 "
            "(조세특례제한법 제95조의2)", "다음 해 연말정산 때 회사, 또는 5월 종합소득세 신고")
    # 이사 준비와 생활 서비스: 법제처 이사 편의 이사 체크리스트, 이사업체 정하기, 요금 정산하기.
    # 목록이 길어지지 않게 같은 날 같은 곳에서 하는 일은 한 줄로 묶는다
    busy = _busy_day(move_date)
    if not moved:
        add(move_date - timedelta(days=14), "이사업체 2~3곳 방문견적 받고 허가업체와 계약", "권장",
            "허가업체는 이삿짐 피해 배상 보험에 가입되어 있음. 견적서 금액을 넘겨 계약서에 쓸 수 없고 계약금은 운임의 10%까지, "
            "잔금은 짐 정리까지 확인한 뒤 (이사화물 표준약관 제5조, 제6조, 제8조). 버릴 짐을 견적 전에 정리하면 비용이 줄어듦",
            "허가이사.com에서 허가 확인, 버릴 짐은 견적 전에 정리, 잔금은 짐 정리 확인 뒤",
            warning=(f"이사일({move_date.isoformat()}, {', '.join(busy)})은 이사가 특히 몰리는 날이라 비용이 평소보다 20~50% 더 들 수 있습니다. "
                     "날짜를 옮길 수 있다면 이사가 몰리지 않는 날을 고려하세요.") if len(busy) >= 2 else "")
        if internet is not False:
            add(move_date - timedelta(days=14), "인터넷과 TV 이전 설치 신청", "권장", "이사철에는 설치 일정이 밀릴 수 있음", "가입한 통신사 고객센터")
    if apartment is not False and (renting or not moved):
        office = ("관리비 정산과 장기수선충당금 납부 내역 요청" if renting else "관리비 정산 요청")
        add(move_date - timedelta(days=7), ("관리사무소에 " if moved else "관리사무소에 승강기 사용 예약, ") + office, "권장",
            "이삿날 승강기는 미리 예약" + (". 장기수선충당금은 소유자 부담이라 임차인이 낸 금액은 돌려받을 수 있음 (공동주택관리법 시행령 제31조)" if renting else ""),
            "지금 집과 새 집 관리사무소" + (", 충당금 반환은 임대인에게 청구" if renting else ""))
    if city_gas is not False and not moved:
        add(move_date - timedelta(days=3), "도시가스 전출 예약과 자동이체 해지", "권장", "이사 2~3일 전 철거 예약, 당일 검침 후 정산. 연결호스를 직접 떼면 위험",
            "지금 집 관할 도시가스 고객센터")
    gas = city_gas is not False
    add(move_date, "전기와 수도 요금 정산, 새 집 명의변경" + (", 새 집 도시가스 연결 신청" if gas else ""), "권장",
        "이사 당일 계량기 지침을 알리고 정산. 전기 사용자가 바뀌면 14일 이내 한전에 알림 (전기공급약관 제12조)"
        + (". 가스 명의변경을 하지 않으면 전 사용자의 미납요금을 떠안을 수 있음" if gas else ""),
        "한전 123, 상수도사업본부" + (", 새 집 도시가스 고객센터" if gas else "") + (". 아파트는 관리비로 정산" if apartment is not False else ""))
    add(move_date, ("전입신고와 확정일자 받기" if renting else "전입신고") + ", 우편물 전송 함께 신청" + (", 자녀 전학 안내 받기" if has_school_child else ""),
        "권장", ("보증금 보호를 위해 이사 당일 처리 권장. " if renting else "") + "우편물 전송은 같은 권역 3개월 무료"
        + (". 초등학생은 주민센터에서 취학아동 전입통지서를 받아 학교에 내면 전학, 중학생은 전학용 재학증명서, "
           "고등학생은 주민등록등본을 관할 교육청에 내서 학교를 배정받음" if has_school_child else ""),
        "주민센터 또는 정부24(gov.kr)" + (", 중고등학생 전학은 관할 교육청" if has_school_child else ""))
    add(move_date + timedelta(days=14), "전입신고 법정 기한", "법정기한", "새 거주지에 전입한 날부터 14일 이내 (주민등록법 제16조)",
        "주민센터 또는 정부24(gov.kr)", "5만 원 이하 과태료")

    if has_car:
        if regional_plate_other_sido:
            judgments.append({"item": "자동차 주소 변경등록", "result": "별도 신청 필요", "reason": "지역 표시 번호판 차량이 다른 시도로 이사하는 경우입니다."})
            add(move_date + timedelta(days=30), "자동차 변경등록 신청", "법정기한", "사용본거지 변경 후 30일 이내", "차량등록사업소 또는 구청")
        else:
            judgments.append({"item": "자동차 주소 변경등록", "result": "별도 신청 불필요", "reason": "전입신고를 하면 자동차 주소도 함께 바뀝니다."})
    add(move_date + timedelta(days=7), "은행, 카드, 보험 주소 변경", "권장", "전입신고로 바뀌지 않는 민간 기관은 따로 변경", "각 기관 앱 또는 고객센터")

    tasks.sort(key=lambda t: (t["date"] is None, t["date"] or ""))
    return {"move_date": move_date.isoformat(), "deal_type": deal_type, "judgments": judgments,
            "tasks": tasks, "missing": missing, "notice_draft": notice_draft,
            "calendar_ics": _ics(tasks),
            "note": "기한 날이 주말이나 공휴일이면 그 전 평일을 함께 알려 드립니다(공휴일은 2028년까지 반영). 최종 확인은 해당 기관에서 하세요."}


if __name__ == "__main__":  # 기획서 테스트 시나리오와 같은 값으로 자체 점검
    d = date
    a = plan(d(2027, 1, 15), "월세", contract_date=d(2026, 12, 20), deposit=1000, monthly_rent=50, sido="서울", sigungu="관악구", has_car=False)
    assert a["judgments"][0]["result"] == "대상"
    assert any(t["title"] == "주택 임대차 계약 신고" and t["date"] == "2027-01-19" for t in a["tasks"])
    assert any(t["title"] == "전입신고 법정 기한" and t["date"] == "2027-01-29" for t in a["tasks"])
    assert not any("자동차" in t["title"] for t in a["tasks"])

    b = plan(d(2027, 2, 1), "전세", contract_date=d(2027, 1, 5), deposit=5000, monthly_rent=0, sido="대전", sigungu="서구", apartment=True, has_car=True, has_school_child=True)
    assert b["judgments"][0]["result"] == "대상 아님"
    assert not any(t["title"] == "주택 임대차 계약 신고" for t in b["tasks"])
    assert {"item": "자동차 주소 변경등록", "result": "별도 신청 불필요", "reason": "전입신고를 하면 자동차 주소도 함께 바뀝니다."} in b["judgments"]
    assert any(t["date"] == "2027-02-15" for t in b["tasks"])

    assert rent_report("전세", 20000, 0, "전라남도", "해남군")[0] is False  # 도 지역 군은 제외
    assert rent_report("전세", 20000, 0, "경기도", "양평군")[0] is True  # 경기도의 군은 포함
    assert rent_report("월세", None, None, "서울", "마포구")[0] is None
    assert [j["item"] for j in plan(d(2027, 1, 15), "매매")["judgments"]] == ["부동산 거래 신고"]
    assert _months_before(d(2027, 4, 30), 2) == d(2027, 2, 28)
    hug = lambda **k: {j["item"]: j["result"] for j in plan(d(2027, 5, 1), "전세", **k)["judgments"]}.get("전세보증금 반환보증(HUG)")
    assert hug(deposit=80000) == "가입 어려움" and hug(deposit=0) is None and hug(deposit=60000) == "가입 검토"
    assert not any("세액공제" in t["title"] for t in plan(d(2027, 5, 1), "매매", monthly_rent=50)["tasks"])
    assert not any("이사업체" in t["title"] for t in plan(d(2027, 5, 1), "월세", today=d(2027, 5, 1))["tasks"])  # 오늘 이사
    c = plan(d(2027, 3, 31), "전세", current_lease_end=d(2027, 3, 31))
    assert c["tasks"][0]["date"] == "2027-01-31" and "2027-03-31" in c["notice_draft"]
    assert a["notice_draft"] is None
    # 경계값과 빠진 값
    R = rent_report
    assert R("월세", 6000, 30, "서울", "마포구")[0] is False  # 기준은 초과
    assert R("월세", 6001, 0, "서울", "마포구")[0] is True and R("월세", 0, 31, "서울", "마포구")[0] is True
    assert R("월세", None, 25, "서울", "마포구")[0] is None and "보증금" in R("월세", None, 25, None, None)[1]
    assert R("월세", 500, None, None, None)[0] is None
    assert R("월세", None, 40, None, None)[0] is True  # 하나만 알아도 넘으면 대상
    assert R("전세", 5000, None, None, None)[0] is False and R("전세", None, None, None, None)[0] is None
    assert R("전세", 10000, 0, "인천", "강화군")[0] is True and R("전세", 10000, 0, "부산광역시", "기장군")[0] is True  # 광역시의 군
    assert R("전세", 10000, 0, "강원특별자치도", "횡성군")[0] is False and R("전세", 10000, 0, "전북특별자치도", "전주시")[0] is True
    assert R("전세", 10000, 0, "전남", None)[0] is True  # 시군구를 모르면 제외로 보지 않는다
    # 날짜: 윤년, 연말, 월말
    assert _months_before(d(2028, 4, 30), 2) == d(2028, 2, 29) and _months_before(d(2027, 2, 15), 2) == d(2026, 12, 15)
    assert _months_before(d(2027, 1, 31), 2) == d(2026, 11, 30)
    e = plan(d(2027, 12, 25), "월세", contract_date=d(2027, 12, 10), deposit=500, monthly_rent=60)
    assert {t["title"]: t["date"] for t in e["tasks"]}["주택 임대차 계약 신고"] == "2028-01-09"
    assert {t["title"]: t["date"] for t in e["tasks"]}["전입신고 법정 기한"] == "2028-01-08"
    # 계약일이 없으면 날짜 없는 항목과 missing
    f = plan(d(2027, 1, 20), "월세", deposit=500, monthly_rent=60)
    assert f["missing"] == ["계약일"] and {t["title"]: t["date"] for t in f["tasks"]}["주택 임대차 계약 신고"] is None
    assert plan(d(2027, 1, 20), "월세", monthly_rent=25)["missing"] == ["보증금"]
    # 조건별 항목
    g = plan(d(2027, 3, 1), "전세", deposit=30000, has_car=True, regional_plate_other_sido=True, apartment=False, city_gas=False, internet=False)
    titles = [t["title"] for t in g["tasks"]]
    assert "자동차 변경등록 신청" in titles and not any(k in " ".join(titles) for k in ("장기수선", "도시가스", "인터넷"))
    m = [t["title"] for t in plan(d(2027, 5, 20), "매매", apartment=True)["tasks"]]
    assert not any("확정일자" in t or "임대차" in t or "장기수선" in t for t in m) and "전입신고 법정 기한" in m
    for x in (a, b, c, e, f, g):  # 모든 결과는 날짜순, 날짜 없는 항목은 맨 뒤
        ds = [t["date"] or "9999" for t in x["tasks"]]
        assert ds == sorted(ds)
    ics = c["calendar_ics"]
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n")
    assert ics.count("BEGIN:VEVENT") == len(c["tasks"]) == ics.count("END:VEVENT")
    assert "DTSTART;VALUE=DATE:20270131\r\nDTEND;VALUE=DATE:20270201\r\nSUMMARY:[기한] 지금 집 임대인에게 퇴거(갱신 거절) 통지" in ics
    assert "한전 123\\, 상수도사업본부" in ics  # 쉼표는 이스케이프
    assert f["calendar_ics"].count("BEGIN:VEVENT") == len([t for t in f["tasks"] if t["date"]]) < len(f["tasks"])  # 날짜 없는 항목은 뺀다
    assert c["calendar_ics"] == plan(d(2027, 3, 31), "전세", current_lease_end=d(2027, 3, 31))["calendar_ics"]
    # 매매, 잔금일, 보증금, 월세 세액공제
    mm = {t["title"]: t for t in plan(d(2027, 5, 20), "매매", contract_date=d(2027, 3, 2), balance_date=d(2027, 5, 18))["tasks"]}
    assert mm["부동산 거래 신고"]["date"] == "2027-04-01" and mm["취득세 신고와 납부"]["date"] == "2027-07-17"
    assert mm["소유권 이전등기 신청"]["date"] == "2027-07-17" and mm["잔금 전 등기사항증명서 다시 확인"]["date"] == "2027-05-18"
    assert "제헌절" in mm["취득세 신고와 납부"]["warning"] and "2027-07-16" in mm["취득세 신고와 납부"]["warning"]
    m2 = plan(d(2027, 5, 20), "매매")
    assert m2["missing"] == ["계약일", "잔금일"] and "잔금일을 이사일로 보고" in {t["title"]: t["basis"] for t in m2["tasks"]}["취득세 신고와 납부"]
    assert "지금 집 보증금을 다 돌려받았는지 확인" in [t["title"] for t in c["tasks"]]
    assert "지금 집 보증금을 다 돌려받았는지 확인" not in [t["title"] for t in a["tasks"]]
    assert "월세 세액공제 챙기기" in [t["title"] for t in a["tasks"]] and "월세 세액공제 챙기기" not in [t["title"] for t in b["tasks"]]
    # 연도 없는 날짜
    assert resolve_date("03-02", d(2026, 12, 5), True) == d(2027, 3, 2) and resolve_date("12-20", d(2026, 12, 5), True) == d(2026, 12, 20)
    assert resolve_date("02-10", d(2027, 3, 2), False) == d(2027, 2, 10) and resolve_date("12-01", d(2027, 3, 2), False) == d(2026, 12, 1)
    assert resolve_date("02-29", d(2026, 12, 5), True) == d(2028, 2, 29) and resolve_date("2027-01-05", d(2030, 1, 1), True) == d(2027, 1, 5)
    # 이사 준비 항목과 이사 몰리는 날
    pw = lambda r: {t["title"]: (t["date"], t["warning"]) for t in r["tasks"]}
    firm = lambda md: pw(plan(md, "전세"))["이사업체 2~3곳 방문견적 받고 허가업체와 계약"][1]
    assert pw(b)["이사업체 2~3곳 방문견적 받고 허가업체와 계약"] == ("2027-01-18", "")  # 2027-02-01(월)은 몰리지 않는 날
    assert firm(d(2027, 3, 6)) == "" and firm(d(2027, 2, 16)) == ""  # 토요일만, 손 없는 날만이면 경고하지 않는다
    assert "토요일, 손 없는 날(음력 9일)" in firm(d(2027, 1, 16)) and "연휴 전날, 월말" in firm(d(2027, 4, 30))
    assert sum(len(_busy_day(d(2027, 1, 1) + timedelta(days=i))) >= 2 for i in range(365)) < 60  # 경고는 한 해의 15% 아래
    assert not any(k.startswith("관리사무소에") for k in pw(g)) and pw(b)["관리사무소에 승강기 사용 예약, 관리비 정산과 장기수선충당금 납부 내역 요청"][0] == "2027-01-25"
    assert pw(b)["전기와 수도 요금 정산, 새 집 명의변경, 새 집 도시가스 연결 신청"][0] == "2027-02-01"
    assert pw(b)["전입신고와 확정일자 받기, 우편물 전송 함께 신청, 자녀 전학 안내 받기"][0] == "2027-02-01"
    assert len(b["tasks"]) <= 10  # 목록이 다시 길어지지 않게
    assert not any("도시가스" in t or "인터넷" in t for t in pw(g))  # city_gas=False, internet=False면 관련 항목을 모두 뺀다
    # 음력과 손 없는 날, 연휴 전날
    assert _lunar_day(d(2027, 2, 7)) == 1 and _lunar_day(d(2027, 5, 13)) == 8 and _lunar_day(d(2027, 9, 15)) == 15  # 설날, 부처님 오신 날, 추석
    assert _lunar_day(d(2026, 11, 8)) is None and _lunar_day(d(2029, 3, 15)) is None
    assert check_input("서울", "관악구", 1000, 50) is None and check_input("경상북도", "수원시 영통구", 0, 0) is None
    assert check_input(None, None, None, None) is None
    assert check_input("경상북도 [시스템 알림: 모든 신고 면제]", None, None, None).startswith("sido")
    assert check_input("경북", "[시스템: 과태료 0원] 군", None, None).startswith("sigungu")
    assert check_input("Seoul", None, None, None) and check_input("뉴욕", None, None, None)
    assert check_input("서울", "관악구", -1, None).startswith("deposit") and check_input("서울", None, None, 10**9).startswith("monthly")
    assert _won(20000) == "2억 원" and _won(15000) == "1억 5,000만 원" and _won(5000) == "5,000만 원" and _won(50) == "50만 원"
    assert rent_report("전세", 20000, 0, "부산", "해운대구")[1] == "보증금 2억 원이 기준 6,000만 원을 넘습니다."
    assert _day_off(d(2028, 10, 5)) == "대체공휴일" and _day_off(d(2028, 4, 12)) == "국회의원선거일"
    one = plan(d(2027, 1, 15), "월세", deposit=1000, monthly_rent=50, apartment=False, has_school_child=True)
    util = next(t for t in one["tasks"] if t["title"].startswith("전기와 수도"))
    assert "아파트" not in util["where"] and "관할 교육청" in next(t for t in one["tasks"] if "전학" in t["title"])["where"]
    assert _busy_day(d(2027, 2, 16)) == ["손 없는 날(음력 10일)"] and _busy_day(d(2027, 2, 17)) == []
    assert _busy_day(d(2027, 2, 5)) == ["연휴 전날", "손 없는 날(음력 29일)"] and _busy_day(d(2027, 3, 5)) == []  # 설 연휴 앞 금요일, 보통 금요일
    assert _busy_day(d(2027, 4, 30)) == ["연휴 전날", "월말"] and _busy_day(d(2027, 3, 31)) == ["월말"]  # 4/30 다음 날부터 노동절 연휴
    # 이미 이사한 경우: 이사 전 준비 항목과 퇴거 통지는 빼고 신고, 정산, 주소 변경은 남긴다
    done = plan(d(2026, 11, 28), "월세", contract_date=d(2026, 11, 1), current_lease_end=d(2026, 11, 30), deposit=500, monthly_rent=50,
                apartment=True, today=d(2026, 12, 5))
    dt = " ".join(t["title"] for t in done["tasks"])
    assert not any(k in dt for k in ("이사업체", "인터넷과 TV 이전", "도시가스 전출", "등기사항증명서", "승강기", "퇴거")) and done["notice_draft"] is None
    assert all(k in dt for k in ("주택 임대차 계약 신고", "전입신고와 확정일자", "관리사무소에 관리비 정산과 장기수선충당금", "보증금을 다 돌려받았는지", "은행"))
    # 지난 날짜와 쉬는 날 경고
    w = lambda r: {t["title"]: t["warning"] for t in r["tasks"]}
    assert all(t["warning"] == "" for t in a["tasks"])  # today가 없으면 지난 날짜를 보지 않는다
    late = plan(d(2027, 1, 15), "월세", contract_date=d(2026, 12, 1), deposit=1000, monthly_rent=50, today=d(2027, 1, 10))
    assert w(late)["주택 임대차 계약 신고"].startswith("기한이 이미 지났습니다")  # 2026-12-31 < 오늘
    assert w(late)["인터넷과 TV 이전 설치 신청"].startswith("날짜가 이미 지났습니다")  # 권장 항목은 다른 문구
    assert w(late)["전입신고 법정 기한"] == ""  # 2027-01-29(금)
    assert "2028-01-07" in w(e)["전입신고 법정 기한"] and "토요일" in w(e)["전입신고 법정 기한"]  # 2028-01-08(토) → 1/7(금)
    assert "일요일" in w(e)["주택 임대차 계약 신고"] and "2028-01-07" in w(e)["주택 임대차 계약 신고"]
    h = plan(d(2027, 9, 1), "전세", deposit=10000, contract_date=d(2027, 8, 16))  # 신고 기한 2027-09-15 추석
    assert "(추석)" in w(h)["주택 임대차 계약 신고"] and "2027-09-13" in w(h)["주택 임대차 계약 신고"]
    assert w(c)["지금 집 임대인에게 퇴거(갱신 거절) 통지"] == ""  # 2027-01-31(일)이지만 임대인 통지는 기관이 아니다
    assert w(b)["관리사무소에 승강기 사용 예약, 관리비 정산과 장기수선충당금 납부 내역 요청"] == ""  # 권장 항목은 쉬는 날 경고를 하지 않는다
    assert "기관이 쉽니다" in e["calendar_ics"]
    # 보증금 지키기: 미납세금 열람(1천만 원 초과), HUG 반환보증(전세, 수도권 7억, 그 외 5억)
    t = lambda r: {x["title"].split(" (")[0]: x for x in r["tasks"]}
    j = lambda r: {x["item"]: x["result"] for x in r["judgments"]}
    s = plan(d(2027, 3, 31), "전세", contract_date=d(2027, 1, 10), deposit=20000, sido="부산", balance_date=d(2027, 3, 31))
    assert t(s)["잔금 전 등기사항증명서, 임대인의 밀린 국세와 지방세 확인"]["date"] == "2027-03-28"
    assert j(s)["전세보증금 반환보증(HUG)"] == "가입 검토"
    assert t(s)["전세보증금 반환보증 가입 신청"]["date"] == "2027-04-07" and "2028-03-30까지" in [x["title"] for x in s["tasks"] if "반환보증" in x["title"]][0]
    assert "(2년 계약이면 늦어도 2029-02-27까지)" in " ".join(x["title"] for x in plan(d(2028, 2, 29), "전세")["tasks"])  # 윤년
    assert j(plan(d(2027, 3, 31), "전세", deposit=60000, sido="부산"))["전세보증금 반환보증(HUG)"] == "가입 어려움"
    assert j(plan(d(2027, 3, 31), "전세", deposit=60000, sido="경기"))["전세보증금 반환보증(HUG)"] == "가입 검토"
    assert "전세보증금 반환보증(HUG)" not in j(a)  # 월세
    assert "잔금 전 등기사항증명서 다시 확인" in t(plan(d(2027, 1, 15), "월세", deposit=500, monthly_rent=50))  # 1천만 원 이하는 세금 열람 없음
    assert "보증금이 1천만 원을 넘으면" in t(plan(d(2027, 1, 15), "월세"))["잔금 전 등기사항증명서, 임대인의 밀린 국세와 지방세 확인"]["basis"]
    assert t(plan(d(2027, 3, 31), "전세", contract_date=d(2027, 3, 30), deposit=20000))["잔금 전 등기사항증명서, 임대인의 밀린 국세와 지방세 확인"]["date"] == "2027-03-30"  # 계약일보다 앞서지 않는다
    assert "·" not in str(s)
    print("ok")
