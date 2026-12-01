# LungAI — kiến trúc mục tiêu

## Phạm vi

- **Ứng dụng native Windows** (PySide6), không mở trong trình duyệt.
- **Dịch vụ xử lý AI** độc lập: RED-CNN v1/v2 → dữ liệu CT xử lý, sau đó chạy detector và Sybil theo tiền xử lý riêng của từng mô hình; luôn giữ nhánh CT gốc đối chứng.
- **PostgreSQL** cho hồ sơ bệnh nhân, lần khám, CT study, AI runs, nốt phổi, dự đoán 1–6 năm, báo cáo được duyệt và audit logs.
- **Kho DICOM** độc lập với DB; bảo toàn metadata và thông số hình học.
- **Docker Compose** cho dịch vụ AI / PostgreSQL (giai đoạn triển khai), còn ứng dụng Desktop được build thành EXE.

## Nguyên tắc an toàn

Không phát sinh kết quả AI giả khi thiếu checkpoint. Khi mô hình chưa sẵn sàng, giao diện thể hiện rõ trạng thái không khả dụng. Người bệnh chỉ xem báo cáo sau khi bác sĩ phê duyệt. Không sử dụng trong thực hành lâm sàng trước khi có đánh giá và thẩm định phù hợp.

## Trạng thái thực tế

Hiện repository có khung giao diện PySide6 và khai báo môi trường Conda. Chưa có CSDL, DICOM viewer hoàn chỉnh, AI workers hay bộ cài EXE.
