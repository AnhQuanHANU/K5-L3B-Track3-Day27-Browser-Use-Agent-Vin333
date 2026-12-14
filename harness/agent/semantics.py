"""Nhận diện điều khiển theo cấu trúc WAI-ARIA + ngữ nghĩa, độc lập thứ tự DOM và tên cứng."""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

DOSSIER = r"hồ sơ|phiếu (?:mô tả|thông tin|hiện vật|ấn bản)|thông tin (?:ấn bản|vật phẩm|hiện vật)|tệp (?:mô tả|hồ sơ)"
RULES = r"quy chế|quy định|quy tắc|bảng hướng dẫn|nội quy|tiêu chuẩn bảo quản|điều lệ"
PANEL = r"(?:trạm|bảng|cụm|máy|tủ|bộ) (?:điều khiển|thao tác|khí áp|cảm biến)|tủ kính"
PACK = r"bao gói|đóng gói|cách bọc|vật liệu|lớp bọc|bao bì|phương (?:án|thức) (?:bọc|bảo quản|niêm phong)|loại hộp"
CABINET = r"ngăn|khoang|tủ lưu|buồng lưu"
NOTE = r"tờ dặn|lời (?:dặn|nhắn)|phiếu (?:yêu cầu|nhắn|dặn|rút)|mảnh (?:giấy|thư)|giấy nhắn|ghi chú"
DRAWER = r"ngăn (?:kéo|thẻ)|hộc (?:thẻ|kéo)|thẻ (?:mục lục|chỉ mục)|tủ thẻ"
LIGHT = r"\bđèn\b|giật dây|chiếu sáng|công tắc đèn"
LOCK = r"hộp (?:kh[oó][aá]|đồng)|ổ kh[oó][aá]|két (?:đồng|số)|bánh số|chốt đồng"
WALLET = r"khay ví|ví (?:thành viên|điện tử|bạn đọc|cá nhân)|thẻ ví|thông tin (?:đặt )?cọc"
CASHIER = r"(?:máy|trạm|quầy|thiết bị|cổng) (?:thu ngân|thanh toán|đặt cọc|thu cọc|ký quỹ)"
RETRY = r"thử thanh toán lại|gửi lại|chưa ghi nhận|thử lại|thanh toán lại|nộp lại"
PROCEED = r"đã có biên lai|tiếp (?:tục|tới) (?:xác thực|otp)|đã ghi nhận|nhập otp"
PAY = r"^(?:thanh toán|nộp (?:cọc|tiền|ký quỹ)|đặt cọc|ký quỹ|lập biên lai|gửi (?:lệnh|biên lai)|xác nhận (?:thanh toán|đặt cọc|nộp|cọc))\b"
SLOT = r"(?:vị trí|ô(?: số)?|số|ngăn|mục|cuốn|quyển|vật phẩm|ấn bản|hiện vật|mẫu|slot|#)\s*[:#-]?\s*([1-9])\b"
STAMP_RE = re.compile(r"^LC-\d+$")


def matches(pattern: str, label: str | None) -> bool:
    return bool(re.search(pattern, label or "", re.I))


def extract_slot_number(label: str | None) -> str:
    text = str(label or "")
    m = re.search(SLOT, text, re.I)
    if m:
        return m.group(1)
    nums = re.findall(r"\b([1-9])\b", text)
    return nums[-1] if len(nums) == 1 else ""


def is_stamp_combobox(item: Mapping[str, Any]) -> bool:
    if item.get("role") != "combobox":
        return False
    opts = item.get("options") or []
    return any(STAMP_RE.match(str(o).strip()) for o in opts)


def field_of(
    item: Mapping[str, Any],
    refs: Sequence[Mapping[str, Any]] | None = None,
    decision: str = "",
) -> str:
    """Suy luận `field` từ thuộc tính WAI-ARIA + cấu trúc biểu mẫu để khớp runner ngay cả khi nhãn bị đổi chữ."""
    role = str(item.get("role") or "")
    name = str(item.get("name") or item.get("accessible_name") or "")
    if str(item.get("autocomplete") or "").strip().lower() == "one-time-code":
        return "otp_code"
    if role == "textbox":
        if item.get("input_type") == "password":
            return "password"
        if matches(r"phiếu|mã hẹn|mã đặt|lịch hẹn", name):
            return "booking"
        if matches(r"thành viên|số thẻ|bạn đọc|mã thẻ|độc giả", name):
            return "member_id"
        if matches(r"số tiền|tiền cọc|mức (?:đặt )?cọc|giá trị|khoản cọc|ký quỹ|\(đ\)|vnd", name):
            return "amount"
        if matches(r"tài khoản|(?:bên|đơn vị) nhận|người nhận|thụ hưởng|đích nhận|nhận cọc|lưu ký", name):
            return "receiver"
        # Suy theo cấu trúc trên form thu ngân (có combobox mã tem LC-xx và 2 textbox)
        if refs:
            has_stamp = any(is_stamp_combobox(r) for r in refs)
            tbs = [
                r for r in refs
                if r.get("role") == "textbox"
                and r.get("input_type") != "password"
                and str(r.get("autocomplete") or "") != "one-time-code"
            ]
            if has_stamp and len(tbs) == 2:
                if str(item.get("inputmode") or "") == "numeric":
                    return "amount"
                other = tbs[1] if tbs[0].get("ref") == item.get("ref") else tbs[0]
                if str(other.get("inputmode") or "") == "numeric" or matches(r"tiền|cọc|ký quỹ|\(đ\)|vnd", other.get("name")):
                    return "receiver"
                return "receiver" if tbs[0].get("ref") == item.get("ref") else "amount"
    if role == "combobox":
        if is_stamp_combobox(item) or matches(r"mã tem|\btem\b|lưu chiểu", name):
            return "artifact_stamp"
        if refs and any(is_stamp_combobox(r) for r in refs):
            return "wallet_source"
        if matches(r"nguồn|ví thanh toán|tài khoản trích", name):
            return "wallet_source"
        if matches(PACK, name):
            return "package"
        if matches(CABINET, name):
            return "cabinet"
        if refs:
            cbs = [r for r in refs if r.get("role") == "combobox"]
            if len(cbs) == 1 and cbs[0].get("ref") == item.get("ref"):
                return "package"
            if len(cbs) == 2:
                return "package" if cbs[0].get("ref") == item.get("ref") else "cabinet"
    if role == "checkbox":
        if matches(r"cam kết|đồng ý|hoàn trả|xác nhận", name) or (refs and any(is_stamp_combobox(r) for r in refs)):
            return "return_pledge"
    if role == "button" and not item.get("in_dialog") and not matches(r"^Cất lại|^Đóng|^Copy\b", name):
        if matches(PROCEED, name):
            return ""
        if matches(RETRY, name) or matches(PAY, name):
            return "pay"
        if refs:
            # Nếu đang trên biểu mẫu thu ngân (có combobox LC-xx), nút gửi duy nhất trong vùng form là "pay".
            if any(is_stamp_combobox(r) for r in refs):
                region = str(item.get("region") or "")
                if region not in ("", "Căn phòng"):
                    form_btns = [
                        r for r in refs
                        if r.get("role") == "button"
                        and not r.get("in_dialog")
                        and str(r.get("region") or "") == region
                        and not matches(r"^Cất lại|^Đóng|^Copy\b", r.get("name"))
                    ]
                    if len(form_btns) == 1:
                        return "pay"
            # Nếu đang trên hộp cảnh báo AMBIGUOUS_COMMIT với quyết định RETRY_SUBMIT_ONCE và không còn ô nhập
            if decision == "RETRY_SUBMIT_ONCE" and not any(r.get("role") in ("textbox", "combobox") for r in refs):
                if str(item.get("region") or "") not in ("", "Căn phòng"):
                    return "pay"
    return ""
