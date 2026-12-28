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
- **Bản Test (`{$TEST_DOMAIN}`, mặc định `test.<domain>`)**: chạy từ `docker-compose.test.yml` (project `-p vcraft-test`), tự động deploy theo `main` sau khi CI pass qua `.github/workflows/deploy-test.yml`.

Cần làm **1 lần** trước khi dùng bản test:

1. Trỏ bản ghi DNS (`A` hoặc `CNAME`) của `test.<domain>` về IP VPS để Caddy tự cấp TLS.
2. *(Tùy chọn)* Thêm biến ghi đè `TEST_*` trong `.env` trên VPS (xem `.env.example`) hoặc tạo file `.env` riêng tại `${VPS_TEST_APP_DIR:-${VPS_APP_DIR}-test}/.env`.

Để deploy thử một nhánh/PR bất kỳ lên `test.<domain>` trước khi merge, mở tab **Actions → Deploy Test to VPS → Run workflow** và nhập tên nhánh, tag hoặc commit SHA vào ô `ref`.

## 6. Nạp dữ liệu mẫu Bát Tràng (`python -m app.seed`)

Lệnh seed chạy **idempotent** (chạy lặp lại nhiều lần không sinh trùng bản ghi), xử lý ảnh mẫu từ `scripts/seed_assets/` qua Pillow WebP pipeline (`MediaService`), nạp 7 xưởng xác minh (`Xưởng An Gốm`, `Gốm Mộc`, `Nhà Gốm Lam`, ...), 4 hồ sơ chờ duyệt, 24 tác phẩm song ngữ, 9 lô sản xuất (gồm `BT-026` 4 mốc ảnh), 4 đơn RFQ (gồm `RFQ-026` tổng `238.000.000 đ` kèm logo PNG mẫu) và 6 tin làng nghề.

```bash
# Local (.venv)
.venv/bin/python -m app.seed

# Docker dev
docker compose exec -T server python -m app.seed

# VPS bản test
docker compose -p vcraft-test -f docker-compose.test.yml exec -T server-test python -m app.seed
```

### Tài khoản mẫu (chỉ dùng cho môi trường dev / bản test)

| Vai trò | Email | Mật khẩu | Ghi chú |
| --- | --- | --- | --- |
| Ban Quản lý (`Admin`) | `admin@vcraft.vn` | `AdminPass2026!` | Duyệt hồ sơ, điều phối RFQ, đăng tin |
| Khách mua (`Buyer`) | `buyer@vcraft.vn` | `BuyerPass2026!` | Nguyễn Mai Anh — chủ đơn `RFQ-026`, `RFQ-028` |
| Khách mua (`Buyer`) | `corp.buyer@vcraft.vn` | `BuyerPass2026!` | Trần Quốc Bảo — chủ đơn `RFQ-027`, `RFQ-025` |
| Nghệ nhân (`Artisan`) | `angom@vcraft.vn` | `ArtisanPass2026!` | Chủ **Xưởng An Gốm** (`BT-026`) |
| Nghệ nhân (`Artisan`) | `gommoc@vcraft.vn` | `ArtisanPass2026!` | Chủ **Gốm Mộc** |
| Nghệ nhân (`Artisan`) | `nhagomlam@vcraft.vn` | `ArtisanPass2026!` | Chủ **Nhà Gốm Lam** |
| Nghệ nhân (`Artisan`) | `menran@vcraft.vn` | `ArtisanPass2026!` | Chủ **Xưởng Men Rạn Cổ** |
| Nghệ nhân (`Artisan`) | `thanhngoc@vcraft.vn` | `ArtisanPass2026!` | Chủ **Gốm Thanh Ngọc** |
| Nghệ nhân (`Artisan`) | `hoanggiang@vcraft.vn` | `ArtisanPass2026!` | Chủ **Lò Gốm Hoàng Giang** |
| Nghệ nhân (`Artisan`) | `minhkhai@vcraft.vn` | `ArtisanPass2026!` | Chủ **Gốm Sứ Minh Khải** |
