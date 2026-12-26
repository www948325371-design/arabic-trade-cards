#!/usr/bin/env python3
"""首批 100 条音频生成器。

默认只生成“任务清单”，不会调用任何付费服务，也不会伪造音频。
接入腾讯云/阿里云/OpenAI 兼容 TTS 后，把 synthesize() 替换为真实接口即可。

用法：
  python3 scripts/generate_audio_batch.py --dry-run
  python3 scripts/generate_audio_batch.py --provider tencent --secret-id ... --secret-key ...

输出：
  audio/words/<id>.mp3
  audio/examples/<id>-example.mp3
  audio/manifest.json
"""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BATCH = ROOT / 'audio' / 'batch-001-100.json'

def safe_id(value: str) -> str:
    return re.sub(r'[^a-z0-9_-]+', '-', value.lower()).strip('-') or 'word'

def synthesize(text: str, out_path: Path, provider: str, voice: str, rate: float) -> None:
    raise SystemExit(
        f'尚未接入 {provider} 的真实 TTS。请在 synthesize() 中填写官方 SDK/HTTP 调用；'
        f'目标文件：{out_path}。不要用浏览器 speechSynthesis 冒充高质量音频。'
    )

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--provider', default='manual', choices=['manual','tencent','aliyun','openai-compatible'])
    ap.add_argument('--voice', default='')
    ap.add_argument('--rate', type=float, default=0.95)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    data = json.loads(BATCH.read_text(encoding='utf-8'))
    items = data['items']
    print(f'批次：{data["batch"]}，词条：{len(items)}，预计音频：{len(items)*2}')
    for item in items:
        wid = safe_id(item['id'])
        targets = [
            (item['word'], ROOT / item['word_audio']),
            (item.get('example',''), ROOT / item['example_audio']),
        ]
        for text, path in targets:
            if not text:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.stat().st_size > 0:
                print(f'SKIP {path.relative_to(ROOT)}')
                continue
            print(f'PENDING {path.relative_to(ROOT)} <- {text}')
            if not args.dry_run:
                synthesize(text, path, args.provider, args.voice, args.rate)
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
