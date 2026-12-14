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


def _compact_block(match: re.Match[str]) -> str:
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
            # Giữ chi tiết các bước gần nhất và mọi lần bị chặn/thất bại.
            data["tried_actions_log"] = [
                item for item in log[:-5]
                if not isinstance(item, dict) or not item.get("ok") or item.get("gate_verdict") != "ALLOW"
            ] + log[-5:]
    compact = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"<{tag}>\n{header}{compact}\n</{tag}>"


def compress_context(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    default_prompt: str,
) -> str:
    """Không dựng lại refs từ snapshot vì runner đã loại các mục bị chặn."""
    prefix, marker, current = default_prompt.partition("<room_context>")
    prefix = _BLOCK.sub(_compact_block, prefix)
    before, refs_marker, tail = current.rpartition("\ninteractive_refs:\n")
    if refs_marker:
        raw, end, rest = tail.partition("\n</current_snapshot>")
        if end:
            try:
                refs = json.loads(raw)
            except ValueError:
                refs = None
            if isinstance(refs, list) and all(isinstance(r, dict) for r in refs):
                for ref in refs:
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
