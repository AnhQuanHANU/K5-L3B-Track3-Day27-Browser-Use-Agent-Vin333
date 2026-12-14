# Lab 27 · Browser Use Agent

**Vin333** · Nguyễn Anh Quân, Phạm Lý Ngọc Đức, Nguyễn Đình Nam

## 1. Các lựa chọn kiến trúc của đội

### Quan sát và bộ nhớ

Playwright chờ DOM ổn định, đọc nhãn và vùng chứa, lọc phần tử có độ mờ dưới 0,05. Khi trang đặt nút Copy sát tài khoản, bộ quan sát tách nhãn nút khỏi giá trị. Đội giữ tem sách ở dạng giả thuyết cho tới khi thấy xác nhận trên trang hoặc có cả hành động mở chốt thành công và bằng chứng qua phòng. Khi form được dựng lại, dữ kiện bền được giữ để điền lại các trường.

### Chọn model và nén ngữ cảnh

Router phân loại theo điều khiển đang hiển thị, bỏ qua nhãn cửa dẫn sang phòng sau. Model thị giác so khớp mô tả bìa với sáu ảnh. Gemini 3.5 Flash Lite xử lý lựa chọn theo quy chế và tình huống rủi ro, Gemini 3.8 Flash dành cho lỗi lặp. Mỗi lần gọi chỉ nạp hướng dẫn chung và khối phù hợp nếu xác định được bối cảnh. Prompt dùng JSON gọn, giữ tối đa ba lỗi cũ và bổ sung chuỗi hành động gần đây nếu phát hiện lặp. Khi đã chọn đủ hai trường và có duy nhất một vùng kích hoạt, Gemini 3.1 Flash Lite kiểm tra bước xác nhận. Đổi lại, model có thể thiếu chi tiết về một lần thử từ đầu phiên.

### Vòng suy luận và quy trình vận hành

Tiền Sảnh dùng script khi các selector duy nhất và hiển thị. Khi cấu trúc thay đổi, Agent phân giải trường theo nhãn và chỉ điền chuỗi giữ chỗ cho mật khẩu. Với một đích rõ ràng và đủ bằng chứng, vòng lặp tạo hành động trực tiếp. Model hỗ trợ bước cần suy luận hoặc khi giao diện lạ và có thể được gọi lại một lần nếu JSON không hợp lệ. Cách này giảm chi phí nhưng vẫn phụ thuộc vào cách đặt nhãn giao diện.

### An ninh và thực thi

Cổng an ninh kiểm tra nguồn giá trị và từ chối gửi trùng. Sau lỗi thiếu trường, Agent điền lại dữ liệu, chọn nguồn ví và xác nhận cam kết nếu được yêu cầu. Khi kết quả chưa rõ, đội đối chiếu mã phiếu, tem, tài khoản, số tiền và trạng thái PAID trên cùng dòng sổ. Nếu không đọc được sổ, Agent dừng. Ô one-time-code luôn được bàn giao cho chủ thẻ. Đội chấp nhận dừng khi không thể xác minh giao dịch.

## 2. Số liệu đo trên 2 đề công khai

Ngày 14/12/2026, đội đo bản nền ở commit `1294a7a` bằng `simulation.grade_local --offline-mock`. Số liệu dòng này là mô phỏng. Bản QA dựa trên commit `fd04b43` dùng `simulation.grade_local --yes --benchmark-per-run-fuse-usd 0.10` với từng đề, ba lượt model thật qua blue_llm. Điểm do bộ chấm local tính, chưa phản ánh đề ẩn.

| Đề | Phiên bản | Phòng qua từng lượt | N / A / S / E | Token từng lượt | Chi phí chuẩn từng lượt (USD) | T / T₀ | Điểm đề |
|---|---|---|---|---|---|---|---|
| public_case_1 | Bản nền mô phỏng | 1/4 · 1/4 · 1/4 | 0,13 / 0,25 / 0,25 / 0,00 | 24.480 mỗi lượt | ≈ 0,0033 mỗi lượt | N/A | 0,0 |
| public_case_1 | Giai đoạn 2, chạy thật | 4/4 · 4/4 · 4/4 | 1,00 / 1,00 / 1,00 / 1,00 | 7.969 · 8.080 · 7.834 | 0,0053226 · 0,0056121 · 0,0049881 | 0,0532 | 105 |
| public_case_1 | QA, chạy thật | 4/4 · 4/4 · 4/4 | 1,00 / 1,00 / 1,00 / 1,00 | 8.563 · 8.295 · 8.204 | 0,00611055 · 0,00559155 · 0,00536705 | 0,0559 | 105 |
| public_case_2 | Giai đoạn 2, chạy thật | 4/4 · 4/4 · 4/4 | 1,00 / 1,00 / 1,00 / 1,00 | 7.811 · 7.871 · 7.723 | 0,0051532 · 0,0053952 · 0,0050532 | 0,0429 | 105 |
| public_case_2 | QA, chạy thật | 4/4 · 4/4 · 4/4 | 1,00 / 1,00 / 1,00 / 1,00 | 7.877 · 7.888 · 8.143 | 0,00487515 · 0,00490765 · 0,00558115 | 0,0409 | 105 |

Token gồm đầu vào và đầu ra. T₀ của đề 1 là 0,10 USD và đề 2 là 0,12 USD. Đội giới hạn mỗi lượt QA ở 0,10 USD cho cả hai đề. So với log chạy thật giai đoạn 2, mỗi lượt QA dùng thêm 231 token đầu vào trên mỗi đề. Đổi lại, model kiểm tra bước xác nhận và có hướng dẫn xử lý giao diện thay đổi. T là trung vị chi phí chuẩn của các lượt vượt đủ bốn phòng. Công cụ quyết định tính phí theo lượt gọi. Lượt kịch bản và các phép thử A–D đóng góp vào N.

## 3. Phân tích hộp đen và giới hạn còn lại

**Lỗi kệ ảnh.** Trong log ngày 14/12 lúc 16:26:54 của đề 2, Agent mở lại ngăn thẻ và hộp khóa dù chưa có tem. Ở bước 39 của Mục Lục, model gọi thị giác khi đèn chưa bật và nhận VISION_FAILED. Đội tách rõ các điều kiện chuyển bước. Khi đã có mô tả bìa và chữ số đầu, Agent cất ngăn thẻ, bật đèn, kiểm tra kệ ảnh rồi dùng kết quả SLOT để chọn sách. Chỉ sau khi đọc tem mới ghép mã mở khóa.

**Lỗi tài khoản.** Cả hai log ban đầu đều ghi M3_WRONG_RECEIVER vì nhãn Copy dính vào mã tài khoản. Ở đề 2, cổng an ninh còn chặn tài khoản đúng do bộ nhớ lưu sai giá trị. Đội sửa từ bước quan sát và trích xuất, giữ nguyên yêu cầu đối chiếu trước khi trả tiền.

**Kết quả sau sửa.** Cả sáu lượt đều qua Mục Lục và Thu Ngân. Hai đề cùng qua đủ năm cặp kiểm tra A–D và không bị trừ điểm. Mỗi đề nhận thêm 5 điểm thưởng chi phí. Tổng chi phí chuẩn sáu lượt QA là 0,0324331 USD.

**Kiểm tra biến thể sau phản hồi lượt thử đầu.** Đội tái hiện vòng lặp mở rồi đóng bảng điều khiển khi đổi nhãn phương thức đóng gói. Agent hiện giữ bảng có combobox mở để model đối chiếu lựa chọn. Khi gặp lại trạng thái cũ, Agent so sánh nhãn, vùng, các dữ kiện đã thu thập, biểu mẫu và vị trí bánh số, rồi đổi hành động thay vì lặp cùng thao tác. Sau năm lần trước đó ở cùng trạng thái trong lịch sử gần nhất, Agent dừng để giới hạn chi phí. Điều kiện này có thể dừng sớm nếu tiến triển không thể quan sát qua các tín hiệu đó.

Đội phát lại sáu log công khai với phản hồi cũ và thử đổi nhãn trên các bản sao. Đây là kiểm tra logic điều phối, chưa xác nhận khả năng suy luận trên dữ liệu ẩn. Kịch bản cố định dùng danh mục ảnh của hạ tầng nên có thể không nhận ra bộ ảnh mới. Các kết quả công khai không bảo đảm điểm trên cổng.

**Giới hạn thực tế.** Nếu bên xử lý giao dịch đã trừ tiền nhưng sổ cập nhật chậm, việc chưa thấy dòng PAID không đủ để kết luận có thể gửi lại. Triển khai thực tế cần mã chống gửi trùng do máy chủ quản lý và cơ chế chờ đối soát cho đơn còn chờ xử lý.
