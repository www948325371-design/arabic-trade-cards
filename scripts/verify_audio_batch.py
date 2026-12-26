#!/usr/bin/env python3
"""校验全量词库音频，并把路径/时长/哈希回填到 lexicon.json。

用法：
  python3 scripts/verify_audio_batch.py --check
  python3 scripts/verify_audio_batch.py --apply
  python3 scripts/verify_audio_batch.py --apply --limit 200

支持 mp3/m4a/aac/wav/ogg；时长优先用 mutagen，缺失时用 ffprobe。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEXICON = ROOT / "lexicon.json"
MANIFEST = ROOT / "audio" / "audio-manifest.json"
APP_VERSION = "14.2.2"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def duration_ffprobe(path: Path):
    if not shutil.which("ffprobe"):
        return None
    try:
        out = subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path)
        ], stderr=subprocess.DEVNULL, text=True).strip()
        return float(out) * 1000 if out else None
    except Exception:
        return None


def duration_mutagen(path: Path):
    try:
        from mutagen import File
        audio = File(str(path))
        if audio is not None and getattr(audio.info, "length", None):
            return float(audio.info.length) * 1000
    except Exception:
        pass
    return None


def inspect(path: Path, kind: str) -> dict:
    if not path.exists():
        return {"exists": False, "status": "missing", "duration_ms": None, "sha256": None, "size": 0, "errors": ["文件不存在"]}
    size = path.stat().st_size
    errors = []
    if size < 1024:
        errors.append("文件过小，可能是空音频或损坏文件")
    dur = duration_mutagen(path) or duration_ffprobe(path)
    if dur is None:
        errors.append("无法读取时长；请安装 mutagen 或 ffmpeg")
    return {
        "exists": True,
        "status": "invalid" if errors else "ready",
        "duration_ms": round(dur, 1) if dur else None,
        "sha256": sha256(path),
        "size": size,
        "errors": errors,
    }


def audio_rel(entry: dict, kind: str) -> str | None:
    wid = str(entry.get("id") or "")
    if kind == "word":
        return entry.get("word_audio") or f"audio/words/{wid}.mp3"
    return entry.get("example_audio") or f"audio/examples/{wid}-example.mp3"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    lex = json.loads(LEXICON.read_text(encoding="utf-8"))
    entries = lex.get("entries") or lex.get("words") or []
    if args.limit > 0:
        entries = entries[: args.limit]

    report = []
    ready_words = ready_examples = 0
    for entry in entries:
        row = {"id": entry.get("id"), "word": entry.get("ar"), "example": entry.get("example_ar")}
        for kind in ("word", "example"):
            rel = audio_rel(entry, kind)
            path = ROOT / rel if rel else None
            result = inspect(path, kind) if path else {"exists": False, "status": "missing", "errors": ["未配置路径"]}
            row[f"{kind}_audio"] = rel
            row[f"{kind}_result"] = result
            entry[f"{kind}_audio_status"] = result["status"]
            entry[f"{kind}_audio_duration_ms"] = result["duration_ms"]
            entry[f"{kind}_audio_sha256"] = result["sha256"]
            if result["status"] == "ready":
                if kind == "word":
                    ready_words += 1
                else:
                    ready_examples += 1
        report.append(row)

    summary = {
        "total": len(entries),
        "ready_words": ready_words,
        "ready_examples": ready_examples,
        "missing_words": len(entries) - ready_words,
        "missing_examples": len(entries) - ready_examples,
        "items": report,
    }
    MANIFEST.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "items"}, ensure_ascii=False, indent=2))

    if args.apply:
        for entry in entries:
            if entry.get("word_audio_status") == "ready":
                entry["word_audio"] = audio_rel(entry, "word")
                entry["word_audio_duration_ms"] = entry.get("word_audio_duration_ms")
                entry["word_audio_sha256"] = entry.get("word_audio_sha256")
            if entry.get("example_audio_status") == "ready":
                entry["example_audio"] = audio_rel(entry, "example")
                entry["example_audio_duration_ms"] = entry.get("example_audio_duration_ms")
                entry["example_audio_sha256"] = entry.get("example_audio_sha256")
        lex["app_version"] = APP_VERSION
        LEXICON.write_text(json.dumps(lex, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"已回填 {ready_words} 个单词、{ready_examples} 个例句音频字段。")
    elif not args.check:
        print("未指定 --check 或 --apply；默认只校验。")


if __name__ == "__main__":
    main()
