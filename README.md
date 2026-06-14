# 🎓 ConfScan — Tool quét & xếp hạng hội nghị khoa học

Hỗ trợ chuyên gia / nhà nghiên cứu / nghiên cứu sinh rút ngắn thời gian tìm
conference: quét đa nguồn, chuẩn hóa thông tin (deadline, địa điểm, tier, phí…),
xếp hạng theo **tier CORE/CCF** và sắp xếp khu vực **Châu Âu → Châu Á**.

## Tính năng

- **Quét đa nguồn** (kiến trúc plugin, dễ thêm nguồn mới):
  - `ccfddl` — [ccfddl/ccf-deadlines](https://github.com/ccfddl/ccf-deadlines): hội nghị CS top, kèm sẵn rank CCF + CORE, deadline chính xác.
  - `wikicfp` — [WikiCFP](http://www.wikicfp.com): Call for Papers đa ngành, quét theo chủ đề.
  - `conferenceindex` — [conferenceindex.org](https://conferenceindex.org): đa ngành; nguồn này nhiều chuỗi hội nghị "tổ chức hàng loạt" nên bộ phát hiện predatory đặc biệt quan trọng.
- **Đa ngôn ngữ**: 🇻🇳 Tiếng Việt / 🇬🇧 English / 🇨🇳 中文 — chuyển ngay trên dashboard (cả Streamlit lẫn file HTML).
- **Sắp xếp "Đề xuất hiệu quả"** (`--sort recommend`): chấm điểm tier cao + deadline trong vùng khả thi (3 tuần–4 tháng) + không predatory + ưu tiên Âu/Á.
- **Dashboard all-in-one (v3)** — mọi thao tác trong localhost, 5 tab:
  - **⭐ Theo dõi + 🧺 Giỏ Conference**: conf theo dõi giữ vĩnh viễn đến khi bạn xóa; conf KHÔNG theo dõi bị các lần quét sau đào thải (prune) theo cài đặt. Chọn nhiều dòng → theo dõi hàng loạt.
  - **Chi tiết đầy đủ khi chọn dòng**: phí, link đăng ký (nút 💰 lấy on-demand từ website conf), điểm đề xuất, cảnh báo predatory…
  - **🔍 Quét ngay trong dashboard** (chọn nguồn/chủ đề/số trang, log realtime) + **➕ thêm thủ công từ URL** cho workshop nhỏ/Google Sites không nằm trong nguồn index nào (tự trích title/deadline/phí best-effort, entry thêm tay được theo dõi sẵn).
  - **⚙️ Cài đặt**: theme ☀️ Sáng / 🌙 Tối / 💻 System (refresh để áp dụng), số ngày prune, export CSV/Excel/HTML.
- **Xếp tier**: A* → A → B → C → unranked (CORE/CCF); tùy chọn tra cứu thêm CORE Rankings Portal.
- **Sắp xếp khu vực**: Châu Âu → Châu Á → khu vực khác (theo yêu cầu), trong mỗi khu vực xếp theo tier rồi deadline gần nhất.
- **Cảnh báo predatory**: heuristic đối chiếu danh sách tổ chức "săn mồi" đã biết (WASET, OMICS, ConferenceSeries…) — quan trọng cho nghiên cứu sinh.
- **Phí đăng ký**: trích xuất best-effort từ website hội nghị (cờ `--fees`).
- **CLI + Web dashboard** (Streamlit) + **export Excel/CSV**.

## Chạy nhanh (không cần biết Python)

**Click đúp vào [Start-ConfScan.bat](Start-ConfScan.bat)** — lần đầu tự cài thư viện (1–2 phút), sau đó tự mở trình duyệt vào dashboard. Đừng đóng cửa sổ đen khi đang dùng (đóng = tắt hệ thống). Chỉ cần máy có Python (python.org/downloads, nhớ tick "Add to PATH").

## Cài đặt thủ công (cho dev)

```powershell
py -m pip install -r requirements.txt
```

### Tùy chọn: đọc trang JS-render (Google Sites, Wix…)

Một số website hội nghị render hoàn toàn bằng JavaScript nên HTML thô gần như
rỗng — không trích được deadline/phí. Cài thêm Playwright (tùy chọn, tải
Chromium ~150–280MB) để ConfScan tự render các trang này khi cần:

```powershell
py -m pip install playwright
py -m playwright install chromium
```

Không cài cũng không sao: mọi thứ chạy như cũ, chỉ là các trang JS-render
phải điền tay (probe URL / deep-scrape sẽ tự dùng Playwright khi phát hiện
trang quá ít text VÀ Playwright đã cài).

## Sử dụng

### 1. Quét dữ liệu

```powershell
# Quét tất cả nguồn (mặc định: ccfddl + wikicfp chủ đề "computer science")
py -m confscan scan

# Quét wikicfp theo chủ đề riêng, 5 trang
py -m confscan scan --sources wikicfp --topic "machine learning" --pages 5

# Quét kèm tra cứu CORE portal + phí đăng ký (chậm hơn)
py -m confscan scan --core-portal --fees
```

### 2. Xem danh sách (CLI)

```powershell
# Conference tier A*/A ở Châu Âu và Châu Á, còn hạn nộp bài
py -m confscan list --region Europe Asia --tier A* A

# Deadline trong 60 ngày tới, lọc theo từ khóa
py -m confscan list --days-left 60 --topic security
```

### 3. Export Excel / CSV / HTML dashboard

```powershell
py -m confscan export --region Europe Asia --tier A* A -o conferences.xlsx
py -m confscan export -o conferences.csv
py -m confscan export --region Europe Asia -o dashboard.html   # dashboard tương tác độc lập
```

`dashboard.html` là **1 file duy nhất** mở bằng trình duyệt, không cần Python:
tìm kiếm, lọc tier/khu vực/deadline, sort theo đề xuất, timeline Plotly, modal
chi tiết, export CSV, chuyển ngôn ngữ VI/EN/中文 — gửi thẳng cho đồng nghiệp.

### 4. Web dashboard (Streamlit)

```powershell
py -m confscan web
```

Mở trình duyệt tại `http://localhost:8501`: 3 tab (Tổng quan với timeline
deadline + ma trận Tier × Khu vực / Danh sách với panel chi tiết khi click dòng /
Export), bộ chọn ngôn ngữ ở sidebar, sắp xếp theo khu vực hoặc điểm đề xuất.

### 5. Quét tự động hằng tuần

Đã đăng ký Windows Task Scheduler task **"ConfScan Weekly Scan"** — thứ Hai 08:00
hằng tuần chạy [scripts/weekly_scan.cmd](scripts/weekly_scan.cmd): quét ccfddl +
wikicfp + conferenceindex theo các chủ đề cấu hình trong file, rồi xuất
`dashboard.html` mới. Log tại `data/weekly_scan.log`.

```powershell
# Sửa chủ đề quét: mở scripts/weekly_scan.cmd, sửa dòng for %%t in (...)
# Chạy thử ngay:    Start-ScheduledTask -TaskName "ConfScan Weekly Scan"
# Gỡ lịch:          Unregister-ScheduledTask -TaskName "ConfScan Weekly Scan"
```

## Dữ liệu chuẩn hóa mỗi conference

| Trường | Mô tả |
|---|---|
| Acronym, tên, năm | NeurIPS, ICSE… |
| Chủ đề / nhánh CS | AI, SE, Security… |
| Deadline abstract / nộp bài | ISO date + đếm ngược số ngày |
| Ngày diễn ra, địa điểm | thành phố, quốc gia, **khu vực** |
| Tier | CORE (A*, A, B, C) + CCF (A, B, C) |
| Phí | best-effort từ website conf |
| Đối tượng, quy trình | researcher/PhD, ghi chú review |
| Cảnh báo predatory | `high` / `caution` + lý do |

## Mở rộng nguồn mới (plugin)

Tạo file `confscan/scrapers/<ten_nguon>.py`:

```python
from .base import BaseScraper, register
from ..models import Conference

@register
class MyScraper(BaseScraper):
    name = "my_source"
    def scrape(self, **kwargs):
        return [Conference(source=self.name, acronym="...", ...)]
```

rồi import nó trong `confscan/scrapers/__init__.py`. Xong — CLI tự nhận `--sources my_source`.

## Lưu ý

- ⚠️ Cảnh báo predatory chỉ là **heuristic hỗ trợ** — luôn tự kiểm tra lại tại [thinkchecksubmit.org](https://thinkchecksubmit.org).
- "Ngày mở đăng ký" thường không được công bố máy-đọc-được; tool dùng deadline nộp bài làm mốc chính.
- Dữ liệu cache trong `data/confscan.db` (SQLite) — quét lại bất kỳ lúc nào để cập nhật, thông tin cũ không bị mất (merge field không rỗng).
