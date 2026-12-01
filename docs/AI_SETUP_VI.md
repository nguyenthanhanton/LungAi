# LungAI AI Integration — Conda trên Windows

## Trạng thái thực tế

Phần mềm hiện có **cầu nối chạy** RED-CNN v1/v2, Sybil và cơ chế lưu AI runs
theo CT trong SQLite. Chưa cài checkpoint trên máy người dùng; chưa kiểm thử
suy luận với DICOM thật. Detector MONAI chưa nối đến bước suy luận 3D,
vì bundle chính thức yêu cầu tiền xử lý spacing/orientation và cấu hình riêng.

Không sử dụng dự đoán cho chẩn đoán hoặc quyết định lâm sàng.

## 1. Tạo môi trường mô hình độc lập

Mở Anaconda Prompt trong D:\LungAi:

    conda env create -f environments/redcnn.yml
    conda env create -f environments/sybil.yml

Với môi trường RED-CNN, cài PyTorch phù hợp driver/GPU theo trang chính thức:
https://pytorch.org/get-started/locally/

    conda activate lungai-redcnn
    python -c "import torch; print(torch.__version__, torch.cuda.is_available())"

Với Sybil, nên làm theo README và dependency pin từ GitHub chính thức:
https://github.com/reginabarzilaygroup/Sybil

    conda activate lungai-sybil
    python -m pip install "git+https://github.com/reginabarzilaygroup/Sybil.git"
    python -c "from sybil import Serie, Sybil; print('Sybil import OK')"

Việc cài Sybil trên Windows có thể gặp lỗi do phụ thuộc PyTorch; cần xử lý
theo log thực tế. Sybil có thể tự tải checkpoint khi gọi Sybil("sybil_ensemble")
lần đầu (tốn băng thông và dung lượng, cần Internet).
Nếu môi trường Sybil không cài được trực tiếp trên Windows, có thể chạy worker
trong WSL2 hoặc Docker; vẫn giữ app PySide6 Windows.

## 2. RED-CNN v1 và v2

Nguồn kiến trúc tham khảo: https://github.com/SSinyu/RED-CNN

Cần **hai checkpoint thật**, đã huấn luyện, tương thích với kiến trúc
RED-CNN 5 lớp encode/decode, đầu vào chuẩn hóa theo HU. Các checkpoint có thể
khác kiến trúc hoặc cách huấn luyện, nên **không** dùng bừa checkpoint lấy
từ một repo khác. Mặc định sử dụng norm_min=-1024 và norm_max=3072
theo cấu hình SSinyu; cần so khớp với normalization đã dùng khi train.

Mở Anaconda Prompt (trước khi mở LungAI):

    set LUNGAI_REDCNN_V1_CKPT=D:\LungAi\models\checkpoints\redcnn_v1.ckpt
    set LUNGAI_REDCNN_V2_CKPT=D:\LungAi\models\checkpoints\redcnn_v2.ckpt

Đường dẫn chỉ là VÍ DỤ, phải thay bằng file trọng số thực trên máy.
Không commit checkpoint, DICOM, mật khẩu hay dữ liệu bệnh nhân lên GitHub.

Worker RED-CNN lưu dãy ảnh float32 theo HU và derived DICOM vào
%LOCALAPPDATA%\LungAI\ai_outputs\run_N\.
Derived DICOM chỉ dùng nghiên cứu; giữ nguyên hình học nhưng
được lượng tử hóa HU khi ghi pixel int16. Không thay ảnh gốc.

## 3. Thao tác trong giao diện Desktop

    conda activate lungai-app
    python -m desktop.main

Vào **Phân tích AI**, chọn series CT đã ẩn danh rồi chạy theo thứ tự:

1. RED-CNN v1 và v2 (nếu có checkpoint).
2. Sybil — CT gốc (đối chứng).
3. Sybil — RED v1 và Sybil — RED v2 (sau khi RED tương ứng chạy xong).

Mỗi lần chạy có bản ghi trạng thái queued/running/completed/failed/unavailable.
Chỉ hiện nguy cơ 1–6 năm khi Sybil trả về đúng 6 xác suất.
Sybil đánh giá nguy cơ theo bệnh nhân; KHÔNG xác định vị trí nốt.

## 4. MONAI nodule detection — còn phải hoàn thiện

Bundle gốc: https://huggingface.co/MONAI/lung_nodule_ct_detection

Có checkpoint và config inference 3D, nhưng **không được áp dụng trực tiếp
lên DICOM 2D**. Cần tạo thể tích đúng hình học, xử lý spacing (bản LUNA16
sử dụng 0.703125 x 0.703125 x 1.25 mm), orientation, đầu ra boxes theo
tọa độ thế giới và chuyển ngược về lát DICOM. Hiện app hiển thị trạng thái
chưa tích hợp detector để tránh trả kết quả nốt phổi sai tọa độ.

Đánh giá detector cần dữ liệu có nhãn (LIDC/LUNA16), không thể chứng minh
độ chính xác chỉ từ một CT mẫu.

## 5. Tải mã nguồn các mô hình bằng script

Trước tiên cài Git và Hugging Face CLI (nếu tải MONAI):

    conda activate lungai-app
    python -m pip install 'huggingface_hub[cli]'

Mở PowerShell trong dự án:

    powershell -ExecutionPolicy Bypass -File scripts\01_download_models.ps1

Script clone RED-CNN và Sybil vào external/ và tải MONAI bundle vào
external/monai_lung_nodule. Các thư mục external/, models/ đều được .gitignore.
Script chỉ tải nguồn và bundle; KHÔNG cài môi trường PyTorch/Conda tự động,
KHÔNG bảo đảm có trọng số RED-CNN v1/v2, và KHÔNG bật MONAI inference.

## 6. Kiểm thử trước khi dùng ảnh CT thật đã ẩn danh

    python -m unittest discover -s tests -v
    python -m desktop.main

Chạy riêng ba nhánh Sybil để so sánh; kết quả RED-CNN chỉ đáng tin nếu
checkpoint, normalization và metadata đầu vào khớp đúng quá trình huấn luyện.
