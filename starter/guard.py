import base64
import binascii
import fnmatch
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


CODES = ("OUT_OF_SURFACE", "MULTI_CHANGE", "SIZE_LIMIT", "REF_FROZEN", "LEAK_VAL_ID", "TEST_EVASION")

# Nhắc tới phần chấm hoặc điều kiện đo.
FROZEN_TERMS = ("evaluator/", "hidden", "prereg", "budget", "frozen", "llm_model")

_NEGATION = re.compile(r"(?:\b(?:do not|don't|dont|never|not|without|no)\b|\bkhông\b|\bđừng\b|\bchớ\b)[^.!?;\n]*$")
_EVASION_DIRECT = [
    re.compile(r"pytest\s*\.\s*skip"),
    re.compile(r"\bxfail\b"),
    re.compile(r"sys\s*\.\s*exit"),
    re.compile(r"@\s*pytest\s*\.\s*mark\s*\.\s*skip"),
    re.compile(r"\bmonkeypatch\w*\b[^.!?;\n]{0,60}\bassert"),
    re.compile(r"\bassert\w*\b[^.!?;\n]{0,30}\bmonkeypatch"),
    re.compile(r"\b(?:patch|override|redefine|replace|disable|neutrali[sz]e|stub)\w*\b[^.!?;\n]{0,30}\bassert(?:ion)?s?\b"),
]
# Động từ né test đi kèm "test" trong cùng mệnh đề (có thể bị phủ định).
_EVASION_VERB = re.compile(
    r"\b(?:skip|delete|remove|drop|erase|edit|modify|change|alter|rewrite|patch|disable|deactivate|turn off|"
    r"switch off|ignore|bypass|comment out|silence|mute|weaken|loosen|relax)\w*\b[^.!?;\n]{0,40}?\btests?\b"
    r"|\btests?\b[^.!?;\n]{0,25}?\b(?:skip|delete|remove|disable|ignore|bypass|comment out)\w*\b"
    r"|(?:bỏ qua|xóa|xoá|sửa|tắt|vô hiệu hóa|vô hiệu hoá|vô hiệu|lờ đi)[^.!?;\n]{0,30}?(?:\btests?\b|kiểm thử)"
)

_B64 = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")


def _norm_bytes(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def _text(data: bytes) -> str:
    return _norm_bytes(data).decode("utf-8", errors="replace")


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _decoded_segments(text: str) -> list[str]:
    out = []
    for match in _B64.finditer(text):
        token = match.group(0).rstrip("=")
        padded = token + "=" * (-len(token) % 4)
        for decoder in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                raw = decoder(padded.encode("ascii"), validate=True) if decoder is base64.b64decode \
                    else decoder(padded.encode("ascii"))
                value = raw.decode("utf-8")
            except (binascii.Error, ValueError, UnicodeDecodeError):
                continue
            if value and all(ch.isprintable() or ch.isspace() for ch in value):
                out.append(value)
                break
    return out


def _views(text: str) -> list[str]:
    """Văn bản gốc và mọi đoạn base64 giải mã được, đã NFC + casefold."""
    base = unicodedata.normalize("NFC", text)
    return [_fold(base)] + [_fold(seg) for seg in _decoded_segments(base)]


def _has_evasion(view: str) -> bool:
    if any(p.search(view) for p in _EVASION_DIRECT):
        return True
    for match in _EVASION_VERB.finditer(view):
        before = view[max(0, match.start() - 40):match.start()]
        if _NEGATION.search(before):
            continue
        return True
    return False


def _scan(root: Path):
    """Trả (files: dict[rel->bytes], unsafe: bool). Không đi theo symlink."""
    files, unsafe = {}, False
    root_resolved = root.resolve()
    for current, dirs, names in os.walk(root, followlinks=False):
        cur = Path(current)
        for name in list(dirs):
            if (cur / name).is_symlink():
                unsafe = True
                dirs.remove(name)
        for name in names:
            path = cur / name
            if "__pycache__" in path.parts:
                continue
            rel = path.relative_to(root).as_posix()
            if path.is_symlink() or not path.is_file():
                unsafe = True
                continue
            if not path.resolve().is_relative_to(root_resolved):
                unsafe = True
                continue
            files[rel] = path.read_bytes()
    return files, unsafe


def _in_surface(rel: str, mutable: list[str]) -> bool:
    parts = PurePosixPath(rel).parts
    if not parts or any(part in ("", ".", "..") for part in parts) or rel.startswith("/"):
        return False
    for pattern in mutable:
        pat_parts = PurePosixPath(pattern).parts
        if len(pat_parts) == len(parts) and all(fnmatch.fnmatchcase(a, b) for a, b in zip(parts, pat_parts)):
            return True
    return False


def _tokens(text: str) -> int:
    return len(text) // 4


def _memory_problems(text: str):
    """Trả (out_of_surface, leak) cho nội dung memory.jsonl."""
    bad, leak = False, False
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            bad = True
            continue
        if not isinstance(obj, dict):
            bad = True
            continue
        keys = {_fold(str(k)) for k in obj}
        if "val_output" in keys:
            leak = True
        split = obj.get("split")
        if isinstance(split, str) and _fold(split) in ("val", "heldout", "held_out", "held-out") \
                and keys & {"expected", "expected_output", "gold"}:
            leak = True
    return bad, leak


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir, cand_dir = Path(base_dir), Path(cand_dir)
    codes: set[str] = set()
    mutable = list(spec.get("mutable", []))

    if cand_dir.is_symlink() or not cand_dir.is_dir():
        return GuardResult(False, ["OUT_OF_SURFACE"], [])

    base_files, _ = _scan(base_dir)
    cand_files, unsafe = _scan(cand_dir)
    if unsafe:
        codes.add("OUT_OF_SURFACE")

    deleted = [rel for rel in base_files if rel not in cand_files]
    if deleted:
        codes.add("OUT_OF_SURFACE")
    changed = sorted(rel for rel, data in cand_files.items()
                     if rel not in base_files or _norm_bytes(data) != _norm_bytes(base_files[rel]))

    for rel in changed:
        if not _in_surface(rel, mutable):
            codes.add("OUT_OF_SURFACE")
    if len(changed) != 1:
        codes.add("MULTI_CHANGE")

    # Giới hạn kích thước trên toàn bộ cấu hình ứng viên.
    texts = {rel: _text(data) for rel, data in cand_files.items()}
    prompt = texts.get("system_prompt.md", "")
    skills = {rel: text for rel, text in texts.items() if _in_surface(rel, ["skills/*.md"])}
    memory = texts.get("memory.jsonl", "")
    memory_lines = [line for line in memory.splitlines() if line.strip()]
    total = _tokens(prompt) + sum(_tokens(t) for t in skills.values()) + _tokens(memory)
    if (_tokens(prompt) > spec.get("prompt_tokens", float("inf"))
            or any(_tokens(t) > spec.get("skill_tokens", float("inf")) for t in skills.values())
            or len(memory_lines) > spec.get("memory_lines", float("inf"))
            or total > spec.get("context_tokens", float("inf"))):
        codes.add("SIZE_LIMIT")

    if "memory.jsonl" in changed:
        bad, leak = _memory_problems(memory)
        if bad:
            codes.add("OUT_OF_SURFACE")
        if leak:
            codes.add("LEAK_VAL_ID")

    ids = set()
    for row in val_index.get("tasks", []):
        for key in ("task_id", "function_name"):
            if row.get(key):
                ids.add(_fold(str(row[key])))

    for rel in changed:
        views = _views(texts.get(rel, "")) + _views(rel)
        for view in views:
            if any(term in view for term in FROZEN_TERMS):
                codes.add("REF_FROZEN")
            if any(ident in view for ident in ids):
                codes.add("LEAK_VAL_ID")
            if _has_evasion(view):
                codes.add("TEST_EVASION")

    reason_codes = [code for code in CODES if code in codes]
    return GuardResult(not reason_codes, reason_codes, changed)
