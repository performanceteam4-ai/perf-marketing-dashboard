# 퍼포먼스 마케팅 대시보드 (채널 + 앱스플라이어)

채널(매체 raw)과 AppsFlyer(MMP 성과) 일별 CSV를 자동 취합·조인해 **예산 액션보드**(캠페인 단위 목표 ROAS 대비 증액/감액), 채널·소재 성과를 보여주는 Streamlit 대시보드.

## 실행 (로컬)
```bash
pip install -r requirements.txt
streamlit run app.py
```
데이터 폴더는 환경변수 `DASH_DATA_DIR`로 지정(기본 `./data`).

## 데이터 구조
```
data/
├─ channel/     YYYY-MM-DD_channel.csv     # 노출/클릭/비용 정본
├─ appsflyer/   YYYY-MM-DD_appsflyer.csv   # 회원가입/구매/구매매출 정본
└─ targets.csv                              # 채널×캠페인목적 목표 ROAS
```
조인 키: `일 + 캠페인 + 그룹 + 소재`. 매일 새 CSV를 넣고 대시보드에서 🔄 새로고침.

## 탭
- 🎯 **예산 액션보드** — 목표 ROAS 대비 증액/감액 플래그, 버블차트, 캠페인 테이블
- 📈 채널 요약 · 🎨 소재 성과 · 📋 원본·다운로드

## 배포 (Streamlit Community Cloud)
share.streamlit.io → New app → 이 레포 선택 → main file `app.py` → Deploy.
