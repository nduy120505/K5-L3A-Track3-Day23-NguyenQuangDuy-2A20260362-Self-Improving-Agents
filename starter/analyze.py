import json
from dataclasses import dataclass
from pathlib import Path


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def _require_dev(row) -> None:
    if not isinstance(row, dict) or row.get("split") != "dev":
        raise SplitError("Trace phải chỉ gồm dòng split dev")


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    text = Path(path).read_text(encoding="utf-8")
    rows = []
    for line in text.splitlines():
        if not line.strip():
            continue
        rows.append(json.loads(line))  # json.JSONDecodeError là ValueError
    for row in rows:
        _require_dev(row)
    return rows


def _first_tag(row) -> str | None:
    tags = row.get("failed_tags") or []
    if tags:
        return tags[0]
    for event in row.get("events") or []:
        if isinstance(event, dict) and event.get("type") == "test_result" and event.get("failed_tags"):
            return event["failed_tags"][0]
    return None


def _evidence_events(row) -> list[dict]:
    events = [e for e in row.get("events") or []
              if isinstance(e, dict) and e.get("type") == "test_result"]
    failing = [e for e in events if e.get("passed") is False]
    return failing or events


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if type(min_size) is not int or min_size < 1:
        raise ValueError("min_size phải là số nguyên ≥ 1")
    for row in rows:
        _require_dev(row)

    groups: dict[str, dict[str, list[dict]]] = {}
    for row in rows:
        if row.get("passed") is not False:
            continue
        tag = _first_tag(row)
        if not tag or not row.get("family") or not row.get("task_id"):
            continue
        key = f"{row['family']}:{tag}"
        per_task = groups.setdefault(key, {})
        events = per_task.setdefault(row["task_id"], [])
        for event in _evidence_events(row):
            if event not in events:
                events.append(event)

    clusters = []
    for key, per_task in groups.items():
        task_ids = sorted(per_task)
        evidence = [{"task_id": task_id, "split": "dev", "event": event}
                    for task_id in task_ids for event in per_task[task_id]]
        if len(task_ids) < min_size or len(evidence) < 2:
            continue
        clusters.append(Cluster(key=key, task_ids=task_ids, evidence=evidence))
    clusters.sort(key=lambda c: (-len(c.task_ids), c.key))
    return clusters
