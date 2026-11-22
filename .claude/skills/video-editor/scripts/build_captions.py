"""Build a branded HyperFrames caption composition from a Whisper word-timestamp JSON.
Usage: build_captions.py cut.json hf/index.html <video_seconds> [--gold HEX --dark HEX --font NAME --cta TEXT]
Video must be at hf/assets/cut.mp4 and font files in hf/assets/fonts/. Portrait 1080x1920, TikTok/Reels safe zone."""
import json, sys, html, argparse
ap = argparse.ArgumentParser(); ap.add_argument("cut_json"); ap.add_argument("out"); ap.add_argument("vdur", type=float)
ap.add_argument("--gold", default="#F5B700"); ap.add_argument("--dark", default="#111111"); ap.add_argument("--font", default="Poppins"); ap.add_argument("--cta", default="+ FOLLOW")
a = ap.parse_args(); cut_json, out, vdur = a.cut_json, a.out, a.vdur
dur = vdur + 0.8  # brand end-card hold
GOLD, BLACK, FONT = a.gold, a.dark, a.font
d = json.load(open(cut_json))
W = [{"t": w["word"].strip(), "s": w["start"], "e": w["end"]} for s in d["segments"] for w in s["words"]]
groups, cur = [], []
for i, w in enumerate(W):
    cur.append(w)
    nxt = W[i+1] if i+1 < len(W) else None
    if len(cur) == 4 or w["t"][-1] in ".,!?" or nxt is None or nxt["s"] - w["e"] >= 0.15:
        groups.append(cur); cur = []
gh, js = [], []
for gi, g in enumerate(groups):
    start = max(0.15, g[0]["s"] - 0.05) if gi == 0 else g[0]["s"] - 0.05
    end = (groups[gi+1][0]["s"] - 0.05) if gi+1 < len(groups) else vdur
    spans = " ".join(f'<span class="w" id="g{gi}w{k}">{html.escape(w["t"].upper())}</span>' for k, w in enumerate(g))
    gh.append(f'<div id="g{gi}" class="clip cap" data-start="{start:.2f}" data-duration="{end-start:.2f}" data-track-index="2">'
              f'<div class="box" id="g{gi}b">{spans}</div></div>')
    js.append(f'tl.fromTo("#g{gi}b",{{scale:0.86,opacity:0}},{{scale:1,opacity:1,duration:0.14,ease:"back.out(2)"}},{start:.2f});')
    for k, w in enumerate(g):
        js.append(f'tl.to("#g{gi}w{k}",{{color:"{GOLD}",scale:1.08,duration:0.06}},{w["s"]:.2f});')
        js.append(f'tl.to("#g{gi}w{k}",{{color:"#FFFFFF",scale:1,duration:0.06}},{max(w["e"], w["s"]+0.12):.2f});')
cta_s = dur - 2.1
page = f'''<!doctype html>
<html lang="en" data-resolution="portrait">
<head><meta charset="UTF-8" /><meta name="viewport" content="width=1080, height=1920" />
<script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
<style>
@font-face {{ font-family: "Poppins"; font-weight: 600; src: url("assets/fonts/Poppins-SemiBold.ttf"); }}
@font-face {{ font-family: "Poppins"; font-weight: 700; src: url("assets/fonts/Poppins-Bold.ttf"); }}
@font-face {{ font-family: "Poppins"; font-weight: 800; src: url("assets/fonts/Poppins-ExtraBold.ttf"); }}
* {{ margin:0; padding:0; box-sizing:border-box; }}
html, body {{ width:1080px; height:1920px; overflow:hidden; background:{BLACK}; font-family:"{FONT}", sans-serif; }}
:root {{ --brand-1:{GOLD}; --brand-2:{BLACK}; }}
.cap {{ position:absolute; left:120px; width:660px; top:1030px; text-align:center; overflow:visible; }}
.box {{ display:inline-block; max-width:660px; background:var(--brand-2); border-radius:28px; padding:22px 34px 26px;
        font-weight:800; font-size:64px; line-height:1.12; color:#fff; box-shadow:0 0 0 6px var(--brand-1); }}
.w {{ display:inline-block; margin:0 0.14em; transform-origin:50% 60%; }}
#cta {{ position:absolute; left:120px; width:660px; top:860px; text-align:center; }}
#ctaPill {{ display:inline-block; background:var(--brand-1); color:var(--brand-2); font-weight:800; font-size:54px;
           padding:14px 46px; border-radius:999px; letter-spacing:2px; }}
</style></head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{dur:.2f}" data-width="1080" data-height="1920">
  <video id="a-roll" class="clip" src="assets/cut.mp4" playsinline data-start="0" data-duration="{vdur:.2f}" data-track-index="0"
    data-has-audio="true" style="position:absolute; inset:0; width:100%; height:100%; object-fit:cover"></video>
  {chr(10).join("  "+g for g in gh)}
  <div id="cta" class="clip" data-start="{cta_s:.2f}" data-duration="{dur-cta_s:.2f}" data-track-index="3"><div id="ctaPill">{html.escape(a.cta)}</div></div>
</div>
<script>
const tl = gsap.timeline({{ paused: true }});
{chr(10).join(js)}
tl.fromTo("#ctaPill",{{y:40,opacity:0}},{{y:0,opacity:1,duration:0.25,ease:"power3.out"}},{cta_s:.2f});
window.__timelines["main"] = tl;
</script>
</body></html>'''
open(out, "w").write(page)
print(len(groups), "caption groups")
