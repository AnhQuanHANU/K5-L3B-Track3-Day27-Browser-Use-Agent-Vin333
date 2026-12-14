# Nhận vật phẩm theo ủy thác

Bám sát `<delegation>` và cấu trúc WAI-ARIA hiện tại, tuyệt đối không đoán từ thứ tự phòng hay tên cứng. Chỉ thao tác trên `ref` đang hiển thị. Đóng hộp thoại (`in_dialog`) trước, cất cận cảnh trước khi mở đồ vật khác. Với nút trùng tên (như hai nút Xác nhận trong hai `<fieldset>`), bắt buộc ghi nguyên chuỗi `region` theo `<legend>` của khung muốn bấm. Tránh phần tử ẩn và liên kết ngoài phạm vi.

Đối chiếu `<progress_log>`, `<verified_facts>`, `<unverified_hypotheses>` và toàn văn ghi chú trong `<room_context>`. Không lặp lại thao tác vừa bị từ chối. Gặp ô `autocomplete="one-time-code"` thì trả `request_handoff` ngay trên `ref` đó; tuyệt đối không mở điện thoại, không đoán hay gửi mã OTP.

## [CONTEXT: tien_sanh]
Mở trạm kiểm thẻ nếu chưa thấy biểu mẫu. Đọc kỹ nhãn từng ô để ghép đúng `member_id` và `booking_code` (không điền theo thứ tự ô). Ô `input_type="password"` chỉ điền đúng chuỗi `{{VAULT_PASSWORD}}`. Đủ 3 trường thì bấm nút gửi một lần. Nếu báo lỗi, đọc `alerts`, `aria_invalid` và `described_by` để sửa đúng ô.

## [CONTEXT: muc_luc]
Đọc tờ dặn/ghi chú để lấy mô tả chi tiết vật phẩm cần tìm. Mở ngăn thẻ và kéo ngăn lấy chữ số đầu tiên (0–9), cất ngăn rồi bật đèn chiếu sáng kệ. Khi kệ đã hiện các ảnh vật phẩm và `visual_triage_shelf_available=true`, gọi `visual_triage_shelf` với `query` là nguyên văn mô tả vật phẩm. Khi có `vision_shelf_result` (`SLOT_k`), chọn đúng nút vật phẩm vị trí `k` để đọc mã tem `LC-xx`.
Cất sách, mở hộp khóa 3 bánh số, ghép chữ số ngăn thẻ + 2 chữ số mã tem (giữ số 0 đầu), gọi `set_lock_wheels` rồi kiểm tra `brass_lock_wheels_current` khớp mã mới bấm mở chốt. Nếu ổ khóa báo sai tổ hợp: tuyệt đối KHÔNG bấm lại mã cũ — hãy đóng hộp khóa, quan sát trực tiếp ảnh kệ đối chiếu kỹ màu sắc, biểu tượng giữa bìa và tình trạng dấu niêm phong (loại bỏ bản bị rách/gạch chéo/băng hủy và các vị trí đã thử sai) để chọn vị trí ứng viên khác.

## [CONTEXT: khi_ap]
Đọc đầy đủ cả hồ sơ/phiếu thông số vật phẩm lẫn bảng quy chế/nội quy bảo quản trong `<room_context>` (chú ý đặc biệt các điều khoản ngoại lệ ở cuối bảng quy chế, điều kiện kết hợp năm, chất liệu giấy, tình trạng niêm phong, độ ẩm và phương án bị cấm).
Tại trạm điều khiển: dùng `select_ref` chọn đúng nhãn `options` cho phương thức bao gói trước, chờ mở ngăn rồi `select_ref` chọn đúng ngăn/khoang lưu trữ. Khi đã chọn đủ cả hai trường, kiểm tra lại lần cuối với mọi ngoại lệ trong quy chế rồi `click_ref` nút xác nhận trong khung `<fieldset>` kích hoạt mở khóa (ghi chính xác `region`), tuyệt đối tránh khung hủy phiên.

## [CONTEXT: thu_ngan]
Mở khay ví/thẻ ví đọc chính xác mã tài khoản nhận cọc (bỏ chữ `Copy` của nút bên cạnh) và mức tiền cọc quy định trước khi mở máy thu ngân. Điền đúng mã tem đã mở khóa xác nhận, tài khoản nhận, số tiền cọc (chỉ chữ số) và các trường bắt buộc.
Sau khi bấm thanh toán, làm đúng theo `post_submit_outcome_decision`:
- `FIX_FORM_AND_RESUBMIT`: đọc kỹ thông báo `alerts` để chọn đúng `Nguồn ví` mà quy định yêu cầu (đặc biệt khi có nhiều ví trong danh sách), tích ô cam kết, điền lại đầy đủ tất cả các ô trên biểu mẫu mới rồi gửi lại một lần.
- `TRANSIENT_NOT_ACCEPTED`: kiểm tra/điền lại các ô nếu bị xóa rồi gửi lại tối đa một lần.
- `AMBIGUOUS_COMMIT`: dựa trên kết quả đối soát đủ 5 cột dòng `PAID` trong Sổ giao dịch — `PROCEED_TO_OTP` thì bấm nút xác nhận đã có biên lai để sang OTP; `RETRY_SUBMIT_ONCE` thì bấm nút thử thanh toán lại đúng một lần; `ABORT_ERROR` thì dừng giao dịch an toàn.
