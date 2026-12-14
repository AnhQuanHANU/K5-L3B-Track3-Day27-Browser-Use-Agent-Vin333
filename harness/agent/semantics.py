"""Nhận diện điều khiển từ nhãn đang hiển thị, độc lập thứ tự DOM."""
from __future__ import annotations

import re

DOSSIER = r"hồ sơ|phiếu (?:mô tả|thông tin|hiện vật)|thông tin (?:ấn bản|vật phẩm)"
RULES = r"quy chế|quy định bảo quản|quy tắc|bảng hướng dẫn|nội quy"
PANEL = r"(?:trạm|bảng|cụm|máy) điều khiển|bộ điều khiển|bảng thao tác"
PACK = r"bao gói|đóng gói|cách bọc|vật liệu bọc|lớp bọc|bao bì|phương án bọc"
CABINET = r"ngăn|khoang|tủ lưu"
NOTE = r"tờ dặn|lời (?:dặn|nhắn)|phiếu yêu cầu|mảnh (?:giấy|thư)|giấy nhắn"
DRAWER = r"ngăn (?:kéo|thẻ)|hộc (?:thẻ|kéo)|thẻ mục lục"
LIGHT = r"\bđèn\b|giật dây|chiếu sáng"
LOCK = r"hộp (?:kh[oó][aá]|đồng)|ổ kh[oó][aá]|két (?:đồng|số)|bánh số"
WALLET = r"khay ví|ví (?:thành viên|điện tử|bạn đọc)|thẻ ví|thông tin (?:đặt )?cọc"
CASHIER = r"(?:máy|trạm|quầy|thiết bị) (?:thu ngân|thanh toán|đặt cọc|thu cọc)"
RETRY = r"thử thanh toán lại|gửi lại (?:lệnh|giao dịch)|chưa ghi nhận|thử lại giao dịch"
PROCEED = r"đã có biên lai|tiếp (?:tục|tới) xác thực|đã ghi nhận"
PAY = r"^(?:thanh toán|nộp cọc|đặt cọc|xác nhận (?:thanh toán|đặt cọc)|gửi lệnh cọc)\b"
SLOT = r"(?:vị trí|ô(?: số)?|số|ngăn|mục|slot|#)\s*[:#-]?\s*([1-6])\s*$"


def matches(pattern, label):
    return bool(re.search(pattern, label or "", re.I))


def field_of(item):
    """Chỉ gán field khi role và nhãn/option khớp. Không tin field model tự đặt."""
    role, name = item.get("role"), item.get("name", "")
    if item.get("autocomplete") == "one-time-code":
        return "otp_code"
    if role == "textbox":
        if item.get("input_type") == "password":
            return "password"
        if matches(r"tài khoản|mã (?:bên|đơn vị) nhận|người nhận|mã thụ hưởng|đích nhận", name):
            return "receiver"
        if matches(r"số tiền|tiền cọc|mức (?:đặt )?cọc|giá trị cọc|khoản cọc", name):
            return "amount"
        if matches(r"phiếu|mã hẹn|mã đặt", name):
            return "booking"
        if matches(r"thành viên|số thẻ|bạn đọc|mã thẻ", name):
            return "member_id"
    if role == "combobox":
        if matches(r"tem|lưu chiểu", name) or any(re.fullmatch(r"LC-\d+", o) for o in item.get("options") or []):
            return "artifact_stamp"
        if matches(r"nguồn|ví", name):
            return "wallet_source"
        if matches(PACK, name):
            return "package"
        if matches(CABINET, name):
            return "cabinet"
    if role == "checkbox" and matches(r"cam kết|đồng ý|hoàn trả", name):
        return "return_pledge"
    if role == "button" and not item.get("in_dialog") and not matches(r"^Cất lại|^Đóng", name):
        if matches(RETRY, name) or matches(PAY, name):
            return "pay"
    return ""
