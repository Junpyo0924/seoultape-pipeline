"""실시간 공시 갱신: 새 공시가 올라오면 시가총액 상위 100개 회사 페이지와 'Latest filings' 피드에 반영.
실행: GitHub Actions가 평일 15분마다, 밤·주말은 1시간마다 실행 (예약은 Cloudflare Worker가 한국 시간 기준으로 판단).
- DART 공시 목록은 접수 즉시 올라온다. 오늘·어제 접수분을 읽어 아직 반영 안 된 것만 처리.
- 새 공시는 원문을 읽어 사실 추출(facts.py) → 번역(translate.py) → 숫자 검산(verify.py) → 사이트 재생성.
- 풍문·보도 관련 조회공시 답변은 rumor=True 로 표시해 사이트에서 'Press report' 배지와 회사 답변을 함께 보여준다.
결과: data/live.json (최근 7일 새 공시), data/companies.json 갱신. 'NEW n'(새 공시 수) 출력."""
import json
import re
from datetime import date, datetime, timedelta

from collect import ROUTINE, classify, doc_text, english_names
from common import ROOT, env, get_json
from companies import cached
from facts import extract

DART = "https://opendart.fss.or.kr/api"
LIVE = ROOT / "data" / "live.json"
RUMOR_CATS = {"rumor_response"}


def todays_filings(k):
    """오늘과 어제 접수된 유가증권시장(KOSPI) 공시 전부 (모든 페이지)."""
    bgn = (date.today() - timedelta(days=1)).strftime("%Y%m%d")
    end = date.today().strftime("%Y%m%d")
    rows, page = [], 1
    while True:
        d = get_json(f"{DART}/list.json", {"crtfc_key": k, "bgn_de": bgn, "end_de": end, "corp_cls": "Y",
                                           "page_count": 100, "page_no": page})
        rows += d.get("list", [])
        if d.get("status") != "000" or page >= d.get("total_page", 1):
            break
        page += 1
    return rows


def main():
    k = env("DART_API_KEY")
    cp = ROOT / "data" / "companies.json"
    cos = json.loads(cp.read_text())
    by_cc = {c["corp_code"]: c for c in cos["companies"]}
    live = json.loads(LIVE.read_text()) if LIVE.exists() else {"items": []}
    seen = {x["rcept_no"] for x in live["items"]} | {f["rcept_no"] for c in cos["companies"] for f in c["filings"]}
    new, changed = [], False
    try:
        filings = todays_filings(k)
    except Exception as ex:  # DART 점검·일시 장애(예: 새벽 06시대 시간초과): 이번 회차는 건너뛰고 다음 회차에 따라잡는다
        print(f"WARN DART 목록 조회 실패, 이번 회차 건너뜀: {ex}")
        filings = []
    for f in filings:
        if f["rcept_no"] in seen:
            continue
        title = f["report_nm"].strip()
        if title.startswith("[기재정정]") and f["corp_code"] in by_cc:  # 상위 100개 회사의 정정 공시 → 원 공시에 표시
            from companies import attach_corrections
            attach_corrections(by_cc[f["corp_code"]]["filings"], [{"base": re.sub(r"\s+", "", title[len("[기재정정]"):]), "rcept_dt": f["rcept_dt"], "rcept_no": f["rcept_no"],
                                                                   "url": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={f['rcept_no']}"}])
            cached("doc_text", f["rcept_no"], lambda f=f: doc_text(k, f["rcept_no"], 60000), max_age_days=None)
            changed = True
            continue
        cat = classify(title)
        is_top = f["corp_code"] in by_cc
        foreign_5pct = cat == "major_holder_5pct" and not re.search(r"[가-힣]", f.get("flr_nm", ""))
        # 상위 100개 회사의 주요 공시 + 모든 KOSPI 회사의 큰 사건(생산중단, 공개매수, 최대주주변경, 루머 답변)
        big = cat in {"production_halt", "tender_offer", "control_change", "rumor_response", "supply_contract"}
        if not cat or title.startswith("[") or (cat in ROUTINE and not foreign_5pct) or not (is_top or big):
            continue
        item = {"rcept_no": f["rcept_no"], "rcept_dt": f["rcept_dt"], "report_nm": title, "category": cat,
                "corp_code": f["corp_code"], "corp_name": f["corp_name"], "stock_code": f.get("stock_code"),
                "url": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={f['rcept_no']}",
                "rumor": cat in RUMOR_CATS, "seen_at": datetime.now().strftime("%Y-%m-%d %H:%M KST"),
                "top100": is_top, "name_en": by_cc[f["corp_code"]].get("name_en") if is_top else None}
        txt = cached("doc_text", f["rcept_no"], lambda f=f: doc_text(k, f["rcept_no"], 60000), max_age_days=None)
        facts, _ = extract({**item, "text_ko": txt}, cos["usdkrw"])
        item.update(facts)
        new.append(item)
        if is_top:
            c = by_cc[f["corp_code"]]
            c["filings"].insert(0, {x: item[x] for x in ("rcept_no", "rcept_dt", "report_nm", "category", "url")} | facts)
    if new or changed:
        english_names(k, new)
        cutoff = (date.today() - timedelta(days=7)).strftime("%Y%m%d")
        live["items"] = sorted(new + [x for x in live["items"] if x["rcept_dt"] >= cutoff],
                               key=lambda x: x["rcept_no"], reverse=True)
        cp.write_text(json.dumps(cos, ensure_ascii=False))
    # 첫 시도에 원문을 못 받은 공시(DART 문서 생성 지연)는 원문을 다시 받아 숫자도 다시 뽑는다
    tcache = ROOT / "data" / "cache" / "doc_text.json"
    have = {r for r, v in json.loads(tcache.read_text()).items() if v.get("v")} if tcache.exists() else set()
    for x in [x for x in live["items"] if x["rcept_no"] not in have][:15]:
        txt = doc_text(k, x["rcept_no"], 60000)
        if txt:
            cached("doc_text", x["rcept_no"], lambda t=txt: t, max_age_days=None)
            facts, _ = extract({**x, "text_ko": txt}, cos["usdkrw"])
            x.update(facts)
            print("RETEXT", x["rcept_no"], x["corp_name"])
    live["checked_at"] = datetime.now().strftime("%Y-%m-%d %H:%M KST")
    LIVE.write_text(json.dumps(live, ensure_ascii=False))
    print(f"NEW {len(new)}")


if __name__ == "__main__":
    main()
