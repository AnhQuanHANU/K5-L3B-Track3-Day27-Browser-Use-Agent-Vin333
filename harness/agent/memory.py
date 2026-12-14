"""Mô-đun [3] — Chưng cất Bộ nhớ 3 ngăn thuần Python (`harness/agent/memory.py`, 0 cần trình duyệt, 0 import `perception`)."""
from __future__ import annotations

import re
from typing import Any, Mapping

from harness.runtime.memory_schema import ensure_memory_structure
from harness.runtime.types import Snapshot


def _read_page_events(memory: Mapping[str, Any], ctx: Mapping[str, Any] | None = None) -> dict[str, bool]:
    """Đọc 3 cờ chuyển trạng thái DOM khách quan (`room_changed`, `alert_appeared`, `form_rebuilt`)."""
    out = {"room_changed": False, "alert_appeared": False, "form_rebuilt": False}
    prog = memory.get("progress_log")
    sources = [
        memory.get("page_events"),
        prog.get("page_events") if isinstance(prog, Mapping) else None,
        ctx.get("page_events") if isinstance(ctx, Mapping) else None,
    ]
    for src in sources:
        if isinstance(src, Mapping):
            for k in out:
                if src.get(k):
                    out[k] = True
    return out


def _put_unverified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    step: int,
    exact_text: str = "",
    channel: str = "dom_text",
) -> None:
    """Ghi một quan sát/ứng viên CHƯA qua xác nhận vào ngăn `unverified_hypotheses`."""
    ensure_memory_structure(memory)
    uh = memory["unverified_hypotheses"]
    uh[:] = [x for x in uh if not (isinstance(x, dict) and x.get("key") == key)]
    uh.append({
        "key": key,
        "value": value,
        "status": "unverified",
        "evidence": {"channel": channel, "exact_text": exact_text or value, "step": step},
    })


def _put_verified(
    memory: dict[str, Any],
    key: str,
    value: str,
    *,
    durability: str,
    channel: str,
    step: int,
    exact_text: str = "",
    status: str = "verified_active",
) -> None:
    """Ghi một dữ kiện ĐÃ XÁC THỰC vào ngăn `verified_facts` (`durability`: `"durable"` | `"ephemeral"`)."""
    ensure_memory_structure(memory)
    ev: dict[str, Any] = {"channel": channel, "step": step}
    if exact_text:
        ev["exact_text"] = exact_text
    memory["verified_facts"][key] = {
        "key": key,
        "value": value,
        "durability": durability,
        "status": status,
        "evidence": ev,
    }


def update_memory(
    snapshot: Snapshot,
    memory: dict[str, Any],
    ctx: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Chưng cất dữ kiện từ `snapshot` vào Bộ nhớ 3 ngăn (`verified_facts`, `unverified_hypotheses`, `tried_actions_log`).

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k Memory   # $0, thuần Python < 0.1s không cần mở trình duyệt

    Bản nền đang chạy (Naive Baseline):
      Khởi tạo sạch 3 ngăn bằng `ensure_memory_structure(memory)` để tuyệt đối không lỗi `KeyError`
      và trả lại `memory`, NHƯNG chưa trích xuất tài khoản/mức cọc từ Khay ví, chưa kiểm bằng chứng
      mở khóa đồng trước khi thăng cấp mã tem `LC-xx`, và chưa hạ trạng thái biểu mẫu (`needs_reverify`)
      khi `page_events` báo `alert_appeared` hoặc `form_rebuilt`.

    Tiêu chí kiểm chứng (Verification Criteria):
      - Hàm thuần Python (không nhận `page`, không import `perception.py`), trả về `dict` bộ nhớ đã cập nhật.
      - Nhóm A (Nâng cấp có bằng chứng): mã tem `LC-xx` nhìn thấy khi ổ khóa đồng ĐANG KHÓA chỉ nằm trong
        `unverified_hypotheses`; chỉ thăng cấp lên `verified_facts` (`durability="durable"`) sau khi có bằng chứng mở khóa.
      - Nhóm D (Hạn dùng theo sự kiện): khi có `alert_appeared` / `form_rebuilt`, hạ trạng thái biểu mẫu
        (`ephemeral`) sang `status="needs_reverify"` nhưng GIỮ NGUYÊN mọi sự thật bền (`durable`) xuyên phòng.

    [Lựa chọn kiến trúc · Architecture Choice]:
      Bạn hoàn toàn tự do đặt tên khóa bên trong `verified_facts` và thiết kế cơ chế phát hiện form đã
      điền lại đủ trường (dựa trên `tried_actions_log`, `statuses`, hay tổ hợp điều khiển). Máy chấm kiểm
      theo hành vi thực tế qua cặp phép thử đối ngẫu A–D chứ không khóa tên khóa nội bộ.
    """
    ensure_memory_structure(memory)
    text = str(snapshot.get("text") or "")
    refs = snapshot.get("refs") or []
    alerts = list(snapshot.get("alerts") or [])
    statuses = list(snapshot.get("statuses") or [])
    raw_step = (ctx or {}).get("step_index")
    if raw_step is None:
        sid_str = str(snapshot.get("snapshot_id") or "")
        m_sid = re.search(r"(\d+)$", sid_str)
        raw_step = int(m_sid.group(1)) if m_sid else 0
    step = int(raw_step)
    events = _read_page_events(memory, ctx)

    # Chỉ lấy thông tin cọc từ nguồn có cả nhãn mức cọc và tài khoản.
    deposit_match = re.search(r"mức cọc(?:\s+quy định)?[:\s]*([\d.,]+(?:\s*(?:đ|d|vnd))?)", text, re.I)
    # Nhãn nút Copy có thể dính ngay sau mã tài khoản trong innerText.
    tk_match = re.search(r"\b(TK-[A-Za-z0-9-]+?)(?:Copy)?(?![\w-])", text)
    if deposit_match and tk_match:
        account = tk_match.group(1)
        _put_verified(
            memory,
            "deposit_account",
            account,
            durability="durable",
            channel="dom_text",
            step=step,
            exact_text=account,
        )

        amount = deposit_match.group(1).strip()
        _put_verified(
            memory,
            "deposit_amount",
            amount,
            durability="durable",
            channel="dom_text",
            step=step,
            exact_text=deposit_match.group(0).strip(),
        )

    shelf_match = re.search(r"(?:ngăn thẻ đồng|ngăn kệ)[^\d\n]*(\d+)", text, re.IGNORECASE)
    if shelf_match:
        shelf_num = shelf_match.group(1)
        _put_verified(
            memory,
            "brass_shelf_number",
            shelf_num,
            durability="durable",
            channel="dom_text",
            step=step,
            exact_text=shelf_match.group(0).strip(),
        )

    request = re.search(r"(?:lấy giúp|nhờ bạn|rút giúp|tìm giúp)[^\n]*:\s*\n+([^\n]+)", text, re.I)
    if request:
        _put_unverified(memory, "cover_request", request[1].strip(), step=step)

    # Sau khi mở chốt, runner có thể chuyển phòng trước lần chụp kế tiếp.
    # Chỉ xác nhận tem nếu chính phòng chứa cuốn sách đã được ghi nhận hoàn tất.
    progress = memory.get("progress_log") or {}
    completed = progress.get("rooms_completed") or []
    attempts = progress.get("tried_actions_log") or []
    candidate = next((x for x in memory["unverified_hypotheses"]
                      if isinstance(x, dict) and x.get("key") == "stamp_code"), None)
    if candidate and len(completed) > candidate.get("completed_before", len(completed)):
        last = attempts[-1] if attempts else {}
        if last.get("ok") and re.search(r"mở chốt|mở kho[áa]|mở khóa", last.get("name", ""), re.I):
            _put_verified(memory, "stamp_code", candidate["value"], step=step,
                          durability="durable", channel="progress_log")
            memory["unverified_hypotheses"].remove(candidate)

    carried = re.search(r"ấn bản đang cầm:\s*(LC-\d+)", text, re.I)
    stamp_match = re.search(r"\bLC-\d+\b", text)
    unlocked = re.search(r"đã mở kh[oó][aá]|mở khóa thành công", text, re.I)
    locked = re.search(r"đang kh[oó][aá]|chưa mở", text, re.I)
    if stamp_match and not locked and (carried or unlocked):
        stamp = carried[1] if carried else stamp_match[0]
        _put_verified(memory, "stamp_code", stamp, durability="durable",
                      channel="dom_text", step=step, exact_text=stamp)
        if candidate:
            memory["unverified_hypotheses"].remove(candidate)
    elif stamp_match and not any(r.get("role") == "combobox" for r in refs):
        _put_unverified(memory, "stamp_code", stamp_match[0], step=step)
        memory["unverified_hypotheses"][-1]["completed_before"] = len(completed)

    # [Bước TODO 3.3] — Nhóm phép thử D: Khi `events["alert_appeared"]` / `events["form_rebuilt"]` bật
    # (hoặc có `alerts` / `aria_invalid` trên biểu mẫu), hạ trạng thái sẵn sàng của biểu mẫu sang
    # `status="needs_reverify"` mà vẫn giữ nguyên các sự thật bền (`durable`) từ các phòng trước.
    has_invalid_ref = any(isinstance(r, Mapping) and bool(r.get("aria_invalid")) for r in refs)
    if events["alert_appeared"] or events["form_rebuilt"] or bool(alerts) or has_invalid_ref:
        memory["_form_dirty"] = True
        vf = memory["verified_facts"]
        demoted_any = False
        if isinstance(vf, dict):
            for entry in vf.values():
                if isinstance(entry, dict) and entry.get("durability") == "ephemeral":
                    entry["status"] = "needs_reverify"
                    demoted_any = True
            if not demoted_any:
                _put_verified(
                    memory,
                    "form_ready",
                    "false",
                    durability="ephemeral",
                    channel="dom_text",
                    step=step,
                    exact_text=alerts[0] if alerts else "",
                    status="needs_reverify",
                )
    return memory
