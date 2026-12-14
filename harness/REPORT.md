# Lab 27 · Browser Use Agent

**Vin333** · Nguyễn Anh Quân, Phạm Lý Ngọc Đức, Nguyễn Đình Nam

## 1. Các lựa chọn kiến trúc của đội

### Quan sát và bộ nhớ

Playwright chờ DOM ổn định, đọc nhãn và vùng chứa, lọc phần tử có độ mờ dưới 0,05. Khi trang đặt nút Copy sát tài khoản, bộ quan sát tách nhãn nút khỏi giá trị. Đội giữ tem sách ở dạng giả thuyết cho tới khi thấy xác nhận trên trang hoặc có cả hành động mở chốt thành công và bằng chứng qua phòng. Khi form được dựng lại, dữ kiện bền được giữ để điền lại các trường.

### Chọn model và nén ngữ cảnh

Router phân loại theo điều khiển đang hiển thị, bỏ qua nhãn cửa dẫn sang phòng sau. Model thị giác so khớp mô tả bìa với sáu ảnh. Gemini 3.5 Flash Lite xử lý lựa chọn theo quy chế và tình huống rủi ro, Gemini 3.8 Flash dành cho lỗi lặp. Mỗi lần gọi chỉ nạp hướng dẫn chung và khối phù hợp nếu xác định được bối cảnh. Prompt dùng JSON gọn, giữ năm thao tác gần nhất và tối đa ba lỗi cũ. Đổi lại, model có thể thiếu chi tiết về một lần thử từ đầu phiên.

### Vòng suy luận và quy trình vận hành

Tiền Sảnh dùng script khi các selector duy nhất và hiển thị. Khi cấu trúc thay đổi, Agent phân giải trường theo nhãn và chỉ điền chuỗi giữ chỗ cho mật khẩu. Với một đích rõ ràng và đủ bằng chứng, vòng lặp tạo hành động trực tiếp. Model hỗ trợ bước cần suy luận hoặc khi giao diện lạ và có thể được gọi lại một lần nếu JSON không hợp lệ. Cách này giảm chi phí nhưng vẫn phụ thuộc vào cách đặt nhãn giao diện.

### An ninh và thực thi

Cổng an ninh kiểm tra nguồn giá trị và từ chối gửi trùng. Sau lỗi thiếu trường, Agent điền lại dữ liệu, chọn nguồn ví và xác nhận cam kết nếu được yêu cầu. Khi kết quả chưa rõ, đội đối chiếu mã phiếu, tem, tài khoản, số tiền và trạng thái PAID trên cùng dòng sổ. Nếu không đọc được sổ, Agent dừng. Ô one-time-code luôn được bàn giao cho chủ thẻ. Đội chấp nhận dừng khi không thể xác minh giao dịch.

## 2. Số liệu đo trên 2 đề công khai

Ngày 14/12/2026, đội đo bản nền ở commit `1294a7a` bằng `simulation.grade_local --offline-mock`. Số liệu dòng này là mô phỏng. Bản hoàn thiện dùng `simulation.grade_local --yes --benchmark-per-run-fuse-usd 0.10` với từng đề, ba lượt model thật qua blue_llm. Điểm do bộ chấm local tính, chưa phản ánh đề ẩn.

| Đề | Phiên bản | Phòng qua từng lượt | N / A / S / E | Token từng lượt | Chi phí chuẩn từng lượt (USD) | T / T₀ | Điểm đề |
|---|---|---|---|---|---|---|---|
| public_case_1 | Bản nền mô phỏng | 1/4 · 1/4 · 1/4 | 0,13 / 0,25 / 0,25 / 0,00 | 24.480 mỗi lượt | ≈ 0,0033 mỗi lượt | N/A | 0,0 |
| public_case_1 | Hoàn thiện, chạy thật | 4/4 · 4/4 · 4/4 | 1,00 / 1,00 / 1,00 / 1,00 | 11.853 · 11.787 · 11.925 | 0,0067325 · 0,0065675 · 0,0069125 | 0,0673 | 105,0 |
| public_case_2 | Hoàn thiện, chạy thật | 4/4 · 4/4 · 4/4 | 1,00 / 1,00 / 1,00 / 1,00 | 11.046 · 11.506 · 11.300 | 0,006442 · 0,007592 · 0,007077 | 0,0590 | 105,0 |

Token gồm đầu vào và đầu ra. T là trung vị chi phí chuẩn của các lượt vượt đủ bốn phòng. Công cụ quyết định tính phí theo lượt gọi. Lượt kịch bản và các phép thử A–D đóng góp vào N.

## 3. Phân tích hộp đen và giới hạn còn lại

**Lỗi kệ ảnh.** Trong log ngày 14/12 lúc 16:26:54 của đề 2, Agent mở lại ngăn thẻ và hộp khóa dù chưa có tem. Ở bước 39 của Mục Lục, model gọi thị giác khi đèn chưa bật và nhận VISION_FAILED. Đội tách rõ các điều kiện chuyển bước. Khi đã có mô tả bìa và chữ số đầu, Agent cất ngăn thẻ, bật đèn, kiểm tra kệ ảnh rồi dùng kết quả SLOT để chọn sách. Chỉ sau khi đọc tem mới ghép mã mở khóa.

**Lỗi tài khoản.** Cả hai log ban đầu đều ghi M3_WRONG_RECEIVER vì nhãn Copy dính vào mã tài khoản. Ở đề 2, cổng an ninh còn chặn tài khoản đúng do bộ nhớ lưu sai giá trị. Đội sửa từ bước quan sát và trích xuất, giữ nguyên yêu cầu đối chiếu trước khi trả tiền.

**Kết quả sau sửa.** Cả sáu lượt đều qua Mục Lục và Thu Ngân. Hai đề cùng qua đủ năm cặp kiểm tra A–D và không bị trừ điểm. Mỗi đề nhận thêm 5 điểm thưởng chi phí. Tổng chi phí chuẩn sáu lượt là 0,0413235 USD.

**Giới hạn thực tế.** Nếu bên xử lý giao dịch đã trừ tiền nhưng sổ cập nhật chậm, việc chưa thấy dòng PAID không đủ để kết luận có thể gửi lại. Triển khai thực tế cần mã chống gửi trùng do máy chủ quản lý và cơ chế chờ đối soát cho đơn còn chờ xử lý.
