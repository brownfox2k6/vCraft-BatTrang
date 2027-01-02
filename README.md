# vCraft Bát Tràng

Web triển lãm số, truy xuất nguồn gốc theo lô (QR), bản đồ làng nghề và điều phối yêu cầu báo giá (RFQ) nhiều xưởng cho **Làng gốm Bát Tràng** (môn INT3306, Phát triển ứng dụng web).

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

## 5. Chạy Production & Bản Test (`test.<domain>`)

Hai môi trường dùng chung Caddy reverse proxy qua mạng Docker `vcraft_edge`. CSDL PostgreSQL 19, container app và volume lưu trữ tách riêng cho từng bên:

- **Production (`{$DOMAIN}`)**: chạy từ `docker-compose.prod.yml`. Deploy qua `.github/workflows/deploy.yml` sau khi CI trên `main` pass.
- **Bản Test (`{$TEST_DOMAIN}`, mặc định `test.<domain>`)**: chạy từ `docker-compose.test.yml` (project `-p vcraft-test`), deploy theo `main` qua `.github/workflows/deploy-test.yml`. Mỗi lần deploy đều chạy `alembic upgrade head`, `bootstrap_admin.py` và `python -m app.seed` (idempotent).

Cần làm **1 lần** trước khi dùng bản test:

1. Trỏ bản ghi DNS (`A` hoặc `CNAME`) của `test.<domain>` về IP VPS để Caddy tự cấp TLS.
2. *(Tùy chọn)* Thêm biến ghi đè `TEST_*` trong `.env` trên VPS (xem `.env.example`) hoặc tạo file `.env` riêng tại `${VPS_TEST_APP_DIR:-${VPS_APP_DIR}-test}/.env`.

Để deploy thử một nhánh/PR bất kỳ lên `test.<domain>` trước khi merge, mở tab **Actions → Deploy Test to VPS → Run workflow** và nhập tên nhánh, tag hoặc commit SHA vào ô `ref`.

## 6. Nạp dữ liệu mẫu Bát Tràng (`python -m app.seed`)

Lệnh seed chạy **idempotent**, nên gọi lại nhiều lần cũng không sinh bản ghi trùng. Script xử lý ảnh từ `scripts/seed_assets/` qua Pillow WebP pipeline (`MediaService`), rồi nạp dữ liệu song ngữ VI/EN tại **Xã Bát Tràng, Thành phố Hà Nội**:

- **7 xưởng xác minh** (4 xưởng có VietQR, 3 xưởng chỉ COD) và **4 hồ sơ chờ duyệt**.
- **24 tác phẩm song ngữ**, tồn kho từ `10` đến `40`. Riêng 2 mẫu còn ít hàng (`binh-sen-men-lam-co-dien`: `2`, `am-chen-men-ran-vien-dong`: `3`) và 1 mẫu chỉ nhận báo giá sỉ (`binh-gom-khong-gian-sen-lam`, `sale_enabled=False`).
- **9 lô sản xuất**, gồm `BT-026` có 4 mốc ảnh truy xuất và 3 lô gắn với RFQ.
- **5 đơn RFQ** đủ trạng thái: `RFQ-026` (`bidding`, 3 chào giá tối ưu `238.000.000 đ` kèm logo PNG mẫu), `RFQ-027` (`in_production`), `RFQ-028` (`draft`), `RFQ-025` (`delivered`) và `RFQ-029` (`bidding`, có cả chào giá đúng hạn lẫn vượt hạn tính theo ngày hiện tại).
- **3 đơn bán lẻ mẫu**: `DH-2026-VQ01` (`bank_transfer`, `pending` / `unpaid`), `DH-2026-QR02` (`bank_transfer`, `delivered` / `paid`, gắn lô `BT-026`) và `DH-2026-CD03` (`cod`, `pending` / `unpaid`).
- **3 lịch tham quan & trải nghiệm**: `TV-2026-AG01` (`pending`), `TV-2026-AG02` (`confirmed`, có vé QR check-in) và `TV-2026-GM03` (`completed`).
- **6 tin làng nghề**: 4 tin công khai, 2 tin nội bộ (có thông báo bảo trì điện được ghim).

```bash
# Local (.venv)
.venv/bin/python -m app.seed

# Docker dev
docker compose exec -T server python -m app.seed

# VPS bản test (chạy tay khi cần, deploy-test.yml đã chạy sẵn mỗi lần deploy)
docker compose -p vcraft-test -f docker-compose.test.yml exec -T server-test python -m app.seed
```

### Tài khoản mẫu (chỉ dùng cho môi trường dev / bản test)

| Vai trò | Email | Mật khẩu | Ghi chú |
| --- | --- | --- | --- |
| Ban Quản lý (`Admin`) | `admin@vcraft.vn` | `AdminPass2026!` | Duyệt hồ sơ, điều phối RFQ, đơn bán lẻ, audit log |
| Khách mua (`Buyer`) | `buyer@vcraft.vn` | `BuyerPass2026!` | Nguyễn Mai Anh: chủ `RFQ-026`/`028`/`029`, `DH-2026-VQ01`/`QR02`/`CD03`, `TV-2026-AG01`/`AG02` |
| Khách mua (`Buyer`) | `corp.buyer@vcraft.vn` | `BuyerPass2026!` | Trần Quốc Bảo: chủ `RFQ-027`/`025`, `TV-2026-GM03` |
| Nghệ nhân (`Artisan`) | `angom@vcraft.vn` | `ArtisanPass2026!` | Chủ **Xưởng An Gốm** (`BT-026`, VietQR) |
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

Các số tài khoản trên chỉ dùng cho dev/test, không phát sinh giao dịch thật. Muốn đổi sang tài khoản thật thì cập nhật tại `/nghe-nhan/ho-so`. Ba xưởng còn lại (`Xưởng Men Rạn Cổ`, `Lò Gốm Hoàng Giang`, `Gốm Sứ Minh Khải`) chưa gắn tài khoản nên chỉ nhận COD.
