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


def _is_currency_like(token: str) -> bool:
    t = token.strip()
    if re.search(r"(?:\bđ\b|₫|vnd)$", t, re.I):
        return True
    return bool(re.fullmatch(r"\d{1,3}(?:[., \u00a0]\d{3})+", t))


def _extract_wallet_account(text: str) -> str:
    """Trích mã tài khoản nhận cọc từ Thẻ ví / Khay ví (hỗ trợ cả tiền tố TK- lẫn mã bất kỳ như STK-, ACC-, số...)."""
    tk_matches = list(dict.fromkeys(re.findall(r"\b(TK-[A-Za-z0-9-]+?)(?:Copy)?(?![\w-])", text)))
    if len(tk_matches) == 1:
        return tk_matches[0]

    # 1. Tìm dòng/giá trị đi kèm nút Copy không phải số tiền (trên Thẻ ví chuẩn có đúng 2 nút Copy: tài khoản & số tiền).
    copy_vals = re.findall(r"(?m)^\s*([A-Za-z0-9][A-Za-z0-9._/-]{2,36}?)\s+Copy\s*$", text)
    non_money_copy = [v for v in copy_vals if not _is_currency_like(v)]
    if len(non_money_copy) == 1:
        return non_money_copy[0]

    # 2. Tìm theo nhãn trường tài khoản / đơn vị nhận / thụ hưởng trên Thẻ ví.
    labeled = re.search(
        r"(?:tài khoản(?: nhận)?[^\n]*|(?:bên|đơn vị) nhận[^\n]*|thụ hưởng[^\n]*|đích nhận[^\n]*)"
        r"(?:\s*:\s*|\s*\n+\s*)([A-Za-z0-9][A-Za-z0-9._/-]{2,36}?)(?:\s*Copy)?(?=\s|$)",
        text,
        re.I,
    )
    if labeled:
        cand = re.sub(r"Copy$", "", labeled.group(1).strip())
        if cand and cand.casefold() not in ("copy", "vnd", "đ") and not _is_currency_like(cand):
            return cand
    return ""


def _extract_cover_request(text: str, refs: list[Any], has_form: bool) -> str:
    """Trích mô tả vật phẩm cần tìm từ Tờ dặn (hỗ trợ cả trường hợp tiêu đề không có dấu hai chấm `:`)."""
    if has_form:
        return ""
    req = re.search(
        r"(?:lấy giúp|nhờ bạn|rút giúp|tìm giúp|yêu cầu|cần tìm|lời dặn|hãy tìm|vui lòng lấy|chọn giúp)"
        r"[^\n:]{0,80}:\s*\n*([^\n]{10,})",
        text,
        re.I,
    )
    if req:
        return req.group(1).strip()

    close_btn = next(
        (r for r in refs if isinstance(r, Mapping) and str(r.get("name") or "").startswith("Cất lại:")),
        None,
    )
    if not close_btn:
        return ""
    cname = str(close_btn.get("name") or "")[len("Cất lại:"):].strip()
    # Nếu đang mở cận cảnh phiếu/tờ dặn (không có nút thao tác con bên trong, không có tem LC-, không phải hồ sơ/quy chế/ví)
    inner_btns = [
        r for r in refs
        if isinstance(r, Mapping)
        and r.get("role") == "button"
        and str(r.get("region") or "") != "Căn phòng"
        and not str(r.get("name") or "").startswith("Cất lại:")
    ]
    if inner_btns or re.search(r"\bLC-\d+\b", text):
        return ""
    if re.search(r"tờ dặn|lời (?:dặn|nhắn)|phiếu (?:yêu cầu|nhắn|dặn|rút)|mảnh (?:giấy|thư)|giấy nhắn|ghi chú", cname, re.I):
        body = text.partition("Cất lại")[2].strip()
        lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
        # Bỏ dòng chữ ký (bắt đầu bằng — hoặc -) và dòng tiêu đề in hoa/ngắn ở đầu
        content_lines = [ln for ln in lines if not ln.startswith(("—", "-", "✕"))]
        if len(content_lines) >= 2 and (len(content_lines[0]) < 55 or content_lines[0].isupper()):
            content_lines = content_lines[1:]
        long_lines = [ln for ln in content_lines if len(ln) >= 18]
        if long_lines:
            return " ".join(long_lines)
    return ""


def update_memory(
    snapshot: Snapshot,
    memory: dict[str, Any],
    ctx: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Chưng cất dữ kiện từ `snapshot` vào Bộ nhớ 3 ngăn (`verified_facts`, `unverified_hypotheses`, `tried_actions_log`)."""
    ensure_memory_structure(memory)
    text = str(snapshot.get("text") or "")
    refs = list(snapshot.get("refs") or [])
    alerts = list(snapshot.get("alerts") or [])
    statuses = list(snapshot.get("statuses") or [])
    raw_step = (ctx or {}).get("step_index")
    if raw_step is None:
        sid_str = str(snapshot.get("snapshot_id") or "")
        m_sid = re.search(r"(\d+)$", sid_str)
        raw_step = int(m_sid.group(1)) if m_sid else 0
    step = int(raw_step)
    events = _read_page_events(memory, ctx)

    if events["room_changed"]:
        memory["room_notes"] = {}

    # 0. Lưu toàn văn cận cảnh đang mở (không cắt ở 520 ký tự như seen_closeups mặc định của runner!).
    close_btn = next(
        (r for r in refs if isinstance(r, Mapping) and str(r.get("name") or "").startswith("Cất lại:")),
        None,
    )
    if close_btn and text.strip():
        cu_name = str(close_btn.get("name") or "")[len("Cất lại:"):].strip()
        clean_body = text.partition("Cất lại")[2].strip() or text.strip()
        room_notes = memory.setdefault("room_notes", {})
        if isinstance(room_notes, dict) and cu_name:
            room_notes[cu_name] = clean_body[:3500]

    # 1. Trích thông tin cọc từ nguồn Khay ví / Thẻ ví (không lấy từ bảng sổ giao dịch hay biểu mẫu có alert).
    has_form = any(isinstance(r, Mapping) and r.get("role") in ("textbox", "combobox") for r in refs)
    ledger = bool(re.search(r"\b(?:PAID|PENDING|FAILED|REFUNDED)\b", text))
    deposit_match = re.search(
        r"(?:mức (?:tiền |đặt )?cọc|số tiền (?:(?:đặt )?cọc|ký quỹ|phải nộp|cần nộp)|tiền (?:đặt )?cọc|khoản cọc|mức ký quỹ)"
        r"[^\d\n]{0,45}\s*([\d]+(?:[., \u00a0]\d{3})*(?:\s*(?:đ|₫|d|vnd))?)",
        text,
        re.I,
    )
    is_wallet_source = (
        not has_form
        and not alerts
        and not ledger
        and (
            bool(deposit_match)
            or bool(re.search(r"thẻ ví|khay ví|số dư đầu phiên", text, re.I))
        )
    )
    if is_wallet_source:
        account = _extract_wallet_account(text)
        if account:
            _put_verified(
                memory,
                "deposit_account",
                account,
                durability="durable",
                channel="dom_text",
                step=step,
                exact_text=account,
            )
        if deposit_match:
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

    # 2. Trích chữ số đầu từ Ngăn thẻ mục lục.
    shelf_match = re.search(
        r"(?:ngăn kệ|số ngăn|chữ số (?:đầu|thứ nhất)|số đầu|mã ngăn|ngăn thẻ(?: đồng)?|hộc thẻ)[^0-9\n]{0,45}\s*([0-9])(?!\d)",
        text,
        re.IGNORECASE,
    )
    if not shelf_match and not has_form and re.search(r"thẻ (?:mục lục|chỉ mục)", text, re.I):
        body_after_close = text.partition("Cất lại")[2] or text
        digits = re.findall(r"\b([0-9])\b", body_after_close)
        if len(digits) == 1:
            shelf_match = re.search(rf"\b({digits[0]})\b", body_after_close)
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

    # 3. Trích mô tả vật phẩm cần tìm trên kệ ảnh.
    cover_req = _extract_cover_request(text, refs, has_form)
    if cover_req:
        _put_unverified(memory, "cover_request", cover_req, step=step)

    # 4. Theo dõi vị trí sách vừa mở cận cảnh + phát hiện mã khóa sai để đổi sang cuốn khác.
    pos_match = re.search(r"vị trí\s+([1-9])\b", text.partition("Cất lại")[2] or "", re.I)
    if pos_match and re.search(r"\bLC-\d+\b", text) and not has_form:
        memory["last_inspected_slot"] = pos_match.group(1)

    progress = memory.get("progress_log") or {}
    completed = progress.get("rooms_completed") or []
    attempts = progress.get("tried_actions_log") or memory.get("tried_actions_log") or []
    candidate = next(
        (x for x in memory["unverified_hypotheses"] if isinstance(x, dict) and x.get("key") == "stamp_code"),
        None,
    )

    alert_joined = " ".join(str(a) for a in alerts).casefold()
    if candidate and ("chưa bật được chốt" in alert_joined or "wrong_combination" in alert_joined or "sai mã" in alert_joined):
        wrong_stamps = list(memory.get("wrong_stamps") or [])
        if candidate["value"] not in wrong_stamps:
            wrong_stamps.append(candidate["value"])
        memory["wrong_stamps"] = wrong_stamps
        last_slot = str(memory.get("last_inspected_slot") or "")
        if last_slot:
            wrong_slots = list(memory.get("wrong_slots") or [])
            if last_slot not in wrong_slots:
                wrong_slots.append(last_slot)
            memory["wrong_slots"] = wrong_slots
        memory["unverified_hypotheses"].remove(candidate)
        candidate = None

    if candidate and len(completed) > candidate.get("completed_before", len(completed)):
        last = attempts[-1] if attempts else {}
        if last.get("ok") and re.search(
            r"mở chốt|mở kh[oó][aá]|mở (?:hộp|két)|xác nhận (?:mã|tổ hợp)",
            str(last.get("name", "")),
            re.I,
        ):
            _put_verified(
                memory,
                "stamp_code",
                candidate["value"],
                step=step,
                durability="durable",
                channel="progress_log",
            )
            memory["unverified_hypotheses"].remove(candidate)
            candidate = None

    carried = re.search(r"ấn bản đang cầm:\s*(LC-\d+)", text, re.I)
    stamps = set(re.findall(r"\bLC-\d+\b", text))
    stamp_match = re.search(r"\bLC-\d+\b", text) if len(stamps) == 1 else None
    unlocked = re.search(r"đã mở kh[oó][aá]|mở khóa thành công", text, re.I)
    locked = re.search(r"đang kh[oó][aá]|chưa mở", text, re.I)
    if (carried or (stamp_match and unlocked)) and not locked and not has_form:
        stamp = carried[1] if carried else stamp_match[0]
        _put_verified(
            memory,
            "stamp_code",
            stamp,
            durability="durable",
            channel="dom_text",
            step=step,
            exact_text=stamp,
        )
        if candidate and candidate in memory["unverified_hypotheses"]:
            memory["unverified_hypotheses"].remove(candidate)
    elif stamp_match and not has_form and not memory["verified_facts"].get("stamp_code"):
        if stamp_match[0] not in (memory.get("wrong_stamps") or []):
            _put_unverified(memory, "stamp_code", stamp_match[0], step=step)
            memory["unverified_hypotheses"][-1]["completed_before"] = len(completed)

    # 5. Nhóm phép thử D: Khi có alert/form_rebuilt/aria_invalid, hạ trạng thái ephemeral sang needs_reverify.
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
    elif any("đã điền lại" in str(s).casefold() for s in statuses):
        memory["_form_dirty"] = False
    return memory
