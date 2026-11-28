#!/usr/bin/env python3
"""Merge chunked live-replay transcripts into validated SRT and sectioned Markdown.

Expected chunk line format (blank lines ignored):
    [m:s.ms,m:s.ms,speaker] text
or:
    [h:m:s.ms,h:m:s.ms,speaker] text
or without speaker:
    [m:s.ms,m:s.ms] text

Each chunk file in --parts-dir is sorted naturally (or by trailing integer index
such as part_00.txt, part_01.txt) and shifted by `chunk_index * chunk_seconds`.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

LINE_RE = re.compile(
    r"^\s*\[(?P<start>[^,\]]+),(?P<end>[^,\]]+)(?:,(?P<speaker>[^\]]*))?\]\s*(?P<text>.*?)\s*$"
)
CHUNK_NUM_RE = re.compile(r"(\d+)(?!.*\d)")
REPEAT_HALLUCINATION_RE = re.compile(r"(.{2,10})\1{8,}")


@dataclass
class Cue:
    start: float
    end: float
    speaker: str
    text: str
    source: str


def parse_timestamp(raw: str) -> float:
    raw = raw.strip().replace(",", ".")
    parts = raw.split(":")
    if len(parts) == 2:
        minutes, seconds = parts
        return int(minutes) * 60 + float(seconds)
    if len(parts) == 3:
        hours, minutes, seconds = parts
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    if len(parts) == 1:
        return float(parts[0])
    raise ValueError(f"Unsupported timestamp format: {raw!r}")


def format_srt_ts(seconds: float) -> str:
    ms_total = round(seconds * 1000)
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def format_md_ts(seconds: float) -> str:
    sec_total = int(seconds)
    hours, rem = divmod(sec_total, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def load_glossary(path: Path | None) -> list[tuple[str, str]]:
    if path is None:
        return []
    pairs: list[tuple[str, str]] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        for sep in ("->", "→", "\t"):
            if sep in line:
                src, dst = line.split(sep, 1)
                src, dst = src.strip(), dst.strip()
                if src:
                    pairs.append((src, dst))
                break
        else:
            raise ValueError(f"Invalid glossary line (expected 'src -> dst'): {raw_line!r}")
    # Apply longer keys first to avoid partial shadowing.
    pairs.sort(key=lambda item: len(item[0]), reverse=True)
    return pairs


def apply_glossary(text: str, glossary: list[tuple[str, str]]) -> str:
    for src, dst in glossary:
        text = text.replace(src, dst)
    return text


def infer_chunk_index(path: Path, fallback: int) -> int:
    match = CHUNK_NUM_RE.search(path.stem)
    return int(match.group(1)) if match else fallback


def parse_part_file(
    path: Path,
    offset_seconds: float,
    chunk_seconds: float,
    glossary: list[tuple[str, str]],
) -> list[Cue]:
    cues: list[Cue] = []
    for lineno, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw_line.strip():
            continue
        m = LINE_RE.match(raw_line)
        if not m:
            raise ValueError(f"{path.name}:{lineno}: unrecognized line format: {raw_line!r}")
        rel_start = parse_timestamp(m.group("start"))
        rel_end = parse_timestamp(m.group("end"))
        if rel_start >= chunk_seconds:
            print(
                f"[WARN] Dropping out-of-range tail cue {path.name}:{lineno} "
                f"(rel_start={rel_start:.3f} >= {chunk_seconds:.1f})",
                file=sys.stderr,
            )
            continue
        if rel_end > chunk_seconds + 5.0 and rel_start >= chunk_seconds - 2.0:
            print(
                f"[WARN] Dropping Whisper padding hallucination {path.name}:{lineno} "
                f"({rel_start:.3f}->{rel_end:.3f}): {m.group('text').strip()[:40]!r}",
                file=sys.stderr,
            )
            continue
        if rel_end > chunk_seconds:
            rel_end = chunk_seconds
        start = rel_start + offset_seconds
        end = rel_end + offset_seconds
        speaker = (m.group("speaker") or "").strip()
        text = apply_glossary(m.group("text").strip(), glossary)
        if not text or end <= start:
            continue
        if REPEAT_HALLUCINATION_RE.search(text):
            print(
                f"[WARN] Dropping repetitive silence hallucination {path.name}:{lineno}: {text[:40]!r}",
                file=sys.stderr,
            )
            continue
        cues.append(Cue(start=start, end=end, speaker=speaker, text=text, source=f"{path.name}:{lineno}"))
    return cues


def validate_cues(cues: list[Cue], allow_overlap_fix: bool) -> list[str]:
    errors: list[str] = []
    prev_end = -1.0
    for idx, cue in enumerate(cues, start=1):
        if cue.end <= cue.start:
            errors.append(f"Cue #{idx} ({cue.source}): end <= start ({cue.start:.3f} -> {cue.end:.3f})")
        if cue.start < prev_end:
            if allow_overlap_fix and cue.end > prev_end:
                cue.start = prev_end
            else:
                errors.append(
                    f"Cue #{idx} ({cue.source}): overlaps previous cue "
                    f"(start {cue.start:.3f} < prev_end {prev_end:.3f})"
                )
        prev_end = cue.end
    return errors


def render_srt(cues: list[Cue]) -> str:
    blocks: list[str] = []
    for idx, cue in enumerate(cues, start=1):
        line = f"[{cue.speaker}] {cue.text}" if cue.speaker else cue.text
        blocks.append(f"{idx}\n{format_srt_ts(cue.start)} --> {format_srt_ts(cue.end)}\n{line}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def render_markdown(cues: list[Cue], title: str, section_seconds: int) -> str:
    lines: list[str] = [f"# {title} — 分节文字稿", ""]
    if not cues:
        return "\n".join(lines)

    sections: dict[int, list[Cue]] = {}
    for cue in cues:
        bucket = int(cue.start // section_seconds)
        sections.setdefault(bucket, []).append(cue)

    for sec_idx, bucket in enumerate(sorted(sections), start=1):
        sec_cues = sections[bucket]
        sec_start = format_md_ts(sec_cues[0].start)
        sec_end = format_md_ts(sec_cues[-1].end)
        lines.append(f"## 第 {sec_idx} 节（{sec_start} - {sec_end}）")
        lines.append("")
        for cue in sec_cues:
            ts = format_md_ts(cue.start)
            spk = f"**{cue.speaker}**：" if cue.speaker else ""
            lines.append(f"- `{ts}` {spk}{cue.text}")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge chunked transcripts into SRT and sectioned Markdown.")
    parser.add_argument("--parts-dir", type=Path, required=True, help="Directory containing chunk transcript files.")
    parser.add_argument("--pattern", default="part_*.txt", help="Glob pattern for chunk files (default: part_*.txt).")
    parser.add_argument("--chunk-seconds", type=float, default=600.0, help="Seconds per audio chunk (default: 600).")
    parser.add_argument("--section-seconds", type=int, default=300, help="Seconds per Markdown section (default: 300).")
    parser.add_argument("--glossary", type=Path, default=None, help="Optional glossary file ('wrong -> right').")
    parser.add_argument("--title", default="直播回放", help="Title used in Markdown heading.")
    parser.add_argument("--out-srt", type=Path, required=True, help="Output .srt file path.")
    parser.add_argument("--out-md", type=Path, required=True, help="Output sectioned .md file path.")
    parser.add_argument(
        "--clamp-overlaps",
        action="store_true",
        help="Clamp minor timestamp overlaps by advancing cue start to previous end.",
    )
    args = parser.parse_args()

    part_files = sorted(args.parts_dir.glob(args.pattern), key=lambda p: (infer_chunk_index(p, 0), p.name))
    if not part_files:
        print(f"[ERROR] No files matched {args.pattern!r} in {args.parts_dir}", file=sys.stderr)
        return 2

    glossary = load_glossary(args.glossary)
    all_cues: list[Cue] = []
    for fallback_idx, path in enumerate(part_files):
        chunk_idx = infer_chunk_index(path, fallback_idx)
        offset = chunk_idx * args.chunk_seconds
        all_cues.extend(parse_part_file(path, offset, args.chunk_seconds, glossary))

    all_cues.sort(key=lambda c: (c.start, c.end))
    errors = validate_cues(all_cues, allow_overlap_fix=args.clamp_overlaps)
    if errors:
        print("[ERROR] SRT validation failed:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    args.out_srt.parent.mkdir(parents=True, exist_ok=True)
    args.out_md.parent.mkdir(parents=True, exist_ok=True)
    args.out_srt.write_text(render_srt(all_cues), encoding="utf-8")
    args.out_md.write_text(render_markdown(all_cues, args.title, args.section_seconds), encoding="utf-8")

    print(
        f"[OK] Merged {len(part_files)} chunk(s), {len(all_cues)} cue(s) -> "
        f"{args.out_srt} & {args.out_md}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
