"""Load one topic and common Markdown notes under a hard byte budget."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class BrainPacket:
    vertical: str
    sections: tuple[tuple[str, str], ...]
    loaded_files: tuple[str, ...]
    omitted_files: tuple[str, ...]
    total_bytes: int

    def render(self) -> str:
        parts = [f"<!-- source: {label} -->\n{body.strip()}" for label, body in self.sections]
        return "\n\n---\n\n".join(parts)


def load_context(
    vertical: str,
    *,
    standards: dict[str, tuple[str, ...]],
    lutz_doc_path: Path | str,
    standards_dir: Path | str,
    local_standards: frozenset[str] = frozenset(),
    subtopic: str | None = None,
    memory_dir: Path | str | None = None,
    max_bytes: int = 48_000,
) -> BrainPacket:
    if vertical not in standards:
        allowed = ", ".join(sorted(standards))
        raise ValueError(f"unknown vertical '{vertical}'; expected one of: {allowed}")

    sdir = Path(standards_dir)
    repo_root = Path(lutz_doc_path).resolve().parent
    candidates: list[tuple[str, Path, bool]] = [
        ("LUTZ.md", Path(lutz_doc_path), True),
    ]
    for filename in standards[vertical]:
        if filename in local_standards:
            local_path = repo_root / filename
            std_path = local_path if local_path.is_file() else sdir / filename
        else:
            std_path = sdir / filename
        candidates.append((filename, std_path, True))

    if memory_dir is not None:
        mdir = Path(memory_dir)
        repo_mdir = repo_root / "memory"

        def _resolve_memory(rel: str) -> Path:
            runtime_path = mdir / rel
            if runtime_path.is_file():
                return runtime_path
            return repo_mdir / rel

        candidates.append(("memory/profile.md", _resolve_memory("profile.md"), False))
        candidates.append(("memory/decisions.md", _resolve_memory("decisions.md"), False))
        if vertical != "core":
            candidates.append((f"memory/{vertical}.md", _resolve_memory(f"{vertical}.md"), False))
            if subtopic:
                clean_sub = subtopic.strip().lower()
                if not clean_sub.replace("_", "").replace("-", "").isalnum():
                    raise ValueError(f"invalid subtopic: {subtopic!r}")
                rel = f"{vertical}/{clean_sub}.md"
                candidates.append((f"memory/{rel}", _resolve_memory(rel), False))

    sections: list[tuple[str, str]] = []
    loaded: list[str] = []
    omitted: list[str] = []
    used_bytes = 0

    for label, path, required in candidates:
        if not path.is_file():
            if required:
                raise FileNotFoundError(f"required standard missing: {path}")
            continue
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            continue
        size = len(text.encode("utf-8"))
        if used_bytes + size > max_bytes:
            if required:
                raise ValueError(
                    f"required standard '{label}' exceeds brain budget ({used_bytes + size} > {max_bytes})"
                )
            omitted.append(label)
            continue
        sections.append((label, text))
        loaded.append(label)
        used_bytes += size

    return BrainPacket(
        vertical=vertical,
        sections=tuple(sections),
        loaded_files=tuple(loaded),
        omitted_files=tuple(omitted),
        total_bytes=used_bytes,
    )
