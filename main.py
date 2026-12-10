import json, re, time, hashlib
from datetime import date
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from google import genai
from google.genai import types

GEMINI_API_KEY = "AQ.Ab8RN6KmYDcTkEkaJT5yWBWCf2veGuVCjY8zqAxnglO5PUtY-w"
MODELS = ["gemini-3.5-flash-lite", "gemini-flash-lite-latest"]
CACHE_FILE = Path(__file__).parent / "cache.json"
TTL = 6 * 3600  # 같은 조건은 6시간 동안 저장된 결과 재사용

client = genai.Client(api_key=GEMINI_API_KEY)
app = FastAPI()


class Req(BaseModel):
    query: str = ""
    kind: str = "전체"        # 전체 / 자격증 / 정부지원
    category: str = "전체"
    age: int | None = None
    region: str = ""
    status: str = ""
    income: str = ""
    only_open: bool = True
    refresh: bool = False


def load_cache():
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def build_prompt(r: Req) -> str:
    today = date.today().isoformat()
    conds = []
    if r.age: conds.append(f"나이 만 {r.age}세")
    if r.region: conds.append(f"거주지역 {r.region}")
    if r.status: conds.append(f"신분 {r.status}")
    if r.income: conds.append(f"소득 {r.income}")
    cond_text = ", ".join(conds) if conds else "조건 없음"
    return f"""오늘은 {today}이다. 구글 검색으로 최신 공식 정보를 확인해서 대한민국의 IT 관련 정보를 찾아라.
대상 종류: {r.kind} (자격증은 IT 자격증 시험 일정, 정부지원은 IT 교육·훈련·취업·창업·자격증 응시료 지원 등)
분야: {r.category}
검색어: {r.query or '없음'}
내 조건: {cond_text}
내 조건에 해당하지 않는 항목은 제외하고, 확실하지 않은 정보는 추측하지 말고 "확인 필요"라고 적어라.
{'이미 마감된 항목은 제외하라.' if r.only_open else '마감된 항목도 포함하라.'}
결과는 최대 10개이며, 설명 없이 아래 형식의 JSON 배열만 출력하라.
[{{"name":"이름","kind":"자격증 또는 정부지원","category":"분야","organizer":"주관기관","schedule":"접수·시험 일정 또는 신청 기간","status":"접수중|예정|마감|상시|미공고","eligibility":"대상·조건","benefit":"혜택 또는 시험 내용","url":"공식 홈페이지 주소(세부 페이지를 지어내지 말고 확실한 도메인만)","note":"주의사항"}}]"""


def parse_json(text: str):
    text = re.sub(r"```(?:json)?", "", text).strip()
    s, e = text.find("["), text.rfind("]")
    if s == -1 or e == -1:
        return []
    try:
        return json.loads(text[s:e + 1])
    except Exception:
        return []


@app.get("/", response_class=HTMLResponse)
def index():
    return (Path(__file__).parent / "index.html").read_text(encoding="utf-8")


@app.post("/search")
def search(r: Req):
    key = hashlib.md5(r.model_dump_json(exclude={"refresh"}).encode()).hexdigest()
    cache = load_cache()
    hit = cache.get(key)
    if hit and not r.refresh and time.time() - hit["t"] < TTL:
        return {**hit["data"], "cached": True, "fetched_at": hit["t"]}

    resp, warning, last_err = None, "", ""
    for use_search in (True, False):
        for model in MODELS:
            try:
                cfg = types.GenerateContentConfig(
                    tools=[types.Tool(google_search=types.GoogleSearch())] if use_search else None,
                    temperature=0.2,
                )
                resp = client.models.generate_content(model=model, contents=build_prompt(r), config=cfg)
                if not use_search:
                    warning = "검색 한도를 넘어 실시간 검색 없이 답했습니다. 날짜가 최신이 아닐 수 있으니 공식 사이트에서 확인하세요."
                break
            except Exception as ex:
                last_err = str(ex)
        if resp:
            break
    if not resp:
        return {"items": [], "sources": [], "error": f"검색 실패(한도 초과 가능): {last_err[:200]}"}

    items = parse_json(resp.text or "")
    if r.only_open:
        items = [i for i in items if i.get("status") != "마감"]
    sources = []
    try:
        for c in resp.candidates[0].grounding_metadata.grounding_chunks or []:
            if c.web and c.web.uri:
                sources.append({"title": c.web.title or c.web.uri, "url": c.web.uri})
    except Exception:
        pass
    data = {"items": items, "sources": sources[:8], "warning": warning}
    if items and not warning:
        cache[key] = {"t": time.time(), "data": data}
        CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return {**data, "cached": False, "fetched_at": time.time()}
