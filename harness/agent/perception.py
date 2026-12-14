"""Mô-đun [2] — Quan sát DOM & Cây WAI-ARIA thuần túy (`harness/agent/perception.py`, 0 phụ thuộc `memory`)."""
from __future__ import annotations

import re
from typing import Any

from harness.agent import semantics as ui
from harness.runtime.agent_dom import aria_tree, collect_raw, wait_dom_settled
from harness.runtime.types import MAX_SNAPSHOT_CHARS, RefItem, Snapshot

INVISIBLE_OPACITY = 0.05


def observe_page(page: Any, seq: int) -> Snapshot:
    """Thu thập `Snapshot` DOM/WAI-ARIA sạch từ trình duyệt (tách biệt hoàn toàn khỏi Working Memory)."""
    snap_id = f"s{seq}"

    wait_dom_settled(page)
    raw = collect_raw(page, snap_id)
    if raw.get("busy") or int(raw.get("pending_fetch") or 0) > 0:
        wait_dom_settled(page)
        raw = collect_raw(page, snap_id)

    refs: list[RefItem] = []
    for it in raw["items"]:
        if float(it.get("opacity", 1.0)) < INVISIBLE_OPACITY:
            continue
        role = it["role"]
        name = it["accessible_name"]
        region = it["region"]
        fingerprint = it.get("fingerprint") or f"{role}|{name}|{region}"
        refs.append({
            "ref": it["ref"],
            "role": role,
            "name": name,
            "region": region,
            "in_dialog": it["in_dialog"],
            "tag": it["tag"],
            "input_type": it["input_type"],
            "native_id": it["native_id"],
            "autocomplete": it["autocomplete"],
            "aria_invalid": it["aria_invalid"],
            "described_by": it["described_by"],
            "options": it["options"],
            "checked": it["checked"],
            "disabled": bool(it.get("disabled")),
            "href": it["href"],
            "src": it["src"],
            "opacity": it["opacity"],
            "bbox": it["bbox"],
            "fingerprint": fingerprint,
        })

    # Công cụ thị giác của runtime ghép ảnh kệ theo hậu tố "vị trí N".
    # Chuẩn hóa từ số slot trong nhãn ARIA của ảnh (hỗ trợ 2..9 ảnh kệ, không đoán theo thứ tự DOM).
    has_closeup = any(str(r.get("name") or "").startswith("Cất lại:") for r in refs)
    images = [r for r in refs if r["role"] == "img"]
    if len(images) >= 2 and not has_closeup:
        slot_nums = [ui.extract_slot_number(r["name"]) for r in images]
        expected_set = {str(i) for i in range(1, len(images) + 1)}
        if set(slot_nums) == expected_set:
            for image, snum in zip(images, slot_nums):
                if not re.search(rf"vị trí {snum}$", image["name"]):
                    image["name"] = f"{image['name']} · vị trí {snum}"

    # innerText nối nhãn nút Copy với giá trị liền trước trên cùng dòng.
    text = str(raw.get("text") or "")
    if any(r["role"] == "button" and r["name"].casefold().startswith("copy") for r in refs):
        text = re.sub(r"(?<=\w)Copy(?=\s|$)", " Copy", text)
    return {
        "snapshot_id": snap_id,
        "refs": refs,
        "text": text[:MAX_SNAPSHOT_CHARS],
        "ax_tree": aria_tree(page),
        "alerts": list(raw.get("alerts") or []),
        "statuses": list(raw.get("statuses") or []),
        "url": str(raw.get("url") or ""),
    }
