#!/usr/bin/env python3
"""校验已生成音频，并把路径/时长/哈希回填到 lexicon.json。

用法：
  python3 scripts/verify_audio_batch.py --check
  python3 scripts/verify_audio_batch.py --apply

--check 只报告；--apply 会修改 github-pages/lexicon.json。
支持 mp3/m4a/aac/wav/ogg；时长优先用 mutagen，缺失时用 ffprobe。
"""
from __future__ import annotations
import argparse, hashlib, json, re, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BATCH = ROOT / 'audio' / 'batch-001-100.json'
LEXICON = ROOT / 'lexicon.json'
MANIFEST = ROOT / 'audio' / 'audio-manifest.json'

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()

def duration_ffprobe(path: Path):
    if not shutil.which('ffprobe'):
        return None
    try:
        out = subprocess.check_output([
            'ffprobe','-v','error','-show_entries','format=duration',
            '-of','default=noprint_wrappers=1:nokey=1',str(path)
        ], stderr=subprocess.DEVNULL, text=True).strip()
        return float(out) * 1000 if out else None
    except Exception:
        return None

def duration_mutagen(path: Path):
    try:
        from mutagen import File
        audio = File(str(path))
        if audio is not None and getattr(audio.info, 'length', None):
            return float(audio.info.length) * 1000
    except Exception:
        pass
    return None

def inspect(path: Path, kind: str, spec: dict):
    if not path.exists():
        return {'exists': False, 'status': 'missing', 'duration_ms': None, 'sha256': None, 'size': 0, 'errors': ['文件不存在']}
    size = path.stat().st_size
    errors = []
    if size < 1024:
        errors.append('文件过小，可能是空音频或损坏文件')
    dur = duration_mutagen(path) or duration_ffprobe(path)
    if dur is None:
        errors.append('无法读取时长；请安装 mutagen 或 ffmpeg')
    else:
        lo = spec.get(f'min_{kind}_seconds', 0) * 1000
        hi = spec.get(f'max_{kind}_seconds', 999) * 1000
        if dur < lo:
            errors.append(f'时长过短：{dur:.0f}ms < {lo:.0f}ms')
        if dur > hi:
            errors.append(f'时长过长：{dur:.0f}ms > {hi:.0f}ms')
    return {
        'exists': True,
        'status': 'invalid' if errors else 'ready',
        'duration_ms': round(dur, 1) if dur else None,
        'sha256': sha256(path),
        'size': size,
        'errors': errors
    }

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    data = json.loads(BATCH.read_text(encoding='utf-8'))
    spec = data.get('audio_spec', {})
    items = data.get('items', [])
    report = []
    ready_words = ready_examples = 0
    for item in items:
        row = {'id': item['id'], 'word': item.get('word'), 'example': item.get('example')}
        for kind, key, audio_key in [('word','word_audio','word_audio'), ('example','example_audio','example_audio')]:
            rel = item.get(audio_key)
            path = ROOT / rel if rel else None
            result = inspect(path, kind, spec) if path else {'exists': False, 'status': 'missing', 'errors': ['未配置路径']}
            row[f'{kind}_audio'] = rel
            row[f'{kind}_result'] = result
            item[f'{kind}_audio_status'] = result['status']
            item[f'{kind}_audio_duration_ms'] = result['duration_ms']
            item[f'{kind}_audio_sha256'] = result['sha256']
            if result['status'] == 'ready':
                if kind == 'word': ready_words += 1
                else: ready_examples += 1
        report.append(row)
    summary = {
        'batch': data.get('batch'),
        'total': len(items),
        'ready_words': ready_words,
        'ready_examples': ready_examples,
        'missing_words': len(items) - ready_words,
        'missing_examples': len(items) - ready_examples,
        'items': report
    }
    MANIFEST.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    BATCH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k:v for k,v in summary.items() if k != 'items'}, ensure_ascii=False, indent=2))
    if args.apply:
        lex = json.loads(LEXICON.read_text(encoding='utf-8'))
        by_id = {x.get('id'): x for x in lex.get('entries', [])}
        updated = 0
        for item in items:
            w = by_id.get(item['id'])
            if not w:
                continue
            if item.get('word_audio_status') == 'ready':
                w['word_audio'] = item['word_audio']
                w['word_audio_duration_ms'] = item['word_audio_duration_ms']
                w['word_audio_sha256'] = item['word_audio_sha256']
                updated += 1
            if item.get('example_audio_status') == 'ready':
                w['example_audio'] = item['example_audio']
                w['example_audio_duration_ms'] = item['example_audio_duration_ms']
                w['example_audio_sha256'] = item['example_audio_sha256']
        lex['app_version'] = '14.2.1'
        LEXICON.write_text(json.dumps(lex, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(f'已回填 {updated} 个单词音频字段；例句字段随对应条目写入。')
    elif not args.check:
        print('未指定 --check 或 --apply；默认只校验。')

if __name__ == '__main__':
    main()
