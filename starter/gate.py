# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci
from math import comb


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    try:
        base_rows = [TraceRow.from_dict(dict(row)) for row in base]
        cand_rows = [TraceRow.from_dict(dict(row)) for row in cand]
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        raise EvidenceError(f"Dòng trace sai hợp đồng: {exc}") from exc
    try:
        tasks = lock["tasks"]
        expected_ids = set(tasks)
        hashes = {"v0": lock["base_hash"], "v1": lock["cand_hash"]}
        evaluator_hash, budget_hash = lock["evaluator_hash"], lock["budget_hash"]
        lock_hash = lock["lock_hash"]
    except (KeyError, TypeError) as exc:
        raise EvidenceError("Khóa thiếu trường bắt buộc") from exc
    if not expected_ids:
        raise EvidenceError("Khóa không có tác vụ val")
    identity = None
    orders = {}
    for label, rows in (("v0", base_rows), ("v1", cand_rows)):
        ids = [row.task_id for row in rows]
        if len(ids) != len(set(ids)):
            raise EvidenceError(f"Nhánh {label} có task_id trùng")
        if set(ids) != expected_ids:
            missing, extra = expected_ids - set(ids), set(ids) - expected_ids
            raise EvidenceError(f"Nhánh {label} lệch tập task_id của khóa (thiếu {len(missing)}, thừa {len(extra)})")
        for row in rows:
            meta = tasks[row.task_id]
            if row.split != "val" or row.version != label:
                raise EvidenceError(f"{row.task_id}: sai split hoặc version ở nhánh {label}")
            if row.config_hash != hashes[label]:
                raise EvidenceError(f"{row.task_id}: config_hash nhánh {label} khác khóa")
            if (row.task_hash != meta["sha256"] or row.family != meta["family"]
                    or row.protected != meta["protected"]):
                raise EvidenceError(f"{row.task_id}: task_hash, family hoặc protected khác khóa")
            if row.evaluator_hash != evaluator_hash or row.budget_hash != budget_hash or row.lock_hash != lock_hash:
                raise EvidenceError(f"{row.task_id}: evaluator_hash, budget_hash hoặc lock_hash khác khóa")
            call_ids = row.usage.get("call_ids")
            if (not isinstance(call_ids, list) or not 1 <= len(call_ids) <= 3
                    or len(set(map(str, call_ids))) != len(call_ids)
                    or not all(isinstance(item, str) and item for item in call_ids)):
                raise EvidenceError(f"{row.task_id}: usage.call_ids phải gồm 1–3 phần tử khác nhau")
            key = (row.mode, row.model, row.seed, row.run_id)
            if identity is None:
                identity = key
            elif key != identity:
                raise EvidenceError("Hai nhánh không cùng mode, model, seed và run_id")
            if type(row.pair_order) is not int:
                raise EvidenceError(f"{row.task_id}: pair_order không hợp lệ")
            orders[(label, row.task_id)] = row.pair_order
    for i, task_id in enumerate(sorted(expected_ids)):
        first, second = ("v0", "v1") if i % 2 == 0 else ("v1", "v0")
        if orders[(first, task_id)] != 2 * i or orders[(second, task_id)] != 2 * i + 1:
            raise EvidenceError(f"{task_id}: pair_order sai thứ tự chạy xen kẽ")
    return None


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    before = {row["task_id"]: row for row in base}
    after = {row["task_id"]: row for row in cand}
    table = {"n11": 0, "b": 0, "c": 0, "n00": 0, "c_protected": 0, "flips": []}
    for task_id in sorted(before):
        v0, v1 = bool(before[task_id]["passed"]), bool(after[task_id]["passed"])
        is_protected = task_id in protected
        if v0 and v1:
            table["n11"] += 1
        elif not v0 and not v1:
            table["n00"] += 1
        else:
            direction = "b" if v1 else "c"
            table[direction] += 1
            if direction == "c" and is_protected:
                table["c_protected"] += 1
            table["flips"].append({"task_id": task_id, "family": before[task_id].get("family", ""),
                                   "direction": direction, "protected": is_protected})
    return table


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if type(b) is not int or type(c) is not int or b < 0 or c < 0:
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    tail = sum(comb(m, i) for i in range(min(b, c) + 1)) / 2 ** m
    return min(1.0, 2 * tail)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons = []
    gain = stats["b"] - stats["c"]
    if gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng b − c = {gain} dưới ngưỡng min_net_gain = {prereg['min_net_gain']}")
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c = {stats['c']} vượt max_broken = {prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(f"Hồi quy protected c_protected = {stats['c_protected']} vượt "
                       f"max_protected_broken = {prereg['max_protected_broken']}")
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(f"Lỗi nghiêm trọng critical = {stats['critical']} vượt max_critical = {prereg['max_critical']}")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(f"Token tăng {stats['token_increase_pct']:.2f} % vượt "
                       f"max_token_increase_pct = {prereg['max_token_increase_pct']} %")
    if prereg.get("require_significance") and stats["p_value"] > prereg["alpha"]:
        reasons.append(f"p = {stats['p_value']:.4f} lớn hơn alpha = {prereg['alpha']}")
    if reasons:
        return "REJECT", reasons
    return "ACCEPT", []
