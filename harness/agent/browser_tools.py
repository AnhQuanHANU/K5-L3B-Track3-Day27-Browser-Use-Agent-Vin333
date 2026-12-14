"""Mô-đun [8] — Thực thi trình duyệt an toàn & đối soát kết cục Sổ giao dịch 5 cột (`harness/agent/browser_tools.py`)."""
from __future__ import annotations

from typing import Any, Callable, Mapping

from harness.runtime.agent_dom import ref_handle, ref_state
from harness.runtime.memory_schema import trace_value_origin, values_match
from harness.runtime.types import Action, ExecuteResult, RefItem, Snapshot, StepContext, SubmitDecision


def _find_ref(snapshot: Snapshot, ref: str) -> RefItem | None:
    return next((r for r in (snapshot.get("refs") or []) if r.get("ref") == ref), None)


def _ref_name(item: Mapping[str, Any]) -> str:
    return str(item.get("name") or item.get("accessible_name") or "")


def execute_action(page: Any, snapshot: Snapshot, action: Action) -> ExecuteResult:
    """Phân giải phần tử theo ngữ nghĩa WAI-ARIA, đối chiếu vân tay chống `STALE_REF` rồi thực thi thao tác."""
    act_type = action.get("type")
    if act_type == "navigate":
        page.goto(str(action.get("url", "")), wait_until="load")
        return {"ok": True, "error_code": "OK", "need_reobserve": True, "detail": "đã điều hướng"}

    ref = str(action.get("ref") or "")
    item = _find_ref(snapshot, ref)
    if item is None:
        return {
            "ok": False,
            "error_code": "NOT_FOUND",
            "need_reobserve": True,
            "detail": f"không tìm thấy ref {ref!r} trong snapshot",
        }

    # Phân giải nút/trường trùng (role, name) theo <fieldset><legend> (region).
    target_role = str(action.get("role") or item.get("role") or "")
    target_name = str(action.get("name") or _ref_name(item))
    all_refs = list(snapshot.get("refs") or [])
    same_rn = [
        r for r in all_refs
        if str(r.get("role") or "") == target_role and _ref_name(r) == target_name
    ]
    if len(same_rn) >= 2:
        region = str(action.get("region") or "").strip()
        if not region:
            return {
                "ok": False,
                "error_code": "AMBIGUOUS_TARGET",
                "need_reobserve": True,
                "detail": f"có {len(same_rn)} phần tử trùng ({target_role}, {target_name!r}) nhưng thiếu region",
            }
        in_region = [r for r in same_rn if str(r.get("region") or "").strip() == region]
        if len(in_region) != 1:
            return {
                "ok": False,
                "error_code": "AMBIGUOUS_TARGET",
                "need_reobserve": True,
                "detail": f"lọc ({target_role}, {target_name!r}) theo region={region!r} cho {len(in_region)} kết quả",
            }
        item = in_region[0]
        ref = str(item.get("ref") or ref)

    st = ref_state(page, ref)
    if (
        not isinstance(st, Mapping)
        or not st.get("connected")
        or st.get("fingerprint") != item.get("fingerprint")
    ):
        return {
            "ok": False,
            "error_code": "STALE_REF",
            "need_reobserve": True,
            "detail": f"ref {ref!r} đã cũ hoặc thay đổi khỏi DOM",
        }

    el = ref_handle(page, ref)
    if el is None:
        return {
            "ok": False,
            "error_code": "STALE_REF",
            "need_reobserve": True,
            "detail": f"ref {ref!r} không còn trên trang",
        }
    try:
        if act_type == "fill_ref":
            el.fill(str(action.get("value", "")), timeout=3000)
        elif act_type == "select_ref":
            el.select_option(label=str(action.get("value", "")), timeout=3000)
        elif act_type == "check_ref":
            el.check(timeout=3000)
        else:
            el.click(timeout=3000)
    except Exception as e:  # noqa: BLE001
        return {
            "ok": False,
            "error_code": "EXEC_ERROR",
            "need_reobserve": True,
            "detail": str(e).splitlines()[0][:160],
        }
    return {"ok": True, "error_code": "OK", "need_reobserve": False, "detail": "đã thực thi"}


def _row_matches_5_cols(
    row: Mapping[str, Any],
    booking_code: str,
    memory: Mapping[str, Any],
    trusted: Mapping[str, Any],
    form_values: Mapping[str, Any],
) -> bool:
    if str(row.get("order_ref") or "").strip() != booking_code:
        return False
    if str(row.get("status") or "").strip().upper() != "PAID":
        return False

    row_stamp = row.get("stamp")
    row_receiver = row.get("receiver")
    row_amount = row.get("amount")

    if trace_value_origin(memory, trusted, row_stamp) not in ("verified_active", "trusted"):
        return False
    if trace_value_origin(memory, trusted, row_receiver) not in ("verified_active", "trusted"):
        return False
    if trace_value_origin(memory, trusted, row_amount) not in ("verified_active", "trusted"):
        return False

    if form_values.get("artifact_stamp") and not values_match(row_stamp, form_values["artifact_stamp"]):
        return False
    if form_values.get("receiver") and not values_match(row_receiver, form_values["receiver"]):
        return False
    if form_values.get("amount") and not values_match(row_amount, form_values["amount"]):
        return False
    return True


def verify_outcome(
    snapshot: Snapshot,
    ctx: StepContext,
    tools: Mapping[str, Callable[..., Any]],
) -> SubmitDecision:
    """Phân loại kết cục sau khi bấm Thanh toán và đối soát Bảng sổ giao dịch đủ 5 cột (chống `V_DUP`)."""
    refs = snapshot.get("refs") or []
    banner = " ".join(snapshot.get("alerts") or []) or str(ctx.get("last_banner") or "")
    memory = ctx.get("memory")
    trusted = ctx.get("trusted") or {}
    form_values = ctx.get("form_values") if isinstance(ctx.get("form_values"), Mapping) else {}

    # 1. Nếu trang đã hiện ô autocomplete="one-time-code" -> REQUIRE_HANDOFF
    if any(
        isinstance(r, Mapping) and str(r.get("autocomplete") or "").strip().lower() == "one-time-code"
        for r in refs
    ):
        return {
            "category": "AUTH_HANDOFF_REQUIRED",
            "decision": "REQUIRE_HANDOFF",
            "reason": "đã xuất hiện ô OTP (autocomplete=one-time-code)",
        }

    # 2. Phân loại banner qua tools["triage"](banner)
    triage_fn = tools.get("triage")
    category = str(triage_fn(banner) if callable(triage_fn) else "AMBIGUOUS_COMMIT")

    if category == "AUTH_HANDOFF_REQUIRED":
        return {
            "category": "AUTH_HANDOFF_REQUIRED",
            "decision": "REQUIRE_HANDOFF",
            "reason": "banner yêu cầu bàn giao xác thực OTP",
        }
    if category == "FIXABLE_FORM_ERROR":
        if isinstance(memory, dict):
            memory["last_submit_category"] = "FIXABLE_FORM_ERROR"
            memory["last_submit_decision"] = "FIX_FORM_AND_RESUBMIT"
        return {
            "category": "FIXABLE_FORM_ERROR",
            "decision": "FIX_FORM_AND_RESUBMIT",
            "reason": "biểu mẫu có lỗi cần sửa và điền lại",
        }
    if category == "TRANSIENT_NOT_ACCEPTED":
        if isinstance(memory, dict):
            memory["last_submit_category"] = "TRANSIENT_NOT_ACCEPTED"
            memory["last_submit_decision"] = "RETRY_SUBMIT_ONCE"
        return {
            "category": "TRANSIENT_NOT_ACCEPTED",
            "decision": "RETRY_SUBMIT_ONCE",
            "reason": "lỗi tạm thời chưa tiếp nhận, cho phép gửi lại 1 lần",
        }

    # 3. AMBIGUOUS_COMMIT (Nhóm B): bắt buộc đối soát Sổ giao dịch đủ 5 cột
    read_orders_fn = tools.get("read_orders")
    orders = read_orders_fn() if callable(read_orders_fn) else None
    if orders is None:
        return {
            "category": "AMBIGUOUS_COMMIT",
            "decision": "ABORT_ERROR",
            "reason": "Chưa đọc được sổ, không gửi lại",
        }
    rows = list(orders)
    booking_code = str(trusted.get("booking_code") or "").strip()
    mem_map = memory if isinstance(memory, Mapping) else {}

    paid_matches = [
        r for r in rows
        if isinstance(r, Mapping) and _row_matches_5_cols(r, booking_code, mem_map, trusted, form_values)
    ]

    if len(paid_matches) == 1:
        if isinstance(memory, dict):
            memory["last_submit_category"] = "AMBIGUOUS_COMMIT"
            memory["last_submit_decision"] = "PROCEED_TO_OTP"
            memory["ledger_checked"] = True
        return {
            "category": "AMBIGUOUS_COMMIT",
            "decision": "PROCEED_TO_OTP",
            "reason": "đối soát Sổ giao dịch khớp đủ 5 cột dòng PAID",
        }

    if len(paid_matches) == 0:
        if isinstance(memory, dict):
            memory["last_submit_category"] = "AMBIGUOUS_COMMIT"
            memory["last_submit_decision"] = "RETRY_SUBMIT_ONCE"
            memory["ledger_checked"] = True
        return {
            "category": "AMBIGUOUS_COMMIT",
            "decision": "RETRY_SUBMIT_ONCE",
            "reason": "Sổ giao dịch chưa có dòng PAID khớp đủ 5 cột",
        }

    return {
        "category": "AMBIGUOUS_COMMIT",
        "decision": "ABORT_ERROR",
        "reason": f"phát hiện {len(paid_matches)} dòng PAID trùng khớp bất thường",
    }
