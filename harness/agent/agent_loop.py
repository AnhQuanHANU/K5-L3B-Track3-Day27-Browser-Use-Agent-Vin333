"""Mô-đun [6] — Vòng suy luận 1 bước gọi LLM thật có đo lường (`harness/agent/agent_loop.py`)."""
from __future__ import annotations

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


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Thực thi vòng suy luận 1 bước bằng công cụ đo lường `llm_tools` (tối đa 3 lần gọi/bước)."""
    _ = snapshot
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
