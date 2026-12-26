#!/usr/bin/env python3
"""
아파트 실거래 집계 — KPI / 월별 추이 / 지역 랭킹

fetch_apt_trades.py 가 만든 정규화 레코드를 받아 대시보드가 바로 그릴 수 있는
형태로 집계한다. 외부 의존성 없이 표준 라이브러리만 쓴다.

집계 규칙
  - 해제(취소) 거래는 제외한다. 실제로 성사되지 않은 계약이라 가격 통계를 왜곡한다.
  - 단가는 전용면적이 있는 건으로만 계산한다(면적 결측 건은 거래량에는 포함, 단가에는 제외).
  - 대표 단가는 **중위 평당가**를 쓴다. 평균은 초고가 몇 건에 끌려가는데, 실거래가는
    지역별 거래량이 적은 달이 많아 그 영향이 특히 크다.
  - 최근 1~2개월은 신고 지연(계약 후 30일 내 신고)으로 거래량이 과소 집계된다.
    provisional 플래그로 표시해 대시보드에서 구분할 수 있게 한다.

사용법
  python apt_analytics.py live/trades.json live/analytics.json
"""
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import date
from statistics import median, quantiles

from lawd_codes import REGIONS, SIDO_ORDER, SPECIAL_AREAS, region_name

# 시도 세 개 + 그보다 좁은 특정 택지지구(검단신도시 등)까지, 개요 탭의 지역 필터가
# 실제로 고를 수 있는 전체 이름 집합. SIDO_ORDER 만 돌던 by_sido 루프 몇 곳은 이걸로
# 바꿔야 특정 택지지구도 같은 필터 자리에서 채워진다.
SCOPE_ORDER = SIDO_ORDER + [name for name, _ in SPECIAL_AREAS]

# 신고 지연으로 확정되지 않은 것으로 간주할 최근 개월 수
PROVISIONAL_MONTHS = 2

AREA_BUCKETS = [
    ("~60㎡", 0, 60),
    ("60~85㎡", 60, 85),
    ("85~135㎡", 85, 135),
    ("135㎡~", 135, float("inf")),
]


def reference_month(months):
    """비교의 기준이 되는 마지막 '확정월'.

    최신월은 신고 지연으로 거래량이 덜 잡힌 잠정치라, 확정된 전월/전년동월과 맞대면
    실제로 줄지 않았는데도 급감한 것처럼 보인다. 증감률은 전부 이 달을 기준으로 낸다.
    """
    if len(months) > PROVISIONAL_MONTHS:
        return months[-(PROVISIONAL_MONTHS + 1)]
    return months[-1]


def _pct_change(cur, prev):
    """전기 대비 증감률(%). 기준값이 0이거나 없으면 None."""
    if not prev or cur is None:
        return None
    return round((cur - prev) / prev * 100, 1)


def _prev_ym(ym):
    y, m = int(ym[:4]), int(ym[5:7])
    return f"{y - 1:04d}-12" if m == 1 else f"{y:04d}-{m - 1:02d}"


def _same_month_last_year(ym):
    return f"{int(ym[:4]) - 1:04d}-{ym[5:7]}"


def summarize(records):
    """거래 목록 -> 건수·중위/평균 평당가·사분위·중위 거래금액·평균 전용면적.

    사분위(p25/p75)를 함께 내는 이유: 중위값 하나로는 지역을 설명할 수 없다.
    실측으로 강남구는 25% 7,514 / 중위 10,909 / 75% 14,217 이라 사분위폭이 중위의
    61%다. "강남구 = 10,909만원/평"은 7,500짜리와 14,200짜리를 한 숫자로 뭉갠 값이다.
    밴드를 함께 보면 중위가 오른 것인지 고가 구간만 오른 것인지 갈린다.
    """
    if not records:
        return {"count": 0, "median_ppp": None, "avg_ppp": None,
                "p25_ppp": None, "p75_ppp": None, "iqr_ratio_pct": None,
                "median_amount": None, "avg_area": None}
    ppp = [r["price_per_pyeong"] for r in records if r.get("price_per_pyeong")]
    areas = [r["area_m2"] for r in records if r.get("area_m2")]
    amounts = [r["amount_manwon"] for r in records if r.get("amount_manwon") is not None]

    med = round(median(ppp)) if ppp else None
    p25 = p75 = iqr_ratio = None
    # 사분위는 표본이 최소 4건은 돼야 의미가 있다(statistics.quantiles 요구사항이기도 하다).
    if len(ppp) >= 4:
        q1, _, q3 = quantiles(ppp, n=4)
        p25, p75 = round(q1), round(q3)
        if med:
            iqr_ratio = round((p75 - p25) / med * 100, 1)
    return {
        "count": len(records),
        "median_ppp": med,
        "avg_ppp": round(sum(ppp) / len(ppp)) if ppp else None,
        "p25_ppp": p25,
        "p75_ppp": p75,
        "iqr_ratio_pct": iqr_ratio,
        "median_amount": round(median(amounts)) if amounts else None,
        "avg_area": round(sum(areas) / len(areas), 1) if areas else None,
    }


# 예전에 만들어둔 trades.json 에는 is_broker / area_type 이 없다. 없으면 원본 필드에서
# 유도한다. 이게 없으면 "직거래 100%" 같은 조용히 틀린 값이 그대로 집계된다.
def _is_broker(rec):
    v = rec.get("is_broker")
    return (rec.get("deal_gbn") != "직거래") if v is None else v


def _area_type(rec):
    v = rec.get("area_type")
    if v is None and rec.get("area_m2"):
        return int(rec["area_m2"])
    return v


def _group(records, key):
    out = defaultdict(list)
    for r in records:
        out[key(r)].append(r)
    return out


def monthly_series(records, months):
    """월별 시계열. 거래가 없는 달도 0으로 채워 차트 x축이 끊기지 않게 한다."""
    by_month = _group(records, lambda r: r["deal_ym"])
    provisional = set(months[-PROVISIONAL_MONTHS:]) if PROVISIONAL_MONTHS else set()
    series = []
    for ym in months:
        row = {"ym": ym, **summarize(by_month.get(ym, []))}
        row["provisional"] = ym in provisional
        series.append(row)
    return series


def region_ranking(records, months):
    """시군구별 랭킹. 증감률은 마지막 확정월(reference_month) 기준으로 낸다."""
    ref = reference_month(months)
    prev = _prev_ym(ref)
    total = len(records)

    rows = []
    for code, group in _group(records, lambda r: r["lawd_cd"]).items():
        overall = summarize(group)
        by_month = _group(group, lambda r: r["deal_ym"])
        cur_s = summarize(by_month.get(ref, []))
        prev_s = summarize(by_month.get(prev, []))
        sample = group[0]
        # 외지 중개 비중. 지도의 지표로 바로 쓰려고 랭킹 행에 같이 싣는다.
        # 판단 불가(중개사 소재지 없음·직거래)는 분모에서 뺀다.
        judged = [r for r in group if r.get("is_outside_agent") is not None]
        outside = (round(sum(1 for r in judged if r["is_outside_agent"]) / len(judged) * 100, 1)
                   if len(judged) >= 200 else None)
        rows.append({
            "lawd_cd": code,
            "region": sample["region"],
            "sido": sample["region"].split(" ")[0],
            "count": overall["count"],
            "share_pct": round(overall["count"] / total * 100, 2) if total else 0,
            "median_ppp": overall["median_ppp"],
            "p25_ppp": overall["p25_ppp"],
            "p75_ppp": overall["p75_ppp"],
            "iqr_ratio_pct": overall["iqr_ratio_pct"],
            "median_amount": overall["median_amount"],
            "avg_area": overall["avg_area"],
            "ref_count": cur_s["count"],
            "ref_ppp": cur_s["median_ppp"],
            "mom_count_pct": _pct_change(cur_s["count"], prev_s["count"]),
            "mom_ppp_pct": _pct_change(cur_s["median_ppp"], prev_s["median_ppp"]),
            "outside_pct": outside,
            "outside_judged": len(judged),
        })
    # 중위 평당가 내림차순. 단가가 없는 지역(거래 0건)은 뒤로 보낸다.
    rows.sort(key=lambda r: (r["median_ppp"] is not None, r["median_ppp"] or 0), reverse=True)
    for i, row in enumerate(rows, 1):
        row["rank"] = i
    return rows


def sido_rollup(records, months):
    anchor = week_anchor(records)
    rows = []
    for sido, group in _group(records, lambda r: r["region"].split(" ")[0]).items():
        rows.append({"sido": sido, **summarize(group),
                     "monthly": monthly_series(group, months),
                     "weekly": weekly_series(group, anchor=anchor)})
    # 거래량순이 아니라 행정구역 통념 순서(서울-인천-경기)로 둔다. 필터 버튼 순서가 된다.
    rows.sort(key=lambda r: SIDO_ORDER.index(r["sido"]) if r["sido"] in SIDO_ORDER else 99)
    return rows


def umd_ranking(records, top_n=100):
    """법정동 단위 랭킹. 표본이 너무 적으면 중위값이 튀므로 10건 미만은 제외한다."""
    rows = []
    for (code, umd), group in _group(records, lambda r: (r["lawd_cd"], r["umd"])).items():
        if len(group) < 10 or not umd:
            continue
        rows.append({"lawd_cd": code, "region": group[0]["region"], "umd": umd,
                     **summarize(group)})
    rows.sort(key=lambda r: r["median_ppp"] or 0, reverse=True)
    rows = rows[:top_n]
    for i, r in enumerate(rows):
        r["rank"] = i + 1
    return rows


def area_distribution(records):
    rows = []
    for label, lo, hi in AREA_BUCKETS:
        group = [r for r in records if r.get("area_m2") and lo <= r["area_m2"] < hi]
        rows.append({"bucket": label, **summarize(group)})
    return rows


def area_premium_trend(records, months, min_month_rows=20):
    """면적 구간별 월별 중위 평당가와, 가장 작은 구간(~60㎡) 대비 프리미엄 추이.

    area_distribution() 은 수집 기간 전체를 통째로 낸 스냅샷이라 대형·소형 평당가
    격차가 시간이 지나며 벌어지는지 좁혀지는지가 보이지 않는다. 같은 4개 구간을
    월별로 다시 갈라 기준 구간(가장 작은 면적대) 대비 프리미엄이 어떻게 움직이는지
    본다.
    """
    base_label = AREA_BUCKETS[0][0]
    by_month = defaultdict(lambda: defaultdict(list))
    for r in records:
        area = r.get("area_m2")
        if not area:
            continue
        for label, lo, hi in AREA_BUCKETS:
            if lo <= area < hi:
                by_month[r["deal_ym"]][label].append(r)
                break

    monthly = []
    for ym in months:
        month_groups = by_month.get(ym, {})
        base_group = month_groups.get(base_label, [])
        base_med = summarize(base_group)["median_ppp"] if len(base_group) >= min_month_rows else None
        buckets = {}
        for label, lo, hi in AREA_BUCKETS:
            group = month_groups.get(label, [])
            med = summarize(group)["median_ppp"] if len(group) >= min_month_rows else None
            premium = round((med - base_med) / base_med * 100, 1) if med is not None and base_med else None
            buckets[label] = {"median_ppp": med, "count": len(group), "premium_pct": premium}
        monthly.append({"ym": ym, "buckets": buckets})

    return {"bucket_labels": [b[0] for b in AREA_BUCKETS], "base_bucket": base_label,
            "monthly": monthly, "min_month_rows": min_month_rows}


def record_highs(records, months, recent_months=3, min_history=3, top_n=60):
    """단지 x 면적타입 단위로 신고가·신저가 갱신 거래를 찾는다.

    같은 단지라도 타입이 다르면 가격대가 완전히 달라 함께 비교하면 의미가 없다.
    전용면적을 내림해 묶은 area_type 을 키에 넣는 이유다(84.97/84.93 -> 84).
    직전 거래가 min_history 건 미만이면 "최고가"라는 말 자체가 성립하지 않으므로 뺀다.
    """
    watch = set(months[-recent_months:])
    groups = defaultdict(list)
    for r in records:
        atype = _area_type(r)
        if atype and r.get("amount_manwon") is not None and r.get("apt"):
            groups[(r["lawd_cd"], r["apt"], atype)].append(r)

    highs, lows = [], []
    for (code, apt, atype), rows in groups.items():
        rows.sort(key=lambda r: r["deal_date"])
        if len(rows) <= min_history:
            continue
        hi = lo = rows[0]["amount_manwon"]
        for r in rows[1:]:
            amt = r["amount_manwon"]
            prev_hi, prev_lo = hi, lo
            hi, lo = max(hi, amt), min(lo, amt)
            if r["deal_ym"] not in watch:
                continue
            entry = {
                "region": r["region"], "umd": r["umd"], "apt": apt,
                "area_type": atype, "deal_date": r["deal_date"],
                "amount_manwon": amt, "floor": r["floor"],
                "price_per_pyeong": r["price_per_pyeong"],
                "history_count": len(rows),
            }
            if amt > prev_hi:
                highs.append({**entry, "prev": prev_hi,
                              "gap_pct": round((amt - prev_hi) / prev_hi * 100, 1)})
            elif amt < prev_lo:
                lows.append({**entry, "prev": prev_lo,
                             "gap_pct": round((amt - prev_lo) / prev_lo * 100, 1)})

    highs.sort(key=lambda x: x["gap_pct"], reverse=True)
    lows.sort(key=lambda x: x["gap_pct"])
    return {"window": months[-recent_months:], "highs": highs[:top_n], "lows": lows[:top_n],
            "high_count": len(highs), "low_count": len(lows)}


def complex_histories(records, keys, max_points=40):
    """지정한 (시군구, 단지, 면적타입) 조합의 거래 이력.

    신고가 표는 "+43.3% 갱신" 같은 이벤트만 던져서, 그게 얼마나 이례적인지 판단할
    맥락이 없다. 해당 조합의 거래 궤적을 함께 실어 대시보드에서 펼쳐 볼 수 있게 한다.
    keys 를 받는 이유는 전체 28,488개 조합을 다 실으면 JSON 이 감당이 안 되기 때문이다.
    """
    wanted = set(keys)
    grouped = defaultdict(list)
    for r in records:
        atype = _area_type(r)
        if not atype or not r.get("apt"):
            continue
        key = (r["lawd_cd"], r["apt"], atype)
        if key in wanted:
            grouped[key].append(r)

    out = {}
    for key, rows in grouped.items():
        rows.sort(key=lambda r: r["deal_date"])
        # 오래된 것부터 잘라내 최근 궤적을 남긴다.
        rows = rows[-max_points:]
        out["|".join((key[0], key[1], str(key[2])))] = [
            {"d": r["deal_date"], "amt": r["amount_manwon"],
             "ppp": r["price_per_pyeong"], "fl": r["floor"]}
            for r in rows
        ]
    return out


def matched_index(records, months, min_pairs=30, min_month_share=0.3):
    """구성 효과를 뺀 가격 지수. 같은 단지 x 같은 전용타입끼리만 견준다.

    왜 필요한가 - 월별 중위 평당가는 그달에 "무엇이 거래됐는지"에 통째로 끌려간다.
    실측으로 원지수는 15개월간 100 -> 75.4 로 내려앉는데(진폭 60.8%), 같은 단지 x 같은
    타입끼리 짝지어 재면 100 -> 113.7 로 오른다(진폭 14.0%). 방향이 반대다. 강남이
    많이 거래된 달은 수도권 전체가 오른 것처럼, 외곽이 많이 거래된 달은 내린 것처럼
    보였을 뿐이다. 대시보드에서 제일 많이 보는 숫자가 그래서는 안 된다.

    방법은 연쇄(chained) 매칭이다. 인접한 두 달 모두 거래가 있는 조합만 모아 가격비의
    중위값을 구하고, 그것을 이어 붙인다. 매칭 조합이 min_pairs 미만인 달은 비를 1로
    두고(=지수 유지) 화면에 그 사실을 남긴다 - 표본이 없는 달에 값을 지어내면 안 된다.

    한계도 분명하다. 이 지수는 "거래된 단지들"의 가격 변화이지 재고 전체가 아니다.
    거래가 뜸한 단지는 애초에 들어오지 못한다.
    """
    groups = defaultdict(lambda: defaultdict(list))
    for r in records:
        atype = _area_type(r)
        if not atype or not r.get("apt") or not r.get("price_per_pyeong"):
            continue
        groups[(r["lawd_cd"], r["apt"], atype)][r["deal_ym"]].append(r["price_per_pyeong"])

    monthly_count = Counter(r["deal_ym"] for r in records)
    # 아직 며칠 안 지난 달을 고정 건수로 거르면 안 된다. 수집 마지막 달이 하루치
    # 249건인데 문턱이 200이면 그대로 통과해, 표본 150쌍으로 지수를 움직인다.
    # 그 수집분의 월 중위 건수에 견줘 판정한다.
    typical = median(list(monthly_count.values())) if monthly_count else 0
    floor = typical * min_month_share

    rows = [{"ym": months[0], "index": 100.0, "pairs": None, "thin": False}]
    cur = 100.0
    for i in range(1, len(months)):
        a, b = months[i - 1], months[i]
        ratios = []
        for byym in groups.values():
            if a in byym and b in byym:
                pa, pb = median(byym[a]), median(byym[b])
                if pa:
                    ratios.append(pb / pa)
        thin = len(ratios) < min_pairs or monthly_count.get(b, 0) < floor
        # 표본이 없는 달에 값을 지어내지 않는다. 지수를 그대로 두고 사실을 남긴다.
        if not thin:
            cur *= median(ratios)
        rows.append({"ym": b, "index": round(cur, 1), "pairs": len(ratios), "thin": thin})

    # 비교용 원지수(월별 중위 평당가)를 같은 기준으로 눕혀 나란히 싣는다.
    raw = []
    base = None
    for ym in months:
        vals = [r["price_per_pyeong"] for r in records
                if r["deal_ym"] == ym and r.get("price_per_pyeong")]
        m = median(vals) if vals else None
        if m and base is None:
            base = m
        raw.append(round(m / base * 100, 1) if (m and base) else None)
    for row, v in zip(rows, raw):
        row["raw_index"] = v

    vals = [r["index"] for r in rows]
    rawv = [v for v in raw if v is not None]
    return {
        "rows": rows,
        "min_pairs": min_pairs,
        "min_month_share": min_month_share,
        "min_month_rows": round(floor),
        "span_pct": round((max(vals) - min(vals)) / min(vals) * 100, 1) if vals else None,
        "raw_span_pct": (round((max(rawv) - min(rawv)) / min(rawv) * 100, 1)
                         if rawv else None),
    }


def cancel_analysis(raw_records, months, min_rows=30, recent_months=12):
    """해제(취소) 거래를 따로 들여다본다.

    지금까지 해제는 "빼는 것"으로만 다뤘다. 그런데 해제 자체가 신호일 수 있다.
    보는 각도는 둘이다.
      - 계약에서 해제까지 걸린 날. 며칠 만에 취소되는지.
      - 해제된 거래의 값이 같은 단지 x 타입의 정상 거래 중위와 얼마나 달랐는지.
        높은 값으로 신고했다 취소하면 그 사이 시세가 올라 보인다는 지적이 있는데,
        이 표는 그 주장을 확인도 반박도 하지 않는다. 다만 "해제된 건이 정상 거래보다
        높았는가"라는 사실 하나는 잰다. 단순 변심·자금 사정·계약 분쟁이 모두 섞여 있어
        원인을 가릴 수 없으므로, 이 값을 조작의 증거로 읽으면 안 된다.
    """
    live = [r for r in raw_records if not r.get("canceled")]
    dead = [r for r in raw_records if r.get("canceled")]

    base = defaultdict(list)
    for r in live:
        atype = _area_type(r)
        if atype and r.get("apt") and r.get("amount_manwon") is not None:
            base[(r["lawd_cd"], r["apt"], atype)].append(r["amount_manwon"])
    med_base = {k: median(v) for k, v in base.items() if len(v) >= 3}

    gaps, gaps_pct, compared = [], [], 0
    window = set(months[-recent_months:])
    for r in dead:
        if r.get("days_to_cancel") is not None and 0 <= r["days_to_cancel"] <= 900:
            gaps.append(r["days_to_cancel"])
        atype = _area_type(r)
        b = med_base.get((r["lawd_cd"], r.get("apt"), atype))
        if b and r.get("amount_manwon") is not None and r["deal_ym"] in window:
            gaps_pct.append((r["amount_manwon"] - b) / b * 100)
            compared += 1

    by_month = defaultdict(list)
    for r in dead:
        if r.get("days_to_cancel") is not None and 0 <= r["days_to_cancel"] <= 900:
            by_month[r["deal_ym"]].append(r["days_to_cancel"])
    series = [{"ym": m,
               "median_days": (round(median(by_month[m])) if len(by_month.get(m, [])) >= min_rows
                               else None),
               "count": len(by_month.get(m, []))}
              for m in months]

    return {
        "canceled": len(dead),
        "measured_days": len(gaps),
        "median_days": round(median(gaps)) if gaps else None,
        "p25_days": round(quantiles(gaps, n=4)[0]) if len(gaps) >= 4 else None,
        "p75_days": round(quantiles(gaps, n=4)[2]) if len(gaps) >= 4 else None,
        "within_30d_pct": (round(sum(1 for g in gaps if g <= 30) / len(gaps) * 100, 1)
                           if gaps else None),
        "vs_live_median_pct": round(median(gaps_pct), 1) if gaps_pct else None,
        "compared": compared,
        "window": months[-recent_months:],
        "monthly": series,
        "min_rows": min_rows,
    }


def umd_breakdown(records, min_deals=10, top_per_region=12):
    """시군구 안의 법정동별 시세. 지도에서 시군구를 눌렀을 때 한 단계 더 들어간다.

    시군구는 넓다. 같은 구 안에서도 법정동에 따라 배 넘게 갈리는데, 시군구 하나의
    중위값은 그것을 통째로 뭉갠다. 표본이 얇으면 중위가 튀므로 min_deals 미만은 뺀다.
    """
    out = defaultdict(list)
    for (code, umd), group in _group(records, lambda r: (r["lawd_cd"], r["umd"])).items():
        if not umd or len(group) < min_deals:
            continue
        s = summarize(group)
        out[code].append({"umd": umd, "count": s["count"], "median_ppp": s["median_ppp"],
                          "median_amount": s["median_amount"], "avg_area": s["avg_area"]})
    result = {}
    for code, rows in out.items():
        rows.sort(key=lambda r: r["median_ppp"] or 0, reverse=True)
        result[code] = rows[:top_per_region]
    return {"regions": result, "min_deals": min_deals, "top_per_region": top_per_region}


def complex_shards(records, months, rent_records=None, min_dong_deals=5, gap_window_days=45):
    """시군구별 단지 x 전용타입 월별 궤적 + 동별 시세 편차 + 갭투자 신호. 관심단지가
    필요할 때만 내려받는 조각들.

    전부 페이지에 심으면 안 되는 이유는 재봤다 - 조합이 31,910개고 15개월치를 다 실으면
    2.8MB 가 는다. index.html 이 이미 1.7MB 라 첫 화면이 그만큼 느려진다. 반면 관심단지는
    보통 서너 개고 한두 시군구에 몰려 있어서, 그 시군구 조각만 받아오면 20~30KB 로 끝난다.

    조각을 받지 못해도(오프라인, file:// 로 연 경우) 관심단지 목록 자체는 페이지에 이미
    실린 price_index 요약으로 돌아간다. 궤적 그래프와 동별 편차만 빠진다.

    동별 편차 - aptDong 필드(실측 채움률 76.2%)를 여기서 처음 쓴다. 같은 단지·같은
    전용타입 안에서 동마다 중위 평당가를 내면, 동당 5건 이상·동이 2개 이상인 7,919개
    단지에서 중위 5.4%(p75 9.3%) 편차가 실측된다. 조망·향·단지 내 위치 때문일 것으로
    보이지만 이 데이터만으로는 원인을 알 수 없어 "프리미엄"이 아니라 "편차"라 부른다.

    갭투자 신호 - gap_investment_ratio() 와 같은 규칙(매매 전후 gap_window_days 일
    안에 같은 층 전세 계약)을 이 단지 x 전용타입 하나로 좁혀 쓴다. 관심단지는
    몇 개 안 되니 여기서는 신호가 난 매매의 계약일을 그대로 보여줄 수 있다(전체
    갭투자 카드처럼 비율로 뭉뚱그리지 않는다).

    확인 필요 거래 - anomaly_flags() 와 같은 규칙(시세괴리·직거래·법인매도·등기지연)을
    이 단지 x 전용타입 하나의 거래만으로 다시 판정한다. anomaly_flags() 자신은
    top_n(기본 200)으로 전체 중 상위만 추려 두기 때문에, 신호가 약한 지역의 관심단지는
    전체 목록엔 아예 안 걸릴 수 있다 - 그래서 규칙을 따로 한 번 더 돌린다. 날짜만 주면
    화면에서 "왜 걸렸는지"를 다시 알 길이 없어, 전체 목록과 똑같이 겹친 신호도 같이 싣는다.

    행 형식은 [단지명, 전용타입, [[월인덱스, 중위거래가, 건수], ...],
    [[동, 중위평당가, 건수], ...], [갭투자 신호 난 계약일, ...],
    [[확인 필요 거래 계약일, [겹친 신호, ...]], ...]] 다. 키 이름을 3만 번 반복하지
    않으려고 배열로 눕혔다.
    """
    today = date.today()
    by_region = defaultdict(lambda: defaultdict(list))
    idx = {ym: i for i, ym in enumerate(months)}
    for r in records:
        atype = _area_type(r)
        if not atype or not r.get("apt") or r.get("amount_manwon") is None:
            continue
        if r["deal_ym"] not in idx:
            continue
        by_region[r["lawd_cd"]][(r["apt"], atype)].append(r)

    jeonse_by_key = defaultdict(list)
    for r in (rent_records or []):
        if (r.get("is_jeonse") and r.get("apt") and r.get("area_type")
                and r.get("floor") is not None):
            jeonse_by_key[(r["lawd_cd"], r["apt"], r["area_type"], r["floor"])].append(r["deal_date"])

    def gap_dates(code, apt, atype, rs):
        if not jeonse_by_key:
            return []
        hits = []
        for r in rs:
            floor = r.get("floor")
            if floor is None:
                continue
            jeonse = jeonse_by_key.get((code, apt, atype, floor))
            if not jeonse:
                continue
            sd = date.fromisoformat(r["deal_date"])
            if any(abs((date.fromisoformat(jd) - sd).days) <= gap_window_days for jd in jeonse):
                hits.append(r["deal_date"])
        return sorted(set(hits))[-5:]   # 최근 5건만 - 조각 크기를 늘리지 않는다

    # anomaly_flags() 와 똑같은 규칙(같은 기본값)을 단지 하나로 좁혀서 다시 돌린다.
    def anomaly_dates(rs, recent_months=6, scan_months=12, discount_pct=30,
                      stale_days=180, min_peers=5):
        peer_window = set(months[-recent_months:])
        scan_window = set(months[-scan_months:])
        peer_vals = [r["amount_manwon"] for r in rs if r["deal_ym"] in peer_window]
        base = median(peer_vals) if len(peer_vals) >= min_peers else None
        hits = []
        for r in rs:
            if r["deal_ym"] not in scan_window:
                continue
            flags = []
            if base and r["deal_ym"] in peer_window:
                if (r["amount_manwon"] - base) / base * 100 <= -discount_pct:
                    flags.append("시세괴리")
            if not _is_broker(r):
                flags.append("직거래")
            if r.get("seller") == "법인":
                flags.append("법인매도")
            if not r.get("rgst_date"):
                try:
                    age = (today - date.fromisoformat(r["deal_date"])).days
                except (ValueError, TypeError):
                    age = 0
                if age >= stale_days:
                    flags.append("등기지연")
            if len(flags) >= 2 and ("시세괴리" in flags or "등기지연" in flags):
                hits.append([r["deal_date"], flags])
        hits.sort(key=lambda h: h[0])
        return hits[-5:]

    shards = {}
    for code, groups in by_region.items():
        rows = []
        for (apt, atype), rs in groups.items():
            by_month = defaultdict(list)
            for r in rs:
                by_month[idx[r["deal_ym"]]].append(r["amount_manwon"])
            points = [[mi, round(median(v)), len(v)] for mi, v in sorted(by_month.items())]

            by_dong = defaultdict(list)
            for r in rs:
                if r.get("dong") and r.get("price_per_pyeong"):
                    by_dong[r["dong"]].append(r["price_per_pyeong"])
            qualified = {d: v for d, v in by_dong.items() if len(v) >= min_dong_deals}
            dongs = ([[d, round(median(v)), len(v)] for d, v in
                      sorted(qualified.items(), key=lambda kv: -median(kv[1]))]
                     if len(qualified) >= 2 else [])
            rows.append([apt, atype, points, dongs, gap_dates(code, apt, atype, rs), anomaly_dates(rs)])
        rows.sort(key=lambda x: (x[0], x[1]))
        shards[code] = {
            "lawd_cd": code,
            "region": region_name(code),
            "months": months,
            "columns": ["apt", "area_type", "points", "dongs", "gap_dates", "anomaly_dates"],
            "point_columns": ["month_index", "median_amount", "count"],
            "dong_columns": ["dong", "median_ppp", "count"],
            "min_dong_deals": min_dong_deals,
            "gap_window_days": gap_window_days,
            "rows": rows,
        }
    return shards


def floor_premium(records, min_group=6, min_regions=1):
    """층 프리미엄. 반드시 단지 x 면적타입 **안에서** 비교한다.

    전체 평균으로 저층/고층을 비교하면 +12.6% 가 나오는데, 고층 단지가 대체로 신축이라
    건축연차 효과가 섞인 값이다. 같은 단지 같은 타입 안에서 각 거래가 그 조합의 중위값
    대비 몇 % 인지를 구하고, 그 편차를 층 구간별로 모아야 순수 층 효과가 남는다.
    """
    groups = defaultdict(list)
    for r in records:
        atype = _area_type(r)
        if atype and r.get("apt") and r.get("floor") is not None and r.get("price_per_pyeong"):
            groups[(r["lawd_cd"], r["apt"], atype)].append(r)

    buckets = [("1~3층", 1, 3), ("4~9층", 4, 9), ("10~14층", 10, 14),
               ("15~19층", 15, 19), ("20층~", 20, 10**6)]
    devs = {label: [] for label, _, _ in buckets}
    used_groups = 0
    for rows in groups.values():
        if len(rows) < min_group:
            continue
        base = median([r["price_per_pyeong"] for r in rows])
        if not base:
            continue
        used_groups += 1
        for r in rows:
            fl = r["floor"]
            for label, lo, hi in buckets:
                if lo <= fl <= hi:
                    devs[label].append((r["price_per_pyeong"] / base - 1) * 100)
                    break

    rows_out = []
    for label, _, _ in buckets:
        v = devs[label]
        rows_out.append({
            "bucket": label,
            "count": len(v),
            # 같은 단지·타입의 중위값 대비 편차(%). 0이면 그 단지 평균과 같다는 뜻.
            "premium_pct": round(median(v), 1) if v else None,
        })
    return {"buckets": rows_out, "groups_used": used_groups, "min_group": min_group}


def price_index(records, months, min_deals=3, recent_months=9):
    """단지 × 면적타입별 시세 인덱스. "예산 8억으로 어디를 살 수 있나"의 재료다.

    지금 대시보드는 지역 -> 가격 방향이다("강남구는 평당 1억"). 실사용자의 질문은
    반대라서, 가격 -> 지역으로 뒤집으려면 단지 단위 시세표가 필요하다.

    설계에서 정한 것:
      - 거래 min_deals 건 미만은 버린다. 1~2건짜리 시세는 그 거래에 통째로 좌우된다.
      - 최근 recent_months 개월 거래만 쓴다. 15개월 전 가격을 "지금 살 수 있는 값"으로
        내놓으면 안 된다.
      - 대표값은 중위다. 같은 단지·타입 안에서도 층·향 때문에 편차가 있다.
    """
    window = set(months[-recent_months:])
    # 직전 창. "지금 얼마"만으로는 관심단지를 지켜볼 수가 없어서 "그때 대비 얼마"를 같이 낸다.
    # 단지별 15개월 궤적을 통째로 실으면 1.8~2.8MB 라 페이지가 두 배가 되는데, 창 두 개를
    # 비교하는 것으로 줄이면 약 180KB 로 끝난다. 실측으로 15,304개 중 67%가 양쪽 창에
    # 모두 3건 이상이라 변화율이 나온다.
    prior = set(months[:-recent_months])
    groups = defaultdict(list)
    prev_groups = defaultdict(list)
    umd_of = {}
    for r in records:
        atype = _area_type(r)
        if not atype or not r.get("apt") or r.get("amount_manwon") is None:
            continue
        key = (r["lawd_cd"], r["region"], r["apt"], atype)
        if r["deal_ym"] in window:
            groups[key].append(r)
            umd_of.setdefault(key, r.get("umd") or "")
        elif r["deal_ym"] in prior:
            prev_groups[key].append(r)

    # 13,000행에 딕셔너리 키 이름을 매번 싣으면 JSON 이 3MB 를 넘는다(키 이름만
    # 행당 110바이트). 배열로 눕히고 지역명은 코드->이름 표로 한 번만 싣는다.
    # 순서는 아래 COLUMNS 와 정확히 일치해야 한다.
    region_names = {}
    # 법정동 이름도 행마다 문자열로 실으면 15,000행 x 10바이트가 그대로 붙는다.
    # 이름은 1,000개 남짓이라 표로 한 번만 싣고 행에는 번호를 둔다.
    umd_names, umd_idx = [], {}
    rows = []
    for (code, region, apt, atype), rs in groups.items():
        if len(rs) < min_deals:
            continue
        region_names[code] = region
        amts = sorted(r["amount_manwon"] for r in rs)
        ppps = [r["price_per_pyeong"] for r in rs if r.get("price_per_pyeong")]
        umd = umd_of.get((code, region, apt, atype), "")
        if umd not in umd_idx:
            umd_idx[umd] = len(umd_names)
            umd_names.append(umd)
        prev = prev_groups.get((code, region, apt, atype), [])
        # 직전 창도 min_deals 를 넘어야 비교값을 낸다. 한두 건짜리와 견주면
        # "6개월 새 30% 올랐다" 같은 값이 그 한 건 때문에 나온다.
        prev_med = (round(median([r["amount_manwon"] for r in prev]))
                    if len(prev) >= min_deals else None)
        rows.append([
            code, apt, atype,
            round(median(amts)), amts[0], amts[-1],
            len(rs),
            round(median(ppps)) if ppps else None,
            rs[-1].get("build_year"),
            umd_idx[umd],
            prev_med,
            len(prev),
        ])
    rows.sort(key=lambda r: r[3])
    return {
        "columns": ["lawd_cd", "apt", "area_type", "median_amount",
                    "min_amount", "max_amount", "count", "median_ppp", "build_year",
                    "umd", "prev_median", "prev_count"],
        "rows": rows,
        "umd_names": umd_names,
        "prior_window": [months[0], months[-recent_months - 1]] if prior else [],
        "region_names": region_names,
        "window": months[-recent_months:],
        "min_deals": min_deals,
    }


def deal_type_stats(records):
    """중개거래와 직거래를 갈라서 비교한다.

    직거래는 실측에서 중개거래보다 중위 평당가가 28.5% 낮았다. 가족 간 증여성
    거래가 섞여 있다는 신호라, 섞어서 집계하면 시세가 아래로 끌린다.
    """
    broker = [r for r in records if _is_broker(r)]
    direct = [r for r in records if not _is_broker(r)]
    b, d = summarize(broker), summarize(direct)
    gap = None
    if b["median_ppp"] and d["median_ppp"]:
        gap = round((d["median_ppp"] / b["median_ppp"] - 1) * 100, 1)
    return {
        "broker": b, "direct": d,
        "direct_share_pct": round(len(direct) / len(records) * 100, 2) if records else 0,
        "direct_vs_broker_pct": gap,
    }


def settlement_series(records, months, min_rows=30, days_min_rate=80.0):
    """월별 등기완료율과 계약->등기 소요일. "이 달 수치를 얼마나 믿을 수 있나"의 측정값.

    지금까지 "최근 2개월은 잠정"이라고 규칙으로 선언만 했다. 등기일자를 쓰면 그것을
    관측값으로 바꿀 수 있다. 실측: 계약에서 등기까지 중위 69일이고, 월별 등기완료율은
    2025-12 99.3% -> 2026-07 11.0% 로 최근일수록 급락한다.

    주의 - 이 값은 시장 지표가 아니라 관측 성숙도 지표다. 최근 달의 완료율이 낮은 것은
    등기가 안 될 거래여서가 아니라 아직 등기할 시간이 안 지났기 때문이다. 해제율과
    같은 종류의 관측 편향이라, 시계열로 "등기가 잘 안 된다"고 읽으면 안 된다.
    """
    by = _group(records, lambda r: r["deal_ym"])
    rows = []
    for ym in months:
        group = by.get(ym, [])
        done = [r for r in group if r.get("rgst_date")]
        gaps = [r["days_to_rgst"] for r in done if r.get("days_to_rgst") is not None]
        # 표본이 얇은 달의 비율은 통째로 튄다. 아예 내지 않는다.
        rate = (round(len(done) / len(group) * 100, 1)
                if len(group) >= min_rows else None)
        # 등기가 아직 절반도 안 끝난 달의 "중위 소요일"은 빠른 건만 보고 계산한 값이라
        # 늘 짧게 나온다(실측: 완료율 3.6%인 달이 "중위 2일"). 생존 편향이라 내지 않는다.
        # 이걸 그대로 보이면 "등기는 이틀이면 된다"로 읽힌다.
        biased = rate is None or rate < days_min_rate
        rows.append({
            "ym": ym,
            "total": len(group),
            "registered": len(done),
            "rate_pct": rate,
            "median_days": (None if biased or len(gaps) < min_rows
                            else round(median(gaps))),
            "days_biased": biased,
        })
    allgaps = [r["days_to_rgst"] for r in records
               if r.get("days_to_rgst") is not None and 0 <= r["days_to_rgst"] < 400]
    return {
        "months": rows,
        "min_rows": min_rows,
        "days_min_rate": days_min_rate,
        "overall_median_days": round(median(allgaps)) if allgaps else None,
        "p25_days": round(quantiles(allgaps, n=4)[0]) if len(allgaps) >= 4 else None,
        "p75_days": round(quantiles(allgaps, n=4)[2]) if len(allgaps) >= 4 else None,
        "measured": len(allgaps),
    }


def outside_agent_stats(records, months, min_rows=200):
    """중개사 소재지가 매물 소재지와 다른 거래의 비중 - 원정 매수의 대리 지표.

    "이 동네를 사는 사람이 이 동네 사람인가"에 직접 답하는 필드는 실거래가 API 에 없다.
    중개사 소재지는 그 질문에 가장 가까운 관측값이다. 매수자가 자기 생활권 중개사를
    데려오는 경우가 많기 때문이다.

    한계는 분명하다 - 매수자가 아니라 중개사의 소재지이고, 매도측이 부른 중개사일 수도
    있다. 그래서 "외지인 매수 비율"이라 부르지 않고 "외지 중개 비중"이라고만 한다.
    직거래는 중개사가 없으니 애초에 분모에서 빠진다.

    실측: 수도권 평균 6.6%, 서울 중구 26.0% 부터 고양 덕양구 1.5% 까지 17배 차이.
    """
    def share(group):
        judged = [r for r in group if r.get("is_outside_agent") is not None]
        if len(judged) < min_rows:
            return None, len(judged)
        out = sum(1 for r in judged if r["is_outside_agent"])
        return round(out / len(judged) * 100, 1), len(judged)

    overall, n = share(records)
    regions = []
    for code, group in _group(records, lambda r: r["lawd_cd"]).items():
        pct, judged = share(group)
        if pct is None:
            continue
        regions.append({"lawd_cd": code, "region": group[0]["region"],
                        "outside_pct": pct, "judged": judged})
    regions.sort(key=lambda r: r["outside_pct"], reverse=True)

    by_month = _group(records, lambda r: r["deal_ym"])
    series = []
    for ym in months:
        pct, judged = share(by_month.get(ym, []))
        series.append({"ym": ym, "outside_pct": pct, "judged": judged})
    return {"overall_pct": overall, "judged": n, "min_rows": min_rows,
            "regions": regions, "monthly": series}


def party_stats(records, months, min_rows=200):
    """매도자·매수자 구성(개인/법인/공공기관). 법인 순매도 흐름을 본다.

    실측: 법인 매도 2.25% 대 법인 매수 0.67% 로 법인이 순매도 쪽이다. 월별로는
    2025-06 1.24% -> 2025-12 2.31% -> 2026-06 1.04% 로 움직였다.
    """
    def split(group, key):
        c = Counter(r.get(key) or "미상" for r in group)
        total = sum(c.values()) or 1
        return {k: {"count": v, "pct": round(v / total * 100, 2)}
                for k, v in c.most_common()}

    def corp_pct(group, key):
        if len(group) < min_rows:
            return None
        return round(sum(1 for r in group if r.get(key) == "법인") / len(group) * 100, 2)

    by_month = _group(records, lambda r: r["deal_ym"])
    series = [{"ym": ym,
               "seller_corp_pct": corp_pct(by_month.get(ym, []), "seller"),
               "buyer_corp_pct": corp_pct(by_month.get(ym, []), "buyer"),
               "count": len(by_month.get(ym, []))}
              for ym in months]

    regions = []
    for code, group in _group(records, lambda r: r["lawd_cd"]).items():
        s, b = corp_pct(group, "seller"), corp_pct(group, "buyer")
        if s is None:
            continue
        regions.append({"lawd_cd": code, "region": group[0]["region"], "count": len(group),
                        "seller_corp_pct": s, "buyer_corp_pct": b,
                        "net_corp_sell_pct": round(s - (b or 0), 2)})
    regions.sort(key=lambda r: r["net_corp_sell_pct"], reverse=True)
    return {"seller": split(records, "seller"), "buyer": split(records, "buyer"),
            "monthly": series, "regions": regions, "min_rows": min_rows}


AGE_BUCKETS = [(0, 5), (5, 10), (10, 15), (15, 20), (20, 25), (25, 30), (30, 40), (40, 999)]
REBUILD_AGE = 30          # 재건축 연한. 이 나이부터 "기대"가 값에 실린다고 본다


def rebuild_premium(records, months, this_year=None, min_deals=3, min_complexes=8,
                    min_base=3, top_n=60):
    """재건축 기대 분해 - 낡았는데 비싼 단지를 같은 동네 안에서 골라낸다.

    아파트값은 보통 나이가 들수록 내려간다. 실측으로 수도권 중위 평당가는 0~5년
    2,762만원에서 25~30년 2,232만원까지 계속 떨어진다. 그런데 40년 이상에서 4,109만원
    으로 되튄다. 이 반등이 건물값일 리는 없으니 재건축 기대가 값에 실린 것으로 본다.

    측정 방법:
      같은 법정동 안에서 30년 미만 단지들의 중위 평당가를 기준선으로 잡고, 30년 이상
      단지가 그 기준선보다 얼마나 비싼지를 잰다. 동 단위로 비교하는 것이 핵심이다.
      시군구로 묶으면 강남구 도곡동과 개포동이 한 기준선에 들어가, 재건축 기대가 아니라
      동네 차이를 재게 된다.

    한계 - 대지지분 데이터가 실거래가 API 에 없다. 재건축 기대의 크기는 결국 대지지분이
    좌우하는데 그걸 못 보고 값의 잔차로만 추정한다. 그래서 이 값은 "재건축 가치"가 아니라
    "같은 동네 새 아파트 대비 웃돈"이다. 학군·역세권처럼 나이와 무관한 이유로 비싼 노후
    단지도 같이 올라온다.
    """
    year = this_year or date.today().year
    window = set(months)
    groups = defaultdict(list)
    for r in records:
        atype = _area_type(r)
        if (not atype or not r.get("apt") or not r.get("build_year")
                or not r.get("price_per_pyeong") or r["deal_ym"] not in window):
            continue
        groups[(r["lawd_cd"], r.get("umd") or "", r["apt"], atype)].append(r)

    units = []
    for (code, umd, apt, atype), rs in groups.items():
        if len(rs) < min_deals:
            continue
        units.append({
            "lawd_cd": code, "region": rs[0]["region"], "umd": umd, "apt": apt,
            "area_type": atype, "age": year - rs[-1]["build_year"],
            "build_year": rs[-1]["build_year"], "count": len(rs),
            "median_ppp": round(median([r["price_per_pyeong"] for r in rs])),
            "median_amount": round(median([r["amount_manwon"] for r in rs])),
        })

    # 수도권 전체 연식대 곡선. U자 반등을 화면에서 그대로 보여주려고 같이 낸다.
    curve = []
    for lo, hi in AGE_BUCKETS:
        vals = [u["median_ppp"] for u in units if lo <= u["age"] < hi]
        curve.append({"bucket": f"{lo}~{hi}년" if hi < 999 else f"{lo}년~",
                      "lo": lo, "count": len(vals),
                      "median_ppp": round(median(vals)) if vals else None})

    by_umd = defaultdict(list)
    for u in units:
        by_umd[(u["lawd_cd"], u["umd"])].append(u)

    rows, no_base = [], 0
    for key, items in by_umd.items():
        if len(items) < min_complexes:
            continue
        young = [u["median_ppp"] for u in items if u["age"] < REBUILD_AGE]
        # 동 전체가 노후 단지면 기준선이 없다. 지어내지 않고 건너뛴다.
        if len(young) < min_base:
            no_base += 1
            continue
        base = median(young)
        if not base:
            continue
        for u in items:
            if u["age"] < REBUILD_AGE:
                continue
            rows.append({**u, "base_ppp": round(base),
                         "premium_pct": round((u["median_ppp"] - base) / base * 100, 1)})
    rows.sort(key=lambda r: r["premium_pct"], reverse=True)
    prems = [r["premium_pct"] for r in rows]
    return {
        "curve": curve,
        "rows": rows[:top_n],
        "total": len(rows),
        "median_pct": round(median(prems), 1) if prems else None,
        "p25_pct": round(quantiles(prems, n=4)[0], 1) if len(prems) >= 4 else None,
        "p75_pct": round(quantiles(prems, n=4)[2], 1) if len(prems) >= 4 else None,
        "over30_count": sum(1 for p in prems if p > 30),
        "rebuild_age": REBUILD_AGE, "min_complexes": min_complexes,
        "min_deals": min_deals, "skipped_no_base": no_base, "this_year": year,
    }


def week_anchor(records):
    """전체 거래에서 가장 최근 계약이 속한 주(월요일).

    시도별 주간 시계열의 x축을 맞추려면 기준 주가 하나여야 한다. 각자 자기 최신 주를
    끝으로 잡으면 서울과 인천의 같은 자리가 다른 주가 되어 필터를 바꿀 때마다 축이 밀린다.
    """
    from datetime import date as _date, timedelta
    last = None
    for r in records:
        try:
            d = _date(*map(int, r["deal_date"].split("-")))
        except (ValueError, TypeError):
            continue
        if last is None or d > last:
            last = d
    return None if last is None else last - timedelta(days=last.weekday())


def weekly_series(records, weeks=26, min_rows=1, anchor=None):
    """계약일 기준 주간 시계열.

    월별 차트는 최신 달이 아직 열흘밖에 안 지났어도 반토막으로 보인다. 주 단위로 끊으면
    그 착시가 없다. 다만 신고 지연(계약 후 30일)은 그대로라 마지막 4~5주는 여전히
    차오르는 중이고, 그 구간은 provisional 로 표시해 화면에서 구분한다.
    """
    from datetime import date as _date, timedelta

    def monday(d):
        return d - timedelta(days=d.weekday())

    by = defaultdict(list)
    for r in records:
        try:
            d = _date(*map(int, r["deal_date"].split("-")))
        except (ValueError, TypeError):
            continue
        by[monday(d)].append(r)
    last = anchor or (max(by) if by else None)
    if last is None:
        return {"weeks": [], "provisional_weeks": 0}

    keys = [last - timedelta(weeks=i) for i in range(weeks - 1, -1, -1)]
    # 신고 지연이 30일이므로 마지막 5주는 아직 차오르는 중이다.
    prov = set(keys[-5:])
    rows = []
    for k in keys:
        group = by.get(k, [])
        ppp = [r["price_per_pyeong"] for r in group if r.get("price_per_pyeong")]
        rows.append({"week": k.isoformat(), "count": len(group),
                     "median_ppp": round(median(ppp)) if len(ppp) >= min_rows else None,
                     "provisional": k in prov})
    return {"weeks": rows, "provisional_weeks": 5,
            "note": "계약일 기준 주(월요일 시작). 마지막 5주는 신고 지연으로 아직 차오르는 중이다."}


def anomaly_flags(records, months, recent_months=6, scan_months=12, discount_pct=30,
                  stale_days=180, min_peers=5, top_n=200):
    """눈여겨볼 거래를 규칙으로 뽑는다. "이상"이 아니라 "확인이 필요한" 것들이다.

    네 가지 신호를 각각 독립적으로 붙인다. 하나만으로는 아무 뜻도 아니고, 겹칠수록
    설명이 필요해지는 것들이다.
      - 시세 괴리: 같은 단지 x 같은 전용타입의 중위가 대비 discount_pct% 이상 싸다.
        단지 안에서 비교하므로 지역·평형 차이는 이미 통제돼 있다.
      - 직거래: 중개사 없이 이뤄진 거래. 실측으로 중개거래보다 중위 평당가가 28.5% 낮은데,
        가족 간 증여성 거래가 섞이기 때문으로 알려져 있다.
      - 법인 매도: 매도자가 법인.
      - 등기 지연: 계약 후 stale_days 가 지나도록 등기가 없다.

    쓰지 말아야 할 방식을 분명히 해둔다 - 이 목록은 위법의 증거가 아니다. 신축 저층,
    특약이 붙은 매매, 단순 신고 오류 모두 같은 신호를 낸다. 판단 재료이지 판단이 아니다.

    창이 두 개인 이유:
      - 훑는 범위는 scan_months(12개월). 등기 지연은 계약 후 stale_days(180일)가
        지나야 판정되는데, 6개월만 훑으면 그 조건에 닿는 거래가 아예 없어 신호가
        구조적으로 죽는다(실제로 처음엔 한 건도 안 걸렸다).
      - 시세 기준은 recent_months(6개월) 안에서만 잡는다. 기준을 12개월로 넓히면
        그 사이 오르내린 만큼이 통째로 "싸게 팔렸다"로 잡힌다. 그래서 6개월 밖의
        거래는 시세 괴리를 아예 판정하지 않고, 시점과 무관한 신호(직거래·법인매도·
        등기지연)로만 걸린다.
    """
    from datetime import date as _date

    peer_window = set(months[-recent_months:])
    scan_window = set(months[-scan_months:])
    # 시세 기준은 최근 거래분으로만 잡는다. 오래된 값을 기준 삼으면 시장이 움직인 만큼
    # 과거 거래가 통째로 "싸게 팔린 것"으로 잡힌다.
    peers = defaultdict(list)
    for r in records:
        atype = _area_type(r)
        if (atype and r.get("apt") and r.get("amount_manwon") is not None
                and r["deal_ym"] in peer_window):
            peers[(r["lawd_cd"], r["apt"], atype)].append(r["amount_manwon"])
    med = {k: median(v) for k, v in peers.items() if len(v) >= min_peers}

    today = date.today()
    rows = []
    for r in records:
        if r["deal_ym"] not in scan_window:
            continue
        atype = _area_type(r)
        key = (r["lawd_cd"], r.get("apt"), atype)
        # 6개월 밖의 거래에는 기준이 없다(위 주석 참고). gap 이 None 으로 남는다.
        base = med.get(key) if r["deal_ym"] in peer_window else None
        flags, gap = [], None
        if base and r.get("amount_manwon") is not None:
            gap = round((r["amount_manwon"] - base) / base * 100, 1)
            if gap <= -discount_pct:
                flags.append("시세괴리")
        if not _is_broker(r):
            flags.append("직거래")
        if r.get("seller") == "법인":
            flags.append("법인매도")
        if not r.get("rgst_date"):
            try:
                age = (today - _date(*map(int, r["deal_date"].split("-")))).days
            except (ValueError, TypeError):
                age = 0
            if age >= stale_days:
                flags.append("등기지연")
        # 올릴 조건: 드문 신호(시세괴리·등기지연)가 하나 이상 있고, 신호가 둘 이상 겹칠 것.
        #
        # 처음엔 "둘 이상"만 걸었는데 목록의 82%가 직거래+법인매도로 채워졌다(2,350건).
        # 법인이 중개사 없이 파는 것은 흔한 일이라 그 조합만으로는 확인할 거리가 못 된다.
        # 반면 시세 괴리와 등기 지연은 각각 369건·150건뿐이고 둘 다 "왜?"가 붙는 신호다.
        # 그래서 이 둘을 닻으로 삼고, 직거래·법인매도는 정황을 더하는 역할만 하게 했다.
        if len(flags) >= 2 and ("시세괴리" in flags or "등기지연" in flags):
            rows.append({
                "deal_date": r["deal_date"], "region": r["region"], "umd": r.get("umd"),
                "lawd_cd": r["lawd_cd"], "apt": r.get("apt"), "area_type": atype,
                "floor": r.get("floor"), "amount_manwon": r.get("amount_manwon"),
                "peer_median": round(base) if base else None,
                "gap_pct": gap, "flags": flags, "seller": r.get("seller"),
                "buyer": r.get("buyer"), "registered": bool(r.get("rgst_date")),
            })
    # 겹친 신호가 많은 순, 같으면 괴리가 큰 순
    rows.sort(key=lambda x: (len(x["flags"]), -(x["gap_pct"] or 0)), reverse=True)
    shown = rows[:top_n]
    counts = Counter(f for x in rows for f in x["flags"])
    # 화면의 탭은 실제로 보여줄 수 있는 건수를 달아야 한다. 전체 집계 수를 달면
    # "등기지연 150"을 눌렀는데 10건만 나오는 일이 생긴다.
    shown_counts = Counter(f for x in shown for f in x["flags"])
    combos = Counter("+".join(x["flags"]) for x in rows)
    return {"rows": shown, "total": len(rows),
            "shown_flag_counts": dict(shown_counts),
            "window": months[-scan_months:], "peer_window": months[-recent_months:],
            "flag_counts": dict(counts), "combo_counts": dict(combos.most_common()),
            "discount_pct": discount_pct, "stale_days": stale_days,
            "min_peers": min_peers}


def anomaly_counts_by_region(records, months, **kwargs):
    """시군구별 "확인 필요 거래" 건수. anomaly_flags() 는 시도(by_sido) 단위로만
    쪼개져 있어 시군구 2곳 비교 카드 같은 화면에서 못 쓴다 - 시군구별로 다시 돌리되,
    1건당 ~10개 필드인 raw rows 를 83개 시군구마다 그대로 들고 있으면(top_n=200)
    페이지가 커지니 total·flag_counts 만 남긴다.
    """
    by_region = defaultdict(list)
    for r in records:
        by_region[r["lawd_cd"]].append(r)
    out = {}
    for code, rs in by_region.items():
        full = anomaly_flags(rs, months, **kwargs)
        out[code] = {"total": full["total"], "flag_counts": full["flag_counts"]}
    return out


def region_monthly(records, months, min_samples=5):
    """시군구 × 월 요약. 입체 지도의 시간 재생(월을 넘기며 높이가 변하는 화면)에 쓴다.

    행마다 키 이름을 싣지 않고 월 순서에 맞춘 배열로 눕힌다. 83개 시군구 × 15개월에
    {"ym":..,"count":..,"median_ppp":..} 를 다 실으면 60KB 가 넘는데, 배열이면 6KB다.
    표본이 min_samples 미만인 달은 중위 평당가를 비운다. 2~3건짜리 중위값으로 지도
    기둥이 솟으면 근거 없는 변동을 시장 변화처럼 보여주게 된다.
    """
    idx = {ym: i for i, ym in enumerate(months)}
    out = {}
    for code, group in _group(records, lambda r: r["lawd_cd"]).items():
        counts = [0] * len(months)
        ppps = [None] * len(months)
        for ym, rs in _group(group, lambda r: r["deal_ym"]).items():
            i = idx.get(ym)
            if i is None:
                continue
            counts[i] = len(rs)
            vals = [r["price_per_pyeong"] for r in rs if r.get("price_per_pyeong")]
            if len(vals) >= min_samples:
                ppps[i] = round(median(vals))
        out[code] = {"count": counts, "ppp": ppps}
    return {"months": months, "min_samples": min_samples, "regions": out}


def missing_regions(records, expected):
    """수집 대상인데 거래가 한 건도 없는 시군구.

    행정구역 개편으로 코드가 폐지되면 API 는 오류 없이 totalCount=0 을 돌려준다.
    실패로 잡히지 않아 지역이 통째로 조용히 빠지므로, 여기서 따로 드러낸다.
    """
    seen = {r["lawd_cd"] for r in records}
    return [{"lawd_cd": c, "region": f"{sido} {sgg}"}
            for c, sido, sgg in expected if c not in seen]


def cancel_rate_series(raw_records, months):
    """월별 해제율. 시계열로 비교하면 안 되는 지표라 경고와 함께 쓴다.

    오래된 거래일수록 해제가 반영될 시간이 길었기 때문에 과거로 갈수록 높게 나온다
    (실측: 2025-06 9.5% -> 2026-08 0.6%). 시장 변화가 아니라 관측 편향이다.
    뒤집으면 최근 달에는 앞으로 해제로 빠질 거래가 더 남아 있다는 뜻이다.
    """
    total, canceled = defaultdict(int), defaultdict(int)
    for r in raw_records:
        total[r["deal_ym"]] += 1
        if r.get("canceled"):
            canceled[r["deal_ym"]] += 1
    return [{"ym": m, "total": total.get(m, 0), "canceled": canceled.get(m, 0),
             "rate_pct": round(canceled.get(m, 0) / total[m] * 100, 1) if total.get(m) else None}
            for m in months]


def build_kpi(records, months):
    ref = reference_month(months)
    prev = _prev_ym(ref)
    last_year = _same_month_last_year(ref)
    by_month = _group(records, lambda r: r["deal_ym"])

    cur = summarize(by_month.get(ref, []))
    prv = summarize(by_month.get(prev, []))
    yoy = summarize(by_month.get(last_year, []))
    overall = summarize(records)

    return {
        "period_from": months[0],
        "period_to": months[-1],
        "total_deals": overall["count"],
        "median_ppp": overall["median_ppp"],
        "avg_ppp": overall["avg_ppp"],
        "median_amount": overall["median_amount"],
        "avg_area": overall["avg_area"],
        "latest_month": months[-1],           # 화면에 잠정치로 함께 보여주는 달
        "ref_month": ref,                     # 모든 증감률의 기준이 되는 확정월
        "latest": summarize(by_month.get(months[-1], [])),
        "ref": cur,
        "prev": prv,
        "mom_count_pct": _pct_change(cur["count"], prv["count"]),
        "mom_ppp_pct": _pct_change(cur["median_ppp"], prv["median_ppp"]),
        "yoy_count_pct": _pct_change(cur["count"], yoy["count"]) if yoy["count"] else None,
        "yoy_ppp_pct": _pct_change(cur["median_ppp"], yoy["median_ppp"]),
    }


def jeonse_ratio(sale_records, rent_records, min_pairs=2, min_region_samples=5):
    """전세가율 = 전세보증금 / 매매가.

    지역 단위로 중위 전세금 / 중위 매매가를 나누면 안 된다. 두 모집단의 단지·평형
    구성이 달라서(전세는 신축 대단지에, 매매는 재건축 노후단지에 몰리는 식) 비율이
    실제와 크게 어긋난다. 그래서 **같은 단지 x 같은 면적타입**끼리 먼저 짝을 짓고,
    그 비율들의 중위값을 지역값으로 올린다.

    한쪽이라도 표본이 min_pairs 미만인 조합은 버린다. 단지-타입 표본이 1건이면
    비율이 그 한 건에 통째로 좌우된다.
    """
    sale = defaultdict(list)
    for r in sale_records:
        atype = _area_type(r)
        if atype and r.get("apt") and r.get("amount_manwon"):
            sale[(r["lawd_cd"], r["apt"], atype)].append(r["amount_manwon"])

    rent = defaultdict(list)
    for r in rent_records:
        if r.get("is_jeonse") and r.get("area_type") and r.get("apt") and r.get("deposit_manwon"):
            rent[(r["lawd_cd"], r["apt"], r["area_type"])].append(r["deposit_manwon"])

    per_region = defaultdict(list)
    pairs = 0
    for key, sale_amounts in sale.items():
        deposits = rent.get(key)
        if not deposits or len(sale_amounts) < min_pairs or len(deposits) < min_pairs:
            continue
        ratio = median(deposits) / median(sale_amounts) * 100
        per_region[key[0]].append(ratio)
        pairs += 1

    rows = []
    for code, ratios in per_region.items():
        if len(ratios) < min_region_samples:
            continue
        rows.append({"lawd_cd": code, "region": region_name(code),
                     "jeonse_ratio_pct": round(median(ratios), 1),
                     "matched_complexes": len(ratios)})
    rows.sort(key=lambda r: r["jeonse_ratio_pct"], reverse=True)

    overall = median([r for rs in per_region.values() for r in rs]) if per_region else None
    return {
        "regions": rows,
        "overall_pct": round(overall, 1) if overall is not None else None,
        "matched_pairs": pairs,
        "min_pairs": min_pairs,
        "min_region_samples": min_region_samples,
    }


def jeonse_ratio_by_age(sale_records, rent_records, this_year=None, min_pairs=2, min_bucket_samples=15):
    """건축연령대별 전세가율. "신축일수록 전세가율이 낮다"는 통설을 실제로 확인한다.

    단지 x 전용타입 짝짓기는 jeonse_ratio() 와 같은 규칙이다 - 지역이 아니라 준공
    연도(AGE_BUCKETS, rebuild_premium() 의 연식 구간과 같다)로 묶어서 본다는 점만
    다르다. 신축은 전세 수요 대비 공급이 적어 전세가율이 낮고(매매가가 비싸서),
    구축일수록 전세가율이 높아지는 경향이 있다고 알려져 있다.
    """
    year = this_year or date.today().year
    sale = defaultdict(list)
    build_year_of = {}
    for r in sale_records:
        atype = _area_type(r)
        if atype and r.get("apt") and r.get("amount_manwon"):
            key = (r["lawd_cd"], r["apt"], atype)
            sale[key].append(r["amount_manwon"])
            if r.get("build_year") and key not in build_year_of:
                build_year_of[key] = r["build_year"]

    rent = defaultdict(list)
    for r in rent_records:
        if r.get("is_jeonse") and r.get("area_type") and r.get("apt") and r.get("deposit_manwon"):
            rent[(r["lawd_cd"], r["apt"], r["area_type"])].append(r["deposit_manwon"])

    by_bucket = defaultdict(list)
    matched = 0
    for key, sale_amounts in sale.items():
        deposits = rent.get(key)
        by = build_year_of.get(key)
        if not deposits or not by or len(sale_amounts) < min_pairs or len(deposits) < min_pairs:
            continue
        age = year - by
        ratio = median(deposits) / median(sale_amounts) * 100
        for lo, hi in AGE_BUCKETS:
            if lo <= age < hi:
                by_bucket[(lo, hi)].append(ratio)
                break
        matched += 1

    rows = []
    for lo, hi in AGE_BUCKETS:
        ratios = by_bucket.get((lo, hi), [])
        rows.append({
            "bucket": f"{lo}~{hi}년" if hi < 999 else f"{lo}년~", "lo": lo,
            "count": len(ratios),
            "jeonse_ratio_pct": round(median(ratios), 1) if len(ratios) >= min_bucket_samples else None,
        })
    return {"buckets": rows, "matched_pairs": matched, "min_pairs": min_pairs,
            "min_bucket_samples": min_bucket_samples}


def renewal_hike_stats(rent_records, months, cap_pct=5.0, min_rows=30, min_region_rows=100):
    """갱신 인상률 - 임대차 2법 5% 상한이 실제로 지켜지는지.

    전월세 원본에 있던 contractType(신규/갱신)·preDeposit(직전 보증금)·useRRRight
    (갱신청구권 실사용 여부)를 여태 안 쓰고 있었다. 인상률은 순수 전세끼리 갱신된
    건만 잰다(normalize 단계에서 이미 걸러져 hike_pct 로 들어온다) - 월세가 섞이면
    보증금만 보고 "인상"이라 부를 수 없다.

    실측(수도권): 갱신 325,152건 중 순수 전세 갱신 177,643건. 중위 인상률 5.00%로
    법정 상한에 몰려 있고, 16.5%는 그 상한을 넘는다.

    상한은 갱신청구권을 "실제로 행사한" 갱신에만 적용된다. useRRRight 로 행사 여부를
    가르지 않고 전부 "위반"으로 몰면 안 된다 - 청구권을 안 쓴 임의 갱신은 애초에
    상한 대상이 아니다. 그래서 over_cap_pct 를 행사 여부별로 따로 낸다.
    """
    hiked = [r for r in rent_records if r.get("hike_pct") is not None]

    def stats(rows):
        vals = [r["hike_pct"] for r in rows]
        if len(vals) < min_rows:
            return {"count": len(vals), "median_pct": None, "p25_pct": None,
                    "p75_pct": None, "over_cap_pct": None}
        vals_sorted = sorted(vals)
        over = sum(1 for v in vals if v > cap_pct)
        out = {"count": len(vals), "median_pct": round(median(vals), 2),
               "over_cap_pct": round(over / len(vals) * 100, 1)}
        if len(vals) >= 4:
            q1, _, q3 = quantiles(vals_sorted, n=4)
            out["p25_pct"], out["p75_pct"] = round(q1, 2), round(q3, 2)
        else:
            out["p25_pct"] = out["p75_pct"] = None
        return out

    used_right = [r for r in hiked if r.get("use_rr_right")]
    not_marked = [r for r in hiked if not r.get("use_rr_right")]

    by_month = _group(hiked, lambda r: r["deal_ym"])
    monthly = [{"ym": m, **stats(by_month.get(m, []))} for m in months]

    by_region = _group(hiked, lambda r: r["lawd_cd"])
    regions = []
    for code, rows in by_region.items():
        s = stats(rows)
        if s["count"] < min_region_rows:
            continue
        regions.append({"lawd_cd": code, "region": region_name(code), **s})
    regions.sort(key=lambda r: r["over_cap_pct"], reverse=True)

    return {
        "overall": stats(hiked),
        "used_right": stats(used_right),
        "not_marked": stats(not_marked),
        "monthly": monthly,
        "regions": regions,
        "cap_pct": cap_pct,
        "min_rows": min_rows,
        "min_region_rows": min_region_rows,
    }


def rent_conversion_rate(sale_records, rent_records, months, min_jeonse=3, min_month_rows=30):
    """전월세전환율 = 월세환산액(연) / (전세보증금 - 월세보증금) x 100.

    한국부동산원이 매달 발표하는 그 지표를 같은 단지 x 같은 전용타입 안에서 낸다.
    같은 계약 하나를 전세/월세 두 조건으로 동시에 관측할 수는 없으니, 그 단지·타입의
    중위 전세보증금을 "이 월세 계약이 전세였다면 냈을 값"으로 놓고 환산한다.

    실측(수도권): 월세 계약 405,096건 중 짝지을 전세 표본(단지당 3건 이상)이 있는
    248,175건에서 산출. 중위 5.20%(p25 4.36%, p75 6.00%)로 한국부동산원이 발표하는
    아파트 전월세전환율(4~6%대)과 맞아떨어진다.

    법정 상한(기준금리 + 2%p, 실거래가 API 에는 기준금리가 없어 이 함수는 상한 위반
    여부를 판정하지 않는다 - 화면에서 그 시점의 기준금리를 별도로 표시해야 한다.
    """
    jeonse = defaultdict(list)
    for r in rent_records:
        if r.get("is_jeonse") and r.get("apt") and r.get("area_type") and r.get("deposit_manwon"):
            jeonse[(r["lawd_cd"], r["apt"], r["area_type"])].append(r)

    def rate_of(r):
        key = (r["lawd_cd"], r.get("apt"), r.get("area_type"))
        js = jeonse.get(key)
        if not js or len(js) < min_jeonse:
            return None
        j = median(x["deposit_manwon"] for x in js)
        gap = j - r["deposit_manwon"]
        # 보증금이 기준 전세가보다 크거나 같으면(보증금 낮추기용 반전세가 아니라
        # 거의 전세에 가까운 경우) 환산율이 발산하거나 음수가 되어 의미가 없다.
        if gap <= 0:
            return None
        rate = (r["monthly_manwon"] * 12) / gap * 100
        return rate if 0 < rate < 30 else None       # 30% 넘는 값은 표본 오류로 본다

    wolse = [r for r in rent_records if not r.get("is_jeonse") and r.get("apt")
             and r.get("area_type") and r.get("deposit_manwon") and r.get("monthly_manwon")]
    # (레코드, 전환율) 쌍으로 들고 다닌다. 원본 dict 를 건드리면 이 함수 밖에서도
    # 그 값이 남는데, jeonse_ratio 등 같은 rent_records 를 도는 다른 함수와 순서가
    # 엮이면 안 된다.
    rated = [(r, rate_of(r)) for r in wolse]
    rated = [(r, v) for r, v in rated if v is not None]

    def stats(pairs):
        vals = [v for _, v in pairs]
        if len(vals) < min_month_rows:
            return {"count": len(vals), "median_pct": None, "p25_pct": None, "p75_pct": None}
        out = {"count": len(vals), "median_pct": round(median(vals), 2)}
        if len(vals) >= 4:
            q1, _, q3 = quantiles(sorted(vals), n=4)
            out["p25_pct"], out["p75_pct"] = round(q1, 2), round(q3, 2)
        else:
            out["p25_pct"] = out["p75_pct"] = None
        return out

    by_month = defaultdict(list)
    for r, v in rated:
        by_month[r["deal_ym"]].append((r, v))
    monthly = [{"ym": m, **stats(by_month.get(m, []))} for m in months]

    by_region = defaultdict(list)
    for r, v in rated:
        by_region[r["lawd_cd"]].append((r, v))
    regions = []
    for code, pairs in by_region.items():
        s = stats(pairs)
        if s["median_pct"] is None:
            continue
        regions.append({"lawd_cd": code, "region": region_name(code), **s})
    regions.sort(key=lambda r: r["median_pct"], reverse=True)

    return {
        "overall": stats(rated),
        "monthly": monthly,
        "regions": regions,
        "matched": len(rated),
        "wolse_total": len(wolse),
        "min_jeonse": min_jeonse,
    }


def gap_investment_ratio(sale_records, rent_records, months, window_days=45,
                         min_month_rows=50, min_region_rows=150):
    """갭투자(전세를 낀 매매) 비율 추정.

    매수 시점에 자금을 대려고 새 세입자를 들이는 갭투자는, 매매 계약일 전후로 같은
    단지 x 같은 전용타입 x 같은 층에서 새 전세 계약이 신고된다는 흔적을 남긴다.
    전월세 API 에는 동(건물) 정보가 없어 층까지만 맞춰볼 수 있다 - 대단지는 같은
    층에도 세대가 여럿이라, 완전히 무관한 다른 세대의 우연한 전세 계약과 구분이
    안 된다. 그래서 이 값은 "갭투자로 볼 수 있는 거래의 상한"에 가깝다.

    잡히지 않는 것: 매수 전부터 살던 세입자를 그대로 승계하는(기존 계약을 새로
    신고하지 않는) 갭투자는 전월세 API 에 흔적이 없어 이 지표로는 못 잡는다.
    """
    jeonse_dates = defaultdict(list)
    for r in rent_records:
        if (r.get("is_jeonse") and r.get("apt") and r.get("area_type")
                and r.get("floor") is not None):
            key = (r["lawd_cd"], r["apt"], r["area_type"], r["floor"])
            jeonse_dates[key].append(r["deal_date"])

    def nearby_jeonse(sale):
        atype = _area_type(sale)
        if not atype or sale.get("floor") is None or not sale.get("apt"):
            return None            # 층·면적타입이 없어 애초에 판정 불가 - 표본에서 뺀다
        key = (sale["lawd_cd"], sale["apt"], atype, sale["floor"])
        dates = jeonse_dates.get(key)
        if not dates:
            return False
        sd = date.fromisoformat(sale["deal_date"])
        return any(abs((date.fromisoformat(d) - sd).days) <= window_days for d in dates)

    window = set(months)
    by_month = defaultdict(lambda: {"eligible": 0, "matched": 0})
    by_region = defaultdict(lambda: {"eligible": 0, "matched": 0, "region": None})
    eligible = matched = 0
    for r in sale_records:
        if r["deal_ym"] not in window:
            continue
        hit = nearby_jeonse(r)
        if hit is None:
            continue
        eligible += 1
        by_month[r["deal_ym"]]["eligible"] += 1
        by_region[r["lawd_cd"]]["eligible"] += 1
        by_region[r["lawd_cd"]]["region"] = r["region"]
        if hit:
            matched += 1
            by_month[r["deal_ym"]]["matched"] += 1
            by_region[r["lawd_cd"]]["matched"] += 1

    monthly = []
    for ym in months:
        m = by_month.get(ym, {"eligible": 0, "matched": 0})
        pct = round(m["matched"] / m["eligible"] * 100, 1) if m["eligible"] >= min_month_rows else None
        monthly.append({"ym": ym, "count": m["eligible"], "matched": m["matched"], "pct": pct})

    regions = []
    for code, g in by_region.items():
        if g["eligible"] < min_region_rows:
            continue
        regions.append({"lawd_cd": code, "region": g["region"], "count": g["eligible"],
                        "matched": g["matched"],
                        "pct": round(g["matched"] / g["eligible"] * 100, 1)})
    regions.sort(key=lambda r: r["pct"], reverse=True)

    return {
        "eligible": eligible, "matched": matched,
        "overall_pct": round(matched / eligible * 100, 1) if eligible else None,
        "window_days": window_days, "monthly": monthly, "regions": regions,
        "min_month_rows": min_month_rows, "min_region_rows": min_region_rows,
    }


def _views(records, months):
    """한 벌의 거래 목록으로 KPI/추이/랭킹을 만든다. 전체본과 중개거래본에 같이 쓴다."""
    return {
        "kpi": build_kpi(records, months),
        "monthly": monthly_series(records, months),
        "sido": sido_rollup(records, months),
        "regions": region_ranking(records, months),
        "weekly": weekly_series(records, anchor=week_anchor(records)),
        # 입체 지도의 시간 재생용. 전체본/중개거래본이 각자 갖고 있어야 지도에서
        # 직거래를 빼도 재생이 같은 기준으로 돈다.
        "region_monthly": region_monthly(records, months),
    }


def _sido_split(records):
    """레코드를 시도 3개로 쪼갠다. sido_rollup 과 같은 규칙(region 앞 토큰)이다.

    시군구 단위 표·지도는 이미 필터링돼 있지만, 카드 상단의 집계값(중위·비중·구성비 등)은
    여러 시군구를 한꺼번에 풀링해 내는 값이라 "서울만" 보려면 서울 레코드만 따로 넣어
    같은 함수를 다시 돌려야 한다. 부분합으로는 못 만든다 - 중위값은 그런 식으로
    쪼개지지 않는다.
    """
    out = {s: [] for s in SIDO_ORDER}
    for r in records:
        sido = r.get("region", "").split(" ")[0]
        if sido in out:
            out[sido].append(r)
    return out


def _special_area_split(records):
    """SPECIAL_AREAS 에 정의된 택지지구만큼 조각을 더 낸다. _sido_split 결과에
    update() 로 얹어 쓴다 - by_sido() 가 이미 slices.items() 를 통째로 도는
    제네릭 헬퍼라서, 그렇게만 해도 거기 걸리는 모든 지표에 자동으로 묻어간다.
    한 택지지구가 시군구 여러 개(위례 등)에 걸쳐 있으면 그 시군구들을 합쳐 낸다.
    """
    out = {}
    for name, sub_regions in SPECIAL_AREAS:
        wanted = {(lawd_cd, umd) for lawd_cd, umds in sub_regions for umd in umds}
        out[name] = [r for r in records if (r.get("lawd_cd"), r.get("umd")) in wanted]
    return out


def _special_area_row(name, records, months, parent_records=None):
    """sido_rollup() 한 행과 같은 모양(요약값 + monthly + weekly)을 만들고, 거기에
    umd_rows(법정동별 랭킹)를 더 얹는다. 이 모양 그대로 result["sido"] 뒤에 붙이면
    프론트의 monthlyFor/overallFor/weeklyFor 가 시도 필터와 똑같이 다룬다 - 시군구
    랭킹 표만 umd_rows 유무로 "법정동 모드"인지 구분해 따로 그린다.

    parent_records 를 주면 - 이 택지지구가 걸쳐 있는 시군구(들) 전체 거래 - 그
    시군구 대비 프리미엄도 같이 낸다. 신도시 하나가 시군구 여러 개(위례 등)에
    걸쳐 있으면 그 시군구들을 합쳐 기준선 하나로 쓴다. 거친 기준이지만("판교동
    중위" 대 "분당구 원도심 포함 전체 중위") 어느 방향으로건 신도시가 주변
    시세보다 비싼지 싼지는 이 정도로도 드러난다.
    """
    row = {"sido": name, **summarize(records),
           "monthly": monthly_series(records, months),
           "weekly": weekly_series(records, anchor=week_anchor(records)),
           "umd_rows": umd_ranking(records, top_n=20)}
    if parent_records:
        parent = summarize(parent_records)
        row["parent_median_ppp"] = parent["median_ppp"]
        row["parent_premium_pct"] = (
            round((row["median_ppp"] - parent["median_ppp"]) / parent["median_ppp"] * 100, 1)
            if row["median_ppp"] and parent["median_ppp"] else None)
    return row


def analyze(payload, include_canceled=False, expected_regions=None, rent_payload=None):
    raw = payload["records"]
    records = raw if include_canceled else [r for r in raw if not r.get("canceled")]
    if not records:
        raise SystemExit("집계할 거래가 없다. 수집 결과(trades.json)를 먼저 확인할 것.")

    months = sorted({r["deal_ym"] for r in records})
    broker = [r for r in records if _is_broker(r)]
    expected = expected_regions if expected_regions is not None else REGIONS

    # 개요 탭의 시도 필터(서울/인천/경기)를 눌렀을 때 카드 상단 숫자도 그 지역만
    # 보여주려면, 같은 집계 함수를 시도별로 한 번씩 더 돌려야 한다. 원본 records/raw/
    # broker/rr 를 각각 쪼갠다.
    sido_recs = _sido_split(records)
    sido_recs.update(_special_area_split(records))
    sido_raw = _sido_split(raw)
    sido_raw.update(_special_area_split(raw))
    sido_broker = _sido_split(broker)
    sido_broker.update(_special_area_split(broker))

    def by_sido(fn, slices, *args, **kwargs):
        return {s: fn(rs, *args, **kwargs) for s, rs in slices.items() if rs}

    result = {
        "meta": {
            **payload.get("meta", {}),
            "analyzed_at": date.today().isoformat(),
            "excluded_canceled": len(raw) - len(records),
            "months": months,
            "provisional_months": months[-PROVISIONAL_MONTHS:] if PROVISIONAL_MONTHS else [],
            "ref_month": reference_month(months),
            "missing_regions": missing_regions(records, expected),
        },
        **_views(records, months),
        # 직거래를 뺀 시세 기준. 대시보드에서 토글로 전환한다.
        "broker": _views(broker, months) if broker else None,
        "umd_top": umd_ranking(records),
        "area_distribution": {
            "buckets": area_distribution(records),
            "by_sido": {s: area_distribution(rs) for s, rs in sido_recs.items() if rs},
        },
        "deal_type": {**deal_type_stats(records), "by_sido": by_sido(deal_type_stats, sido_recs)},
        "record_highs": None,   # 아래에서 채운다
        "cancel_rate": cancel_rate_series(raw, months),
        # 등기일자·중개사 소재지·매도자 구분은 원본에 늘 있었는데 쓰지 않고 있었다.
        # 채움률은 각각 74.8% / 95.1% / 100% 다.
        "settlement": {**settlement_series(records, months),
                      "by_sido": by_sido(settlement_series, sido_recs, months)},
        "outside_agent": outside_agent_stats(records, months),
        "party": {**party_stats(records, months), "by_sido": by_sido(party_stats, sido_recs, months)},
        "anomalies": {**anomaly_flags(records, months),
                     "by_sido": by_sido(anomaly_flags, sido_recs, months),
                     "by_region": anomaly_counts_by_region(records, months)},
        # 월별 중위 평당가는 그달에 무엇이 거래됐는지에 끌려간다. 같은 단지 x 같은
        # 타입끼리만 견준 지수를 나란히 실어 그 차이를 화면에서 드러낸다.
        "matched_index": {**matched_index(records, months),
                          "by_sido": by_sido(matched_index, sido_recs, months)},
        "cancels": {**cancel_analysis(raw, months), "by_sido": by_sido(cancel_analysis, sido_raw, months)},
        "umd_breakdown": umd_breakdown(records),
        # 재건축 기대는 직거래를 빼고 본다. 시세보다 28.5% 낮게 신고되는 건들이 섞이면
        # 노후 단지의 웃돈이 실제보다 작게 나온다.
        "rebuild": {**rebuild_premium(broker or records, months),
                   "by_sido": {s: rebuild_premium(sido_broker.get(s) or sido_recs.get(s, []), months)
                              for s in SCOPE_ORDER if sido_recs.get(s)}},
        "area_premium": {**area_premium_trend(records, months),
                         "by_sido": by_sido(area_premium_trend, sido_recs, months)},
    }
    # 개요 탭의 시도 필터 칩은 result["sido"] 를 그대로 읽는다. 택지지구 행을 같은
    # 자리에 더 붙이면, 프론트는 "검단신도시"도 서울·인천·경기와 똑같은 필터 항목으로
    # 다룬다(별도 분기 없이 monthlyFor/overallFor 가 그대로 찾아낸다).
    for name, sub_regions in SPECIAL_AREAS:
        sl = sido_recs.get(name)
        if sl:
            parent_lawds = {lawd_cd for lawd_cd, _umds in sub_regions}
            parent_recs = [r for r in records if r.get("lawd_cd") in parent_lawds]
            result["sido"].append(_special_area_row(name, sl, months, parent_records=parent_recs))
    if result["broker"]:
        for name, sub_regions in SPECIAL_AREAS:
            sl = sido_broker.get(name)
            if sl:
                parent_lawds = {lawd_cd for lawd_cd, _umds in sub_regions}
                parent_recs = [r for r in broker if r.get("lawd_cd") in parent_lawds]
                result["broker"]["sido"].append(
                    _special_area_row(name, sl, months, parent_records=parent_recs))

    rh = record_highs(records, months)
    rh_by_sido = by_sido(record_highs, sido_recs, months)
    rh["by_sido"] = rh_by_sido
    result["record_highs"] = rh
    # 표에 실제로 뜨는 행의 조합만 이력을 싣는다. 전체 28,488개를 다 넣으면 JSON 이
    # 감당이 안 되고, 화면에서 펼쳐 보는 것도 이 행들뿐이다. 시도 필터로 펼치는 행도
    # 같은 표에서 나오므로, 그 키도 같이 모아야 한다 - 안 그러면 서울만 볼 때는
    # 없던 단지가 전체 보기로 돌아와야 이력이 나오는 것처럼 보인다.
    all_rh = [rh] + list(rh_by_sido.values())
    keys = {(r["region"], r["apt"], r["area_type"])
            for one in all_rh for r in one["highs"] + one["lows"]}
    code_by_region = {}
    for r in records:
        code_by_region.setdefault(r["region"], r["lawd_cd"])
    keys = {(code_by_region.get(reg), apt, at) for reg, apt, at in keys if code_by_region.get(reg)}
    result["complex_history"] = complex_histories(records, keys)
    result["floor_premium"] = {**floor_premium(records), "by_sido": by_sido(floor_premium, sido_recs)}
    # 예산 역질의용 시세 인덱스. 직거래는 시세보다 28.5% 낮게 신고되는 경우가 많아
    # "이 값이면 살 수 있다"는 표에 섞으면 안 된다.
    result["price_index"] = price_index(broker or records, months)
    # 관심단지 궤적은 시군구별 조각으로 따로 나간다. 여기에는 어느 시군구 조각이
    # 있는지와 어디서 받아오는지만 싣는다.
    result["history_index"] = {
        "path": "history/{lawd_cd}.json",
        "months": months,
        "regions": sorted({r["lawd_cd"] for r in records}),
    }

    if rent_payload:
        rr = rent_payload.get("records", [])
        sido_rent = _sido_split(rr)
        sido_rent.update(_special_area_split(rr))
        result["jeonse"] = jeonse_ratio(records, rr)
        result["jeonse"]["by_sido"] = {
            s: jeonse_ratio(sido_recs[s], sido_rent[s])
            for s in SCOPE_ORDER if sido_recs.get(s) and sido_rent.get(s)
        }
        result["meta"]["rent_record_count"] = len(rr)
        result["meta"]["jeonse_record_count"] = sum(1 for r in rr if r.get("is_jeonse"))
        # contractType/preDeposit/useRRRight 는 원본에 늘 있었는데 여태 전세가율 계산에만
        # 쓰던 is_jeonse/deposit_manwon 말고는 손대지 않고 있었다.
        result["renewal_hike"] = {**renewal_hike_stats(rr, months),
                                  "by_sido": by_sido(renewal_hike_stats, sido_rent, months)}
        result["rent_conversion"] = rent_conversion_rate(records, rr, months)
        result["rent_conversion"]["by_sido"] = {
            s: rent_conversion_rate(sido_recs[s], sido_rent[s], months)
            for s in SCOPE_ORDER if sido_recs.get(s) and sido_rent.get(s)
        }
        # 신축일수록 전세가율이 낮다는 통설을 준공연도 구간별로 확인한다.
        result["jeonse_by_age"] = jeonse_ratio_by_age(records, rr)
        result["jeonse_by_age"]["by_sido"] = {
            s: jeonse_ratio_by_age(sido_recs[s], sido_rent[s])
            for s in SCOPE_ORDER if sido_recs.get(s) and sido_rent.get(s)
        }
        # 갭투자(전세를 낀 매매) 비율 - 매매 계약 전후로 같은 단지x타입x층에서
        # 새 전세 계약이 신고되는지를 본다.
        result["gap_investment"] = gap_investment_ratio(records, rr, months)
        result["gap_investment"]["by_sido"] = {
            s: gap_investment_ratio(sido_recs[s], sido_rent[s], months)
            for s in SCOPE_ORDER if sido_recs.get(s) and sido_rent.get(s)
        }
    return result


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else "live/analytics.json"

    with open(src, encoding="utf-8") as f:
        payload = json.load(f)

    rent_payload = None
    rent_path = sys.argv[3] if len(sys.argv) > 3 else None
    if rent_path and os.path.exists(rent_path):
        with open(rent_path, encoding="utf-8") as f:
            rent_payload = json.load(f)

    result = analyze(payload, rent_payload=rent_payload)
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, separators=(",", ":"))

    k = result["kpi"]
    print(f"집계 완료 -> {dst}")
    print(f"  기간 {k['period_from']} ~ {k['period_to']} / 거래 {k['total_deals']:,}건 "
          f"(해제거래 {result['meta']['excluded_canceled']:,}건 제외)")
    print(f"  중위 평당가 {k['median_ppp']:,}만원 / 중위 거래가 {k['median_amount']:,}만원")
    print(f"  기준월(확정) {k['ref_month']}: {k['ref']['count']:,}건, "
          f"전월비 거래량 {k['mom_count_pct']}% / 평당가 {k['mom_ppp_pct']}%")
    print(f"  최신월(잠정) {k['latest_month']}: {k['latest']['count']:,}건 — 신고 지연으로 과소 집계")
    print(f"  시군구 {len(result['regions'])}개, 상위: "
          + ", ".join(f"{r['region']}({r['median_ppp']:,})" for r in result["regions"][:3]))
    dt = result["deal_type"]
    print(f"  직거래 {dt['direct']['count']:,}건({dt['direct_share_pct']}%), "
          f"중개거래 대비 평당가 {dt['direct_vs_broker_pct']}%")
    rh = result["record_highs"]
    print(f"  최근 {len(rh['window'])}개월 신고가 {rh['high_count']:,}건 / 신저가 {rh['low_count']:,}건")
    if result.get("jeonse"):
        j = result["jeonse"]
        print(f"  전세가율 중위 {j['overall_pct']}% "
              f"(단지x타입 {j['matched_pairs']:,}쌍 매칭, 시군구 {len(j['regions'])}개)")
    pi = result["price_index"]
    print(f"  시세 인덱스 {len(pi['rows']):,}개 단지x타입 "
          f"({pi['window'][0]}~{pi['window'][-1]}, {pi['min_deals']}건 이상)")
    missing = result["meta"]["missing_regions"]
    if missing:
        print(f"  ! 거래 0건 시군구 {len(missing)}개: "
              + ", ".join(m["region"] for m in missing), file=sys.stderr)


if __name__ == "__main__":
    main()
