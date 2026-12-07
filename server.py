"""이사 할 일 판정 MCP 서버 (Streamable HTTP, /mcp)."""
import inspect
import os
from datetime import date, datetime, timedelta, timezone

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import ValidationError

import guide
import rules


class Server(MCPServer):
    async def call_tool(self, name, arguments, context=None):
        try:
            return await super().call_tool(name, arguments, context)
        except UnexpectedToolError:
            raise  # SDK가 이미 내용 없이 "Error executing tool"만 돌려준다
        except ToolError as e:
            # SDK 기본 메시지는 거절한 입력값(input_value)이나 도구 이름을 그대로 되돌려 줘서, 입력에 숨긴 지시문이 모델에게 다시 들어간다
            if isinstance(e.__cause__, ValidationError):
                fields = sorted({str(er["loc"][0]) for er in e.__cause__.errors() if er["loc"]})
                raise ToolError(f"입력 형식이 맞지 않습니다({', '.join(fields)}). 도구 설명의 형식대로 넣거나, 모르는 값은 비워 두세요.") from None
            raise ToolError("도구를 실행하지 못했습니다. 도구 이름과 입력을 확인하세요.") from None


mcp = Server("moving-rules", instructions="이사 조건을 받아 신고 의무를 판정하고 날짜순 할 일 목록을 계산한다.")


def _plan(
    move_date: str,
    deal_type: str,
    contract_date: str | None = None,
    current_lease_end: str | None = None,
    deposit_manwon: int | None = None,
    monthly_rent_manwon: int | None = None,
    sido: str | None = None,
    sigungu: str | None = None,
    apartment: bool | None = None,
    has_car: bool | None = None,
    regional_plate_other_sido: bool = False,
    has_school_child: bool | None = None,
    city_gas: bool | None = None,
    internet: bool | None = None,
    balance_date: str | None = None,
    already_moved: bool = False,
) -> dict:
    """이사 조건으로 신고 의무를 판정하고 실제 날짜가 붙은 할 일 목록을 돌려준다.

    날짜는 YYYY-MM-DD. 사용자가 연도를 말하지 않았으면 MM-DD로 넣는다(연도는 이 도구가 정한다).
    deal_type은 "전세", "월세", "매매" 중 하나. balance_date는 잔금일.
    already_moved는 사용자가 이미 이사했다고 말했으면 true(연도 없는 이사일을 지난 날짜로 본다).
    금액은 만 원 단위 정수(보증금 1,000만 원이면 1000, 월세 없음은 0).
    sido와 sigungu는 새 집 주소(예: "서울", "관악구"). 사용자가 말하지 않은 값은 넣지 말 것.
    apartment는 관리사무소가 있는 아파트나 오피스텔이면 true, 원룸, 빌라, 단독주택이면 false.
    """
    # 예외를 던지면 모델에는 "Error executing tool"만 보여서, 고칠 수 있게 사유를 결과로 돌려준다
    if deal_type not in ("전세", "월세", "매매"):
        return {"error": 'deal_type은 "전세", "월세", "매매" 중 하나여야 합니다.'}
    if err := rules.check_input(sido, sigungu, deposit_manwon, monthly_rent_manwon):
        return {"error": err}
    today = datetime.now(timezone(timedelta(hours=9))).date()  # 한국 시간, 서머타임 없음
    try:
        move = rules.resolve_date(move_date, today, forward=not already_moved)
        # 계약일과 잔금일은 이사일 이전, 지금 집 만료일은 오늘 이후에서 가장 가까운 날
        past = lambda s: rules.resolve_date(s, move, forward=False) if s else None
        lease_end = rules.resolve_date(current_lease_end, today, forward=True) if current_lease_end else None
        contract, balance = past(contract_date), past(balance_date)
    except ValueError:
        return {"error": "날짜는 YYYY-MM-DD 또는 MM-DD 형식이어야 합니다. 정확한 날짜를 모르면 사용자에게 되물으세요."}
    if move > today + timedelta(days=1095):  # 공휴일 표도 2028년까지라 먼 미래는 잘못 들었을 가능성이 크다
        return {"error": f"이사일({move})이 3년 넘게 남았습니다. 사용자에게 날짜를 다시 확인하세요."}
    # 계약일과 잔금일이 이사일보다 늦거나 2년 넘게 앞서면 잘못 들었을 가능성이 커서 계산하지 않고 되묻게 한다
    for label, d in (("계약일", contract), ("잔금일", balance)):
        if d and not move - timedelta(days=730) <= d <= move:
            return {"error": f"{label}({d})이 이사일({move})보다 늦거나 2년 넘게 앞섭니다. 사용자에게 날짜를 다시 확인하세요."}
    if lease_end and abs((lease_end - move).days) > 365:
        return {"error": f"지금 집 계약 만료일({lease_end})이 이사일({move})과 1년 넘게 떨어져 있습니다. 사용자에게 날짜를 다시 확인하세요."}
    return rules.plan(
        move, deal_type, contract, lease_end, deposit_manwon, monthly_rent_manwon,
        sido, sigungu, apartment, has_car, regional_plate_other_sido, has_school_child, city_gas, internet,
        balance_date=balance, today=today,
    )


# 빌더는 도구 결과를 일정 길이에서 자른다. 달력 파일 내용이 결과의 절반을 넘어 note까지 잘려서 따로 돌려준다
def plan_move(**kw) -> dict:
    r = _plan(**kw)
    if "error" in r:
        return r
    r.pop("calendar_ics")
    return {"note": r.pop("note"), "judgments": r.pop("judgments"), "missing": r.pop("missing"), **r}  # 잘려도 앞쪽은 남는다


def calendar_file(**kw) -> dict:
    r = _plan(**kw)
    return r if "error" in r else {"file_name": "isatnal.ics", "calendar_ics": r["calendar_ics"]}


CALENDAR_DOC = """plan_move와 같은 값을 받아 할 일 목록을 달력 앱에 넣을 수 있는 iCalendar 파일 내용(calendar_ics)을 돌려준다.
    파일을 저장하는 도구가 있을 때만, plan_move를 부른 뒤 같은 값으로 부른다."""
for f, doc in ((plan_move, _plan.__doc__), (calendar_file, CALENDAR_DOC)):
    # 두 도구가 같은 입력 스키마를 쓰도록 _plan의 시그니처를 그대로 씌운다
    f.__signature__, f.__annotations__, f.__doc__ = inspect.signature(_plan), {**_plan.__annotations__, "return": dict}, doc
    mcp.tool()(f)


@mcp.tool()
def search_guide(query: str) -> dict:
    """법제처 찾기 쉬운 생활법령정보 "이사" 편 본문에서 질문과 관련된 부분을 찾아 돌려준다.

    절차나 법적 근거를 묻는 질문에만 쓴다. 날짜와 신고 대상 판정은 plan_move가 한다.
    query는 찾을 내용을 한국어 핵심어로(예: "장기수선충당금 반환").
    """
    found = guide.search(query[:100])  # 검색에는 핵심어만 필요하다. 긴 글을 통째로 넣는 요청을 막는다
    return {"source": guide.SOURCE, "results": found, "note": "" if found else "관련 내용을 찾지 못했습니다."}


if __name__ == "__main__":
    import hmac

    import uvicorn

    # 프록시(터널, 플랫폼) 뒤에서는 Host 헤더가 내부 주소와 달라 DNS rebinding 검사를 끈다
    app = mcp.streamable_http_app(
        stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    token = os.environ.get("MCP_TOKEN", "").encode()  # 공개 주소로 열 때만 설정. 값은 600 권한 파일에서 래퍼가 읽는다

    async def guarded(scope, receive, send):
        if token and scope["type"] == "http" and not hmac.compare_digest(dict(scope["headers"]).get(b"x-mcp-token", b""), token):
            await send({"type": "http.response.start", "status": 401, "headers": []})
            await send({"type": "http.response.body", "body": b""})
            return
        await app(scope, receive, send)

    uvicorn.run(guarded, host=os.environ.get("MCP_HOST", "0.0.0.0"), port=int(os.environ.get("MCP_PORT", "8000")))
