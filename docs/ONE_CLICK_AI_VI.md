# LungAI — Phân tích toàn bộ bằng một nút (nghiên cứu)

## Chức năng

Trong **Phân tích AI**, chọn CT series đã ẩn danh rồi nhấn **PHÂN TÍCH TOÀN BỘ — 1 NÚT**.
Ứng dụng sẽ chạy tuần tự, không cần nhấn nút riêng:

1. RED-CNN v1 trên DICOM gốc, ghi các DICOM dẫn xuất.
2. Sybil trên DICOM gốc, dự đoán nguy cơ năm 1–6.
3. Sybil trên DICOM sau RED-CNN v1, dự đoán nguy cơ năm 1–6.
4. MONAI lung_nodule_ct_detection trên DICOM gốc, với **cấu hình bundle mặc định**
   (không giảm patch hoặc đổi sliding window/AMP).

Mô hình được gọi bằng Python riêng trong các môi trường
`lungai-redcnn`, `lungai-sybil-clean` và `lungai-detector-clean`.
Worker điều phối chạy trong `lungai-app`; biến môi trường
`LUNGAI_SYBIL_ENV`, `LUNGAI_DETECTOR_ENV`,
`LUNGAI_REDCNN_V1_CKPT`, `LUNGAI_MONAI_BUNDLE`
có thể ghi đè nguồn.

Sau khi hoàn tất, giao diện tự mở màn hình tổng hợp. Hoặc chọn
**Xem ảnh + kết quả tổng hợp** để xem lại lần chạy tổng hợp mới nhất cho CT.

### Màn hình tổng hợp

- Ba ảnh đồng bộ theo lát: **CT gốc**, **RED-CNN v1**, **MONAI — khoanh vùng dự kiến**.
- Hai bộ xác suất 1–6 năm của Sybil (CT gốc và sau RED-CNN).
- Danh sách vùng ứng viên MONAI có điểm tin cậy phát hiện; chọn mục để chuyển lát.
- Vòng đánh dấu và nhãn điểm tin cậy vẽ trên CT theo **giả thuyết tọa độ LPS**.
  Chỉ hiển thị tâm vùng trên lát gần nhất; chưa phải hộp 3D đã hiệu chuẩn.

**CẢNH BÁO:** Tọa độ MONAI chưa được kiểm định với nhãn chuyên gia;
phép hiển thị chỉ có giá trị kiểm tra trực quan nghiên cứu. Điểm tin cậy MONAI
**không phải** xác suất ung thư. Xác suất Sybil cũng không thay thế chẩn đoán.
Dữ liệu nguồn không bị ghi đè.

### Chạy và kiểm thử

```bat
cd /d D:\LungAi
git pull origin main
conda activate lungai-app
set LUNGAI_SYBIL_ENV=lungai-sybil-clean
set LUNGAI_DETECTOR_ENV=lungai-detector-clean
python -m unittest discover -s tests -v
python -m desktop.main
```

Các kết quả lưu tại `%LOCALAPPDATA%\LungAI\ai_outputs\run_<id>`.
Tiến độ trung gian được lưu trong `pipeline_progress.json`, các bước đã hoàn
thành không mất nếu một bước sau thất bại; chỉ kết quả hoàn tất được đánh dấu
completed trong bảng AI. Nhật ký lỗi trên máy tại
`%LOCALAPPDATA%\LungAI\logs\ai_run_<id>.log`.

### Giới hạn

- Chỉ tự động chạy RED-CNN **v1**; v2 chưa có checkpoint được chứng minh.
- Cần đủ ba môi trường Conda đã cài và checkpoint thật.
- Không có phép xác minh nốt phổi lâm sàng, chú giải bác sĩ hay tính FROC.
- Phép ánh xạ sơ bộ dùng hình học DICOM và kiểm tra tâm trong khung hình,
  cần đối chiếu affine trong MONAI với chuyên gia trước khi dùng overlay chính thức.
- Chưa kiểm thử trực tiếp tính năng mới trên máy Windows người dùng; yêu cầu
  chạy test và thử một lần trong ứng dụng.
