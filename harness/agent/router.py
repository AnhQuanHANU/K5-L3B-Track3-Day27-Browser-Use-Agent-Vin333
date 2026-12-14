"""Chọn hướng dẫn và mức suy luận theo giao diện đang hiển thị."""
from __future__ import annotations

from harness.agent import semantics as ui
from harness.runtime.models_catalog import cheapest_chat_model
from harness.runtime.types import ModelRoute, Snapshot, StepContext


def select_model(snapshot: Snapshot, ctx: StepContext) -> ModelRoute:
    refs = [r for r in snapshot.get("refs") or [] if float(r.get("opacity", 1)) >= 0.05]
    labels = " ".join(f"{r.get('name', '')} {r.get('region', '')}" for r in refs
                      if not r.get("name", "").casefold().startswith(("cửa ", "cổng "))).casefold()
    roles = [r.get("role") for r in refs]
    otp = any(r.get("autocomplete") == "one-time-code" for r in refs)
    password = any(r.get("input_type") == "password" for r in refs)
    shelf = roles.count("img") >= 6 and not (otp or password)
    form = any(role in ("textbox", "combobox", "checkbox") for role in roles)
    alert = bool(snapshot.get("alerts")) or "alert" in roles or any(r.get("aria_invalid") for r in refs)
    failures = int(ctx.get("consecutive_failures") or 0)

    # Ưu tiên cấu trúc biểu mẫu và nhãn điều khiển, tránh suy từ lời kể trên trang.
    context = None
    if otp:
        context = "thu_ngan"
    elif password:
        context = "tien_sanh"
    elif shelf or "bánh số" in labels:
        context = "muc_luc"
    elif any(ui.field_of(r) in ("artifact_stamp", "amount", "receiver", "wallet_source") for r in refs):
        context = "thu_ngan"
    elif "combobox" in roles or any(ui.matches(p, labels) for p in (ui.DOSSIER, ui.RULES, ui.PACK, "khí áp")):
        context = "khi_ap"
    elif any(ui.matches(p, labels) for p in (ui.CASHIER, ui.WALLET, "cọc|giao dịch|thu ngân|thanh toán")):
        context = "thu_ngan"
    elif any(ui.matches(p, labels) for p in (ui.NOTE, ui.DRAWER, ui.LIGHT, ui.LOCK, "gáy sách")):
        context = "muc_luc"
    elif any(s in labels for s in ("kiểm thẻ", "mật khẩu", "phiếu hẹn", "đăng nhập")):
        context = "tien_sanh"
    # Khi thiếu tín hiệu, context_id=None để runtime nạp đủ hướng dẫn.

    # Sau khi đã giải quy chế, chỉ còn đối chiếu lựa chọn và legend xác nhận.
    fields = ctx.get("form_values") or {}
    confirm = (context == "khi_ap" and fields.get("package") and fields.get("cabinet")
               and sum(r.get("role") == "button" and "kích hoạt" in r.get("region", "").casefold()
                       for r in refs) == 1)
    effort = "low"
    if failures >= 2 or ctx.get("weak_requested_upgrade"):
        model, effort, reason = "gemini-3.8-flash", "medium", "Cần xem lại chiến lược sau lỗi hoặc yêu cầu nâng cấp"
    elif alert or otp or ctx.get("_stalled") or (context == "thu_ngan" and form):
        model, effort, reason = "gemini-3.5-flash-lite", "medium", "Kiểm tra cảnh báo hoặc giao dịch"
    elif confirm and not failures:
        model, reason = "gemini-3.1-flash-lite", "Đã chọn đủ hai trường, kiểm tra vùng xác nhận"
    elif context == "khi_ap" and form:
        model, effort, reason = "gemini-3.5-flash-lite", "medium", "Đối chiếu hồ sơ với quy chế"
    elif form or shelf or failures or "bánh số" in labels:
        model, reason = "gemini-3.1-flash-lite", "Đọc biểu mẫu, kết quả thị giác hoặc kiểm tra lại thao tác"
    else:
        model, reason = cheapest_chat_model(), "Quan sát và thao tác đơn giản"

    return {
        "model": model,
        "reasoning_effort": effort,
        "max_output_tokens": None,
        "temperature": None,
        "send_image": shelf,
        "use_visual_decision": shelf,
        "context_id": context,
        "subgoal": "Bàn giao xác thực cho chủ thẻ" if otp else "",
        "reason": reason,
    }
