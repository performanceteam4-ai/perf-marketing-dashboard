# -*- coding: utf-8 -*-
"""
퍼포먼스 마케팅 대시보드 (채널 + 앱스플라이어)
- 🎯 예산 액션보드: 캠페인 단위 목표ROAS 대비 증액/감액 플래그 (데일리 1순위)
- 📈 채널 요약 / 🎨 소재 성과 / 📋 원본·다운로드

실행: streamlit run app.py   (데이터 폴더: 환경변수 DASH_DATA_DIR, 기본 ./data)
폴더에 하루치 CSV(*_channel.csv / *_appsflyer.csv) 추가 후 🔄 새로고침하면 자동 반영.
"""
import os
import pandas as pd
import streamlit as st
import plotly.express as px

from data_loader import load_data

DATA_DIR = os.environ.get(
    "DASH_DATA_DIR",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"),
)

# ===== 액션 플래그 임계값 (조정 가능) =====
UP_RATIO = 1.20      # 달성률 ≥ 120% → 증액 후보
DOWN_RATIO = 0.80    # 달성률 < 80% → 감액 후보
MIN_PURCHASES = 20   # 구매건수 < N → 관망(저볼륨, ROAS 불안정)

st.set_page_config(page_title="퍼마 대시보드", page_icon="🎯", layout="wide")


@st.cache_data(ttl=60)
def get_data(data_dir: str):
    return load_data(data_dir)


def won(x):
    return f"₩{x:,.0f}" if pd.notna(x) else "-"


def flag_row(ratio, purchases):
    if pd.isna(ratio):
        return "❔ 미설정"
    if purchases < MIN_PURCHASES:
        return "⚠️ 관망"
    if ratio >= UP_RATIO:
        return "🟢 증액"
    if ratio < DOWN_RATIO:
        return "🔴 감액"
    return "⚪ 유지"


st.title("🎯 퍼포먼스 마케팅 대시보드")
data = get_data(DATA_DIR)
df = data["merged"]
if df.empty:
    st.error("데이터를 찾지 못했습니다. data/channel/*_channel.csv 가 있는지 확인하세요.")
    st.stop()
for w in data["warnings"]:
    st.warning(w)

# ================= 사이드바 =================
st.sidebar.header("필터")
if st.sidebar.button("🔄 데이터 새로고침"):
    st.cache_data.clear(); st.rerun()

dmin, dmax = df["일"].min(), df["일"].max()
dr = st.sidebar.date_input("기간", value=(dmin, dmax), min_value=dmin, max_value=dmax)
d0, d1 = (pd.to_datetime(dr[0]), pd.to_datetime(dr[1])) if isinstance(dr, (list, tuple)) and len(dr) == 2 else (dmin, dmax)
sel_ch = st.sidebar.multiselect("채널", sorted(df["채널"].dropna().unique()), default=sorted(df["채널"].dropna().unique()))
st.sidebar.caption(f"플래그 기준: 달성률 ≥{UP_RATIO:.0%} 증액 · <{DOWN_RATIO:.0%} 감액 · 구매<{MIN_PURCHASES} 관망")

f = df[(df["일"] >= d0) & (df["일"] <= d1) & (df["채널"].isin(sel_ch))]
if f.empty:
    st.info("선택한 필터에 해당하는 데이터가 없습니다."); st.stop()

# ===== 전일 대비용 최신일/직전일 =====
days = sorted(f["일"].dropna().unique())
latest = days[-1] if days else None
prev = days[-2] if len(days) >= 2 else None

tab_action, tab_ch, tab_cr, tab_raw = st.tabs(
    ["🎯 예산 액션보드", "📈 채널 요약", "🎨 소재 성과", "📋 원본·다운로드"])

# ==================================================================
# 🎯 예산 액션보드
# ==================================================================
with tab_action:
    st.caption(f"기간: {d0.date()} ~ {d1.date()} · 결정 단위: 캠페인(채널×캠페인) · 잣대: 목표 ROAS 대비")

    # 캠페인 단위 집계
    def agg_campaign(frame):
        g = frame.groupby(["채널", "캠페인", "캠페인목적"], as_index=False).agg(
            비용=("비용", "sum"), 구매매출=("구매매출_성과", "sum"),
            구매=("구매_성과", "sum"), 목표ROAS=("목표ROAS", "first"))
        g["ROAS"] = g["구매매출"] / g["비용"]
        g["달성률"] = g["ROAS"] / g["목표ROAS"]
        return g

    camp = agg_campaign(f)
    camp["액션"] = camp.apply(lambda r: flag_row(r["달성률"], r["구매"]), axis=1)

    # 전일 대비 ROAS Δ (2일 이상일 때)
    if prev is not None:
        cur = agg_campaign(f[f["일"] == latest])[["채널", "캠페인", "ROAS"]].rename(columns={"ROAS": "_r_cur"})
        pre = agg_campaign(f[f["일"] == prev])[["채널", "캠페인", "ROAS"]].rename(columns={"ROAS": "_r_prev"})
        camp = camp.merge(cur, on=["채널", "캠페인"], how="left").merge(pre, on=["채널", "캠페인"], how="left")
        camp["전일대비Δ"] = camp["_r_cur"] - camp["_r_prev"]
        camp = camp.drop(columns=["_r_cur", "_r_prev"])
    else:
        camp["전일대비Δ"] = pd.NA

    # KPI 스트립
    tot_cost, tot_rev = f["비용"].sum(), f["구매매출_성과"].sum()
    n_up = int((camp["액션"] == "🟢 증액").sum())
    n_down = int((camp["액션"] == "🔴 감액").sum())
    k = st.columns(4)
    k[0].metric("총 비용", won(tot_cost))
    k[1].metric("총 구매매출", won(tot_rev))
    k[2].metric("전체 ROAS", f"{(tot_rev/tot_cost*100):,.0f}%" if tot_cost else "-")
    k[3].metric("증액 / 감액 캠페인", f"🟢{n_up}  /  🔴{n_down}")

    # 액션 요약 카드 (비용 큰 순 = 레버 큰 것부터)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("##### 🔴 감액 후보 TOP5 (목표 미달·비용 큰 순)")
        down = camp[camp["액션"] == "🔴 감액"].sort_values("비용", ascending=False).head(5)
        st.dataframe(down[["채널","캠페인","비용","ROAS","목표ROAS","달성률"]].style.format(
            {"비용":"{:,.0f}","ROAS":"{:.0%}","목표ROAS":"{:.0%}","달성률":"{:.0%}"}),
            use_container_width=True, hide_index=True)
    with c2:
        st.markdown("##### 🟢 증액 후보 TOP5 (목표 초과·비용 큰 순)")
        up = camp[camp["액션"] == "🟢 증액"].sort_values("비용", ascending=False).head(5)
        st.dataframe(up[["채널","캠페인","비용","ROAS","목표ROAS","달성률"]].style.format(
            {"비용":"{:,.0f}","ROAS":"{:.0%}","목표ROAS":"{:.0%}","달성률":"{:.0%}"}),
            use_container_width=True, hide_index=True)

    # 버블차트: 비용(x) × ROAS(y), 색=액션, 목표선(전체 평균 목표)
    st.markdown("##### 비용 × ROAS (버블=구매매출, 색=액션)")
    color_map = {"🟢 증액":"#2ca02c","⚪ 유지":"#7f7f7f","🔴 감액":"#d62728","⚠️ 관망":"#ff7f0e","❔ 미설정":"#c7c7c7"}
    fig = px.scatter(camp, x="비용", y="ROAS", size="구매매출", color="액션",
                     color_discrete_map=color_map, hover_name="캠페인",
                     hover_data={"채널":True,"목표ROAS":":.0%","달성률":":.0%","구매":True},
                     size_max=45)
    fig.update_yaxes(tickformat=".0%")
    if camp["목표ROAS"].notna().any():
        fig.add_hline(y=camp["목표ROAS"].mean(), line_dash="dash", line_color="gray",
                      annotation_text="평균 목표ROAS")
    st.plotly_chart(fig, use_container_width=True)

    # 메인 테이블
    st.markdown("##### 캠페인 전체 (달성률 낮은 순)")
    show = camp.sort_values("달성률", ascending=True, na_position="last")[
        ["액션","채널","캠페인","비용","구매매출","ROAS","목표ROAS","달성률","전일대비Δ","구매"]]
    st.dataframe(show.style.format({
        "비용":"{:,.0f}","구매매출":"{:,.0f}","ROAS":"{:.0%}","목표ROAS":"{:.0%}",
        "달성률":"{:.0%}","전일대비Δ":"{:+.0%}","구매":"{:,.0f}"}),
        use_container_width=True, hide_index=True, height=430)
    st.download_button("⬇️ 액션보드 CSV", show.to_csv(index=False).encode("utf-8-sig"),
                       "budget_action_board.csv", "text/csv")

# ==================================================================
# 📈 채널 요약
# ==================================================================
with tab_ch:
    by_ch = f.groupby("채널", as_index=False).agg(
        비용=("비용","sum"), 구매매출=("구매매출_성과","sum"),
        노출=("노출","sum"), 클릭=("클릭","sum"), 구매=("구매_성과","sum"))
    by_ch["ROAS"] = by_ch["구매매출"]/by_ch["비용"]
    by_ch["CTR"] = by_ch["클릭"]/by_ch["노출"]
    a, b = st.columns(2)
    m = by_ch.melt(id_vars="채널", value_vars=["비용","구매매출"], var_name="지표", value_name="금액")
    a.plotly_chart(px.bar(m, x="채널", y="금액", color="지표", barmode="group", title="채널별 비용 vs 구매매출"), use_container_width=True)
    figr = px.bar(by_ch, x="채널", y="ROAS", color="채널", text_auto=".0%", title="채널별 ROAS")
    figr.update_yaxes(tickformat=".0%")
    b.plotly_chart(figr, use_container_width=True)

    st.markdown("##### 채널 × 캠페인목적")
    by_obj = f.groupby(["채널","캠페인목적"], as_index=False).agg(
        비용=("비용","sum"), 구매매출=("구매매출_성과","sum"), 구매=("구매_성과","sum"))
    by_obj["ROAS"] = by_obj["구매매출"]/by_obj["비용"]
    st.dataframe(by_obj.style.format({"비용":"{:,.0f}","구매매출":"{:,.0f}","구매":"{:,.0f}","ROAS":"{:.0%}"}),
                 use_container_width=True, hide_index=True)

    if f["일"].nunique() > 1:
        ts = f.groupby("일", as_index=False).agg(비용=("비용","sum"), 구매매출=("구매매출_성과","sum"))
        ts["ROAS"] = ts["구매매출"]/ts["비용"]
        t1, t2 = st.columns(2)
        t1.plotly_chart(px.line(ts, x="일", y=["비용","구매매출"], markers=True, title="일자별 비용/매출"), use_container_width=True)
        figt = px.line(ts, x="일", y="ROAS", markers=True, title="일자별 ROAS"); figt.update_yaxes(tickformat=".0%")
        t2.plotly_chart(figt, use_container_width=True)

# ==================================================================
# 🎨 소재 성과
# ==================================================================
with tab_cr:
    by_type = f.groupby("소재유형", as_index=False).agg(
        소재수=("소재","nunique"), 노출=("노출","sum"), 클릭=("클릭","sum"),
        비용=("비용","sum"), 구매=("구매_성과","sum"), 구매매출=("구매매출_성과","sum"))
    by_type["CTR"] = by_type["클릭"]/by_type["노출"]
    by_type["ROAS"] = by_type["구매매출"]/by_type["비용"]
    by_type = by_type.sort_values("구매매출", ascending=False)
    tc = st.columns(3)
    tc[0].plotly_chart(px.bar(by_type, x="소재유형", y="비용", color="소재유형", text_auto=".2s", title="유형별 비용"), use_container_width=True)
    tc[1].plotly_chart(px.bar(by_type, x="소재유형", y="구매매출", color="소재유형", text_auto=".2s", title="유형별 구매매출"), use_container_width=True)
    figtr = px.bar(by_type, x="소재유형", y="ROAS", color="소재유형", text_auto=".0%", title="유형별 ROAS"); figtr.update_yaxes(tickformat=".0%")
    tc[2].plotly_chart(figtr, use_container_width=True)

    piv = f.groupby(["채널","소재유형"], as_index=False).agg(비용=("비용","sum"), 구매매출=("구매매출_성과","sum"))
    piv["ROAS"] = piv["구매매출"]/piv["비용"]
    heat = piv.pivot(index="채널", columns="소재유형", values="ROAS")
    st.plotly_chart(px.imshow(heat, text_auto=".0%", aspect="auto", color_continuous_scale="Blues", title="채널 × 소재유형 ROAS"), use_container_width=True)
    st.dataframe(by_type.style.format({"노출":"{:,.0f}","클릭":"{:,.0f}","비용":"{:,.0f}","구매":"{:,.0f}","구매매출":"{:,.0f}","CTR":"{:.2%}","ROAS":"{:.0%}"}),
                 use_container_width=True, hide_index=True)

# ==================================================================
# 📋 원본·다운로드
# ==================================================================
with tab_raw:
    cols = ["일","채널","캠페인","캠페인목적","그룹","소재","소재유형","노출","클릭","비용","CTR","CPC","CPM",
            "회원가입_성과","구매_성과","구매매출_성과","CPA_가입","CPA_구매","ROAS","목표ROAS"]
    cols = [c for c in cols if c in f.columns]
    st.dataframe(f[cols], use_container_width=True, height=460)
    st.download_button("⬇️ 조인 결과 CSV", f[cols].to_csv(index=False).encode("utf-8-sig"),
                       "marketing_merged.csv", "text/csv")
    with st.expander("ℹ️ 데이터 소스 / 규칙"):
        st.write("**읽은 파일:**", data["files"])
        st.write("조인 키: 일+캠페인+그룹+소재 · 노출/비용=채널, 성과=앱스플라이어(폴백 채널)")
        st.write("목표 ROAS: data/targets.csv (채널×캠페인목적, 캠페인 오버라이드 가능)")
