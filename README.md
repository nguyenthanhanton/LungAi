# LungAI Desktop

LungAI là dự án **ứng dụng Windows Desktop** phục vụ nghiên cứu phân tích CT phổi liều thấp (LDCT): quản lý hồ sơ bệnh nhân, xem DICOM, phát hiện nốt phổi và dự đoán nguy cơ ung thư phổi trong 1–6 năm.

> **Trạng thái:** Khung phát triển ban đầu. Chưa tích hợp hoặc kiểm định mô hình AI thật. **Không sử dụng để chẩn đoán hoặc ra quyết định lâm sàng.**

## Công nghệ

- Desktop: Python + PySide6/Qt, quản lý môi trường qua Conda.
- AI: RED-CNN v1/v2, Sybil và MONAI lung-nodule detector (tích hợp sau khi xác minh checkpoint và giấy phép).
- Dữ liệu: PostgreSQL và kho DICOM riêng (thiết kế mục tiêu).
- Phân phối: bộ cài Windows cho ứng dụng; Docker cho AI worker và cơ sở dữ liệu.

## Chạy giao diện Desktop khởi đầu

Cài [Miniconda](https://docs.conda.io/projects/miniconda/en/latest/), mở **Anaconda Prompt** trong thư mục dự án:

```powershell
conda env create -f environments/desktop.yml
conda activate lungai-app
python -m desktop.main
```

Hiện đã có **quản lý hồ sơ bệnh nhân và lịch sử lần khám** bằng SQLite cục bộ, nhưng **chưa có đăng nhập, phân quyền, mã hóa dữ liệu, kiểm toán, DICOM Viewer hoặc AI thật**. Không nhập dữ liệu định danh thật vào bản thử nghiệm.

### Chạy cập nhật và thử hồ sơ mẫu

```powershell
git pull origin main
conda activate lungai-app
python -m unittest discover -s tests -v
python -m desktop.main
```

Chọn **Hồ sơ bệnh nhân** → **+ Thêm bệnh nhân**; chọn bệnh nhân → **+ Thêm lần khám**. Dữ liệu lưu trong `%LOCALAPPDATA%\\LungAI\\lungai.sqlite3`, giữ lại khi đóng và mở ứng dụng. Muốn thử lại sạch, sao lưu và đổi tên file SQLite trước khi chạy. Đây là lưu trữ **không mã hóa**, chỉ dùng dữ liệu giả/ẩn danh.

## Các giai đoạn phát triển

1. Xác minh checkpoint RED-CNN v1/v2, Sybil và MONAI; chạy từng mô hình trên CT đã ẩn danh.
2. Xây pipeline DICOM, đối chứng CT gốc và ảnh RED-CNN; bảo toàn hình học ảnh.
3. Thiết kế dữ liệu bệnh nhân, lần khám, CT, kết quả AI, báo cáo và nhật ký truy cập.
4. Giao diện bác sĩ/bệnh nhân, phân quyền, trình xem CT và duyệt báo cáo.
5. Kiểm thử độc lập, bảo mật, sao lưu; đóng gói EXE và Docker; phát hành trên GitHub/GHCR.

## Bảo mật và quản lý mã nguồn

- **Không commit** DICOM bệnh nhân, CSDL thật, `.env`, mật khẩu, token, logs hoặc checkpoint nhạy cảm.
- Mỗi lần chạy mô hình phải lưu phiên bản code/checkpoint, đầu vào, cấu hình tiền xử lý và trạng thái.
- Nguy cơ Sybil là **nguy cơ theo bệnh nhân**, không phải độ ác tính của từng nốt. Vị trí nốt do detector cung cấp và phải được bác sĩ kiểm tra.

## Thư mục

```text
LungAi/
  desktop/             # Qt Desktop (khung ban đầu)
  environments/        # Conda environment definitions
  docs/                # Đặc tả và kế hoạch
  .gitignore
  README.md
```

### Quản lý bác sĩ, bệnh nhân và lịch sử khám (bản nghiên cứu)

- Danh sách hồ sơ tự chọn bệnh nhân đầu tiên để hiển thị chi tiết khi mở.
- Ngày sinh hiển thị `DD/MM/YYYY` với lịch chọn ngày; bên trong DB lưu ISO `YYYY-MM-DD`.
- Điện thoại: bỏ trống hoặc số di động Việt Nam 10 chữ số bắt đầu `03/05/07/08/09`; chấp nhận `+84`, tự chuẩn hóa về `0`.
- Bỏ ô **Tiền sử hút thuốc (ghi chú cũ)** trên form. Dữ liệu cũ vẫn được giữ trong DB, không hiển thị hoặc tự xóa; thay thế bằng các trường cấu trúc.
- Mục **Danh mục bác sĩ** quản lý mã, họ tên, chuyên khoa, điện thoại và trạng thái. Khi thêm lần khám bắt buộc chọn bác sĩ đang hoạt động từ DB, không nhập tên tự do. Các lần khám cũ giữ tên bác sĩ đã nhập trước đây.
- Migrate SQLite tự động khi mở ứng dụng; dữ liệu cũ được giữ lại. Hãy sao lưu trước khi nâng cấp.

Để cập nhật máy Windows:

```bat
cd /d D:\LungAi
git pull origin main
conda activate lungai-app
python -m unittest discover -s tests -v
python -m desktop.main
```

**Quan trọng:** Chưa có tài khoản và phân quyền bác sĩ, nhật ký kiểm toán, mã hóa dữ liệu hay sao lưu tự động; chỉ sử dụng dữ liệu giả/đã ẩn danh.


## Giai đoạn mới: lưu và xem CT DICOM (prototype)

Mục **Lịch sử chụp CT** có mã nguồn để:

1. Chọn bệnh nhân trong danh sách hoặc bấm **Xem CT bệnh nhân** từ hồ sơ.
2. Bấm **Nhập series CT từ thư mục**, xác nhận file đã được ẩn danh.
3. Chọn một series khi có nhiều series trong thư mục.
4. Tùy chọn liên kết CT với một lần khám đã lưu.
5. Xem lại lịch sử CT; kéo thanh lát cắt và chỉnh window center / width.

Kho DICOM: %LOCALAPPDATA%\LungAI\dicom_store
Cơ sở dữ liệu: %LOCALAPPDATA%\LungAI\lungai.sqlite3

File ảnh được sao chép vào kho nội bộ, file DICOM gốc không bị sửa. Khi chuyển máy phải sao lưu cả file SQLite và thư mục dicom_store. Chưa có mã hóa, sao lưu tự động hoặc kiểm soát truy cập; **chỉ nhập CT DICOM đã ẩn danh phục vụ nghiên cứu**.

**Giới hạn hiện tại:** chỉ hỗ trợ classic single-frame CT (một file/một lát), chưa hỗ trợ Enhanced CT đa khung. DICOM nén có thể cần bộ giải mã bổ sung. Nhập thư mục lớn đang chạy đồng bộ, đôi khi giao diện có thể tạm không phản hồi. Chưa có 3D, ROI hay AI thật.

### Chạy cập nhật

    cd /d D:\LungAi
    git pull origin main
    conda activate lungai-app
    python -m unittest discover -s tests -v
    python -m desktop.main

Test CT tạo ảnh DICOM tổng hợp; không dùng dữ liệu bệnh nhân.

## AI workflows (development milestone)

Desktop UI now has an **AI Analysis** page connected to isolated Conda workers:
- RED-CNN v1/v2: requires real, architecture-compatible checkpoints. Saves floating-point HU arrays and derived DICOM; never overwrites CT originals.
- Sybil: uses the official Serie/Sybil.predict API on original CT or the derived RED v1/v2 branches. Shows only actual output if six probabilities are returned.
- Every model run is stored in SQLite as queued / running / completed / failed / unavailable with checkpoint reference and error.
- MONAI nodule detector has an **experimental official-bundle 3D inference worker**: converts DICOM to 3D MHA and stores predicted world boxes, but still requires validation of orientation/spacing and mapping boxes to original CT slices. Overlay is intentionally disabled.

See [AI installation guide](docs/AI_SETUP_VI.md). AI code and setup have **not been validated on Windows with real checkpoints** yet. No risk score is fabricated if the model fails.

**Important:** this app is currently for anonymized research data only. Do not use for diagnosis. Do not commit patient data or checkpoint files to this public repository.

## AI runtime diagnostics on Windows

AI worker startup no longer depends on finding `conda` on the Qt process PATH.
It locates `python.exe` inside the dedicated `lungai-redcnn`, `lungai-sybil`
or `lungai-detector` Conda environment and launches that interpreter directly.

Each run stores an append-only text log under
`%LOCALAPPDATA%\LungAI\logs\ai_run_<ID>.log`.
On the **Phân tích AI** page: select a run, click **Xem log được chọn**,
**Sao chép log**, or **Kiểm tra môi trường Conda**.
If the old app left a run `running` after the process failed to start,
select it and click **Đánh dấu tác vụ treo**, but only after confirming
the worker is not still running. Failures now update the database to `failed`.

Use `conda env list` to verify the environment exists. See
[AI Setup](docs/AI_SETUP_VI.md) for exact troubleshooting steps.

Log paths can reveal information about local users/files: redact before sharing.

## Tiến độ kiểm chứng 01/12/2026

- **Sybil — CT gốc**: thành công trên một series DICOM đã ẩn danh gồm 150 lát,
  `sybil_ensemble`, trong môi trường `lungai-sybil-clean`. Worker trả 6
  xác suất nguy cơ và thoát mã 0. Chưa đánh giá độ chính xác của mô hình.
- **RED-CNN v1**: repo chính thức SSinyu có `save/REDCNN_100000iter.ckpt`.
  Ứng dụng sẽ tự phát hiện file này khi đã clone vào `external/RED-CNN`.
  Dùng `python -m desktop.redcnn_checkpoint --checkpoint <path>` để kiểm
  tra tính tương thích state_dict trước khi chạy. Chưa có kết quả suy luận
  RED-CNN thật trên máy.
- **RED-CNN v2**: chưa có checkpoint thứ hai được xác minh. Không sao chép
  checkpoint v1 rồi gọi là v2.
- **MONAI 3D nodule**: vẫn thử nghiệm và chưa chạy thành công trên máy RTX
  3050 4 GB. Dùng `python -m desktop.detector_preflight` trong
  `lungai-detector` để kiểm tra bundle, dependencies và GPU; phép kiểm
  tra không thực hiện suy luận và không kiểm định tọa độ.

Xem hướng dẫn chi tiết trong `docs/AI_SETUP_VI.md`.
