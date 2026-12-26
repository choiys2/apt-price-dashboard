#!/usr/bin/env python3
"""집계 로직 단위 테스트. `python test_analytics.py` 로 실행."""
import unittest
from datetime import date, timedelta

from apt_analytics import (
    PROVISIONAL_MONTHS, _area_type, _is_broker, _pct_change, _prev_ym, _sido_split,
    _same_month_last_year, _special_area_split, analyze, area_distribution,
    area_premium_trend, build_kpi, cancel_rate_series, deal_type_stats,
    gap_investment_ratio, missing_regions, monthly_series, record_highs,
    reference_month, anomaly_flags, anomaly_counts_by_region, cancel_analysis, complex_histories, complex_shards,
    floor_premium, jeonse_ratio, jeonse_ratio_by_age, matched_index, outside_agent_stats,
    party_stats, rebuild_premium, region_monthly, region_ranking, renewal_hike_stats, rent_conversion_rate,
    settlement_series, summarize, umd_breakdown, umd_ranking, week_anchor, weekly_series,
)


def rec(ym, ppp, amount=100000, area=84.0, code="11680", umd="역삼동", canceled=False):
    return {
        "lawd_cd": code, "region": "서울특별시 강남구" if code == "11680" else "경기도 성남시 분당구",
        "umd": umd, "apt": "테스트단지", "area_m2": area, "amount_manwon": amount,
        "deal_ym": ym, "deal_date": f"{ym}-15", "price_per_pyeong": ppp,
        "price_per_m2": round(amount / area, 2), "canceled": canceled, "floor": 5,
    }


class HelperTest(unittest.TestCase):
    def test_prev_ym_crosses_year(self):
        self.assertEqual(_prev_ym("2026-01"), "2025-12")
        self.assertEqual(_prev_ym("2026-07"), "2026-06")

    def test_same_month_last_year(self):
        self.assertEqual(_same_month_last_year("2026-01"), "2025-01")

    def test_pct_change(self):
        self.assertEqual(_pct_change(120, 100), 20.0)
        self.assertEqual(_pct_change(80, 100), -20.0)

    def test_pct_change_guards_zero_and_none(self):
        # 거래 0건인 달을 기준으로 증감률을 내면 ZeroDivisionError 가 난다.
        self.assertIsNone(_pct_change(10, 0))
        self.assertIsNone(_pct_change(10, None))
        self.assertIsNone(_pct_change(None, 100))


class SummarizeTest(unittest.TestCase):
    def test_empty(self):
        s = summarize([])
        self.assertEqual(s["count"], 0)
        self.assertIsNone(s["median_ppp"])

    def test_median_resists_outlier(self):
        rows = [rec("2026-01", p) for p in (1000, 1100, 1200, 1300, 90000)]
        s = summarize(rows)
        self.assertEqual(s["median_ppp"], 1200)      # 중위값은 초고가 1건에 안 끌림
        self.assertGreater(s["avg_ppp"], 18000)      # 평균은 끌려감

    def test_missing_area_counted_but_not_priced(self):
        rows = [rec("2026-01", 1000), {**rec("2026-01", None), "area_m2": None}]
        s = summarize(rows)
        self.assertEqual(s["count"], 2)              # 거래량에는 포함
        self.assertEqual(s["median_ppp"], 1000)      # 단가 계산에는 제외


class MonthlyTest(unittest.TestCase):
    def test_fills_empty_months(self):
        months = ["2026-01", "2026-02", "2026-03"]
        series = monthly_series([rec("2026-01", 1000), rec("2026-03", 1200)], months)
        self.assertEqual([s["ym"] for s in series], months)
        self.assertEqual(series[1]["count"], 0)      # 거래 없는 달도 x축에 남는다
        self.assertIsNone(series[1]["median_ppp"])

    def test_provisional_flag_on_recent_months(self):
        months = ["2026-01", "2026-02", "2026-03", "2026-04"]
        series = monthly_series([rec(m, 1000) for m in months], months)
        self.assertEqual([s["provisional"] for s in series], [False, False, True, True])


class ReferenceMonthTest(unittest.TestCase):
    def test_skips_provisional_tail(self):
        months = ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05"]
        # 최근 2개월(04,05)은 잠정 -> 기준월은 03
        self.assertEqual(reference_month(months), months[-(PROVISIONAL_MONTHS + 1)])
        self.assertEqual(reference_month(months), "2026-03")

    def test_falls_back_when_too_few_months(self):
        # 수집 개월이 잠정 구간보다 짧으면 기준월을 뺄 수 없으니 최신월을 그대로 쓴다
        self.assertEqual(reference_month(["2026-05", "2026-06"]), "2026-06")
        self.assertEqual(reference_month(["2026-06"]), "2026-06")


class RankingTest(unittest.TestCase):
    def setUp(self):
        # 2개월뿐이라 기준월 = 최신월(2026-06)로 폴백된다
        self.months = ["2026-05", "2026-06"]
        self.records = (
            [rec("2026-05", 5000, code="11680") for _ in range(4)]
            + [rec("2026-06", 6000, code="11680") for _ in range(6)]
            + [rec("2026-05", 3000, code="41135") for _ in range(2)]
            + [rec("2026-06", 3000, code="41135") for _ in range(2)]
        )

    def test_sorted_by_median_ppp(self):
        rows = region_ranking(self.records, self.months)
        self.assertEqual(rows[0]["lawd_cd"], "11680")
        self.assertEqual(rows[0]["rank"], 1)
        self.assertEqual(rows[1]["lawd_cd"], "41135")

    def test_mom_and_share(self):
        rows = {r["lawd_cd"]: r for r in region_ranking(self.records, self.months)}
        gangnam = rows["11680"]
        self.assertEqual(gangnam["mom_count_pct"], 50.0)    # 4건 -> 6건
        self.assertEqual(gangnam["mom_ppp_pct"], 20.0)      # 5000 -> 6000
        self.assertEqual(gangnam["share_pct"], 71.43)       # 10/14
        self.assertEqual(rows["41135"]["mom_ppp_pct"], 0.0)  # 변동 없음은 None 이 아니라 0%

    def test_region_with_no_latest_month_does_not_crash(self):
        records = [rec("2026-05", 5000, code="11680")]      # 최신월 거래 없음
        rows = region_ranking(records, self.months)
        self.assertEqual(rows[0]["ref_count"], 0)
        self.assertEqual(rows[0]["mom_count_pct"], -100.0)  # 1건 -> 0건
        self.assertIsNone(rows[0]["mom_ppp_pct"])           # 단가는 산출 불가


class UmdTest(unittest.TestCase):
    def test_small_sample_excluded(self):
        records = ([rec("2026-06", 5000, umd="역삼동") for _ in range(12)]
                   + [rec("2026-06", 9000, umd="표본적은동") for _ in range(3)])
        rows = umd_ranking(records)
        self.assertEqual([r["umd"] for r in rows], ["역삼동"])


class AreaDistTest(unittest.TestCase):
    def test_bucket_boundaries(self):
        records = [rec("2026-06", 5000, area=a) for a in (59.9, 60.0, 84.9, 85.0, 134.9, 135.0)]
        rows = {r["bucket"]: r["count"] for r in area_distribution(records)}
        self.assertEqual(rows["~60㎡"], 1)
        self.assertEqual(rows["60~85㎡"], 2)      # 60.0, 84.9
        self.assertEqual(rows["85~135㎡"], 2)     # 85.0, 134.9
        self.assertEqual(rows["135㎡~"], 1)


class AnalyzeTest(unittest.TestCase):
    def test_canceled_excluded_by_default(self):
        payload = {"meta": {}, "records": [
            rec("2026-06", 5000),
            rec("2026-06", 99000, canceled=True),
        ]}
        result = analyze(payload)
        self.assertEqual(result["kpi"]["total_deals"], 1)
        self.assertEqual(result["meta"]["excluded_canceled"], 1)
        self.assertEqual(result["kpi"]["median_ppp"], 5000)   # 해제건이 통계를 안 흔든다

    def test_include_canceled_option(self):
        payload = {"meta": {}, "records": [rec("2026-06", 5000), rec("2026-06", 9000, canceled=True)]}
        self.assertEqual(analyze(payload, include_canceled=True)["kpi"]["total_deals"], 2)

    def test_all_canceled_raises(self):
        payload = {"meta": {}, "records": [rec("2026-06", 5000, canceled=True)]}
        with self.assertRaises(SystemExit):
            analyze(payload)

    def test_kpi_yoy_absent_when_no_prior_year(self):
        payload = {"meta": {}, "records": [rec("2026-06", 5000)]}
        self.assertIsNone(analyze(payload)["kpi"]["yoy_count_pct"])

    def test_structure_keys(self):
        payload = {"meta": {"api_calls": 3}, "records": [rec("2026-06", 5000)]}
        result = analyze(payload)
        for key in ("meta", "kpi", "monthly", "sido", "regions", "umd_top", "area_distribution"):
            self.assertIn(key, result)
        self.assertEqual(result["meta"]["api_calls"], 3)   # 수집 메타가 보존된다


class ReferenceMonthKpiTest(unittest.TestCase):
    """증감률이 잠정치인 최신월이 아니라 마지막 확정월을 기준으로 나오는지 고정한다."""

    def _payload(self):
        months = ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05"]
        recs = []
        # 01~03 은 월 10건, 04~05(잠정)는 신고 지연으로 2건씩만 들어온 상황
        for ym, n, ppp in [("2026-01", 10, 1000), ("2026-02", 10, 1100),
                           ("2026-03", 10, 1200), ("2026-04", 2, 1210),
                           ("2026-05", 2, 1220)]:
            recs += [rec(ym, ppp) for _ in range(n)]
        return {"meta": {}, "records": recs}, months

    def test_kpi_uses_last_confirmed_month(self):
        payload, _ = self._payload()
        k = analyze(payload)["kpi"]
        self.assertEqual(k["ref_month"], "2026-03")
        self.assertEqual(k["latest_month"], "2026-05")
        self.assertEqual(k["ref"]["count"], 10)
        self.assertEqual(k["latest"]["count"], 2)
        # 03(10건) vs 02(10건) = 0%. 최신월 기준이었다면 2 vs 2 였을 것이다.
        self.assertEqual(k["mom_count_pct"], 0.0)
        self.assertAlmostEqual(k["mom_ppp_pct"], 9.1, places=1)

    def test_ranking_uses_last_confirmed_month(self):
        payload, months = self._payload()
        rows = region_ranking(payload["records"], months)
        self.assertEqual(rows[0]["ref_count"], 10)     # 잠정월의 2건이 아니다
        self.assertEqual(rows[0]["mom_count_pct"], 0.0)

    def test_meta_exposes_ref_month(self):
        payload, _ = self._payload()
        result = analyze(payload)
        self.assertEqual(result["meta"]["ref_month"], "2026-03")
        self.assertEqual(result["meta"]["provisional_months"], ["2026-04", "2026-05"])


class FallbackTest(unittest.TestCase):
    """예전 trades.json 에 없는 필드를 원본에서 유도하는지. 없으면 조용히 틀린 값이 된다."""

    def test_is_broker_derived_when_missing(self):
        self.assertTrue(_is_broker({"deal_gbn": "중개거래"}))
        self.assertFalse(_is_broker({"deal_gbn": "직거래"}))
        self.assertFalse(_is_broker({"deal_gbn": "중개거래", "is_broker": False}))

    def test_area_type_derived_when_missing(self):
        self.assertEqual(_area_type({"area_m2": 84.97}), 84)   # 내림
        self.assertEqual(_area_type({"area_m2": 83.99}), 83)   # 84형과 섞지 않는다
        self.assertEqual(_area_type({"area_m2": 84.1, "area_type": 84}), 84)
        self.assertIsNone(_area_type({"area_m2": None}))


PYEONG = 3.305785


def deal(ym, amount, apt="가나아파트", area=84.9, gbn="중개거래", code="11680", rgst_date=None):
    # 평당가는 금액에서 계산해야 한다. 고정값을 넣으면 금액 차이가 통계에 안 나타나
    # 테스트가 통과해도 아무것도 검증하지 못한다.
    ppp = round(amount / (area / PYEONG))
    d = {**rec(ym, ppp, amount=amount, area=area, code=code),
         "apt": apt, "deal_gbn": gbn, "area_type": int(area),
         "is_broker": gbn != "직거래", "deal_date": f"{ym}-15"}
    if rgst_date:
        d["rgst_date"] = rgst_date
    return d


class RecordHighTest(unittest.TestCase):
    MONTHS = ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06"]

    def test_detects_new_high_with_gap(self):
        rows = [deal("2026-01", 100000), deal("2026-02", 105000),
                deal("2026-03", 102000), deal("2026-04", 110000),
                deal("2026-05", 120000)]
        out = record_highs(rows, self.MONTHS, recent_months=3, min_history=3)
        self.assertEqual(out["high_count"], 2)                 # 04, 05
        top = out["highs"][0]
        self.assertEqual(top["amount_manwon"], 120000)
        self.assertEqual(top["prev"], 110000)
        self.assertAlmostEqual(top["gap_pct"], 9.1, places=1)

    def test_short_history_excluded(self):
        rows = [deal("2026-05", 100000), deal("2026-06", 200000)]
        out = record_highs(rows, self.MONTHS, min_history=3)
        self.assertEqual(out["high_count"], 0)                 # 표본 2건은 "최고가"가 아니다

    def test_area_types_are_not_mixed(self):
        # 같은 단지라도 59㎡ 와 84㎡ 는 가격대가 달라 섞으면 전부 신고가로 잡힌다
        rows = ([deal(m, 60000, area=59.9) for m in self.MONTHS[:4]]
                + [deal("2026-05", 100000, area=84.9)])
        out = record_highs(rows, self.MONTHS, min_history=3)
        self.assertEqual(out["high_count"], 0)

    def test_only_recent_window_reported(self):
        rows = [deal(m, 100000 + i * 1000) for i, m in enumerate(self.MONTHS)]
        out = record_highs(rows, self.MONTHS, recent_months=2, min_history=3)
        self.assertEqual(out["window"], ["2026-05", "2026-06"])
        self.assertEqual(out["high_count"], 2)


class DealTypeTest(unittest.TestCase):
    def test_direct_share_and_gap(self):
        rows = ([deal("2026-06", 100000) for _ in range(9)]
                + [deal("2026-06", 50000, gbn="직거래")])
        out = deal_type_stats(rows)
        self.assertEqual(out["direct"]["count"], 1)
        self.assertEqual(out["direct_share_pct"], 10.0)
        self.assertEqual(out["direct_vs_broker_pct"], -50.0)

    def test_no_direct_deals(self):
        out = deal_type_stats([deal("2026-06", 100000)])
        self.assertEqual(out["direct"]["count"], 0)
        self.assertIsNone(out["direct_vs_broker_pct"])


class MissingRegionTest(unittest.TestCase):
    def test_lists_regions_with_no_records(self):
        expected = [("11680", "서울특별시", "강남구"), ("41597", "경기도", "화성시 동탄구")]
        out = missing_regions([deal("2026-06", 100000, code="11680")], expected)
        self.assertEqual([m["lawd_cd"] for m in out], ["41597"])
        self.assertEqual(out[0]["region"], "경기도 화성시 동탄구")


class CancelRateTest(unittest.TestCase):
    def test_rate_per_month_and_empty_month(self):
        rows = [rec("2026-01", 1000), {**rec("2026-01", 1000), "canceled": True},
                rec("2026-03", 1000)]
        out = cancel_rate_series(rows, ["2026-01", "2026-02", "2026-03"])
        self.assertEqual(out[0]["rate_pct"], 50.0)
        self.assertIsNone(out[1]["rate_pct"])      # 거래 0건인 달은 비율이 없다
        self.assertEqual(out[2]["rate_pct"], 0.0)


class BrokerViewTest(unittest.TestCase):
    def test_analyze_exposes_broker_only_view(self):
        payload = {"meta": {}, "records": (
            [deal("2026-06", 100000) for _ in range(5)]
            + [deal("2026-06", 40000, gbn="직거래") for _ in range(5)])}
        out = analyze(payload)
        self.assertEqual(out["kpi"]["total_deals"], 10)
        self.assertEqual(out["broker"]["kpi"]["total_deals"], 5)
        # 직거래를 빼면 중위 거래가가 올라간다
        self.assertGreater(out["broker"]["kpi"]["median_amount"], out["kpi"]["median_amount"])


def rent(ym, deposit, apt="가나아파트", area=84.9, monthly=0, code="11680"):
    return {"lawd_cd": code, "apt": apt, "area_m2": area, "area_type": int(area),
            "deposit_manwon": deposit, "monthly_manwon": monthly,
            "is_jeonse": monthly == 0, "deal_ym": ym, "deal_date": f"{ym}-15"}


class JeonseRatioTest(unittest.TestCase):
    """전세가율은 같은 단지 x 같은 타입끼리 짝지어야 한다."""

    def test_matched_pair_ratio(self):
        sales = [deal("2026-05", 100000), deal("2026-06", 100000)]
        rents = [rent("2026-05", 60000), rent("2026-06", 60000)]
        out = jeonse_ratio(sales, rents, min_pairs=2, min_region_samples=1)
        self.assertEqual(out["matched_pairs"], 1)
        self.assertEqual(out["overall_pct"], 60.0)
        self.assertEqual(out["regions"][0]["jeonse_ratio_pct"], 60.0)

    def test_monthly_rent_excluded(self):
        # 월세 계약의 보증금을 전세금으로 쓰면 전세가율이 터무니없이 낮아진다
        sales = [deal("2026-05", 100000), deal("2026-06", 100000)]
        rents = [rent("2026-05", 5000, monthly=100), rent("2026-06", 5000, monthly=100)]
        out = jeonse_ratio(sales, rents, min_pairs=2, min_region_samples=1)
        self.assertEqual(out["matched_pairs"], 0)
        self.assertIsNone(out["overall_pct"])

    def test_area_types_are_not_crossed(self):
        # 84㎡ 매매와 59㎡ 전세를 짝지으면 전세가율이 실제보다 낮게 나온다
        sales = [deal("2026-05", 100000, area=84.9), deal("2026-06", 100000, area=84.9)]
        rents = [rent("2026-05", 60000, area=59.9), rent("2026-06", 60000, area=59.9)]
        out = jeonse_ratio(sales, rents, min_pairs=2, min_region_samples=1)
        self.assertEqual(out["matched_pairs"], 0)

    def test_thin_samples_dropped(self):
        sales = [deal("2026-05", 100000)]              # 매매 1건뿐
        rents = [rent("2026-05", 60000), rent("2026-06", 60000)]
        out = jeonse_ratio(sales, rents, min_pairs=2, min_region_samples=1)
        self.assertEqual(out["matched_pairs"], 0)

    def test_region_needs_enough_complexes(self):
        sales = [deal("2026-05", 100000), deal("2026-06", 100000)]
        rents = [rent("2026-05", 60000), rent("2026-06", 60000)]
        out = jeonse_ratio(sales, rents, min_pairs=2, min_region_samples=5)
        self.assertEqual(out["matched_pairs"], 1)      # 짝은 지어졌지만
        self.assertEqual(out["regions"], [])           # 지역 대표값으로는 못 올린다

    def test_analyze_attaches_jeonse_when_rent_given(self):
        payload = {"meta": {}, "records": [deal("2026-05", 100000), deal("2026-06", 100000)]}
        rp = {"records": [rent("2026-05", 60000), rent("2026-06", 60000)]}
        out = analyze(payload, rent_payload=rp)
        self.assertIn("jeonse", out)
        self.assertEqual(out["meta"]["jeonse_record_count"], 2)

    def test_analyze_without_rent_has_no_jeonse(self):
        payload = {"meta": {}, "records": [deal("2026-05", 100000)]}
        self.assertNotIn("jeonse", analyze(payload))


class QuartileTest(unittest.TestCase):
    def test_quartiles_and_spread(self):
        rows = [rec("2026-06", p) for p in (1000, 2000, 3000, 4000, 5000)]
        s = summarize(rows)
        self.assertEqual(s["median_ppp"], 3000)
        self.assertEqual((s["p25_ppp"], s["p75_ppp"]), (1500, 4500))
        self.assertEqual(s["iqr_ratio_pct"], 100.0)     # (4500-1500)/3000

    def test_too_few_samples_have_no_quartiles(self):
        s = summarize([rec("2026-06", 1000), rec("2026-06", 2000)])
        self.assertIsNone(s["p25_ppp"])
        self.assertIsNone(s["iqr_ratio_pct"])
        self.assertEqual(s["median_ppp"], 1500)          # 중위값은 그대로 낸다


def fdeal(ym, amount, floor, apt="가나아파트", area=84.9, code="11680"):
    d = deal(ym, amount, apt=apt, area=area, code=code)
    d["floor"] = floor
    return d


class FloorPremiumTest(unittest.TestCase):
    """층 효과는 단지 x 타입 안에서 재야 한다. 전체 평균으로 재면 건축연차가 섞인다."""

    def test_deviation_measured_within_group(self):
        # 한 단지 안에서 저층만 싸다
        rows = ([fdeal("2026-06", 90000, f) for f in (1, 2, 3)]
                + [fdeal("2026-06", 100000, f) for f in (5, 6, 12)])
        out = floor_premium(rows, min_group=6)
        by = {b["bucket"]: b["premium_pct"] for b in out["buckets"]}
        self.assertEqual(out["groups_used"], 1)
        self.assertLess(by["1~3층"], 0)                  # 단지 중위 대비 저평가
        self.assertGreater(by["4~9층"], 0)

    def test_cheap_old_complex_does_not_create_fake_premium(self):
        # 저층만 있는 싼 단지 + 고층만 있는 비싼 단지. 전체로 보면 "고층이 비싸다"가
        # 되지만, 단지 안에서는 편차가 0이라 프리미엄이 잡히면 안 된다.
        rows = ([fdeal("2026-06", 50000, f, apt="싼단지") for f in (1, 2, 3, 1, 2, 3)]
                + [fdeal("2026-06", 200000, f, apt="비싼단지") for f in (20, 21, 22, 20, 21, 22)])
        out = floor_premium(rows, min_group=6)
        by = {b["bucket"]: b["premium_pct"] for b in out["buckets"]}
        self.assertEqual(by["1~3층"], 0.0)
        self.assertEqual(by["20층~"], 0.0)

    def test_thin_groups_skipped(self):
        rows = [fdeal("2026-06", 100000, 5), fdeal("2026-06", 100000, 6)]
        out = floor_premium(rows, min_group=6)
        self.assertEqual(out["groups_used"], 0)


class ComplexHistoryTest(unittest.TestCase):
    def test_only_requested_keys_returned_and_sorted(self):
        rows = ([deal("2026-06", 100000, apt="가", area=84.9)]
                + [deal("2026-05", 90000, apt="가", area=84.9)]
                + [deal("2026-06", 70000, apt="나", area=59.9)])
        out = complex_histories(rows, {("11680", "가", 84)})
        self.assertEqual(list(out), ["11680|가|84"])
        self.assertEqual([x["d"] for x in out["11680|가|84"]],
                         ["2026-05-15", "2026-06-15"])   # 오래된 것부터

    def test_truncates_to_recent_points(self):
        rows = [deal(f"2026-{m:02d}", 100000 + m, apt="가") for m in range(1, 13)]
        out = complex_histories(rows, {("11680", "가", 84)}, max_points=5)
        hist = out["11680|가|84"]
        self.assertEqual(len(hist), 5)
        self.assertEqual(hist[-1]["d"], "2026-12-15")    # 최근이 남는다


class RegionMonthlyTest(unittest.TestCase):
    """입체 지도의 시간 재생이 읽는 표. 월 순서에 맞춘 배열이 계약 조건이다."""

    def test_arrays_align_with_month_order_and_fill_gaps(self):
        months = ["2026-04", "2026-05", "2026-06"]
        rows = [rec("2026-04", 100), rec("2026-06", 200), rec("2026-06", 300)]
        out = region_monthly(rows, months, min_samples=1)
        self.assertEqual(out["months"], months)
        e = out["regions"]["11680"]
        self.assertEqual(e["count"], [1, 0, 2])          # 거래 없는 달도 자리를 지킨다
        self.assertEqual(e["ppp"], [100, None, 250])

    def test_thin_month_leaves_price_blank_but_keeps_count(self):
        # 두세 건짜리 중위값으로 지도 기둥이 솟으면 근거 없는 변동을 시장 변화처럼
        # 보여주게 된다. 건수는 남기되 단가만 비운다.
        months = ["2026-06"]
        out = region_monthly([rec("2026-06", 100), rec("2026-06", 900)], months,
                             min_samples=5)
        e = out["regions"]["11680"]
        self.assertEqual(e["count"], [2])
        self.assertIsNone(e["ppp"][0])

    def test_months_outside_window_are_ignored(self):
        out = region_monthly([rec("2025-01", 100), rec("2026-06", 200)],
                             ["2026-06"], min_samples=1)
        self.assertEqual(out["regions"]["11680"]["count"], [1])

    def test_each_region_gets_its_own_row(self):
        rows = [rec("2026-06", 100), rec("2026-06", 300, code="41135")]
        out = region_monthly(rows, ["2026-06"], min_samples=1)
        self.assertEqual(set(out["regions"]), {"11680", "41135"})

    def test_both_views_carry_their_own_series(self):
        # 지도에서 "중개거래만"을 켜도 재생이 같은 기준으로 돌아야 한다.
        rows = [dict(rec("2026-06", 100), deal_gbn="중개거래") for _ in range(3)]
        rows += [dict(rec("2026-06", 900), deal_gbn="직거래")]
        out = analyze({"meta": {}, "records": rows})
        self.assertIn("region_monthly", out)
        self.assertIn("region_monthly", out["broker"])
        self.assertEqual(out["region_monthly"]["regions"]["11680"]["count"], [4])
        self.assertEqual(out["broker"]["region_monthly"]["regions"]["11680"]["count"], [3])


class SettlementTest(unittest.TestCase):
    """등기완료율 - "최근 달은 잠정"을 규칙이 아니라 관측값으로 말하는 부분."""

    def _rows(self, ym, n, registered, days=70):
        out = []
        for i in range(n):
            r = rec(ym, 100)
            if i < registered:
                r["rgst_date"] = "2026-08-01"
                r["days_to_rgst"] = days
            out.append(r)
        return out

    def test_rate_is_share_of_registered(self):
        out = settlement_series(self._rows("2026-06", 100, 40), ["2026-06"], min_rows=10)
        m = out["months"][0]
        self.assertEqual((m["total"], m["registered"], m["rate_pct"]), (100, 40, 40.0))

    def test_thin_month_reports_no_rate(self):
        out = settlement_series(self._rows("2026-06", 5, 5), ["2026-06"], min_rows=30)
        self.assertIsNone(out["months"][0]["rate_pct"])

    def test_median_days_withheld_while_month_is_immature(self):
        # 완료율이 낮은 달의 소요일은 빨리 끝난 건만 보고 잰 값이라 늘 짧게 나온다.
        # 실측으로 완료율 3.6%인 달이 "중위 2일"이었다. 그대로 내면 오독을 부른다.
        out = settlement_series(self._rows("2026-08", 100, 4, days=2), ["2026-08"],
                                min_rows=1, days_min_rate=80.0)
        m = out["months"][0]
        self.assertEqual(m["rate_pct"], 4.0)
        self.assertTrue(m["days_biased"])
        self.assertIsNone(m["median_days"])

    def test_median_days_reported_once_month_is_settled(self):
        out = settlement_series(self._rows("2026-01", 100, 95, days=70), ["2026-01"],
                                min_rows=1)
        m = out["months"][0]
        self.assertFalse(m["days_biased"])
        self.assertEqual(m["median_days"], 70)

    def test_month_with_no_deals_is_still_a_row(self):
        out = settlement_series([], ["2026-05", "2026-06"], min_rows=1)
        self.assertEqual([m["ym"] for m in out["months"]], ["2026-05", "2026-06"])
        self.assertEqual(out["months"][0]["total"], 0)


class OutsideAgentTest(unittest.TestCase):
    """외지 중개 비중 - 원정 매수의 대리 지표."""

    def _rows(self, n, outside, code="11680"):
        out = []
        for i in range(n):
            r = rec("2026-06", 100, code=code)
            r["is_outside_agent"] = i < outside
            out.append(r)
        return out

    def test_share_counts_only_judged_rows(self):
        rows = self._rows(100, 20)
        # 중개사 소재지가 없는 건(직거래 포함)은 분모에서 빠져야 한다.
        for r in self._rows(100, 0):
            r["is_outside_agent"] = None
            rows.append(r)
        out = outside_agent_stats(rows, ["2026-06"], min_rows=10)
        self.assertEqual(out["overall_pct"], 20.0)
        self.assertEqual(out["judged"], 100)

    def test_thin_region_is_omitted_not_zeroed(self):
        # 판정 가능 건이 적으면 비율을 내지 않는다. 0% 로 두면 "외지가 없는 동네"로 읽힌다.
        out = outside_agent_stats(self._rows(5, 0), ["2026-06"], min_rows=200)
        self.assertIsNone(out["overall_pct"])
        self.assertEqual(out["regions"], [])

    def test_regions_sorted_high_first(self):
        rows = self._rows(100, 40) + self._rows(100, 5, code="41135")
        out = outside_agent_stats(rows, ["2026-06"], min_rows=10)
        self.assertEqual([r["outside_pct"] for r in out["regions"]], [40.0, 5.0])


class PartyTest(unittest.TestCase):
    def _rows(self, n, corp_sell=0, corp_buy=0):
        out = []
        for i in range(n):
            r = rec("2026-06", 100)
            r["seller"] = "법인" if i < corp_sell else "개인"
            r["buyer"] = "법인" if i < corp_buy else "개인"
            out.append(r)
        return out

    def test_seller_and_buyer_shares(self):
        out = party_stats(self._rows(100, corp_sell=3, corp_buy=1), ["2026-06"], min_rows=10)
        self.assertEqual(out["seller"]["법인"]["pct"], 3.0)
        self.assertEqual(out["buyer"]["법인"]["pct"], 1.0)

    def test_net_corp_sell_is_seller_minus_buyer(self):
        out = party_stats(self._rows(100, corp_sell=5, corp_buy=2), ["2026-06"], min_rows=10)
        self.assertEqual(out["regions"][0]["net_corp_sell_pct"], 3.0)

    def test_thin_month_reports_none(self):
        out = party_stats(self._rows(5, corp_sell=5), ["2026-06"], min_rows=200)
        self.assertIsNone(out["monthly"][0]["seller_corp_pct"])

    def test_missing_party_labelled_not_dropped(self):
        rows = self._rows(2)
        rows[0]["seller"] = None
        out = party_stats(rows, ["2026-06"], min_rows=1)
        self.assertIn("미상", out["seller"])


class WeeklyTest(unittest.TestCase):
    def test_groups_by_monday_of_contract_week(self):
        # 2026-06-03 은 수요일 -> 그 주 월요일은 2026-06-01
        rows = [deal("2026-06", 100000), deal("2026-06", 100000)]
        for r in rows:
            r["deal_date"] = "2026-06-03"
        out = weekly_series(rows, weeks=2)
        last = out["weeks"][-1]
        self.assertEqual(last["week"], "2026-06-01")
        self.assertEqual(last["count"], 2)

    def test_last_weeks_marked_provisional(self):
        rows = [dict(deal("2026-06", 100000), deal_date="2026-06-03")]
        out = weekly_series(rows, weeks=10)
        self.assertEqual(sum(1 for w in out["weeks"] if w["provisional"]), 5)
        self.assertTrue(out["weeks"][-1]["provisional"])
        self.assertFalse(out["weeks"][0]["provisional"])

    def test_anchor_aligns_axes_across_groups(self):
        # 시도별 시계열의 x축이 어긋나면 필터를 바꿀 때마다 축이 밀린다.
        early = [dict(deal("2026-05", 100000), deal_date="2026-05-06")]
        late = [dict(deal("2026-06", 100000), deal_date="2026-06-03")]
        anchor = week_anchor(early + late)
        a = weekly_series(early, weeks=8, anchor=anchor)
        b = weekly_series(late, weeks=8, anchor=anchor)
        self.assertEqual([w["week"] for w in a["weeks"]], [w["week"] for w in b["weeks"]])

    def test_empty_input_is_safe(self):
        self.assertEqual(weekly_series([], weeks=4)["weeks"], [])
        self.assertIsNone(week_anchor([]))


class AnomalyTest(unittest.TestCase):
    # 거래일을 못 박아 쓰는 테스트라, 등기지연(계약 후 stale_days=180일 경과) 조건이
    # 오늘 날짜가 흘러가면서 저절로 걸리면 안 된다 - rgst_date 를 명시해 "등기 완료"로
    # 고정한다(실제 그 조건을 검증하는 건 test_stale_registration_is_flagged 뿐이다).
    def _peer(self, ym, n, amount, apt="가"):
        return [deal(ym, amount, apt=apt, rgst_date=f"{ym}-20") for _ in range(n)]

    def test_needs_a_rare_anchor_signal(self):
        # 직거래+법인매도만 겹친 건은 흔해서(실측 2,350건) 목록에 올리지 않는다.
        rows = self._peer("2026-06", 6, 100000)
        odd = deal("2026-06", 100000, apt="가", gbn="직거래", rgst_date="2026-06-20")
        odd["seller"] = "법인"
        out = anomaly_flags(rows + [odd], ["2026-06"], min_peers=5)
        self.assertEqual(out["total"], 0)

    def test_deep_discount_with_direct_deal_is_listed(self):
        rows = self._peer("2026-06", 6, 100000)
        cheap = deal("2026-06", 50000, apt="가", gbn="직거래", rgst_date="2026-06-20")   # 중위 대비 -50%
        out = anomaly_flags(rows + [cheap], ["2026-06"], min_peers=5)
        self.assertEqual(out["total"], 1)
        self.assertEqual(sorted(out["rows"][0]["flags"]), ["시세괴리", "직거래"])
        self.assertEqual(out["rows"][0]["gap_pct"], -50.0)
        self.assertEqual(out["rows"][0]["lawd_cd"], "11680")   # 관심단지(lawd_cd|apt|area_type) 매칭용

    def test_small_discount_not_flagged(self):
        rows = self._peer("2026-06", 6, 100000)
        mild = deal("2026-06", 85000, apt="가", gbn="직거래", rgst_date="2026-06-20")    # -15%, 문턱 30% 미만
        self.assertEqual(anomaly_flags(rows + [mild], ["2026-06"], min_peers=5)["total"], 0)

    def test_peer_median_needs_enough_neighbours(self):
        # 이웃이 적으면 기준 자체가 그 몇 건에 좌우된다. 판정하지 않는다.
        rows = self._peer("2026-06", 2, 100000)
        cheap = deal("2026-06", 30000, apt="가", gbn="직거래", rgst_date="2026-06-20")
        self.assertEqual(anomaly_flags(rows + [cheap], ["2026-06"], min_peers=5)["total"], 0)

    def test_stale_registration_is_flagged(self):
        # 계약 후 stale_days(180일)가 지나도록 등기가 없으면(rgst_date 없음) 걸린다.
        # 날짜를 고정 문자열로 쓰면 이 테스트 자체가 세월이 지나 깨지므로, 오늘 기준
        # 상대 날짜로 "200일 전"을 계산한다 - 혼자뿐이라 이웃이 없어 시세 괴리 판정은 없다.
        stale_ym = (date.today() - timedelta(days=200)).strftime("%Y-%m")
        stale = deal(stale_ym, 100000, gbn="직거래")   # rgst_date 없음 = 미등기
        stale["seller"] = "법인"
        out = anomaly_flags([stale], [stale_ym], min_peers=5, recent_months=1, scan_months=1)
        self.assertEqual(out["total"], 1)
        self.assertEqual(sorted(out["rows"][0]["flags"]), ["등기지연", "법인매도", "직거래"])

    def test_fresh_unregistered_deal_not_flagged(self):
        # 계약한 지 얼마 안 됐으면(stale_days 미만) 등기가 아직 없어도 정상이다.
        # "오늘" 이 월 기준이라 날짜가 흘러도 항상 최근 계약으로 남는다.
        fresh_ym = date.today().strftime("%Y-%m")
        rows = self._peer(fresh_ym, 6, 100000)
        fresh = deal(fresh_ym, 100000, apt="가", gbn="직거래")   # rgst_date 없음, 그러나 최근 계약
        fresh["seller"] = "법인"
        out = anomaly_flags(rows + [fresh], [fresh_ym], min_peers=5)
        self.assertEqual(out["total"], 0)

    def test_old_deal_gets_no_price_verdict(self):
        """시세 기준 창(6개월) 밖의 거래는 괴리를 판정하지 않는다.

        그 사이 시장이 움직인 만큼이 통째로 "싸게 팔렸다"로 잡히기 때문이다.
        """
        months = [f"2025-{m:02d}" for m in range(7, 13)] + [f"2026-{m:02d}" for m in range(1, 7)]
        rows = self._peer("2026-06", 6, 100000)
        old = dict(deal("2025-07", 50000, apt="가", gbn="직거래"), seller="법인")
        out = anomaly_flags(rows + [old], months, recent_months=6, scan_months=12,
                            min_peers=5)
        listed = [r for r in out["rows"] if r["deal_date"].startswith("2025-07")]
        self.assertTrue(all(r["gap_pct"] is None for r in listed))

    def test_flag_counts_split_all_versus_shown(self):
        rows = self._peer("2026-06", 6, 100000)
        for i in range(3):
            rows.append(deal("2026-06", 40000, apt="가", gbn="직거래"))
        out = anomaly_flags(rows, ["2026-06"], min_peers=5, top_n=1)
        self.assertEqual(out["total"], 3)
        self.assertEqual(len(out["rows"]), 1)
        self.assertEqual(out["flag_counts"]["시세괴리"], 3)
        self.assertEqual(out["shown_flag_counts"]["시세괴리"], 1)

    def test_counts_split_by_region(self):
        # 시군구 2곳 비교 카드처럼 by_sido 보다 좁게(개별 시군구) 봐야 하는 화면용.
        gangnam = self._peer("2026-06", 6, 100000, apt="가")   # code 11680(기본)
        cheap_gangnam = deal("2026-06", 50000, apt="가", gbn="직거래", rgst_date="2026-06-20")
        bundang = [deal("2026-06", 100000, apt="나", code="41135",
                        rgst_date="2026-06-20") for _ in range(6)]
        cheap_bundang = deal("2026-06", 50000, apt="나", code="41135",
                             gbn="직거래", rgst_date="2026-06-20")
        out = anomaly_counts_by_region(gangnam + [cheap_gangnam] + bundang + [cheap_bundang],
                                       ["2026-06"], min_peers=5)
        self.assertEqual(out["11680"]["total"], 1)
        self.assertEqual(out["41135"]["total"], 1)
        self.assertEqual(out["11680"]["flag_counts"]["시세괴리"], 1)

    def test_analyze_carries_anomaly_counts_by_region(self):
        rows = self._peer("2026-06", 6, 100000, apt="가")
        out = analyze({"meta": {}, "records": rows})
        self.assertIn("by_region", out["anomalies"])
        self.assertIn("11680", out["anomalies"]["by_region"])


class NewFieldsInAnalyzeTest(unittest.TestCase):
    def test_analyze_carries_every_new_section(self):
        rows = [rec("2026-06", 100 + i) for i in range(40)]
        out = analyze({"meta": {}, "records": rows})
        for key in ("settlement", "outside_agent", "party", "weekly", "anomalies"):
            self.assertIn(key, out, f"{key} 가 빠졌다")
        self.assertIn("weekly", out["sido"][0], "시도별 주간 시계열이 빠졌다")

    def test_region_rows_carry_outside_share(self):
        rows = []
        for i in range(300):
            r = rec("2026-06", 100)
            r["is_outside_agent"] = i < 30
            rows.append(r)
        out = analyze({"meta": {}, "records": rows})
        row = out["regions"][0]
        self.assertEqual(row["outside_pct"], 10.0)
        self.assertEqual(row["outside_judged"], 300)


class MatchedIndexTest(unittest.TestCase):
    """구성 효과를 뺀 지수. 대시보드의 대표 숫자가 방향까지 틀릴 수 있어서 만든 것이다."""

    MONTHS = ["2026-01", "2026-02", "2026-03"]

    def _rows(self, ym, n, ppp, apt="가", code="11680"):
        return [dict(rec(ym, ppp, code=code), apt=apt, area_type=84) for _ in range(n)]

    def test_composition_does_not_move_the_index(self):
        """비싼 지역이 많이 거래된 달에도, 각 단지 값이 그대로면 지수는 그대로여야 한다.

        이게 이 지수의 존재 이유다. 실측에서 원지수는 15개월간 100 -> 75.4 로 떨어지는데
        매칭 지수는 100 -> 113.7 로 올랐다. 방향이 반대였다.
        """
        rows = []
        for ym in self.MONTHS:
            rows += self._rows(ym, 40, 9000, apt="비싼", code="11680")
            rows += self._rows(ym, 40, 3000, apt="싼", code="41135")
        # 2026-02 에만 비싼 단지가 쏟아진다 - 값은 그대로인데 구성만 바뀐다
        rows += self._rows("2026-02", 200, 9000, apt="비싼", code="11680")
        out = matched_index(rows, self.MONTHS, min_pairs=1)
        self.assertEqual([r["index"] for r in out["rows"]], [100.0, 100.0, 100.0])
        # 원지수는 그 달에 끌려 올라간다 - 이 차이를 보여주려는 것이다
        self.assertGreater(out["rows"][1]["raw_index"], 100)

    def test_real_price_move_is_captured(self):
        rows = (self._rows("2026-01", 40, 1000) + self._rows("2026-02", 40, 1100)
                + self._rows("2026-03", 40, 1210))
        out = matched_index(rows, self.MONTHS, min_pairs=1)
        self.assertAlmostEqual(out["rows"][1]["index"], 110.0, places=1)
        self.assertAlmostEqual(out["rows"][2]["index"], 121.0, places=1)

    def test_thin_month_holds_the_index_instead_of_inventing_one(self):
        # 수집 마지막 달은 하루치만 들어오기도 한다. 그 표본으로 지수를 움직이면 안 된다.
        rows = self._rows("2026-01", 400, 1000) + self._rows("2026-02", 400, 1000)
        rows += self._rows("2026-03", 2, 5000)          # 하루치, 값도 튄다
        out = matched_index(rows, self.MONTHS, min_pairs=1, min_month_share=0.3)
        last = out["rows"][-1]
        self.assertTrue(last["thin"])
        self.assertEqual(last["index"], out["rows"][-2]["index"])

    def test_pairs_need_both_months(self):
        # 한쪽 달에만 있는 단지는 비를 만들 수 없다
        rows = self._rows("2026-01", 30, 1000, apt="가") + self._rows("2026-02", 30, 2000, apt="나")
        out = matched_index(rows, self.MONTHS, min_pairs=1)
        self.assertEqual(out["rows"][1]["pairs"], 0)
        self.assertTrue(out["rows"][1]["thin"])

    def test_span_pct_reported_for_both(self):
        rows = (self._rows("2026-01", 40, 1000) + self._rows("2026-02", 40, 1200)
                + self._rows("2026-03", 40, 1200))
        out = matched_index(rows, self.MONTHS, min_pairs=1)
        self.assertAlmostEqual(out["span_pct"], 20.0, places=1)
        self.assertIsNotNone(out["raw_span_pct"])


class CancelAnalysisTest(unittest.TestCase):
    MONTHS = ["2026-05", "2026-06"]

    def _dead(self, ym, days, amount=100000, apt="가"):
        r = dict(deal(ym, amount, apt=apt), canceled=True)
        r["days_to_cancel"] = days
        return r

    def test_days_to_cancel_summary(self):
        rows = [self._dead("2026-06", d) for d in (5, 10, 20, 40, 100)]
        rows += [deal("2026-06", 100000) for _ in range(5)]
        out = cancel_analysis(rows, self.MONTHS, min_rows=1)
        self.assertEqual(out["canceled"], 5)
        self.assertEqual(out["median_days"], 20)
        self.assertEqual(out["within_30d_pct"], 60.0)

    def test_price_vs_live_median(self):
        # 정상 거래 5건이 10억, 해제 1건이 12억이면 +20%
        rows = [deal("2026-06", 100000, apt="가") for _ in range(5)]
        rows.append(self._dead("2026-06", 10, amount=120000, apt="가"))
        out = cancel_analysis(rows, self.MONTHS, min_rows=1)
        self.assertEqual(out["vs_live_median_pct"], 20.0)
        self.assertEqual(out["compared"], 1)

    def test_no_baseline_means_no_comparison(self):
        # 정상 거래가 3건 미만이면 기준을 세우지 않는다
        rows = [deal("2026-06", 100000, apt="가"), self._dead("2026-06", 10, apt="가")]
        out = cancel_analysis(rows, self.MONTHS, min_rows=1)
        self.assertEqual(out["compared"], 0)
        self.assertIsNone(out["vs_live_median_pct"])

    def test_missing_cancel_date_is_skipped_not_zeroed(self):
        r = dict(deal("2026-06", 100000), canceled=True)
        r["days_to_cancel"] = None
        out = cancel_analysis([r], self.MONTHS, min_rows=1)
        self.assertEqual(out["canceled"], 1)
        self.assertEqual(out["measured_days"], 0)
        self.assertIsNone(out["median_days"])


class UmdBreakdownTest(unittest.TestCase):
    def test_groups_by_region_and_sorts_by_price(self):
        rows = ([rec("2026-06", 9000, umd="압구정동") for _ in range(12)]
                + [rec("2026-06", 5000, umd="역삼동") for _ in range(12)])
        out = umd_breakdown(rows, min_deals=10)
        got = out["regions"]["11680"]
        self.assertEqual([r["umd"] for r in got], ["압구정동", "역삼동"])

    def test_thin_umd_excluded(self):
        rows = ([rec("2026-06", 9000, umd="많은동") for _ in range(12)]
                + [rec("2026-06", 9000, umd="적은동") for _ in range(3)])
        out = umd_breakdown(rows, min_deals=10)
        self.assertEqual([r["umd"] for r in out["regions"]["11680"]], ["많은동"])

    def test_blank_umd_dropped(self):
        rows = [rec("2026-06", 9000, umd="") for _ in range(12)]
        self.assertEqual(umd_breakdown(rows, min_deals=10)["regions"], {})

    def test_top_per_region_caps_the_list(self):
        rows = []
        for i in range(20):
            rows += [rec("2026-06", 1000 + i, umd=f"동{i}") for _ in range(10)]
        out = umd_breakdown(rows, min_deals=10, top_per_region=5)
        self.assertEqual(len(out["regions"]["11680"]), 5)


def rent_rec(ym, deposit, monthly=0, apt="가", code="11680", atype=84,
             ctype=None, pre_deposit=None, pre_monthly=0, use_rr=False):
    """전월세 정규화 레코드 흉내. hike_pct 는 fetch_apt_rents.normalize() 와 같은
    규칙(순수 전세끼리 갱신된 것만)으로 여기서 미리 계산해 둔다."""
    hike = None
    if ctype == "갱신" and pre_deposit and monthly == 0 and pre_monthly == 0:
        hike = round((deposit - pre_deposit) / pre_deposit * 100, 2)
    return {
        "lawd_cd": code, "region": "서울특별시 강남구" if code == "11680" else "경기도 성남시 분당구",
        "apt": apt, "area_type": atype, "deposit_manwon": deposit, "monthly_manwon": monthly,
        "is_jeonse": monthly == 0, "deal_ym": ym, "contract_type": ctype,
        "use_rr_right": use_rr, "pre_deposit_manwon": pre_deposit, "hike_pct": hike,
    }


class RenewalHikeTest(unittest.TestCase):
    """갱신 인상률 - contractType/preDeposit/useRRRight 를 처음 쓰는 부분."""

    MONTHS = ["2026-05", "2026-06"]

    def test_median_and_over_cap_share(self):
        rows = ([rent_rec("2026-06", 10500, ctype="갱신", pre_deposit=10000) for _ in range(20)]
                + [rent_rec("2026-06", 11000, ctype="갱신", pre_deposit=10000) for _ in range(20)])
        out = renewal_hike_stats(rows, self.MONTHS, min_rows=10, min_region_rows=10)
        self.assertEqual(out["overall"]["count"], 40)
        self.assertAlmostEqual(out["overall"]["median_pct"], 7.5, places=1)
        self.assertEqual(out["overall"]["over_cap_pct"], 50.0)   # 10% 짜리만 5% 초과

    def test_used_right_and_not_marked_are_split(self):
        rows = ([rent_rec("2026-06", 10500, ctype="갱신", pre_deposit=10000, use_rr=True)
                for _ in range(15)]
                + [rent_rec("2026-06", 12000, ctype="갱신", pre_deposit=10000, use_rr=False)
                  for _ in range(15)])
        out = renewal_hike_stats(rows, self.MONTHS, min_rows=10, min_region_rows=10)
        self.assertEqual(out["used_right"]["median_pct"], 5.0)
        self.assertEqual(out["used_right"]["over_cap_pct"], 0.0)
        self.assertEqual(out["not_marked"]["median_pct"], 20.0)
        self.assertEqual(out["not_marked"]["over_cap_pct"], 100.0)

    def test_mixed_monthly_rent_renewal_has_no_hike(self):
        # 월세가 섞인 갱신은 애초에 hike_pct 가 없다(rent_rec 헬퍼가 그대로 흉내낸다) -
        # 보증금만 보고 "인상"이라 부르면 안 되기 때문이다.
        rows = [rent_rec("2026-06", 15000, monthly=50, ctype="갱신",
                         pre_deposit=10000, pre_monthly=0) for _ in range(20)]
        out = renewal_hike_stats(rows, self.MONTHS, min_rows=5, min_region_rows=5)
        self.assertEqual(out["overall"]["count"], 0)

    def test_new_contracts_are_ignored(self):
        rows = [rent_rec("2026-06", 10000, ctype="신규") for _ in range(20)]
        out = renewal_hike_stats(rows, self.MONTHS, min_rows=5, min_region_rows=5)
        self.assertEqual(out["overall"]["count"], 0)

    def test_thin_month_reports_none_not_zero(self):
        rows = [rent_rec("2026-06", 10500, ctype="갱신", pre_deposit=10000) for _ in range(5)]
        out = renewal_hike_stats(rows, self.MONTHS, min_rows=30, min_region_rows=30)
        self.assertIsNone(out["overall"]["median_pct"])
        self.assertEqual(out["regions"], [])

    def test_regions_sorted_by_over_cap_descending(self):
        rows = ([rent_rec("2026-06", 12000, ctype="갱신", pre_deposit=10000, code="11680")
                for _ in range(15)]
                + [rent_rec("2026-06", 10200, ctype="갱신", pre_deposit=10000, code="41135")
                  for _ in range(15)])
        out = renewal_hike_stats(rows, self.MONTHS, min_rows=10, min_region_rows=10)
        self.assertEqual(out["regions"][0]["lawd_cd"], "11680")


class RentConversionTest(unittest.TestCase):
    """전월세전환율 - 전세 중위 보증금을 기준으로 월세를 환산한다."""

    MONTHS = ["2026-05", "2026-06"]

    def test_matches_known_formula(self):
        # 전세 기준 1억, 월세 보증금 4억에 월 250 -> (250*12)/(100000-40000)*100 = 5.0%
        rows = [rent_rec("2026-01", 100000) for _ in range(5)]
        rows += [rent_rec("2026-06", 40000, monthly=250) for _ in range(35)]
        out = rent_conversion_rate([], rows, self.MONTHS, min_jeonse=3, min_month_rows=10)
        self.assertEqual(out["overall"]["median_pct"], 5.0)

    def test_needs_enough_jeonse_peers(self):
        rows = [rent_rec("2026-01", 100000) for _ in range(2)]     # min_jeonse=3 미만
        rows += [rent_rec("2026-06", 4000, monthly=250) for _ in range(10)]
        out = rent_conversion_rate([], rows, self.MONTHS, min_jeonse=3, min_month_rows=5)
        self.assertEqual(out["matched"], 0)

    def test_deposit_above_jeonse_baseline_is_excluded(self):
        # 월세 보증금이 기준 전세가보다 크면 환산율이 발산하거나 음수가 된다 - 뺀다.
        rows = [rent_rec("2026-01", 100000) for _ in range(5)]
        rows += [rent_rec("2026-06", 150000, monthly=10) for _ in range(10)]
        out = rent_conversion_rate([], rows, self.MONTHS, min_jeonse=3, min_month_rows=5)
        self.assertEqual(out["matched"], 0)

    def test_different_complexes_do_not_mix(self):
        rows = [rent_rec("2026-01", 100000, apt="가") for _ in range(5)]
        rows += [rent_rec("2026-06", 4000, monthly=250, apt="가") for _ in range(15)]
        rows += [rent_rec("2026-06", 4000, monthly=250, apt="나") for _ in range(15)]  # 짝 없음
        out = rent_conversion_rate([], rows, self.MONTHS, min_jeonse=3, min_month_rows=10)
        self.assertEqual(out["matched"], 15)

    def test_monthly_series_aligns_with_input_months(self):
        rows = [rent_rec("2026-05", 100000) for _ in range(5)]
        rows += [rent_rec("2026-05", 4000, monthly=250) for _ in range(10)]
        out = rent_conversion_rate([], rows, self.MONTHS, min_jeonse=3, min_month_rows=5)
        self.assertEqual([m["ym"] for m in out["monthly"]], self.MONTHS)
        self.assertIsNotNone(out["monthly"][0]["median_pct"])
        self.assertIsNone(out["monthly"][1]["median_pct"])


class ComplexShardDongTest(unittest.TestCase):
    """동별 시세 편차 - aptDong 필드를 처음 쓰는 부분. complex_shards 의 4번째 열."""

    MONTHS = ["2026-06"]

    def _rows(self, ym, ppp, dong, n, apt="은마", area=84.0):
        return [dict(rec(ym, ppp, area=area), apt=apt, dong=dong) for _ in range(n)]

    def test_two_dongs_with_enough_samples_are_reported(self):
        rows = self._rows("2026-06", 9000, "101", 5) + self._rows("2026-06", 7000, "102", 5)
        shards = complex_shards(rows, self.MONTHS, min_dong_deals=5)
        row = next(r for r in shards["11680"]["rows"] if r[0] == "은마")
        dongs = {d: (ppp, cnt) for d, ppp, cnt in row[3]}
        self.assertEqual(dongs["101"], (9000, 5))
        self.assertEqual(dongs["102"], (7000, 5))

    def test_sorted_high_to_low(self):
        rows = (self._rows("2026-06", 7000, "102", 5) + self._rows("2026-06", 9000, "101", 5)
                + self._rows("2026-06", 8000, "103", 5))
        shards = complex_shards(rows, self.MONTHS, min_dong_deals=5)
        row = next(r for r in shards["11680"]["rows"] if r[0] == "은마")
        self.assertEqual([d for d, _, _ in row[3]], ["101", "103", "102"])

    def test_single_dong_is_not_a_spread(self):
        # 동이 하나뿐이면 "편차"라는 말 자체가 성립하지 않는다.
        rows = self._rows("2026-06", 9000, "101", 20)
        shards = complex_shards(rows, self.MONTHS, min_dong_deals=5)
        row = next(r for r in shards["11680"]["rows"] if r[0] == "은마")
        self.assertEqual(row[3], [])

    def test_thin_dong_excluded_but_others_kept(self):
        rows = (self._rows("2026-06", 9000, "101", 8) + self._rows("2026-06", 7000, "102", 8)
                + self._rows("2026-06", 20000, "103", 2))    # 동당 5건 미만
        shards = complex_shards(rows, self.MONTHS, min_dong_deals=5)
        row = next(r for r in shards["11680"]["rows"] if r[0] == "은마")
        self.assertEqual({d for d, _, _ in row[3]}, {"101", "102"})

    def test_missing_dong_field_does_not_crash(self):
        rows = [dict(rec("2026-06", 9000), apt="가") for _ in range(10)]   # dong 없음
        shards = complex_shards(rows, self.MONTHS, min_dong_deals=5)
        row = next(r for r in shards["11680"]["rows"] if r[0] == "가")
        self.assertEqual(row[3], [])

    def test_points_and_dongs_share_the_same_row(self):
        # 궤적(points)과 편차(dongs)가 [단지, 타입, points, dongs] 한 행에 같이 실려야
        # 프런트에서 한 번의 조회로 둘 다 얻는다.
        rows = self._rows("2026-06", 9000, "101", 5) + self._rows("2026-06", 7000, "102", 5)
        shards = complex_shards(rows, self.MONTHS, min_dong_deals=5)
        row = next(r for r in shards["11680"]["rows"] if r[0] == "은마")
        self.assertEqual(shards["11680"]["columns"],
                          ["apt", "area_type", "points", "dongs", "gap_dates", "anomaly_dates"])
        self.assertTrue(len(row[2]) >= 1)     # points 도 여전히 채워진다
        self.assertTrue(len(row[3]) == 2)


class ComplexShardGapInvestmentTest(unittest.TestCase):
    """complex_shards 의 5번째 열(gap_dates) - 관심단지 하나로 좁힌 갭투자 신호.
    규칙 자체는 gap_investment_ratio() 와 같다(매매 전후 window_days 안에 같은 층 전세)."""

    MONTHS = ["2026-06"]

    def test_matched_sale_date_is_recorded(self):
        sale = sale_at("2026-06-10", 100000, floor=5)
        rents = [rent_at("2026-06-20", 40000, floor=5)]   # 매매 10일 뒤, window(45일) 안
        shards = complex_shards([sale], self.MONTHS, rent_records=rents)
        row = next(r for r in shards["11680"]["rows"] if r[0] == "가나아파트")
        self.assertEqual(row[4], ["2026-06-10"])

    def test_no_rent_records_gives_empty_gap_dates(self):
        sale = sale_at("2026-06-10", 100000, floor=5)
        shards = complex_shards([sale], self.MONTHS)   # rent_records 생략
        row = next(r for r in shards["11680"]["rows"] if r[0] == "가나아파트")
        self.assertEqual(row[4], [])

    def test_floor_mismatch_not_recorded(self):
        sale = sale_at("2026-06-10", 100000, floor=5)
        rents = [rent_at("2026-06-15", 40000, floor=9)]   # 다른 층
        shards = complex_shards([sale], self.MONTHS, rent_records=rents)
        row = next(r for r in shards["11680"]["rows"] if r[0] == "가나아파트")
        self.assertEqual(row[4], [])

    def test_outside_window_not_recorded(self):
        sale = sale_at("2026-06-01", 100000, floor=5)
        rents = [rent_at("2026-07-20", 40000, floor=5)]   # 49일 뒤 - window(45) 밖
        shards = complex_shards([sale], self.MONTHS, rent_records=rents, gap_window_days=45)
        row = next(r for r in shards["11680"]["rows"] if r[0] == "가나아파트")
        self.assertEqual(row[4], [])

    def test_capped_at_five_most_recent_dates(self):
        sales = [sale_at(f"2026-06-{d:02d}", 100000, floor=5) for d in range(1, 8)]
        rents = [rent_at(f"2026-06-{d:02d}", 40000, floor=5) for d in range(1, 8)]
        shards = complex_shards(sales, self.MONTHS, rent_records=rents)
        row = next(r for r in shards["11680"]["rows"] if r[0] == "가나아파트")
        self.assertEqual(row[4], [f"2026-06-{d:02d}" for d in range(3, 8)])


class ComplexShardAnomalyTest(unittest.TestCase):
    """complex_shards 의 6번째 열(anomaly_dates) - 관심단지 하나로 좁힌 "확인 필요
    거래" 신호. 규칙은 anomaly_flags() 와 같다(시세괴리·직거래·법인매도·등기지연).
    anomaly_flags() 자신은 top_n 으로 전체 상위만 추리므로, 신호가 약한 지역의
    관심단지는 거기 안 걸릴 수 있어 단지 단위로 다시 판정해야 한다."""

    MONTHS = ["2026-06"]

    def test_deep_discount_with_direct_deal_is_recorded(self):
        # 날짜만으론 "왜 걸렸는지" 화면에서 다시 알 길이 없어 겹친 신호도 같이 싣는다.
        normal = [deal("2026-06", 100000, rgst_date="2026-06-20") for _ in range(5)]
        cheap = deal("2026-06", 50000, gbn="직거래", rgst_date="2026-06-20")   # -50%
        shards = complex_shards(normal + [cheap], self.MONTHS)
        row = next(r for r in shards["11680"]["rows"] if r[0] == "가나아파트")
        self.assertEqual(row[5], [["2026-06-15", ["시세괴리", "직거래"]]])

    def test_small_discount_not_recorded(self):
        normal = [deal("2026-06", 100000, rgst_date="2026-06-20") for _ in range(5)]
        mild = deal("2026-06", 85000, gbn="직거래", rgst_date="2026-06-20")    # -15%, 문턱 미만
        shards = complex_shards(normal + [mild], self.MONTHS)
        row = next(r for r in shards["11680"]["rows"] if r[0] == "가나아파트")
        self.assertEqual(row[5], [])

    def test_direct_deal_plus_corporate_seller_alone_not_recorded(self):
        # 직거래+법인매도만 겹친 건은 anomaly_flags() 와 똑같이 닻 신호가 없어 빠진다.
        normal = [deal("2026-06", 100000, rgst_date="2026-06-20") for _ in range(5)]
        odd = deal("2026-06", 100000, gbn="직거래", rgst_date="2026-06-20")
        odd["seller"] = "법인"
        shards = complex_shards(normal + [odd], self.MONTHS)
        row = next(r for r in shards["11680"]["rows"] if r[0] == "가나아파트")
        self.assertEqual(row[5], [])

    def test_capped_at_five_most_recent_anomaly_dates(self):
        # 기준 중위가 싼 쪽으로 쏠리지 않게 정상 거래를 충분히 둔다.
        normal = [deal("2026-06", 100000, rgst_date="2026-06-20") for _ in range(15)]
        cheap = []
        for day in range(1, 8):
            d = deal("2026-06", 50000, gbn="직거래", rgst_date="2026-06-20")
            d["deal_date"] = f"2026-06-{day:02d}"
            cheap.append(d)
        shards = complex_shards(normal + cheap, self.MONTHS)
        row = next(r for r in shards["11680"]["rows"] if r[0] == "가나아파트")
        self.assertEqual(row[5], [[f"2026-06-{d:02d}", ["시세괴리", "직거래"]] for d in range(3, 8)])


class RentAnalyticsInAnalyzeTest(unittest.TestCase):
    def test_analyze_carries_renewal_and_conversion_when_rent_given(self):
        sale = [rec("2026-06", 5000) for _ in range(20)]
        rent = ([rent_rec("2026-06", 10500, ctype="갱신", pre_deposit=10000) for _ in range(10)]
                + [rent_rec("2026-01", 100000) for _ in range(5)]
                + [rent_rec("2026-06", 4000, monthly=250) for _ in range(10)])
        out = analyze({"meta": {}, "records": sale},
                      rent_payload={"records": rent})
        self.assertIn("renewal_hike", out)
        self.assertIn("rent_conversion", out)

    def test_absent_without_rent_payload(self):
        out = analyze({"meta": {}, "records": [rec("2026-06", 5000)]})
        self.assertNotIn("renewal_hike", out)
        self.assertNotIn("rent_conversion", out)


SIDO_REGION = {
    "서울특별시": ("11680", "서울특별시 강남구"),
    "인천광역시": ("28200", "인천광역시 남동구"),
    "경기도": ("41135", "경기도 성남시 분당구"),
}


def sido_deal(ym, amount, sido, apt="가나아파트", area=84.9, gbn="중개거래", floor=5, canceled=False):
    code, region = SIDO_REGION[sido]
    ppp = round(amount / (area / PYEONG))
    return {
        "lawd_cd": code, "region": region, "umd": "역삼동", "apt": apt, "area_m2": area,
        "amount_manwon": amount, "deal_ym": ym, "deal_date": f"{ym}-15",
        "price_per_pyeong": ppp, "price_per_m2": round(amount / area, 2),
        "canceled": canceled, "floor": floor, "area_type": int(area),
        "deal_gbn": gbn, "is_broker": gbn != "직거래",
    }


def sido_rent(ym, deposit, sido, monthly=0, apt="가나아파트", atype=84):
    code, region = SIDO_REGION[sido]
    return {
        "lawd_cd": code, "region": region, "apt": apt, "area_type": atype,
        "deposit_manwon": deposit, "monthly_manwon": monthly, "is_jeonse": monthly == 0,
        "deal_ym": ym, "contract_type": None, "use_rr_right": False,
        "pre_deposit_manwon": None, "hike_pct": None,
    }


class SidoSplitTest(unittest.TestCase):
    def test_splits_by_leading_sido_token(self):
        recs = [sido_deal("2026-06", 100000, "서울특별시"),
                sido_deal("2026-06", 90000, "인천광역시"),
                sido_deal("2026-06", 80000, "경기도"),
                {**sido_deal("2026-06", 70000, "서울특별시"), "region": "세종특별자치시 어딘가"}]
        out = _sido_split(recs)
        self.assertEqual(len(out["서울특별시"]), 1)
        self.assertEqual(len(out["인천광역시"]), 1)
        self.assertEqual(len(out["경기도"]), 1)
        # 수도권 3개 시도가 아닌 레코드는 어느 쪽에도 담기지 않는다(버려지는 게 맞다 -
        # sido 탭 자체가 수도권 3개뿐이라 집계에 넣을 곳이 없다).
        self.assertEqual(sum(len(v) for v in out.values()), 3)

    def test_empty_input(self):
        out = _sido_split([])
        self.assertEqual(out, {"서울특별시": [], "인천광역시": [], "경기도": []})


class AnalyzeBySidoTest(unittest.TestCase):
    """개요 탭에서 시도 칩을 누르면 카드 숫자도 그 시도만 반영해야 한다.

    analyze() 가 sido 별로 같은 집계 함수를 다시 돌려 "by_sido" 를 붙였는지 확인한다.
    개별 지표의 통계 로직 자체는 각자의 전용 테스트(RenewalHikeTest 등)가 이미
    지키고 있으므로, 여기서는 (1) 값이 실제로 그 시도만으로 다시 계산됐는지와
    (2) 13개 지표 모두 배선이 빠짐없이 됐는지만 본다.
    """

    def _payload(self):
        sale = ([sido_deal("2026-06", 100000 + i * 100, "서울특별시") for i in range(20)]
                + [sido_deal("2026-06", 80000 + i * 100, "경기도") for i in range(15)]
                + [sido_deal("2026-06", 60000 + i * 100, "인천광역시") for i in range(8)]
                + [sido_deal("2026-05", 100000, "서울특별시", canceled=True)])
        rent = ([sido_rent("2026-06", 30000 + i * 100, "서울특별시") for i in range(10)]
                + [sido_rent("2026-06", 20000 + i * 100, "경기도") for i in range(6)])
        return {"meta": {}, "records": sale}, {"records": rent}

    def test_area_distribution_by_sido_is_scoped_to_that_sido(self):
        payload, _ = self._payload()
        result = analyze(payload)
        ad = result["area_distribution"]
        self.assertEqual(sum(b["count"] for b in ad["buckets"]), 43)   # 20+15+8, 해제건 제외
        seoul = sum(b["count"] for b in ad["by_sido"]["서울특별시"])
        self.assertEqual(seoul, 20)
        self.assertLess(seoul, sum(b["count"] for b in ad["buckets"]))  # 전체 복사본이 아니다
        self.assertEqual(set(ad["by_sido"]), {"서울특별시", "인천광역시", "경기도"})

    def test_deal_type_by_sido_is_scoped_to_that_sido(self):
        payload, _ = self._payload()
        result = analyze(payload)
        gg = result["deal_type"]["by_sido"]["경기도"]
        self.assertEqual(gg["broker"]["count"] + gg["direct"]["count"], 15)

    def test_all_thirteen_metrics_carry_by_sido(self):
        payload, rent_payload = self._payload()
        result = analyze(payload, rent_payload=rent_payload)
        sale_keys = ["area_distribution", "deal_type", "settlement", "party", "anomalies",
                     "matched_index", "cancels", "rebuild", "record_highs", "floor_premium"]
        for key in sale_keys:
            self.assertIn("by_sido", result[key], key)
            self.assertTrue(set(result[key]["by_sido"]) <= {"서울특별시", "인천광역시", "경기도"}, key)
            # 표본이 있던 세 시도는 모두 채워진다(내부 최소표본 미달로 통계값이 null이
            # 되는 것과, by_sido 자체가 안 채워지는 것은 다른 문제다).
            self.assertEqual(set(result[key]["by_sido"]),
                              {"서울특별시", "인천광역시", "경기도"}, key)

        rent_keys = ["jeonse", "renewal_hike", "rent_conversion"]
        for key in rent_keys:
            self.assertIn("by_sido", result[key], key)
            # 인천은 전월세 표본을 안 줬으니 by_sido 에 들어갈 수 없다.
            self.assertNotIn("인천광역시", result[key]["by_sido"], key)
            self.assertIn("서울특별시", result[key]["by_sido"], key)
            self.assertIn("경기도", result[key]["by_sido"], key)

    def test_rent_metrics_absent_by_sido_without_rent_payload(self):
        payload, _ = self._payload()
        result = analyze(payload)
        self.assertNotIn("jeonse", result)
        self.assertNotIn("renewal_hike", result)
        self.assertNotIn("rent_conversion", result)


class ComplexHistoryUnionAcrossSidoTest(unittest.TestCase):
    """신고가 표의 행을 펼치면 거래 궤적이 뜬다. 전체 보기에서 top_n 에 못 든 단지도
    특정 시도로 좁혀 보면 그 시도 안에서는 상위권에 들 수 있다 - 그 행의 키도
    complex_history 에 실려 있어야 펼치기가 "이력 없음"으로 깨지지 않는다."""

    def test_every_sido_variant_high_low_key_has_history(self):
        months = ["2026-03", "2026-04", "2026-05", "2026-06"]
        # 인천에 신고가를 하나 심는다(4건 거래, 마지막 달에 이전 최고가 경신).
        incheon_high = [sido_deal("2026-03", 90000, "인천광역시", apt="한들아파트"),
                         sido_deal("2026-04", 92000, "인천광역시", apt="한들아파트"),
                         sido_deal("2026-05", 91000, "인천광역시", apt="한들아파트"),
                         sido_deal("2026-06", 95000, "인천광역시", apt="한들아파트")]
        filler = [sido_deal(m, 100000, "서울특별시", apt=f"채움{i}") for i, m in enumerate(months)]
        payload = {"meta": {}, "records": incheon_high + filler}
        result = analyze(payload)

        all_rh = [result["record_highs"]] + list(result["record_highs"]["by_sido"].values())
        code_by_region = {r["region"]: r["lawd_cd"] for r in payload["records"]}
        missing = []
        for one in all_rh:
            for r in one["highs"] + one["lows"]:
                key = f"{code_by_region[r['region']]}|{r['apt']}|{r['area_type']}"
                if key not in result["complex_history"]:
                    missing.append(key)
        self.assertEqual(missing, [])
        # 인천 조각에는 실제로 신고가가 하나 잡혀 있어야 이 테스트 자체가 의미가 있다.
        self.assertGreaterEqual(result["record_highs"]["by_sido"]["인천광역시"]["high_count"], 1)


class AreaPremiumTrendTest(unittest.TestCase):
    """대형/소형 평형 간 평당가 격차(프리미엄)가 월별로 어떻게 움직이는지."""

    def test_premium_relative_to_base_bucket(self):
        rows = ([deal("2026-06", 60000, area=50) for _ in range(25)]      # ~60㎡ (기준)
                + [deal("2026-06", 150000, area=140) for _ in range(25)])  # 135㎡~
        out = area_premium_trend(rows, ["2026-06"], min_month_rows=20)
        buckets = out["monthly"][0]["buckets"]
        base, top = buckets["~60㎡"], buckets["135㎡~"]
        self.assertIsNotNone(base["median_ppp"])
        self.assertEqual(base["premium_pct"], 0.0)     # 기준 구간 자신과의 프리미엄은 0
        expected = round((top["median_ppp"] - base["median_ppp"]) / base["median_ppp"] * 100, 1)
        self.assertEqual(top["premium_pct"], expected)

    def test_thin_bucket_reports_none_not_zero(self):
        rows = [deal("2026-06", 60000, area=50) for _ in range(5)]        # min_month_rows=20 미달
        out = area_premium_trend(rows, ["2026-06"], min_month_rows=20)
        b = out["monthly"][0]["buckets"]["~60㎡"]
        self.assertIsNone(b["median_ppp"])
        self.assertIsNone(b["premium_pct"])
        self.assertEqual(b["count"], 5)

    def test_analyze_attaches_area_premium(self):
        payload = {"meta": {}, "records": [deal("2026-06", 100000) for _ in range(5)]}
        out = analyze(payload)
        self.assertIn("area_premium", out)
        self.assertIn("by_sido", out["area_premium"])


def sale_age(ym, amount, build_year, apt="가나아파트", area=84.9, code="11680"):
    d = deal(ym, amount, apt=apt, area=area, code=code)
    d["build_year"] = build_year
    return d


class JeonseRatioByAgeTest(unittest.TestCase):
    """건축연령대별 전세가율 - jeonse_ratio() 와 같은 짝짓기 규칙을 연식으로 다시 묶는다."""

    def test_buckets_by_building_age(self):
        sales_new = [sale_age("2026-06", 100000, 2024, apt="새아파트") for _ in range(2)]   # age=2
        rents_new = [rent("2026-06", 40000, apt="새아파트") for _ in range(2)]
        sales_old = [sale_age("2026-06", 100000, 1990, apt="오래된아파트") for _ in range(2)]  # age=36
        rents_old = [rent("2026-06", 70000, apt="오래된아파트") for _ in range(2)]
        out = jeonse_ratio_by_age(sales_new + sales_old, rents_new + rents_old,
                                  this_year=2026, min_pairs=2, min_bucket_samples=1)
        buckets = {b["bucket"]: b for b in out["buckets"]}
        self.assertEqual(buckets["0~5년"]["jeonse_ratio_pct"], 40.0)
        self.assertEqual(buckets["30~40년"]["jeonse_ratio_pct"], 70.0)
        self.assertEqual(out["matched_pairs"], 2)

    def test_min_bucket_samples_gate(self):
        out = jeonse_ratio_by_age([sale_age("2026-06", 100000, 2024)], [rent("2026-06", 40000)],
                                  this_year=2026, min_pairs=1, min_bucket_samples=5)
        b = {b["bucket"]: b for b in out["buckets"]}["0~5년"]
        self.assertIsNone(b["jeonse_ratio_pct"])
        self.assertEqual(b["count"], 1)

    def test_missing_build_year_excluded(self):
        out = jeonse_ratio_by_age([deal("2026-06", 100000)], [rent("2026-06", 40000)],
                                  this_year=2026, min_pairs=1, min_bucket_samples=1)
        self.assertEqual(out["matched_pairs"], 0)

    def test_analyze_attaches_jeonse_by_age_only_with_rent(self):
        payload = {"meta": {}, "records": [sale_age("2026-06", 100000, 2024)]}
        rp = {"records": [rent("2026-06", 40000)]}
        out = analyze(payload, rent_payload=rp)
        self.assertIn("jeonse_by_age", out)
        self.assertNotIn("jeonse_by_age", analyze(payload))


class RebuildPremiumTest(unittest.TestCase):
    """재건축 기대 - 연식(this_year 기준 나이)이 올라가는 같은 법정동 안에서, 노후
    단지가 신축 기준선보다 얼마나 비싼지. this_year 를 못 박아 쓴다 - 안 박으면
    date.today().year 로 떨어지는데(등기지연과 같은 패턴), 이 함수는 여태 테스트가
    하나도 없어서 연도가 바뀌는 순간 조용히 깨질 수 있었다."""

    def test_old_complex_priced_above_new_baseline(self):
        new1 = sale_age("2026-06", 100000, 2020, apt="새1")   # age 6, ppp 3894
        new2 = sale_age("2026-06", 110000, 2015, apt="새2")   # age 11, ppp 4283
        old = sale_age("2026-06", 150000, 1990, apt="헌1")    # age 36, ppp 5841
        out = rebuild_premium([new1, new2, old], ["2026-06"],
                              this_year=2026, min_deals=1, min_complexes=1, min_base=1)
        self.assertEqual(out["total"], 1)
        row = out["rows"][0]
        self.assertEqual(row["apt"], "헌1")
        self.assertEqual(row["age"], 36)
        self.assertEqual(row["base_ppp"], 4088)
        self.assertEqual(row["premium_pct"], 42.9)

    def test_umd_with_only_old_complexes_has_no_baseline(self):
        # 동 전체가 노후면 기준선 자체가 없다 - 지어내지 않고 건너뛴다.
        old1 = sale_age("2026-06", 150000, 1990, apt="헌1")
        old2 = sale_age("2026-06", 150000, 1988, apt="헌2")
        out = rebuild_premium([old1, old2], ["2026-06"], this_year=2026,
                              min_deals=1, min_complexes=1, min_base=1)
        self.assertEqual(out["total"], 0)
        self.assertEqual(out["skipped_no_base"], 1)

    def test_this_year_pin_keeps_age_stable_regardless_of_wall_clock(self):
        # this_year 를 안 주면 date.today().year 로 떨어진다 - 등기지연과 같은
        # 패턴이라, 콜러가 명시적으로 고정할 수 있다는 것만 확인해둔다.
        unit = sale_age("2026-06", 100000, 2000)
        out = rebuild_premium([unit], ["2026-06"], this_year=2050, min_deals=1)
        self.assertEqual(out["this_year"], 2050)


def sale_at(date_str, amount, floor, apt="가나아파트", area=84.9, code="11680"):
    d = deal(date_str[:7], amount, apt=apt, area=area, code=code)
    d["floor"] = floor
    d["deal_date"] = date_str
    return d


def rent_at(date_str, deposit, floor, apt="가나아파트", area=84.9, monthly=0, code="11680"):
    r = rent(date_str[:7], deposit, apt=apt, area=area, monthly=monthly, code=code)
    r["floor"] = floor
    r["deal_date"] = date_str
    return r


class GapInvestmentRatioTest(unittest.TestCase):
    """갭투자 비율 - 매매 계약 전후로 같은 단지x타입x층에 새 전세 계약이 있는지."""

    MONTHS = ["2026-06"]

    def test_matched_within_window(self):
        near = sale_at("2026-06-10", 100000, floor=5)
        other_floor = [sale_at("2026-06-10", 100000, floor=9) for _ in range(9)]
        rents = [rent_at("2026-06-20", 40000, floor=5)]     # 매매 10일 뒤, window(45일) 안
        out = gap_investment_ratio([near] + other_floor, rents, self.MONTHS,
                                   window_days=45, min_month_rows=1, min_region_rows=1)
        self.assertEqual(out["eligible"], 10)
        self.assertEqual(out["matched"], 1)
        self.assertEqual(out["overall_pct"], 10.0)

    def test_outside_window_not_matched(self):
        sales = [sale_at("2026-06-01", 100000, floor=5) for _ in range(5)]
        far_rent = [rent_at("2026-07-20", 40000, floor=5)]   # 49일 뒤 - window(45) 밖
        out = gap_investment_ratio(sales, far_rent, self.MONTHS,
                                   window_days=45, min_month_rows=1, min_region_rows=1)
        self.assertEqual(out["matched"], 0)

    def test_floor_mismatch_not_matched(self):
        sales = [sale_at("2026-06-10", 100000, floor=5) for _ in range(5)]
        rents = [rent_at("2026-06-15", 40000, floor=9) for _ in range(5)]   # 다른 층
        out = gap_investment_ratio(sales, rents, self.MONTHS,
                                   window_days=45, min_month_rows=1, min_region_rows=1)
        self.assertEqual(out["matched"], 0)

    def test_missing_floor_excluded_from_eligible(self):
        sale_no_floor = sale_at("2026-06-10", 100000, floor=5)
        sale_no_floor["floor"] = None
        out = gap_investment_ratio([sale_no_floor], [], self.MONTHS,
                                   min_month_rows=1, min_region_rows=1)
        self.assertEqual(out["eligible"], 0)

    def test_monthly_pct_gated_by_min_rows(self):
        sales = [sale_at("2026-06-10", 100000, floor=5) for _ in range(5)]
        rents = [rent_at("2026-06-15", 40000, floor=5) for _ in range(5)]
        out = gap_investment_ratio(sales, rents, self.MONTHS, min_month_rows=10, min_region_rows=1)
        self.assertIsNone(out["monthly"][0]["pct"])
        self.assertEqual(out["monthly"][0]["count"], 5)

    def test_analyze_attaches_gap_investment_only_with_rent(self):
        payload = {"meta": {}, "records": [sale_at("2026-06-10", 100000, floor=5)]}
        rp = {"records": [rent_at("2026-06-15", 40000, floor=5)]}
        out = analyze(payload, rent_payload=rp)
        self.assertIn("gap_investment", out)
        self.assertNotIn("gap_investment", analyze(payload))


GUMDAN_CODE, GUMDAN_REGION = "28290", "인천광역시 검단구"


def gumdan_deal(ym, amount, umd, apt="가나아파트", area=84.9, gbn="중개거래", floor=5):
    ppp = round(amount / (area / PYEONG))
    return {
        "lawd_cd": GUMDAN_CODE, "region": GUMDAN_REGION, "umd": umd, "apt": apt,
        "area_m2": area, "amount_manwon": amount, "deal_ym": ym, "deal_date": f"{ym}-15",
        "price_per_pyeong": ppp, "price_per_m2": round(amount / area, 2),
        "canceled": False, "floor": floor, "area_type": int(area),
        "deal_gbn": gbn, "is_broker": gbn != "직거래",
    }


def gumdan_rent(ym, deposit, umd, monthly=0, apt="가나아파트", atype=84):
    return {
        "lawd_cd": GUMDAN_CODE, "region": GUMDAN_REGION, "umd": umd, "apt": apt,
        "area_type": atype, "deposit_manwon": deposit, "monthly_manwon": monthly,
        "is_jeonse": monthly == 0, "deal_ym": ym, "contract_type": None,
        "use_rr_right": False, "pre_deposit_manwon": None, "hike_pct": None,
    }


class SpecialAreaSplitTest(unittest.TestCase):
    """검단신도시 = 검단구 안에서도 신도시 핵심 법정동(당하·원당·마전·불로동)만이다.
    같은 구의 옛 서구 외곽 마을(왕길동 등)은 걸러져야 한다."""

    def test_keeps_only_listed_umds_in_the_right_lawd_cd(self):
        recs = [gumdan_deal("2026-06", 100000, "당하동"),
                gumdan_deal("2026-06", 100000, "원당동"),
                gumdan_deal("2026-06", 100000, "왕길동"),   # 같은 구지만 신도시 핵심이 아니다
                sido_deal("2026-06", 100000, "인천광역시")]  # 아예 다른 시군구(남동구)
        out = _special_area_split(recs)
        self.assertIn("검단신도시", out)   # 등록된 택지지구 전부가 키로 나온다(빈 것도 포함)
        self.assertEqual(len(out["검단신도시"]), 2)
        self.assertEqual({r["umd"] for r in out["검단신도시"]}, {"당하동", "원당동"})

    def test_empty_when_no_matching_records(self):
        out = _special_area_split([sido_deal("2026-06", 100000, "서울특별시")])
        self.assertEqual(out["검단신도시"], [])

    def test_merges_across_multiple_sigungu_for_a_multi_region_area(self):
        # 위례신도시는 성남시 수정구·하남시·송파구 세 시군구에 걸쳐 있다 - 각 시군구의
        # 위례 법정동 거래가 전부 "위례신도시" 한 조각으로 합쳐져야 한다.
        recs = [
            {"lawd_cd": "41131", "region": "경기도 성남시 수정구", "umd": "창곡동"},
            {"lawd_cd": "41131", "region": "경기도 성남시 수정구", "umd": "신흥동"},  # 위례 아님
            {"lawd_cd": "41450", "region": "경기도 하남시", "umd": "학암동"},
            {"lawd_cd": "11710", "region": "서울특별시 송파구", "umd": "장지동"},
            {"lawd_cd": "11710", "region": "서울특별시 송파구", "umd": "잠실동"},     # 위례 아님
        ]
        out = _special_area_split(recs)
        self.assertEqual(len(out["위례신도시"]), 3)
        self.assertEqual({(r["lawd_cd"], r["umd"]) for r in out["위례신도시"]},
                         {("41131", "창곡동"), ("41450", "학암동"), ("11710", "장지동")})


class SpecialAreaAnalyzeTest(unittest.TestCase):
    """analyze() 가 검단신도시를 시도 필터와 같은 자리(result["sido"])에 끼워 넣고,
    by_sido 가 걸리는 지표 전반에 "검단신도시" 키로 묻어가는지."""

    def _payload(self):
        # 신도시 핵심 두 법정동은 umd_ranking 의 min_deals(10) 을 넘기고, 왕길동은
        # 같은 구인데도 umd_rows 에 나오면 안 된다(=법정동 필터가 실제로 걸렀는지 증거).
        sale = ([gumdan_deal("2026-06", 100000 + i * 100, "당하동") for i in range(12)]
                + [gumdan_deal("2026-06", 90000 + i * 100, "원당동") for i in range(11)]
                + [gumdan_deal("2026-06", 80000 + i * 100, "왕길동") for i in range(12)]
                + [sido_deal("2026-06", 100000, "서울특별시") for _ in range(10)]
                + [sido_deal("2026-06", 80000, "경기도") for _ in range(10)])
        rent = ([gumdan_rent("2026-06", 30000 + i * 100, "당하동") for i in range(10)]
                + [sido_rent("2026-06", 40000, "서울특별시") for _ in range(10)])
        return {"meta": {}, "records": sale}, {"records": rent}

    def test_special_area_row_appended_to_sido_list_with_umd_rows(self):
        payload, _ = self._payload()
        result = analyze(payload)
        row = next((r for r in result["sido"] if r["sido"] == "검단신도시"), None)
        self.assertIsNotNone(row)
        # sido_rollup() 한 행과 같은 모양이어야 프론트의 monthlyFor/overallFor 가 그대로 먹는다.
        for key in ("count", "median_ppp", "monthly", "weekly", "umd_rows"):
            self.assertIn(key, row)
        self.assertEqual(row["count"], 23)   # 당하 12 + 원당 11 - 왕길동 12건은 애초에 빠진다
        umd_names = {u["umd"] for u in row["umd_rows"]}
        self.assertEqual(umd_names, {"당하동", "원당동"})   # 왕길동은 umd_rows 에도 없다

    def test_by_sido_metrics_include_special_area_key(self):
        payload, rent_payload = self._payload()
        result = analyze(payload, rent_payload=rent_payload)
        sale_keys = ["deal_type", "settlement", "matched_index", "area_premium", "cancels"]
        for key in sale_keys:
            self.assertIn("검단신도시", result[key]["by_sido"], key)
        # 전세가율류는 검단신도시 전월세 표본(당하동)이 있어야만 채워진다.
        for key in ("jeonse", "renewal_hike", "rent_conversion", "jeonse_by_age", "gap_investment"):
            self.assertIn("검단신도시", result[key]["by_sido"], key)

    def test_rent_dependent_metrics_skip_special_area_without_rent_sample(self):
        sale, _ = self._payload()
        # 전월세는 검단신도시 표본 없이 서울만 준다 - 검단신도시는 매매만 있고 전세가 없다.
        rent_payload = {"records": [sido_rent("2026-06", 40000, "서울특별시") for _ in range(10)]}
        result = analyze(sale, rent_payload=rent_payload)
        self.assertNotIn("검단신도시", result["jeonse"]["by_sido"])
        self.assertNotIn("검단신도시", result["gap_investment"]["by_sido"])

    def test_broker_view_also_carries_special_area_row(self):
        payload, _ = self._payload()
        result = analyze(payload)
        self.assertIsNotNone(result["broker"])
        row = next((r for r in result["broker"]["sido"] if r["sido"] == "검단신도시"), None)
        self.assertIsNotNone(row)


def _wirye_deal(lawd_cd, region, umd, ppp, apt="가나아파트", area=84.9, floor=5):
    amount = round(ppp * area / PYEONG)
    return {
        "lawd_cd": lawd_cd, "region": region, "umd": umd, "apt": apt,
        "area_m2": area, "amount_manwon": amount, "deal_ym": "2026-06",
        "deal_date": "2026-06-15", "price_per_pyeong": ppp,
        "price_per_m2": round(amount / area, 2), "canceled": False, "floor": floor,
        "area_type": int(area), "deal_gbn": "중개거래", "is_broker": True,
    }


class SpecialAreaParentPremiumTest(unittest.TestCase):
    """택지지구가 걸친 시군구 전체 대비 프리미엄(parent_median_ppp/parent_premium_pct).
    위례처럼 시군구 여러 개에 걸친 경우 그 시군구들을 합쳐 기준선 하나로 써야 한다."""

    def test_premium_against_parent_sigungu(self):
        # 검단신도시(=검단구 하나)의 핵심 법정동(당하동, ppp 3894)과 같은 구의 신도시
        # 밖 동(왕길동, ppp 3115)을 같이 둔다 - parent 기준선은 구 전체(둘 다 포함)여야 한다.
        sale = ([gumdan_deal("2026-06", 100000, "당하동") for _ in range(10)]
                + [gumdan_deal("2026-06", 80000, "왕길동") for _ in range(10)])
        result = analyze({"meta": {}, "records": sale})
        row = next(r for r in result["sido"] if r["sido"] == "검단신도시")
        self.assertEqual(row["median_ppp"], 3894)          # 신도시 자체(당하동만)
        self.assertEqual(row["parent_median_ppp"], 3504)   # 구 전체(당하+왕길) 중위
        self.assertEqual(row["parent_premium_pct"], 11.1)  # 신도시가 구 평균보다 11.1% 비싸다

    def test_parent_combines_all_sigungu_for_multi_region_area(self):
        # 위례신도시는 성남시 수정구·하남시·송파구 세 시군구에 걸쳐 있다 - 세 구 각각의
        # 신도시 밖 거래까지 합친 것이 parent 기준선이어야 한다(한 구만 썼다면 다른 값이 나온다).
        wirye = [_wirye_deal("41131", "경기도 성남시 수정구", "창곡동", 1000),
                 _wirye_deal("41450", "경기도 하남시", "학암동", 2000),
                 _wirye_deal("11710", "서울특별시 송파구", "장지동", 3000)]
        outside = [_wirye_deal("41131", "경기도 성남시 수정구", "신흥동", 4000),
                   _wirye_deal("41450", "경기도 하남시", "덕풍동", 5000),
                   _wirye_deal("11710", "서울특별시 송파구", "잠실동", 6000)]
        result = analyze({"meta": {}, "records": wirye + outside})
        row = next(r for r in result["sido"] if r["sido"] == "위례신도시")
        self.assertEqual(row["median_ppp"], 2000)            # 위례 자체(1000·2000·3000)
        self.assertEqual(row["parent_median_ppp"], 3500)     # 세 구 전체 6건의 중위
        self.assertEqual(row["parent_premium_pct"], -42.9)   # 위례가 세 구 평균보다 42.9% 싸다


if __name__ == "__main__":
    unittest.main(verbosity=2)
