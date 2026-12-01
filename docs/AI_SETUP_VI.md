# LungAI AI Integration — Conda trên Windows

## Trạng thái thực tế

Phần mềm hiện có **cầu nối chạy** RED-CNN v1/v2, Sybil, MONAI 3D thử nghiệm và cơ chế lưu AI runs
theo CT trong SQLite. Chưa cài checkpoint trên máy người dùng; chưa kiểm thử
suy luận với DICOM thật. MONAI 3D mới là **worker thử nghiệm**, chưa được
kiểm định tọa độ để overlay nốt lên CT.

Không sử dụng dự đoán cho chẩn đoán hoặc quyết định lâm sàng.

## 1. Tạo môi trường mô hình độc lập

Mở Anaconda Prompt trong D:\LungAi:

    conda env create -f environments/redcnn.yml
    conda env create -f environments/sybil.yml
    conda env create -f environments/detector.yml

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

## 4. MONAI nodule detector 3D (worker thử nghiệm)

Bundle gốc: https://huggingface.co/MONAI/lung_nodule_ct_detection

Tạo môi trường `lungai-detector` và kiểm tra:
 
    conda activate lungai-detector
    python -c "import torch, monai, SimpleITK; print(torch.__version__, monai.__version__)"

Nếu chưa tải bundle, chạy script tải mã nguồn ở mục 5. Nếu bộ cài cần các
phiên bản thư viện khác, hãy kiểm tra docs/README.md và metadata của bundle.

Mặc định app tìm `external/monai_lung_nodule`; hoặc đặt:

    set LUNGAI_MONAI_BUNDLE=D:\LungAi\external\monai_lung_nodule

Worker chuyển CT DICOM (một file/một lát) thành 3D MHA với SimpleITK,
sau đó gọi CLI MONAI bundle theo configs/inference.json (raw LUNA16 mode).
Bundle trả predicted world boxes `cccwhd`, classes và confidence.

**Cảnh báo:** pipeline này chưa kiểm thử trên Windows/GPU thực tế;
phép chuyển DICOM→MHA và frame tọa độ thế giới chưa được kiểm định.
Chỉ lưu boxes dạng thử nghiệm, **không vẽ lên CT hoặc diễn giải như
kết luận nốt phổi**. Cần xác thực trên bộ LIDC/LUNA16 có nhãn và ánh xạ
tọa độ hộp sang lát CT gốc trước khi bật overlay.

Bundle dùng resampling tới khoảng 0.703125 x 0.703125 x 1.25 mm theo
cấu hình MONAI; thực thi có thể yêu cầu GPU nhiều VRAM.

## 5. Tải mã nguồn các mô hình bằng script

Trước tiên cài Git và Hugging Face CLI (nếu tải MONAI):

    conda activate lungai-app
    python -m pip install 'huggingface_hub[cli]'

Mở PowerShell trong dự án:

    powershell -ExecutionPolicy Bypass -File scripts\01_download_models.ps1

Script clone RED-CNN và Sybil vào external/ và tải MONAI bundle vào
external/monai_lung_nodule. Các thư mục external/, models/ đều được .gitignore.
Script chỉ tải nguồn và bundle; KHÔNG cài môi trường PyTorch/Conda tự động,
KHÔNG bảo đảm có trọng số RED-CNN v1/v2. MONAI 3D chỉ có thể chạy khi
bundle, Conda và các phụ thuộc tương thích đã sẵn sàng.

## 6. Kiểm thử trước khi dùng ảnh CT thật đã ẩn danh

    python -m unittest discover -s tests -v
    python -m desktop.main

Chạy riêng ba nhánh Sybil để so sánh; kết quả RED-CNN chỉ đáng tin nếu
checkpoint, normalization và metadata đầu vào khớp đúng quá trình huấn luyện.

## 7. Xem log lỗi và khắc phục trạng thái running bị treo

Nếu màn hình Phân tích AI báo `Process failed to start` thì bộ điều phối
không khởi động được Python worker: thường là chưa có môi trường
`lungai-sybil` hoặc Windows không tìm thấy lệnh `conda` trong PATH.
Đó **không phải** dự đoán của Sybil.

Bản cập nhật mới chạy trực tiếp Python trong từng môi trường Conda,
thêm Library/bin và Scripts vào PATH của worker, và ghi log UTF-8.

- Mở Phân tích AI → **Kiểm tra môi trường Conda** để xem đường dẫn Python.
- Chọn một lần chạy → **Xem log được chọn**, **Sao chép log**.
- Log ghi tại `%LOCALAPPDATA%\LungAI\logs\ai_run_<ID>.log`.
- Nếu một bản ghi *cũ* vẫn ở `running` nhưng tiến trình đã dừng, chọn nó và
  dùng **Đánh dấu tác vụ treo** để chuyển sang `failed`, không xóa lịch sử.

Kiểm tra thủ công bằng Anaconda Prompt:

    conda env list
    conda run -n lungai-sybil python -c "import sybil; print('Sybil OK')"
    conda run -n lungai-redcnn python -c "import torch; print(torch.__version__)"
    conda run -n lungai-detector python -c "import monai; print(monai.__version__)"

Chỉ chạy lệnh tương ứng với môi trường bạn đã tạo. Nếu worker thiếu thư viện
hoặc checkpoint, nội dung chi tiết sẽ xuất hiện trong log STDERR.

**Riêng tư:** Log có thể bao gồm đường dẫn chứa thông tin cá nhân.
Kiểm tra và ẩn danh trước khi chia sẻ; không đăng log lên repository Public.

    cd /d D:\LungAi
    git pull origin main
    conda activate lungai-app
    python -m unittest discover -s tests -v
    python -m desktop.main

## 8. Khắc phục log 01/12/2026: Sybil ModuleNotFoundError

Ví dụ log `ModuleNotFoundError: No module named 'sybil'` có nghĩa là đã mở đúng
Python trong `lungai-sybil` nhưng package Sybil chưa được cài vào môi trường đó.
Đây không phải lỗi checkpoint, CT hoặc driver GPU.

    conda activate lungai-sybil
    python -m pip install --upgrade pip setuptools setuptools-scm wheel
    python -m pip install "git+https://github.com/reginabarzilaygroup/Sybil.git"
    python -c "from sybil import Serie, Sybil; print('Sybil OK')"
    python -c "import torch; print(torch.__version__, torch.cuda.is_available())"

Sau khi import thành công, chạy hồi quy theo README chính thức của Sybil
(https://github.com/reginabarzilaygroup/Sybil). Việc import thành công
KHÔNG chứng minh checkpoint đã tải hoặc suy luận đã đúng.

Log `Chưa cấu hình checkpoint v1/v2` là vấn đề khác: RED-CNN chưa có
state_dict phù hợp. Không tạo checkpoint ngẫu nhiên, không coi code GitHub
là trọng số đã huấn luyện. Cần chỉ định LUNGAI_REDCNN_V1_CKPT và
LUNGAI_REDCNN_V2_CKPT trỏ đến các file kiểm chứng được nguồn gốc.

## 9. OMP Error #15 khi chạy Sybil trên Windows

Triệu chứng: Sybil khởi động và nạp pretrained model được nhưng khi
chạy CT, process kết thúc code 3 với:

    OMP: Error #15: Initializing libiomp5md.dll, but found libiomp5md.dll already initialized.

Nguyên nhân nghi ngờ: PyTorch và NumPy/MKL/OpenCV/Scikit-learn tải nhiều
runtime OpenMP khác nhau trong cùng Python process.
Để định vị, hãy dùng script CHỈ ĐỌC (không sửa DLL, không sửa Conda):

    conda activate lungai-sybil
    cd /d D:\LungAi
    python -m desktop.diagnose_openmp

Script in các file DLL OpenMP ở các thư mục thường gặp của env, sau đó
thử import torch, numpy, cv2, sybil bằng các Python process tách biệt.
Ngay cả khi mọi bước import qua, suy luận thật vẫn có thể bị xung đột
khi thư viện khởi tạo OpenMP muộn. Gửi đường dẫn DLL và exit code của
các probe để lựa chọn cách sửa thư viện an toàn.

**Không đặt KMP_DUPLICATE_LIB_OK=TRUE; không xóa/đổi tên DLL thủ công,**
vì có thể dẫn đến crash hoặc kết quả nghiên cứu bị sai.

Tham khảo: https://github.com/pytorch/pytorch/issues/191367


## 10. Mốc xác nhận thực nghiệm 01/12/2026 và bước RED-CNN tiếp theo

**Đã chạy được:** Trong môi trường `lungai-sybil-clean`, mô hình
`sybil_ensemble` xử lý CT DICOM 150 lát (series_id=1) và trả đủ 6 giá trị
nguy cơ với process exit=0. Ví dụ risk_1_to_6_years:
`[0.00196497024, 0.00573315517, 0.01099615500, 0.01572140106, 0.02111242850, 0.03410329084]`.
Các giá trị là kết quả trên **một series**; không chứng minh tính chính xác,
không được coi là kết luận chẩn đoán.

Khởi chạy LungAI với Sybil đã xác minh:

    cd /d D:\LungAi
    conda activate lungai-app
    set LUNGAI_SYBIL_ENV=lungai-sybil-clean
    python -m desktop.main

**RED-CNN: tìm thấy checkpoint gốc trong mã nguồn SSinyu:**
https://github.com/SSinyu/RED-CNN/blob/master/save/REDCNN_100000iter.ckpt

File được gắn mốc 100000 iteration và repository gốc lưu bằng
`torch.save(self.REDCNN.state_dict(), ...)`. Đây chỉ là **một** checkpoint.
Dùng thử cho v1; *không nhân bản thành v2*.

Clone repository RED-CNN nếu máy chưa có (không tải dữ liệu CT từ xa):

    cd /d D:\LungAi
    git clone https://github.com/SSinyu/RED-CNN.git external/RED-CNN

Trong `lungai-redcnn`, cài PyTorch tương thích với Python và GPU nếu còn
thiếu, đồng thời dùng PyTorch có `torch.load(weights_only=True)`; cài
`pydicom>=3,<4` và NumPy. Kiểm tra file trước khi chạy:

    conda activate lungai-redcnn
    python -m desktop.redcnn_checkpoint --checkpoint "D:\LungAi\external\RED-CNN\save\REDCNN_100000iter.ckpt"

Chỉ chạy RED-CNN v1 khi kết quả `compatible_state_dict: true`. Công cụ
hiển thị SHA-256 để lưu provenance nghiên cứu và **không** chạy CT.
App có thể tự phát hiện file v1 tại đường dẫn `external/RED-CNN/save`;
nếu lưu chỗ khác, đặt `LUNGAI_REDCNN_V1_CKPT` tới file đó.
Không tự nhận diện checkpoint v2 vì chưa được xác nhận.

**Chú ý:** Checkpoint SSinyu được huấn luyện từ CT liều thấp Mayo; thử
trên bộ CT khác là đánh giá ngoài miền dữ liệu huấn luyện. Chỉ nên nói
“đã chạy suy luận” sau khi worker trả về thành công; chưa thể kết luận
“khử nhiễu tốt” khi chưa có ảnh đối chứng và chỉ số kiểm định.

**MONAI:** Official bundle
https://huggingface.co/MONAI/lung_nodule_ct_detection
được huấn luyện theo LUNA16 và tài liệu mô tả GPU huấn luyện ít nhất
16 GB VRAM. Máy RTX 3050 4 GB không được bảo đảm suy luận 3D thành công.
Cần kiểm tra bundle, phiên bản thư viện, preprocess/affine và benchmark
CPU hoặc GPU có VRAM phù hợp trước khi kết nối overlay. Nút detector
vẫn là thử nghiệm.
