#!/usr/bin/env python3
"""首批音频生成器。

默认使用 edge-tts 的阿拉伯语神经网络音色，无需 API Key。
单词使用略慢语速，例句使用标准语速；已存在且非空的文件默认跳过。

用法：
  python3 scripts/generate_audio_batch.py --dry-run
  python3 scripts/generate_audio_batch.py --provider edge-tts
  python3 scripts/generate_audio_batch.py --provider edge-tts --force
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BATCH = ROOT / "audio" / "batch-001-100.json"

DEFAULT_VOICE = "ar-SA-HamedNeural"
WORD_RATE = "-5%"
EXAMPLE_RATE = "+0%"
MAX_RETRIES = 4


def safe_id(value: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", value.lower()).strip("-") or "word"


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


def synthesize(text: str, out_path: Path, provider: str, voice: str, rate: str) -> None:
    if provider == "edge-tts":
        asyncio.run(synthesize_edge(text, out_path, voice, rate))
        return
    raise SystemExit(
        f"尚未接入 {provider} 的真实 TTS。请在 synthesize() 中填写官方 SDK/HTTP 调用；"
        f"目标文件：{out_path}。不要用浏览器 speechSynthesis 冒充高质量音频。"
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="edge-tts", choices=["manual", "edge-tts", "tencent", "aliyun", "openai-compatible"])
    ap.add_argument("--voice", default=DEFAULT_VOICE)
    ap.add_argument("--word-rate", default=WORD_RATE)
    ap.add_argument("--example-rate", default=EXAMPLE_RATE)
    ap.add_argument("--force", action="store_true", help="覆盖已存在的音频")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    data = json.loads(BATCH.read_text(encoding="utf-8"))
    items = data["items"]
    print(f"批次：{data['batch']}，词条：{len(items)}，预计音频：{len(items) * 2}")
    print(f"音色：{args.voice}；单词语速：{args.word_rate}；例句语速：{args.example_rate}")

    failed: list[str] = []
    for index, item in enumerate(items, 1):
        wid = safe_id(item["id"])
        targets = [
            ("word", item["word"], ROOT / item["word_audio"], args.word_rate),
            ("example", item.get("example", ""), ROOT / item["example_audio"], args.example_rate),
        ]
        for kind, text, path, rate in targets:
            if not text:
                continue
            if path.exists() and path.stat().st_size > 0 and not args.force:
                print(f"SKIP {path.relative_to(ROOT)}")
                continue
            print(f"[{index}/{len(items)}] {kind} {path.relative_to(ROOT)} <- {text}")
            if args.dry_run:
                continue
            try:
                synthesize(text, path, args.provider, args.voice, rate)
            except Exception as exc:  # noqa: BLE001
                failed.append(str(path.relative_to(ROOT)))
                print(f"ERROR {path.relative_to(ROOT)}: {exc}", file=sys.stderr)

    if failed:
        print(f"失败 {len(failed)} 个：", file=sys.stderr)
        for path in failed:
            print(f"  {path}", file=sys.stderr)
        return 1
    print("全部音频生成完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
