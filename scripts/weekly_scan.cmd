@echo off
REM ConfScan - quet du lieu hang tuan + xuat dashboard HTML moi
REM Duoc goi boi Windows Task Scheduler (task "ConfScan Weekly Scan")

cd /d "%~dp0.."
if not exist data mkdir data
set LOG=data\weekly_scan.log

echo === ConfScan weekly scan: %date% %time% === >> %LOG%

REM 1. Nguon CS top (ccfddl) - nhanh, co rank
py -m confscan scan --sources ccfddl >> %LOG% 2>&1

REM 2. WikiCFP + ConferenceIndex theo cac chu de quan tam (sua tai day)
for %%t in ("computer science" "machine learning" "security" "education" "data mining") do (
    py -m confscan scan --sources wikicfp --topic %%t --pages 3 >> %LOG% 2>&1
    py -m confscan scan --sources conferenceindex --topic %%t --pages 2 >> %LOG% 2>&1
)

REM 2b. Kham pha hoi nghi do truong dai hoc to chuc (ke ca Google Sites)
REM     - kenh tim ra cac event free/scholarship kieu AIUSR ma user chua biet
py -m confscan scan --sources university --pages 2 >> %LOG% 2>&1

REM 2c. Re-enrich gio theo doi (tracked=1): deadline/phi/reg link cua cac conf
REM     user quan tam nhat duoc tu cap nhat hang tuan
py -m confscan refresh-tracked >> %LOG% 2>&1

REM 2d. Journal: Scimago upsert (re, du cap nhat ~1 lan/nam) + DOAJ enrich dan
REM     200 journal/tuan (journal da hoi DOAJ duoc danh dau, khong hoi lai
REM     -> ~12 tuan phu het 2350 journal). Quyet dinh PM Sprint 3 muc 2.
py -m confscan scan-journals --categories "Computer Science,Tourism" --doaj-limit 200 >> %LOG% 2>&1

REM 2e. OpenAlex enrich journal (APC/h-index/works/citations) - va lo hong APC
REM     cua DOAJ (OpenAlex co APC ca cho journal khong open-access). Nhanh
REM     (polite pool ~6 req/s) nen 400/tuan; journal da hoi mang sentinel
REM     works_count=-1 -> khong hoi lai, ~6 tuan phu het 2350.
py -m confscan enrich-journals-openalex --limit 400 >> %LOG% 2>&1

REM 2f. DBLP enrich conference CS (so bai/ky · so ky · nam dau). Chi ccfddl/
REM     wikicfp; conf da hoi mang sentinel dblp_editions=-1 -> khong hoi lai.
REM     200 acronym/tuan phu dan.
py -m confscan enrich-dblp --limit 200 >> %LOG% 2>&1

REM 3. Xuat dashboard HTML moi nhat (Chau Au + Chau A)
py -m confscan export --region Europe Asia -o dashboard.html >> %LOG% 2>&1

echo === Hoan thanh: %date% %time% === >> %LOG%
