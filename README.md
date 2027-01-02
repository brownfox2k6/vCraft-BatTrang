# vCraft Bát Tràng

Nền tảng triển lãm số, truy xuất nguồn gốc theo lô (QR), bản đồ số làng nghề và điều phối yêu cầu báo giá (RFQ) nhiều xưởng cho **Làng gốm Bát Tràng** (INT3306 – Phát triển ứng dụng web).

## 1. Khởi chạy nhanh bằng Docker Compose

Yêu cầu: Docker & Docker Compose.

```bash
docker compose up --build
```

- Web server (FastAPI): `http://localhost:8000`
- Kiểm tra kết nối API & PostgreSQL 19: `GET http://localhost:8000/api/health`
- PostgreSQL 19 tự động khởi tạo sẵn 2 CSDL: `vcraft` (ứng dụng) và `vcraft_test` (kiểm thử).

## 2. Thiết lập môi trường phát triển local (chạy 1 lần sau khi clone)

```bash
cp .env.example .env
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e ".[dev]"
.venv/bin/pre-commit install
```

Sau bước này, mỗi lần `git commit` hệ thống sẽ tự động chạy `ruff check --fix`, `ruff format`, kiểm tra YAML/TOML và `mypy --strict`.

## 3. Biên dịch CSS (Tailwind CSS v4 Standalone CLI)

Không cần Node.js hay `node_modules`. Khi sửa template hoặc `app/static/css/input.css`, chạy:

```bash
# build tối ưu (minify) ra app/static/css/app.css
.venv/bin/python scripts/build_css.py
# tự build lại khi đang phát triển
.venv/bin/python scripts/build_css.py --watch
```

## 4. Migration & Kiểm thử

Chạy trong container `server`:

```bash
docker compose exec server alembic upgrade head
docker compose exec server pytest
```

Hoặc chạy bằng `.venv` ở máy local:

```bash
.venv/bin/alembic upgrade head
.venv/bin/ruff check app tests alembic scripts
.venv/bin/ruff format --check app tests alembic scripts
.venv/bin/mypy
.venv/bin/pytest
```

## 5. Triển khai Production & Bản Test (`test.<domain>`)

Hai môi trường dùng chung Caddy reverse proxy (qua mạng Docker ngoài `vcraft_edge`) nhưng tách riêng hoàn toàn CSDL PostgreSQL 19, container app và volume lưu trữ ảnh/tệp:

- **Production (`{$DOMAIN}`)**: chạy từ `docker-compose.prod.yml`, tự động deploy qua `.github/workflows/deploy.yml` sau khi CI trên `main` pass.
- **Bản Test (`{$TEST_DOMAIN}`, mặc định `test.<domain>`)**: chạy từ `docker-compose.test.yml` (project `-p vcraft-test`), tự động deploy theo `main` sau khi CI pass qua `.github/workflows/deploy-test.yml` (bao gồm chạy tự động `alembic upgrade head`, `bootstrap_admin.py` và `python -m app.seed` idempotent mỗi lần deploy).

Cần làm **1 lần** trước khi dùng bản test:

1. Trỏ bản ghi DNS (`A` hoặc `CNAME`) của `test.<domain>` về IP VPS để Caddy tự cấp TLS.
2. *(Tùy chọn)* Thêm biến ghi đè `TEST_*` trong `.env` trên VPS (xem `.env.example`) hoặc tạo file `.env` riêng tại `${VPS_TEST_APP_DIR:-${VPS_APP_DIR}-test}/.env`.

Để deploy thử một nhánh/PR bất kỳ lên `test.<domain>` trước khi merge, mở tab **Actions → Deploy Test to VPS → Run workflow** và nhập tên nhánh, tag hoặc commit SHA vào ô `ref`.

## 6. Nạp dữ liệu mẫu Bát Tràng (`python -m app.seed`)

Lệnh seed chạy **idempotent** (chạy lặp lại nhiều lần không sinh trùng bản ghi), xử lý ảnh mẫu từ `scripts/seed_assets/` qua Pillow WebP pipeline (`MediaService`), nạp đầy đủ dữ liệu song ngữ VI/EN tại **Xã Bát Tràng, Thành phố Hà Nội**:

- **7 xưởng xác minh** (4 xưởng đã cấu hình VietQR, 3 xưởng chỉ hỗ trợ COD để demo song song 2 trường hợp) và **4 hồ sơ chờ duyệt**.
- **24 tác phẩm song ngữ** với tồn kho thực tế (`10–40`), gồm mẫu **sắp hết hàng** (`binh-sen-men-lam-co-dien`, tồn `2`; `am-chen-men-ran-vien-dong`, tồn `3`) và mẫu **chỉ đặt sỉ qua RFQ** (`binh-gom-khong-gian-sen-lam`, `sale_enabled=False`).
- **9 lô sản xuất** (gồm `BT-026` có 4 mốc ảnh truy xuất và 3 lô liên kết RFQ).
- **5 đơn RFQ** bao phủ đủ trạng thái: `RFQ-026` (`bidding`, 3 chào giá tối ưu `238.000.000 đ` kèm logo PNG mẫu), `RFQ-027` (`in_production`), `RFQ-028` (`draft`), `RFQ-025` (`delivered`) và `RFQ-029` (`bidding`, có chào giá vượt hạn `X` ngày — mặc định 8 ngày tại thời điểm seed — để demo huy hiệu **"Vượt hạn X ngày"**).
- **3 đơn bán lẻ mẫu**:
  - `DH-2026-VQ01` — `bank_transfer` (`pending` / `unpaid`, hiện ngay thẻ chuyển khoản & mã VietQR).
  - `DH-2026-QR02` — `bank_transfer` (`delivered` / `paid`, gắn lô QR `BT-026` để bấm thẳng sang `/lo-gom/BT-026`).
  - `DH-2026-CD03` — `cod` (`pending` / `unpaid`, để nghệ nhân xác nhận live trên `/nghe-nhan/don-hang`).
- **3 lịch tham quan & trải nghiệm vuốt gốm**: `TV-2026-AG01` (`pending` tại Xưởng An Gốm), `TV-2026-AG02` (`confirmed` — mở sẵn vé QR check-in), `TV-2026-GM03` (`completed` tại Gốm Mộc).
- **6 tin làng nghề** (4 công khai, 2 nội bộ gồm thông báo bảo trì điện được ghim).

```bash
# Local (.venv)
.venv/bin/python -m app.seed

# Docker dev
docker compose exec -T server python -m app.seed

# VPS bản test (tùy chọn chạy tay — deploy-test.yml đã tự chạy mỗi lần deploy)
docker compose -p vcraft-test -f docker-compose.test.yml exec -T server-test python -m app.seed
```

### Tài khoản mẫu (chỉ dùng cho môi trường dev / bản test)

| Vai trò | Email | Mật khẩu | Ghi chú |
| --- | --- | --- | --- |
| Ban Quản lý (`Admin`) | `admin@vcraft.vn` | `AdminPass2026!` | Duyệt hồ sơ, điều phối RFQ, đơn bán lẻ, audit log |
| Khách mua (`Buyer`) | `buyer@vcraft.vn` | `BuyerPass2026!` | Nguyễn Mai Anh — chủ `RFQ-026`/`028`/`029`, `DH-2026-VQ01`/`QR02`/`CD03`, `TV-2026-AG01`/`AG02` |
| Khách mua (`Buyer`) | `corp.buyer@vcraft.vn` | `BuyerPass2026!` | Trần Quốc Bảo — chủ `RFQ-027`/`025`, `TV-2026-GM03` |
| Nghệ nhân (`Artisan`) | `angom@vcraft.vn` | `ArtisanPass2026!` | Chủ **Xưởng An Gốm** (`BT-026`, VietQR, đơn lẻ & lịch chờ duyệt) |
| Nghệ nhân (`Artisan`) | `gommoc@vcraft.vn` | `ArtisanPass2026!` | Chủ **Gốm Mộc** (VietQR, `TV-2026-GM03`) |
| Nghệ nhân (`Artisan`) | `nhagomlam@vcraft.vn` | `ArtisanPass2026!` | Chủ **Nhà Gốm Lam** (VietQR) |
| Nghệ nhân (`Artisan`) | `thanhngoc@vcraft.vn` | `ArtisanPass2026!` | Chủ **Gốm Thanh Ngọc** (VietQR) |
| Nghệ nhân (`Artisan`) | `menran@vcraft.vn` | `ArtisanPass2026!` | Chủ **Xưởng Men Rạn Cổ** (chỉ COD) |
| Nghệ nhân (`Artisan`) | `hoanggiang@vcraft.vn` | `ArtisanPass2026!` | Chủ **Lò Gốm Hoàng Giang** (chỉ COD) |
| Nghệ nhân (`Artisan`) | `minhkhai@vcraft.vn` | `ArtisanPass2026!` | Chủ **Gốm Sứ Minh Khải** (chỉ COD) |

### Tài khoản ngân hàng VietQR mẫu

| Xưởng | Ngân hàng (BIN) | Số tài khoản mẫu | Chủ tài khoản |
| --- | --- | --- | --- |
| **Xưởng An Gốm** | Vietcombank (`970436`) | `0011002026001` | `NGUYEN VAN AN` |
| **Gốm Mộc** | MBBank (`970422`) | `0912345002` | `TRAN MINH MOC` |
| **Nhà Gốm Lam** | BIDV (`970418`) | `12010002026003` | `PHAM THU HA` |
| **Gốm Thanh Ngọc** | Techcombank (`970407`) | `19032026005005` | `VU BICH NGOC` |

> **Mẹo khi demo quét bằng app ngân hàng thật**: Các STK trên là dữ liệu minh họa (không phát sinh giao dịch thật). Trước buổi bảo vệ, đăng nhập nghệ nhân `angom@vcraft.vn` → mở `/nghe-nhan/ho-so` → nhập BIN/STK/tên thật của thành viên nhóm rồi lưu. Hệ thống sẽ tự sinh mã VietQR chuẩn EMVCo/NAPAS247 mới mà không cần sửa code. Ba xưởng chưa cấu hình (`Xưởng Men Rạn Cổ`, `Lò Gốm Hoàng Giang`, `Gốm Sứ Minh Khải`) dùng để minh họa trường hợp chỉ thanh toán COD.

## 7. Kịch bản trình diễn vấn đáp 12 phút

Chuẩn bị trước giờ thi: đã chạy `alembic upgrade head` và `python -m app.seed`, mở sẵn 2 cửa sổ trình duyệt (1 khách/buyer, 1 nghệ nhân/BQL).

| Màn | Thời lượng | Vai trò & Trang | Điểm nhấn trình bày |
| --- | --- | --- | --- |
| **Màn 1 — Khách tham quan & Bản sắc** | 3 phút | Khách (`/` → `/kham-pha` → `/ban-do`) | Giới thiệu Hero triển lãm, khu **Ngũ Men Cổ Bát Tràng** & **5 bước Đất hóa Tinh hoa**. Gõ tìm kiếm không dấu (`"an gom"`, `"binh hoa"`). Bật chuyển đổi `VI \| EN` & `Light \| Dark` mượt bằng View Transition. Mở `/ban-do` chỉ ranh giới thật **Xã Bát Tràng, Thành phố Hà Nội** và đổi góc nhìn bản đồ. |
| **Màn 2 — Đặt lịch trải nghiệm & Mua lẻ VietQR** | 3 phút | Khách & Buyer (`buyer@vcraft.vn`) | Mở `/dat-lich/TV-2026-AG02` khoe **Thẻ vé QR check-in** sắc nét. Vào `/san-pham/binh-sen-men-lam-co-dien` chỉ cảnh báo tồn kho thấp (`2`) và sản phẩm chỉ đặt sỉ (`/san-pham/binh-gom-khong-gian-sen-lam`). Thêm sản phẩm vào **Giỏ hàng trượt** (nhấn mạnh nút chuyển giỏ sang RFQ). Mở `/don-hang/DH-2026-VQ01` hiện mã **VietQR** thật trên nền `.qr-plate`, và mở `/don-hang/DH-2026-QR02` bấm thẳng sang lô `BT-026`. |
| **Màn 3 — Nghệ nhân & Truy xuất QR Camera / PWA Offline** | 3 phút | Nghệ nhân (`angom@vcraft.vn`) & Khách | Mở `/nghe-nhan` giới thiệu **KPI thật**, **biểu đồ SVG** thuần semantic token và **badge đếm chờ xử lý trên sidebar** (`/nghe-nhan/bao-gia`, `/nghe-nhan/don-hang`, `/nghe-nhan/lich-tham-quan`). Bấm xác nhận live đơn COD `DH-2026-CD03` hoặc lịch `TV-2026-AG01`. Mở `/truy-xuat` quét QR bằng camera (hoặc nhập `BT-026`), mở `/lo-gom/BT-026` và demo lưu/xem **Offline PWA**. |
| **Màn 4 — Luồng RFQ đa xưởng & Điều phối BQL** | 3 phút | Buyer (`buyer@vcraft.vn`) & Admin (`admin@vcraft.vn`) | Mở `/yeu-cau-bao-gia/RFQ-026` chuyển chế độ tối ưu **Tiết kiệm nhất** (`238.000.000 đ`) ↔ **Nhanh nhất**. Mở `/yeu-cau-bao-gia/RFQ-029` chỉ huy hiệu **"Vượt hạn X ngày"** của chào giá trễ tiến độ (số ngày tăng dần theo ngày thực tế sau khi seed). Đăng nhập BQL vào `/quan-tri/dieu-phoi` (mời thêm xưởng vào RFQ đang mở) và kết thúc tại `/quan-tri/nhat-ky` (Audit Log minh bạch). |

## 8. Bảng Q&A nhanh cho Hội đồng vấn đáp

| Câu hỏi thường gặp | Câu trả lời kỹ thuật ngắn gọn |
| --- | --- |
| **Làm sao chống bán quá tồn kho (oversell) khi nhiều người đặt cùng lúc?** | Trong transaction đặt đơn lẻ (`retail_order_service.py`), server khóa hàng sản phẩm theo thứ tự UUID bằng `SELECT ... FOR UPDATE`, kiểm tra `sale_enabled` và `stock_quantity` tại DB trước khi trừ kho. Hai request đồng thời sẽ được tuần tự hóa và chỉ đơn đủ tồn mới thành công. |
| **Bấm nút "Đặt hàng" hai lần có tạo trùng đơn không?** | Không. API checkout yêu cầu `Idempotency-Key` và đặt ràng buộc `UNIQUE(buyer_user_id, idempotency_key, workshop_id)` ở PostgreSQL. Request lặp lại sẽ trả lại đúng đơn đã tạo thay vì trừ kho lần hai. |
| **Mã VietQR được sinh thế nào, có lộ STK xưởng ra ngoài không?** | `app/services/vietqr_service.py` tự sinh payload EMVCo/NAPAS247 (CRC16-CCITT FALSE) và render PNG nội bộ bằng `qrcode` + Pillow — không gọi API bên thứ ba. API/trang công khai và giỏ hàng chỉ trả cờ boolean `supports_vietqr`; `bank_bin` / `bank_account_number` / `bank_account_holder` chỉ hiển thị riêng cho chủ đơn, chủ xưởng và BQL, và không ghi STK thô vào audit log. |
| **Tìm kiếm tiếng Việt không dấu hoạt động ra sao?** | Migration `0015_add_fold_vietnamese_function` tạo hàm SQL `fold_vietnamese()` immutable trong PostgreSQL 19 (chuẩn hóa `đ/Đ` và 191 ký tự có dấu), dùng chung ở `app/repositories/text_search.py` để khớp `"an gom"` → `Xưởng An Gốm`, `"binh hoa"` → `Bình hoa` nhất quán ở mọi trang tìm kiếm. |
| **Hệ thống bảo mật tài khoản, phiên đăng nhập và API thế nào?** | Mật khẩu băm **Argon2id**; session lưu server-side (`HttpOnly` cookie, hỗ trợ thu hồi); bảo vệ **CSRF** double-submit cookie + header `X-CSRF-Token` trên mọi thao tác ghi; **RBAC** kiểm tra ở cả route SSR và API; **rate limiting** cho đăng nhập/đăng ký/đổi mật khẩu/gửi form; ghi **Audit Log** cho các thao tác nhạy cảm của nghệ nhân và BQL. |
| **Tài khoản xưởng mới được BQL cấp mật khẩu tạm thì xử lý ra sao?** | Cột `must_change_password` (migration `0019`) ép người dùng chuyển hướng sang `/tai-khoan/mat-khau` ngay lần đăng nhập đầu tiên; chỉ sau khi đổi mật khẩu mới thành công mới vào được workspace `/nghe-nhan` hoặc `/quan-tri`. |

## 9. Ghi chú tiếp nối trước ngày bảo vệ

- Sau khi merge **Issue #102**, bước tiếp theo là **Issue #34** (bộ kiểm thử **Playwright E2E** cho 3 vai trò & song ngữ `VI | EN`) bao phủ thêm các luồng mới (giỏ hàng/VietQR, đặt lịch tham quan QR, `/truy-xuat`, cảnh báo vượt hạn RFQ, đổi mật khẩu tạm) trước khi bảo vệ.
