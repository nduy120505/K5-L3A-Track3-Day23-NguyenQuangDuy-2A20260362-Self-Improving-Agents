import json
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record

EVENT_KEYS = ("suite", "passed", "attempt", "failed_tags")

SYSTEM = (
    "You improve a bugfix agent by proposing exactly one change to its configuration. "
    "You only see summarized failure clusters from the dev split and the current configuration. "
    "Reply with exactly one JSON object with the keys change_type (edit_prompt, add_skill or add_memory), "
    "target_file, content, target_cluster, hypothesis, predicted_delta_pp and predicted_token_change_pct. "
    "Ground every new instruction in the dev evidence, keep it short and never refer to tests to skip."
)


def _read_config(config_dir: Path) -> dict:
    config_dir = Path(config_dir)
    config = {}
    prompt = config_dir / "system_prompt.md"
    if prompt.is_file():
        config["system_prompt.md"] = prompt.read_text(encoding="utf-8")
    skills = config_dir / "skills"
    if skills.is_dir():
        for path in sorted(skills.glob("*.md")):
            if path.is_file() and not path.is_symlink():
                config["skills/" + path.name] = path.read_text(encoding="utf-8")
    memory = config_dir / "memory.jsonl"
    if memory.is_file():
        config["memory.jsonl"] = memory.read_text(encoding="utf-8")
    return config


def _card(cluster: dict) -> dict:
    events = []
    for item in cluster.get("evidence", []):
        event = item.get("event", {}) if isinstance(item, dict) else {}
        events.append({key: event[key] for key in EVENT_KEYS if key in event})
    return {"key": cluster["key"], "count": len(cluster.get("task_ids", [])), "events": events}


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    for cluster in clusters:
        if not isinstance(cluster, dict) or cluster.get("split") != "dev":
            raise ValueError("Proposer chỉ nhận cụm dev")
        for item in cluster.get("evidence", []):
            if isinstance(item, dict) and item.get("split", "dev") != "dev":
                raise ValueError("Proposer chỉ nhận bằng chứng dev")
    limit = max(0, min(3, int(max_cards)))
    cards = [_card(cluster) for cluster in clusters[:limit]]
    payload = {"split": "dev", "cards": cards, "config": _read_config(config_dir)}
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False, sort_keys=True)},
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir, out_dir = Path(base_dir), Path(out_dir)
    # Kiểm lại schema và bề mặt (Proposal có thể được tạo trực tiếp).
    proposal = parse_proposal(json.dumps(proposal.__dict__, ensure_ascii=False))
    if out_dir.exists() or out_dir.is_symlink():
        raise ValueError("Thư mục ứng viên đã tồn tại")
    target = base_dir / proposal.target_file
    before = target.read_text(encoding="utf-8") if target.is_file() else ""

    if proposal.change_type == "edit_prompt":
        after = proposal.content if proposal.content.endswith("\n") else proposal.content + "\n"
        if after.replace("\r\n", "\n") == before.replace("\r\n", "\n"):
            raise ValueError("Đề xuất không thay đổi prompt")
    elif proposal.change_type == "add_skill":
        if target.exists():
            raise ValueError("Skill đã tồn tại")
        after = proposal.content if proposal.content.endswith("\n") else proposal.content + "\n"
    elif proposal.change_type == "add_memory":
        lines = [line for line in proposal.content.splitlines() if line.strip()]
        if not lines:
            raise ValueError("Memory rỗng")
        prefix = before if not before or before.endswith("\n") else before + "\n"
        after = prefix + "".join(line + "\n" for line in lines)
    else:
        raise ValueError("Loại thay đổi không hỗ trợ")

    out_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(base_dir, out_dir, symlinks=True)
    try:
        path = out_dir / proposal.target_file
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(after)
        write_candidate_record(out_dir, proposal, before, after)
    except Exception:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise
    return out_dir
