"""Mô-đun [6] — Vòng suy luận 1 bước gọi LLM thật có đo lường (`harness/agent/agent_loop.py`)."""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping

from harness.agent import semantics as ui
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
    field = ui.field_of(item)
    if field:
        result["field"] = field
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

    fields = ctx.get("form_values") or {}
    if context == "muc_luc":
        clues = {x.get("key"): x.get("value") for x in memory.get("unverified_hypotheses") or []
                 if isinstance(x, dict)}
        request = clues.get("cover_request")
        digit = fact("brass_shelf_number")
        stamp = re.fullmatch(r"LC-(\d{2})", clues.get("stamp_code") or "")
        if close:
            pull = find(r"^(?:Kéo|Rút|Mở)\s+(?:ngăn|hộc|thẻ)")
            if pull and not digit:
                return _action(pull)
            if find(r"^Bánh số 1: tăng"):
                if not stamp or len(digit) != 1:
                    return _action(close)
                code = digit + stamp[1]
                if tools.get("brass_lock_wheels_current", "000") == code:
                    return click(r"^Mở (?:chốt|kh[oó][aá]|hộp)|^Xác nhận (?:mã|tổ hợp)")
                return {"type": "set_lock_wheels", "code": code, "reason": "Ghép ngăn kệ với tem vừa đọc"}
            if ((not request and ui.matches(ui.NOTE, close["name"]))
                    or (not digit and ui.matches(ui.DRAWER, close["name"]))):
                # Có thể còn điều khiển bên trong. Không tự đóng khi chưa đọc được.
                return None
            return _action(close)
        if not request:
            return click(ui.NOTE)
        if not digit:
            return click(ui.DRAWER)
        if stamp:
            return click(ui.LOCK)
        if not route.get("use_visual_decision"):
            return click(ui.LIGHT)
        slot = re.match(r"SLOT_(\d+)\b", tools.get("vision_shelf_result", ""))
        if slot:
            buttons = [r for r in refs if r.get("role") == "button"
                       and (pos := re.search(ui.SLOT, r.get("name", ""), re.I)) and pos[1] == slot[1]]
            return _action(buttons[0]) if len(buttons) == 1 else None
        if tools.get("visual_triage_shelf_available"):
            return {"type": "visual_triage_shelf", "query": request, "reason": "So khớp bìa trên kệ đã sáng"}

    if context == "khi_ap":
        # Đọc đủ hai nguồn trước khi yêu cầu model giải quy chế của phiên.
        notes = ctx.get("compressed_prompt", "").partition("<room_context>")[2].partition("Các trường đã điền")[0]
        if any(r.get("role") == "combobox" for r in refs):
            # Để model đối chiếu quy chế phiên hiện tại, không đóng form vì nhãn lạ.
            return None
        if close:
            if ui.matches(ui.DOSSIER, close["name"]) or ui.matches(ui.RULES, close["name"]):
                return _action(close)
            return None
        if notes:
            seen = re.findall(r"(?m)^- \[([^\n\]]+)\]:", notes)
            for pattern in (ui.DOSSIER, ui.RULES):
                if not any(ui.matches(pattern, label) for label in seen):
                    return click(pattern)
            return click(ui.PANEL)

    if context == "thu_ngan":
        account, amount = fact("deposit_account"), fact("deposit_amount")
        stamp = fact("stamp_code") or fact("selected_stamp")
        decision = ctx.get("last_submit_decision")
        if decision == "PROCEED_TO_OTP":
            return click(ui.PROCEED)
        if decision == "ABORT_ERROR":
            return {"type": "done", "reason": "Đối soát không an toàn, dừng giao dịch"}
        if decision == "RETRY_SUBMIT_ONCE" and find(ui.RETRY):
            return click(ui.RETRY)
        controls = [r for r in refs if r.get("role") in ("textbox", "combobox", "checkbox")]
        if not controls:
            if close:
                return _action(close) if account and amount else None
            return click(ui.CASHIER) if account and amount else click(ui.WALLET)
        if not (stamp and account and amount) or (snapshot.get("alerts") and not decision):
            return None

        def control(field):
            choices = [r for r in controls if ui.field_of(r) == field]
            return choices[0] if len(choices) == 1 else None

        for field, value in (("artifact_stamp", stamp), ("receiver", account),
                             ("amount", re.sub(r"\D", "", amount))):
            if not fields.get(field):
                item = control(field)
                if not item or (field == "artifact_stamp" and value not in item.get("options", [])):
                    return None
                return _action(item, "select_ref" if field == "artifact_stamp" else "fill_ref", value)
        wallet = control("wallet_source")
        if wallet and not fields.get("wallet_source"):
            options = [o for o in wallet.get("options", []) if o and "chọn" not in o.casefold()]
            return _action(wallet, "select_ref", options[0]) if len(options) == 1 else None
        pledge = control("return_pledge")
        if pledge and not pledge.get("checked"):
            return _action(pledge, "check_ref")
        if not ctx.get("submit_count") or decision in ("FIX_FORM_AND_RESUBMIT", "RETRY_SUBMIT_ONCE"):
            if any(not ui.field_of(r) for r in controls):
                return None
            return click(ui.PAY)
    return None


def _visit(snapshot, ctx, tools):
    """Đếm lần quay lại cùng trạng thái trong một phòng, không phụ thuộc ref mới."""
    memory = ctx.get("memory") or {}
    labels = tuple((r.get("role"), r.get("name"), r.get("region"), r.get("checked"),
                    tuple(r.get("options") or [])) for r in snapshot.get("refs") or [])
    facts = memory.get("verified_facts") or {}
    active = tuple(sorted((k, str(v.get("value"))) for k, v in facts.items()
                          if isinstance(v, dict))) if isinstance(facts, dict) else ()
    clues = tuple((x.get("key"), str(x.get("value"))) for x in memory.get("unverified_hypotheses") or []
                  if isinstance(x, dict))
    notes = ctx.get("compressed_prompt", "").partition("<room_context>")[2].partition("Các trường đã điền")[0]
    key = (labels, active, clues, tuple(re.findall(r"(?m)^- \[([^\n]+?)\]:", notes)),
           tuple(sorted((ctx.get("form_values") or {}).items())), ctx.get("submit_count"),
           ctx.get("last_submit_decision"), tools.get("brass_lock_wheels_current"),
           tools.get("vision_shelf_result"), tuple(snapshot.get("alerts") or []))
    # Chỉ lưu vết cục bộ trong ctx của phòng, không thay đổi progress_log.
    trail = ctx.setdefault("_recent_views", [])
    previous = [name for view, name in trail if view == key]
    ctx["_stalled"] = bool(previous)
    return key, previous


def _validate(parsed, refs, route, tools):
    if not isinstance(parsed, Mapping) or str(parsed.get("type")) not in _VALID_ACTION_TYPES:
        return None
    kind = parsed["type"]
    if kind in ("navigate", "request_handoff"):
        # Bàn giao được xử lý trước khi gọi model. Không tự mở URL.
        return None
    if kind == "visual_triage_shelf":
        if not route.get("use_visual_decision") or not tools.get("visual_triage_shelf_available"):
            return None
    if kind in ("click_ref", "fill_ref", "select_ref", "check_ref"):
        item = next((r for r in refs if r.get("ref") == parsed.get("ref")), None)
        if not item or item.get("disabled"):
            return None
        expected = {"fill_ref": "textbox", "check_ref": "checkbox", "select_ref": "combobox"}
        if kind in expected and item.get("role") != expected[kind]:
            return None
        if kind == "select_ref" and (item.get("role") != "combobox"
                                     or parsed.get("value") not in (item.get("options") or [])):
            return None
        if kind == "click_ref" and item.get("role") == "button":
            slot = re.search(ui.SLOT, item.get("name", ""), re.I)
            if slot and route.get("use_visual_decision"):
                if not re.match(r"SLOT_" + slot[1] + r"\b", tools.get("vision_shelf_result", "")):
                    return None
            if "region" in parsed and parsed["region"] and parsed["region"] != item.get("region"):
                return None
        return _action(item, kind, parsed.get("value") if kind in ("fill_ref", "select_ref") else None)
    return dict(parsed)


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Thực thi vòng suy luận 1 bước bằng công cụ đo lường `llm_tools` (tối đa 3 lần gọi/bước)."""
    refs = snapshot.get("refs") or []
    for ref in refs:
        if ref.get("autocomplete") == "one-time-code":
            return _action(ref, "request_handoff")
    user_text = str(ctx.get("compressed_prompt") or "")
    tools = _route_tools(user_text)
    key, previous = _visit(snapshot, ctx, tools)

    def remember(action):
        trail = ctx["_recent_views"]
        trail.append((key, action.get("name") or action["type"]))
        del trail[:-24]
        return action

    action = None if ctx.get("consecutive_failures") else _known_step(snapshot, route, ctx)
    if action and action["type"] == "done":
        return action
    if action and (not previous or (action.get("name") or action["type"]) not in previous):
        return remember(action)
    if len(previous) >= 5:
        return {"type": "done", "reason": "Không có tiến triển sau nhiều cách xử lý cùng trạng thái"}
    if previous:
        user_text += ("\nĐã quay lại cùng trạng thái. Các thao tác không tạo tiến triển: "
                      + json.dumps(previous[-4:], ensure_ascii=False)
                      + ". Đối chiếu các ghi chú và trường đã điền. Chọn bước khác, không lặp thanh toán.")
    system = llm_tools["compose_system_prompt"](route.get("context_id"))
    # Lần sửa JSON cũng phải qua cùng kiểm tra ngữ nghĩa và điều kiện thị giác.
    for attempt in (0, 1):
        response = llm_tools["call_chat"](
            system_prompt=system, user_text=user_text,
            model=route.get("model") or "", reasoning_effort=route.get("reasoning_effort") or "default",
            max_output_tokens=route.get("max_output_tokens"),
            temperature=0.0 if attempt else route.get("temperature"),
            send_image=bool(route.get("send_image") and not route.get("use_visual_decision")),
        )
        parsed = response.get("parsed") if isinstance(response, Mapping) else None
        candidate = _validate(parsed, refs, route, tools)
        if candidate:
            target = candidate.get("name") or candidate["type"]
            if target not in previous or (candidate["type"] in ("fill_ref", "select_ref") and previous.count(target) == 1):
                return remember(candidate)
        user_text += ("\nTrả đúng một JSON hợp lệ. Chỉ dùng ref và region hiện tại, chọn option có thật. "
                      "Không lặp thao tác bế tắc hay gọi thị giác khi chưa có ảnh.")
    return remember({"type": "wait", "reason": "Không có hành động hợp lệ sau kiểm tra"})
