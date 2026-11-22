#!/usr/bin/env python3
"""Find retakes and long pauses in a Whisper word-timestamp JSON, and optionally render the cut.

Usage:
  find_cuts.py transcript.json [--pause 0.5] [--pad 0.1] [--report cuts.md]
               [--keep-json keep.json] [--render source.mp4 --out cut.mp4]

Retake rules (candidates; the editor reviews them):
  * A sentence that ends in (or is followed by) a redo cue ("let's redo that", "start over",
    "one more time", "take two", "let me try that again", "cut that") is dropped together with
    the redo phrase itself.
  * When two consecutive sentences start with the same 3 words (or the first is a short false
    start whose words begin the next one), the earlier one is dropped: last take wins.
Pauses: any gap between kept words longer than --pause seconds is removed, leaving --pad of air.
"""
import argparse
import json
import re
import subprocess
import sys

REDO_CUES = [
    "let's redo that", "lets redo that", "let me redo that", "redo that", "let's do that again",
    "let me start over", "start over", "starting over", "let me try that again", "let me try again",
    "try that again", "one more time", "take two", "take 2", "cut that", "scratch that",
    "let me say that again", "from the top",
]


def norm(w):
    return re.sub(r"[^a-z0-9']", "", w.lower())


def load_words(path):
    data = json.load(open(path))
    words = []
    for seg in data.get("segments", []):
        for w in seg.get("words", []) or []:
            text = w.get("word", w.get("text", "")).strip()
            if text:
                words.append({"text": text, "start": float(w["start"]), "end": float(w["end"])})
    if not words:
        sys.exit("No word timestamps found. Run whisper with --word_timestamps True.")
    return words


def sentences(words, gap=0.7):
    """Split into sentences on end punctuation or a pause >= gap."""
    out, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        nxt = words[i + 1] if i + 1 < len(words) else None
        if w["text"][-1:] in ".?!" or nxt is None or nxt["start"] - w["end"] >= gap:
            out.append(cur)
            cur = []
    return out


def text_of(words, idxs):
    return " ".join(words[i]["text"] for i in idxs)


def find_retakes(words, sents):
    drop, notes = set(), []
    normed = [[norm(words[i]["text"]) for i in s] for s in sents]
    for k, s in enumerate(sents):
        joined = " ".join(normed[k])
        for cue in REDO_CUES:
            if cue in joined:
                # drop the cue sentence, and the previous sentence (the take being redone)
                drop.update(s)
                notes.append(f'Redo cue "{cue}": removed "{text_of(words, s)}"')
                if k > 0 and not set(sents[k - 1]) <= drop:
                    drop.update(sents[k - 1])
                    notes.append(f'  ...and the take before it: "{text_of(words, sents[k - 1])}"')
                break
    # Restarts: a span starting at a phrase boundary that is (almost) repeated word-for-word right
    # after it. "So today I want to show you, so today I want to show you how..." -> drop the first.
    # "I cut the retakes, I cut the pauses" is NOT a retake (the span doesn't repeat in full).
    nw = [norm(w["text"]) for w in words]
    starts = {0} | {i for i in range(1, len(words))
                    if words[i - 1]["text"][-1:] in ".,?!;:-" or words[i]["start"] - words[i - 1]["end"] > 0.15}
    i = 0
    while i < len(words):
        if i in starts and i not in drop:
            for j in range(i + 1, min(i + 25, len(words))):
                L = j - i
                if nw[j] != nw[i] or j + L > len(words) + 1:
                    continue
                matches = sum(1 for k in range(L) if j + k < len(words) and nw[i + k] == nw[j + k])
                need = L if L <= 2 else max(L - 1, -(-4 * L // 5))
                if matches >= need and (L >= 2 or (j in starts)):
                    drop.update(range(i, j))
                    notes.append(f'Restarted sentence at {words[i]["start"]:.1f}s: removed '
                                 f'"{text_of(words, range(i, j))}", kept the take after it')
                    i = j - 1
                    break
        i += 1
    for idx, w in enumerate(words):
        if idx not in drop and w["end"] - w["start"] > 1.0 and len(nw[idx]) < 12:
            notes.append(f'  CHECK {w["start"]:.1f}s: "{w["text"]}" lasts {w["end"] - w["start"]:.1f}s, '
                         'which may be a hidden retake Whisper skipped. Listen and use --drop if so.')
    return drop, notes


def keep_ranges(words, drop, pause, pad, duration=None):
    kept = [w for i, w in enumerate(words) if i not in drop]
    ranges, removed_pause = [], 0.0
    for w in kept:
        s, e = max(0.0, w["start"] - pad), w["end"] + pad
        if ranges and s - ranges[-1][1] <= 0:
            ranges[-1][1] = max(ranges[-1][1], e)
        elif ranges and w["start"] - (ranges[-1][1] - pad) <= pause:
            ranges[-1][1] = e  # short pause: keep it
        else:
            if ranges:
                removed_pause += w["start"] - (ranges[-1][1] - pad)
            ranges.append([s, e])
    if duration:
        ranges = [[s, min(e, duration)] for s, e in ranges if s < duration]
    return ranges, removed_pause


def probe_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", path], capture_output=True, text=True).stdout
    return float(out.strip() or 0)


def render(src, ranges, out, has_video=True):
    parts, labels = [], []
    for i, (s, e) in enumerate(ranges):
        d = e - s
        f = min(0.03, d / 4)
        if has_video:
            parts.append(f"[0:v]trim={s:.3f}:{e:.3f},setpts=PTS-STARTPTS[v{i}]")
        parts.append(f"[0:a]atrim={s:.3f}:{e:.3f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d={f:.3f},afade=t=out:st={d - f:.3f}:d={f:.3f}[a{i}]")
        labels.append((f"[v{i}]" if has_video else "") + f"[a{i}]")
    n = len(ranges)
    parts.append("".join(labels) + f"concat=n={n}:v={1 if has_video else 0}:a=1"
                 + ("[v][a]" if has_video else "[a]"))
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", src, "-filter_complex", ";".join(parts)]
    if has_video:
        cmd += ["-map", "[v]", "-c:v", "libx264", "-preset", "slow", "-crf", "16",
                "-pix_fmt", "yuv420p"]
    cmd += ["-map", "[a]", "-c:a", "aac", "-b:a", "320k", "-ar", "48000",
            "-movflags", "+faststart", out]
    subprocess.run(cmd, check=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("transcript")
    ap.add_argument("--pause", type=float, default=0.5)
    ap.add_argument("--pad", type=float, default=0.1)
    ap.add_argument("--report")
    ap.add_argument("--keep-json")
    ap.add_argument("--drop", default="", help="extra word indexes to drop, e.g. 12-20,33")
    ap.add_argument("--no-retakes", action="store_true")
    ap.add_argument("--render")
    ap.add_argument("--out")
    a = ap.parse_args()

    words = load_words(a.transcript)
    sents = sentences(words)
    drop, notes = (set(), []) if a.no_retakes else find_retakes(words, sents)
    for part in filter(None, a.drop.split(",")):
        lo, _, hi = part.partition("-")
        drop.update(range(int(lo), int(hi or lo) + 1))
    dur = probe_duration(a.render) if a.render else None
    ranges, removed_pause = keep_ranges(words, drop, a.pause, a.pad, dur)
    total = dur or words[-1]["end"]
    new_len = sum(e - s for s, e in ranges)

    lines = ["# Cut report", "", f"Original: {total:.1f}s → edited: {new_len:.1f}s",
             f"Retakes / false starts removed: {len([n for n in notes if not n.startswith('  ')])}",
             f"Pause time removed (gaps > {a.pause}s): {removed_pause:.1f}s", "", "## Retakes"]
    lines += [f"- {n}" for n in notes] or ["- none found"]
    lines += ["", "## Kept text", " ".join(w["text"] for i, w in enumerate(words) if i not in drop),
              "", "## Word index (for --drop)"]
    lines += [f"{i}: {w['start']:.2f}-{w['end']:.2f} {w['text']}" + ("  [CUT]" if i in drop else "")
              for i, w in enumerate(words)]
    report = "\n".join(lines)
    if a.report:
        open(a.report, "w").write(report)
    print("\n".join(lines[:8 + len(notes)]))
    if a.keep_json:
        json.dump({"ranges": ranges, "words": [w for i, w in enumerate(words) if i not in drop]},
                  open(a.keep_json, "w"), indent=1)
    if a.render:
        if not a.out:
            sys.exit("--out is required with --render")
        has_video = bool(subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=index",
             "-of", "csv=p=0", a.render], capture_output=True, text=True).stdout.strip())
        render(a.render, ranges, a.out, has_video)
        print(f"Rendered {a.out}")


if __name__ == "__main__":
    main()
