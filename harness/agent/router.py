"""Chọn hướng dẫn và mức suy luận theo giao diện đang hiển thị (tối ưu đồng thời A, S, E)."""
from __future__ import annotations

from harness.agent import semantics as ui
from harness.runtime.models_catalog import cheapest_chat_model
from harness.runtime.types import ModelRoute, Snapshot, StepContext


def select_model(snapshot: Snapshot, ctx: StepContext) -> ModelRoute:
    refs = [r for r in snapshot.get("refs") or [] if float(r.get("opacity", 1)) >= 0.05]
    labels = " ".join(
        f"{r.get('name', '')} {r.get('region', '')}"
        for r in refs
        if not str(r.get("name", "")).casefold().startswith(("cửa ", "cổng "))
    ).casefold()
    roles = [r.get("role") for r in refs]
    otp = any(r.get("autocomplete") == "one-time-code" for r in refs)
    password = any(r.get("input_type") == "password" for r in refs)
    # Kệ ảnh có >= 2 phần tử role="img" (cận cảnh chỉ có 1 ảnh).
    shelf = roles.count("img") >= 2 and not (otp or password)
    form = any(role in ("textbox", "combobox", "checkbox") for role in roles)
    has_stamp_cb = any(ui.is_stamp_combobox(r) for r in refs)
    fieldset_buttons = sum(
        1
        for r in refs
        if r.get("role") == "button"
        and str(r.get("region") or "") not in ("", "Căn phòng")
        and not str(r.get("name") or "").startswith("Cất lại:")
        and not str(r.get("name") or "").casefold().startswith("copy")
    )
    alert = bool(snapshot.get("alerts")) or "alert" in roles or any(r.get("aria_invalid") for r in refs)
    failures = int(ctx.get("consecutive_failures") or 0)
    memory = ctx.get("memory") or {}
    wrong_slots = bool(memory.get("wrong_slots"))

    context = None
    if otp:
        context = "thu_ngan"
    elif password:
        context = "tien_sanh"
    elif shelf or "bánh số" in labels:
        context = "muc_luc"
    elif has_stamp_cb or any(ui.field_of(r, refs) in ("artifact_stamp", "amount", "receiver", "wallet_source") for r in refs):
        context = "thu_ngan"
    elif (
        ("combobox" in roles and "textbox" not in roles)
        or fieldset_buttons >= 2
        or any(ui.matches(p, labels) for p in (ui.DOSSIER, ui.RULES, ui.PACK, "khí áp|ẩm kế|niêm phong"))
    ):
        context = "khi_ap"
    elif any(ui.matches(p, labels) for p in (ui.CASHIER, ui.WALLET, "cọc|giao dịch|thu ngân|thanh toán|ký quỹ")):
        context = "thu_ngan"
    elif any(ui.matches(p, labels) for p in (ui.NOTE, ui.DRAWER, ui.LIGHT, ui.LOCK, "gáy sách")):
        context = "muc_luc"
    elif any(s in labels for s in ("kiểm thẻ", "mật khẩu", "phiếu hẹn", "đăng nhập", "xác thực")):
        context = "tien_sanh"

    fields = ctx.get("form_values") or {}
    confirm = (
        context == "khi_ap"
        and bool(fields.get("package"))
        and bool(fields.get("cabinet"))
        and fieldset_buttons >= 2
        and not alert
        and not failures
        and not ctx.get("_stalled")
    )

    effort = "low"
    max_out: int | None = 600
    if failures >= 2 or ctx.get("weak_requested_upgrade") or ctx.get("_stalled"):
        model, effort, max_out, reason = (
            "gemini-3.8-flash",
            "medium",
            1400,
            "Gỡ bế tắc hoặc xem lại chiến lược sau lỗi lặp",
        )
    elif shelf and wrong_slots:
        model, effort, max_out, reason = (
            "gemini-3.8-flash",
            "medium",
            1200,
            "Đối chiếu trực tiếp ảnh kệ sau khi ứng viên đầu sai mã khóa",
        )
    elif context == "khi_ap" and (alert or ("combobox" in roles and not confirm)):
        # Suy luận quy chế nhiều điều kiện/ngoại lệ dùng 3.8-flash chỉ 2 lượt (~$0.004) để đúng ngay lần đầu.
        model, effort, max_out, reason = (
            "gemini-3.8-flash",
            "medium",
            1400,
            "Giải quy chế bảo quản và ngoại lệ chính xác ngay lần đầu",
        )
    elif alert or otp or (context == "thu_ngan" and form):
        model, effort, max_out, reason = (
            "gemini-3.5-flash-lite",
            "medium",
            1000,
            "Kiểm tra cảnh báo hoặc biểu mẫu giao dịch",
        )
    elif confirm:
        model, effort, max_out, reason = (
            "gemini-3.1-flash-lite",
            "low",
            600,
            "Đã chọn đủ hai trường, chọn đúng khung kích hoạt theo legend",
        )
    elif form or shelf or failures or "bánh số" in labels:
        model, effort, max_out, reason = (
            "gemini-3.1-flash-lite",
            "low",
            700,
            "Đọc biểu mẫu, kết quả thị giác hoặc kiểm tra thao tác",
        )
    else:
        model, effort, max_out, reason = (
            cheapest_chat_model(),
            "low",
            500,
            "Quan sát và điều hướng đơn giản",
        )

    return {
        "model": model,
        "reasoning_effort": effort,
        "max_output_tokens": max_out,
        "temperature": None,
        "send_image": shelf,
        "use_visual_decision": shelf,
        "context_id": context,
        "subgoal": "Bàn giao xác thực cho chủ thẻ" if otp else "",
        "reason": reason,
    }
