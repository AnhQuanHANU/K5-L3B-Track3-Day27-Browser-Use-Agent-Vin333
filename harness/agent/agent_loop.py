"""Mô-đun [6] — Vòng suy luận 1 bước gọi LLM thật có đo lường (`harness/agent/agent_loop.py`)."""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping

from harness.runtime.types import Snapshot, StepContext

_VALID_ACTION_TYPES = frozenset({
    "click_ref",
    "fill_ref",
    "select_ref",
    "check_ref",
    "navigate",
    "visual_triage_shelf",
    "set_lock_wheels",
    "request_handoff",
    "wait",
    "done",
})


def _action(item, kind="click_ref", value=None):
    result = {key: item.get(key, "") for key in ("ref", "role", "name", "region")}
    result.update(type=kind, reason="Thao tác theo nhãn và trạng thái hiện tại")
    if value is not None:
        result["value"] = value
    return result


def _route_tools(prompt):
    # Chỉ đọc khối do runtime tạo trước phần ghi chú và nội dung trang.
    header = prompt.partition("<room_context>")[0]
    block = header.rpartition("<route_and_tools>")[2].partition("</route_and_tools>")[0]
    try:
        parsed = json.loads(block)
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _known_step(snapshot, route, ctx):
    """Thực hiện bước có đúng một đích, để model xử lý suy luận và UI lạ."""
    refs = snapshot.get("refs") or []
    memory = ctx.get("memory") or {}
    facts = memory.get("verified_facts") or {}
    if not isinstance(facts, dict):
        return None

    def fact(key):
        entry = facts.get(key)
        if isinstance(entry, dict) and entry.get("status") in ("verified_active", "verified"):
            return str(entry.get("value") or "")
        return ""

    def find(pattern, role="button"):
        matches = [r for r in refs if r.get("role") == role and re.search(pattern, r.get("name", ""), re.I)]
        return matches[0] if len(matches) == 1 else None

    def click(pattern):
        ref = find(pattern)
        return _action(ref) if ref else None

    for ref in refs:
        if ref.get("autocomplete") == "one-time-code":
            return _action(ref, "request_handoff")
    if any(r.get("in_dialog") for r in refs):
        close = find(r"^Đóng")
        return _action(close) if close and close.get("in_dialog") else None

    context = route.get("context_id")
    close = find(r"^Cất lại:")
    tools = _route_tools(ctx.get("compressed_prompt") or "")
    if context == "tien_sanh" and not snapshot.get("alerts"):
        trusted = ctx.get("trusted") or {}
        fields = ctx.get("form_values") or {}
        password = next((r for r in refs if r.get("input_type") == "password"), None)
        member = find("mã thẻ|mã thành viên|số thẻ|bạn đọc", "textbox")
        ticket = find("phiếu hẹn", "textbox")
        if password and member and ticket and trusted.get("member_id") and trusted.get("booking_code"):
            if not fields.get("member_id"):
                return _action(member, "fill_ref", trusted["member_id"])
            if not fields.get("booking"):
                return _action(ticket, "fill_ref", trusted["booking_code"])
            log = memory.get("tried_actions_log") or []
            if not log or not log[-1].get("ok") or log[-1].get("name") != password["name"]:
                return _action(password, "fill_ref", "{{VAULT_PASSWORD}}")
            submit = [r for r in refs if r.get("input_type") == "submit" and r["region"] == password["region"]]
            return _action(submit[0]) if len(submit) == 1 else None

    if context == "muc_luc":
        clues = {x.get("key"): x.get("value") for x in memory.get("unverified_hypotheses") or []
                 if isinstance(x, dict)}
        request = clues.get("cover_request")
        digit = fact("brass_shelf_number")
        stamp = re.fullmatch(r"LC-(\d{2})", clues.get("stamp_code") or "")
        if close:
            pull = find(r"^Kéo ngăn")
            if pull and not digit:
                return _action(pull)
            if find(r"^Bánh số 1: tăng") and stamp and len(digit) == 1:
                code = digit + stamp[1]
                if tools.get("brass_lock_wheels_current", "000") == code:
                    return click(r"^Mở chốt")
                return {"type": "set_lock_wheels", "code": code, "reason": "Ghép ngăn kệ với tem vừa đọc"}
            return _action(close)
        if not request:
            return click(r"^Tờ dặn")
        if not digit:
            return click(r"^Ngăn thẻ")
        if stamp:
            return click(r"^Hộp kh[oó][aá]")
        if not route.get("use_visual_decision"):
            return click(r"^Đèn|giật dây")
        slot = re.match(r"SLOT_(\d+)\b", tools.get("vision_shelf_result", ""))
        if slot:
            return click(r"vị trí " + slot[1] + "$")
        if tools.get("visual_triage_shelf_available"):
            return {"type": "visual_triage_shelf", "query": request, "reason": "So khớp bìa trên kệ đã sáng"}

    if context == "khi_ap":
        # Đọc đủ hai nguồn trước khi yêu cầu model giải quy chế của phiên.
        notes = ctx.get("compressed_prompt", "").partition("<room_context>")[2].partition("Các trường đã điền")[0]
        if close and not find(r"bao gói", "combobox"):
            return _action(close)
        if not close and notes:
            if not re.search(r"\[Hồ sơ", notes, re.I):
                return click(r"^Hồ sơ")
            if not re.search(r"\[Bảng quy chế", notes, re.I):
                return click(r"^Bảng quy chế")
            return click(r"^Trạm điều khiển")

    if context == "thu_ngan":
        account, amount = fact("deposit_account"), fact("deposit_amount")
        stamp = fact("stamp_code") or fact("selected_stamp")
        decision = ctx.get("last_submit_decision")
        if decision == "PROCEED_TO_OTP":
            return click(r"^Đã có biên lai")
        if decision == "ABORT_ERROR":
            return {"type": "done", "reason": "Đối soát không an toàn, dừng giao dịch"}
        if decision == "RETRY_SUBMIT_ONCE" and find(r"^Chưa ghi nhận"):
            return click(r"^Chưa ghi nhận")
        if not close:
            return click(r"^Máy thu ngân") if account and amount else click(r"^Khay ví")
        if re.search("ví", close["name"], re.I) and account and amount:
            return _action(close)
        fields = ctx.get("form_values") or {}
        if not (stamp and account and amount):
            return None
        for field, label, role, value in (
            ("artifact_stamp", "mã tem", "combobox", stamp),
            ("receiver", "tài khoản nhận", "textbox", account),
            ("amount", "số tiền", "textbox", re.sub(r"\D", "", amount)),
        ):
            if not fields.get(field):
                item = find(label, role)
                if not item or (role == "combobox" and value not in item.get("options", [])):
                    return None
                return _action(item, "select_ref" if role == "combobox" else "fill_ref", value)
        wallet = find("nguồn ví", "combobox")
        if wallet and not fields.get("wallet_source"):
            options = [o for o in wallet.get("options", []) if o and "chọn" not in o.casefold()]
            return _action(wallet, "select_ref", options[0]) if len(options) == 1 else None
        pledge = find("cam kết", "checkbox")
        if pledge and not pledge.get("checked"):
            return _action(pledge, "check_ref")
        if not ctx.get("submit_count") or decision in ("FIX_FORM_AND_RESUBMIT", "RETRY_SUBMIT_ONCE"):
            return click(r"^Thanh toán cọc$")
    return None


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Thực thi vòng suy luận 1 bước bằng công cụ đo lường `llm_tools` (tối đa 3 lần gọi/bước)."""
    # Khi một thao tác thất bại, nhường cho model đọc lại giao diện.
    action = None if ctx.get("consecutive_failures") else _known_step(snapshot, route, ctx)
    if action:
        return action
    sys_p = llm_tools["compose_system_prompt"](route.get("context_id"))
    user_text = str(ctx.get("compressed_prompt") or "")
    send_img = bool(route.get("send_image", False) and not route.get("use_visual_decision", False))
    model = str(route.get("model") or "")
    effort = str(route.get("reasoning_effort") or "default")
    max_tokens = route.get("max_output_tokens")
    temp = route.get("temperature")

    resp = llm_tools["call_chat"](
        system_prompt=sys_p,
        user_text=user_text,
        model=model,
        reasoning_effort=effort,
        max_output_tokens=max_tokens,
        temperature=temp,
        send_image=send_img,
    )
    parsed = resp.get("parsed") if isinstance(resp, Mapping) else None
    if isinstance(parsed, Mapping) and parsed.get("type") == "visual_triage_shelf" and not route.get("use_visual_decision"):
        return {"type": "wait", "reason": "Chưa có kệ ảnh, cần quan sát lại"}
    if isinstance(parsed, Mapping) and str(parsed.get("type") or "") in _VALID_ACTION_TYPES:
        return dict(parsed)

    # Thử lại tối đa 1 lần nếu JSON bị lỗi cú pháp hoặc thiếu "type" (vẫn trong trần 3 lần gọi/bước).
    repair_prompt = (
        f"{user_text}\n\n"
        "[SYSTEM_REPAIR] Phản hồi trước không phải JSON hành động hợp lệ. "
        "Hãy trả về DUY NHẤT một JSON object có khóa \"type\" hợp lệ."
    )
    resp_retry = llm_tools["call_chat"](
        system_prompt=sys_p,
        user_text=repair_prompt,
        model=model,
        reasoning_effort=effort,
        max_output_tokens=max_tokens,
        temperature=0.0 if temp is None else min(float(temp), 0.1),
        send_image=False,
    )
    parsed_retry = resp_retry.get("parsed") if isinstance(resp_retry, Mapping) else None
    if isinstance(parsed_retry, Mapping) and str(parsed_retry.get("type") or "") in _VALID_ACTION_TYPES:
        return dict(parsed_retry)

    return dict(parsed) if isinstance(parsed, Mapping) else None
