"""Nén các khối JSON do runner tạo, giữ nguyên bằng chứng và ref đã lọc."""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

from harness.runtime.types import Snapshot, StepContext


_LIMIT = 60_000
_BLOCK = re.compile(
    r"^<(?P<tag>delegation|progress_log|verified_facts|unverified_hypotheses|route_and_tools)>\n"
    r"(?P<body>.*?)\n</(?P=tag)>$", re.MULTILINE | re.DOTALL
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
            # room_context đã có lịch sử thao tác thành công. Giữ lỗi để tránh lặp.
            failures = []
            for item in log:
                if not isinstance(item, dict):
                    continue
                if not item.get("ok") or item.get("gate_verdict", "ALLOW") != "ALLOW":
                    failures.append({k: item[k] for k in (
                        "step", "name", "region", "error_code", "gate_verdict", "detail"
                    ) if k in item})
            data["tried_actions_log"] = failures[-3:]
            # Những lần bấm hợp lệ cũng có thể là chu trình mở/đóng vô ích.
            recent = [x.get("name") for x in log[-8:] if isinstance(x, dict) and x.get("name")]
            if len(recent) != len(set(recent)) and not any("Bánh số" in n for n in recent):
                data["recent_actions"] = recent
    if tag == "unverified_hypotheses" and isinstance(data, list) and context == "khi_ap":
        # Mô tả bìa và chữ số ngăn thẻ thuộc thao tác tìm sách, không phải quy chế.
        data = [x for x in data if not isinstance(x, dict)
                or x.get("key") not in ("cover_request", "brass_shelf_number")]
    compact = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"<{tag}>\n{header}{compact}\n</{tag}>"


def _trim_dom(before: str, refs: list[dict], text: str) -> str:
    """Bỏ dòng trùng chính xác với nhãn, không cắt nội dung quy chế hay trạng thái."""
    room, marker, screen = before.partition("<current_snapshot>")
    if not marker or not text:
        return before
    labels = set()
    for ref in refs:
        labels.update((ref.get("name"), ref.get("region")))
        labels.update(ref.get("options") or [])
    # Chỉ lược nhãn trong visible_text. Ghi chú các cận cảnh vẫn giữ bằng chứng gốc.
    body, sep, visible = screen.partition("visible_text:\n")
    if not sep or visible.strip() != text.strip():
        return before
    lines = [line for line in visible.splitlines() if line.strip() and line.strip() not in labels]
    # Runner lưu lại nguyên văn cận cảnh đang mở trong cả notes và snapshot.
    if text in room:
        room = room.replace(text, "(xem current_snapshot)", 1)
    # Bỏ phần điều hướng phía trên nút cất lại trong ghi chú cũ, giữ tên ghi chú.
    room = re.sub(r"(?m)^(- \[[^\n]+\]: )Màn [^\n]*\n(?:[^\n]*\n){0,8}?✕ Cất lại\n+", r"\1", room)
    return room + marker + body + sep + "\n".join(lines) + "\n"


def compress_context(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    default_prompt: str,
) -> str:
    """Không dựng lại refs từ snapshot vì runner đã loại các mục bị chặn."""
    prefix, marker, current = default_prompt.partition("<room_context>")
    context = route.get("context_id") or ""
    prefix = _BLOCK.sub(lambda m: _compact_block(m, context), prefix)
    before, refs_marker, tail = current.rpartition("\ninteractive_refs:\n")
    if refs_marker:
        raw, end, rest = tail.partition("\n</current_snapshot>")
        if end:
            try:
                refs = json.loads(raw)
            except ValueError:
                refs = None
            if isinstance(refs, list) and all(isinstance(r, dict) for r in refs):
                disabled = {r["ref"] for r in snapshot.get("refs") or [] if r.get("disabled")}
                for ref in refs:
                    if ref.get("ref") in disabled:
                        ref["disabled"] = True
                if context == "khi_ap":
                    before = _trim_dom(before, refs, snapshot.get("text") or "")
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
    # Dành chỗ cho ủy thác ở đầu và các ref hiện tại ở cuối khi vượt trần.
    gap = "\n[… đã lược bớt dữ liệu, không suy đoán phần thiếu …]\n"
    head = min(len(prefix), _LIMIT // 2) or _LIMIT // 2
    return prompt[:head] + gap + prompt[-(_LIMIT - head - len(gap)):]
