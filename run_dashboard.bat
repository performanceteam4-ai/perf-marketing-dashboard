@echo off
REM 마케팅 성과 대시보드 실행
REM 데이터 폴더를 바꾸려면 아래 줄의 경로를 수정하세요. (기본: 이 폴더의 data\)
set DASH_DATA_DIR=%~dp0data
cd /d "%~dp0"
python -m streamlit run app.py
