#!/usr/bin/env python3
"""全量词库音频生成器。

默认使用 edge-tts 的阿拉伯语神经网络音色，无需 API Key。
单词使用略慢语速，例句使用标准语速；已存在且非空的文件默认跳过。

用法：
  python3 scripts/generate_audio_batch.py --dry-run
  python3 scripts/generate_audio_batch.py --limit 200
  python3 scripts/generate_audio_batch.py --workers 4
  python3 scripts/generate_audio_batch.py --force
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEXICON = ROOT / "lexicon.json"
AUDIO_DIR = ROOT / "audio"
FAILED_FILE = AUDIO_DIR / "generation-failures.json"

DEFAULT_VOICE = "ar-SA-HamedNeural"
WORD_RATE = "-5%"
EXAMPLE_RATE = "+0%"
MAX_RETRIES = 4


def safe_id(value: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", value.lower()).strip("-") or "word"


def load_entries() -> list[dict]:
    data = json.loads(LEXICON.read_text(encoding="utf-8"))
    entries = data.get("entries") or data.get("words") or []
    if not isinstance(entries, list):
        raise SystemExit("lexicon.json 中没有 entries/words 数组")
    return entries


def target_for(entry: dict, kind: str) -> tuple[str, Path, str] | None:
    wid = safe_id(str(entry.get("id") or ""))
    if not wid:
        return None
    if kind == "word":
        text = entry.get("ar") or entry.get("word") or ""
        rel = entry.get("word_audio") or f"audio/words/{wid}.mp3"
        rate = WORD_RATE
    else:
        text = entry.get("example_ar") or entry.get("example") or ""
        rel = entry.get("example_audio") or f"audio/examples/{wid}-example.mp3"
        rate = EXAMPLE_RATE
    text = str(text or "").strip()
    if not text:
        return None
    return text, ROOT / rel, rate


async def synthesize_edge(text: str, out_path: Path, voice: str, rate: str) -> None:
    import edge_tts

    out_path.parent.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
            await communicate.save(str(out_path))
            if out_path.exists() and out_path.stat().st_size >= 1024:
                return
            raise RuntimeError("生成文件过小，可能为空音频")
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if out_path.exists():
                out_path.unlink(missing_ok=True)
            await asyncio.sleep(min(2**attempt, 10))
    raise RuntimeError(f"edge-tts 生成失败：{last_error}")


async def generate_one(
    semaphore: asyncio.Semaphore,
    text: str,
    path: Path,
    voice: str,
    rate: str,
    force: bool,
) -> tuple[Path, bool, str | None]:
    if not force and path.exists() and path.stat().st_size >= 1024:
        return path, True, None
    async with semaphore:
        try:
            await synthesize_edge(text, path, voice, rate)
            return path, True, None
        except Exception as exc:  # noqa: BLE001
            return path, False, str(exc)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="edge-tts", choices=["edge-tts"])
    ap.add_argument("--voice", default=DEFAULT_VOICE)
    ap.add_argument("--word-rate", default=WORD_RATE)
    ap.add_argument("--example-rate", default=EXAMPLE_RATE)
    ap.add_argument("--workers", type=int, default=3, help="并发任务数，建议 2-4")
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 个词条；0 表示全部")
    ap.add_argument("--force", action="store_true", help="覆盖已存在的音频")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    entries = load_entries()
    if args.limit > 0:
        entries = entries[: args.limit]

    tasks: list[tuple[str, Path, str, str]] = []
    for entry in entries:
        for kind in ("word", "example"):
            target = target_for(entry, kind)
            if target:
                text, path, rate = target
                tasks.append((kind, text, path, rate))

    print(f"词条：{len(entries)}，待检查音频：{len(tasks)}")
    print(f"音色：{args.voice}；单词语速：{args.word_rate}；例句语速：{args.example_rate}")
    print(f"并发：{args.workers}；强制覆盖：{'是' if args.force else '否'}")

    if args.dry_run:
        for kind, text, path, _rate in tasks[:20]:
            print(f"DRY-RUN {kind} {path.relative_to(ROOT)} <- {text[:60]}")
        if len(tasks) > 20:
            print(f"...其余 {len(tasks) - 20} 条省略")
        return 0

    async def run() -> tuple[list[dict], int]:
        semaphore = asyncio.Semaphore(max(1, args.workers))
        coros = [
            generate_one(semaphore, text, path, args.voice, rate, args.force)
            for _kind, text, path, rate in tasks
        ]
        results = await asyncio.gather(*coros, return_exceptions=False)
        failures: list[dict] = []
        skipped = 0
        for (kind, text, path, _rate), (result_path, ok, error) in zip(tasks, results):
            if ok:
                if path.exists() and path.stat().st_size >= 1024:
                    skipped += 1
                continue
            failures.append({
                "kind": kind,
                "path": str(path.relative_to(ROOT)),
                "text": text,
                "error": error,
            })
        return failures, skipped

    failures, skipped = asyncio.run(run())
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    FAILED_FILE.write_text(
        json.dumps({"total": len(tasks), "failed": len(failures), "items": failures}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"完成：成功/已存在 {len(tasks) - len(failures)}，失败 {len(failures)}，失败清单：{FAILED_FILE}")
    if failures:
        for item in failures[:20]:
            print(f"ERROR {item['path']}: {item['error']}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
