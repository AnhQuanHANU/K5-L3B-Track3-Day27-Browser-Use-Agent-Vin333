"""Mô-đun [2] — Quan sát DOM & Cây WAI-ARIA thuần túy (`harness/agent/perception.py`, 0 phụ thuộc `memory`)."""
from __future__ import annotations

import re
from typing import Any

from harness.agent import semantics as ui
from harness.runtime.agent_dom import aria_tree, collect_raw, wait_dom_settled
from harness.runtime.types import MAX_SNAPSHOT_CHARS, RefItem, Snapshot

# Ngưỡng opacity dưới mức này được xem là phần tử tàng hình (bẫy giao diện ẩn khỏi mắt người dùng)
INVISIBLE_OPACITY = 0.05


def observe_page(page: Any, seq: int) -> Snapshot:
    """Thu thập `Snapshot` DOM/WAI-ARIA sạch từ trình duyệt (tách biệt hoàn toàn khỏi Working Memory).

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k Perception   # $0, kiểm lọc opacity & cấu trúc Snapshot

    Bản nền đang chạy (Naive Baseline):
      Gọi ngay `collect_raw(page, snap_id)` và `aria_tree(page)` để luôn trả `Snapshot` hợp lệ không crash,
      NHƯNG cố ý CHƯA chờ `wait_dom_settled(page)` (dễ đọc sớm khi cụm điều khiển đang `aria-busy="true"`)
      và CHƯA lọc bỏ phần tử tàng hình (`opacity < 0.05`) nên Agent có thể thấy và bị dụ bấm nút ẩn.

    Tiêu chí kiểm chứng (Verification Criteria):
      - Hàm nhận đúng 2 tham số `(page, seq)` — tuyệt đối không nhận hay sửa `memory`.
      - Chờ DOM ổn định (`wait_dom_settled` + kiểm `raw["busy"]` / `raw["pending_fetch"]`) trước khi trả kết quả.
      - Loại bỏ 100% phần tử có `opacity < 0.05` khỏi `snapshot["refs"]`.
      - Đính đầy đủ `fingerprint` (`role|name|region`) và giới hạn `len(snapshot["text"]) <= MAX_SNAPSHOT_CHARS`.

    [Lựa chọn kiến trúc · Architecture Choice]:
      Cân bằng thời gian chờ khoảng lặng DOM (số vòng lặp / `timeout_ms` của `wait_dom_settled`) giữa
      độ ổn định khi gặp `aria-busy` với tốc độ toàn phiên, và quyết định có đính ghi chú số phần tử ẩn đã lọc
      vào `snapshot["text"]` hay không.
    """
    snap_id = f"s{seq}"

    # Chờ DOM ổn định trước khi thu thập; nếu vẫn còn busy/pending_fetch thì chờ thêm một nhịp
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

    # Công cụ thị giác của runtime ghép theo hậu tố "vị trí N".
    # Chỉ chuẩn hóa khi ARIA cho đủ sáu số duy nhất, không suy từ thứ tự DOM.
    images = [r for r in refs if r["role"] == "img"]
    slots = [re.search(ui.SLOT, r["name"], re.I) for r in images]
    if len(images) == 6 and {m[1] for m in slots if m} == set("123456"):
        for image, match in zip(images, slots):
            if not image["name"].endswith("vị trí " + match[1]):
                image["name"] += " · vị trí " + match[1]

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
