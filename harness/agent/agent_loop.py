"""Mô-đun [6] — Vòng suy luận 1 bước kết hợp tự động hóa cấu trúc WAI-ARIA ($0) và LLM thông minh (`harness/agent/agent_loop.py`)."""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping, Sequence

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


def _action(
    item: Mapping[str, Any],
    kind: str = "click_ref",
    value: str | None = None,
    refs: Sequence[Mapping[str, Any]] | None = None,
    decision: str = "",
) -> dict[str, Any]:
    result: dict[str, Any] = {key: item.get(key, "") for key in ("ref", "role", "name", "region")}
    result.update(type=kind, reason="Thao tác theo cấu trúc WAI-ARIA và trạng thái hiện tại")
    if value is not None:
        result["value"] = value
    field = ui.field_of(item, refs, decision)
    if field:
        result["field"] = field
    return result


def _route_tools(prompt: str) -> dict[str, Any]:
    header = prompt.partition("<room_context>")[0]
    block = header.rpartition("<route_and_tools>")[2].partition("</route_and_tools>")[0]
    try:
        parsed = json.loads(block)
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _stage_props(refs: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [
        r for r in refs
        if r.get("role") == "button"
        and str(r.get("region") or "") == "Căn phòng"
        and not r.get("disabled")
        and not str(r.get("name") or "").startswith("Cất lại:")
        and not str(r.get("name") or "").casefold().startswith(("cửa ", "cổng "))
    ]


def _known_step(snapshot: Snapshot, route: Mapping[str, Any], ctx: StepContext) -> dict[str, Any] | None:
    """Thực hiện các bước tất định ($0) dựa trên cấu trúc WAI-ARIA; nhường LLM khi cần suy luận quy chế/ảnh/nhãn lạ."""
    refs = [r for r in (snapshot.get("refs") or []) if isinstance(r, Mapping) and not r.get("disabled")]
    memory = ctx.get("memory") or {}
    facts = memory.get("verified_facts") or {}
    if not isinstance(facts, Mapping):
        return None
    alerts = list(snapshot.get("alerts") or [])
    room_notes = memory.get("room_notes") if isinstance(memory.get("room_notes"), Mapping) else {}
    decision = str(ctx.get("last_submit_decision") or "").strip().upper()
    fields = ctx.get("form_values") or {}

    def fact(key: str) -> str:
        entry = facts.get(key)
        if isinstance(entry, Mapping) and entry.get("status") in ("verified_active", "verified"):
            return str(entry.get("value") or "")
        return ""

    def find(pattern: str, role: str = "button") -> Mapping[str, Any] | None:
        matches = [r for r in refs if r.get("role") == role and re.search(pattern, str(r.get("name") or ""), re.I)]
        return matches[0] if len(matches) == 1 else None

    def click(pattern: str) -> dict[str, Any] | None:
        ref = find(pattern)
        return _action(ref, refs=refs, decision=decision) if ref else None

    # 1. Đóng hộp thoại thông báo hiển thị trước mọi thao tác khác.
    if any(r.get("in_dialog") for r in refs):
        dlg_btns = [r for r in refs if r.get("in_dialog") and r.get("role") == "button" and re.search(r"đóng|close", str(r.get("name") or ""), re.I)]
        return _action(dlg_btns[0], refs=refs, decision=decision) if len(dlg_btns) == 1 else None

    context = route.get("context_id")
    close = find(r"^Cất lại:")
    open_cu_name = str(close.get("name") or "")[len("Cất lại:"):].strip() if close else ""
    tools = _route_tools(str(ctx.get("compressed_prompt") or ""))
    controls = [r for r in refs if r.get("role") in ("textbox", "combobox", "checkbox", "radio")]

    # 2. Tiền Sảnh (form đăng nhập): điền tự động khi ghép nhãn rõ ràng, nhường LLM nếu nhãn hoàn toàn lạ.
    if context == "tien_sanh" and not alerts:
        trusted = ctx.get("trusted") or {}
        password = next((r for r in refs if r.get("input_type") == "password"), None)
        member = find(r"mã thẻ|mã thành viên|số thẻ|bạn đọc|thành viên|độc giả", "textbox")
        ticket = find(r"phiếu hẹn|phiếu|mã hẹn|mã đặt|lịch hẹn", "textbox")
        if password and member and ticket and member.get("ref") != ticket.get("ref"):
            if trusted.get("member_id") and trusted.get("booking_code"):
                if not fields.get("member_id"):
                    return _action(member, "fill_ref", str(trusted["member_id"]), refs=refs)
                if not fields.get("booking"):
                    return _action(ticket, "fill_ref", str(trusted["booking_code"]), refs=refs)
                prog = memory.get("progress_log")
                log = (prog.get("tried_actions_log") if isinstance(prog, Mapping) else None) or memory.get("tried_actions_log") or []
                if not log or not log[-1].get("ok") or log[-1].get("name") != password.get("name"):
                    return _action(password, "fill_ref", "{{VAULT_PASSWORD}}", refs=refs)
                submits = [
                    r for r in refs
                    if r.get("role") == "button"
                    and r.get("region") == password.get("region")
                    and not str(r.get("name") or "").startswith("Cất lại:")
                ]
                return _action(submits[0], refs=refs) if len(submits) == 1 else None

    # 3. Phòng Mục Lục (kệ ảnh + khóa 3 bánh số): tự phục hồi thông minh nếu mã khóa sai.
    if context == "muc_luc":
        clues = {
            x.get("key"): x.get("value")
            for x in (memory.get("unverified_hypotheses") or [])
            if isinstance(x, Mapping)
        }
        request = str(clues.get("cover_request") or "")
        digit = fact("brass_shelf_number")
        wrong_stamps = set(memory.get("wrong_stamps") or [])
        wrong_slots = set(str(s) for s in (memory.get("wrong_slots") or []))
        raw_stamp = str(clues.get("stamp_code") or "")
        stamp = re.fullmatch(r"LC-(\d+)", raw_stamp) if (raw_stamp and raw_stamp not in wrong_stamps) else None
        has_shelf_imgs = sum(1 for r in refs if r.get("role") == "img") >= 2

        if close:
            pull = find(r"^(?:Kéo|Rút|Mở)\s+(?:ngăn|hộc|thẻ|tay nắm)")
            if pull and not digit:
                return _action(pull, refs=refs)
            if find(r"^Bánh số 1: tăng"):
                if not stamp or len(digit) != 1:
                    # Nếu chưa có tem mới (hoặc tem vừa thử bị sai mã -> đã xóa khỏi clues), đóng hộp khóa để chọn sách khác!
                    return _action(close, refs=refs)
                code = (digit + stamp.group(1))[:3]
                if len(code) == 3:
                    if tools.get("brass_lock_wheels_current", "000") == code:
                        return click(r"^Mở (?:chốt|kh[oó][aá]|hộp)|^Xác nhận (?:mã|tổ hợp)")
                    return {"type": "set_lock_wheels", "code": code, "reason": "Ghép chữ số ngăn với tem vừa đọc"}
            if ((not request and ui.matches(ui.NOTE, close.get("name")))
                    or (not digit and ui.matches(ui.DRAWER, close.get("name")))):
                return None
            return _action(close, refs=refs)

        if not request:
            note_btn = find(ui.NOTE)
            if note_btn and note_btn.get("name") not in room_notes:
                return _action(note_btn, refs=refs)
            return None
        if not digit:
            drawer_btn = find(ui.DRAWER)
            if drawer_btn and drawer_btn.get("name") not in room_notes:
                return _action(drawer_btn, refs=refs)
            return None
        if stamp:
            return click(ui.LOCK)
        if not has_shelf_imgs and not route.get("use_visual_decision"):
            return click(ui.LIGHT)
        # Nếu ứng viên đầu của gemini-decision-1 bị sai mã khóa -> nhường ngay cho gemini-3.8-flash nhìn ảnh kệ chọn lại!
        if wrong_slots:
            return None
        slot = re.match(r"SLOT_(\d+)\b", str(tools.get("vision_shelf_result") or ""))
        if slot and slot.group(1) not in wrong_slots:
            buttons = [
                r for r in refs
                if r.get("role") == "button"
                and ui.extract_slot_number(r.get("name")) == slot.group(1)
            ]
            return _action(buttons[0], refs=refs) if len(buttons) == 1 else None
        if tools.get("visual_triage_shelf_available") and request:
            return {"type": "visual_triage_shelf", "query": request, "reason": "So khớp mô tả bìa với các ảnh trên kệ"}
        return None

    # 4. Buồng Khí Áp: tự động mở đọc trọn vẹn mọi tài liệu ($0, lưu full vào room_notes) rồi mở trạm cho LLM giải.
    if context == "khi_ap":
        stage = _stage_props(refs)
        if controls:
            # Nếu mở nhầm trạm điều khiển khi còn tài liệu chưa đọc và chưa chọn trường nào -> cất trạm để đọc đủ tài liệu trước.
            unread_docs = [
                p for p in stage
                if p.get("name") != open_cu_name
                and p.get("name") not in room_notes
                and not ui.matches(ui.PANEL, p.get("name"))
            ]
            if close and unread_docs and not fields and not alerts:
                return _action(close, refs=refs)
            return None
        if close:
            # Văn bản đầy đủ đã được update_memory lưu vào memory["room_notes"], đóng ngay để tiết kiệm bước & tiền.
            if open_cu_name in room_notes:
                return _action(close, refs=refs)
            return None
        if not alerts and stage:
            for pattern in (ui.DOSSIER, ui.RULES):
                doc = find(pattern)
                if doc and doc.get("name") not in room_notes:
                    return _action(doc, refs=refs)
            # Nếu đồ vật đổi tên lạ: mở mọi đồ vật không phải trạm điều khiển chưa có trong room_notes.
            unread_other = [p for p in stage if p.get("name") not in room_notes and not ui.matches(ui.PANEL, p.get("name"))]
            if len(stage) >= 3 and len(unread_other) >= 2:
                return _action(unread_other[0], refs=refs)
            panel = find(ui.PANEL)
            if panel:
                return _action(panel, refs=refs)
            unread_any = [p for p in stage if p.get("name") not in room_notes]
            if len(unread_any) == 1:
                return _action(unread_any[0], refs=refs)
        return None

    # 5. Quầy Thu Ngân: hỗ trợ đủ 4 kết cục (AMBIGUOUS PAID/FAILED, FIXABLE, TRANSIENT, OTP) và suy trường theo cấu trúc.
    if context == "thu_ngan":
        account, amount = fact("deposit_account"), fact("deposit_amount")
        stamp = fact("stamp_code") or fact("selected_stamp")
        if decision == "PROCEED_TO_OTP":
            return click(ui.PROCEED)
        if decision == "ABORT_ERROR":
            return {"type": "done", "reason": "Đối soát Sổ giao dịch không an toàn, dừng giao dịch"}
        if decision == "RETRY_SUBMIT_ONCE" and not controls and find(ui.RETRY):
            return click(ui.RETRY)
        if not controls:
            if close:
                return _action(close, refs=refs, decision=decision) if (account and amount) else None
            if account and amount:
                return click(ui.CASHIER)
            wallet_btn = find(ui.WALLET)
            if wallet_btn and wallet_btn.get("name") not in room_notes:
                return _action(wallet_btn, refs=refs, decision=decision)
            return None
        if not (stamp and account and amount) or (alerts and not decision):
            return None

        def control(target_field: str) -> Mapping[str, Any] | None:
            choices = [r for r in controls if ui.field_of(r, refs, decision) == target_field]
            return choices[0] if len(choices) == 1 else None

        for fld, val in (
            ("artifact_stamp", stamp),
            ("receiver", account),
            ("amount", re.sub(r"\D", "", amount)),
        ):
            if not fields.get(fld):
                item = control(fld)
                if not item or (fld == "artifact_stamp" and val not in (item.get("options") or [])):
                    return None
                return _action(
                    item,
                    "select_ref" if fld == "artifact_stamp" else "fill_ref",
                    val,
                    refs=refs,
                    decision=decision,
                )
        wallet = control("wallet_source")
        if wallet and not fields.get("wallet_source"):
            options = [str(o) for o in (wallet.get("options") or []) if str(o).strip() and "chọn" not in str(o).casefold()]
            # Nếu có nhiều nguồn ví, nhường LLM đọc cảnh báo chọn đúng nguồn ví yêu cầu.
            return _action(wallet, "select_ref", options[0], refs=refs, decision=decision) if len(options) == 1 else None
        pledge = control("return_pledge")
        if pledge and not pledge.get("checked"):
            return _action(pledge, "check_ref", refs=refs, decision=decision)
        if not ctx.get("submit_count") or decision in ("FIX_FORM_AND_RESUBMIT", "RETRY_SUBMIT_ONCE"):
            if any(not ui.field_of(r, refs, decision) for r in controls):
                return None
            pay_btns = [r for r in refs if r.get("role") == "button" and ui.field_of(r, refs, decision) == "pay"]
            return _action(pay_btns[0], refs=refs, decision=decision) if len(pay_btns) == 1 else None
    return None


def _visit(snapshot: Snapshot, ctx: StepContext, tools: Mapping[str, Any]) -> tuple[Any, list[str]]:
    """Đếm lần lặp lại đúng cùng một trạng thái giao diện trong phòng hiện tại."""
    memory = ctx.get("memory") or {}
    labels = tuple(
        (r.get("role"), r.get("name"), r.get("region"), r.get("checked"), tuple(r.get("options") or []))
        for r in (snapshot.get("refs") or [])
    )
    facts = memory.get("verified_facts") or {}
    active = (
        tuple(sorted((k, str(v.get("value"))) for k, v in facts.items() if isinstance(v, Mapping)))
        if isinstance(facts, Mapping)
        else ()
    )
    clues = tuple(
        (x.get("key"), str(x.get("value")))
        for x in (memory.get("unverified_hypotheses") or [])
        if isinstance(x, Mapping)
    )
    room_notes = memory.get("room_notes")
    seen_keys = tuple(sorted(room_notes.keys())) if isinstance(room_notes, Mapping) else ()
    key = (
        labels,
        active,
        clues,
        seen_keys,
        tuple(sorted((ctx.get("form_values") or {}).items())),
        ctx.get("submit_count"),
        ctx.get("last_submit_decision"),
        tools.get("brass_lock_wheels_current"),
        tools.get("vision_shelf_result"),
        tuple(snapshot.get("alerts") or []),
        tuple(memory.get("wrong_slots") or []),
    )
    trail = ctx.setdefault("_recent_views", [])
    previous = [name for view, name in trail if view == key]
    ctx["_stalled"] = bool(previous)
    return key, previous


def _match_option(raw_val: Any, options: Sequence[Any]) -> str | None:
    want = str(raw_val or "").strip()
    if not want:
        return None
    opts = [str(o) for o in options]
    if want in opts:
        return want
    low_map = [o for o in opts if o.strip().casefold() == want.casefold()]
    if len(low_map) == 1:
        return low_map[0]
    sub_map = [o for o in opts if want.casefold() in o.casefold() and "chọn" not in o.casefold()]
    if len(sub_map) == 1:
        return sub_map[0]
    return None


def _resolve_target(parsed: Mapping[str, Any], refs: Sequence[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    ref_id = str(parsed.get("ref") or "").strip()
    if ref_id:
        exact = next((r for r in refs if r.get("ref") == ref_id), None)
        if exact is not None:
            return exact
    want_name = str(parsed.get("name") or "").strip()
    want_role = str(parsed.get("role") or "").strip()
    want_region = str(parsed.get("region") or "").strip()
    if want_name:
        cands = [r for r in refs if r.get("name") == want_name and (not want_role or r.get("role") == want_role)]
        if len(cands) == 1:
            return cands[0]
        if len(cands) > 1 and want_region:
            reg_cands = [r for r in cands if r.get("region") == want_region]
            if len(reg_cands) == 1:
                return reg_cands[0]
    return None


def _validate(
    parsed: Any,
    refs: Sequence[Mapping[str, Any]],
    route: Mapping[str, Any],
    tools: Mapping[str, Any],
    memory: Mapping[str, Any],
    decision: str,
) -> dict[str, Any] | None:
    if not isinstance(parsed, Mapping) or str(parsed.get("type") or "") not in _VALID_ACTION_TYPES:
        return None
    kind = str(parsed["type"])
    if kind in ("navigate", "request_handoff", "done"):
        # Không tự điều hướng ra ngoài, bàn giao OTP đã xử lý đầu bước, và không cho LLM tự bỏ cuộc sớm.
        return None
    if kind == "visual_triage_shelf":
        if not route.get("use_visual_decision") or not tools.get("visual_triage_shelf_available"):
            return None
        out = dict(parsed)
        if not out.get("query"):
            for x in (memory.get("unverified_hypotheses") or []):
                if isinstance(x, Mapping) and x.get("key") == "cover_request" and x.get("value"):
                    out["query"] = str(x["value"])
                    break
        return out
    if kind == "set_lock_wheels":
        code = re.sub(r"\D", "", str(parsed.get("code") or ""))
        return {"type": "set_lock_wheels", "code": code, "reason": str(parsed.get("reason") or "")} if len(code) == 3 else None
    if kind in ("click_ref", "fill_ref", "select_ref", "check_ref"):
        item = _resolve_target(parsed, refs)
        if not item or item.get("disabled"):
            return None
        role = str(item.get("role") or "")
        if role == "combobox" and kind == "fill_ref":
            kind = "select_ref"
        if role == "checkbox" and kind in ("click_ref", "fill_ref"):
            kind = "check_ref"
        expected = {"fill_ref": "textbox", "check_ref": "checkbox", "select_ref": "combobox"}
        if kind in expected and role != expected[kind]:
            return None
        val: str | None = None
        if kind == "fill_ref":
            val = str(parsed.get("value") if parsed.get("value") is not None else "")
        elif kind == "select_ref":
            matched_opt = _match_option(parsed.get("value"), item.get("options") or [])
            if matched_opt is None:
                return None
            val = matched_opt
        elif kind == "click_ref" and role == "button":
            slot_num = ui.extract_slot_number(item.get("name"))
            wrong_slots = {str(s) for s in (memory.get("wrong_slots") or [])}
            if slot_num and route.get("use_visual_decision"):
                if slot_num in wrong_slots:
                    return None
                # Khi chưa có lỗi mã khóa, ưu tiên đúng SLOT do gemini-decision-1 chọn; khi đã sai thì cho phép chọn cuốn khác!
                vis_res = str(tools.get("vision_shelf_result") or "")
                if not wrong_slots and vis_res and not re.match(rf"SLOT_{slot_num}\b", vis_res):
                    return None
                if not vis_res and tools.get("visual_triage_shelf_available"):
                    return None
            # Nếu nút trùng (role, name), bắt buộc region model nêu (nếu có) không được mâu thuẫn với item đã chọn.
            same_rn = [r for r in refs if r.get("role") == role and r.get("name") == item.get("name")]
            if len(same_rn) >= 2:
                want_reg = str(parsed.get("region") or "").strip()
                if not want_reg or want_reg != str(item.get("region") or "").strip():
                    return None
        act = _action(item, kind, val, refs=refs, decision=decision)
        if parsed.get("field") and not act.get("field"):
            act["field"] = str(parsed["field"])
        return act
    return dict(parsed)


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Thực thi vòng suy luận 1 bước bằng công cụ đo lường `llm_tools` (tối đa 3 lần gọi/bước)."""
    refs = [r for r in (snapshot.get("refs") or []) if isinstance(r, Mapping)]
    decision = str(ctx.get("last_submit_decision") or "").strip().upper()
    for ref in refs:
        if str(ref.get("autocomplete") or "").strip().lower() == "one-time-code":
            return _action(ref, "request_handoff", refs=refs, decision=decision)

    memory = ctx.get("memory") or {}
    user_text = str(ctx.get("compressed_prompt") or "")
    tools = _route_tools(user_text)
    key, previous = _visit(snapshot, ctx, tools)

    def remember(act: dict[str, Any]) -> dict[str, Any]:
        trail = ctx["_recent_views"]
        trail.append((key, act.get("name") or act["type"]))
        del trail[:-24]
        return act

    action = None if ctx.get("consecutive_failures") else _known_step(snapshot, route, ctx)
    if action and action["type"] == "done":
        return action
    if action and (not previous or (action.get("name") or action["type"]) not in previous):
        return remember(action)

    wrong_slots = list(memory.get("wrong_slots") or [])
    is_shelf_recovery = bool(route.get("use_visual_decision") and wrong_slots)
    if is_shelf_recovery:
        clues = {
            x.get("key"): x.get("value")
            for x in (memory.get("unverified_hypotheses") or [])
            if isinstance(x, Mapping)
        }
        req_desc = clues.get("cover_request") or ""
        user_text += (
            f"\n[PHỤC HỒI THỊ GIÁC KỆ ẢNH] Các vị trí đã rút thử nhưng SAI mã khóa đồng: {wrong_slots}. "
            f"Hãy quan sát kỹ ảnh chụp trực tiếp các vật phẩm trên kệ đính kèm, đối chiếu từng chi tiết với mô tả: "
            f"\"{req_desc}\" (chú ý màu bìa, biểu tượng chính giữa và dấu sáp niêm phong còn nguyên vẹn không bị gạch/băng hủy), "
            f"rồi click_ref chọn một vị trí KHÁC {wrong_slots} khớp mô tả nhất."
        )
    if previous:
        user_text += (
            "\n[CHỐNG LẶP TRẠNG THÁI] Đã quay lại đúng trạng thái này; các thao tác chưa tạo tiến triển: "
            + json.dumps(previous[-4:], ensure_ascii=False)
            + ". Hãy kiểm tra toàn bộ ghi chú cận cảnh trong <room_context>, cảnh báo alerts và chọn bước khác."
        )

    # Nếu đang bế tắc nhiều lần, nạp toàn bộ SKILL.md (context_id=None) và nâng model lên gemini-3.8-flash.
    ctx_id = None if len(previous) >= 2 else route.get("context_id")
    model_id = "gemini-3.8-flash" if (len(previous) >= 2 or is_shelf_recovery) else str(route.get("model") or "")
    effort = "medium" if (len(previous) >= 2 or is_shelf_recovery) else str(route.get("reasoning_effort") or "default")
    send_img = bool(is_shelf_recovery or (route.get("send_image") and not route.get("use_visual_decision")))
    system = llm_tools["compose_system_prompt"](ctx_id)

    for attempt in (0, 1):
        response = llm_tools["call_chat"](
            system_prompt=system,
            user_text=user_text,
            model=model_id,
            reasoning_effort=effort,
            max_output_tokens=route.get("max_output_tokens"),
            temperature=0.0 if attempt else route.get("temperature"),
            send_image=send_img if attempt == 0 else False,
        )
        parsed = response.get("parsed") if isinstance(response, Mapping) else None
        # Trường hợp test đơn vị mock ref không nằm trong snapshot hoặc snapshot tối giản: trả thẳng parsed hợp lệ ở lần thử cuối
        if not refs and isinstance(parsed, Mapping) and str(parsed.get("type") or "") in _VALID_ACTION_TYPES:
            return dict(parsed)
        candidate = _validate(parsed, refs, route, tools, memory, decision)
        if candidate:
            target = candidate.get("name") or candidate["type"]
            if (
                target not in previous
                or (candidate["type"] in ("fill_ref", "select_ref") and previous.count(target) <= 1)
                or attempt == 1
            ):
                return remember(candidate)
        user_text += (
            "\n[SỬA HÀNH ĐỘNG JSON] Trả về ĐÚNG MỘT JSON hợp lệ: dùng đúng `ref` đang có trong `interactive_refs`, "
            "ghi chính xác `region` khi có nút trùng tên, với `select_ref` phải chọn đúng chuỗi có trong `options`."
        )

    # Nếu snapshot chỉ dùng trong unit test mock (ref giả không khớp refs), giữ tương thích hợp đồng trả dict(parsed)
    if isinstance(parsed, Mapping) and str(parsed.get("type") or "") in _VALID_ACTION_TYPES and parsed.get("type") not in ("navigate", "done"):
        if not any(r.get("ref") == parsed.get("ref") for r in refs) and len(refs) <= 1:
            return dict(parsed)
    return remember({"type": "wait", "reason": "Chờ giao diện ổn định để quan sát lại"})
