"""口播转写（faster-whisper，带逐字时间戳）。
用法：python3 asr.py <音频或视频> [--model small|large-v3-turbo] [--lang zh] [--prompt "领域提示"] [--out x.json]
输出 JSON：[{start, end, text, words:[{s, e, w}]}]，并在终端打印带时间码的逐句文本。
提示：--prompt 写上题材和专有名词（品牌、型号、地名），能显著减少同音错字；
      large-v3-turbo 更准但更慢；国内下载模型前设 HF_ENDPOINT=https://hf-mirror.com（本脚本默认已设）。
短片段复核：python3 asr.py <音频或视频> --clip 23.6-27.7 --clip 72.5-76 ...
      只转写这几段（模型只加载一次，关掉 VAD），每段打印一行，不写 JSON。
      用来确认切点前后有没有残字、预告/金句的源区间对不对，比整条重转快得多。
注意：整条转写的时间戳会漂 0.1–0.3s，长上下文里会多出语气词（"啊"），
      静音/音乐段会编出不存在的话（如"优优独播剧场"）。凡是要定切点的地方，用 --clip 复核。
"""
import json, os, sys
import compat  # noqa: F401  跨平台：Windows 上输出用 UTF-8

os.environ.setdefault('HF_ENDPOINT', 'https://hf-mirror.com')


def main():
    args = sys.argv[1:]
    opt = {'--model': 'small', '--lang': 'zh', '--prompt': '以下是普通话口播。', '--out': None}
    for k in list(opt):
        if k in args:
            i = args.index(k); opt[k] = args[i + 1]; del args[i:i + 2]
    clips = []
    while '--clip' in args:
        i = args.index('--clip'); clips.append([float(v) for v in args[i + 1].split('-')]); del args[i:i + 2]
    src = args[0]
    out = opt['--out'] or os.path.splitext(src)[0] + '.asr.json'
    from faster_whisper import WhisperModel
    m = WhisperModel(opt['--model'], device='cpu', compute_type='int8', cpu_threads=os.cpu_count() or 4)
    if clips:
        import subprocess, warnings
        import numpy as np
        warnings.filterwarnings('ignore', category=RuntimeWarning)   # faster-whisper 特征提取的 matmul 警告，无害
        for a, b in clips:
            raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(a), '-t', str(b - a), '-i', src, '-ac', '1',
                                  '-ar', '16000', '-f', 'f32le', '-'], capture_output=True, check=True).stdout
            segs, _ = m.transcribe(np.frombuffer(raw, np.float32), language=opt['--lang'], vad_filter=False,
                                   initial_prompt=opt['--prompt'])
            print(f'[{a:7.2f} - {b:7.2f}] ' + ''.join(s.text.strip() for s in segs), flush=True)
        return
    segs, info = m.transcribe(src, language=opt['--lang'], word_timestamps=True, vad_filter=True,
                              initial_prompt=opt['--prompt'])
    res = []
    for s in segs:
        res.append({'start': round(s.start, 3), 'end': round(s.end, 3), 'text': s.text.strip(),
                    'words': [{'s': round(w.start, 3), 'e': round(w.end, 3), 'w': w.word} for w in (s.words or [])]})
        print(f'[{s.start:7.2f} - {s.end:7.2f}] {s.text.strip()}', flush=True)
    json.dump(res, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('->', out)


if __name__ == '__main__':
    main()
