# -*- coding: utf-8 -*-
"""
채널 데이터 + 앱스플라이어 데이터 자동 취합/조인/전처리 모듈.

폴더에서 다음 패턴의 CSV를 모두 읽어 하나로 합친다:
  - *_channel.csv     (매체 raw: 노출/클릭/비용 + 성과)
  - *_appsflyer.csv   (MMP 어트리뷰션 성과: 클릭/회원가입/구매/구매매출)

조인 규칙:
  - 조인 키: 일 + 캠페인 + 그룹 + 소재  (양쪽 동일)
  - 채널명: 채널 파일의 '채널'(구글/메타/네이버)을 정본으로 사용
  - 앱스플라이어의 '미디어소스'는 MEDIA_SOURCE_MAP 으로 채널명에 매핑(검증용)
  - 지표: 노출/클릭/비용 = 채널(매체 raw), 회원가입/구매/구매매출 = 앱스플라이어(MMP 정본)
"""
from __future__ import annotations
import glob
import os
import pandas as pd

# 앱스플라이어 미디어소스 -> 채널 파일의 채널명
MEDIA_SOURCE_MAP = {
    "googleadwords_int": "구글",
    "Facebook Ads": "메타",
    "naver_search": "네이버",
}

JOIN_KEYS = ["일", "캠페인", "그룹", "소재"]


def _read_csv(path: str) -> pd.DataFrame:
    for enc in ("utf-8-sig", "utf-8", "cp949"):
        try:
            return pd.read_csv(path, encoding=enc)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(path)  # 마지막 시도 (에러 표면화)


def _load_group(data_dir: str, suffix: str) -> pd.DataFrame:
    # 하위 폴더(data/channel, data/appsflyer, data/YYYY-MM-DD 등)까지 재귀 탐색
    files = sorted(set(
        glob.glob(os.path.join(data_dir, f"*_{suffix}.csv"))
        + glob.glob(os.path.join(data_dir, "**", f"*_{suffix}.csv"), recursive=True)
    ))
    frames = []
    for f in files:
        df = _read_csv(f)
        df["__source_file"] = os.path.basename(f)
        frames.append(df)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def load_data(data_dir: str) -> dict:
    """폴더의 모든 채널/앱스 CSV를 읽어 조인한 결과와 메타를 돌려준다."""
    ch = _load_group(data_dir, "channel")
    af = _load_group(data_dir, "appsflyer")

    result = {"channel_raw": ch, "appsflyer_raw": af, "files": [], "warnings": []}
    if not ch.empty:
        result["files"] += sorted(ch["__source_file"].unique().tolist())
    if not af.empty:
        result["files"] += sorted(af["__source_file"].unique().tolist())

    if ch.empty:
        result["warnings"].append("채널 CSV(*_channel.csv)를 찾지 못했습니다.")
        result["merged"] = pd.DataFrame()
        return result

    # 날짜 타입
    ch["일"] = pd.to_datetime(ch["일"], errors="coerce")

    # 앱스플라이어 성과 컬럼만 뽑아 조인 (채널의 동명 컬럼과 충돌 방지 위해 접미사)
    merged = ch.copy()
    if not af.empty:
        af["일"] = pd.to_datetime(af["일"], errors="coerce")
        af["매핑채널"] = af["미디어소스"].map(MEDIA_SOURCE_MAP)
        unmapped = sorted(af.loc[af["매핑채널"].isna(), "미디어소스"].unique().tolist())
        if unmapped:
            result["warnings"].append(f"매핑 안 된 미디어소스: {unmapped} (MEDIA_SOURCE_MAP에 추가 필요)")

        af_perf = af[JOIN_KEYS + ["미디어소스", "클릭", "회원가입", "구매", "구매매출"]].rename(
            columns={
                "클릭": "클릭_앱스",
                "회원가입": "회원가입_앱스",
                "구매": "구매_앱스",
                "구매매출": "구매매출_앱스",
            }
        )
        merged = ch.merge(af_perf, on=JOIN_KEYS, how="left", indicator=True)
        n_missing = int((merged["_merge"] == "left_only").sum())
        if n_missing:
            result["warnings"].append(f"앱스플라이어에 매칭 안 된 채널 행: {n_missing}건 (해당 행은 성과_앱스가 비어 있음)")
        merged = merged.drop(columns=["_merge"])

    # ===== 파생 지표 =====
    # 매체 raw 기준: 노출/클릭/비용
    merged["CTR"] = merged["클릭"] / merged["노출"]
    merged["CPC"] = merged["비용"] / merged["클릭"]
    merged["CPM"] = merged["비용"] / merged["노출"] * 1000

    # 성과 정본: 앱스플라이어가 있으면 앱스, 없으면 채널 자체 성과로 폴백
    def pick(col_af, col_ch):
        if col_af in merged.columns:
            return merged[col_af].fillna(merged[col_ch])
        return merged[col_ch]

    merged["회원가입_성과"] = pick("회원가입_앱스", "회원가입")
    merged["구매_성과"] = pick("구매_앱스", "구매")
    merged["구매매출_성과"] = pick("구매매출_앱스", "구매매출")

    merged["CPA_가입"] = merged["비용"] / merged["회원가입_성과"]
    merged["CPA_구매"] = merged["비용"] / merged["구매_성과"]
    merged["ROAS"] = merged["구매매출_성과"] / merged["비용"]

    # 소재 유형: 소재명 접두사(VID/IMG/CRS/TXT ...) 추출
    merged["소재유형"] = (
        merged["소재"].astype(str).str.split("_").str[0].str.upper().str.strip()
    )
    merged.loc[merged["소재유형"].eq("") | merged["소재유형"].isna(), "소재유형"] = "기타"

    # 목표 ROAS 조인 (targets.csv: 채널, 캠페인목적, [캠페인], 목표ROAS)
    tgt_path = os.path.join(data_dir, "targets.csv")
    merged["목표ROAS"] = pd.NA
    if os.path.exists(tgt_path):
        tg = _read_csv(tgt_path)
        # 1) 채널+캠페인목적 기본 매칭
        if {"채널", "캠페인목적", "목표ROAS"}.issubset(tg.columns):
            base = tg[["채널", "캠페인목적", "목표ROAS"]].dropna(subset=["캠페인목적"])
            base = base[base["캠페인목적"].astype(str) != ""]
            merged = merged.merge(base, on=["채널", "캠페인목적"], how="left", suffixes=("", "_base"))
            merged["목표ROAS"] = merged["목표ROAS_base"] if "목표ROAS_base" in merged else merged["목표ROAS"]
            merged = merged.drop(columns=[c for c in ["목표ROAS_base"] if c in merged.columns])
        # 2) 캠페인 단위 오버라이드
        if "캠페인" in tg.columns and "목표ROAS" in tg.columns:
            ov = tg.dropna(subset=["캠페인"])
            ov = ov[ov["캠페인"].astype(str) != ""][["캠페인", "목표ROAS"]].rename(columns={"목표ROAS": "목표ROAS_ov"})
            if not ov.empty:
                merged = merged.merge(ov, on="캠페인", how="left")
                merged["목표ROAS"] = merged["목표ROAS_ov"].fillna(merged["목표ROAS"])
                merged = merged.drop(columns=["목표ROAS_ov"])
    else:
        result["warnings"].append("targets.csv 없음 — 목표 ROAS 미설정(플래그 계산 불가). data/targets.csv를 채워주세요.")
    merged["목표ROAS"] = pd.to_numeric(merged["목표ROAS"], errors="coerce")

    # 무한대/결측 정리
    for c in ["CTR", "CPC", "CPM", "CPA_가입", "CPA_구매", "ROAS"]:
        merged[c] = merged[c].replace([float("inf"), float("-inf")], pd.NA)

    result["merged"] = merged
    return result


if __name__ == "__main__":
    import sys
    d = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\MADUP\Downloads"
    r = load_data(d)
    print("files:", r["files"])
    print("warnings:", r["warnings"])
    m = r["merged"]
    print("merged shape:", m.shape)
    print("columns:", list(m.columns))
    if not m.empty:
        print(m[["일","채널","캠페인","소재","노출","클릭","비용","구매_성과","구매매출_성과","ROAS"]].head(6).to_string())
