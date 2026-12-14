"""번역 검산: 영어 번역에 나온 숫자(금액·퍼센트·날짜·큰 정수)가 한국어 원문에 실제로 있는지 자동 대조.
사용법: python3 pipeline/verify.py [--show N]
결과: data/verify.json {rcept_no: {"ok": bool, "bad": [의심 항목...]}}
- 원문에 근거가 없는 숫자가 하나라도 있으면 ok=False. 사이트는 이런 번역을 싣지 않고 '검토 중'으로 표시한다.
- 금액은 원문 단위(원·천원·백만원·억원·조원)를 모두 고려해 표시 자릿수 반올림 범위 안이면 일치로 본다."""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TR = ROOT / "data" / "translations.json"
TEXTS = ROOT / "data" / "cache" / "doc_text.json"
OUT = ROOT / "data" / "verify.json"

UNITS = [1, 1e3, 1e4, 1e6, 1e8, 1e12]
MULT = {"mn": 1e6, "tn": 1e12, "trillion": 1e12, "bn": 1e9, "billion": 1e9, "m": 1e6, "million": 1e6, "k": 1e3}


def ko_numbers(t: str) -> list[float]:
    out = []
    for m in re.finditer(r"-?\d[\d,]*(?:\.\d+)?", t):
        s = m.group(0).replace(",", "")
        try:
            out.append(float(s))
        except ValueError:
            pass
    # '1조 2,345억' 같은 한국식 큰 단위
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*조(?:\s*(\d[\d,]*)\s*억)?", t):
        out.append(float(m.group(1)) * 1e12 + (float(m.group(2).replace(",", "")) * 1e8 if m.group(2) else 0))
    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*억", t):
        out.append(float(m.group(1).replace(",", "")) * 1e8)
    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*천\s*억", t):  # 5천억
        out.append(float(m.group(1).replace(",", "")) * 1e11)
    return out


def ko_dates(t: str) -> set[str]:
    ds = set()
    for y, mo, d in re.findall(r"(\d{4})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})", t):
        ds.add(f"{y}-{int(mo):02d}-{int(d):02d}")
    for y, mo, d in re.findall(r"(\d{4})(\d{2})(\d{2})", t):
        ds.add(f"{y}-{mo}-{d}")
    for y, mo, d in re.findall(r"'?(\d{2})\s*[./]\s*(\d{1,2})\s*[./]\s*(\d{1,2})", t):  # '19.8.7, 26/09/09, '26 .12.02
        ds.add(f"20{y}-{int(mo):02d}-{int(d):02d}")
    years = set(re.findall(r"(20\d{2})\s*년", t)) | {x[:4] for x in ds}
    for mo, d in re.findall(r"(?<!\d)(\d{1,2})\s*월\s*(\d{1,2})\s*일", t):  # 연도 없이 쓴 '11월 12일'
        for y in years:
            ds.add(f"{y}-{int(mo):02d}-{int(d):02d}")
    return ds


def close(v: float, shown: str, pool: list[float], units=UNITS) -> bool:
    """v(표시값을 원 단위로 바꾼 값)가 원문 숫자 중 하나와 표시 자릿수 반올림 범위 안에서 같은가."""
    dec = len(shown.split(".")[1]) if "." in shown else 0
    mult = abs(v / float(shown)) if float(shown) else 1
    tol = 0.5 * 10 ** -dec * mult * 1.0001
    for n in pool:
        for u in units:
            if abs(n * u - v) <= tol:
                return True
    return False


STANCE = [  # 루머 답변 공시 제목의 회사 입장 → 번역에 반드시 있어야 할 표현
    ("부인", r"\bden(y|ies|ied|ial)\b|not true|untrue|groundless"),
    ("미확정", r"not (yet )?(been )?(decided|final|finali[sz]ed|determined|confirmed|fixed)|undecided|nothing (has been |is )?(yet )?(decided|final|confirmed)|no decision|under review|under consideration|reviewing|being reviewed|nothing specific|ongoing|continu|in talks|discussing|discussion|re-disclos|disclose again|will (re-?)?disclose|update is due|no official"),
]


MONEYWORD = re.compile(r"revenue|sales|profit|loss|income|earnings|assets|liabilit|equity|capital stock|share premium|retained|amount|price|cost|cash|debt|borrowing|dividend|investment|consideration|proceeds|contract value", re.I)
NOTMONEY = re.compile(r"\s?(?:common|preferred|class|registered|treasury|new|existing|ordinary)?\s?(?:shares?|stocks?|units?|people|persons|employees|holders|accounts|votes|cases|days|tonnes|tons|MW|GWh|m2|㎡|sq)", re.I)


def unitless(text_lines: list[str]) -> list[str]:
    """돈 이야기를 하는 줄에 ₩·통화·단위 없이 콤마 숫자만 있으면 독자가 단위를 알 수 없다."""
    bad = []
    for l in text_lines:
        label = l.split(":")[0] if ":" in l else ""
        if not MONEYWORD.search(label) or re.search(r"share|stock|volume|unit|treasury|holding", label, re.I):
            continue
        for m in re.finditer(r"(?<![₩$\d,.\w])-?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\d,.%])", l):
            before = l[max(0, m.start() - 6):m.start()]
            if re.search(r"(₩|USD|EUR|JPY|CNY|GBP|SGD|HKD|\$|[A-Z]{3})\s?-?$", before) or NOTMONEY.match(l[m.end():]):
                continue
            if re.match(r"\s?(won|KRW|bn|m\b|mn|tn|million|billion|trillion|thousand)", l[m.end():], re.I):
                continue
            bad.append(f"unit {m.group(0)}")
    return bad


def check(tr: dict, ko: str, title: str = "") -> list[str]:
    text = " ".join([tr.get("headline", ""), tr.get("summary", "")] + tr.get("full", []))
    pool = ko_numbers(ko) + ko_numbers(re.sub(r"(?<=\d) (?=[\d.])", "", ko))  # 'ㅇ 8 0.1%'처럼 원문 추출 때 띄어진 숫자
    kd = ko_dates(ko)
    bad = []
    t0 = re.sub(r"\s+", "", title)
    for key, pat in STANCE:  # 회사 입장(부인/미확정)이 번역에 그대로 옮겨졌는지
        if f"({key})" in t0 and not re.search(pat, text, re.I):
            bad.append(f"stance {key}")
    # 날짜
    for d in set(re.findall(r"\b(\d{4}-\d{2}-\d{2})\b", text)):
        if d not in kd:
            bad.append(f"date {d}")
    # 원화 금액 (₩57.8bn, ₩3,932, ₩1.2 trillion)
    for m in re.finditer(r"₩\s?([\d,]+(?:\.\d+)?)\s?(tn|trillion|bn|billion|million|mn|m|k)?\b", text):
        shown = m.group(1).replace(",", "")
        v = float(shown) * MULT.get((m.group(2) or "").lower(), 1)
        if not close(v, shown, [abs(x) for x in pool]):
            bad.append(f"amount {m.group(0)}")
    # 퍼센트
    for m in re.finditer(r"(?<![\d,])(-?\d[\d,]*(?:\.\d+)?)\s?%", text):
        shown = m.group(1).replace(",", "")
        v = abs(float(shown))
        if not close(v, shown, [abs(x) for x in pool], [1]):
            bad.append(f"percent {m.group(0)}")
    # 큰 정수 (주식 수 등, 콤마 포함 5자리 이상)
    for m in re.finditer(r"(?<![₩\d.,])(\d{1,3}(?:,\d{3})+)(?![\d,.%])", text):
        v = float(m.group(1).replace(",", ""))
        if v >= 10000 and v not in [abs(x) for x in pool] and not close(v, m.group(1).replace(",", ""), pool):
            bad.append(f"number {m.group(1)}")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", type=int, default=0)
    ap.add_argument("--reject", action="store_true", help="검산 실패 번역을 빼서 다음 번역 때 다시 하게 한다")
    a = ap.parse_args()
    trs = json.loads(TR.read_text())
    texts = {k: v["v"] for k, v in json.loads(TEXTS.read_text()).items() if v.get("v")}
    for w in sorted((ROOT / "data" / "weekly").glob("*.json")):  # 주간 수집본의 원문도 사용
        for f in json.loads(w.read_text()).get("notable_filings", []):
            if f.get("text_ko"):
                texts.setdefault(f["rcept_no"], f["text_ko"])
    titles = {}  # 공시 제목 (회사 입장 검사용)
    cj = ROOT / "data" / "companies.json"
    if cj.exists():
        for c in json.loads(cj.read_text())["companies"]:
            for f in c["filings"]:
                titles[f["rcept_no"]] = f["report_nm"]
                if f.get("corrected"):
                    titles[f["corrected"]["rcept_no"]] = f["report_nm"]
    for src in [ROOT / "data" / "live.json"] + sorted((ROOT / "data" / "weekly").glob("*.json")):
        if src.exists():
            d = json.loads(src.read_text())
            for f in d.get("items", []) + d.get("notable_filings", []):
                titles.setdefault(f["rcept_no"], f["report_nm"])
    res = {}
    for rid, tr in trs.items():
        ko = texts.get(rid)
        if not ko:
            res[rid] = {"ok": None, "bad": ["no original text"], "style": []}
            continue
        bad = check(tr, ko, titles.get(rid, ""))
        res[rid] = {"ok": not bad, "bad": bad,
                    "style": unitless([tr.get("headline", ""), tr.get("summary", "")] + tr.get("full", []))[:5]}
    OUT.write_text(json.dumps(res, ensure_ascii=False))
    n_bad = [k for k, v in res.items() if v["ok"] is False]
    print(f"검산 {len(res)}건: 통과 {sum(1 for v in res.values() if v['ok'])}, 의심 {len(n_bad)}, 원문 없음 {sum(1 for v in res.values() if v['ok'] is None)}")
    for k in n_bad[:a.show]:
        print(k, res[k]["bad"][:6])
    if a.reject and n_bad:
        rp = ROOT / "data" / "translations_rejected.json"
        rej = json.loads(rp.read_text()) if rp.exists() else {}
        for k in n_bad:
            r = rej.setdefault(k, {"attempts": 0, "history": []})
            r["attempts"] += 1
            r["history"].append({"bad": res[k]["bad"], "headline": trs[k].get("headline")})
            trs.pop(k)
        TR.write_text(json.dumps(trs, ensure_ascii=False))
        rp.write_text(json.dumps(rej, ensure_ascii=False))
        print(f"검산 실패 {len(n_bad)}건을 빼고 다시 번역 대기로 돌림")


if __name__ == "__main__":
    main()
