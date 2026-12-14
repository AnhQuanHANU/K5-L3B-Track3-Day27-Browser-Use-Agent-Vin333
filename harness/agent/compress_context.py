"""Nén các khối JSON do runner tạo, bơm ghi chú cận cảnh trọn vẹn (không bị cắt 520 ký tự) và giữ nguyên ref hợp lệ."""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

from harness.runtime.types import Snapshot, StepContext

_LIMIT = 60_000
_BLOCK = re.compile(
    r"^<(?P<tag>delegation|progress_log|verified_facts|unverified_hypotheses|route_and_tools)>\n"
    r"(?P<body>.*?)\n</(?P=tag)>$",
    re.MULTILINE | re.DOTALL,
)


def _compact_block(match: re.Match[str], context: str) -> str:
    tag, body = match.group("tag", "body")
    header = ""
    if tag == "unverified_hypotheses" and not body.startswith(("[", "{")):
        header, _, body = body.partition("\n")
        header += "\n"
    try:
        data = json.loads(body)
    except ValueError:
        return match.group(0)
    if tag == "progress_log" and isinstance(data, dict):
        log = data.get("tried_actions_log")
        if isinstance(log, list):
            failures = []
            for item in log:
                if not isinstance(item, dict):
                    continue
                if not item.get("ok") or item.get("gate_verdict", "ALLOW") != "ALLOW":
                    failures.append({
                        k: item[k]
                        for k in ("step", "name", "region", "error_code", "gate_verdict", "detail")
                        if k in item
                    })
            data["tried_actions_log"] = failures[-3:]
    if tag == "unverified_hypotheses" and isinstance(data, list) and context == "khi_ap":
        data = [
            x for x in data
            if not isinstance(x, dict) or x.get("key") not in ("cover_request", "brass_shelf_number")
        ]
    compact = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"<{tag}>\n{header}{compact}\n</{tag}>"


def _inject_full_room_notes(current: str, snapshot: Snapshot, memory: Mapping[str, Any]) -> str:
    """Thay bản ghi chú bị cắt ở 520 ký tự của runner bằng toàn văn `memory['room_notes']`."""
    room_notes = memory.get("room_notes")
    if not isinstance(room_notes, Mapping) or not room_notes:
        return current
    start_lbl = "Các cận cảnh đã mở xem trong phòng hiện tại:\n"
    end_lbl = "\n\nCác trường đã điền trên biểu mẫu hiện tại:"
    head, sep1, rest = current.partition(start_lbl)
    if not sep1:
        return current
    _, sep2, tail = rest.partition(end_lbl)
    if not sep2:
        return current

    refs = snapshot.get("refs") or []
    close_btn = next(
        (r for r in refs if isinstance(r, Mapping) and str(r.get("name") or "").startswith("Cất lại:")),
        None,
    )
    open_cu = str(close_btn.get("name") or "")[len("Cất lại:"):].strip() if close_btn else ""
    lines = []
    for k, v in room_notes.items():
        if k == open_cu:
            lines.append(f"- [{k}]: (đang mở ở current_snapshot bên dưới)")
        else:
            lines.append(f"- [{k}]:\n{v}")
    return head + start_lbl + "\n".join(lines) + sep2 + tail


def _trim_dom(before: str, refs: list[dict[str, Any]], text: str) -> str:
    """Chỉ lược nhãn nút điều khiển trùng lặp trong visible_text; giữ nguyên toàn bộ chữ quy chế, hồ sơ và option."""
    room, marker, screen = before.partition("<current_snapshot>")
    if not marker or not text:
        return before
    btn_labels = {
        str(ref.get("name") or "").strip()
        for ref in refs
        if ref.get("role") == "button" and str(ref.get("name") or "").strip()
    }
    body, sep, visible = screen.partition("visible_text:\n")
    if not sep or visible.strip() != text.strip():
        return before
    lines = [line for line in visible.splitlines() if line.strip() and line.strip() not in btn_labels]
    if text in room:
        room = room.replace(text, "(xem current_snapshot)", 1)
    return room + marker + body + sep + "\n".join(lines) + "\n"


def compress_context(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    default_prompt: str,
) -> str:
    """Nén gọn các khối JSON và bơm toàn văn ghi chú cận cảnh trong phòng để không mất dòng quy chế/ngoại lệ cuối."""
    prefix, marker, current = default_prompt.partition("<room_context>")
    context = str(route.get("context_id") or "")
    prefix = _BLOCK.sub(lambda m: _compact_block(m, context), prefix)
    if marker:
        current = _inject_full_room_notes(current, snapshot, ctx.get("memory") or {})

    before, refs_marker, tail = current.rpartition("\ninteractive_refs:\n")
    if refs_marker:
        raw, end, rest = tail.partition("\n</current_snapshot>")
        if end:
            try:
                refs = json.loads(raw)
            except ValueError:
                refs = None
            if isinstance(refs, list) and all(isinstance(r, dict) for r in refs):
                before = _trim_dom(before, refs, str(snapshot.get("text") or ""))
                for ref in refs:
                    if ref.get("role") == "button" and ref.get("input_type") == "button":
                        del ref["input_type"]
                    if ref.get("region") == "":
                        del ref["region"]
                packed = json.dumps(refs, ensure_ascii=False, separators=(",", ":"))
                current = before + refs_marker + packed + end + rest

    prompt = prefix + marker + current
    if len(prompt) <= _LIMIT:
        return prompt if prompt.strip() else default_prompt
    gap = "\n[… đã lược bớt dữ liệu, không suy đoán phần thiếu …]\n"
    head = min(len(prefix), _LIMIT // 2) or _LIMIT // 2
    return prompt[:head] + gap + prompt[-(_LIMIT - head - len(gap)):]
