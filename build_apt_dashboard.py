#!/usr/bin/env python3
"""
집계 결과 -> 단일 HTML 대시보드

외부 CDN을 쓰지 않는다. 차트와 입체 지도는 인라인 SVG를 바닐라 JS로 그리고, 데이터는
HTML 안에 JSON으로 심는다. 파일 하나만 열면 오프라인에서도 그대로 동작한다.

지도가 왜 SVG 로 직접 그린 축측투영인가: 지도 라이브러리를 쓰면 CDN 의존이 생기고
타일 서버까지 붙는다. 이 저장소는 "파일 하나로 끝난다"를 유지하려고 표준 라이브러리와
바닐라 JS 만 쓴다. 기둥을 세우는 정도의 3D 는 직접 투영하는 편이 오히려 가볍다.

사용법:
  python build_apt_dashboard.py live/analytics.json live/index.html [data/boundaries.json]
"""
import json
import os
import sys

PAGE = r"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<!-- 검색엔진에 노출시키지 않는다 - 개인이 보는 실거래 분석용 페이지라 구글 등에서
     검색되면 안 된다. robots.txt(사이트 루트)와 이중으로 막는다. -->
<meta name="robots" content="noindex, nofollow, noarchive">
<title>__TITLE__</title>
<style>
:root{
  --bg:#0d1524; --panel:#141f36; --panel-2:#1b2942; --line:#26375a;
  --text:#e6edf8; --muted:#8ba0c4; --accent:#4b8ef7; --accent-soft:#1e3a68;
  --up:#f0715f; --down:#4aa3e0;
  --void:#0a1120; --void-2:#101b30;
  --shadow:0 1px 1px rgba(0,0,0,.24),0 2px 6px rgba(0,0,0,.2),0 16px 40px -12px rgba(0,0,0,.45);
  --r-card:20px; --r-ctl:13px;
}
/* "지금" 은 위 기본값과 같은 팔레트다 - 속성값을 명시적으로 한 번 더 선언해 다른
   테마들과 나란히 정의한다(속성이 아예 없는 상태에 의존하지 않는다). */
html[data-theme="now"]{
  --bg:#0d1524; --panel:#141f36; --panel-2:#1b2942; --line:#26375a;
  --text:#e6edf8; --muted:#8ba0c4; --accent:#4b8ef7; --accent-soft:#1e3a68;
  --up:#f0715f; --down:#4aa3e0;
  --void:#0a1120; --void-2:#101b30;
  --shadow:0 1px 1px rgba(0,0,0,.24),0 2px 6px rgba(0,0,0,.2),0 16px 40px -12px rgba(0,0,0,.45);
}
/* 상승(--up)·하락(--down)은 가격 방향을 뜻하는 의미색이라 테마마다 브랜드 색을
   따라가지 않는다 - 배경과의 대비만 살짝씩 맞춘다. 슬레이트+앰버는 예외로,
   강조색 자체가 주황 계열(앰버)이라 상승색을 그대로 두면 서로 구분이 안 돼
   좀 더 붉은쪽으로 틀었다. */
html[data-theme="teal"]{
  --bg:#081a1c; --panel:#0d2528; --panel-2:#123134; --line:#1f4245;
  --text:#e7f3f1; --muted:#84a6a1; --accent:#22b8a6; --accent-soft:#0f3d38;
  --up:#f0715f; --down:#4aa3e0;
  --void:#061415; --void-2:#0a1c1e;
  --shadow:0 1px 1px rgba(0,0,0,.24),0 2px 6px rgba(0,0,0,.2),0 16px 40px -12px rgba(0,0,0,.45);
}
html[data-theme="midnight"]{
  --bg:#070c18; --panel:#0e1830; --panel-2:#122043; --line:#1e2f54;
  --text:#e9edf9; --muted:#8793b8; --accent:#5b8dff; --accent-soft:#1c2e5c;
  --up:#ef7a68; --down:#5f97ff;
  --void:#050912; --void-2:#0a1226;
  --shadow:0 1px 1px rgba(0,0,0,.24),0 2px 6px rgba(0,0,0,.2),0 16px 40px -12px rgba(0,0,0,.45);
}
html[data-theme="slate"]{
  --bg:#15171b; --panel:#1d2026; --panel-2:#23272e; --line:#33383f;
  --text:#ececea; --muted:#a1a4ab; --accent:#e2a13a; --accent-soft:#3a2c10;
  --up:#ef5b6f; --down:#5b93d6;
  --void:#0f1114; --void-2:#171a1f;
  --shadow:0 1px 1px rgba(0,0,0,.24),0 2px 6px rgba(0,0,0,.2),0 16px 40px -12px rgba(0,0,0,.45);
}
html[data-theme="light"]{
  --bg:#eef3fa; --panel:#fff; --panel-2:#f4f7fc; --line:#dce5f2;
  --text:#16233a; --muted:#61728d; --accent:#2563eb; --accent-soft:#dbe8fe;
  --up:#d1483a; --down:#1d6fa8;
  --void:#e4ecf7; --void-2:#f2f6fc;
  --shadow:0 1px 1px rgba(20,40,80,.04),0 2px 6px rgba(20,40,80,.05),0 16px 40px -12px rgba(20,40,80,.18);
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans KR",
    "Malgun Gothic",AppleSDGothicNeo-Regular,sans-serif;
  font-size:15px;line-height:1.55;-webkit-font-smoothing:antialiased}
.wrap{max-width:1180px;margin:0 auto;padding:28px 20px 64px}
h1{font-size:26px;margin:0 0 4px;letter-spacing:-.03em;font-weight:700}
h2{font-size:18px;margin:0 0 14px;letter-spacing:-.01em;font-weight:650}
.sub{color:var(--muted);font-size:13.5px;margin:0}
header.top{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;
  flex-wrap:wrap;margin-bottom:18px}
button{font:inherit;color:inherit;cursor:pointer;background:none;border:none}
/* 키보드 포커스 - 칩·탭·고스트 버튼·정렬 헤더는 브라우저 기본 아웃라인에만 기대고
   있었다. 다크 배경에서 기본값이 브라우저마다 거의 안 보이기도 해서 직접 그린다. */
button:focus-visible,[tabindex]:focus-visible{outline:2px solid var(--accent);
  outline-offset:2px;border-radius:4px}
/* 채워진 틴트 버튼 - 테두리 하나로 클릭 가능함을 알리던 기존 방식 대신, iOS의
   "tinted button" 처럼 배경 자체로 누를 수 있음을 보여준다(대비 걱정이 없다). */
.ghost{border:none;background:var(--accent-soft);color:var(--accent);
  border-radius:999px;padding:8px 16px;font-size:13px;font-weight:600;
  transition:background .15s,opacity .15s}
.ghost:hover{opacity:.82}
.banner{background:#7a2718;border:1px solid #a8402c;color:#ffe3dc;border-radius:var(--r-ctl);
  padding:12px 16px;margin-bottom:20px;font-size:13.5px}
html[data-theme="light"] .banner{background:#fdeae6;border-color:#f0b3a5;color:#8a2c18}
.banner b{font-weight:650}
.card{background:var(--panel);border:1px solid var(--line);border-radius:var(--r-card);
  padding:20px 22px;box-shadow:var(--shadow)}
section{margin-bottom:20px}
/* --- 탭 (iOS 세그먼트 컨트롤) --- */
.tabs{display:inline-flex;gap:2px;background:var(--panel-2);border-radius:999px;
  padding:4px;margin-bottom:20px}
.tab{padding:9px 18px;font-size:14px;color:var(--muted);border-radius:999px;
  transition:color .15s,background .15s,box-shadow .15s}
.tab[aria-selected="true"]{color:var(--text);font-weight:650;background:var(--panel);
  box-shadow:0 1px 3px rgba(0,0,0,.18)}
.tab:hover{color:var(--text)}
.tab .badge{font-size:11.5px;color:var(--muted);margin-left:6px;font-weight:400}
/* --- 필터 (칩) --- */
.filters{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:18px}
.chip{border:none;background:var(--panel-2);border-radius:999px;
  padding:11px 16px;font-size:13.5px;font-weight:500;transition:all .15s}
.chip[aria-pressed="true"]{background:var(--accent-soft);
  color:var(--text);font-weight:600}
/* --- KPI --- */
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px}
.kpi .label{color:var(--muted);font-size:12.5px;letter-spacing:.02em}
.kpi .value{font-size:33px;font-weight:700;letter-spacing:-.03em;margin:6px 0 2px;
  font-variant-numeric:tabular-nums}
.kpi .unit{font-size:14px;font-weight:500;color:var(--muted);margin-left:3px}
.kpi .foot{font-size:12.5px;color:var(--muted);font-variant-numeric:tabular-nums}
.up{color:var(--up);font-weight:600}
.down{color:var(--down);font-weight:600}
/* --- 차트 --- */
.chart-head{display:flex;justify-content:space-between;align-items:baseline;
  gap:12px;flex-wrap:wrap}
.legend{display:flex;gap:16px;font-size:12.5px;color:var(--muted);flex-wrap:wrap}
.legend i{display:inline-block;width:11px;height:11px;border-radius:3px;
  margin-right:5px;vertical-align:-1px}
svg{display:block;width:100%;height:auto;overflow:visible}
.gridline{stroke:var(--line);stroke-width:1}
.axis-text{fill:var(--muted);font-size:11px;font-variant-numeric:tabular-nums}
.bar{fill:var(--accent);opacity:.42}
.bar.prov{opacity:.18}
.bar:hover{opacity:.75}
.band{fill:var(--up);opacity:.12;stroke:none}
.pline{fill:none;stroke:var(--up);stroke-width:2.2;stroke-linejoin:round}
.pline.prov{stroke-dasharray:5 4}
.pdot{fill:var(--up)}
/* --- 입체 지도 --- */
.mapctl{display:flex;gap:16px;flex-wrap:wrap;align-items:center;margin-bottom:14px;
  font-size:13px;color:var(--muted)}
.mapctl label{display:flex;align-items:center;gap:7px}
.seg{display:inline-flex;background:var(--panel-2);border-radius:999px;padding:3px;gap:2px}
.seg button{padding:6px 14px;font-size:13px;color:var(--muted);border-radius:999px;
  transition:background .15s,color .15s}
.seg button[aria-pressed="true"]{background:var(--panel);color:var(--text);font-weight:600;
  box-shadow:0 1px 3px rgba(0,0,0,.18)}
.seg button:hover{color:var(--text)}
input[type=range]{accent-color:var(--accent);width:104px;vertical-align:middle}
.stage{position:relative;border-radius:var(--r-card);overflow:hidden;touch-action:none;
  cursor:grab;background:
    radial-gradient(120% 90% at 50% 8%, var(--void-2) 0%, var(--void) 62%, var(--bg) 100%);
  border:1px solid var(--line)}
.stage.drag{cursor:grabbing}
.stage svg{width:100%;height:auto;display:block;overflow:visible}
.stage g[data-cell]{transition:none}
.stage g[data-cell]:hover{filter:brightness(1.22)}
.stage g.sel{filter:brightness(1.3) drop-shadow(0 0 7px rgba(120,180,255,.55))}
.plate{fill:none;stroke:var(--line);stroke-width:.7;opacity:.5}
.maplabel{fill:var(--text);font-size:10.5px;font-weight:650;paint-order:stroke;
  stroke:rgba(0,0,0,.55);stroke-width:2.6px;pointer-events:none}
html[data-theme="light"] .maplabel{stroke:rgba(255,255,255,.8)}
.tip{position:absolute;pointer-events:none;left:0;top:0;z-index:3;
  background:var(--panel);border:1px solid var(--line);border-radius:var(--r-ctl);
  padding:9px 12px;font-size:12.5px;box-shadow:var(--shadow);white-space:nowrap;
  opacity:0;transition:opacity .12s;font-variant-numeric:tabular-nums}
.tip b{font-size:13.5px}
.tip .parts{color:var(--muted);font-size:11.5px;margin-top:3px}
.mapfoot{display:flex;gap:18px;align-items:center;flex-wrap:wrap;margin-top:14px;
  font-size:12.5px;color:var(--muted)}
.rampbar{height:11px;border-radius:6px;width:190px;border:1px solid var(--line)}
.month-pill{font-variant-numeric:tabular-nums;background:var(--panel-2);
  border:1px solid var(--line);border-radius:999px;padding:3px 11px;font-size:12.5px}
.mapgrid{display:grid;grid-template-columns:1fr 300px;gap:20px;align-items:start}
@media(max-width:900px){.mapgrid{grid-template-columns:1fr}}
.rankbar{display:grid;grid-template-columns:88px 1fr 76px;gap:9px;align-items:center;
  font-size:12.5px;padding:2px 0;cursor:pointer;border-radius:6px}
.rankbar:hover{background:var(--panel-2)}
.rankbar.sel{background:var(--accent-soft)}
.rankbar .rt{background:var(--panel-2);border-radius:4px;height:13px;overflow:hidden}
.rankbar .rf{height:100%;border-radius:4px}
.rankbar .rv{text-align:right;font-variant-numeric:tabular-nums;color:var(--muted)}
.ranklist{max-height:452px;overflow-y:auto;padding-right:4px}
/* --- 관심단지 --- */
.star{cursor:pointer;font-size:15px;line-height:1;padding:2px 5px;border-radius:6px;
  color:var(--line);transition:color .12s,background .12s;background:none;border:none}
.star:hover{background:var(--panel-2);color:var(--muted)}
.star[aria-pressed="true"]{color:#f5c451}
.star[aria-pressed="true"]:hover{color:#f5c451}
.wcard{border:none;border-radius:16px;padding:14px 16px;background:var(--panel-2);
  display:grid;grid-template-columns:1fr auto;gap:10px;align-items:start}
.wgrid{display:grid;gap:12px}
.wcard .wname{font-weight:640;font-size:15px;letter-spacing:-.01em}
.wcard .wloc{color:var(--muted);font-size:12.5px;margin-top:1px}
.wcard .wnums{margin-top:9px;display:flex;gap:16px;flex-wrap:wrap;font-size:13px;
  font-variant-numeric:tabular-nums}
.wcard .wnums b{font-size:15px}
.wcard .wact{display:flex;flex-direction:column;gap:6px;align-items:flex-end}
.tag{display:inline-block;font-size:11.5px;padding:2px 8px;border-radius:999px;
  border:1px solid var(--line);color:var(--muted);white-space:nowrap}
.tag.hit{border-color:#f5c451;color:#f5c451}
.tag.up{border-color:var(--up);color:var(--up)}
.tag.down{border-color:var(--down);color:var(--down)}
.wtarget{width:104px;text-align:right;background:var(--panel);border:1px solid var(--line);
  color:var(--text);border-radius:var(--r-ctl);padding:4px 8px;font:inherit;font-size:12.5px;
  font-variant-numeric:tabular-nums}
.wtarget:focus{outline:none;border-color:var(--accent)}
.searchbox{position:relative}
.sresults{position:absolute;z-index:5;left:0;right:0;top:calc(100% + 6px);max-height:340px;
  overflow-y:auto;background:var(--panel);border:1px solid var(--line);border-radius:var(--r-card);
  box-shadow:var(--shadow)}
.sresults:empty{display:none}
.sitem{display:grid;grid-template-columns:auto 1fr auto;gap:10px;align-items:center;
  padding:9px 12px;border-bottom:1px solid var(--line);font-size:13.5px}
.sitem:last-child{border-bottom:none}
.sitem:hover{background:var(--panel-2)}
.sitem .sloc{color:var(--muted);font-size:12px}
.sitem .sval{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.empty{color:var(--muted);text-align:center;padding:34px 12px;font-size:13.5px}
/* --- 테이블 --- */
.table-head{display:flex;justify-content:space-between;align-items:center;
  gap:12px;flex-wrap:wrap;margin-bottom:12px}
input[type=search]{background:var(--panel-2);border:none;
  color:var(--text);border-radius:999px;padding:8px 14px;font:inherit;font-size:13.5px;
  min-width:190px}
input[type=search]:focus{outline:2px solid var(--accent);outline-offset:1px}
.scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}
/* 200행짜리 표를 통째로 펼치면 페이지가 8,000px 가 된다. 표 안에서 스크롤시킨다. */
.scroll.tall{max-height:540px;overflow-y:auto}
table{width:100%;border-collapse:collapse;font-size:13.5px;
  font-variant-numeric:tabular-nums;white-space:nowrap}
th,td{padding:11px 11px;text-align:right;border-bottom:1px solid var(--line)}
th:nth-child(1),td:nth-child(1),th:nth-child(2),td:nth-child(2){text-align:left}
/* 신고가 표는 계약일·지역·단지 세 칸이 텍스트라 좌측 정렬한다 */
table.rh th:nth-child(3),table.rh td:nth-child(3){text-align:left}
th{color:var(--muted);font-weight:600;font-size:12.5px;cursor:pointer;
  user-select:none;position:sticky;top:0;background:var(--panel);z-index:1}
th:hover{color:var(--text)}
th[aria-sort]{color:var(--accent)}
tbody tr:hover{background:var(--panel-2)}
.rh-row{cursor:pointer}
.rh-detail td{background:var(--panel-2);white-space:normal}
.hist{display:flex;flex-wrap:wrap;gap:6px}
.hist-item{background:var(--panel);border:1px solid var(--line);border-radius:6px;
  padding:4px 9px;font-size:12.5px}
.hist-item.cur{border-color:var(--up);color:var(--text)}
/* 확인 필요 거래의 "닻" 신호(시세괴리·등기지연) - 올라온 이유의 핵심이라 보조
   신호(직거래·법인매도, 그 자체는 흔함)와 다른 색으로 한눈에 구분한다 */
.hist-item.anchor{background:var(--accent-soft);border-color:var(--accent);color:var(--text)}
td.name{font-weight:560}
.muted{color:var(--muted)}
/* --- 예산 폼 / 분포 막대 --- */
.budget-form{display:flex;gap:18px;flex-wrap:wrap;align-items:center;font-size:13.5px}
.budget-form label{display:flex;align-items:center;gap:7px;color:var(--muted)}
.budget-form input,.budget-form select{background:var(--panel-2);border:none;
  color:var(--text);border-radius:var(--r-ctl);padding:8px 12px;font:inherit;font-size:13.5px;
  font-variant-numeric:tabular-nums}
.budget-form input[type=number]{width:110px;text-align:right}
.budget-form input:focus,.budget-form select:focus{outline:2px solid var(--accent);outline-offset:1px}
.cmp-grid{display:grid;grid-template-columns:1fr 100px 100px;gap:6px 14px;font-size:13.5px}
.cmp-grid .cmp-h{color:var(--muted);font-size:12px}
.cmp-grid .cmp-v{text-align:right;font-variant-numeric:tabular-nums}
.dist{display:grid;gap:10px}
.dist-row{display:grid;grid-template-columns:92px 1fr 232px;gap:12px;align-items:center;
  font-size:13.5px}
/* 매도·매수를 한 줄에 같이 적는 칸은 232px 에 안 들어가 잘린다 */
.dist.wide .dist-row{grid-template-columns:88px 1fr 320px}
.track{background:var(--panel-2);border-radius:6px;height:22px;overflow:hidden}
.fill{background:var(--accent);height:100%;opacity:.5;border-radius:6px}
.dist-val{text-align:right;font-variant-numeric:tabular-nums;color:var(--muted);
  white-space:nowrap}
footer{color:var(--muted);font-size:12.5px;margin-top:34px;
  border-top:1px solid var(--line);padding-top:16px}
footer li{margin-bottom:5px}
footer ul{padding-left:18px;margin:8px 0 0}
@media(max-width:640px){
  .wrap{padding:20px 14px 48px}
  .card{padding:16px 16px;border-radius:16px}
  .kpi .value{font-size:27px}
  .dist-row,.dist.wide .dist-row{grid-template-columns:74px 1fr;
    grid-template-areas:"a b" "c c"}
  .dist-val{grid-area:c;text-align:left;white-space:normal}
  .tab{padding:9px 13px;font-size:13.5px}
  input[type=search]{min-width:0;width:150px}
  .cmp-grid{grid-template-columns:1fr minmax(0,82px) minmax(0,82px);gap:4px 6px;font-size:12.5px}
}
</style>
</head>
<body>
<div class="wrap">

<header class="top">
  <div>
    <h1>__HEADING__</h1>
    <p class="sub" id="sub"></p>
  </div>
  <div class="filters" id="theme-picker" style="margin:0" role="group" aria-label="화면 테마 선택"></div>
</header>

<div id="banner"></div>

<nav class="tabs" id="tabs" role="tablist">
  <button class="tab" role="tab" data-tab="overview" aria-selected="true">개요</button>
  <button class="tab" role="tab" data-tab="map" aria-selected="false">입체 지도<span class="badge">3D</span></button>
  <button class="tab" role="tab" data-tab="watch" aria-selected="false">관심단지<span class="badge" id="tab-watch-n"></span></button>
</nav>

<div class="filters" id="filters"></div>
<div class="filters" id="dealfilters"></div>
<div class="filters" id="viewlink" style="justify-content:flex-end">
  <button class="ghost" id="share-link">현재 보기 링크 복사</button>
</div>

<!-- ===================== 개요 ===================== -->
<div id="pane-overview">

<!-- 개요 하나에 카드 20여 개가 한 줄로 이어지던 것을 묶음 4개로 나눈다.
     묶음을 넘나드는 순간에도 데이터 자체는 그대로라 renderAll() 은 손대지
     않고, 보여줄 묶음만 .hidden 으로 토글한다(메인 탭과 같은 방식). */ -->
<nav class="tabs" id="ovtabs" role="tablist" aria-label="개요 묶음 선택">
  <button class="tab" role="tab" data-ovgroup="price" aria-selected="true">시세</button>
  <button class="tab" role="tab" data-ovgroup="rent" aria-selected="false">전월세</button>
  <button class="tab" role="tab" data-ovgroup="trust" aria-selected="false">신뢰성·확인</button>
  <button class="tab" role="tab" data-ovgroup="tool" aria-selected="false">도구</button>
</nav>

<div class="ovgroup" data-ovgroup="price">

<section class="kpis" id="kpis"></section>

<section class="card">
  <div class="chart-head">
    <h2 id="chart-title">월별 거래량 · 중위 평당가</h2>
    <div class="seg" id="chart-mode">
      <button data-mode="month" aria-pressed="true">월간</button>
      <button data-mode="week" aria-pressed="false">주간</button>
    </div>
  </div>
  <div class="legend" style="margin-bottom:10px">
    <span><i style="background:var(--accent);opacity:.45"></i>거래건수</span>
    <span><i style="background:var(--up)"></i>중위 평당가(만원)</span>
    <span id="lg-band"><i style="background:var(--up);opacity:.25"></i>25~75% 구간</span>
    <span class="muted">옅은 구간 = 신고 지연 잠정치</span>
  </div>
  <div id="chart"></div>
  <p class="sub" id="chart-note" style="margin-top:10px"></p>
</section>

<!-- 위 차트의 중위 평당가가 무엇에 끌려다니는지 바로 아래에서 밝힌다 -->
<section class="card" id="mi-card" style="display:none">
  <h2>구성 효과를 뺀 가격 지수</h2>
  <p class="sub" id="mi-note" style="margin:0 0 12px"></p>
  <div class="legend" style="margin-bottom:10px">
    <span><i style="background:var(--up)"></i>같은 단지·같은 타입끼리 견준 지수</span>
    <span><i style="background:var(--muted)"></i>월별 중위 평당가(위 차트와 같은 값)</span>
  </div>
  <div id="mi-chart"></div>
  <p class="sub" id="mi-warn" style="margin-top:12px"></p>
</section>

<section class="card">
  <div class="table-head">
    <h2 style="margin:0">시군구 랭킹</h2>
    <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
      <input type="search" id="q" placeholder="지역 검색">
      <button class="ghost" id="csv">CSV 저장</button>
    </div>
  </div>
  <div class="scroll"><table id="tbl">
    <thead><tr id="thr"></tr></thead>
    <tbody id="tb"></tbody>
  </table></div>
  <p class="sub" id="tblfoot" style="margin-top:10px"></p>
</section>

<section class="card">
  <div class="table-head">
    <h2 style="margin:0">신고가 · 신저가 갱신</h2>
    <div class="filters" style="margin:0" id="rhtabs"></div>
  </div>
  <p class="sub" id="rhnote" style="margin:0 0 12px"></p>
  <div class="scroll"><table class="rh">
    <thead><tr id="rh-thr"></tr></thead>
    <tbody id="rhbody"></tbody>
  </table></div>
</section>

<section class="card">
  <h2>전용면적 구간별 거래 비중 · 중위 평당가</h2>
  <div class="dist" id="dist"></div>
</section>

<section class="card">
  <h2>시군구 · 신도시 비교</h2>
  <p class="sub" style="margin:0 0 12px">두 지역을 골라 나란히 비교한다. 시군구와
    신도시(검단·판교·미사·위례 등 택지지구 전용 필터)를 섞어서 골라도 된다.</p>
  <div class="budget-form">
    <label>A <select id="cmp-a"></select></label>
    <label>B <select id="cmp-b"></select></label>
  </div>
  <div id="cmp-body" style="margin-top:14px"></div>
</section>

<section class="card" id="newtown-card" style="display:none">
  <h2>신도시 프리미엄</h2>
  <p class="sub" id="newtown-note" style="margin:0 0 12px"></p>
  <div class="filters" style="margin:0 0 10px" id="newtown-sort"></div>
  <div class="dist wide" id="newtown"></div>
  <p class="sub" id="newtown-warn" style="margin-top:12px"></p>
</section>

<section class="card" id="area-premium-card" style="display:none">
  <h2>면적대별 프리미엄 추이</h2>
  <p class="sub" id="area-premium-note" style="margin:0 0 12px"></p>
  <div id="area-premium-chart"></div>
  <p class="sub" id="area-premium-warn" style="margin-top:12px"></p>
</section>

<section class="card" id="floor-card" style="display:none">
  <h2>층별 프리미엄</h2>
  <p class="sub" id="floor-note" style="margin:0 0 12px"></p>
  <div class="dist" id="floorprem"></div>
</section>

</div><!-- /ovgroup price -->

<div class="ovgroup" data-ovgroup="rent" hidden>

<section class="card" id="jeonse-card" style="display:none">
  <h2>전세가율 (전세보증금 / 매매가)</h2>
  <p class="sub" id="jeonse-note" style="margin:0 0 12px"></p>
  <div class="filters" style="margin:0 0 10px" id="jeonse-sort"></div>
  <div class="dist" id="jeonse"></div>
</section>

<section class="card" id="jeonse-age-card" style="display:none">
  <h2>건축연령대별 전세가율</h2>
  <p class="sub" id="jeonse-age-note" style="margin:0 0 12px"></p>
  <div class="dist" id="jeonse-age"></div>
</section>

<section class="card" id="renewal-card" style="display:none">
  <h2>갱신 인상률 (임대차 2법 5% 상한)</h2>
  <p class="sub" id="renewal-note" style="margin:0 0 14px"></p>
  <div class="dist wide" id="renewal-split" style="margin-bottom:16px"></div>
  <div class="table-head" style="margin-bottom:6px">
    <h2 style="margin:0;font-size:13.5px;color:var(--muted)">월별</h2>
  </div>
  <div class="dist" id="renewal-monthly" style="margin-bottom:16px"></div>
  <div class="table-head" style="margin-bottom:6px">
    <h2 style="margin:0;font-size:13.5px;color:var(--muted)">시군구</h2>
    <div class="filters" style="margin:0" id="renewal-region-sort"></div>
  </div>
  <div class="dist" id="renewal-regions"></div>
  <p class="sub" id="renewal-warn" style="margin-top:12px"></p>
</section>

<section class="card" id="conversion-card" style="display:none">
  <h2>전월세전환율</h2>
  <p class="sub" id="conversion-note" style="margin:0 0 14px"></p>
  <div class="dist" id="conversion-monthly" style="margin-bottom:16px"></div>
  <div class="table-head" style="margin-bottom:6px">
    <h2 style="margin:0;font-size:13.5px;color:var(--muted)">시군구</h2>
    <div class="filters" style="margin:0" id="conversion-region-sort"></div>
  </div>
  <div class="dist" id="conversion-regions"></div>
  <p class="sub" id="conversion-warn" style="margin-top:12px"></p>
</section>

<section class="card" id="gap-card" style="display:none">
  <h2>갭투자(전세 낀 매매) 비율 추정</h2>
  <p class="sub" id="gap-note" style="margin:0 0 14px"></p>
  <div class="table-head" style="margin-bottom:6px">
    <h2 style="margin:0;font-size:13.5px;color:var(--muted)">월별</h2>
  </div>
  <div class="dist" id="gap-monthly" style="margin-bottom:16px"></div>
  <div class="table-head" style="margin-bottom:6px">
    <h2 style="margin:0;font-size:13.5px;color:var(--muted)">시군구</h2>
    <div class="filters" style="margin:0" id="gap-region-sort"></div>
  </div>
  <div class="dist" id="gap-regions"></div>
  <p class="sub" id="gap-warn" style="margin-top:12px"></p>
</section>

</div><!-- /ovgroup rent -->

<div class="ovgroup" data-ovgroup="trust" hidden>

<!-- 확정도: 앞의 차트에서 "잠정"이라고만 하던 것을 측정값으로 바꾼다 -->
<section class="card" id="settle-card" style="display:none">
  <h2>거래 확정도 (등기완료율)</h2>
  <p class="sub" id="settle-note" style="margin:0 0 14px"></p>
  <div class="dist wide" id="settle"></div>
  <p class="sub" id="settle-warn" style="margin-top:12px"></p>
</section>

<section class="card">
  <h2>거래 형태</h2>
  <div class="dist" id="dealtype"></div>
  <p class="sub" style="margin-top:12px">직거래는 가족 간 증여성 거래 등이 섞여 시세보다
    낮게 신고되는 경우가 많다. 위 필터의 "중개거래만"으로 제외하고 볼 수 있다.</p>
</section>

<section class="card" id="cancel-card" style="display:none">
  <h2>해제(취소) 거래</h2>
  <p class="sub" id="cancel-note" style="margin:0 0 14px"></p>
  <div class="dist" id="cancel-dist"></div>
  <p class="sub" id="cancel-warn" style="margin-top:12px"></p>
</section>

<section class="card" id="party-card" style="display:none">
  <h2>매도자 · 매수자 구성</h2>
  <p class="sub" id="party-note" style="margin:0 0 14px"></p>
  <div class="dist wide" id="party"></div>
  <div id="party-chart" style="margin-top:16px"></div>
  <div class="table-head" style="margin:18px 0 8px">
    <h2 style="margin:0;font-size:13.5px;color:var(--muted)">시군구별 법인 매도·매수</h2>
    <div class="filters" style="margin:0" id="party-region-sort"></div>
  </div>
  <div class="dist wide" id="party-regions"></div>
  <p class="sub" id="party-foot" style="margin-top:10px"></p>
</section>

<section class="card" id="rebuild-card" style="display:none">
  <h2>재건축 기대 분해</h2>
  <p class="sub" id="rebuild-note" style="margin:0 0 14px"></p>
  <div class="dist" id="rebuild-curve"></div>
  <div class="table-head" style="margin:20px 0 8px">
    <h2 style="margin:0;font-size:14px">같은 법정동 새 아파트 대비 웃돈이 큰 노후 단지</h2>
  </div>
  <div class="scroll tall"><table class="rh">
    <thead><tr id="rebuild-thr"></tr></thead>
    <tbody id="rebuild-body"></tbody>
  </table></div>
  <p class="sub" id="rebuild-warn" style="margin-top:12px"></p>
</section>

<section class="card" id="anom-card" style="display:none">
  <div class="table-head">
    <h2 style="margin:0">확인이 필요한 거래</h2>
    <div class="filters" style="margin:0" id="anom-tabs"></div>
  </div>
  <p class="sub" id="anom-note" style="margin:0 0 12px"></p>
  <div class="scroll tall"><table class="rh">
    <thead><tr id="anom-thr"></tr></thead>
    <tbody id="anom-body"></tbody>
  </table></div>
  <p class="sub" id="anom-warn" style="margin-top:12px"></p>
</section>

</div><!-- /ovgroup trust -->

<div class="ovgroup" data-ovgroup="tool" hidden>

<!-- 예산으로 찾기는 개요의 마지막 칸이다. 앞의 지표들을 다 본 뒤
     "그래서 내 돈으로는 어디?"로 넘어가는 순서가 자연스럽다. -->
<section class="card" id="budget-card" style="display:none">
  <h2>예산으로 찾기</h2>
  <p class="sub" style="margin:0 0 14px">지역이 아니라 <b>예산</b>에서 출발한다.
    같은 돈으로 어디에서 몇 평을 살 수 있는지 비교한다.
    <span id="b-tomap-wrap">같은 조건을 지도로 보려면
    <a href="#" id="b-tomap" style="color:var(--accent)">입체 지도 탭</a>으로 간다.</span></p>
  <div class="budget-form">
    <label>예산 <input type="number" id="b-budget" step="5000" min="1000"> 만원
      <span class="muted" id="b-budget-eok"></span></label>
    <label>전용 <input type="number" id="b-area" step="1" min="10"> ㎡ 이상</label>
    <label>지역 <input type="search" id="b-region" placeholder="전체 (예: 성남)"></label>
  </div>
  <p class="sub" id="b-summary" style="margin:12px 0"></p>
  <div class="scroll"><table class="rh">
    <thead><tr>
      <th style="cursor:default">지역</th><th style="cursor:default">단지</th>
      <th style="cursor:default">전용</th><th style="cursor:default">준공</th>
      <th style="cursor:default">시세(중위)</th><th style="cursor:default">거래범위</th>
      <th style="cursor:default">평당가</th><th style="cursor:default">거래</th>
    </tr></thead>
    <tbody id="b-body"></tbody>
  </table></div>
  <p class="sub" id="b-note" style="margin-top:10px"></p>
</section>

</div><!-- /ovgroup tool -->

</div><!-- /pane-overview -->

<!-- ===================== 입체 지도 ===================== -->
<div id="pane-map" hidden>

<section class="card" id="map-card">
  <div class="table-head" style="margin-bottom:10px">
    <h2 style="margin:0">수도권 입체 지도</h2>
    <div class="seg" id="map-metric"></div>
  </div>

  <div class="mapctl">
    <label>회전 <input type="range" id="m-rot" min="-180" max="180" step="1"></label>
    <label>기울기 <input type="range" id="m-tilt" min="14" max="80" step="1"></label>
    <label>높이 <input type="range" id="m-exag" min="30" max="260" step="5"></label>
    <label id="m-labelwrap"><input type="checkbox" id="m-labels"> 지역명</label>
    <button class="ghost" id="m-reset">시점 초기화</button>
  </div>

  <div class="mapctl" id="m-budgetctl" style="display:none">
    <label>예산 <input type="number" id="mb-budget" step="5000" min="1000"
      style="width:104px;text-align:right;background:var(--panel-2);border:1px solid var(--line);
      color:var(--text);border-radius:8px;padding:6px 10px;font:inherit;font-size:13px"> 만원</label>
    <label>전용 <input type="number" id="mb-area" step="1" min="10"
      style="width:78px;text-align:right;background:var(--panel-2);border:1px solid var(--line);
      color:var(--text);border-radius:8px;padding:6px 10px;font:inherit;font-size:13px"> ㎡ 이상</label>
    <span class="muted" id="mb-note"></span>
  </div>

  <div class="mapctl" id="m-playctl">
    <button class="ghost" id="m-play">▶ 재생</button>
    <input type="range" id="m-month" min="0" max="0" step="1" style="width:230px">
    <span class="month-pill" id="m-monthlabel">전체 기간</span>
    <button class="ghost" id="m-allmonths">전체 기간으로</button>
  </div>

  <div class="mapgrid">
    <div>
      <div class="stage" id="stage">
        <div id="map"></div>
        <div class="tip" id="maptip"></div>
      </div>
      <div class="mapfoot">
        <span id="m-lo"></span>
        <div class="rampbar" id="m-ramp"></div>
        <span id="m-hi"></span>
        <span class="muted" id="m-hint">끌어서 돌리고, 기둥을 눌러 고정한다</span>
      </div>
    </div>
    <div>
      <div class="sub" style="margin-bottom:8px" id="m-ranktitle"></div>
      <div class="ranklist" id="m-ranklist"></div>
    </div>
  </div>

  <p class="sub" style="margin-top:14px" id="m-caveat"></p>
</section>

<section class="card" id="m-detail-card">
  <div class="table-head" style="margin-bottom:6px">
    <h2 style="margin:0" id="m-dtitle">지역 상세</h2>
    <div class="filters" style="margin:0" id="m-dmembers"></div>
  </div>
  <p class="sub" id="m-dsub" style="margin:0 0 12px"></p>
  <div id="m-dchart"></div>
  <!-- 시군구는 넓다. 한 단계 더 내려가 법정동별로 갈라 본다. -->
  <div id="m-dumd" style="margin-top:18px"></div>
</section>

</div><!-- /pane-map -->

<!-- ===================== 관심단지 ===================== -->
<div id="pane-watch" hidden>

<section class="card">
  <h2>단지 담기</h2>
  <p class="sub" style="margin:0 0 12px">단지 이름이나 지역으로 찾아 ★ 를 누르면 담긴다.
    담은 목록은 <b>이 브라우저에</b> 저장되고 서버로 나가지 않는다.</p>
  <div class="searchbox">
    <input type="search" id="w-search" placeholder="단지 이름 · 지역 · 법정동 (예: 은마, 목동, 분당)"
           style="width:100%;min-width:0" autocomplete="off">
    <div class="sresults" id="w-results"></div>
  </div>
  <p class="sub" id="w-searchnote" style="margin-top:10px"></p>
</section>

<section class="card">
  <div class="table-head">
    <h2 style="margin:0">담은 단지</h2>
    <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
      <button class="ghost" id="w-export">주소로 내보내기</button>
      <button class="ghost" id="w-json">watchlist.json 복사</button>
      <button class="ghost" id="w-clear">전체 비우기</button>
    </div>
  </div>
  <div id="w-change"></div>
  <div class="wgrid" id="w-list"></div>
  <p class="sub" id="w-foot" style="margin-top:14px"></p>
</section>

<section class="card" id="w-slope-card" style="display:none">
  <h2>담은 단지 비교</h2>
  <p class="sub" id="w-slope-note" style="margin:0 0 12px"></p>
  <div id="w-slope"></div>
</section>

<section class="card" id="w-dong-card" style="display:none">
  <h2>동(건물)별 시세 편차</h2>
  <p class="sub" id="w-dong-note" style="margin:0 0 14px"></p>
  <div id="w-dong"></div>
</section>

<section class="card" id="w-gap-card" style="display:none">
  <h2>갭투자 신호</h2>
  <p class="sub" id="w-gap-note" style="margin:0 0 14px"></p>
  <div id="w-gap"></div>
</section>

<section class="card" id="w-anomaly-card" style="display:none">
  <h2>확인 필요 거래</h2>
  <p class="sub" id="w-anomaly-note" style="margin:0 0 14px"></p>
  <div id="w-anomaly"></div>
</section>

</div><!-- /pane-watch -->

<footer>
  <div><b>출처</b> 국토교통부 아파트 매매 실거래가 (data.go.kr, RTMSDataSvcAptTrade)</div>
  <ul>
    <li>해제(취소) 거래는 집계에서 제외했다 — <span id="cancel-note"></span></li>
    <li>대표 단가는 <b>중위 평당가</b>다. 평균은 초고가 몇 건에 끌려가 지역 비교를 왜곡한다.</li>
    <li>실거래가는 계약일 기준 신고분이라, 최근 2개월은 신고 지연으로 거래량이 과소 집계된다(잠정치).</li>
    <li><b>최근 달 수치는 나중에 더 내려갈 수 있다.</b> 해제(취소)도 뒤늦게 반영되기 때문이다.
        이번 집계의 월별 해제율은 <span id="cancel-series"></span> 로 과거일수록 높은데,
        시장이 달라진 것이 아니라 오래된 거래일수록 해제가 반영될 시간이 길었던 관측 편향이다.
        <b>따라서 해제율 자체를 시계열로 비교해서는 안 된다.</b></li>
    <li><b>증감률의 기준월은 최신월이 아니라 마지막 확정월</b>(<span id="ref-note"></span>)이다.
        잠정치인 최신월을 확정된 전월·전년동월과 맞대면, 실제로 줄지 않았는데도 거래량이
        급감한 것처럼 보이기 때문이다.</li>
    <li>전용면적이 없는 건은 거래량에는 포함하되 단가 계산에서는 제외했다.</li>
    <li id="yoy-note"></li>
    <li id="geo-note" hidden></li>
  </ul>
  <div style="margin-top:10px" id="gen"></div>
</footer>

</div>
<script id="data" type="application/json">__DATA__</script>
<script id="geo" type="application/json">__GEO__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const GEO = (() => { const el = document.getElementById('geo');
  const t = el ? el.textContent.trim() : ''; return t ? JSON.parse(t) : null; })();
const $ = s => document.querySelector(s);

/* ---------- 표시 형식 ---------- */
const nf = n => n == null ? '–' : n.toLocaleString('ko-KR');
function fmtAmount(manwon){                       // 만원 -> 억 표기
  if (manwon == null) return '–';
  if (manwon >= 10000) return (manwon/10000).toFixed(manwon >= 100000 ? 0 : 1) + '억';
  return nf(manwon) + '만';
}
function pct(v){
  if (v == null) return '<span class="muted">–</span>';
  const cls = v > 0 ? 'up' : (v < 0 ? 'down' : 'muted');
  const sign = v > 0 ? '+' : '';
  return `<span class="${cls}">${sign}${v.toFixed(1)}%</span>`;
}
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const shortName = s => String(s).replace('특별시','').replace('광역시','').replace('경기도 ','');

/* ---------- 상태 ---------- */
let tab = 'overview';
let sido = 'ALL';
let sortKey = 'median_ppp', sortDir = -1;
let query = '';
let dealType = 'all';          // 'all' | 'broker' (직거래 제외)
let rhTab = 'highs';           // 'highs' | 'lows'
const rhSort = {key: null, dir: -1};
const rebuildSort = {key: null, dir: -1};
const anomSort = {key: null, dir: -1};
// anomaly_flags() 가 올리는 조건: 이 둘 중 하나는 꼭 있어야 한다(나머지는 거들 뿐).
const ANCHOR_FLAGS = new Set(['시세괴리', '등기지연']);
const jeonseSort = {key: 'jeonse_ratio_pct', dir: -1};
const renewalSort = {key: 'over_cap_pct', dir: -1};
const conversionSort = {key: 'median_pct', dir: -1};
const partySort = {key: 'net_corp_sell_pct', dir: -1};
let chartMode = 'month';       // 'month' | 'week'
// 예산 조건은 개요의 "예산으로 찾기"와 지도의 "예산 도달률"이 함께 쓴다.
// 두 화면이 서로 다른 예산을 보고 있으면 같은 질문에 다른 답이 나온다.
const BST = {budget: 80000, area: 84};

// 전체본과 중개거래본은 같은 모양이라 뷰만 갈아끼운다.
function V(){ return (dealType === 'broker' && D.broker) ? D.broker : D; }

// 시도 탭을 고르면 그 값만 담은 같은 모양의 구조체로 갈아끼운다. by_sido 가 없거나
// 그 시도 표본이 모자라 못 낸 지표는 전체값을 그대로 보여준다(없는 값을 지어내지 않는다).
function byS(obj){
  if (!obj || sido === 'ALL') return obj;
  return (obj.by_sido && obj.by_sido[sido]) || obj;
}

function monthlyFor(s){
  const v = V();
  if (s === 'ALL') return v.monthly;
  const e = v.sido.find(x => x.sido === s);
  return e ? e.monthly : [];
}
function overallFor(s){
  const v = V();
  if (s === 'ALL') return {count:v.kpi.total_deals, median_ppp:v.kpi.median_ppp,
                           median_amount:v.kpi.median_amount, avg_area:v.kpi.avg_area};
  const e = v.sido.find(x => x.sido === s);
  return e ? e : {count:0, median_ppp:null, median_amount:null, avg_area:null};
}
// 서울·인천·경기 말고 "검단신도시"처럼 시군구보다 좁은 택지지구도 같은 필터
// 자리에 들어온다 - D.sido 행에 umd_rows 가 있으면 그게 그 표식이다(시도 행에는
// 없다). 표는 그 경우 시군구 대신 법정동으로 보여줘야 해서 regionsFor 만 따로 뗀다.
function specialRow(s){
  if (s === 'ALL') return null;
  const e = V().sido.find(x => x.sido === s);
  return (e && e.umd_rows) ? e : null;
}
function regionsFor(s){
  const sp = specialRow(s);
  if (sp) return query ? sp.umd_rows.filter(r => r.umd.includes(query)) : sp.umd_rows;
  const all = V().regions;
  const rows = s === 'ALL' ? all : all.filter(r => r.sido === s);
  return query ? rows.filter(r => r.region.includes(query)) : rows;
}
function change(cur, prev){
  if (prev == null || !prev || cur == null) return null;
  return (cur - prev) / prev * 100;
}

/* ---------- 탭 ---------- */
function switchTab(name){
  if (name === 'map' && !GEO) return;
  tab = name;
  $('#tabs').querySelectorAll('.tab').forEach(b =>
    b.setAttribute('aria-selected', String(b.dataset.tab === name)));
  $('#pane-overview').hidden = name !== 'overview';
  if ($('#pane-map')) $('#pane-map').hidden = name !== 'map';
  $('#pane-watch').hidden = name !== 'watch';
  // 지도는 숨겨진 동안 그려도 소용없다. 보이는 시점에 그린다.
  if (name === 'map') renderMap();
  if (name === 'watch') renderWatchList();
}

/* 개요 안의 2차 탭(시세/전월세/신뢰성·확인/도구) - 데이터는 그대로이고
   보여줄 묶음만 가린다. 묶음을 숨겨도 안의 카드별 display:none 로직은
   그대로 유지되니(데이터 없는 카드는 계속 안 보임) 서로 부딪히지 않는다. */
function switchOvGroup(name){
  $('#ovtabs').querySelectorAll('.tab').forEach(b =>
    b.setAttribute('aria-selected', String(b.dataset.ovgroup === name)));
  document.querySelectorAll('.ovgroup').forEach(g =>
    g.hidden = g.dataset.ovgroup !== name);
}

/* ---------- 필터 ---------- */
function renderFilters(){
  const opts = [['ALL','수도권 전체'], ...D.sido.map(s => [s.sido, s.sido])];
  $('#filters').innerHTML = opts.map(([v,label]) =>
    `<button class="chip" data-sido="${esc(v)}" aria-pressed="${v===sido}">${esc(label)}</button>`
  ).join('');
  $('#filters').querySelectorAll('.chip').forEach(b =>
    b.onclick = () => { sido = b.dataset.sido; renderAll(); });

  if (!D.broker){ $('#dealfilters').innerHTML = ''; return; }
  const dt = byS(D.deal_type);
  const dealOpts = [
    ['all', `전체 거래 (${nf(overallFor(sido).count)}건)`],
    ['broker', `중개거래만 (직거래 ${dt.direct_share_pct}% 제외)`],
  ];
  $('#dealfilters').innerHTML = dealOpts.map(([v,label]) =>
    `<button class="chip" data-deal="${v}" aria-pressed="${v===dealType}">${esc(label)}</button>`
  ).join('');
  $('#dealfilters').querySelectorAll('.chip').forEach(b =>
    b.onclick = () => { dealType = b.dataset.deal; renderAll(); });
}

/* ---------- KPI ---------- */
function renderKpi(){
  const ov = overallFor(sido), ms = monthlyFor(sido);
  const latest = ms[ms.length-1] || {};
  // 비교 기준은 최신월이 아니라 마지막 "확정월"이다. 최신월은 신고 지연으로 거래량이
  // 덜 잡힌 잠정치라, 확정된 전월/전년동월과 맞대면 실제로 줄지 않았는데도 급감으로 보인다.
  const ri = (() => { for (let i = ms.length-1; i >= 0; i--) if (!ms[i].provisional) return i;
                      return ms.length-1; })();
  const ref = ms[ri] || {}, prev = ms[ri-1] || {};
  // 전년 동월 = 기준월보다 12개월 앞. 13개월 이상 수집했을 때만 존재한다.
  // 기준월의 12개월 전까지 있어야 하므로 최소 15개월(=12+잠정 2+1) 수집이 필요하다
  const yoy = ri >= 12 ? ms[ri-12] : null;

  const cards = [
    {label:`거래건수 (${V().kpi.period_from} ~ ${V().kpi.period_to})`,
     value:nf(ov.count), unit:'건',
     foot:`기준월 ${ref.ym||'–'} ${nf(ref.count)}건 · 전월비 ${pct(change(ref.count, prev.count))}`
        + `<br><span class="muted">최신월 ${latest.ym||'–'} ${nf(latest.count)}건(잠정)</span>`},
    {label:'중위 평당가',
     value:nf(ov.median_ppp), unit:'만원/평',
     foot:`기준월 ${nf(ref.median_ppp)}만원 · 전월비 ${pct(change(ref.median_ppp, prev.median_ppp))}`
        + `<br><span class="muted">최신월 ${nf(latest.median_ppp)}만원(잠정)</span>`},
    {label:'중위 거래가',
     value:fmtAmount(ov.median_amount), unit:'',
     foot:`평균 전용 ${ov.avg_area ?? '–'}㎡`},
  ];

  // 전년 동월 비교는 13개월 이상 모아야 가능하다. 그전까지는 빈 카드를 두는 대신
  // 같은 자리에 "전월비 평당가가 오른/내린 시군구 수"를 보여준다.
  if (yoy){
    cards.push({label:`전년 동월 대비 (${ref.ym} vs ${yoy.ym})`,
      value: pct(change(ref.median_ppp, yoy.median_ppp)), unit:'평당가',
      foot: `거래량 ${pct(change(ref.count, yoy.count))}`});
  } else if (specialRow(sido)) {
    // 법정동 랭킹(umd_rows)에는 전월비(mom_ppp_pct)가 없다 - 시군구 랭킹과
    // 달리 월별 비교 로직을 따로 안 태운다. 상승/하락 집계 대신 집계 대상
    // 법정동 수만 보여준다.
    const rows = regionsFor(sido);
    cards.push({label:'집계 대상 법정동',
      value:nf(rows.length), unit:'개',
      foot:'거래 10건 이상인 법정동만 센다'});
  } else {
    const rows = regionsFor(sido);
    const up = rows.filter(r => r.mom_ppp_pct > 0).length;
    const down = rows.filter(r => r.mom_ppp_pct < 0).length;
    cards.push({label:'전월비 평당가 상승 시군구',
      value:`<span class="up">${up}</span><span class="muted"> / ${rows.length}</span>`,
      unit:'개',
      foot:`하락 <span class="down">${down}</span>개 · `
         + `보합·산출불가 ${rows.length - up - down}개`});
  }
  $('#kpis').innerHTML = cards.map(c => `<div class="card kpi">
      <div class="label">${c.label}</div>
      <div class="value">${c.value}<span class="unit">${c.unit}</span></div>
      <div class="foot">${c.foot}</div>
    </div>`).join('');
}

/* ---------- 차트 ----------
   월간과 주간을 같은 그림으로 그린다. 월별 차트는 최신 달이 아직 열흘밖에 안 지났어도
   반토막으로 보이는데, 주 단위로 끊으면 그 착시가 없다. */
function weeklyFor(s){
  const v = V();
  if (s === 'ALL') return (v.weekly || {}).weeks || [];
  const e = v.sido.find(x => x.sido === s);
  return e && e.weekly ? e.weekly.weeks : [];
}

function renderChart(){
  if (chartMode === 'week') return renderWeekChart();
  $('#chart-title').textContent = '월별 거래량 · 중위 평당가';
  $('#lg-band').hidden = false;
  // 이 선은 그달에 무엇이 거래됐는지에 끌려간다. 바로 아래 카드가 그 효과를 빼고
  // 다시 잰 값인데, 방향이 반대로 나올 수도 있어 여기서 미리 짚어 준다.
  const mi = D.matched_index;
  $('#chart-note').innerHTML = !mi ? '' :
    `이 중위 평당가는 그달에 <b>무엇이 거래됐는지</b>에 함께 끌려간다(진폭 ${mi.raw_span_pct}%). `
    + `구성 효과를 뺀 값은 <a href="#mi-card" style="color:var(--accent)">바로 아래 카드</a>에 있다`
    + `(진폭 ${mi.span_pct}%).`;
  const ms = monthlyFor(sido);
  const W = 860, H = 300, ml = 52, mr = 58, mt = 16, mb = 42;
  const iw = W - ml - mr, ih = H - mt - mb;
  if (!ms.length){ $('#chart').innerHTML = '<p class="sub">데이터 없음</p>'; return; }

  const maxCount = Math.max(...ms.map(m => m.count), 1);
  const ppps = ms.flatMap(m => [m.median_ppp, m.p25_ppp, m.p75_ppp]).filter(v => v != null);
  const pMax = ppps.length ? Math.max(...ppps) : 1;
  const pMin = ppps.length ? Math.min(...ppps) : 0;
  // 가격 축은 0부터 그리면 변동이 안 보인다. 최소~최대에 10% 여백만 준다.
  const pad = Math.max((pMax - pMin) * 0.35, pMax * 0.03);
  const pLo = Math.max(0, pMin - pad), pHi = pMax + pad;

  const bw = iw / ms.length;
  const x = i => ml + bw * i + bw * 0.5;
  const yC = v => mt + ih - (v / maxCount) * ih;
  const yP = v => mt + ih - ((v - pLo) / (pHi - pLo || 1)) * ih;

  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="월별 거래량과 중위 평당가 추이">`;
  // 가로 그리드 + 좌우 축 눈금
  for (let t = 0; t <= 4; t++){
    const y = mt + ih - (ih * t / 4);
    svg += `<line class="gridline" x1="${ml}" y1="${y}" x2="${ml+iw}" y2="${y}"/>`;
    svg += `<text class="axis-text" x="${ml-8}" y="${y+4}" text-anchor="end">${nf(Math.round(maxCount*t/4))}</text>`;
    svg += `<text class="axis-text" x="${ml+iw+8}" y="${y+4}">${nf(Math.round(pLo+(pHi-pLo)*t/4))}</text>`;
  }
  // 막대(거래량)
  ms.forEach((m, i) => {
    const h = ih - (yC(m.count) - mt);
    svg += `<rect class="bar${m.provisional?' prov':''}" x="${ml+bw*i+bw*0.18}" y="${yC(m.count)}"`
         + ` width="${bw*0.64}" height="${Math.max(h,0)}" rx="3"><title>${m.ym} 거래 ${nf(m.count)}건`
         + `${m.provisional?' (잠정)':''}</title></rect>`;
  });
  // 사분위 밴드(25~75%). 중위선만 그리면 "강남구 10,909만원/평" 같은 한 줄이
  // 7,500짜리와 14,200짜리를 뭉갠 값이라는 사실이 화면에서 사라진다.
  const band = ms.filter(m => m.p25_ppp != null && m.p75_ppp != null);
  if (band.length > 1){
    const top = ms.map((m,i) => m.p75_ppp == null ? null : [x(i), yP(m.p75_ppp)]).filter(Boolean);
    const bot = ms.map((m,i) => m.p25_ppp == null ? null : [x(i), yP(m.p25_ppp)]).filter(Boolean);
    const d = top.map((p,i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' ')
      + ' ' + bot.reverse().map(p => 'L' + p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' ') + ' Z';
    svg += `<path class="band" d="${d}"><title>25~75% 구간</title></path>`;
  }

  // 선(중위 평당가) — 확정 구간과 잠정 구간을 나눠 그린다
  const pts = ms.map((m,i) => m.median_ppp == null ? null : [x(i), yP(m.median_ppp)]);
  const firstProv = ms.findIndex(m => m.provisional);
  const solid = pts.slice(0, firstProv < 0 ? pts.length : firstProv + 1).filter(Boolean);
  const dashed = (firstProv < 0 ? [] : pts.slice(firstProv)).filter(Boolean);
  const path = a => a.map((p,i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' ');
  if (solid.length > 1) svg += `<path class="pline" d="${path(solid)}"/>`;
  if (dashed.length > 1) svg += `<path class="pline prov" d="${path(dashed)}"/>`;
  ms.forEach((m,i) => {
    if (m.median_ppp == null) return;
    svg += `<circle class="pdot" cx="${x(i)}" cy="${yP(m.median_ppp)}" r="3.4">`
         + `<title>${m.ym} 중위 평당가 ${nf(m.median_ppp)}만원</title></circle>`;
  });
  // x축 라벨 (좁으면 격월)
  const step = ms.length > 8 ? 2 : 1;
  ms.forEach((m,i) => {
    if (i % step && i !== ms.length-1) return;
    svg += `<text class="axis-text" x="${x(i)}" y="${mt+ih+18}" text-anchor="middle">${m.ym.slice(2)}</text>`;
  });
  svg += `<text class="axis-text" x="${ml}" y="${H-6}" text-anchor="start">건수</text>`;
  svg += `<text class="axis-text" x="${ml+iw}" y="${H-6}" text-anchor="end">만원/평</text>`;
  svg += `</svg>`;
  $('#chart').innerHTML = svg;
}

function renderWeekChart(){
  const ws = weeklyFor(sido);
  $('#chart-title').textContent = '주별 거래량 · 중위 평당가 (계약일 기준)';
  $('#lg-band').hidden = true;          // 주간은 사분위를 내지 않는다
  if (!ws.length){ $('#chart').innerHTML = '<p class="sub">주간 데이터 없음</p>'; return; }

  const W = 860, H = 300, ml = 52, mr = 58, mt = 16, mb = 42;
  const iw = W-ml-mr, ih = H-mt-mb;
  const maxC = Math.max(...ws.map(w => w.count), 1);
  const ppps = ws.map(w => w.median_ppp).filter(v => v != null);
  const pMax = ppps.length ? Math.max(...ppps) : 1, pMin = ppps.length ? Math.min(...ppps) : 0;
  const pad = Math.max((pMax-pMin)*0.35, pMax*0.03);
  const pLo = Math.max(0, pMin-pad), pHi = pMax+pad;
  const bw = iw/ws.length;
  const x = i => ml + bw*i + bw*0.5;
  const yC = v => mt + ih - (v/maxC)*ih;
  const yP = v => mt + ih - ((v-pLo)/((pHi-pLo)||1))*ih;

  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="주별 거래량과 중위 평당가">`;
  for (let t = 0; t <= 4; t++){
    const y = mt + ih - ih*t/4;
    svg += `<line class="gridline" x1="${ml}" y1="${y}" x2="${ml+iw}" y2="${y}"/>`
        +  `<text class="axis-text" x="${ml-8}" y="${y+4}" text-anchor="end">${nf(Math.round(maxC*t/4))}</text>`
        +  `<text class="axis-text" x="${ml+iw+8}" y="${y+4}">${nf(Math.round(pLo+(pHi-pLo)*t/4))}</text>`;
  }
  ws.forEach((w,i) => {
    const h = ih - (yC(w.count) - mt);
    svg += `<rect class="bar${w.provisional?' prov':''}" x="${ml+bw*i+bw*0.16}" y="${yC(w.count)}"`
        +  ` width="${bw*0.68}" height="${Math.max(h,0)}" rx="2"><title>${w.week} 주 ${nf(w.count)}건`
        +  `${w.provisional?' (아직 차오르는 중)':''}</title></rect>`;
  });
  const pts = ws.map((w,i) => w.median_ppp == null ? null : [x(i), yP(w.median_ppp)]);
  const firstProv = ws.findIndex(w => w.provisional);
  const path = a => a.map((p,i) => (i?'L':'M')+p[0].toFixed(1)+' '+p[1].toFixed(1)).join(' ');
  const solid = pts.slice(0, firstProv < 0 ? pts.length : firstProv+1).filter(Boolean);
  const dashed = (firstProv < 0 ? [] : pts.slice(firstProv)).filter(Boolean);
  if (solid.length > 1) svg += `<path class="pline" d="${path(solid)}"/>`;
  if (dashed.length > 1) svg += `<path class="pline prov" d="${path(dashed)}"/>`;
  ws.forEach((w,i) => { if (w.median_ppp == null) return;
    svg += `<circle class="pdot" cx="${x(i)}" cy="${yP(w.median_ppp)}" r="2.6">`
        +  `<title>${w.week} 주 ${nf(w.median_ppp)}만원/평</title></circle>`; });
  const step = Math.ceil(ws.length/9);
  ws.forEach((w,i) => { if (i % step && i !== ws.length-1) return;
    svg += `<text class="axis-text" x="${x(i)}" y="${mt+ih+18}" text-anchor="middle">${w.week.slice(5)}</text>`; });
  svg += `<text class="axis-text" x="${ml}" y="${H-6}">건수</text>`
      +  `<text class="axis-text" x="${ml+iw}" y="${H-6}" text-anchor="end">만원/평</text></svg>`;
  $('#chart').innerHTML = svg;
  const wk = (V().weekly || {});
  $('#chart-note').textContent = wk.note || '';
}

/* ---------- 구성 효과를 뺀 가격 지수 ----------
   위 차트의 중위 평당가는 그달에 "무엇이 거래됐는지"에 끌려간다. 같은 단지 x 같은
   타입끼리만 견준 지수를 나란히 그려 그 차이를 눈으로 보게 한다. 두 선이 갈라지는
   구간이 곧 구성 효과의 크기다. */
function renderMatchedIndex(){
  const mi = byS(D.matched_index);
  if (!mi || mi.rows.length < 3){ $('#mi-card').style.display = 'none'; return; }
  $('#mi-card').style.display = '';
  const rows = mi.rows;
  const W = 860, H = 300, ml = 46, mr = 58, mt = 16, mb = 40;
  const iw = W-ml-mr, ih = H-mt-mb;
  const vals = rows.flatMap(r => [r.index, r.raw_index]).filter(v => v != null);
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = Math.max((hi-lo)*0.08, 2);
  const x = i => ml + (iw/Math.max(rows.length-1,1))*i;
  const y = v => mt + ih - ((v-(lo-pad))/((hi+pad)-(lo-pad) || 1))*ih;

  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="구성 효과를 뺀 가격 지수와 월별 중위 평당가 비교">`;
  for (let t = 0; t <= 4; t++){
    const v = (lo-pad) + ((hi+pad)-(lo-pad))*t/4;
    svg += `<line class="gridline" x1="${ml}" y1="${y(v)}" x2="${ml+iw}" y2="${y(v)}"/>`
        +  `<text class="axis-text" x="${ml-8}" y="${y(v)+4}" text-anchor="end">${v.toFixed(0)}</text>`;
  }
  svg += `<line x1="${ml}" y1="${y(100)}" x2="${ml+iw}" y2="${y(100)}" stroke="var(--muted)"`
      +  ` stroke-dasharray="4 4" opacity=".55"/>`;
  const path = (key, color, width, dash) => {
    const pts = rows.map((r,i) => r[key] == null ? null : [x(i), y(r[key])]).filter(Boolean);
    if (pts.length < 2) return '';
    return `<path d="${pts.map((p,i)=>(i?'L':'M')+p[0].toFixed(1)+' '+p[1].toFixed(1)).join(' ')}"`
      + ` fill="none" stroke="${color}" stroke-width="${width}"`
      + (dash ? ` stroke-dasharray="${dash}"` : '') + ` stroke-linejoin="round"/>`;
  };
  svg += path('raw_index', 'var(--muted)', 1.8, '5 4');
  svg += path('index', 'var(--up)', 2.4);
  rows.forEach((r,i) => {
    if (r.index == null) return;
    svg += `<circle cx="${x(i).toFixed(1)}" cy="${y(r.index).toFixed(1)}" r="${r.thin?2:3.2}"`
        +  ` fill="${r.thin ? 'var(--muted)' : 'var(--up)'}"><title>${r.ym} 지수 ${r.index}`
        +  `${r.pairs != null ? ` (매칭 ${nf(r.pairs)}쌍${r.thin ? ', 표본 부족 - 지수 유지' : ''})` : ''}`
        +  `</title></circle>`;
  });
  const step = Math.ceil(rows.length/8);
  rows.forEach((r,i) => { if (i % step && i !== rows.length-1) return;
    svg += `<text class="axis-text" x="${x(i)}" y="${mt+ih+18}" text-anchor="middle">${r.ym.slice(2)}</text>`; });
  svg += `<text class="axis-text" x="${ml}" y="${H-6}">${esc(rows[0].ym)} = 100</text></svg>`;
  $('#mi-chart').innerHTML = svg;

  const last = [...rows].reverse().find(r => !r.thin) || rows[rows.length-1];
  const lastRaw = [...rows].reverse().find(r => r.raw_index != null);
  $('#mi-note').innerHTML =
    `월별 중위 평당가는 그달에 <b>무엇이 거래됐는지</b>에 끌려간다. 강남이 많이 거래된 달은 `
    + `수도권 전체가 오른 것처럼, 외곽이 많이 거래된 달은 내린 것처럼 보인다. `
    + `같은 단지 × 같은 전용타입끼리만 짝지어 다시 재면 그 효과가 빠진다 — `
    + `<b style="color:var(--text)">${esc(last.ym)} 기준 ${last.index}</b>`
    + (lastRaw ? ` <span class="muted">(중위 평당가로는 ${lastRaw.raw_index})</span>` : '') + `.`;
  $('#mi-warn').innerHTML =
    `진폭으로 보면 중위 평당가가 <b>${mi.raw_span_pct}%</b>, 매칭 지수가 `
    + `<b>${mi.span_pct}%</b>다. 그 차이가 곧 구성 효과의 크기다. `
    + `<br>인접한 두 달 모두 거래가 있는 조합만 쓰고, 매칭이 ${mi.min_pairs}쌍 미만이거나 `
    + `거래가 ${nf(mi.min_month_rows)}건(월 중위의 ${Math.round(mi.min_month_share*100)}%) 미만인 달은 `
    + `지수를 움직이지 않고 그대로 둔다 — 표본이 없는 달에 값을 지어내지 않기 위해서다. `
    + `<span class="muted">이 지수는 "거래된 단지들"의 가격 변화이지 재고 전체가 아니다. `
    + `거래가 뜸한 단지는 애초에 들어오지 못한다.</span>`;
}

/* ---------- 해제(취소) 거래 ---------- */
function renderCancels(){
  const c = byS(D.cancels);
  if (!c || !c.median_days){ $('#cancel-card').style.display = 'none'; return; }
  $('#cancel-card').style.display = '';
  $('#cancel-note').innerHTML =
    `이번 집계에서 해제된 <b style="color:var(--text)">${nf(c.canceled)}건</b>을 따로 봤다. `
    + `계약에서 해제까지 <b style="color:var(--text)">중위 ${c.median_days}일</b> `
    + `(25~75% ${c.p25_days}~${c.p75_days}일)이고, `
    + `<b style="color:var(--text)">${c.within_30d_pct}%</b>가 30일 안에 취소됐다.`;

  const vs = c.vs_live_median_pct;
  const rows = [
    ['30일 이내 취소', c.within_30d_pct, `${c.within_30d_pct}% · ${nf(c.measured_days)}건 측정`],
    ['정상 거래 대비 가격', vs == null ? null : Math.abs(vs),
     vs == null ? '–' : `${vs > 0 ? '+' : ''}${vs}% · ${nf(c.compared)}건 비교`],
  ];
  const max = Math.max(...rows.map(r => r[1] || 0), 1);
  $('#cancel-dist').innerHTML = rows.map(([label, v, text]) => `<div class="dist-row">
      <div>${esc(label)}</div>
      <div class="track"><div class="fill" style="width:${v == null ? 0 : (v/max*100).toFixed(1)}%"></div></div>
      <div class="dist-val"><b style="color:var(--text)">${esc(text)}</b></div>
    </div>`).join('');

  // 실측 결과를 그대로 적는다. 의혹을 확인해 주지도, 없는 결론을 만들지도 않는다.
  const verdict = vs == null ? ''
    : Math.abs(vs) < 1
      ? `해제된 거래의 값은 같은 단지·타입의 정상 거래 중위와 <b>사실상 같았다(${vs > 0 ? '+' : ''}${vs}%)</b>. `
        + `"높은 값에 신고했다 취소해 시세를 띄운다"는 이야기가 있는데, 적어도 이번 집계에서는 `
        + `해제 거래가 정상 거래보다 높았다는 흔적이 보이지 않는다.`
      : `해제된 거래의 값은 같은 단지·타입의 정상 거래 중위 대비 `
        + `<b>${vs > 0 ? '+' : ''}${vs}%</b>였다.`;
  $('#cancel-warn').innerHTML = verdict
    + ` <span class="muted">단순 변심·자금 사정·계약 분쟁이 모두 섞여 있어 원인을 가릴 수 없다. `
    + `이 숫자 하나로 어느 쪽도 단정할 수 없다.</span>`;
}

/* ---------- 거래 확정도 (등기완료율) ---------- */
function renderSettlement(){
  const s = byS(D.settlement);
  if (!s || !s.months.some(m => m.rate_pct != null)){ $('#settle-card').style.display = 'none'; return; }
  $('#settle-card').style.display = '';
  $('#settle-note').innerHTML =
    `계약에서 소유권 이전 등기까지 <b style="color:var(--text)">중위 ${s.overall_median_days}일</b> `
    + `(25~75% ${s.p25_days}~${s.p75_days}일, ${nf(s.measured)}건 실측). `
    + `아래는 각 달의 계약 중 등기가 확인된 비율이다. `
    + `<b style="color:var(--text)">"최근 2개월은 잠정"이라는 규칙을 관측값으로 바꾼 것</b>이다.`;
  const rows = s.months.filter(m => m.total >= s.min_rows);
  $('#settle').innerHTML = rows.map(m => {
    const v = m.rate_pct ?? 0;
    // 확정도가 낮을수록 붉게. 색이 "이 달은 아직 덜 여물었다"를 대신 말한다.
    const col = v >= 90 ? 'var(--down)' : v >= 50 ? 'var(--accent)' : 'var(--up)';
    return `<div class="dist-row">
      <div>${esc(m.ym)}</div>
      <div class="track"><div class="fill" style="width:${v.toFixed(1)}%;background:${col};opacity:.6"></div></div>
      <div class="dist-val"><b style="color:var(--text)">${v.toFixed(1)}%</b>
        · ${nf(m.registered)}/${nf(m.total)}건${m.median_days != null
          ? ` · 중위 ${m.median_days}일`
          : (m.days_biased ? ' · <span class="muted">소요일 산출 보류</span>' : '')}</div>
    </div>`;
  }).join('');
  $('#settle-warn').innerHTML =
    `<b>이 값을 시장 지표로 읽으면 안 된다.</b> 최근 달의 완료율이 낮은 것은 등기가 안 될 `
    + `거래여서가 아니라 아직 등기할 시간이 지나지 않았기 때문이다. 해제율과 같은 종류의 `
    + `관측 편향이라, "요즘 등기가 잘 안 된다"로 읽어서는 안 된다. `
    + `뒤집어 보는 것이 맞다 — 완료율이 낮은 달일수록 앞으로 값이 더 움직일 여지가 크다. `
    + `<br>완료율이 ${s.days_min_rate}% 미만인 달은 소요일을 내지 않는다. 그 달에 등기가 `
    + `확인된 건은 유난히 빨리 끝난 것들뿐이라, 중위값을 내면 실제보다 짧게 나온다 `
    + `(완료율 3.6%인 달을 그대로 계산하면 "중위 2일"이 된다).`;
}

/* ---------- 매도자 · 매수자 구성 ---------- */
function renderParty(){
  const p = byS(D.party);
  if (!p || !p.seller){ $('#party-card').style.display = 'none'; return; }
  $('#party-card').style.display = '';
  const sc = p.seller['법인'], bc = p.buyer['법인'];
  $('#party-note').innerHTML =
    `법인 <b style="color:var(--text)">매도 ${sc ? sc.pct : 0}%</b> vs `
    + `<b style="color:var(--text)">매수 ${bc ? bc.pct : 0}%</b> — `
    + (sc && bc && sc.pct > bc.pct
        ? `법인이 <b style="color:var(--text)">순매도</b> 쪽이다(차이 ${(sc.pct-bc.pct).toFixed(2)}%p).`
        : `법인 매수·매도 비중이 비슷하다.`);

  const order = ['개인','법인','공공기관','기타','미상'];
  const keys = order.filter(k => p.seller[k] || p.buyer[k]);
  $('#party').innerHTML = keys.map(k => {
    const s = p.seller[k] || {count:0, pct:0}, b = p.buyer[k] || {count:0, pct:0};
    const max = Math.max(s.pct, b.pct, 0.01);
    // 개인이 98%라 같은 축으로 그리면 나머지가 보이지 않는다. 행마다 자기 최대로 맞춘다.
    return `<div class="dist-row">
      <div>${esc(k)}</div>
      <div class="track" style="display:flex;flex-direction:column;gap:2px;height:26px;background:none">
        <div style="flex:1;background:var(--panel-2);border-radius:3px;overflow:hidden">
          <div class="fill" style="width:${(s.pct/max*100).toFixed(1)}%;background:var(--up)"></div></div>
        <div style="flex:1;background:var(--panel-2);border-radius:3px;overflow:hidden">
          <div class="fill" style="width:${(b.pct/max*100).toFixed(1)}%;background:var(--down)"></div></div>
      </div>
      <div class="dist-val">매도 <b style="color:var(--text)">${s.pct}%</b> (${nf(s.count)}) ·
        매수 <b style="color:var(--text)">${b.pct}%</b> (${nf(b.count)})</div>
    </div>`;
  }).join('');

  // 법인 매도 비중 추이
  const ms = p.monthly.filter(m => m.seller_corp_pct != null);
  if (ms.length > 1){
    const W = 860, H = 170, ml = 46, mr = 20, mt = 12, mb = 34;
    const iw = W-ml-mr, ih = H-mt-mb;
    const vals = ms.flatMap(m => [m.seller_corp_pct, m.buyer_corp_pct]).filter(v => v != null);
    const hi = Math.max(...vals, 0.5) * 1.15;
    const x = i => ml + (iw/(ms.length-1))*i;
    const y = v => mt + ih - (v/hi)*ih;
    let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="법인 매도·매수 비중 추이">`;
    for (let t = 0; t <= 3; t++){
      const yy = mt + ih - ih*t/3;
      svg += `<line class="gridline" x1="${ml}" y1="${yy}" x2="${ml+iw}" y2="${yy}"/>`
          +  `<text class="axis-text" x="${ml-8}" y="${yy+4}" text-anchor="end">${(hi*t/3).toFixed(1)}%</text>`;
    }
    const line = (key, cls) => {
      const pts = ms.map((m,i) => m[key] == null ? null : [x(i), y(m[key])]).filter(Boolean);
      return pts.length < 2 ? '' :
        `<path class="pline" style="stroke:var(--${cls})" d="${pts.map((q,i)=>(i?'L':'M')+q[0].toFixed(1)+' '+q[1].toFixed(1)).join(' ')}"/>`
        + pts.map(q => `<circle cx="${q[0].toFixed(1)}" cy="${q[1].toFixed(1)}" r="2.8" fill="var(--${cls})"/>`).join('');
    };
    svg += line('seller_corp_pct','up') + line('buyer_corp_pct','down');
    const step = ms.length > 8 ? 2 : 1;
    ms.forEach((m,i) => { if (i % step && i !== ms.length-1) return;
      svg += `<text class="axis-text" x="${x(i)}" y="${mt+ih+18}" text-anchor="middle">${m.ym.slice(2)}</text>`; });
    svg += '</svg>';
    $('#party-chart').innerHTML =
      `<div class="legend" style="margin-bottom:6px">
         <span><i style="background:var(--up)"></i>법인 매도 비중</span>
         <span><i style="background:var(--down)"></i>법인 매수 비중</span></div>` + svg;
  }
  renderSortChips($('#party-region-sort'),
    [['net_corp_sell_pct','법인 순매도'], ['seller_corp_pct','법인 매도'],
     ['buyer_corp_pct','법인 매수'], ['count','건수']], partySort, renderParty);
  const regions = sortRows(p.regions, partySort.key, partySort.dir).slice(0, 15);
  const maxPR = Math.max(...regions.map(x => Math.abs(x[partySort.key] || 0)), 1);
  $('#party-regions').innerHTML = regions.map(x => `<div class="dist-row">
      <div style="font-size:12.5px">${esc(shortName(x.region))}</div>
      <div class="track"><div class="fill" style="width:${(Math.abs(x[partySort.key] || 0)/maxPR*100).toFixed(1)}%"></div></div>
      <div class="dist-val">순매도 <b style="color:var(--text)">${x.net_corp_sell_pct > 0 ? '+' : ''}${x.net_corp_sell_pct}%p</b>
        · 매도 ${x.seller_corp_pct}% · 매수 ${x.buyer_corp_pct}% · ${nf(x.count)}건</div>
    </div>`).join('') || '<p class="sub">표본 충분한 시군구가 없다.</p>';
  $('#party-foot').innerHTML =
    `거래 ${p.min_rows}건 이상인 시군구만 낸다. `
    + `<span class="muted">법인 매도는 시행사·임대사업자 물량 정리부터 단순 자산 재배치까지 `
    + `원인이 여럿이라, 비중 자체를 호재나 악재로 읽을 수 없다.</span>`;
}

/* ---------- 확인이 필요한 거래 ---------- */
let anomFlag = 'ALL';
const ANOM_COLS = [
  {k:'deal_date', t:'계약일'}, {k:'region', t:'지역'}, {k:'apt', t:'단지'},
  {k:'area_type', t:'전용'}, {k:'amount_manwon', t:'거래가'}, {k:'peer_median', t:'단지 시세'},
  {k:'gap_pct', t:'괴리'}, {t:'신호'},
];
function renderAnomalies(){
  const a = byS(D.anomalies);
  if (!a || !a.rows.length){ $('#anom-card').style.display = 'none'; return; }
  $('#anom-card').style.display = '';
  // 탭 숫자는 목록에 실제로 실린 건수다. 전체 집계 수는 아래 설명에 따로 적는다.
  const sc = a.shown_flag_counts || a.flag_counts;
  const tabs = [['ALL', `전체 ${nf(a.rows.length)}건`],
    ...Object.entries(sc).sort((x,y) => y[1]-x[1]).map(([f,n]) => [f, `${f} ${nf(n)}`])];
  $('#anom-tabs').innerHTML = tabs.map(([v,label]) =>
    `<button class="chip" data-f="${esc(v)}" aria-pressed="${v===anomFlag}">${esc(label)}</button>`).join('');
  $('#anom-tabs').querySelectorAll('.chip').forEach(b =>
    b.onclick = () => { anomFlag = b.dataset.f; renderAnomalies(); });

  const filtered = anomFlag === 'ALL' ? a.rows : a.rows.filter(r => r.flags.includes(anomFlag));
  const rows = sortRows(filtered, anomSort.key, anomSort.dir);
  const allTotals = Object.entries(a.flag_counts).sort((x,y) => y[1]-x[1])
    .map(([f,n]) => `${f} ${nf(n)}`).join(' · ');
  $('#anom-note').innerHTML =
    `${a.window[0]}~${a.window[a.window.length-1]} 계약 중 <b>시세 괴리나 등기 지연이 있으면서 `
    + `다른 신호가 겹친</b> 것은 모두 <b style="color:var(--text)">${nf(a.total)}건</b>(${allTotals}), `
    + `그중 신호가 많이 겹친 순으로 ${nf(a.rows.length)}건만 싣는다 · 지금 표시 ${nf(rows.length)}건. `
    + `시세 괴리는 같은 단지 × 같은 전용타입의 중위가 대비 ${a.discount_pct}% 이상 싼 경우이고, `
    + `${a.peer_window[0]}~${a.peer_window[a.peer_window.length-1]} 안에서만 판정한다. `
    + `등기 지연은 계약 후 ${a.stale_days}일이 지나도록 등기가 없는 경우다.`;
  renderSortHead($('#anom-thr'), ANOM_COLS, anomSort, renderAnomalies);
  // 같은 단지가 날짜만 바뀌어 여러 행 이어지면 블록이 안 보인다 - 단지가 바뀌는
  // 행에만 굵은 구분선을 준다. 닻 신호(시세괴리·등기지연)는 anomaly_flags() 가
  // 올리는 조건의 핵심이라 보조 신호(직거래·법인매도)와 다른 색으로 구분한다.
  let prevGroup = null;
  $('#anom-body').innerHTML = rows.map(r => {
    const group = `${r.region}|${r.apt}`;
    const newGroup = group !== prevGroup;
    prevGroup = group;
    return `<tr${newGroup ? ' style="border-top:2px solid var(--line)"' : ''}>
      <td>${esc(r.deal_date.slice(2))}</td>
      <td>${esc(shortName(r.region))}${r.umd ? ' ' + esc(r.umd) : ''}</td>
      <td class="name">${esc(r.apt || '')}</td>
      <td>${r.area_type ?? '–'}㎡</td>
      <td><b>${fmtAmount(r.amount_manwon)}</b></td>
      <td class="muted">${r.peer_median ? fmtAmount(r.peer_median) : '–'}</td>
      <td>${r.gap_pct == null ? '<span class="muted">–</span>' : pct(r.gap_pct)}</td>
      <td style="text-align:left">${r.flags.map(f =>
        `<span class="hist-item${ANCHOR_FLAGS.has(f) ? ' anchor' : ''}" style="margin-right:3px">${esc(f)}</span>`).join('')}</td>
    </tr>`;
  }).join('')
    || `<tr><td colspan="8" class="muted" style="text-align:center;padding:24px">해당 신호가 없다</td></tr>`;
  $('#anom-warn').innerHTML =
    `<b>이 목록은 위법의 증거가 아니다.</b> 신축 저층, 특약이 붙은 매매, 가족 간 거래, `
    + `단순 신고 오류가 모두 같은 신호를 낸다. 직거래와 법인 매도는 그 자체로는 흔한 일이라 `
    + `(직거래+법인매도만 겹친 경우는 2천 건이 넘어 제외했다) 시세 괴리나 등기 지연이 `
    + `함께 있을 때만 올렸을 뿐이고, 그래도 <b>판단이 아니라 확인의 출발점</b>이다. `
    + `조합별로는 ${Object.entries(a.combo_counts).slice(0,3)
        .map(([k,v]) => `${esc(k)} ${nf(v)}건`).join(' · ')} 순이다.`;
}

/* ---------- 랭킹 테이블 ---------- */
const COLS = [
  {k:'rank',          t:'#',          f:r => r.rank},
  {k:'region',        t:'지역',        f:r => `<span class="name">${esc(r.region)}</span>`},
  {k:'median_ppp',    t:'중위 평당가',   f:r => nf(r.median_ppp)},
  {k:'iqr_ratio_pct',  t:'25~75% 구간',  f:r => r.p25_ppp == null ? '<span class="muted">–</span>'
      : `<span class="muted">${nf(r.p25_ppp)}~${nf(r.p75_ppp)}</span>`},
  {k:'median_amount', t:'중위 거래가',   f:r => fmtAmount(r.median_amount)},
  {k:'count',         t:'거래건수',     f:r => nf(r.count)},
  {k:'share_pct',     t:'비중',        f:r => r.share_pct.toFixed(1) + '%'},
  {k:'avg_area',      t:'평균 전용',    f:r => (r.avg_area ?? '–') + '㎡'},
  {k:'ref_count',     t:'기준월 건수',   f:r => nf(r.ref_count)},
  {k:'mom_count_pct', t:'전월비 건수',   f:r => pct(r.mom_count_pct)},
  {k:'mom_ppp_pct',   t:'전월비 평당가', f:r => pct(r.mom_ppp_pct)},
  {k:'outside_pct',   t:'외지 중개',    f:r => r.outside_pct == null
      ? '<span class="muted">–</span>' : r.outside_pct.toFixed(1) + '%'},
];

// "검단신도시"처럼 택지지구 필터가 활성화되면 시군구 랭킹 대신 법정동 랭킹을
// 보여준다 - umd_ranking() 출력이라 COLS 의 비중·기준월건수·전월비·외지중개는
// 애초에 없다(시군구 단위로만 내는 값들이다).
const UMD_COLS = [
  {k:'rank',           t:'#',         f:r => r.rank},
  {k:'umd',            t:'법정동',      f:r => `<span class="name">${esc(r.umd)}</span>`},
  {k:'median_ppp',     t:'중위 평당가',  f:r => nf(r.median_ppp)},
  {k:'iqr_ratio_pct',  t:'25~75% 구간', f:r => r.p25_ppp == null ? '<span class="muted">–</span>'
      : `<span class="muted">${nf(r.p25_ppp)}~${nf(r.p75_ppp)}</span>`},
  {k:'median_amount',  t:'중위 거래가',  f:r => fmtAmount(r.median_amount)},
  {k:'count',          t:'거래건수',    f:r => nf(r.count)},
  {k:'avg_area',       t:'평균 전용',   f:r => (r.avg_area ?? '–') + '㎡'},
];

function sorted(rows){
  return [...rows].sort((a,b) => {
    const av = a[sortKey], bv = b[sortKey];
    // 값이 없는 행(거래 0건 등)은 정렬 방향과 무관하게 항상 뒤로 보낸다
    if (av == null && bv == null) return 0;
    if (av == null) return 1;
    if (bv == null) return -1;
    if (typeof av === 'string') return av.localeCompare(bv, 'ko') * sortDir;
    return (av - bv) * sortDir;
  });
}

// 시군구 랭킹 말고도 신고가·재건축·확인필요 표에서 같은 방식(열 클릭 -> 정렬)을 또 쓴다.
// 표마다 컬럼 정의와 정렬 상태는 따로 갖고, 실제 비교 규칙만 여기서 공유한다.
function sortRows(rows, key, dir){
  if (!key) return rows;
  return [...rows].sort((a,b) => {
    const av = a[key], bv = b[key];
    if (av == null && bv == null) return 0;
    if (av == null) return 1;
    if (bv == null) return -1;
    if (typeof av === 'string') return av.localeCompare(bv, 'ko') * dir;
    return (av - bv) * dir;
  });
}
// 헤더 그리기 + 클릭 바인딩도 표마다 반복되는 부분만 공유한다.
function renderSortHead(thr, cols, state, rerender){
  thr.innerHTML = cols.map(c => !c.k
    ? `<th style="cursor:default">${c.t}</th>`
    : `<th data-k="${c.k}"${c.k===state.key?` aria-sort="${state.dir<0?'descending':'ascending'}"`:''}>`
      + `${c.t}${c.k===state.key?(state.dir<0?' ▾':' ▴'):''}</th>`
  ).join('');
  thr.querySelectorAll('th[data-k]').forEach(th => th.onclick = () => {
    const k = th.dataset.k;
    if (k === state.key) state.dir *= -1;
    else { state.key = k; state.dir = -1; }
    rerender();
  });
}

// 지역 분포 목록(전세가율·갱신 인상률·전환율·법인 매도)도 같은 방식으로 정렬 칩을 쓴다.
function renderSortChips(container, fields, state, rerender){
  container.innerHTML = fields.map(([k,label]) => `<button class="chip" data-k="${k}"
      aria-pressed="${k===state.key}">${label}${k===state.key?(state.dir<0?' ▾':' ▴'):''}</button>`
    ).join('');
  container.querySelectorAll('.chip').forEach(b => b.onclick = () => {
    const k = b.dataset.k;
    if (k === state.key) state.dir *= -1;
    else { state.key = k; state.dir = -1; }
    rerender();
  });
}

function renderTable(){
  const sp = specialRow(sido);
  const cols = sp ? UMD_COLS : COLS;
  $('#thr').innerHTML = cols.map(c =>
    `<th data-k="${c.k}"${c.k===sortKey?` aria-sort="${sortDir<0?'descending':'ascending'}"`:''}>`
    + `${c.t}${c.k===sortKey?(sortDir<0?' ▾':' ▴'):''}</th>`).join('');
  $('#thr').querySelectorAll('th').forEach(th => th.onclick = () => {
    const k = th.dataset.k;
    if (k === sortKey) sortDir *= -1;
    else { sortKey = k; sortDir = (k === 'region' || k === 'umd' || k === 'rank') ? 1 : -1; }
    renderTable();
  });

  const rows = sorted(regionsFor(sido));
  $('#tb').innerHTML = rows.map(r =>
    `<tr>${cols.map(c => `<td>${c.f(r)}</td>`).join('')}</tr>`).join('')
    || `<tr><td colspan="${cols.length}" class="muted" style="text-align:center;padding:24px">
        조건에 맞는 ${sp ? '법정동' : '지역'}이 없다</td></tr>`;
  $('#tblfoot').textContent = sp
    ? `${rows.length}개 법정동 · ${esc(sido)} 안에서 거래 10건 이상인 법정동만 낸다 · `
      + `순위(#)는 중위 평당가 기준.`
    : `${rows.length}개 시군구 · 순위(#)는 중위 평당가 기준이며 항상 수도권 전체 대상으로 매긴다 · `
      + `증감률은 기준월 ${D.kpi.ref_month}(확정) 대비다.`;
}

function downloadCsv(){
  const sp = specialRow(sido);
  const rows = sorted(regionsFor(sido));
  const head = sp
    ? ['순위','법정동','중위평당가(만원)','중위거래가(만원)','거래건수','25%(만원)','75%(만원)','평균전용(㎡)']
    : ['순위','지역','중위평당가(만원)','중위거래가(만원)','거래건수','비중(%)',
       '25%(만원)','75%(만원)','평균전용(㎡)','기준월건수','전월비건수(%)','전월비평당가(%)',
       '외지중개(%)'];
  const body = rows.map(r => (sp
    ? [r.rank, r.umd, r.median_ppp, r.median_amount, r.count, r.p25_ppp, r.p75_ppp, r.avg_area]
    : [r.rank, r.region, r.median_ppp, r.median_amount, r.count, r.share_pct, r.p25_ppp,
       r.p75_ppp, r.avg_area, r.ref_count, r.mom_count_pct, r.mom_ppp_pct, r.outside_pct])
    .map(v => v == null ? '' : `"${String(v).replace(/"/g,'""')}"`).join(','));
  // 엑셀이 UTF-8을 인식하도록 BOM을 붙인다
  const blob = new Blob(['﻿' + [head.join(','), ...body].join('\r\n')],
                        {type:'text/csv;charset=utf-8'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `아파트실거래_${sp?'법정동':'시군구'}랭킹_${sido==='ALL'?'수도권':sido}_${D.kpi.period_to}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}

/* ---------- 면적 분포 ----------
   막대는 거래 비중으로 그린다. 구간별 중위 평당가는 서로 비슷해서 0 기준 막대로 그리면
   네 개가 거의 같은 길이가 되어 아무것도 읽히지 않는다. 평당가는 숫자로 보여준다. */
function renderDist(){
  const ad = sido === 'ALL' ? D.area_distribution
    : {buckets: (D.area_distribution.by_sido && D.area_distribution.by_sido[sido]) || D.area_distribution.buckets};
  const rows = ad.buckets;
  const total = rows.reduce((s,r) => s + r.count, 0) || 1;
  const maxShare = Math.max(...rows.map(r => r.count / total), 0.01);
  $('#dist').innerHTML = rows.map(r => {
    const share = r.count / total;
    return `<div class="dist-row">
      <div>${esc(r.bucket)}</div>
      <div class="track"><div class="fill" style="width:${(share/maxShare*100).toFixed(1)}%"></div></div>
      <div class="dist-val">${(share*100).toFixed(1)}% · ${nf(r.count)}건 ·
        <b style="color:var(--text)">${nf(r.median_ppp)}</b>만원/평</div>
    </div>`;
  }).join('');
}

/* ---------- 신고가 · 신저가 ---------- */
const RH_COLS = [
  {k:'deal_date', t:'계약일'}, {k:'region', t:'지역'}, {k:'apt', t:'단지'},
  {k:'area_type', t:'전용'}, {k:'floor', t:'층'}, {k:'amount_manwon', t:'거래가'},
  {k:'prev', t:'직전 기록'}, {k:'gap_pct', t:'갱신폭'},
];
function renderRecordHighs(){
  const rh = byS(D.record_highs);
  if (!rh){ return; }
  const tabs = [['highs', `신고가 ${nf(rh.high_count)}건`], ['lows', `신저가 ${nf(rh.low_count)}건`]];
  $('#rhtabs').innerHTML = tabs.map(([v,label]) =>
    `<button class="chip" data-rh="${v}" aria-pressed="${v===rhTab}">${esc(label)}</button>`).join('');
  $('#rhtabs').querySelectorAll('.chip').forEach(b =>
    b.onclick = () => { rhTab = b.dataset.rh; renderRecordHighs(); });

  const rows = sortRows(rh[rhTab] || [], rhSort.key, rhSort.dir);
  $('#rhnote').textContent =
    `${rh.window[0]} ~ ${rh.window[rh.window.length-1]} 계약분 · 단지×전용면적 타입별로 `
    + `직전 거래 4건 이상인 경우만 · 갱신폭 순 상위 ${rows.length}건`;
  renderSortHead($('#rh-thr'), RH_COLS, rhSort, renderRecordHighs);
  const hist = D.complex_history || {};
  $('#rhbody').innerHTML = rows.map((r, i) => `<tr class="rh-row" data-i="${i}">
      <td>${esc(r.deal_date.slice(2))}</td>
      <td>${esc(r.region)}${r.umd ? ' ' + esc(r.umd) : ''}</td>
      <td class="name">${esc(r.apt)}</td>
      <td>${r.area_type}㎡</td>
      <td>${r.floor ?? '–'}층</td>
      <td>${fmtAmount(r.amount_manwon)}</td>
      <td class="muted">${fmtAmount(r.prev)}</td>
      <td>${pct(r.gap_pct)}</td>
    </tr>
    <tr class="rh-detail" data-d="${i}" hidden><td colspan="8"></td></tr>`).join('')
    || `<tr><td colspan="8" class="muted" style="text-align:center;padding:24px">
        해당 기간에 갱신 거래가 없다</td></tr>`;

  // 행을 누르면 그 단지·타입의 거래 궤적을 펼친다. 갱신폭만 봐서는 그게 얼마나
  // 이례적인지 알 수 없어서, 맥락을 같은 자리에 붙인다.
  $('#rhbody').querySelectorAll('.rh-row').forEach(tr => tr.onclick = () => {
    const i = +tr.dataset.i, r = rows[i];
    const detail = $(`#rhbody .rh-detail[data-d="${i}"]`);
    if (!detail.hidden){ detail.hidden = true; return; }
    const key = `${lawdOf(r.region)}|${r.apt}|${r.area_type}`;
    const h = hist[key];
    detail.querySelector('td').innerHTML = !h ? '<span class="muted">이력 없음</span>'
      : `<div class="hist">${h.map(x => `<span class="hist-item${x.amt===r.amount_manwon?' cur':''}">`
          + `${x.d.slice(2)} <b>${fmtAmount(x.amt)}</b> <span class="muted">${x.fl ?? '–'}층</span></span>`).join('')}
         </div>`;
    detail.hidden = false;
  });
}

// analytics 는 지역명만 실어서 코드가 필요할 때 역인덱스를 쓴다.
const REGION_CODE = Object.fromEntries((D.regions || []).map(r => [r.region, r.lawd_cd]));
const REGION_BY_CODE = Object.fromEntries((D.regions || []).map(r => [r.lawd_cd, r]));
function lawdOf(region){ return REGION_CODE[region] || ''; }

/* ---------- 예산으로 찾기 ---------- */
// price_index 는 키 이름을 뺀 배열로 실려 온다(13,000행에 키를 매번 실으면 3MB).
const PI = D.price_index;
const PIC = PI ? Object.fromEntries(PI.columns.map((c,i) => [c,i])) : {};
const PI_BY_LAWD = (() => {
  const m = {};
  if (PI) for (const r of PI.rows) (m[r[PIC.lawd_cd]] ||= []).push(r);
  return m;
})();

function renderBudget(){
  if (!PI || !PI.rows.length) return;
  $('#budget-card').style.display = '';

  const budget = BST.budget, minArea = BST.area;
  const q = $('#b-region').value.trim();
  $('#b-budget-eok').textContent = budget ? `(${(budget/10000).toFixed(1)}억)` : '';

  const names = PI.region_names;
  const c = PIC;
  let hits = PI.rows.filter(r =>
    r[c.median_amount] <= budget && r[c.area_type] >= minArea
    && (!q || (names[r[c.lawd_cd]] || '').includes(q)));

  // 예산 안에서 "가장 넓은 것"이 궁금하지, "가장 싼 것"이 궁금한 게 아니다.
  hits.sort((a,b) => b[c.area_type] - a[c.area_type] || a[c.median_amount] - b[c.median_amount]);

  const regions = new Set(hits.map(r => names[r[c.lawd_cd]]));
  $('#b-summary').innerHTML = hits.length
    ? `조건에 맞는 단지 <b style="color:var(--text)">${nf(hits.length)}</b>개 · `
      + `<b style="color:var(--text)">${regions.size}</b>개 시군구 · `
      + `최대 전용 <b style="color:var(--text)">${hits[0][c.area_type]}㎡</b>`
    : '<span class="muted">조건에 맞는 단지가 없다. 예산을 올리거나 면적을 낮춰볼 것.</span>';

  $('#b-body').innerHTML = hits.slice(0, 100).map(r => `<tr>
      <td style="text-align:left">${starHtml(rowKey(r))}
        ${esc(shortName(names[r[c.lawd_cd]] || ''))}</td>
      <td class="name">${esc(r[c.apt])}</td>
      <td>${r[c.area_type]}㎡</td>
      <td>${r[c.build_year] ?? '–'}</td>
      <td><b>${fmtAmount(r[c.median_amount])}</b></td>
      <td class="muted">${fmtAmount(r[c.min_amount])}~${fmtAmount(r[c.max_amount])}</td>
      <td>${nf(r[c.median_ppp])}</td>
      <td>${r[c.count]}건</td>
    </tr>`).join('');
  bindStars($('#b-body'));
  $('#b-note').textContent =
    `${PI.window[0]}~${PI.window[PI.window.length-1]} 중개거래 ${PI.min_deals}건 이상인 `
    + `단지×전용타입 ${nf(PI.rows.length)}개가 대상이다. 전용면적이 넓은 순으로 상위 100개만 표시한다. `
    + `시세는 그 기간 중위 거래가이므로 호가가 아니다.`;
}

// 개요의 입력칸과 지도의 입력칸이 같은 값을 가리키게 묶는다.
function syncBudgetInputs(from){
  const pairs = [['#b-budget','#mb-budget','budget'], ['#b-area','#mb-area','area']];
  for (const [a, b, key] of pairs){
    const src = from === 'map' ? b : a, dst = from === 'map' ? a : b;
    const el = $(src); if (!el) continue;
    const v = +el.value;
    if (v > 0) BST[key] = v;
    if ($(dst)) $(dst).value = BST[key];
  }
}

/* ================================================================
   관심단지

   서버가 없다. 저장은 세 층으로 나눈다.
     1층 localStorage  - 기본. 로그인 없이 바로 쓰지만 브라우저마다 따로 논다.
     2층 주소 해시     - 폰과 PC 사이를 옮기거나 남에게 넘길 때.
     3층 watchlist.json - 저장소에 커밋하면 주간 브리핑이 읽는다. 서버 쪽에서
                          도는 유일한 길이라, 열지 않아도 소식이 오게 하려면 이것뿐이다.
   ================================================================ */
const WKEY = 'apt-watch';
const PI_INDEX = (() => {          // "코드|단지|타입" -> price_index 행
  const m = {};
  if (PI) for (const r of PI.rows) m[`${r[PIC.lawd_cd]}|${r[PIC.apt]}|${r[PIC.area_type]}`] = r;
  return m;
})();
const rowKey = r => `${r[PIC.lawd_cd]}|${r[PIC.apt]}|${r[PIC.area_type]}`;
const umdOf = r => (PI.umd_names || [])[r[PIC.umd]] || '';

// localStorage 는 사생활 보호 모드나 저장 차단 설정에서 통째로 던진다. 관심단지를
// 못 쓰는 것과 페이지가 죽는 것은 다른 문제라, 읽기·쓰기를 모두 감싼다.
function loadWatch(){
  try {
    const raw = localStorage.getItem(WKEY);
    const w = raw ? JSON.parse(raw) : null;
    if (w && w.items) return w;
  } catch (e){ /* 저장소를 못 쓰는 브라우저 - 이번 방문에만 담긴다 */ }
  return {v:1, items:{}, snap:null};
}
let WATCH = loadWatch();
function saveWatch(){
  try { localStorage.setItem(WKEY, JSON.stringify(WATCH)); }
  catch (e){ /* 저장이 막혀도 화면은 그대로 돌아야 한다 */ }
  renderWatchBadge();
}
const isWatched = k => !!WATCH.items[k];
function toggleWatch(k){
  if (WATCH.items[k]) delete WATCH.items[k];
  else WATCH.items[k] = {target:null, added:D.meta.analyzed_at};
  saveWatch();
  renderWatchAll();
  document.querySelectorAll(`.star[data-k="${cssEsc(k)}"]`)
    .forEach(b => b.setAttribute('aria-pressed', String(isWatched(k))));
  if (tab === 'map') renderMap();
}
// data-k 에 단지명이 그대로 들어가 따옴표가 섞일 수 있다.
const cssEsc = s => String(s).replace(/["\\]/g, '\\$&');
const starHtml = k => `<button class="star" data-k="${esc(k)}" aria-pressed="${isWatched(k)}"`
  + ` title="관심단지에 담기">${isWatched(k) ? '★' : '☆'}</button>`;
function bindStars(root){
  (root || document).querySelectorAll('.star').forEach(b => b.onclick = ev => {
    ev.stopPropagation();
    const k = b.dataset.k;
    toggleWatch(k);
    b.textContent = isWatched(k) ? '★' : '☆';
  });
}
function renderWatchBadge(){
  const n = Object.keys(WATCH.items).length;
  $('#tab-watch-n').textContent = n ? String(n) : '';
}

/* --- 검색 --- */
function renderSearch(){
  const q = $('#w-search').value.trim();
  const box = $('#w-results');
  if (!PI || q.length < 1){ box.innerHTML = ''; return; }
  const names = PI.region_names;
  const hit = [];
  for (const r of PI.rows){
    const reg = names[r[PIC.lawd_cd]] || '';
    const apt = r[PIC.apt];
    // 이름이 맞는 것이 지역만 맞는 것보다 위여야 하고, 이름 안에서도 앞에서
    // 시작하는 것이 먼저다. 거래량만으로 줄을 세우면 "은마"를 쳤을 때
    // "동탄시범다은마을"이 거래가 많다는 이유로 위에 올라온다.
    let rank = -1;
    if (apt.startsWith(q)) rank = 0;
    else if (apt.includes(q)) rank = 1;
    else if (umdOf(r).includes(q)) rank = 2;
    else if (reg.includes(q)) rank = 3;
    if (rank >= 0){
      hit.push([rank, r]);
      if (hit.length >= 800) break;
    }
  }
  hit.sort((a,b) => a[0] - b[0] || b[1][PIC.count] - a[1][PIC.count]);
  box.innerHTML = hit.slice(0, 40).map(([, r]) => {
    const k = rowKey(r);
    return `<div class="sitem">${starHtml(k)}
      <div><b>${esc(r[PIC.apt])}</b> <span class="muted">${r[PIC.area_type]}㎡</span>
        <div class="sloc">${esc(shortName(names[r[PIC.lawd_cd]] || ''))} ${esc(umdOf(r))}
          · 준공 ${r[PIC.build_year] ?? '–'} · 거래 ${r[PIC.count]}건</div></div>
      <div class="sval"><b>${fmtAmount(r[PIC.median_amount])}</b></div>
    </div>`;
  }).join('') || `<div class="empty">찾는 단지가 없다</div>`;
  bindStars(box);
  $('#w-searchnote').textContent = hit.length
    ? `${nf(hit.length)}${hit.length >= 400 ? '개 이상' : '개'} 일치 · 거래 많은 순 상위 40개 표시`
    : '';
}

/* --- 담은 목록 --- */
function watchRows(){
  return Object.keys(WATCH.items).map(k => ({k, row: PI_INDEX[k], meta: WATCH.items[k]}));
}
function changePct(r){
  const prev = r[PIC.prev_median];
  return prev ? (r[PIC.median_amount] - prev) / prev * 100 : null;
}

function renderWatchList(){
  const rows = watchRows();
  const list = $('#w-list');
  if (!rows.length){
    list.innerHTML = `<div class="empty">아직 담은 단지가 없다.
      위에서 이름으로 찾거나, 개요 탭의 예산·신고가·재건축 표에서 ★ 를 누르면 담긴다.</div>`;
    $('#w-foot').textContent = '';
    $('#w-slope-card').style.display = 'none';
    return;
  }
  const names = PI.region_names;
  list.innerHTML = rows.map(({k, row, meta}) => {
    if (!row){
      // 단지가 사라지는 경우가 실제로 있다 - 최근 9개월 거래가 3건 미만으로 줄면
      // 시세표에서 빠진다. 조용히 지우지 않고 왜 값이 없는지 말해준다.
      const [code, apt, at] = k.split('|');
      return `<div class="wcard"><div>
          <div class="wname">${esc(apt)} <span class="muted">${esc(at)}㎡</span></div>
          <div class="wloc">${esc(shortName(names[code] || code))}</div>
          <div class="wnums"><span class="muted">최근 거래가 ${PI.min_deals}건에 못 미쳐
            이번 집계의 시세표에 없다</span></div>
        </div>
        <div class="wact">${starHtml(k)}</div></div>`;
    }
    const ch = changePct(row);
    const tgt = meta.target;
    const hit = tgt && row[PIC.median_amount] <= tgt;
    return `<div class="wcard"><div>
        <div class="wname">${esc(row[PIC.apt])} <span class="muted">${row[PIC.area_type]}㎡</span></div>
        <div class="wloc">${esc(shortName(names[row[PIC.lawd_cd]] || ''))} ${esc(umdOf(row))}
          · 준공 ${row[PIC.build_year] ?? '–'}</div>
        <div class="wnums">
          <span>시세 <b>${fmtAmount(row[PIC.median_amount])}</b></span>
          <span class="muted">범위 ${fmtAmount(row[PIC.min_amount])}~${fmtAmount(row[PIC.max_amount])}</span>
          <span class="muted">평당 ${nf(row[PIC.median_ppp])}만</span>
          <span class="muted">거래 ${row[PIC.count]}건</span>
          <span>직전 대비 ${ch == null
            ? '<span class="muted">–</span>' : pct(ch)}</span>
        </div>
      </div>
      <div class="wact">
        ${starHtml(k)}
        <label class="muted" style="font-size:11.5px">목표가
          <input type="number" class="wtarget" data-k="${esc(k)}" step="1000" min="0"
                 placeholder="만원" value="${tgt ?? ''}"></label>
        ${hit ? '<span class="tag hit">목표가 도달</span>' : ''}
      </div></div>`;
  }).join('');
  bindStars(list);
  list.querySelectorAll('.wtarget').forEach(inp => inp.onchange = () => {
    const v = +inp.value;
    WATCH.items[inp.dataset.k].target = v > 0 ? v : null;
    saveWatch(); renderWatchList();
  });
  const withCh = rows.filter(r => r.row && changePct(r.row) != null);
  $('#w-foot').innerHTML =
    `${rows.length}개 담김 · 시세는 ${PI.window[0]}~${PI.window[PI.window.length-1]} 중개거래 `
    + `${PI.min_deals}건 이상의 중위 거래가다. `
    + (PI.prior_window && PI.prior_window.length
        ? `"직전 대비"는 ${PI.prior_window[0]}~${PI.prior_window[1]} 창과 견준 값이고, `
          + `그 창에도 ${PI.min_deals}건 이상 있어야 나온다(${withCh.length}/${rows.length}개). `
        : '')
    + `<span class="muted">담은 목록은 이 브라우저에만 저장된다. 캐시를 지우면 사라지니 `
    + `"주소로 내보내기"로 백업해 둘 것.</span>`;
  renderSlope(rows);
}

/* --- 지난 방문 이후 무엇이 달라졌나 ---
   푸시 알림은 정적 사이트에서 불가능하다. 대신 방문할 때마다 시세 스냅샷을 남겨두고,
   다음에 열었을 때 그 사이의 차이만 보여준다. "열었을 때 무엇이 달라졌는지"는
   이 방식으로 정확히 말할 수 있다. */
function renderWatchChange(){
  const box = $('#w-change');
  const rows = watchRows().filter(r => r.row);
  const snap = WATCH.snap;
  const now = {};
  for (const {k, row} of rows) now[k] = [row[PIC.median_amount], row[PIC.count]];

  if (!rows.length){ box.innerHTML = ''; }
  else if (!snap || snap.at === D.meta.analyzed_at){
    box.innerHTML = snap
      ? `<p class="sub" style="margin:0 0 14px">집계일 ${esc(D.meta.analyzed_at)} 기준이다.
          다음 갱신 때 이 자리에 달라진 것만 모아 보여준다.</p>`
      : `<p class="sub" style="margin:0 0 14px">이번 방문의 시세를 기록해 뒀다.
          다음에 열면 그 사이 달라진 것만 여기에 모인다.</p>`;
  } else {
    const diffs = [];
    for (const {k, row} of rows){
      const was = snap.data[k];
      if (!was) continue;
      const dm = row[PIC.median_amount] - was[0], dc = row[PIC.count] - was[1];
      if (!dm && dc <= 0) continue;
      diffs.push({name: `${row[PIC.apt]} ${row[PIC.area_type]}㎡`, dm, dc,
                  pctv: was[0] ? dm / was[0] * 100 : null});
    }
    diffs.sort((a,b) => Math.abs(b.pctv || 0) - Math.abs(a.pctv || 0));
    box.innerHTML = diffs.length
      ? `<div class="card" style="background:var(--panel-2);margin-bottom:16px">
          <div class="label" style="color:var(--muted);font-size:12.5px">
            지난 방문(${esc(snap.at)} 집계) 이후 달라진 것</div>
          <div style="margin-top:8px;display:grid;gap:6px;font-size:13.5px">
            ${diffs.slice(0,12).map(d => `<div>${esc(d.name)} —
              ${d.dm ? `시세 <b>${d.dm > 0 ? '+' : '−'}${fmtAmount(Math.abs(d.dm))}</b>
                        ${d.pctv == null ? '' : pct(d.pctv)}` : ''}
              ${d.dc > 0 ? `<span class="muted">새 거래 ${d.dc}건</span>` : ''}</div>`).join('')}
          </div></div>`
      : `<p class="sub" style="margin:0 0 14px">지난 방문(${esc(snap.at)} 집계) 이후
          담은 단지의 시세와 거래건수에 변화가 없다.</p>`;
  }
  // 스냅샷은 집계일이 바뀌었을 때만 통째로 갱신한다. 같은 집계를 두 번 열었다고
  // 기준점이 밀리면 "그 사이 달라진 것"을 영영 못 보게 된다.
  if (!rows.length) return;
  if (!snap || snap.at !== D.meta.analyzed_at){
    WATCH.snap = {at: D.meta.analyzed_at, data: now};
    saveWatch();
    return;
  }
  // 다만 방금 담은 단지는 기준점을 지금 채워 넣어야 한다. 기존 항목의 기준만
  // 지키고 새 항목을 빠뜨리면, 담은 뒤 처음 맞는 갱신에서 그 단지만 비교 대상이
  // 없어 "달라진 것"에서 조용히 빠진다. 실측으로 두 개를 담았는데 먼저 담은
  // 하나만 변화가 잡혔다. 담기를 끊은 단지의 기준점은 같이 지운다.
  let dirty = false;
  for (const k of Object.keys(now))
    if (!(k in snap.data)){ snap.data[k] = now[k]; dirty = true; }
  for (const k of Object.keys(snap.data))
    if (!(k in now)){ delete snap.data[k]; dirty = true; }
  if (dirty) saveWatch();
}

/* --- 비교: 직전 창 -> 최근 창 기울기 ---
   단지별 월간 궤적을 다 실으면 페이지가 두 배가 된다(실측 1.8~2.8MB). 창 두 개만
   있으므로 꺾은선 대신 기울기 그래프로 그린다. 점이 두 개뿐이라는 사실을 숨기지 않는
   형태이고, 절대가가 달라도 어느 쪽이 더 올랐는지는 그대로 읽힌다. */
/* --- 월간 궤적 조각 -------------------------------------------------
   단지별 월간 궤적을 페이지에 다 실으면 2.8MB 가 는다(조합 31,910개 x 15개월).
   index.html 이 이미 1.7MB 라 첫 화면이 그만큼 느려지는데, 정작 그 데이터를 보는
   사람은 관심단지를 담은 사람뿐이고 그것도 한두 시군구에 몰린다. 그래서 시군구별로
   쪼개 두고 담은 단지가 있는 곳만 그때 받아온다(시군구당 평균 33KB).

   못 받아와도(오프라인, file:// 로 연 경우, 조각 배포 실패) 목록과 슬로프 그래프는
   그대로 돌아간다. 궤적만 빠진다. 조각을 못 받았다는 이유로 관심단지 자체가
   망가지면 안 된다.                                                              */
const SHARDS = {};                 // lawd -> {rows:[...], months:[...]} | 'fail'
let shardSeq = 0;
async function ensureShards(lawds){
  const hi = D.history_index;
  if (!hi) return false;
  const want = [...new Set(lawds)].filter(l => !(l in SHARDS));
  if (!want.length) return false;
  const mine = ++shardSeq;
  await Promise.all(want.map(async l => {
    try {
      const res = await fetch(hi.path.replace('{lawd_cd}', l), {cache: 'no-cache'});
      if (!res.ok) throw new Error(res.status);
      SHARDS[l] = await res.json();
    } catch (e){
      SHARDS[l] = 'fail';
    }
  }));
  return mine === shardSeq;       // 그 사이 목록이 또 바뀌었으면 이 결과는 버린다
}

// 담은 단지의 월간 궤적 + 동별 편차. 조각이 없으면 null.
function trackOf(k){
  const [lawd, apt, at] = k.split('|');
  const sh = SHARDS[lawd];
  if (!sh || sh === 'fail') return null;
  const hit = sh.rows.find(r => r[0] === apt && String(r[1]) === at);
  return hit ? {months: sh.months, points: hit[2], dongs: hit[3] || [],
               gapDates: hit[4] || [], gapWindowDays: sh.gap_window_days,
               anomalyDates: hit[5] || [], minDongDeals: sh.min_dong_deals} : null;
}

/* ---------- 동(건물)별 시세 편차 ----------
   aptDong 을 여기서 처음 쓴다. 같은 단지·같은 전용타입 안에서 동마다 중위 평당가를
   낸다. 실측(수도권): 동당 5건 이상·동이 2개 이상인 7,919개 단지에서 중위 5.4%
   편차. 조망·향·단지 내 위치 때문일 것으로 보이지만 이 데이터만으로는 원인을 알
   수 없어 "프리미엄"이 아니라 "편차"라 부른다. */
function renderWatchDongs(rows){
  const items = [];
  for (const {k, row} of rows){
    if (!row) continue;
    const t = trackOf(k);
    if (t && t.dongs.length >= 2)
      items.push({name: `${row[PIC.apt]} ${row[PIC.area_type]}㎡`, dongs: t.dongs,
                  minDongDeals: t.minDongDeals});
  }
  if (!items.length){ $('#w-dong-card').style.display = 'none'; return; }
  $('#w-dong-card').style.display = '';
  $('#w-dong-note').innerHTML =
    `담은 단지 중 <b style="color:var(--text)">${items.length}개</b>는 동이 2개 이상 잡혀 `
    + `편차를 볼 수 있다(동당 거래 ${items[0].minDongDeals}건 이상만 낸다). `
    + `<span class="muted">조망·향·단지 내 위치 때문일 수 있지만 이 데이터만으로는 `
    + `원인을 알 수 없어 "프리미엄"이 아니라 "편차"라 부른다.</span>`;
  $('#w-dong').innerHTML = items.map(it => {
    const max = Math.max(...it.dongs.map(d => d[1]), 1);
    const lo = it.dongs[it.dongs.length - 1][1], hi = it.dongs[0][1];
    const spread = lo > 0 ? round1((hi - lo) / lo * 100) : null;
    return `<div style="margin-bottom:14px">
        <div style="font-size:13.5px;font-weight:600;margin-bottom:6px">${esc(it.name)}
          ${spread != null ? `<span class="muted" style="font-weight:400"> · 최고~최저 편차 ${spread}%</span>` : ''}</div>
        <div class="dist">${it.dongs.map(([dong, ppp, cnt]) => `<div class="dist-row">
            <div>${esc(dong)}동</div>
            <div class="track"><div class="fill" style="width:${(ppp/max*100).toFixed(1)}%"></div></div>
            <div class="dist-val"><b style="color:var(--text)">${nf(ppp)}</b>만원/평 · ${cnt}건</div>
          </div>`).join('')}</div>
      </div>`;
  }).join('');
}
function round1(v){ return Math.round(v * 10) / 10; }

/* ---------- 관심단지 갭투자 신호 ----------
   gap_investment_ratio() 와 같은 규칙(매매 전후 gap_window_days 일 안에 같은 층 전세
   계약)을 단지 하나로 좁혀 쓴다. 관심단지는 몇 개 안 되니 비율로 뭉뚱그리지 않고
   신호가 난 매매 계약일을 그대로 보여준다. 전체 갭투자 카드와 같은 한계를 물려받는다 -
   층까지만 맞춰보므로 대단지는 같은 층 다른 세대의 우연한 전세와 구분이 안 되고,
   기존 세입자를 승계하는 갭투자는 전세 신고 자체가 없어 못 잡는다. */
function renderWatchGapSignal(rows){
  const items = [];
  for (const {k, row} of rows){
    if (!row) continue;
    const t = trackOf(k);
    if (t && t.gapDates && t.gapDates.length)
      items.push({name: `${row[PIC.apt]} ${row[PIC.area_type]}㎡`, dates: t.gapDates,
                  windowDays: t.gapWindowDays});
  }
  if (!items.length){ $('#w-gap-card').style.display = 'none'; return; }
  $('#w-gap-card').style.display = '';
  $('#w-gap-note').innerHTML =
    `담은 단지 중 <b style="color:var(--text)">${items.length}개</b>에서 매매 전후 `
    + `${items[0].windowDays}일 안에 같은 층 전세 계약이 함께 신고됐다(최근 5건까지만 보여준다). `
    + `<span class="muted">같은 층이라도 대단지는 세대가 여럿이라 실제로는 무관한 다른 `
    + `세대의 전세일 수 있고, 매수 전부터 살던 세입자를 그대로 승계하는 갭투자는 전세 `
    + `신고 자체가 없어 여기 안 잡힌다 — "그럴 수 있다"는 참고 신호일 뿐 확정 판정이 아니다.</span>`;
  $('#w-gap').innerHTML = items.map(it => `<div style="margin-bottom:10px">
      <div style="font-size:13.5px;font-weight:600;margin-bottom:4px">${esc(it.name)}</div>
      <div class="muted" style="font-size:13px">${it.dates.map(esc).join(', ')}</div>
    </div>`).join('');
}

/* ---------- 관심단지 확인 필요 거래 ----------
   anomaly_flags() 와 같은 규칙(시세괴리·직거래·법인매도·등기지연)을 단지 하나로
   좁혀 쓴다. 개요 탭의 "확인 필요 거래" 카드는 top_n(기본 200)으로 전체 중 상위만
   추리므로, 신호가 약한 지역의 관심단지는 거기 안 걸릴 수 있어 따로 보여준다. */
function renderWatchAnomalySignal(rows){
  const items = [];
  for (const {k, row} of rows){
    if (!row) continue;
    const t = trackOf(k);
    if (t && t.anomalyDates && t.anomalyDates.length)
      items.push({name: `${row[PIC.apt]} ${row[PIC.area_type]}㎡`, dates: t.anomalyDates});
  }
  if (!items.length){ $('#w-anomaly-card').style.display = 'none'; return; }
  $('#w-anomaly-card').style.display = '';
  $('#w-anomaly-note').innerHTML =
    `담은 단지 중 <b style="color:var(--text)">${items.length}개</b>에서 확인이 필요한 `
    + `거래(시세괴리·직거래·법인매도·등기지연 중 둘 이상 겹침)가 있었다(최근 5건까지만 `
    + `보여준다). <span class="muted">"이상"이 아니라 "확인이 필요한" 것들이다 - `
    + `신축 저층, 특약이 붙은 매매, 단순 신고 오류도 같은 신호를 낸다. 판단 재료이지 `
    + `판단이 아니다.</span>`;
  $('#w-anomaly').innerHTML = items.map(it => `<div style="margin-bottom:10px">
      <div style="font-size:13.5px;font-weight:600;margin-bottom:6px">${esc(it.name)}</div>
      <div style="display:grid;gap:5px">${it.dates.map(([d, flags]) => `<div>
          <span class="muted" style="font-size:12.5px;margin-right:6px">${esc(d)}</span>
          ${flags.map(f => `<span class="hist-item${ANCHOR_FLAGS.has(f) ? ' anchor' : ''}"
              style="margin-right:3px">${esc(f)}</span>`).join('')}
        </div>`).join('')}</div>
    </div>`).join('');
}

function renderWatchTrack(rows){
  const items = [];
  for (const {k, row} of rows){
    if (!row) continue;
    const t = trackOf(k);
    if (t && t.points.length >= 2)
      items.push({name: `${row[PIC.apt]} ${row[PIC.area_type]}㎡`, ...t});
  }
  if (items.length < 1) return false;

  const months = items[0].months;
  const W = 860, H = 340, ml = 46, mr = 168, mt = 18, mb = 40;
  const iw = W-ml-mr, ih = H-mt-mb;
  // 절대가가 10배 차이나면 같은 축에서 기울기가 안 보인다. 각자 첫 관측을 100 으로 둔다.
  const series = items.map(it => {
    const base = it.points[0][1];
    return {name: it.name,
            pts: it.points.map(([mi, amt, n]) => [mi, amt / base * 100, amt, n]),
            last: it.points[it.points.length-1][1] / base * 100};
  });
  const vals = series.flatMap(s => s.pts.map(p => p[1]));
  const lo = Math.min(...vals, 100), hi = Math.max(...vals, 100);
  const pad = Math.max((hi-lo)*0.12, 2);
  const x = mi => ml + (iw/Math.max(months.length-1,1))*mi;
  const y = v => mt + ih - ((v-(lo-pad))/((hi+pad)-(lo-pad) || 1))*ih;
  const COLORS = ['#4b8ef7','#f0715f','#3fbf9f','#f3c53c','#a879e6','#4aa3e0','#f0873a','#7fc96a'];

  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="담은 단지 월간 시세 궤적">`;
  for (let t = 0; t <= 4; t++){
    const v = (lo-pad) + ((hi+pad)-(lo-pad))*t/4;
    svg += `<line class="gridline" x1="${ml}" y1="${y(v)}" x2="${ml+iw}" y2="${y(v)}"/>`
        +  `<text class="axis-text" x="${ml-8}" y="${y(v)+4}" text-anchor="end">${v.toFixed(0)}</text>`;
  }
  svg += `<line x1="${ml}" y1="${y(100)}" x2="${ml+iw}" y2="${y(100)}" stroke="var(--muted)"`
      +  ` stroke-dasharray="4 4" opacity=".5"/>`;
  // 겹치는 라벨을 아래로 밀어 서로 안 가리게 한다.
  const placed = [];
  series.forEach((s, i) => {
    const col = COLORS[i % COLORS.length];
    const d = s.pts.map((p, j) => (j ? 'L' : 'M') + x(p[0]).toFixed(1) + ' ' + y(p[1]).toFixed(1)).join(' ');
    svg += `<path d="${d}" fill="none" stroke="${col}" stroke-width="2" stroke-linejoin="round"/>`;
    svg += s.pts.map(p => `<circle cx="${x(p[0]).toFixed(1)}" cy="${y(p[1]).toFixed(1)}" r="2.8"`
        + ` fill="${col}"><title>${esc(months[p[0]])} ${fmtAmount(p[2])} (${p[3]}건)</title></circle>`).join('');
    const lastPt = s.pts[s.pts.length-1];
    let ly = y(lastPt[1]);
    while (placed.some(v => Math.abs(v - ly) < 13)) ly += 13;
    placed.push(ly);
    svg += `<text class="axis-text" x="${ml+iw+8}" y="${ly+4}" fill="${col}">`
        +  `${esc(s.name)} ${s.last >= 100 ? '+' : ''}${(s.last-100).toFixed(1)}%</text>`;
  });
  const step = Math.ceil(months.length/8);
  months.forEach((m, i) => { if (i % step && i !== months.length-1) return;
    svg += `<text class="axis-text" x="${x(i)}" y="${mt+ih+18}" text-anchor="middle">${m.slice(2)}</text>`; });
  svg += '</svg>';

  $('#w-slope-card').style.display = '';
  $('#w-slope').innerHTML = svg;
  $('#w-slope-note').innerHTML =
    `담은 단지 ${items.length}개의 <b>월별 중위 거래가</b>를 각자 첫 관측월 100 으로 맞춰 겹쳤다. `
    + `절대 가격이 달라도 어느 쪽이 더 움직였는지 비교된다. `
    + `<span class="muted">거래가 있었던 달만 점으로 찍힌다 — 점이 드문 단지는 그만큼 </span>`
    + `<span class="muted">거래가 뜸했다는 뜻이고, 그 사이 선은 이어 그린 것이지 관측이 아니다.</span>`;
  return true;
}

function renderSlope(rows){
  // 동별 편차·갭투자 신호·확인 필요 거래는 궤적과 별개 정보라 슬로프로 떨어지는 것과 무관하게 항상 시도한다.
  renderWatchDongs(rows);
  renderWatchGapSignal(rows);
  renderWatchAnomalySignal(rows);
  // 궤적 조각을 받았으면 그쪽이 낫다. 못 받았을 때만 두 점짜리 슬로프로 떨어진다.
  if (renderWatchTrack(rows)) return;
  const items = rows.filter(r => r.row && changePct(r.row) != null);
  if (items.length < 2){ $('#w-slope-card').style.display = 'none'; return; }
  $('#w-slope-card').style.display = '';
  const W = 860, H = Math.max(220, 60 + items.length * 26), ml = 150, mr = 150, mt = 30, mb = 24;
  const iw = W - ml - mr, ih = H - mt - mb;
  const pairs = items.map(({row}) => ({
    name: `${row[PIC.apt]} ${row[PIC.area_type]}㎡`,
    a: row[PIC.prev_median], b: row[PIC.median_amount],
    ch: changePct(row),
  })).sort((x,y) => y.ch - x.ch);
  // 100 기준 정규화. 절대가가 10배 차이나면 같은 축에서 기울기가 안 보인다.
  const norm = pairs.map(p => ({...p, na: 100, nb: 100 * p.b / p.a}));
  const lo = Math.min(...norm.map(p => p.nb), 100), hi = Math.max(...norm.map(p => p.nb), 100);
  const pad = Math.max((hi - lo) * 0.15, 2);
  const y = v => mt + ih - ((v - (lo - pad)) / ((hi + pad) - (lo - pad) || 1)) * ih;
  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="관심단지 시세 변화 비교">`;
  svg += `<line class="gridline" x1="${ml}" y1="${y(100)}" x2="${ml+iw}" y2="${y(100)}"/>`;
  svg += `<text class="axis-text" x="${ml+iw+8}" y="${y(100)+4}">100 (변화 없음)</text>`;
  for (const p of norm){
    const col = p.ch > 0 ? 'var(--up)' : (p.ch < 0 ? 'var(--down)' : 'var(--muted)');
    svg += `<line x1="${ml}" y1="${y(100)}" x2="${ml+iw}" y2="${y(p.nb)}" stroke="${col}"`
        +  ` stroke-width="1.8" opacity=".85"/>`
        +  `<circle cx="${ml}" cy="${y(100)}" r="3.2" fill="${col}"/>`
        +  `<circle cx="${ml+iw}" cy="${y(p.nb)}" r="3.6" fill="${col}"/>`
        +  `<text class="axis-text" x="${ml-10}" y="${y(100)+4}" text-anchor="end"`
        +  ` opacity="0">${esc(p.name)}</text>`
        +  `<text class="axis-text" x="${ml+iw+8}" y="${y(p.nb)+4}" fill="${col}">`
        +  `${esc(p.name)} ${p.ch > 0 ? '+' : ''}${p.ch.toFixed(1)}%</text>`;
  }
  svg += `<text class="axis-text" x="${ml}" y="${mt-12}" text-anchor="middle">`
      +  `${esc(PI.prior_window[0])}~${esc(PI.prior_window[1])}</text>`
      +  `<text class="axis-text" x="${ml+iw}" y="${mt-12}" text-anchor="middle">`
      +  `${esc(PI.window[0])}~${esc(PI.window[PI.window.length-1])}</text></svg>`;
  $('#w-slope').innerHTML = svg;
  $('#w-slope-note').innerHTML =
    `양쪽 창 모두 거래가 있는 ${items.length}개 단지를 왼쪽 100 으로 맞춰 겹쳤다. `
    + `절대 가격이 달라도 어느 쪽이 더 올랐는지 비교된다. `
    + `<span class="muted">월간 궤적은 시군구별 조각으로 따로 두고 필요할 때 받아오는데, `
    + `지금은 받지 못해(오프라인이거나 파일을 직접 열었을 때 그렇다) 두 창의 시세만 잇는다.</span>`;
}

/* --- 내보내기 / 가져오기 --- */
function watchToHash(){
  const keys = Object.keys(WATCH.items);
  if (!keys.length) return '';
  const packed = keys.map(k => {
    const t = WATCH.items[k].target;
    return t ? `${k}~${t}` : k;
  }).join(';');
  // 단지명에 한글이 들어가므로 인코딩해서 싣는다.
  return '#w=' + encodeURIComponent(packed);
}
function watchFromHash(){
  const m = /[#&]w=([^&]+)/.exec(location.hash);
  if (!m) return false;
  let added = 0;
  try {
    for (const part of decodeURIComponent(m[1]).split(';')){
      if (!part) continue;
      const [k, t] = part.split('~');
      if (k.split('|').length !== 3) continue;
      if (!WATCH.items[k]){ added++; }
      WATCH.items[k] = {target: t ? +t : null, added: D.meta.analyzed_at};
    }
  } catch (e){ return false; }
  if (added) saveWatch();
  return added > 0;
}

/* --- 현재 필터 공유 링크 ---
   시도·거래유형·탭·정렬 상태를 주소 뒤에 실어, 그 링크를 열면 같은 화면이 그대로
   복원된다. watchFromHash 의 #w= 와 같은 자리(location.hash)를 쓰므로 이름만 f= 로
   다르게 둔다 - 두 공유 링크를 동시에 열 수는 없지만(한쪽이 해시를 덮어쓴다), 둘 다
   "그때그때 눌러서 복사하는" 1회성 링크라 그 정도 제약은 받아들인다. */
let restoredTab = null;
function filterToHash(){
  const parts = [sido, dealType, tab, sortKey, String(sortDir)].map(encodeURIComponent);
  return '#f=' + parts.join(',');
}
function filterFromHash(){
  const m = /[#&]f=([^&]+)/.exec(location.hash);
  if (!m) return;
  let parts;
  try { parts = m[1].split(',').map(decodeURIComponent); } catch (e) { return; }
  const [s, dt, tb, sk, sdStr] = parts;
  if (s && (s === 'ALL' || D.sido.some(x => x.sido === s))) sido = s;
  if (dt === 'all' || dt === 'broker') dealType = dt;
  if (sk) sortKey = sk;
  const sd = +sdStr;
  if (sd === 1 || sd === -1) sortDir = sd;
  if (tb === 'overview' || tb === 'watch' || tb === 'map') restoredTab = tb;
}
function setupShareLink(){
  $('#share-link').onclick = () => {
    const h = filterToHash();
    copyText(location.origin + location.pathname + h, $('#share-link'), '링크 복사됨');
    location.hash = h.slice(1);
  };
}
async function copyText(text, btn, okLabel){
  const done = () => { const t = btn.textContent; btn.textContent = okLabel;
                       setTimeout(() => btn.textContent = t, 1600); };
  try { await navigator.clipboard.writeText(text); done(); }
  catch (e){
    // 클립보드 권한이 없거나 http 로 열었을 때. 조용히 실패하지 않고 직접 복사하게 한다.
    window.prompt('아래 내용을 복사할 것', text);
  }
}
function setupWatchTools(){
  $('#w-search').oninput = renderSearch;
  $('#w-export').onclick = () => {
    const h = watchToHash();
    if (!h) return alert('담은 단지가 없다.');
    copyText(location.origin + location.pathname + h, $('#w-export'), '주소 복사됨');
    location.hash = h.slice(1);
  };
  $('#w-json').onclick = () => {
    const items = Object.keys(WATCH.items).map(k => {
      const [lawd_cd, apt, area_type] = k.split('|');
      const t = WATCH.items[k].target;
      return {lawd_cd, apt, area_type: +area_type, ...(t ? {target: t} : {})};
    });
    copyText(JSON.stringify({items}, null, 2), $('#w-json'), 'JSON 복사됨');
  };
  $('#w-clear').onclick = () => {
    if (!Object.keys(WATCH.items).length) return;
    if (!confirm('담은 단지를 전부 지운다. 되돌릴 수 없다.')) return;
    WATCH = {v:1, items:{}, snap:null};
    saveWatch(); renderWatchAll(); if (tab === 'map') renderMap();
  };
}

function renderWatchAll(){
  renderWatchBadge();
  renderWatchChange();
  renderWatchList();
  // 궤적 조각은 담은 단지가 있는 시군구 것만, 뒤늦게 받아온다. 먼저 슬로프로 그려
  // 두고 조각이 도착하면 궤적으로 바꿔 끼운다 - 기다렸다 그리면 탭이 빈 채로 멈춘다.
  const lawds = Object.keys(WATCH.items).map(k => k.split('|')[0]);
  if (lawds.length){
    ensureShards(lawds).then(fresh => { if (fresh) renderSlope(watchRows()); });
  }
}

// 관심단지가 있는 시군구 - 지도에서 강조한다
function watchedLawds(){
  const s = new Set();
  for (const k of Object.keys(WATCH.items)) s.add(k.split('|')[0]);
  return s;
}

/* ---------- 재건축 기대 분해 ---------- */
const REBUILD_COLS = [
  {t:''}, {k:'region', t:'지역'}, {k:'apt', t:'단지'}, {k:'area_type', t:'전용'},
  {k:'build_year', t:'준공'}, {k:'median_ppp', t:'평당가'}, {k:'base_ppp', t:'동네 기준'},
  {k:'premium_pct', t:'웃돈'}, {k:'count', t:'거래'},
];
function renderRebuild(){
  const rb = byS(D.rebuild);
  if (!rb || !rb.rows.length){ $('#rebuild-card').style.display = 'none'; return; }
  $('#rebuild-card').style.display = '';
  const curve = rb.curve.filter(c => c.median_ppp != null);
  const oldest = curve[curve.length-1], dip = curve.reduce((a,c) =>
    (a == null || c.median_ppp < a.median_ppp) ? c : a, null);
  $('#rebuild-note').innerHTML =
    `아파트값은 보통 나이가 들수록 내려간다. 실제로 수도권 중위 평당가는 `
    + `<b style="color:var(--text)">${nf(curve[0].median_ppp)}</b>만원(${curve[0].bucket})에서 `
    + `<b style="color:var(--text)">${nf(dip.median_ppp)}</b>만원(${dip.bucket})까지 떨어진다. `
    + `그런데 <b style="color:var(--text)">${oldest.bucket}</b> 구간에서 `
    + `<b style="color:var(--text)">${nf(oldest.median_ppp)}</b>만원으로 되튄다. `
    + `이 반등이 건물값일 리는 없으니, 재건축 기대가 값에 실린 것으로 본다.`;
  const max = Math.max(...curve.map(c => c.median_ppp));
  $('#rebuild-curve').innerHTML = curve.map(c => {
    const isOld = c.lo >= rb.rebuild_age;
    return `<div class="dist-row">
      <div>${esc(c.bucket)}</div>
      <div class="track"><div class="fill" style="width:${(c.median_ppp/max*100).toFixed(1)}%;
        background:${isOld ? 'var(--up)' : 'var(--accent)'}"></div></div>
      <div class="dist-val"><b style="color:var(--text)">${nf(c.median_ppp)}</b>만원/평
        · 단지 ${nf(c.count)}개</div>
    </div>`;
  }).join('');

  renderSortHead($('#rebuild-thr'), REBUILD_COLS, rebuildSort, renderRebuild);
  const rows = sortRows(rb.rows, rebuildSort.key, rebuildSort.dir);
  $('#rebuild-body').innerHTML = rows.map(r => {
    const k = `${r.lawd_cd}|${r.apt}|${r.area_type}`;
    return `<tr>
      <td style="text-align:left">${starHtml(k)}</td>
      <td>${esc(shortName(r.region))} ${esc(r.umd)}</td>
      <td class="name">${esc(r.apt)}</td>
      <td>${r.area_type}㎡</td>
      <td>${r.build_year} <span class="muted">(${r.age}년)</span></td>
      <td><b>${nf(r.median_ppp)}</b></td>
      <td class="muted">${nf(r.base_ppp)}</td>
      <td>${pct(r.premium_pct)}</td>
      <td>${r.count}건</td>
    </tr>`;
  }).join('');
  bindStars($('#rebuild-body'));
  $('#rebuild-warn').innerHTML =
    `<b>이 값은 "재건축 가치"가 아니라 "같은 동네 새 아파트 대비 웃돈"이다.</b> `
    + `재건축 기대의 크기는 결국 대지지분이 좌우하는데 실거래가 API 에 그 값이 없어, `
    + `값의 잔차로만 추정한 것이다. 학군·역세권처럼 나이와 무관한 이유로 비싼 노후 단지도 `
    + `같이 올라온다. `
    + `기준선은 <b>같은 법정동</b>의 ${rb.rebuild_age}년 미만 단지 중위 평당가다 — `
    + `시군구로 묶으면 강남구 도곡동과 개포동이 한 기준선에 들어가 재건축 기대가 아니라 `
    + `동네 차이를 재게 된다. 단지가 ${rb.min_complexes}개 이상인 동만 대상이고, `
    + `동 전체가 노후라 기준선을 못 세운 ${rb.skipped_no_base}개 동은 뺐다. `
    + `대상 ${nf(rb.total)}개의 웃돈은 중위 ${rb.median_pct}% (25~75% ${rb.p25_pct}~${rb.p75_pct}%)이고, `
    + `+30%를 넘는 것이 ${nf(rb.over30_count)}개다.`;
}

/* ---------- 시군구 2곳 비교 ----------
   기존 데이터(region_ranking·region_monthly·D.jeonse·D.gap_investment)만 다시 묻는다 -
   이 카드만을 위한 새 집계는 없다. 시군구와 신도시(umd_rows 가 있는 D.sido 행)를
   같은 선택 목록에 놓고 섞어서 고를 수 있게 한다. */
let cmpA = null, cmpB = null;
function comparisonTargets(){
  const regions = V().regions.map(r => ({key: r.lawd_cd, label: r.region}));
  const specials = V().sido.filter(e => e.umd_rows).map(e => ({key: e.sido, label: e.sido}));
  return [...regions, ...specials].sort((a,b) => a.label.localeCompare(b.label, 'ko'));
}
function comparisonData(key){
  if (!key) return null;
  const special = V().sido.find(e => e.sido === key && e.umd_rows);
  if (special){
    const an = D.anomalies && D.anomalies.by_sido[key];
    return {
      label: special.sido, count: special.count, median_ppp: special.median_ppp,
      p25_ppp: special.p25_ppp, p75_ppp: special.p75_ppp,
      median_amount: special.median_amount, avg_area: special.avg_area,
      monthly: special.monthly.map(m => ({ym: m.ym, ppp: m.median_ppp})),
      jeonse_pct: (D.jeonse && D.jeonse.by_sido[key]) ? D.jeonse.by_sido[key].overall_pct : null,
      gap_pct: (D.gap_investment && D.gap_investment.by_sido[key])
        ? D.gap_investment.by_sido[key].overall_pct : null,
      anomaly_per1000: (an && special.count) ? round1(an.total / special.count * 1000) : null,
    };
  }
  const region = V().regions.find(r => r.lawd_cd === key);
  if (!region) return null;
  const rm = V().region_monthly, rr = rm && rm.regions[key];
  const monthly = rr ? rm.months.map((ym,i) => ({ym, ppp: rr.ppp[i]})) : [];
  const jr = D.jeonse && D.jeonse.regions.find(x => x.lawd_cd === key);
  const gr = D.gap_investment && D.gap_investment.regions.find(x => x.lawd_cd === key);
  const an = D.anomalies && D.anomalies.by_region && D.anomalies.by_region[key];
  return {
    label: region.region, count: region.count, median_ppp: region.median_ppp,
    p25_ppp: region.p25_ppp, p75_ppp: region.p75_ppp,
    median_amount: region.median_amount, avg_area: region.avg_area,
    monthly, jeonse_pct: jr ? jr.jeonse_ratio_pct : null, gap_pct: gr ? gr.pct : null,
    anomaly_per1000: (an && region.count) ? round1(an.total / region.count * 1000) : null,
  };
}
function renderCompareChart(a, b){
  const months = a.monthly.length >= b.monthly.length ? a.monthly : b.monthly;
  const vals = [...a.monthly, ...b.monthly].map(m => m.ppp).filter(v => v != null);
  if (!vals.length || months.length < 2) return '';
  const colors = ['#4b8ef7', '#f0715f'];
  const W = 860, H = 240, ml = 54, mr = 20, mt = 16, mb = 32;
  const iw = W-ml-mr, ih = H-mt-mb;
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = Math.max((hi-lo)*0.12, 1);
  const x = i => ml + (iw/Math.max(months.length-1,1))*i;
  const y = v => mt + ih - ((v-(lo-pad))/((hi+pad)-(lo-pad) || 1))*ih;
  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="두 지역 월별 중위 평당가 비교">`;
  for (let t = 0; t <= 4; t++){
    const v = (lo-pad) + ((hi+pad)-(lo-pad))*t/4;
    svg += `<line class="gridline" x1="${ml}" y1="${y(v)}" x2="${ml+iw}" y2="${y(v)}"/>`
        +  `<text class="axis-text" x="${ml-8}" y="${y(v)+4}" text-anchor="end">${nf(Math.round(v))}</text>`;
  }
  [[a,0],[b,1]].forEach(([s,i]) => {
    const color = colors[i];
    const pts = s.monthly.map((m,j) => m.ppp == null ? null : [x(j), y(m.ppp)]).filter(Boolean);
    if (pts.length >= 2)
      svg += `<path d="${pts.map((p,k)=>(k?'L':'M')+p[0].toFixed(1)+' '+p[1].toFixed(1)).join(' ')}"`
          +  ` fill="none" stroke="${color}" stroke-width="2.2" stroke-linejoin="round"/>`;
    pts.forEach(p => { svg += `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="2.8" fill="${color}"/>`; });
  });
  const step = Math.ceil(months.length/8);
  months.forEach((m,i) => { if (i % step && i !== months.length-1) return;
    svg += `<text class="axis-text" x="${x(i)}" y="${mt+ih+18}" text-anchor="middle">${m.ym.slice(2)}</text>`; });
  svg += '</svg>';
  const legend = [[a,0],[b,1]].map(([s,i]) =>
    `<span><i style="background:${colors[i]}"></i>${esc(s.label)}</span>`).join('');
  return `<div class="legend" style="margin-bottom:6px">${legend}</div>${svg}`;
}
function renderCompare(){
  const targets = comparisonTargets();
  const opts = targets.map(t => `<option value="${esc(t.key)}">${esc(t.label)}</option>`).join('');
  if (!targets.some(t => t.key === cmpA)) cmpA = targets[0] ? targets[0].key : null;
  if (!targets.some(t => t.key === cmpB)) cmpB = targets[1] ? targets[1].key : null;
  $('#cmp-a').innerHTML = opts; $('#cmp-b').innerHTML = opts;
  if (cmpA != null) $('#cmp-a').value = cmpA;
  if (cmpB != null) $('#cmp-b').value = cmpB;
  $('#cmp-a').onchange = () => { cmpA = $('#cmp-a').value; renderCompare(); };
  $('#cmp-b').onchange = () => { cmpB = $('#cmp-b').value; renderCompare(); };

  const a = comparisonData(cmpA), b = comparisonData(cmpB);
  if (!a || !b){ $('#cmp-body').innerHTML = '<p class="sub">비교할 지역이 부족하다.</p>'; return; }

  const rows = [
    ['거래건수', nf(a.count), nf(b.count)],
    ['중위 평당가(만원)', nf(a.median_ppp), nf(b.median_ppp)],
    ['25~75% 평당가', `${nf(a.p25_ppp)}~${nf(a.p75_ppp)}`, `${nf(b.p25_ppp)}~${nf(b.p75_ppp)}`],
    ['중위 거래가', fmtAmount(a.median_amount), fmtAmount(b.median_amount)],
    ['평균 전용(㎡)', a.avg_area ?? '–', b.avg_area ?? '–'],
    ['전세가율', a.jeonse_pct != null ? `${a.jeonse_pct}%` : '–',
                 b.jeonse_pct != null ? `${b.jeonse_pct}%` : '–'],
    ['갭투자 비율', a.gap_pct != null ? `${a.gap_pct}%` : '–',
                   b.gap_pct != null ? `${b.gap_pct}%` : '–'],
    ['확인 필요 거래(1,000건당)', a.anomaly_per1000 != null ? `${a.anomaly_per1000}건` : '–',
                               b.anomaly_per1000 != null ? `${b.anomaly_per1000}건` : '–'],
  ];
  const diff = (a.median_ppp && b.median_ppp) ? change(b.median_ppp, a.median_ppp) : null;
  $('#cmp-body').innerHTML =
    `<div class="cmp-grid" style="margin-bottom:14px">
      <div></div><div class="cmp-h">${esc(a.label)}</div><div class="cmp-h">${esc(b.label)}</div>
      ${rows.map(([label, av, bv]) => `<div>${label}</div>
          <div class="cmp-v">${av}</div><div class="cmp-v">${bv}</div>`).join('')}
    </div>
    ${diff != null ? `<p class="sub" style="margin:0 0 12px">중위 평당가 기준
      <b style="color:var(--text)">${esc(b.label)}</b>는
      <b style="color:var(--text)">${esc(a.label)}</b>보다 ${pct(diff)}.</p>` : ''}
    ${renderCompareChart(a, b)}`;
}

/* ---------- 신도시 프리미엄 ----------
   검단·판교·미사·위례 등 택지지구가 걸친 시군구(들) 전체 대비 얼마나 비싸거나
   싼지. _special_area_row() 가 이미 낸 parent_median_ppp/parent_premium_pct 를
   그대로 보여준다 - 새 집계는 없다. */
const newtownSort = {key: 'parent_premium_pct', dir: -1};
function renderNewtownPremium(){
  const rows = V().sido.filter(e => e.umd_rows && e.parent_premium_pct != null);
  if (!rows.length){ $('#newtown-card').style.display = 'none'; return; }
  $('#newtown-card').style.display = '';
  $('#newtown-note').innerHTML =
    `등록된 신도시(택지지구) ${rows.length}개가 자신이 걸친 시군구 전체 평당가 대비 `
    + `얼마나 비싸거나 싼지다. 위례처럼 시군구 여러 개(성남시 수정구·하남시·송파구)에 `
    + `걸친 경우 그 시군구들을 합친 전체를 기준선으로 쓴다.`;
  renderSortChips($('#newtown-sort'),
    [['parent_premium_pct','프리미엄'], ['median_ppp','평당가'], ['count','거래건수']],
    newtownSort, renderNewtownPremium);
  const sorted = sortRows(rows, newtownSort.key, newtownSort.dir);
  const max = Math.max(...sorted.map(r => Math.abs(r.parent_premium_pct)), 1);
  $('#newtown').innerHTML = sorted.map(r => `<div class="dist-row">
      <div style="font-size:12.5px">${esc(r.sido)}</div>
      <div class="track"><div class="fill" style="width:${(Math.abs(r.parent_premium_pct)/max*100).toFixed(1)}%;
        background:${r.parent_premium_pct >= 0 ? 'var(--up)' : 'var(--down)'}"></div></div>
      <div class="dist-val">${pct(r.parent_premium_pct)}
        <span class="muted">· 평당 ${nf(r.median_ppp)}만(구 전체 ${nf(r.parent_median_ppp)}만) · ${r.count}건</span></div>
    </div>`).join('');
  $('#newtown-warn').innerHTML =
    `<span class="muted">거친 기준이다 - "신도시 핵심 법정동 중위" 대 "원도심을 포함한 `
    + `시군구 전체 중위"를 견준 것이라, 어느 방향으로든 신도시가 주변 시세보다 비싼지 `
    + `싼지 정도만 가늠한다.</span>`;
}

/* ---------- 면적대별 프리미엄 추이 ---------- */
function renderAreaPremium(){
  const ap = byS(D.area_premium);
  if (!ap){ $('#area-premium-card').style.display = 'none'; return; }
  const nonBase = ap.bucket_labels.filter(l => l !== ap.base_bucket);
  const months = ap.monthly.filter(m => nonBase.some(l => m.buckets[l].premium_pct != null));
  if (!months.length){ $('#area-premium-card').style.display = 'none'; return; }
  $('#area-premium-card').style.display = '';

  // 색은 상승·하락 의미(--up/--down)가 아니라 면적 구간을 구분하는 용도라 별개 팔레트를
  // 쓴다 - 파랑->초록->빨강이 --accent/--down 끼리처럼 서로 비슷해 겹쳐 보이지 않는다.
  const colors = ['#2160c2', '#3fae6a', '#df3d4d'];
  const W = 860, H = 260, ml = 46, mr = 20, mt = 16, mb = 34;
  const iw = W-ml-mr, ih = H-mt-mb;
  const vals = months.flatMap(m => nonBase.map(l => m.buckets[l].premium_pct)).filter(v => v != null);
  const lo = Math.min(0, ...vals), hi = Math.max(0, ...vals);
  const pad = Math.max((hi-lo)*0.12, 1);
  const x = i => ml + (iw/Math.max(months.length-1,1))*i;
  const y = v => mt + ih - ((v-(lo-pad))/((hi+pad)-(lo-pad) || 1))*ih;

  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="면적대별 기준 구간 대비 평당가 프리미엄 추이">`;
  for (let t = 0; t <= 4; t++){
    const v = (lo-pad) + ((hi+pad)-(lo-pad))*t/4;
    svg += `<line class="gridline" x1="${ml}" y1="${y(v)}" x2="${ml+iw}" y2="${y(v)}"/>`
        +  `<text class="axis-text" x="${ml-8}" y="${y(v)+4}" text-anchor="end">${v.toFixed(0)}%</text>`;
  }
  svg += `<line x1="${ml}" y1="${y(0)}" x2="${ml+iw}" y2="${y(0)}" stroke="var(--muted)"`
      +  ` stroke-dasharray="4 4" opacity=".55"/>`;
  nonBase.forEach((label, li) => {
    const color = colors[li % colors.length];
    const pts = months.map((m,i) => m.buckets[label].premium_pct == null
      ? null : [x(i), y(m.buckets[label].premium_pct)]).filter(Boolean);
    if (pts.length >= 2){
      svg += `<path d="${pts.map((p,i)=>(i?'L':'M')+p[0].toFixed(1)+' '+p[1].toFixed(1)).join(' ')}"`
          +  ` fill="none" stroke="${color}" stroke-width="2.2" stroke-linejoin="round"/>`;
    }
    pts.forEach(p => { svg += `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="2.8" fill="${color}"/>`; });
  });
  const step = Math.ceil(months.length/8);
  months.forEach((m,i) => { if (i % step && i !== months.length-1) return;
    svg += `<text class="axis-text" x="${x(i)}" y="${mt+ih+18}" text-anchor="middle">${m.ym.slice(2)}</text>`; });
  svg += '</svg>';

  const legend = nonBase.map((l,i) =>
    `<span><i style="background:${colors[i%colors.length]}"></i>${esc(l)}</span>`).join('');
  $('#area-premium-chart').innerHTML = `<div class="legend" style="margin-bottom:6px">${legend}</div>` + svg;

  const last = months[months.length-1];
  const parts = nonBase.map(l => `${esc(l)} ${last.buckets[l].premium_pct == null
    ? '–' : pct(last.buckets[l].premium_pct)}`).join(' · ');
  $('#area-premium-note').innerHTML =
    `기준 구간(<b style="color:var(--text)">${esc(ap.base_bucket)}</b>) 평당가 대비, `
    + `${last.ym} 기준 ${parts}.`;
  $('#area-premium-warn').innerHTML =
    `<span class="muted">월 ${ap.min_month_rows}건 미만인 구간은 표시하지 않는다. `
    + `평형별 구성(신축·구축 비중 등)이 달마다 달라질 수 있어, 격차 변화를 곧바로 `
    + `"대형이 더 올랐다/내렸다"로 단정하기는 조심스럽다.</span>`;
}

/* ---------- 층별 프리미엄 ---------- */
function renderFloorPremium(){
  const fp = byS(D.floor_premium);
  if (!fp || !fp.buckets.some(b => b.premium_pct != null)){ $('#floor-card').style.display = 'none'; return; }
  $('#floor-card').style.display = '';
  $('#floor-note').innerHTML =
    `같은 단지 × 같은 전용타입 안에서, 그 조합의 중위 평당가 대비 편차다 `
    + `(거래 ${fp.min_group}건 이상인 ${nf(fp.groups_used)}개 조합). `
    + `전체 평균으로 저층·고층을 비교하면 고층 단지가 대체로 신축이라는 효과가 섞여 `
    + `실제보다 크게 나온다.`;
  const vals = fp.buckets.map(b => Math.abs(b.premium_pct || 0));
  const max = Math.max(...vals, 1);
  $('#floorprem').innerHTML = fp.buckets.map(b => {
    const v = b.premium_pct;
    const w = v == null ? 0 : Math.abs(v) / max * 50;   // 0을 중앙에 두고 좌우로
    const left = v == null ? 50 : (v < 0 ? 50 - w : 50);
    return `<div class="dist-row">
      <div>${b.bucket}</div>
      <div class="track" style="position:relative">
        <div style="position:absolute;left:50%;top:0;bottom:0;width:1px;background:var(--line)"></div>
        <div class="fill" style="position:absolute;left:${left}%;width:${w}%;
          background:${v < 0 ? 'var(--down)' : 'var(--up)'}"></div>
      </div>
      <div class="dist-val"><b style="color:var(--text)">${v == null ? '–' : (v > 0 ? '+' : '') + v + '%'}</b>
        · 거래 ${nf(b.count)}건</div>
    </div>`;
  }).join('');
}

/* ---------- 전세가율 ---------- */
function renderJeonse(){
  const j = byS(D.jeonse);
  if (!j || !j.regions || !j.regions.length){ $('#jeonse-card').style.display = 'none'; return; }
  $('#jeonse-card').style.display = '';
  $('#jeonse-note').innerHTML =
    `수도권 중위 <b style="color:var(--text)">${j.overall_pct}%</b> · `
    + `같은 단지 × 같은 전용타입끼리 짝지어 계산 (${nf(j.matched_pairs)}쌍 매칭) · `
    + `양쪽 모두 ${j.min_pairs}건 이상, 시군구당 ${j.min_region_samples}개 단지 이상만 집계`;
  renderSortChips($('#jeonse-sort'),
    [['jeonse_ratio_pct','전세가율'], ['matched_complexes','단지수']], jeonseSort, renderJeonse);
  const rows = sortRows(j.regions, jeonseSort.key, jeonseSort.dir);
  const max = Math.max(...rows.map(r => r[jeonseSort.key]), 1);
  $('#jeonse').innerHTML = rows.map(r => `<div class="dist-row">
      <div style="font-size:12.5px">${esc(shortName(r.region))}</div>
      <div class="track"><div class="fill" style="width:${(r[jeonseSort.key]/max*100).toFixed(1)}%"></div></div>
      <div class="dist-val"><b style="color:var(--text)">${r.jeonse_ratio_pct}%</b>
        · 단지 ${nf(r.matched_complexes)}개</div>
    </div>`).join('');
}

/* ---------- 건축연령대별 전세가율 ---------- */
function renderJeonseByAge(){
  const j = byS(D.jeonse_by_age);
  if (!j || !j.buckets.some(b => b.jeonse_ratio_pct != null)){
    $('#jeonse-age-card').style.display = 'none'; return;
  }
  $('#jeonse-age-card').style.display = '';
  const vals = j.buckets.map(b => b.jeonse_ratio_pct).filter(v => v != null);
  const max = Math.max(...vals, 1);
  $('#jeonse-age').innerHTML = j.buckets.map(b => `<div class="dist-row">
      <div>${esc(b.bucket)}</div>
      <div class="track"><div class="fill" style="width:${b.jeonse_ratio_pct == null ? 0
        : (b.jeonse_ratio_pct/max*100).toFixed(1)}%"></div></div>
      <div class="dist-val">${b.jeonse_ratio_pct == null ? '<span class="muted">표본 부족</span>'
        : `<b style="color:var(--text)">${b.jeonse_ratio_pct}%</b>`} · 단지 ${nf(b.count)}개</div>
    </div>`).join('');
  $('#jeonse-age-note').innerHTML =
    `단지 × 전용타입 ${nf(j.matched_pairs)}쌍을 준공연도로 나눠 봤다 `
    + `(구간당 단지 ${j.min_bucket_samples}개 이상만 표시). `
    + `<span class="muted">신축은 전세 공급이 적어 전세가율이 낮고, 구축일수록 매매가 `
    + `대비 전세가 비중이 높아지는 경향이 있다고 알려져 있다 - 실제 이 값이 그 통설과 `
    + `맞는지 확인하는 용도다.</span>`;
}

/* ---------- 갱신 인상률 (임대차 2법 5% 상한) ----------
   전월세 원본의 contractType·preDeposit·useRRRight 를 여기서 처음 쓴다. 인상률은
   순수 전세끼리 갱신된 건만이라 월세가 섞인 갱신은 애초에 빠져 있다(집계 단계에서). */
function renderRenewal(){
  const r = byS(D.renewal_hike);
  if (!r || r.overall.median_pct == null){ $('#renewal-card').style.display = 'none'; return; }
  $('#renewal-card').style.display = '';
  $('#renewal-note').innerHTML =
    `순수 전세끼리 갱신된 <b style="color:var(--text)">${nf(r.overall.count)}건</b>에서 `
    + `인상률 중위 <b style="color:var(--text)">${r.overall.median_pct}%</b> `
    + `(25~75% ${r.overall.p25_pct}~${r.overall.p75_pct}%) — 법정 상한 `
    + `${r.cap_pct}%에 몰려 있다. <b style="color:var(--text)">${r.overall.over_cap_pct}%</b>가 `
    + `그 상한을 넘는다.`;

  const mk = (label, s, color) => `<div class="dist-row">
      <div>${esc(label)}</div>
      <div class="track" style="display:flex;flex-direction:column;gap:2px;height:26px;background:none">
        <div style="flex:1;background:var(--panel-2);border-radius:3px;overflow:hidden">
          <div class="fill" style="width:${Math.min(s.median_pct ?? 0, 20)/20*100}%;background:${color}"></div></div>
      </div>
      <div class="dist-val">중위 <b style="color:var(--text)">${s.median_pct ?? '–'}%</b>
        · 상한 초과 <b style="color:var(--text)">${s.over_cap_pct ?? '–'}%</b> (${nf(s.count)}건)</div>
    </div>`;
  // 상한은 갱신청구권을 "실제로 행사한" 갱신에만 적용된다. 둘을 나란히 보여줘야
  // "미기재도 다 위반"으로 오해하지 않는다.
  $('#renewal-split').innerHTML =
    mk('청구권 사용', r.used_right, 'var(--down)') + mk('사용 미기재', r.not_marked, 'var(--up)');

  const months = r.monthly.filter(m => m.median_pct != null);
  const maxM = Math.max(...months.map(m => m.median_pct), r.cap_pct, 1);
  $('#renewal-monthly').innerHTML = months.map(m => `<div class="dist-row">
      <div>${esc(m.ym)}</div>
      <div class="track"><div class="fill" style="width:${(m.median_pct/maxM*100).toFixed(1)}%;
        background:${m.median_pct > r.cap_pct ? 'var(--up)' : 'var(--accent)'}"></div></div>
      <div class="dist-val"><b style="color:var(--text)">${m.median_pct}%</b>
        · 상한 초과 ${m.over_cap_pct}% (${nf(m.count)}건)</div>
    </div>`).join('') || '<p class="sub">표본이 충분한 달이 없다.</p>';

  renderSortChips($('#renewal-region-sort'),
    [['over_cap_pct','상한 초과'], ['median_pct','중위 인상률'], ['count','건수']],
    renewalSort, renderRenewal);
  const regions = sortRows(r.regions, renewalSort.key, renewalSort.dir).slice(0, 15);
  const maxR = Math.max(...regions.map(x => x[renewalSort.key]), 1);
  $('#renewal-regions').innerHTML = regions.map(x => `<div class="dist-row">
      <div style="font-size:12.5px">${esc(shortName(x.region))}</div>
      <div class="track"><div class="fill" style="width:${(x[renewalSort.key]/maxR*100).toFixed(1)}%;background:var(--up)"></div></div>
      <div class="dist-val"><b style="color:var(--text)">${x.over_cap_pct}%</b> 초과
        · 중위 ${x.median_pct}% · ${nf(x.count)}건</div>
    </div>`).join('') || '<p class="sub">표본 충분한 시군구가 없다.</p>';

  $('#renewal-warn').innerHTML =
    `<b>상한은 갱신청구권을 실제로 행사한 갱신에만 적용된다.</b> "사용 미기재"는 `
    + `집주인·세입자가 협의로 조정한 임의 갱신일 수 있어 처음부터 상한 대상이 아니다 — `
    + `그런데도 인상률이 더 높고 산포도 넓다(위 두 줄 비교). `
    + `청구권을 쓴 갱신조차 <b style="color:var(--text)">${r.used_right.over_cap_pct}%</b>가 `
    + `상한을 넘는 것만 실제 위반 후보로 봐야 한다. `
    + `<span class="muted">계약당사자 사정을 알 수 없어 위반을 확정할 수는 없다.</span>`;
}

/* ---------- 전월세전환율 ----------
   전세보증금을 월세로 바꿀 때 적용되는 비율. 한국부동산원이 매달 발표하는 값과
   같은 방식(단지 x 타입 안에서 전세 중위 보증금 대비 환산)으로 낸다. */
function renderConversion(){
  const c = byS(D.rent_conversion);
  if (!c || c.overall.median_pct == null){ $('#conversion-card').style.display = 'none'; return; }
  $('#conversion-card').style.display = '';
  $('#conversion-note').innerHTML =
    `월세 계약 ${nf(c.wolse_total)}건 중 짝지을 전세 표본이 있는 `
    + `<b style="color:var(--text)">${nf(c.matched)}건</b>에서 전환율 중위 `
    + `<b style="color:var(--text)">${c.overall.median_pct}%</b> `
    + `(25~75% ${c.overall.p25_pct}~${c.overall.p75_pct}%). `
    + `같은 단지 × 같은 전용타입의 중위 전세보증금을 기준으로 "이 월세 계약이 전세였다면 `
    + `냈을 값"으로 환산했다.`;

  const months = c.monthly.filter(m => m.median_pct != null);
  const maxM = Math.max(...months.map(m => m.median_pct), 1);
  $('#conversion-monthly').innerHTML = months.map(m => `<div class="dist-row">
      <div>${esc(m.ym)}</div>
      <div class="track"><div class="fill" style="width:${(m.median_pct/maxM*100).toFixed(1)}%"></div></div>
      <div class="dist-val"><b style="color:var(--text)">${m.median_pct}%</b> · ${nf(m.count)}건</div>
    </div>`).join('') || '<p class="sub">표본이 충분한 달이 없다.</p>';

  renderSortChips($('#conversion-region-sort'),
    [['median_pct','전환율'], ['count','건수']], conversionSort, renderConversion);
  const regions = sortRows(c.regions, conversionSort.key, conversionSort.dir).slice(0, 15);
  const maxR = Math.max(...regions.map(x => x[conversionSort.key]), 1);
  $('#conversion-regions').innerHTML = regions.map(x => `<div class="dist-row">
      <div style="font-size:12.5px">${esc(shortName(x.region))}</div>
      <div class="track"><div class="fill" style="width:${(x[conversionSort.key]/maxR*100).toFixed(1)}%"></div></div>
      <div class="dist-val"><b style="color:var(--text)">${x.median_pct}%</b> · ${nf(x.count)}건</div>
    </div>`).join('') || '<p class="sub">표본 충분한 시군구가 없다.</p>';

  $('#conversion-warn').innerHTML =
    `전환율이 높을수록 세입자가 같은 보증금 차이에 더 많은 월세를 낸다는 뜻이다. `
    + `법정 상한(기준금리 + 2%p)을 넘는지는 이 표에서 판정하지 않는다 — 실거래가 API 에는 `
    + `계약 시점의 기준금리가 없어, 상한과 견주려면 그 시점 기준금리를 따로 대야 한다. `
    + `<span class="muted">30%를 넘는 값은 표본 오류로 보고 제외했다.</span>`;
}

/* ---------- 갭투자(전세 낀 매매) 비율 추정 ---------- */
const gapSort = {key: 'pct', dir: -1};
function renderGapInvestment(){
  const g = byS(D.gap_investment);
  if (!g || g.overall_pct == null){ $('#gap-card').style.display = 'none'; return; }
  $('#gap-card').style.display = '';
  $('#gap-note').innerHTML =
    `판정 가능한 매매 <b style="color:var(--text)">${nf(g.eligible)}건</b> 중 `
    + `매매 계약 전후 ${g.window_days}일 안에 같은 단지 × 같은 전용타입 × 같은 층에서 `
    + `새 전세 계약이 신고된 것은 <b style="color:var(--text)">${g.overall_pct}%</b>`
    + `(${nf(g.matched)}건)다.`;

  const months = g.monthly.filter(m => m.pct != null);
  const maxM = Math.max(...months.map(m => m.pct), 1);
  $('#gap-monthly').innerHTML = months.map(m => `<div class="dist-row">
      <div>${esc(m.ym)}</div>
      <div class="track"><div class="fill" style="width:${(m.pct/maxM*100).toFixed(1)}%"></div></div>
      <div class="dist-val"><b style="color:var(--text)">${m.pct}%</b> · ${nf(m.matched)}/${nf(m.count)}건</div>
    </div>`).join('') || '<p class="sub">표본이 충분한 달이 없다.</p>';

  renderSortChips($('#gap-region-sort'), [['pct','비율'], ['count','건수']], gapSort, renderGapInvestment);
  const regions = sortRows(g.regions, gapSort.key, gapSort.dir).slice(0, 15);
  const maxR = Math.max(...regions.map(x => x[gapSort.key]), 1);
  $('#gap-regions').innerHTML = regions.map(x => `<div class="dist-row">
      <div style="font-size:12.5px">${esc(shortName(x.region))}</div>
      <div class="track"><div class="fill" style="width:${(x[gapSort.key]/maxR*100).toFixed(1)}%"></div></div>
      <div class="dist-val"><b style="color:var(--text)">${x.pct}%</b> · ${nf(x.matched)}/${nf(x.count)}건</div>
    </div>`).join('') || '<p class="sub">표본 충분한 시군구가 없다.</p>';

  $('#gap-warn').innerHTML =
    `<b>이 값은 "갭투자로 볼 수 있는 거래의 상한"이지, 갭투자 확정치가 아니다.</b> `
    + `전월세 API 에는 동(건물) 정보가 없어 같은 층까지만 맞춰본다 — 대단지는 한 층에도 `
    + `세대가 여럿이라, 완전히 무관한 다른 세대의 우연한 전세 계약과 구분이 안 된다. `
    + `반대로 <b>매수 전부터 살던 세입자를 그대로 승계하는 갭투자는 새 계약 신고 자체가 `
    + `없어 이 지표로는 못 잡는다</b> — 그래서 실제 갭투자 비율과는 양방향으로 어긋날 수 있다. `
    + `<br><span class="muted">월별 추이의 <b>최근 한두 달은 낮게 나오는 것이 정상이다</b> — `
    + `매매 이후 최대 ${g.window_days}일 뒤까지도 전세 계약을 볼 수 있어야 하는데, 최근 달은 `
    + `아직 그만큼의 시간이 지나지 않아 매칭될 기회 자체가 적다. 감소세로 읽으면 안 된다.</span>`;
}

/* ---------- 거래 형태 ---------- */
function renderDealType(){
  const dt = byS(D.deal_type);
  if (!dt){ return; }
  const total = dt.broker.count + dt.direct.count || 1;
  const rows = [
    ['중개거래', dt.broker, dt.broker.count / total],
    ['직거래', dt.direct, dt.direct.count / total],
  ];
  $('#dealtype').innerHTML = rows.map(([label, s, share]) => `<div class="dist-row">
      <div>${label}</div>
      <div class="track"><div class="fill" style="width:${(share*100).toFixed(1)}%"></div></div>
      <div class="dist-val">${(share*100).toFixed(1)}% · ${nf(s.count)}건 ·
        <b style="color:var(--text)">${nf(s.median_ppp)}</b>만원/평</div>
    </div>`).join('')
    + (dt.direct_vs_broker_pct == null ? '' :
       `<p class="sub" style="margin:6px 0 0">직거래 중위 평당가는 중개거래 대비
        <b style="color:var(--text)">${dt.direct_vs_broker_pct}%</b></p>`);
}

/* ================================================================
   입체 지도

   외부 라이브러리 없이 축측투영(axonometric)으로 직접 그린다. 시군구 경계를
   밑면으로 두고 지표값만큼 기둥을 세운 뒤, 카메라에서 보이는 옆면만 골라
   명암을 넣는다. 순서는 화가 알고리즘 — 먼 셀부터 그려서 가까운 셀이 덮게 한다.
   ================================================================ */
const MAP = {
  metric: 'median_ppp',
  rot: -20, tilt: 47, exag: 1.0,
  month: null,          // null = 전체 기간, 아니면 월 인덱스
  playing: false, timer: null,
  sel: null,            // 고정한 셀
  labels: false,
  geom: null,
};
const MAP_DEFAULT = {rot: -20, tilt: 47, exag: 1.0};

const METRICS = {
  median_ppp: {label:'중위 평당가', unit:'만원/평', kind:'seq', monthly:'ppp',
               fmt:v => nf(Math.round(v))},
  count:      {label:'거래건수', unit:'건', kind:'seq', monthly:'count',
               fmt:v => nf(Math.round(v))},
  mom_ppp_pct:{label:'전월비 평당가', unit:'%', kind:'div', monthly:null,
               fmt:v => (v>0?'+':'') + v.toFixed(1)},
  budget:     {label:'예산 도달률', unit:'%', kind:'seq', monthly:null,
               fmt:v => v.toFixed(1)},
  // 매물 소재지와 중개사 소재지가 다른 거래의 비중. "이 동네를 사는 사람이 이 동네
  // 사람인가"에 가장 가까운 관측값이다.
  outside_pct:{label:'외지 중개', unit:'%', kind:'seq', monthly:null,
               fmt:v => v.toFixed(1)},
};
// 낮은 값 -> 높은 값. 남색에서 시작해 마지막에 산호색으로 튄다. 시작을 너무 어둡게
// 잡으면 값이 하위에 몰린 경기 외곽이 전부 같은 색으로 뭉개진다.
const RAMP_SEQ = ['#20428f','#2160c2','#1b8fbe','#1eab8f','#8cc44f','#f3c53c','#f2803a','#df3d4d'];
// 발산형(전월비)은 가운데가 중립이어야 한다. 0 근처가 회색이 되도록 잡는다.
const RAMP_DIV = ['#2f74c8','#5f9fd8','#93b8cf','#69748c','#d9a08c','#e06a4c','#cf2f36'];
// 값이 없거나 필터에서 빠진 셀의 색. 다크에서 쓰던 남회색을 라이트 배경에 그대로 쓰면
// 흐려지기는커녕 제일 무겁게 보인다. 테마에 맞춰 뒤로 물러나는 쪽으로 잡는다.
const noval = () => document.documentElement.dataset.theme === 'light' ? '#c6d0e0' : '#3a4560';
const LIGHT = [-0.56, -0.83];      // 화면 왼쪽 앞에서 오는 빛

function hex2rgb(h){ const n = parseInt(h.slice(1), 16);
  return [n >> 16 & 255, n >> 8 & 255, n & 255]; }
function rgb2hex(c){ return '#' + c.map(v =>
  Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2,'0')).join(''); }
function mixHex(a, b, t){ const A = hex2rgb(a), B = hex2rgb(b);
  return rgb2hex([0,1,2].map(i => A[i] + (B[i]-A[i]) * t)); }
function rampAt(ramp, t){
  t = Math.max(0, Math.min(1, t || 0));
  const x = t * (ramp.length - 1), i = Math.floor(x);
  return i >= ramp.length - 1 ? ramp[ramp.length-1] : mixHex(ramp[i], ramp[i+1], x - i);
}
function shade(hex, f){ return rgb2hex(hex2rgb(hex).map(v => v * f)); }
function rampCss(ramp){
  return `linear-gradient(90deg,${ramp.join(',')})`;
}

/* --- 셀 -> 시군구 코드들 --- */
const CELL_MEMBERS = (() => {
  const m = {};
  if (GEO) for (const [lawd, cell] of Object.entries(GEO.cell_of)) (m[cell] ||= []).push(lawd);
  return m;
})();

/* --- 값 계산 ---------------------------------------------------
   병합 셀(옛 중구+동구 등)은 여러 시군구를 한 칸에 담는다. 중위값은 원자료 없이
   합칠 수 없으므로 거래건수 가중평균으로 근사하고, 그 사실을 툴팁에 적는다.
   거래건수는 단순 합, 예산 도달률은 분자·분모를 각각 합쳐 정확히 계산한다.       */
function budgetShare(lawds){
  if (!PI) return null;
  let hit = 0, tot = 0;
  for (const l of lawds){
    const rows = PI_BY_LAWD[l] || [];
    tot += rows.length;
    for (const r of rows)
      if (r[PIC.median_amount] <= BST.budget && r[PIC.area_type] >= BST.area) hit++;
  }
  return tot ? hit / tot * 100 : null;
}

// 시군구 코드 -> 랭킹 행. cellValue 가 한 프레임에 천 번 넘게 불려서 매번
// 새로 만들면 회전이 눈에 띄게 끊긴다.
let _byLawd = {key:null, map:null};
function regionsByLawd(){
  if (_byLawd.key !== dealType)
    _byLawd = {key:dealType, map:Object.fromEntries(V().regions.map(r => [r.lawd_cd, r]))};
  return _byLawd.map;
}

function cellValue(cell, key, mi){
  const lawds = CELL_MEMBERS[cell] || [];
  if (!lawds.length) return null;
  if (key === 'budget') return budgetShare(lawds);

  const v = V();
  if (mi != null && METRICS[key].monthly){
    const rm = v.region_monthly || D.region_monthly;
    if (!rm) return null;
    if (key === 'count'){
      let s = 0, seen = false;
      for (const l of lawds){ const e = rm.regions[l]; if (!e) continue; seen = true; s += e.count[mi] || 0; }
      return seen ? s : null;
    }
    let num = 0, den = 0;
    for (const l of lawds){
      const e = rm.regions[l]; if (!e) continue;
      const val = e.ppp[mi], w = e.count[mi];
      if (val == null || !w) continue;
      num += val * w; den += w;
    }
    return den ? num / den : null;
  }

  const by = regionsByLawd();
  if (key === 'count'){
    let s = 0, seen = false;
    for (const l of lawds){ const r = by[l]; if (!r) continue; seen = true; s += r.count || 0; }
    return seen ? s : null;
  }
  let num = 0, den = 0;
  for (const l of lawds){
    const r = by[l]; if (!r) continue;
    // 가중치는 지표마다 다르다. 전월비는 기준월 건수, 외지 중개는 판정 가능했던
    // 건수(중개사 소재지가 있는 건)로 묶어야 병합 셀의 합산이 어긋나지 않는다.
    const val = r[key];
    const w = (key === 'mom_ppp_pct' ? r.ref_count
             : key === 'outside_pct' ? r.outside_judged
             : r.count) || 0;
    if (val == null || !w) continue;
    num += val * w; den += w;
  }
  return den ? num / den : null;
}

function mapDomain(key, scope){
  // 눈금을 두 벌로 나눈다.
  //   scope='static'  — 전체 기간 한 장. 그 화면의 최대·최소에 눈금을 꽉 채운다.
  //   scope='monthly' — 모든 달을 한꺼번에 넣어 재생 내내 고정한다. 매달 다시 잡으면
  //                     색이 늘 같아 보여서 아무것도 변하지 않는 것처럼 읽힌다.
  // 한 벌로 합치면 월별 최대치(표본이 얇은 달에 튄다)가 눈금 위쪽을 먹어버려,
  // 정작 첫 화면인 전체 기간이 램프의 아래쪽에만 몰린다(실측: 강남 10,939인데
  // 눈금 상한이 12,907이라 최고가 지역이 빨강까지 가지 못했다).
  const met = METRICS[key], cells = Object.keys(GEO.cells);
  const vals = [];
  const push = mi => { for (const c of cells){ const v = cellValue(c, key, mi); if (v != null) vals.push(v); } };
  if (scope === 'monthly' && met.monthly) (D.region_monthly?.months || []).forEach((_, i) => push(i));
  else push(null);
  if (!vals.length) return {lo:0, hi:1, ramp:RAMP_SEQ, kind:'seq', norm:() => 0, height:() => 0};

  if (met.kind === 'div'){
    const m = Math.max(...vals.map(Math.abs), 0.1);
    return {lo:-m, hi:m, ramp:RAMP_DIV, kind:'div',
            norm:v => 0.5 + 0.5 * v / m,
            height:v => 0.05 + 0.95 * Math.abs(v) / m};
  }
  const lo = Math.min(...vals), hi = Math.max(...vals), span = (hi - lo) || 1;
  return {lo, hi, ramp:RAMP_SEQ, kind:'seq',
          norm:v => (v - lo) / span,
          height:v => 0.05 + 0.95 * (v - lo) / span};
}

// 눈금 계산은 78개 셀 × 16개 월을 훑는다. 시점을 끌 때마다 다시 하면 회전이 끊기고,
// 애초에 시점이 바뀐다고 눈금이 달라지지도 않는다.
let _dom = {k:null, v:null};
function domainFor(key){
  const scope = MAP.month == null ? 'static' : 'monthly';
  const k = [key, scope, dealType, BST.budget, BST.area].join('|');
  if (_dom.k !== k) _dom = {k, v: mapDomain(key, scope)};
  return _dom.v;
}

function mapLabelText(name){
  const s = String(name).split('(')[0].trim()
    .replace(/^(서울특별시|인천광역시|경기도)\s*/, '');
  const w = s.split(' '), last = w[w.length-1];
  // "수원시 장안구" 는 구 이름만, "화성시 4개 구" 는 통째로 쓴다.
  return (w.length > 1 && last.length >= 2 && /[구시군]$/.test(last)) ? last : s;
}

/* --- 기하 준비(한 번만) --- */
function prepGeom(){
  if (MAP.geom || !GEO) return MAP.geom;
  const KX = Math.cos(37.5 * Math.PI / 180);   // 위도 37.5°에서 경도 1°는 위도 1°의 0.79배
  const raw = [];
  for (const [cell, rings] of Object.entries(GEO.cells))
    for (const r of rings){
      let sx = 0, sy = 0;
      for (const p of r){ sx += p[0]; sy += p[1]; }
      raw.push({cell, pts:r, cx:sx/r.length, cy:sy/r.length});
    }
  // 옹진군의 서해 먼바다 섬(백령·연평)은 본토에서 150km 넘게 떨어져 있다. 함께 그리면
  // 화면의 3분의 1이 빈 바다가 되고 수도권 본토가 그만큼 작아진다. 아예 빼고 그 사실을
  // 화면에 적는다 — 시야만 좁히면 잘린 섬이 프레임 가장자리에 걸려 더 이상하다.
  const med = a => { const s = [...a].sort((x,y) => x-y); return s[s.length >> 1]; };
  const mx = med(raw.map(r => r.cx)), my = med(raw.map(r => r.cy));
  const core = raw.filter(r => Math.abs(r.cx-mx) < 1.2 && Math.abs(r.cy-my) < 1.2);
  const outside = raw.length - core.length;
  let lo0=1e9, hi0=-1e9, lo1=1e9, hi1=-1e9;
  for (const r of core) for (const p of r.pts){
    if (p[0]<lo0) lo0=p[0]; if (p[0]>hi0) hi0=p[0];
    if (p[1]<lo1) lo1=p[1]; if (p[1]>hi1) hi1=p[1];
  }
  const cx = (lo0+hi0)/2, cy = (lo1+hi1)/2;
  const toWorld = p => [(p[0]-cx)*KX, p[1]-cy];

  const byCell = {};
  for (const r of core){
    let pts = r.pts.map(toWorld);
    // 감김 방향을 반시계로 통일한다. 옆면의 앞뒤 판정이 이 방향에 걸려 있다.
    let a2 = 0;
    for (let i = 0; i < pts.length; i++){
      const p = pts[i], q = pts[(i+1) % pts.length];
      a2 += p[0]*q[1] - q[0]*p[1];
    }
    if (a2 < 0) pts.reverse();
    (byCell[r.cell] ||= []).push(pts);
  }
  const cells = Object.entries(byCell).map(([cell, rings]) => {
    let sx = 0, sy = 0, n = 0;
    // 대표점은 가장 큰 링 기준이다. 작은 섬들이 중심을 바다로 끌고 가면
    // 라벨과 앞뒤 정렬이 어긋난다.
    const main = rings.reduce((a,b) => a.length >= b.length ? a : b);
    for (const p of main){ sx += p[0]; sy += p[1]; n++; }
    return {cell, rings, cx:sx/n, cy:sy/n};
  });
  const span = Math.max((hi0-lo0)*KX, hi1-lo1);
  MAP.geom = {cells, span, outside};
  return MAP.geom;
}

/* --- 렌더 ---
   quick=true 면 SVG 만 다시 그린다. 시점을 끄는 동안에는 범례·순위·주석이 바뀌지
   않는데, 매 프레임 다시 만들면 그것만으로 프레임이 밀린다. */
function renderMap(quick){
  if (!GEO) return;
  const g = prepGeom();
  const key = MAP.metric, met = METRICS[key], dom = domainFor(key);
  const mi = MAP.month;

  const W = 980, H = 580;
  const a = MAP.rot * Math.PI/180, t = MAP.tilt * Math.PI/180;
  const ca = Math.cos(a), sa = Math.sin(a), st = Math.sin(t), ct = Math.cos(t);

  const activeSido = sido;
  const sidoOf = cell => {
    const l = (CELL_MEMBERS[cell] || [])[0];
    return l && REGION_BY_CODE[l] ? REGION_BY_CODE[l].sido : null;
  };

  // 1) 기둥 높이를 먼저 정한다. 화면 맞춤이 높이에 걸려 있어서다.
  const hMax = g.span * 0.42 * MAP.exag;
  const dull = noval();
  // 관심단지가 있는 시군구를 표시한다. 지도를 열었을 때 "내가 보는 동네가 어디였지"를
  // 다시 찾지 않아도 되게 하는 것이 목적이다.
  const wl = watchedLawds();
  const watchedCells = new Set();
  for (const l of wl){ const cell = GEO.cell_of[l]; if (cell) watchedCells.add(cell); }
  const info = g.cells.map(c => {
    const v = cellValue(c.cell, key, mi);
    const inSido = activeSido === 'ALL' || sidoOf(c.cell) === activeSido;
    const col = v == null ? dull : rampAt(dom.ramp, dom.norm(v));
    return {c, v, inSido,
            base: inSido ? col : mixHex(col, dull, 0.8),
            h: (v == null ? 0.02 : dom.height(v)) * hMax * (inSido ? 1 : 0.12)};
  });

  // 2) 밑면과 윗면을 모두 넣어 실제 차지하는 넓이를 잰다. 밑면만 재고 "가장 높은
  //    기둥만큼" 여백을 잡으면, 그 높이에 닿는 셀이 하나뿐이라 화면의 절반이 빈다.
  let x0=1e9, x1=-1e9, y0=1e9, y1=-1e9;
  for (const {c, h} of info) for (const r of c.rings) for (const p of r){
    const Xr = p[0]*ca - p[1]*sa, Yr = p[0]*sa + p[1]*ca;
    const yb = -(Yr*st), yt = yb - h*ct;
    if (Xr<x0) x0=Xr; if (Xr>x1) x1=Xr;
    if (yt<y0) y0=yt; if (yb>y1) y1=yb;
  }
  const spanX = (x1-x0) || 1, spanY = (y1-y0) || 1;
  const s = Math.min((W-40)/spanX, (H-40)/spanY);
  const ox = (W - spanX*s)/2 - x0*s;
  const oy = (H - spanY*s)/2 - y0*s;
  const P = (X, Y, Z) => {
    const Xr = X*ca - Y*sa, Yr = X*sa + Y*ca;
    return (ox + Xr*s).toFixed(1) + ',' + (oy - (Yr*st + Z*ct)*s).toFixed(1);
  };

  // 3) 먼 셀부터. 카메라는 -Yr 쪽에 있으므로 Yr 이 큰 셀이 멀다.
  const order = info.map((d, i) => ({i, Yr: d.c.cx*sa + d.c.cy*ca}))
                    .sort((p, q) => q.Yr - p.Yr);

  let out = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="수도권 시군구 입체 지도">`;
  // 밑면 윤곽을 먼저 한 겹 깔면 기둥이 바닥에 붙어 보인다.
  let plate = '';
  for (const c of g.cells)
    for (const r of c.rings) plate += 'M' + r.map(p => P(p[0],p[1],0)).join('L') + 'Z';
  out += `<path class="plate" d="${plate}"/>`;

  const labels = [], stars = [];
  const BUCKETS = 12;   // 옆면 명암 단계. 벽 하나당 path 를 만들면 2천 개가 넘는다.
  for (const {i} of order){
    const {c, v, inSido, base, h} = info[i];
    const buckets = new Map();
    for (const ring of c.rings){
      const n = ring.length;
      for (let k = 0; k < n; k++){
        const p = ring[k], q = ring[(k+1) % n];
        const pXr = p[0]*ca - p[1]*sa, qXr = q[0]*ca - q[1]*sa;
        // 반시계 링에서 바깥 법선이 카메라를 향하는 옆면은 dx>0 인 변이다.
        const dx = qXr - pXr;
        if (dx <= 0) continue;
        const dy = (q[0]*sa + q[1]*ca) - (p[0]*sa + p[1]*ca);
        const L = Math.hypot(dx, dy) || 1;
        const lam = Math.max(0.30, Math.min(1.0,
          0.50 + 0.38 * ((dy/L)*LIGHT[0] + (-dx/L)*LIGHT[1])));
        const b = Math.round(lam * BUCKETS);
        const seg = `M${P(p[0],p[1],0)}L${P(q[0],q[1],0)}L${P(q[0],q[1],h)}L${P(p[0],p[1],h)}Z`;
        buckets.set(b, (buckets.get(b) || '') + seg);
      }
    }
    let body = '';
    for (const [b, d] of buckets) body += `<path d="${d}" fill="${shade(base, b/BUCKETS)}"/>`;
    const top = c.rings.map(r => 'M' + r.map(p => P(p[0],p[1],h)).join('L') + 'Z').join('');
    const watched = watchedCells.has(c.cell);
    body += `<path d="${top}" fill="${base}" stroke="${watched ? '#f5c451' : shade(base, 1.45)}"`
         +  ` stroke-width="${watched ? 2 : 0.8}"/>`;
    const sel = MAP.sel === c.cell ? ' class="sel"' : '';
    out += `<g data-cell="${esc(c.cell)}"${sel}>${body}</g>`;
    if (watched) stars.push(P(c.cx, c.cy, h));
    if (MAP.labels && inSido && v != null){
      const [lx, ly] = P(c.cx, c.cy, h).split(',');
      labels.push({x:+lx, y:+ly - 5, v, text: mapLabelText(GEO.labels[c.cell] || c.cell)});
    }
  }
  // 라벨은 기둥에 가리면 못 읽으니 맨 위에 한 겹으로 올린다. 서울 도심은 구가 다닥다닥
  // 붙어 있어 전부 찍으면 글자가 겹쳐 아무것도 안 읽힌다. 값이 큰 곳부터 자리를
  // 잡고, 이미 놓인 라벨과 겹치는 것은 버린다.
  labels.sort((a, b) => b.v - a.v);
  const placed = [];
  for (const L of labels){
    if (placed.some(q => Math.abs(q.x - L.x) < 42 && Math.abs(q.y - L.y) < 13)) continue;
    placed.push(L);
    out += `<text class="maplabel" x="${L.x.toFixed(1)}" y="${L.y.toFixed(1)}" `
         + `text-anchor="middle">${esc(L.text)}</text>`;
  }
  for (const xy of stars){
    const [sx, sy] = xy.split(',');
    out += `<text class="maplabel" x="${sx}" y="${(+sy - 15).toFixed(1)}" text-anchor="middle"`
        +  ` fill="#f5c451" style="font-size:14px">★</text>`;
  }
  out += '</svg>';
  $('#map').innerHTML = out;
  if (quick) return;

  // 범례 / 눈금
  $('#m-ramp').style.background = rampCss(dom.ramp);
  $('#m-lo').textContent = met.fmt(dom.lo) + met.unit;
  $('#m-hi').textContent = met.fmt(dom.hi) + met.unit;
  renderMapRank(dom);
  renderMapCaveat();
}

function renderMapCaveat(){
  const g = MAP.geom;
  const note = GEO.note ? GEO.note + ' ' : '';
  $('#m-caveat').innerHTML = esc(note)
    + `기둥 높이와 색은 모두 <b>${METRICS[MAP.metric].label}</b>이다. `
    + (MAP.metric === 'mom_ppp_pct'
        ? `발산형 눈금이라 가운데가 0%이고, 높이는 변화의 크기(절대값)다. `
        : '')
    + `병합 셀(옛 중구+동구 등)의 중위값은 원자료 없이 합칠 수 없어 거래건수 가중평균으로 `
    + `근사했다 — 기둥을 누르면 구성 시군구의 개별 값이 나온다. `
    + (g && g.outside ? `옹진군의 서해 먼바다 섬 등 ${g.outside}개 링은 화면 밖이다. ` : '');
}

/* --- 오른쪽 순위 목록: 지도의 범례이자 목차 --- */
function renderMapRank(dom){
  const key = MAP.metric, met = METRICS[key], mi = MAP.month;
  const rows = Object.keys(GEO.cells).map(cell => ({
    cell, name: GEO.labels[cell] || cell, v: cellValue(cell, key, mi),
  })).filter(r => r.v != null);
  rows.sort((a,b) => b.v - a.v);
  const maxAbs = Math.max(...rows.map(r => Math.abs(r.v)), 1e-9);
  $('#m-ranktitle').innerHTML =
    `<b style="color:var(--text)">${esc(met.label)}</b> 순위 · ${rows.length}개 셀`
    + (mi == null ? '' : ` · ${esc(D.region_monthly.months[mi])}`);
  $('#m-ranklist').innerHTML = rows.map(r => `
    <div class="rankbar${MAP.sel===r.cell?' sel':''}" data-cell="${esc(r.cell)}">
      <div style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap"
           title="${esc(r.name)}">${esc(shortName(r.name))}</div>
      <div class="rt"><div class="rf" style="width:${(Math.abs(r.v)/maxAbs*100).toFixed(1)}%;
        background:${rampAt(dom.ramp, dom.norm(r.v))}"></div></div>
      <div class="rv">${met.fmt(r.v)}</div>
    </div>`).join('');
  $('#m-ranklist').querySelectorAll('.rankbar').forEach(el =>
    el.onclick = () => selectCell(el.dataset.cell));
}

/* --- 선택한 셀의 월별 궤적 --- */
function selectCell(cell){
  MAP.sel = (MAP.sel === cell) ? null : cell;
  renderMap();
  renderMapDetail();
  if (MAP.sel) $('#m-detail-card').scrollIntoView({behavior:'smooth', block:'nearest'});
}

let detailLawd = null;
function renderMapDetail(){
  const card = $('#m-detail-card');
  if (!MAP.sel){
    $('#m-dtitle').textContent = '지역 상세';
    $('#m-dmembers').innerHTML = '';
    $('#m-dsub').textContent = '지도에서 기둥을 누르거나 오른쪽 순위에서 지역을 고르면 그 지역의 월별 궤적이 여기에 나온다.';
    $('#m-dchart').innerHTML = '';
    return;
  }
  const lawds = CELL_MEMBERS[MAP.sel] || [];
  if (!lawds.includes(detailLawd)) detailLawd = lawds[0];
  $('#m-dtitle').textContent = GEO.labels[MAP.sel] || MAP.sel;
  // 병합 셀은 어느 시군구의 궤적인지 골라야 한다. 합쳐서 그리면 두 지역의
  // 서로 다른 움직임이 한 선으로 뭉개진다.
  $('#m-dmembers').innerHTML = lawds.length < 2 ? '' : lawds.map(l =>
    `<button class="chip" data-l="${esc(l)}" aria-pressed="${l===detailLawd}">`
    + `${esc(shortName((REGION_BY_CODE[l]||{}).region || l))}</button>`).join('');
  $('#m-dmembers').querySelectorAll('.chip').forEach(b =>
    b.onclick = () => { detailLawd = b.dataset.l; renderMapDetail(); });

  const r = REGION_BY_CODE[detailLawd];
  const rm = (V().region_monthly || D.region_monthly);
  const e = rm && rm.regions[detailLawd];
  if (!r || !e){ $('#m-dsub').textContent = '이 지역의 거래 기록이 없다.'; $('#m-dchart').innerHTML = ''; return; }

  $('#m-dsub').innerHTML =
    `중위 평당가 <b style="color:var(--text)">${nf(r.median_ppp)}</b>만원/평 `
    + `(수도권 ${r.rank}위) · 중위 거래가 <b style="color:var(--text)">${fmtAmount(r.median_amount)}</b> · `
    + `거래 ${nf(r.count)}건 · 전월비 평당가 ${pct(r.mom_ppp_pct)} · `
    + `25~75% ${nf(r.p25_ppp)}~${nf(r.p75_ppp)}만원`;

  const months = rm.months, prov = new Set(D.meta.provisional_months || []);
  const W = 860, H = 250, ml = 52, mr = 56, mt = 14, mb = 40;
  const iw = W-ml-mr, ih = H-mt-mb, bw = iw/months.length;
  const maxC = Math.max(...e.count, 1);
  const vals = e.ppp.filter(v => v != null);
  const pMax = vals.length ? Math.max(...vals) : 1, pMin = vals.length ? Math.min(...vals) : 0;
  const pad = Math.max((pMax-pMin)*0.35, pMax*0.03);
  const pLo = Math.max(0, pMin-pad), pHi = pMax+pad;
  const x = i => ml + bw*i + bw*0.5;
  const yC = v => mt + ih - (v/maxC)*ih;
  const yP = v => mt + ih - ((v-pLo)/((pHi-pLo)||1))*ih;

  let svg = `<svg viewBox="0 0 ${W} ${H}">`;
  for (let k = 0; k <= 4; k++){
    const y = mt + ih - ih*k/4;
    svg += `<line class="gridline" x1="${ml}" y1="${y}" x2="${ml+iw}" y2="${y}"/>`
        +  `<text class="axis-text" x="${ml-8}" y="${y+4}" text-anchor="end">${nf(Math.round(maxC*k/4))}</text>`
        +  `<text class="axis-text" x="${ml+iw+8}" y="${y+4}">${nf(Math.round(pLo+(pHi-pLo)*k/4))}</text>`;
  }
  months.forEach((ym, i) => {
    const h = ih - (yC(e.count[i]) - mt);
    svg += `<rect class="bar${prov.has(ym)?' prov':''}" x="${ml+bw*i+bw*0.18}" y="${yC(e.count[i])}"`
        +  ` width="${bw*0.64}" height="${Math.max(h,0)}" rx="3"><title>${ym} ${nf(e.count[i])}건</title></rect>`;
  });
  const pts = months.map((ym,i) => e.ppp[i] == null ? null : [x(i), yP(e.ppp[i])]).filter(Boolean);
  if (pts.length > 1)
    svg += `<path class="pline" d="${pts.map((p,i)=>(i?'L':'M')+p[0].toFixed(1)+' '+p[1].toFixed(1)).join(' ')}"/>`;
  months.forEach((ym,i) => { if (e.ppp[i] == null) return;
    svg += `<circle class="pdot" cx="${x(i)}" cy="${yP(e.ppp[i])}" r="3.2">`
        +  `<title>${ym} ${nf(e.ppp[i])}만원/평</title></circle>`; });
  const step = months.length > 8 ? 2 : 1;
  months.forEach((ym,i) => { if (i % step && i !== months.length-1) return;
    svg += `<text class="axis-text" x="${x(i)}" y="${mt+ih+18}" text-anchor="middle">${ym.slice(2)}</text>`; });
  svg += `<text class="axis-text" x="${ml}" y="${H-6}">건수</text>`
      +  `<text class="axis-text" x="${ml+iw}" y="${H-6}" text-anchor="end">만원/평</text></svg>`;
  $('#m-dchart').innerHTML = svg
    + `<p class="sub" style="margin-top:10px">월별 중위 평당가는 표본이 `
    + `${rm.min_samples}건 미만인 달을 비운다. 두세 건짜리 중위값이 시장 변화처럼 보이면 안 된다.</p>`;
  renderUmdBreakdown(detailLawd);
}

/* --- 법정동 드릴다운: 시군구 하나를 한 단계 더 내려간다 --- */
function renderUmdBreakdown(lawd){
  const box = $('#m-dumd');
  const ub = D.umd_breakdown;
  const rows = ub && ub.regions[lawd];
  if (!rows || !rows.length){
    box.innerHTML = ub
      ? `<p class="sub">이 시군구에는 거래 ${ub.min_deals}건 이상인 법정동이 없다.</p>` : '';
    return;
  }
  const max = Math.max(...rows.map(r => r.median_ppp || 0), 1);
  const region = (REGION_BY_CODE[lawd] || {});
  // 시군구 중위와 견줘야 "이 동이 구 안에서 어디쯤인가"가 읽힌다.
  const base = region.median_ppp;
  box.innerHTML =
    `<h2 style="font-size:14.5px;margin:0 0 4px">법정동별 중위 평당가</h2>`
    + `<p class="sub" style="margin:0 0 12px">${esc(shortName(region.region || ''))} 안에서 `
    + `거래 ${ub.min_deals}건 이상인 법정동 ${rows.length}개 · 비싼 순`
    + (base ? ` · 시군구 중위 <b style="color:var(--text)">${nf(base)}</b>만원/평` : '') + `</p>`
    + `<div class="dist">` + rows.map(r => {
        const rel = base ? (r.median_ppp - base) / base * 100 : null;
        return `<div class="dist-row">
          <div style="font-size:12.5px">${esc(r.umd)}</div>
          <div class="track"><div class="fill" style="width:${(r.median_ppp/max*100).toFixed(1)}%"></div></div>
          <div class="dist-val"><b style="color:var(--text)">${nf(r.median_ppp)}</b>만원/평
            · ${nf(r.count)}건${rel == null ? '' : ' · 구 대비 ' + pct(rel)}</div>
        </div>`;
      }).join('') + `</div>`;
}

/* --- 컨트롤 --- */
function setupMap(){
  // 경계 파일 없이도 나머지 대시보드는 그대로 돌아야 한다. 빈 탭을 남기는 대신 숨긴다.
  if (!GEO){
    const b = $('#tabs .tab[data-tab="map"]');
    if (b) b.hidden = true;
    $('#pane-map').remove();
    return;
  }
  $('#map-metric').innerHTML = Object.entries(METRICS).map(([k, m]) =>
    `<button data-m="${k}" aria-pressed="${k===MAP.metric}">${esc(m.label)}</button>`).join('');
  $('#map-metric').querySelectorAll('button').forEach(b => b.onclick = () => {
    MAP.metric = b.dataset.m;
    if (!METRICS[MAP.metric].monthly) MAP.month = null;
    stopPlay(); syncMapControls(); renderMap();
  });

  const months = (D.region_monthly || {}).months || [];
  $('#m-month').max = String(Math.max(months.length - 1, 0));
  $('#m-month').value = String(Math.max(months.length - 1, 0));

  // 시점만 바꾸는 조작은 SVG 만 다시 그린다(범례·순위는 그대로다).
  const bind = (sel, key) => $(sel).oninput = e => { MAP[key] = +e.target.value; renderMap(true); };
  bind('#m-rot', 'rot'); bind('#m-tilt', 'tilt');
  $('#m-exag').oninput = e => { MAP.exag = +e.target.value/100; renderMap(true); };
  $('#m-labels').onchange = e => { MAP.labels = e.target.checked; renderMap(true); };
  $('#m-reset').onclick = () => { Object.assign(MAP, MAP_DEFAULT); syncMapControls(); renderMap(true); };

  $('#m-month').oninput = e => { MAP.month = +e.target.value; syncMapControls(); renderMap(); };
  $('#m-allmonths').onclick = () => { stopPlay(); MAP.month = null; syncMapControls(); renderMap(); };
  $('#m-play').onclick = () => MAP.playing ? stopPlay() : startPlay();

  ['#mb-budget','#mb-area'].forEach(s => $(s).oninput = () => {
    syncBudgetInputs('map'); renderBudget(); if (MAP.metric === 'budget') renderMap(); });

  // 끌어서 시점 변경. 가로는 방위각, 세로는 카메라 고도.
  const stage = $('#stage');
  let drag = null;
  stage.addEventListener('pointerdown', e => {
    // 포인터를 캡처하면 이후 이벤트의 target 이 stage 가 되어 어느 기둥을 눌렀는지
    // 알 수 없다. 누른 순간에 미리 집어둔다.
    const g = e.target.closest && e.target.closest('g[data-cell]');
    drag = {x:e.clientX, y:e.clientY, rot:MAP.rot, tilt:MAP.tilt, moved:0,
            cell: g ? g.dataset.cell : null};
    $('#maptip').style.opacity = 0;
    stage.classList.add('drag'); stage.setPointerCapture(e.pointerId);
  });
  stage.addEventListener('pointermove', e => {
    if (!drag){ hoverMap(e); return; }
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    drag.moved = Math.max(drag.moved, Math.abs(dx) + Math.abs(dy));
    MAP.rot = ((drag.rot + dx*0.4 + 180) % 360 + 360) % 360 - 180;
    MAP.tilt = Math.max(14, Math.min(80, drag.tilt + dy*0.25));
    syncMapControls(); renderMap(true);
  });
  const end = () => {
    if (!drag) return;
    // 끌고 나서 손을 떼는 것은 선택이 아니다. 5px 미만만 클릭으로 본다.
    if (drag.moved < 5 && drag.cell) selectCell(drag.cell);
    stage.classList.remove('drag'); drag = null;
  };
  stage.addEventListener('pointerup', end);
  stage.addEventListener('pointercancel', end);
  stage.addEventListener('pointerleave', () => { $('#maptip').style.opacity = 0; });

  syncMapControls();
  renderMapDetail();
}

function syncMapControls(){
  $('#m-rot').value = String(Math.round(MAP.rot));
  $('#m-tilt').value = String(Math.round(MAP.tilt));
  $('#m-exag').value = String(Math.round(MAP.exag*100));
  $('#m-labels').checked = MAP.labels;
  $('#map-metric').querySelectorAll('button').forEach(b =>
    b.setAttribute('aria-pressed', String(b.dataset.m === MAP.metric)));
  const months = (D.region_monthly || {}).months || [];
  const hasMonthly = !!METRICS[MAP.metric].monthly && months.length > 0;
  $('#m-playctl').style.display = hasMonthly ? '' : 'none';
  $('#m-budgetctl').style.display = MAP.metric === 'budget' ? '' : 'none';
  $('#mb-note').textContent = PI
    ? `${PI.window[0]}~${PI.window[PI.window.length-1]} 중개거래 기준 단지×전용타입 중 조건을 만족하는 비율`
    : '시세 인덱스가 없어 계산할 수 없다';
  // 전체 기간으로 돌아왔는데 슬라이더 손잡이가 중간에 남아 있으면 어느 쪽이 맞는지
  // 알 수 없다. 끝으로 돌려 놓는다.
  $('#m-month').value = String(MAP.month == null ? Math.max(months.length-1, 0) : MAP.month);
  $('#m-monthlabel').textContent = MAP.month == null ? '전체 기간'
    : months[MAP.month] + ((D.meta.provisional_months || []).includes(months[MAP.month]) ? ' (잠정)' : '');
  $('#m-play').textContent = MAP.playing ? '⏸ 정지' : '▶ 재생';
}

function startPlay(){
  const months = (D.region_monthly || {}).months || [];
  if (!months.length || !METRICS[MAP.metric].monthly) return;
  MAP.playing = true;
  if (MAP.month == null) MAP.month = 0;
  MAP.timer = setInterval(() => {
    MAP.month = (MAP.month + 1) % months.length;
    syncMapControls(); renderMap();
  }, 780);
  syncMapControls(); renderMap();
}
function stopPlay(){
  MAP.playing = false;
  if (MAP.timer){ clearInterval(MAP.timer); MAP.timer = null; }
  syncMapControls();
}

function hoverMap(e){
  const tip = $('#maptip');
  const g = e.target.closest && e.target.closest('g[data-cell]');
  if (!g){ tip.style.opacity = 0; return; }
  const cell = g.dataset.cell, met = METRICS[MAP.metric];
  const v = cellValue(cell, MAP.metric, MAP.month);
  const lawds = CELL_MEMBERS[cell] || [];
  // 병합 셀은 합친 값 하나만 보여주면 어느 쪽 이야기인지 알 수 없다. 구성 시군구를
  // 낱개로 같이 적는다.
  const parts = lawds.length < 2 ? '' :
    `<div class="parts">${lawds.map(l => {
      const one = oneRegionValue(l);
      const r = REGION_BY_CODE[l] || {};
      return `${esc(shortName(r.region || l))} ${one == null ? '–' : met.fmt(one)}`;
    }).join(' · ')}</div>`;
  tip.innerHTML = `<b>${esc(GEO.labels[cell] || cell)}</b><br>`
    + `${esc(met.label)} <b>${v == null ? '–' : met.fmt(v)}</b>${esc(met.unit)}`
    + (MAP.month == null ? '' : ` <span class="muted">(${esc((D.region_monthly.months||[])[MAP.month])})</span>`)
    + parts;
  const rect = $('#stage').getBoundingClientRect();
  tip.style.transform =
    `translate(${(e.clientX - rect.left)}px, ${(e.clientY - rect.top)}px) translate(-50%, -125%)`;
  tip.style.opacity = 1;
}

// 병합 셀 툴팁에서 구성 시군구를 따로 보여줄 때 쓴다.
function oneRegionValue(lawd){
  if (MAP.metric === 'budget') return budgetShare([lawd]);
  const rm = V().region_monthly || D.region_monthly;
  if (MAP.month != null && METRICS[MAP.metric].monthly && rm && rm.regions[lawd]){
    const e = rm.regions[lawd];
    return MAP.metric === 'count' ? e.count[MAP.month] : e.ppp[MAP.month];
  }
  const r = REGION_BY_CODE[lawd];
  return r ? r[MAP.metric] : null;
}

/* ---------- 헤더 / 푸터 ---------- */
function renderMeta(){
  const m = D.meta;
  $('#sub').textContent =
    `${D.kpi.period_from} ~ ${D.kpi.period_to} · ${nf(D.regions.length)}개 시군구 · `
    + `거래 ${nf(D.kpi.total_deals)}건`;
  $('#gen').textContent = `집계 기준일 ${m.analyzed_at}`
    + (m.api_calls ? ` · API 호출 ${nf(m.api_calls)}회` : '');
  $('#cancel-note').textContent = `이번 집계에서 ${nf(m.excluded_canceled)}건 제외`;
  $('#ref-note').textContent = `${D.kpi.ref_month} · 최신월 ${D.kpi.latest_month}은 잠정`;
  const cr = (D.cancel_rate || []).filter(x => x.rate_pct != null);
  if (cr.length >= 2){
    const a = cr[0], b = cr[cr.length-1];
    $('#cancel-series').textContent = `${a.ym} ${a.rate_pct}% → ${b.ym} ${b.rate_pct}%`;
  }
  $('#yoy-note').innerHTML = D.monthly.length >= 15
    ? '전년 동월 대비는 기준월과 그 12개월 전을 비교한 값이다.'
    : `현재 ${D.monthly.length}개월치만 수집해 전년 동월 대비는 산출할 수 없다. `
      + '기준월(최신월-2)의 12개월 전까지 있어야 하므로 <code>--months 15</code> 이상이 필요하다.';
  if (GEO){
    const el = $('#geo-note');
    el.hidden = false;
    el.innerHTML = `<b>지도 경계</b> ${esc(GEO.license || '')} · ${esc(GEO.vintage || '')}년 기준. `
      + esc(GEO.note || '');
  }
  if (m.synthetic){
    $('#banner').innerHTML = `<div class="banner"><b>합성 샘플 데이터다.</b> `
      + `실제 실거래가가 아니라 화면 검증용으로 생성한 가짜 값이므로, `
      + `어떤 판단 근거로도 쓰면 안 된다.</div>`;
  }
}

/* ---------- 테마 ---------- */
// 상승·하락(--up/--down)은 고정하고 배경·강조색만 바꾼 네 가지 어두운 배색 +
// 기존 라이트 모드. "지금"이 기본값이라 이전에 저장된 다크/라이트 두 값짜리
// 설정도 자연스럽게 새 체계로 넘어온다(아래 마이그레이션).
const THEMES = [
  {key:'now',      label:'지금 · 네이비+블루'},
  {key:'teal',     label:'비바샘 틸'},
  {key:'midnight', label:'미드나잇 블루'},
  {key:'slate',    label:'슬레이트+앰버'},
  {key:'light',    label:'라이트'},
];
function renderThemePicker(){
  const cur = document.documentElement.dataset.theme;
  $('#theme-picker').innerHTML = THEMES.map(t =>
    `<button class="chip" data-theme-key="${t.key}" aria-pressed="${t.key===cur}">${esc(t.label)}</button>`
  ).join('');
  $('#theme-picker').querySelectorAll('.chip').forEach(b => b.onclick = () => {
    document.documentElement.dataset.theme = b.dataset.themeKey;
    try { localStorage.setItem('apt-theme', b.dataset.themeKey); } catch (e) {}
    renderThemePicker();
    // 지도 색은 SVG 안에 값으로 박혀 있어 CSS 변수만 바뀌어서는 따라오지 않는다.
    if (tab === 'map') renderMap();
  });
}
function initTheme(){
  let saved = null;
  try { saved = localStorage.getItem('apt-theme'); } catch (e) {}
  if (saved === 'dark') saved = 'now';              // 예전 두 값짜리 설정 이관
  if (!THEMES.some(t => t.key === saved)) saved = 'now';
  document.documentElement.dataset.theme = saved;
  renderThemePicker();
}

function renderAll(){
  renderFilters(); renderKpi(); renderChart(); renderTable();
  renderDist(); renderRecordHighs(); renderCompare(); renderNewtownPremium();
  renderAreaPremium(); renderFloorPremium();
  renderJeonse(); renderJeonseByAge();
  renderRenewal(); renderConversion(); renderGapInvestment(); renderDealType();
  renderMatchedIndex(); renderCancels(); renderSettlement(); renderParty();
  renderRebuild(); renderAnomalies();
  if (tab === 'map') { renderMap(); renderMapDetail(); }
}

initTheme();
renderMeta();
renderDist();
renderRecordHighs();
$('#b-budget').value = BST.budget; $('#b-area').value = BST.area;
if (GEO){ $('#mb-budget').value = BST.budget; $('#mb-area').value = BST.area; }
renderBudget();
renderAreaPremium();
renderFloorPremium();
renderJeonse();
renderJeonseByAge();
renderRenewal();
renderConversion();
renderGapInvestment();
renderDealType();
renderMatchedIndex();
renderCancels();
renderSettlement();
renderParty();
renderRebuild();
renderAnomalies();
setupMap();
setupWatchTools();
setupShareLink();
// 주소에 담긴 목록이 있으면 먼저 받아들인다(폰 -> PC 이동, 링크 공유).
const hashAdded = watchFromHash();
filterFromHash();
renderWatchAll();
renderAll();
if (hashAdded) switchTab('watch');
else if (restoredTab && restoredTab !== 'overview') switchTab(restoredTab);

$('#chart-mode').querySelectorAll('button').forEach(b => b.onclick = () => {
  chartMode = b.dataset.mode;
  $('#chart-mode').querySelectorAll('button').forEach(x =>
    x.setAttribute('aria-pressed', String(x.dataset.mode === chartMode)));
  renderChart();
});

$('#tabs').querySelectorAll('.tab').forEach(b => b.onclick = () => switchTab(b.dataset.tab));
$('#ovtabs').querySelectorAll('.tab').forEach(b => b.onclick = () => switchOvGroup(b.dataset.ovgroup));
if (GEO){
  $('#b-tomap').onclick = e => { e.preventDefault(); MAP.metric = 'budget';
    switchTab('map'); syncMapControls(); renderMap();
    $('#map-card').scrollIntoView({behavior:'smooth', block:'start'}); };
} else {
  $('#b-tomap-wrap').hidden = true;
}
$('#csv').onclick = downloadCsv;
$('#q').oninput = e => { query = e.target.value.trim(); renderTable(); };
['#b-budget','#b-area'].forEach(s => $(s).oninput = () => {
  syncBudgetInputs('overview'); renderBudget(); if (tab === 'map') renderMap(); });
$('#b-region').oninput = renderBudget;
window.addEventListener('resize', renderChart);
</script>
</body>
</html>
"""


def render(analytics, out_path, boundaries=None):
    synthetic = analytics["meta"].get("synthetic")
    heading = "수도권 아파트 실거래가 대시보드"
    title = ("[샘플] " if synthetic else "") + heading

    # </script> 가 데이터 안에 있으면 스크립트 태그가 조기에 닫힌다.
    def embed(obj):
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    html = (PAGE
            .replace("__TITLE__", title)
            .replace("__HEADING__", heading)
            .replace("__GEO__", embed(boundaries) if boundaries else "")
            .replace("__DATA__", embed(analytics)))
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)

    # 검색엔진 차단은 페이지 안 <meta robots> 하나로는 부족하다 - 그건 크롤러가 이미
    # 들어와서 읽어야 적용되는데, robots.txt 가 있으면 애초에 들어오지도 않는다.
    # index.html 과 같은 디렉터리(배포 루트)에 둬야 사이트 루트에서 서빙된다.
    robots_path = os.path.join(os.path.dirname(out_path) or ".", "robots.txt")
    with open(robots_path, "w", encoding="utf-8") as f:
        f.write("User-agent: *\nDisallow: /\n")
    return out_path


def load_boundaries(path):
    """경계 파일이 없으면 지도만 빠지고 나머지는 그대로 나온다."""
    if not path or not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else "live/index.html"
    geo_path = sys.argv[3] if len(sys.argv) > 3 else "data/boundaries.json"
    with open(src, encoding="utf-8") as f:
        analytics = json.load(f)
    geo = load_boundaries(geo_path)
    render(analytics, dst, boundaries=geo)
    print(f"대시보드 생성 -> {dst} ({os.path.getsize(dst)/1024:.0f}KB)"
          + ("" if geo else " · 경계 없음(지도 탭 비활성)"))


if __name__ == "__main__":
    main()
