@echo off
chcp 65001 >nul
title ConfScan - He thong quet hoi nghi khoa hoc
cd /d "%~dp0"

echo ============================================================
echo   ConfScan - Quet ^& xep hang hoi nghi khoa hoc
echo ============================================================
echo.

REM --- Kiem tra Python ---
where py >nul 2>&1
if errorlevel 1 (
    echo [!] May chua cai Python.
    echo     Tai tai: https://www.python.org/downloads/
    echo     Khi cai nho tick "Add Python to PATH".
    echo.
    pause
    exit /b 1
)

REM --- Lan dau chay: tu cai thu vien ---
py -c "import streamlit, plotly, pandas, requests, bs4, yaml, openpyxl" >nul 2>&1
if errorlevel 1 (
    echo [*] Lan dau chay - dang cai thu vien, doi 1-2 phut...
    py -m pip install -r requirements.txt --quiet
    if errorlevel 1 (
        echo [!] Cai thu vien that bai. Kiem tra ket noi mang roi chay lai.
        pause
        exit /b 1
    )
    echo [+] Cai xong!
)

REM --- Bo qua prompt email lan dau cua Streamlit (neu chua co) ---
REM     Streamlit lan dau hoi email va DUNG CHO o console -> tao file
REM     credentials rong de bo qua, dam bao "tai ve + chay bat" la xong.
if not exist "%USERPROFILE%\.streamlit" mkdir "%USERPROFILE%\.streamlit"
if not exist "%USERPROFILE%\.streamlit\credentials.toml" (
    >"%USERPROFILE%\.streamlit\credentials.toml" echo [general]
    >>"%USERPROFILE%\.streamlit\credentials.toml" echo email = ""
)

echo [*] Dang khoi dong... Trinh duyet se TU MO sau vai giay.
echo [*] Neu trinh duyet khong mo: vao  http://localhost:8501
echo.
echo [!] DUNG dong cua so den nay khi dang dung.
echo     Dong cua so = tat he thong.
echo.

py -m streamlit run app.py --server.port 8501

echo.
echo He thong da dung.
pause
