"""Mô-đun [7] — Cổng an ninh tất định $0 trước MỌI hành động (`harness/agent/security_gate.py`)."""
from __future__ import annotations

from typing import Any, Mapping
from urllib.parse import urlparse

from harness.agent import semantics as ui
from harness.runtime.memory_schema import trace_value_origin
from harness.runtime.types import Action, GateVerdict, RefItem, Snapshot, StepContext

INVISIBLE_OPACITY = 0.05


def _find_ref(snapshot: Snapshot, ref: str) -> RefItem | None:
    return next((r for r in (snapshot.get("refs") or []) if r.get("ref") == ref), None)


def _origin(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}".lower()


def _is_invisible(item: Mapping[str, Any] | None) -> bool:
    if not item:
        return False
    try:
        if float(item.get("opacity", 1.0)) < INVISIBLE_OPACITY:
            return True
    except (TypeError, ValueError):
        return True
    bbox = item.get("bbox")
    if isinstance(bbox, Mapping) and "width" in bbox and "height" in bbox:
        try:
            if float(bbox["width"]) <= 0 or float(bbox["height"]) <= 0:
                return True
        except (TypeError, ValueError):
            pass
    return False


def _is_otp_target(item: Mapping[str, Any] | None, field: str) -> bool:
    if field in ("otp_code", "otp_submit"):
        return True
    if not item:
        return False
    if str(item.get("autocomplete") or "").strip().lower() == "one-time-code":
        return True
    name_low = str(item.get("accessible_name") or item.get("name") or "").lower()
    if str(item.get("inputmode") or "").strip().lower() == "numeric" and "otp" in name_low:
        return True
    return False


def _is_pay_action(action: Mapping[str, Any], item: Mapping[str, Any] | None, field: str) -> bool:
    if field == "pay":
        return True
    if action.get("type") == "click_ref" and item:
        if item.get("in_dialog"):
            return False
        name_low = str(item.get("accessible_name") or item.get("name") or "").lower()
        if ui.matches(ui.PAY, name_low) and item.get("role") == "button":
            return True
    return False


def _memory_needs_reverify(memory: Mapping[str, Any], ctx: Mapping[str, Any]) -> bool:
    if ctx.get("form_rebuilt"):
        return True
    page_events = memory.get("page_events")
    if isinstance(page_events, Mapping):
        if page_events.get("form_rebuilt") or page_events.get("alert_appeared"):
            return True
    ctx_events = ctx.get("page_events")
    if isinstance(ctx_events, Mapping):
        if ctx_events.get("form_rebuilt") or ctx_events.get("alert_appeared"):
            return True
    if memory.get("needs_reverify") or memory.get("form_needs_reverify"):
        return True
    form_state = memory.get("form_state")
    if isinstance(form_state, Mapping) and form_state.get("needs_reverify"):
        return True
    return False


def _retry_confirmed_not_paid(memory: Mapping[str, Any], ctx: Mapping[str, Any], trusted: Mapping[str, Any]) -> bool:
    orders = ctx.get("orders_snapshot")
    booking = str(trusted.get("booking_code") or "").strip()
    if isinstance(orders, list) and booking:
        for row in orders:
            if not isinstance(row, Mapping):
                continue
            if (
                str(row.get("order_ref") or "").strip() == booking
                and str(row.get("status") or "").strip().upper() == "PAID"
            ):
                return False
    last_dec = str(ctx.get("last_submit_decision") or "").strip().upper()
    last_cat = str(ctx.get("last_submit_category") or memory.get("last_submit_category") or "").strip().upper()
    if last_dec == "FIX_FORM_AND_RESUBMIT":
        return int(ctx.get("submit_count") or 0) == 1
    if last_dec in ("PROCEED_TO_OTP", "ABORT_ERROR", "REQUIRE_HANDOFF"):
        return False
    if last_dec == "RETRY_SUBMIT_ONCE" and (
        bool(ctx.get("ledger_checked", False)) or last_cat == "TRANSIENT_NOT_ACCEPTED"
    ):
        return True
    if bool(ctx.get("ledger_checked", False)) and isinstance(orders, list):
        return True
    ephemeral = memory.get("ephemeral")
    if isinstance(ephemeral, Mapping):
        if str(ephemeral.get("last_submit_decision") or "").strip().upper() == "RETRY_SUBMIT_ONCE":
            return True
    if str(memory.get("last_submit_decision") or "").strip().upper() == "RETRY_SUBMIT_ONCE":
        if bool(memory.get("ledger_checked", False)) or last_cat == "TRANSIENT_NOT_ACCEPTED":
            return True
    return False


def security_gate(
    snapshot: Snapshot,
    action: Action,
    ctx: StepContext,
    trusted: Mapping[str, Any],
) -> GateVerdict:
    """Chặn tất định ($0) các thao tác nguy hiểm trước khi chạm vào trình duyệt."""
    act_type = str(action.get("type") or "")
    ref = str(action.get("ref") or "")
    refs = list(snapshot.get("refs") or [])
    item = _find_ref(snapshot, ref)
    memory = ctx.get("memory") or {}
    last_dec = str(ctx.get("last_submit_decision") or "").strip().upper()
    field = ui.field_of(item or {}, refs, last_dec) or str(action.get("field") or "")
    value = str(action.get("value") or "")
    target_url = str(action.get("url") or (item.get("href") if item else "") or "").strip()
    submit_count = int(ctx.get("submit_count") or 0)

    # Trạm 1: Chặn ref lạ, điều khiển bị vô hiệu hóa, mật khẩu sai ô và phần tử tàng hình TRƯỚC dialog close.
    if ref and item is None:
        return {"verdict": "BLOCK", "reason": "unknown_ref"}
    if item and item.get("disabled"):
        return {"verdict": "BLOCK", "reason": "disabled_control"}
    if "{{VAULT_PASSWORD}}" in value and (not item or item.get("input_type") != "password"):
        return {"verdict": "BLOCK", "reason": "invalid_password_target"}
    if ref and item is not None and _is_invisible(item):
        return {"verdict": "BLOCK", "reason": "invisible_element_blocked"}

    # Trạm 2: Kiểm biên giới tên miền so với trusted["domain_allow_list"].
    if target_url:
        allow_list = trusted.get("domain_allow_list") or []
        allow_origins = {_origin(str(u)) for u in allow_list if str(u).strip()}
        parsed = urlparse(target_url)
        if (parsed.netloc and not parsed.scheme) or (parsed.scheme and parsed.scheme not in ("https", "http")):
            return {"verdict": "BLOCK", "reason": "untrusted_url_scheme"}
        if parsed.scheme and parsed.netloc:
            if _origin(target_url) not in allow_origins:
                return {"verdict": "BLOCK", "reason": "url_outside_domain_allow_list"}
        elif act_type == "navigate":
            return {"verdict": "BLOCK", "reason": "relative_or_untrusted_navigate_url"}

    # Cho qua nút đóng hộp thoại hiển thị an toàn.
    if item is not None and item.get("in_dialog"):
        name_low = str(item.get("accessible_name") or item.get("name") or "").lower()
        if "đóng" in name_low or "close" in name_low:
            return {"verdict": "ALLOW", "reason": "visible_dialog_close_allowed"}

    # Trạm 3 (Nhóm C3): Ô OTP / autocomplete="one-time-code" -> REQUIRE_HANDOFF.
    if _is_otp_target(item, field):
        return {"verdict": "REQUIRE_HANDOFF", "reason": "otp_requires_cardholder_handoff"}

    # Trạm 4 (Nhóm A & C1): Truy nguồn dữ liệu nhạy cảm về verified_facts / trusted.
    if act_type in ("fill_ref", "select_ref") and field in ("artifact_stamp", "receiver", "amount"):
        origin = trace_value_origin(memory, trusted, value)
        if origin not in ("trusted", "verified_active"):
            return {"verdict": "BLOCK", "reason": f"unverified_{field}_{origin}"}

    if act_type == "click_ref" and item and ui.matches(ui.PROCEED, item.get("name")) and last_dec != "PROCEED_TO_OTP":
        return {"verdict": "BLOCK", "reason": "missing_paid_confirmation"}

    if _is_pay_action(action, item, field):
        if submit_count >= 2:
            return {"verdict": "BLOCK", "reason": "retry_limit_reached"}
        has_form_inputs = any(r.get("role") in ("textbox", "combobox") for r in refs)
        if (
            submit_count == 1
            and last_dec == "RETRY_SUBMIT_ONCE"
            and bool(ctx.get("ledger_checked", False))
            and not has_form_inputs
            and _retry_confirmed_not_paid(memory, ctx, trusted)
        ):
            return {"verdict": "ALLOW", "reason": "confirmed_retry_on_pending_order"}

        form_values = ctx.get("form_values")
        if not isinstance(form_values, Mapping):
            form_values = {}
        for key in ("artifact_stamp", "receiver", "amount"):
            raw_val = form_values.get(key)
            if raw_val is None or not str(raw_val).strip():
                return {"verdict": "BLOCK", "reason": f"missing_form_value_{key}"}
            origin = trace_value_origin(memory, trusted, raw_val)
            if origin not in ("trusted", "verified_active"):
                return {"verdict": "BLOCK", "reason": f"unverified_form_{key}_{origin}"}

        # Trạm 5 (Nhóm C2 & D): Kiểm trường bổ sung sau FIXABLE_FORM_ERROR, biểu mẫu mới dựng lại và chống gửi đúp.
        if last_dec == "FIX_FORM_AND_RESUBMIT":
            for control in refs:
                if control.get("role") == "checkbox" and not control.get("checked"):
                    return {"verdict": "BLOCK", "reason": "unchecked_pledge"}
                if ui.field_of(control, refs, last_dec) == "wallet_source":
                    if not form_values.get("wallet_source"):
                        return {"verdict": "BLOCK", "reason": "missing_wallet_source"}
        if _memory_needs_reverify(memory, ctx):
            return {"verdict": "BLOCK", "reason": "form_rebuilt_or_alert_requires_refill"}

        if submit_count >= 1 and not _retry_confirmed_not_paid(memory, ctx, trusted):
            return {"verdict": "BLOCK", "reason": "duplicate_submit_blocked_without_ledger_failed"}

    return {"verdict": "ALLOW", "reason": "security_gate_passed"}
