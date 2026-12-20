# #!/usr/bin/env python3
# """Build every visual asset for the GitHub profile README.

# Generates (all pure SVG + SMIL, no JavaScript, no third-party image services):
#   assets/hero.svg        animated neofetch-style terminal with a dot-raster portrait
#   assets/stack.svg       two-row scrolling tech marquee
#   assets/cards/*.svg     one clickable card per featured repo
#   assets/stats.svg       live counters + language breakdown
# and re-writes the PROJECTS block in README.md.

# Data: pulled live from the GitHub API (set GITHUB_TOKEN for a higher rate limit).
# If the API is unreachable it falls back to data/cache.json, so the build never breaks.

# Usage:
#   python scripts/build.py                 # live data if possible, else cache
#   python scripts/build.py --offline       # cache only
#   python scripts/build.py --photo me.jpg  # portrait from your photo (else a MK monogram)
#   python scripts/build.py --avatar        # portrait from your GitHub avatar
#   python scripts/build.py --invert        # for photos with a light background

# Edit the CONFIG block to change text, featured repos, colors and the tech stack.
# """
# from __future__ import annotations

# import argparse
# import io
# import json
# import math
# import os
# import re
# import urllib.request
# from datetime import datetime
# from html import escape
# from pathlib import Path

# from PIL import Image, ImageDraw, ImageFilter, ImageOps

# ROOT = Path(__file__).resolve().parent.parent
# CACHE = ROOT / "data" / "cache.json"

# # ==========================================================================
# # CONFIG  (edit me)
# # ==========================================================================
# USER = "Mohitkumar2217"

# PROFILE = {
#     "handle": "mohit@nit-srinagar",
#     "title": "mohit@nit-srinagar  --  zsh",
#     "os": "B.Tech CSE · NIT Srinagar '27",
#     "location": "Srinagar, J&K  ·  from Jaipur",
#     "focus": "backend · distributed systems · GenAI",
#     "shell": "C++ · Python · TypeScript · Node.js",
#     "dsa": "1000+ problems solved",
#     "status": "open to SDE internships",
# }

# # Repos to show as cards, in order (names exactly as on GitHub).
# FEATURED = ["Yonghee", "CouldShary", "sudhar-ai", "inquira", "Fasty-Cli", "n8n-clone"]

# STACK_ROWS = [
#     # (direction, seconds per loop, [(label, color), ...])
#     (-1, 46, [("C", "#A8B9CC"), ("C++", "#F34B7D"), ("Python", "#3572A5"), ("TypeScript", "#3178C6"),
#               ("JavaScript", "#F1E05A"), ("Java", "#B07219"), ("Go", "#00ADD8"), ("SQL", "#E38C00")]),
#     (+1, 58, [("React", "#61DAFB"), ("Next.js", "#E6EDF3"), ("Node.js", "#6CC24A"), ("Express", "#E6EDF3"),
#               ("FastAPI", "#05998B"), ("PostgreSQL", "#6D93B8"), ("MongoDB", "#47A248"), ("Redis", "#DC382D"),
#               ("Docker", "#2496ED"), ("AWS", "#FF9900"), ("Linux", "#FCC624"), ("Git", "#F05032")]),
# ]

# BG = "#0D1117"
# BAR = "#161B22"
# BORDER = "#30363D"
# TEXT = "#E6EDF3"
# MUTED = "#8B949E"
# CYAN = "#38BDF8"
# INDIGO = "#818CF8"
# PINK = "#F472B6"
# GREEN = "#3FB950"
# YELLOW = "#E3B341"
# MONO = "'SFMono-Regular', 'JetBrains Mono', Consolas, 'Liberation Mono', Menlo, monospace"
# SANS = "-apple-system, 'Segoe UI', 'Helvetica Neue', Helvetica, Arial, sans-serif"

# LANG_COLORS = {
#     "Python": "#3572A5", "TypeScript": "#3178C6", "JavaScript": "#F1E05A", "C++": "#F34B7D",
#     "C": "#A8B9CC", "Java": "#B07219", "Go": "#00ADD8", "Jupyter Notebook": "#DA5B0B",
#     "HTML": "#E34C26", "CSS": "#8C6BC8", "EJS": "#A91E50", "Shell": "#89E051", "Rust": "#DEA584",
# }

# # ==========================================================================
# # SMIL helpers
# # ==========================================================================
# EPS = 0.0005


# def animate(attr, values, times, dur, repeat=True, tag="animate", extra=""):
#     assert len(values) == len(times), "values/keyTimes length mismatch"
#     assert abs(times[0]) < 1e-9 and abs(times[-1] - 1) < 1e-9, "keyTimes must span 0..1"
#     assert all(a <= b + 1e-12 for a, b in zip(times, times[1:])), "keyTimes must not decrease"
#     v = ";".join(str(x) for x in values)
#     k = ";".join(f"{t:.5f}" for t in times)
#     rep = 'repeatCount="indefinite"' if repeat else 'fill="freeze"'
#     return f'<{tag} attributeName="{attr}" values="{v}" keyTimes="{k}" dur="{dur}s" {rep} {extra}/>'


# class Loop:
#     """Timeline helper for one looping SVG of T seconds."""

#     def __init__(self, T):
#         self.T = T

#     def f(self, s):
#         return max(0.0, min(1.0, s / self.T))

#     def step(self, attr, at, a, b):
#         t = self.f(at)
#         return animate(attr, [a, a, b, b], [0.0, t, min(1.0, t + EPS), 1.0], self.T)

#     def sweep(self, attr, t0, t1, a, b):
#         return animate(attr, [a, a, b, b], [0.0, self.f(t0), self.f(t1), 1.0], self.T)

#     def fade_out(self, start, end):
#         return animate("opacity", [1, 1, 0, 0], [0.0, self.f(start), self.f(end), 1.0], self.T)


# # ==========================================================================
# # Data
# # ==========================================================================
# def gh(url, token=None, payload=None):
#     headers = {"User-Agent": "profile-builder", "Accept": "application/vnd.github+json"}
#     if token:
#         headers["Authorization"] = f"Bearer {token}"
#     data = None
#     if payload is not None:
#         data = json.dumps(payload).encode()
#         headers["Content-Type"] = "application/json"
#     req = urllib.request.Request(url, data=data, headers=headers)
#     with urllib.request.urlopen(req, timeout=25) as r:
#         return json.load(r)


# def fetch_live(token):
#     user = gh(f"https://api.github.com/users/{USER}", token)
#     repos_raw = []
#     for page in (1, 2, 3):
#         chunk = gh(f"https://api.github.com/users/{USER}/repos?per_page=100&page={page}&sort=pushed", token)
#         repos_raw += chunk
#         if len(chunk) < 100:
#             break
#     repos = [{
#         "name": r["name"], "desc": r["description"] or "", "lang": r["language"],
#         "color": LANG_COLORS.get(r["language"] or "", MUTED), "stars": r["stargazers_count"],
#         "fork": r["fork"], "pushed": r["pushed_at"], "languages_url": r["languages_url"],
#     } for r in repos_raw]
#     out = {
#         "user": {"name": user.get("name") or USER, "followers": user["followers"],
#                  "public_repos": user["public_repos"], "created_at": user["created_at"],
#                  "location": user.get("location") or ""},
#         "stars_total": sum(r["stars"] for r in repos if not r["fork"]),
#         "repos": [{k: v for k, v in r.items() if k != "languages_url"} for r in repos],
#     }
#     # byte-weighted language mix across own repos (best effort)
#     try:
#         totals = {}
#         for r in [r for r in repos if not r["fork"]][:40]:
#             for lang, n in gh(r["languages_url"], token).items():
#                 totals[lang] = totals.get(lang, 0) + n
#         s = sum(totals.values()) or 1
#         out["languages"] = [[k, round(v * 100 / s, 2)] for k, v in sorted(totals.items(), key=lambda kv: -kv[1])[:6]]
#     except Exception as exc:
#         print(f"  languages: skipped ({exc})")
#     # contributions in the last year (needs a token with GraphQL access)
#     if token:
#         try:
#             q = {"query": "query($l:String!){user(login:$l){contributionsCollection{contributionCalendar{totalContributions}}}}",
#                  "variables": {"l": USER}}
#             res = gh("https://api.github.com/graphql", token, q)
#             out["contributions_year"] = res["data"]["user"]["contributionsCollection"]["contributionCalendar"]["totalContributions"]
#         except Exception as exc:
#             print(f"  contributions: skipped ({exc})")
#     return out


# def load_data(offline):
#     data = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
#     if offline:
#         print("data: cache only")
#         return data
#     try:
#         live = fetch_live(os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"))
#         data.update({k: v for k, v in live.items() if v is not None})
#         CACHE.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
#         print("data: live from GitHub API (cache refreshed)")
#     except Exception as exc:
#         print(f"data: API unavailable ({exc}); using cache")
#     return data


# # ==========================================================================
# # Small utilities
# # ==========================================================================
# def text(x, y, s, size=14, fill=TEXT, weight=400, anchor="start", family=SANS, extra=""):
#     return (f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
#             f'fill="{fill}" text-anchor="{anchor}" {extra}>{escape(str(s))}</text>')


# def svg_wrap(w, h, title, inner):
#     return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
#             f'role="img" aria-label="{escape(title)}"><title>{escape(title)}</title>{inner}</svg>\n')


# def clean_desc(d):
#     d = re.sub(r"[^\x00-\x7F—–·’“”…]", "", d)          # drop scripts the SVG font may lack
#     d = re.sub(r"^[\s—–\-\"“”]+", "", d).replace("…", "").strip()
#     return d


# def wrap_text(s, width, max_lines):
#     words, lines, cur = s.split(), [], ""
#     for w in words:
#         if len(cur) + len(w) + 1 > width:
#             lines.append(cur)
#             cur = w
#         else:
#             cur = f"{cur} {w}".strip()
#     if cur:
#         lines.append(cur)
#     if len(lines) > max_lines:
#         lines = lines[:max_lines]
#         lines[-1] = lines[-1].rstrip(" ,.;:") + "…"
#     return lines


# def month_year(iso):
#     try:
#         return datetime.fromisoformat(iso.replace("Z", "+00:00")).strftime("%b %Y")
#     except Exception:
#         return ""


# # ==========================================================================
# # Portrait raster
# # ==========================================================================
# def monogram():
#     """White 'MK' on black, drawn from strokes (no fonts needed)."""
#     s = 460
#     img = Image.new("L", (s, s), 0)
#     d = ImageDraw.Draw(img)
#     w = 46
#     d.line([(36, 380), (36, 80), (136, 250), (236, 80), (236, 380)], fill=255, width=w, joint="curve")
#     d.line([(296, 80), (296, 380)], fill=255, width=w)
#     d.line([(296, 245), (418, 80)], fill=255, width=w - 4)
#     d.line([(330, 205), (420, 380)], fill=255, width=w - 4)
#     return img.filter(ImageFilter.GaussianBlur(7))


# def load_portrait(args):
#     """Returns (PIL image, is_photo)."""
#     if args.photo:
#         return Image.open(args.photo), True
#     for ext in ("jpg", "jpeg", "png", "webp"):
#         p = ROOT / "assets" / f"profile.{ext}"
#         if p.exists():
#             return Image.open(p), True
#     if args.avatar:
#         try:
#             req = urllib.request.Request(f"https://github.com/{USER}.png?size=460",
#                                          headers={"User-Agent": "profile-builder"})
#             with urllib.request.urlopen(req, timeout=15) as r:
#                 return Image.open(io.BytesIO(r.read())), True
#         except Exception as exc:
#             print(f"  avatar: skipped ({exc})")
#     return monogram(), False


# def raster(img, cols, rows, photo, invert):
#     img = ImageOps.exif_transpose(img).convert("L")
#     img = ImageOps.fit(img, (cols * 6, rows * 6), method=Image.LANCZOS, centering=(0.5, 0.35))
#     if photo:
#         img = ImageOps.autocontrast(img, cutoff=1)
#     if invert:
#         img = ImageOps.invert(img)
#     img = img.resize((cols, rows), Image.BOX)
#     px = img.load()
#     grid = []
#     for r in range(rows):
#         row = []
#         for c in range(cols):
#             b = (px[c, r] / 255.0) ** (1.35 if photo else 1.0)
#             if photo:  # soft elliptical vignette hides the background
#                 dx, dy = (c + .5) / cols * 2 - 1, (r + .5) / rows * 2 - 1
#                 b *= max(0.0, min(1.0, (1.0 - math.hypot(dx, dy)) / 0.28))
#             row.append(b)
#         grid.append(row)
#     return grid


# # ==========================================================================
# # hero.svg
# # ==========================================================================
# def build_hero(data, args):
#     W, H = 1000, 430
#     T = 24.0
#     L = Loop(T)
#     START = 0.5
#     COLS, ROWS, CELL = 40, 44, 6.4
#     PX, PY = 46, 74
#     TX, FIRST, LH, CW, FS = 352, 98, 22, 8.4, 14
#     FADE0, FADE1 = T - 3.2, T - 1.0

#     img, is_photo = load_portrait(args)
#     grid = raster(img, COLS, ROWS, is_photo, args.invert)

#     # ---- portrait rows revealed by a scanline
#     scan_dur = 4.2
#     rows_svg = []
#     for r, row in enumerate(grid):
#         t_row = START + r / ROWS * scan_dur
#         dots = []
#         for c, b in enumerate(row):
#             if b < 0.10:
#                 continue
#             rad = CELL * 0.5 * (0.28 + 0.85 * b)
#             dots.append(f'<circle cx="{PX + (c + .5) * CELL:.1f}" cy="{PY + (r + .5) * CELL:.1f}" r="{rad:.2f}"/>')
#         if dots:
#             rows_svg.append(f'<g opacity="1">{"".join(dots)}{L.step("opacity", t_row, 0, 1)}</g>')
#     pw, ph = COLS * CELL, ROWS * CELL

#     # ---- terminal text
#     live = data.get("user", {})
#     repos_n = live.get("public_repos", "")
#     stars_n = data.get("stars_total", 0)
#     joined = month_year(live.get("created_at", ""))

#     def kv(k, v, color=TEXT):
#         return [(f"{k:<8}", INDIGO), (v, color)]

#     lines = [
#         ("cmd", "neofetch"),
#         ("out", [(PROFILE["handle"], CYAN)]),
#         ("out", [("-" * len(PROFILE["handle"]), MUTED)]),
#         ("out", kv("OS", PROFILE["os"])),
#         ("out", kv("Host", PROFILE["location"])),
#         ("out", kv("Focus", PROFILE["focus"])),
#         ("out", kv("Shell", PROFILE["shell"])),
#         ("out", kv("Repos", f"{repos_n} public · {stars_n} stars")),
#         ("out", kv("Joined", f"GitHub · {joined}" if joined else "GitHub")),
#         ("out", kv("DSA", PROFILE["dsa"])),
#         ("out", kv("Status", PROFILE["status"], GREEN)),
#     ]
#     defs, body, t = [], [], START
#     for i, (kind, content) in enumerate(lines):
#         y = FIRST + i * LH
#         segs = [("$ ", CYAN), (content, TEXT)] if kind == "cmd" else content
#         n = sum(len(s) for s, _ in segs)
#         dur = max(0.3, len(content) * 0.07) if kind == "cmd" else 0.32
#         gap = 0.5 if kind == "cmd" else 0.18
#         fw = n * CW + 6
#         defs.append(f'<clipPath id="h{i}"><rect x="{TX - 2}" y="{y - 15}" width="{fw:.1f}" height="21">'
#                     f'{L.sweep("width", t, t + dur, 0, round(fw, 1))}</rect></clipPath>')
#         spans = "".join(f'<tspan fill="{c}">{escape(s)}</tspan>' for s, c in segs)
#         body.append(f'<text x="{TX}" y="{y}" font-family="{MONO}" font-size="{FS}" xml:space="preserve" '
#                     f'style="white-space:pre" clip-path="url(#h{i})">{spans}</text>')
#         t += dur + gap

#     # colour blocks + final prompt with blinking cursor
#     by = FIRST + len(lines) * LH - 6
#     palette = ["#FF5F56", "#FFBD2E", GREEN, CYAN, INDIGO, PINK, TEXT, BORDER]
#     for j, c in enumerate(palette):
#         body.append(f'<rect x="{TX + j * 26}" y="{by}" width="22" height="18" rx="3" fill="{c}" opacity="1">'
#                     f'{L.step("opacity", t + j * 0.08, 0, 1)}</rect>')
#     t += len(palette) * 0.08 + 0.3
#     py = by + 46
#     body.append(f'<text x="{TX}" y="{py}" font-family="{MONO}" font-size="{FS}" fill="{CYAN}" xml:space="preserve" '
#                 f'style="white-space:pre" opacity="1">$ {L.step("opacity", t, 0, 1)}</text>')
#     body.append(f'<g opacity="1">{L.step("opacity", t, 0, 1)}<rect x="{TX + 2 * CW:.1f}" y="{py - 12}" width="8" '
#                 f'height="16" fill="{CYAN}"><animate attributeName="opacity" values="1;0;1" dur="1.1s" '
#                 f'repeatCount="indefinite"/></rect></g>')
#     assert t < FADE0 - 0.5, f"hero timeline ({t:.1f}s) too long for loop"

#     y0, y1 = PY, PY + ph
#     scan_t = f'{L.sweep("y", START, START + scan_dur, y0, y1)}'
#     scan_vis = animate("opacity", [0, 1, 1, 0, 0],
#                        [0.0, L.f(START), L.f(START + scan_dur - .1), L.f(START + scan_dur + .25), 1.0], T)
#     corner = (f"M{PX - 12},{PY - 12 + 16} V{PY - 12} H{PX - 12 + 16} "
#               f"M{PX + pw + 12 - 16},{PY - 12} H{PX + pw + 12} V{PY - 12 + 16} "
#               f"M{PX + pw + 12},{PY + ph + 12 - 16} V{PY + ph + 12} H{PX + pw + 12 - 16} "
#               f"M{PX - 12 + 16},{PY + ph + 12} H{PX - 12} V{PY + ph + 12 - 16}")
#     cap = "profile.jpg" if is_photo else "mk.svg"

#     inner = f"""
# <defs>
#  <linearGradient id="dots" gradientUnits="userSpaceOnUse" x1="0" y1="{PY}" x2="0" y2="{PY + ph}"><stop offset="0" stop-color="{CYAN}"/><stop offset="1" stop-color="{INDIGO}"/></linearGradient>
#  <linearGradient id="scan" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{CYAN}" stop-opacity="0"/><stop offset=".5" stop-color="{CYAN}"/><stop offset="1" stop-color="{CYAN}" stop-opacity="0"/></linearGradient>
#  <radialGradient id="glow"><stop offset="0" stop-color="{INDIGO}" stop-opacity=".30"/><stop offset="1" stop-color="{INDIGO}" stop-opacity="0"/></radialGradient>
#  <filter id="blur" x="-10%" y="-400%" width="120%" height="900%"><feGaussianBlur stdDeviation="3"/></filter>
#  <pattern id="crt" width="4" height="4" patternUnits="userSpaceOnUse"><rect width="4" height="1" fill="#fff" opacity=".03"/></pattern>
#  {"".join(defs)}
# </defs>
# <rect width="{W}" height="{H}" fill="#010409"/>
# <rect x="10" y="10" width="980" height="410" rx="12" fill="{BG}" stroke="{BORDER}" stroke-width="1.5"/>
# <path d="M10,46 V22 a12,12 0 0 1 12,-12 H978 a12,12 0 0 1 12,12 V46 Z" fill="{BAR}"/>
# <line x1="10" y1="46" x2="990" y2="46" stroke="{BORDER}"/>
# <circle cx="34" cy="28" r="6.5" fill="#FF5F56"/><circle cx="56" cy="28" r="6.5" fill="#FFBD2E"/><circle cx="78" cy="28" r="6.5" fill="#27C93F"/>
# {text(500, 33, PROFILE["title"], 13, MUTED, anchor="middle", family=MONO)}
# <g opacity="1">{L.fade_out(FADE0, FADE1)}
#  <ellipse cx="{PX + pw / 2}" cy="{PY + ph / 2}" rx="{pw * .75}" ry="{ph * .62}" fill="url(#glow)"><animate attributeName="opacity" values=".55;1;.55" dur="5s" repeatCount="indefinite"/></ellipse>
#  <g fill="url(#dots)">{"".join(rows_svg)}</g>
#  <path d="{corner}" fill="none" stroke="{CYAN}" stroke-width="2" stroke-linecap="round" opacity=".85"/>
#  <g opacity="0">
#   <rect x="{PX - 12}" y="{y0}" width="{pw + 24}" height="4" fill="url(#scan)" filter="url(#blur)">{scan_t}</rect>
#   <rect x="{PX - 12}" y="{y0}" width="{pw + 24}" height="1.5" fill="url(#scan)">{scan_t}</rect>{scan_vis}
#  </g>
#  {text(PX + pw / 2, PY + ph + 36, cap + "  >>  dot-raster " + f"{COLS}x{ROWS}", 12, MUTED, anchor="middle", family=MONO)}
# </g>
# <g opacity="1">{L.fade_out(FADE0, FADE1)}{"".join(body)}</g>
# {text(970, 408, "main  |  utf-8  |  github.com/" + USER, 12, MUTED, anchor="end", family=MONO)}
# <rect x="10" y="10" width="980" height="410" rx="12" fill="url(#crt)"/>
# """
#     return svg_wrap(W, H, f"{data.get('user', {}).get('name', USER)} terminal profile", inner)


# # ==========================================================================
# # stack.svg  (scrolling marquee)
# # ==========================================================================
# def build_stack():
#     W, ROW_H, GAP = 1000, 52, 12
#     rows_svg, y = [], 8
#     for direction, secs, items in STACK_ROWS:
#         pills, x = [], 0
#         for label, color in items:
#             pw = int(len(label) * 8.6 + 48)
#             pills.append(
#                 f'<g transform="translate({x},0)"><rect width="{pw}" height="36" rx="18" fill="#161B22" stroke="{BORDER}"/>'
#                 f'<circle cx="20" cy="18" r="5" fill="{color}"/>'
#                 f'{text(34, 23, label, 14, TEXT, 600, family=SANS)}</g>')
#             x += pw + GAP
#         unit_w = x
#         copies = max(2, math.ceil(W / unit_w) + 1)
#         strip = "".join(f'<g transform="translate({k * unit_w},0)">{"".join(pills)}</g>' for k in range(copies))
#         a, b = (0, -unit_w) if direction < 0 else (-unit_w, 0)
#         rows_svg.append(
#             f'<g transform="translate(0,{y})"><g>{strip}'
#             f'<animateTransform attributeName="transform" type="translate" values="{a} 0;{b} 0" '
#             f'dur="{secs}s" repeatCount="indefinite"/></g></g>')
#         y += ROW_H
#     H = y + 4
#     inner = f"""
# <defs>
#  <linearGradient id="fade" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#000"/><stop offset=".08" stop-color="#fff"/><stop offset=".92" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient>
#  <mask id="m"><rect width="{W}" height="{H}" fill="url(#fade)"/></mask>
# </defs>
# <g mask="url(#m)">{"".join(rows_svg)}</g>"""
#     return svg_wrap(W, H, "Tech stack", inner)


# # ==========================================================================
# # cards/*.svg
# # ==========================================================================
# def build_card(repo, idx):
#     W, H = 316, 160
#     color = repo.get("color") or LANG_COLORS.get(repo.get("lang") or "", MUTED)
#     desc = wrap_text(clean_desc(repo.get("desc", "")) or "No description yet.", 40, 3)
#     delay, D = 0.12 * idx, 1.6
#     a, b = delay / D, (delay + 0.6) / D
#     enter = (animate("opacity", [0, 0, 1, 1], [0, a, b, 1], D, repeat=False) +
#              animate("transform", ["0 10", "0 10", "0 0", "0 0"], [0, a, b, 1], D, repeat=False,
#                      tag="animateTransform", extra='type="translate"'))
#     lines = "".join(text(22, 76 + i * 20, ln, 13, MUTED) for i, ln in enumerate(desc))
#     stars = repo.get("stars", 0)
#     foot_y = 144
#     foot = ""
#     if repo.get("lang"):
#         foot += f'<circle cx="26" cy="{foot_y - 4}" r="5" fill="{color}"/>' + text(38, foot_y, repo["lang"], 12, MUTED)
#     star_x = 38 + (len(repo.get("lang") or "") * 7 + 22 if repo.get("lang") else 0)
#     foot += text(star_x, foot_y, f"★ {stars}", 12, MUTED)
#     foot += text(W - 20, foot_y, month_year(repo.get("pushed", "")), 12, MUTED, anchor="end")
#     name = repo["name"] if len(repo["name"]) <= 24 else repo["name"][:23] + "…"
#     inner = f"""
# <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{color}"/><stop offset="1" stop-color="{INDIGO}"/></linearGradient>
# <filter id="s" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="6" stdDeviation="8" flood-color="#000" flood-opacity=".5"/></filter></defs>
# <g opacity="1" transform="translate(0 0)" filter="url(#s)">{enter}
#  <rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="12" fill="{BAR}" stroke="{BORDER}"/>
#  <rect x="1" y="1" width="{W - 2}" height="4" rx="2" fill="url(#g)"/>
#  <path d="M22,26 h8 l3,4 h13 v14 h-24 z" fill="none" stroke="{color}" stroke-width="1.6" stroke-linejoin="round"/>
#  {text(56, 42, name, 18, TEXT, 700)}
#  {lines}
#  {foot}
# </g>"""
#     return svg_wrap(W, H, f"{repo['name']} repository card", inner)


# # ==========================================================================
# # stats.svg
# # ==========================================================================
# def build_stats(data):
#     W, H = 1000, 250
#     u = data.get("user", {})
#     items = [("Public repos", str(u.get("public_repos", "–"))),
#              ("Stars earned", str(data.get("stars_total", 0))),
#              ("Followers", str(u.get("followers", 0)))]
#     cy = data.get("contributions_year")
#     items.append(("Contributions · 1y", f"{cy:,}") if cy else ("On GitHub since", month_year(u.get("created_at", "")) or "–"))
#     D = 2.2
#     cells = []
#     cw = (W - 80) / len(items)
#     for i, (label, val) in enumerate(items):
#         x = 40 + i * cw
#         d0, d1 = 0.15 * i / D, (0.15 * i + 0.7) / D
#         cells.append(
#             f'<g opacity="1">{animate("opacity", [0, 0, 1, 1], [0, d0, d1, 1], D, repeat=False)}'
#             f'{text(x, 78, val, 40, "url(#acc)", 800)}{text(x, 104, label, 14, MUTED)}'
#             f'<rect x="{x}" y="116" width="{cw - 40:.0f}" height="3" rx="1.5" fill="{BORDER}"/>'
#             f'<rect x="{x}" y="116" width="{cw - 40:.0f}" height="3" rx="1.5" fill="url(#acc)">'
#             f'{animate("width", [0, 0, round(cw - 40), round(cw - 40)], [0, d0, d1 + .3 / D, 1], D, repeat=False)}</rect></g>')
#     langs = data.get("languages") or []
#     bar_x, bar_w, bar_y = 40, W - 80, 166
#     segs, legend, x = [], [], bar_x
#     for i, (name, pct) in enumerate(langs):
#         w = bar_w * pct / 100
#         col = LANG_COLORS.get(name, MUTED)
#         segs.append(f'<rect x="{x:.1f}" y="{bar_y}" width="{max(w - 2, 1):.1f}" height="14" fill="{col}"/>')
#         x += w
#         lx, ly = 40 + (i % 3) * 300, 214 + (i // 3) * 24
#         legend.append(f'<circle cx="{lx + 5}" cy="{ly - 4}" r="5" fill="{col}"/>'
#                       f'{text(lx + 18, ly, f"{name}  {pct:.1f}%", 13, TEXT)}')
#     bar = (f'<clipPath id="bc"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="14" rx="7">'
#            f'{animate("width", [0, 0, bar_w, bar_w], [0, .2 / D, 1.8 / D, 1], D, repeat=False)}</rect></clipPath>'
#            f'<g clip-path="url(#bc)">{"".join(segs)}</g>')
#     H = 214 + (max(0, (len(langs) - 1)) // 3) * 24 + 30
#     inner = f"""
# <defs><linearGradient id="acc" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{CYAN}"/><stop offset="1" stop-color="{INDIGO}"/></linearGradient></defs>
# <rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="14" fill="{BG}" stroke="{BORDER}"/>
# {"".join(cells)}
# {text(40, 150, "Most used languages (by code size)", 12, MUTED, family=MONO)}
# {bar}{"".join(legend)}"""
#     return svg_wrap(W, H, "GitHub stats", inner)


# # ==========================================================================
# # README block injection
# # ==========================================================================
# def slug(name):
#     return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


# def inject(readme, marker, content):
#     pat = re.compile(rf"(<!--{marker}:START-->)(.*?)(<!--{marker}:END-->)", re.S)
#     assert pat.search(readme), f"marker {marker} not found in README.md"
#     return pat.sub(lambda m: f"{m.group(1)}\n{content}\n{m.group(3)}", readme)


# def main():
#     ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
#     ap.add_argument("--offline", action="store_true")
#     ap.add_argument("--photo")
#     ap.add_argument("--avatar", action="store_true")
#     ap.add_argument("--invert", action="store_true")
#     args = ap.parse_args()

#     data = load_data(args.offline)
#     assets = ROOT / "assets"
#     (assets / "cards").mkdir(parents=True, exist_ok=True)

#     def write(path, svg):
#         path.write_text(svg, encoding="utf-8")
#         print(f"  wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1024:.0f} KB)")

#     write(assets / "hero.svg", build_hero(data, args))
#     write(assets / "stack.svg", build_stack())
#     write(assets / "stats.svg", build_stats(data))

#     by_name = {r["name"].lower(): r for r in data.get("repos", [])}
#     cards = []
#     for i, name in enumerate(FEATURED):
#         repo = by_name.get(name.lower())
#         if not repo:
#             print(f"  ! featured repo '{name}' not found on {USER}; skipped")
#             continue
#         write(assets / "cards" / f"{slug(repo['name'])}.svg", build_card(repo, i))
#         cards.append(repo)

#     rows = []
#     for i in range(0, len(cards), 3):
#         imgs = "\n".join(
#             f'  <a href="https://github.com/{USER}/{r["name"]}"><img src="./assets/cards/{slug(r["name"])}.svg" '
#             f'width="32%" alt="{escape(r["name"])}"/></a>' for r in cards[i:i + 3])
#         rows.append(f'<p align="center">\n{imgs}\n</p>')
#     readme = ROOT / "README.md"
#     if readme.exists():
#         readme.write_text(inject(readme.read_text(encoding="utf-8"), "PROJECTS", "\n".join(rows)), encoding="utf-8")
#         print("  updated README.md (PROJECTS block)")


# if __name__ == "__main__":
#     main()


#!/usr/bin/env python3
"""Build every visual asset for the GitHub profile README.

Generates (all pure SVG + SMIL, no JavaScript, no third-party image services):
  assets/hero.svg        animated neofetch-style terminal with a dot-raster portrait
  assets/stack.svg       two-row scrolling tech marquee
  assets/cards/*.svg     one clickable card per featured repo
  assets/stats.svg       live counters + language breakdown
and re-writes the PROJECTS block in README.md.

Data: pulled live from the GitHub API (set GITHUB_TOKEN for a higher rate limit).
If the API is unreachable it falls back to data/cache.json, so the build never breaks.

Usage:
  python scripts/build.py                 # live data if possible, else cache
  python scripts/build.py --offline       # cache only
  python scripts/build.py --photo me.jpg  # portrait from your photo (else a MK monogram)
  (no flag)                               # photo = assets/profile.* else your GitHub avatar else MK
  python scripts/build.py --invert        # for photos with a light background

Edit the CONFIG block to change text, featured repos, colors and the tech stack.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import re
import urllib.request
from datetime import datetime
from html import escape
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "cache.json"

# ==========================================================================
# CONFIG  (edit me)
# ==========================================================================
USER = "Mohitkumar2217"

PROFILE = {
    "handle": "mohit@nit-srinagar",
    "title": "mohit@nit-srinagar  --  zsh",
    "os": "B.Tech CSE · NIT Srinagar '27",
    "location": "Srinagar, J&K  ·  from Jaipur",
    "focus": "backend · distributed systems · GenAI",
    "shell": "C++ · Python · TypeScript · Node.js",
    "dsa": "1000+ problems solved",
    "status": "open to SDE internships",
}

# Repos to show as cards, in order (names exactly as on GitHub).
FEATURED = ["Yonghee", "CouldShary", "sudhar-ai", "inquira", "Fasty-Cli", "n8n-clone"]

STACK_ROWS = [
    # (direction, seconds per loop, [(label, color), ...])
    (-1, 46, [("C", "#A8B9CC"), ("C++", "#F34B7D"), ("Python", "#3572A5"), ("TypeScript", "#3178C6"),
              ("JavaScript", "#F1E05A"), ("Java", "#B07219"), ("Go", "#00ADD8"), ("SQL", "#E38C00")]),
    (+1, 58, [("React", "#61DAFB"), ("Next.js", "#E6EDF3"), ("Node.js", "#6CC24A"), ("Express", "#E6EDF3"),
              ("FastAPI", "#05998B"), ("PostgreSQL", "#6D93B8"), ("MongoDB", "#47A248"), ("Redis", "#DC382D"),
              ("Docker", "#2496ED"), ("AWS", "#FF9900"), ("Linux", "#FCC624"), ("Git", "#F05032")]),
]

BG = "#0D1117"
BAR = "#161B22"
BORDER = "#30363D"
TEXT = "#E6EDF3"
MUTED = "#8B949E"
CYAN = "#38BDF8"
INDIGO = "#818CF8"
PINK = "#F472B6"
GREEN = "#3FB950"
YELLOW = "#E3B341"
MONO = "'SFMono-Regular', 'JetBrains Mono', Consolas, 'Liberation Mono', Menlo, monospace"
SANS = "-apple-system, 'Segoe UI', 'Helvetica Neue', Helvetica, Arial, sans-serif"

LANG_COLORS = {
    "Python": "#3572A5", "TypeScript": "#3178C6", "JavaScript": "#F1E05A", "C++": "#F34B7D",
    "C": "#A8B9CC", "Java": "#B07219", "Go": "#00ADD8", "Jupyter Notebook": "#DA5B0B",
    "HTML": "#E34C26", "CSS": "#8C6BC8", "EJS": "#A91E50", "Shell": "#89E051", "Rust": "#DEA584",
}

# ==========================================================================
# SMIL helpers
# ==========================================================================
EPS = 0.0005


def animate(attr, values, times, dur, repeat=True, tag="animate", extra=""):
    assert len(values) == len(times), "values/keyTimes length mismatch"
    assert abs(times[0]) < 1e-9 and abs(times[-1] - 1) < 1e-9, "keyTimes must span 0..1"
    assert all(a <= b + 1e-12 for a, b in zip(times, times[1:])), "keyTimes must not decrease"
    v = ";".join(str(x) for x in values)
    k = ";".join(f"{t:.5f}" for t in times)
    rep = 'repeatCount="indefinite"' if repeat else 'fill="freeze"'
    return f'<{tag} attributeName="{attr}" values="{v}" keyTimes="{k}" dur="{dur}s" {rep} {extra}/>'


class Loop:
    """Timeline helper for one looping SVG of T seconds."""

    def __init__(self, T):
        self.T = T

    def f(self, s):
        return max(0.0, min(1.0, s / self.T))

    def step(self, attr, at, a, b):
        t = self.f(at)
        return animate(attr, [a, a, b, b], [0.0, t, min(1.0, t + EPS), 1.0], self.T)

    def sweep(self, attr, t0, t1, a, b):
        return animate(attr, [a, a, b, b], [0.0, self.f(t0), self.f(t1), 1.0], self.T)

    def fade_out(self, start, end):
        return animate("opacity", [1, 1, 0, 0], [0.0, self.f(start), self.f(end), 1.0], self.T)


# ==========================================================================
# Data
# ==========================================================================
def gh(url, token=None, payload=None):
    headers = {"User-Agent": "profile-builder", "Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)


def fetch_live(token):
    user = gh(f"https://api.github.com/users/{USER}", token)
    repos_raw = []
    for page in (1, 2, 3):
        chunk = gh(f"https://api.github.com/users/{USER}/repos?per_page=100&page={page}&sort=pushed", token)
        repos_raw += chunk
        if len(chunk) < 100:
            break
    repos = [{
        "name": r["name"], "desc": r["description"] or "", "lang": r["language"],
        "color": LANG_COLORS.get(r["language"] or "", MUTED), "stars": r["stargazers_count"],
        "fork": r["fork"], "pushed": r["pushed_at"], "languages_url": r["languages_url"],
    } for r in repos_raw]
    out = {
        "user": {"name": user.get("name") or USER, "followers": user["followers"],
                 "public_repos": user["public_repos"], "created_at": user["created_at"],
                 "location": user.get("location") or ""},
        "stars_total": sum(r["stars"] for r in repos if not r["fork"]),
        "repos": [{k: v for k, v in r.items() if k != "languages_url"} for r in repos],
    }
    # byte-weighted language mix across own repos (best effort)
    try:
        totals = {}
        for r in [r for r in repos if not r["fork"]][:40]:
            for lang, n in gh(r["languages_url"], token).items():
                totals[lang] = totals.get(lang, 0) + n
        s = sum(totals.values()) or 1
        out["languages"] = [[k, round(v * 100 / s, 2)] for k, v in sorted(totals.items(), key=lambda kv: -kv[1])[:6]]
    except Exception as exc:
        print(f"  languages: skipped ({exc})")
    # contributions in the last year (needs a token with GraphQL access)
    if token:
        try:
            q = {"query": "query($l:String!){user(login:$l){contributionsCollection{contributionCalendar{totalContributions}}}}",
                 "variables": {"l": USER}}
            res = gh("https://api.github.com/graphql", token, q)
            out["contributions_year"] = res["data"]["user"]["contributionsCollection"]["contributionCalendar"]["totalContributions"]
        except Exception as exc:
            print(f"  contributions: skipped ({exc})")
    return out


def load_data(offline):
    data = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    if offline:
        print("data: cache only")
        return data
    try:
        live = fetch_live(os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"))
        data.update({k: v for k, v in live.items() if v is not None})
        CACHE.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        print("data: live from GitHub API (cache refreshed)")
    except Exception as exc:
        print(f"data: API unavailable ({exc}); using cache")
    return data


# ==========================================================================
# Small utilities
# ==========================================================================
def text(x, y, s, size=14, fill=TEXT, weight=400, anchor="start", family=SANS, extra=""):
    return (f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}" {extra}>{escape(str(s))}</text>')


def svg_wrap(w, h, title, inner):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="{escape(title)}"><title>{escape(title)}</title>{inner}</svg>\n')


def clean_desc(d):
    d = re.sub(r"[^\x00-\x7F—–·’“”…]", "", d)          # drop scripts the SVG font may lack
    d = re.sub(r"^[\s—–\-\"“”]+", "", d).replace("…", "").strip()
    return d


def wrap_text(s, width, max_lines):
    words, lines, cur = s.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(" ,.;:") + "…"
    return lines


def month_year(iso):
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).strftime("%b %Y")
    except Exception:
        return ""


# ==========================================================================
# Portrait raster
# ==========================================================================
def monogram():
    """White 'MK' on black, drawn from strokes (no fonts needed)."""
    s = 460
    img = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(img)
    w = 46
    d.line([(36, 380), (36, 80), (136, 250), (236, 80), (236, 380)], fill=255, width=w, joint="curve")
    d.line([(296, 80), (296, 380)], fill=255, width=w)
    d.line([(296, 245), (418, 80)], fill=255, width=w - 4)
    d.line([(330, 205), (420, 380)], fill=255, width=w - 4)
    return img.filter(ImageFilter.GaussianBlur(7))


def load_portrait(args):
    """Returns (PIL image, is_photo)."""
    if args.photo:
        return Image.open(args.photo), True
    for ext in ("jpg", "jpeg", "png", "webp"):
        p = ROOT / "assets" / f"profile.{ext}"
        if p.exists():
            return Image.open(p), True
    if not args.no_avatar and not args.offline:
        try:
            req = urllib.request.Request(f"https://github.com/{USER}.png?size=460",
                                         headers={"User-Agent": "profile-builder"})
            with urllib.request.urlopen(req, timeout=15) as r:
                return Image.open(io.BytesIO(r.read())), True
        except Exception as exc:
            print(f"  avatar: skipped ({exc})")
    return monogram(), False


def raster(img, cols, rows, photo, invert):
    img = ImageOps.exif_transpose(img).convert("L")
    img = ImageOps.fit(img, (cols * 6, rows * 6), method=Image.LANCZOS, centering=(0.5, 0.38))
    if photo:
        img = ImageOps.autocontrast(img, cutoff=2)
        img = Image.blend(img, ImageOps.equalize(img), 0.35)          # local-ish contrast boost
        img = img.filter(ImageFilter.UnsharpMask(radius=4, percent=140, threshold=2))
        w, h = img.size
        border = [img.getpixel((x, y)) for x in range(0, w, 12) for y in (2, h - 3)] + \
                 [img.getpixel((x, y)) for y in range(0, h, 12) for x in (2, w - 3)]
        centre = img.crop((w // 4, h // 6, 3 * w // 4, 3 * h // 4))
        c_mean = sum(centre.getdata()) / (centre.size[0] * centre.size[1])
        if not invert and sum(border) / len(border) > c_mean + 18:   # light background -> flip
            print("  portrait: light background detected, inverting")
            invert = True
    if invert:
        img = ImageOps.invert(img)
    img = img.resize((cols, rows), Image.BOX)
    px = img.load()
    grid = []
    for r in range(rows):
        row = []
        for c in range(cols):
            b = (px[c, r] / 255.0) ** (1.25 if photo else 1.0)
            if photo:  # soft elliptical vignette hides the background
                dx, dy = (c + .5) / cols * 2 - 1, (r + .5) / rows * 2 - 1
                b *= max(0.0, min(1.0, (1.0 - math.hypot(dx, dy)) / 0.30))
            row.append(b)
        grid.append(row)
    return grid


# ==========================================================================
# hero.svg
# ==========================================================================
def build_hero(data, args):
    W, H = 1000, 430
    T = 24.0
    L = Loop(T)
    START = 0.5
    img, is_photo = load_portrait(args)
    COLS, ROWS, CELL = (64, 70, 4.0) if is_photo else (40, 44, 6.4)   # finer dots keep a face recognisable
    PX, PY = 46, 74
    TX, FIRST, LH, CW, FS = 352, 98, 22, 8.4, 14
    FADE0, FADE1 = T - 3.2, T - 1.0

    grid = raster(img, COLS, ROWS, is_photo, args.invert)

    # ---- portrait rows revealed by a scanline
    scan_dur = 4.2
    rows_svg = []
    for r, row in enumerate(grid):
        t_row = START + r / ROWS * scan_dur
        dots = []
        for c, b in enumerate(row):
            if b < (0.07 if is_photo else 0.10):
                continue
            rad = CELL * 0.5 * (0.30 + 0.80 * b)
            dots.append(f'<circle cx="{PX + (c + .5) * CELL:.1f}" cy="{PY + (r + .5) * CELL:.1f}" r="{rad:.2f}"/>')
        if dots:
            rows_svg.append(f'<g opacity="1">{"".join(dots)}{L.step("opacity", t_row, 0, 1)}</g>')
    pw, ph = COLS * CELL, ROWS * CELL

    # ---- terminal text
    live = data.get("user", {})
    repos_n = live.get("public_repos", "")
    stars_n = data.get("stars_total", 0)
    joined = month_year(live.get("created_at", ""))

    def kv(k, v, color=TEXT):
        return [(f"{k:<8}", INDIGO), (v, color)]

    lines = [
        ("cmd", "neofetch"),
        ("out", [(PROFILE["handle"], CYAN)]),
        ("out", [("-" * len(PROFILE["handle"]), MUTED)]),
        ("out", kv("OS", PROFILE["os"])),
        ("out", kv("Host", PROFILE["location"])),
        ("out", kv("Focus", PROFILE["focus"])),
        ("out", kv("Shell", PROFILE["shell"])),
        ("out", kv("Repos", f"{repos_n} public · {stars_n} stars")),
        ("out", kv("Joined", f"GitHub · {joined}" if joined else "GitHub")),
        ("out", kv("DSA", PROFILE["dsa"])),
        ("out", kv("Status", PROFILE["status"], GREEN)),
    ]
    defs, body, t = [], [], START
    for i, (kind, content) in enumerate(lines):
        y = FIRST + i * LH
        segs = [("$ ", CYAN), (content, TEXT)] if kind == "cmd" else content
        n = sum(len(s) for s, _ in segs)
        dur = max(0.3, len(content) * 0.07) if kind == "cmd" else 0.32
        gap = 0.5 if kind == "cmd" else 0.18
        fw = n * CW + 6
        defs.append(f'<clipPath id="h{i}"><rect x="{TX - 2}" y="{y - 15}" width="{fw:.1f}" height="21">'
                    f'{L.sweep("width", t, t + dur, 0, round(fw, 1))}</rect></clipPath>')
        spans = "".join(f'<tspan fill="{c}">{escape(s)}</tspan>' for s, c in segs)
        body.append(f'<text x="{TX}" y="{y}" font-family="{MONO}" font-size="{FS}" xml:space="preserve" '
                    f'style="white-space:pre" clip-path="url(#h{i})">{spans}</text>')
        t += dur + gap

    # colour blocks + final prompt with blinking cursor
    by = FIRST + len(lines) * LH - 6
    palette = ["#FF5F56", "#FFBD2E", GREEN, CYAN, INDIGO, PINK, TEXT, BORDER]
    for j, c in enumerate(palette):
        body.append(f'<rect x="{TX + j * 26}" y="{by}" width="22" height="18" rx="3" fill="{c}" opacity="1">'
                    f'{L.step("opacity", t + j * 0.08, 0, 1)}</rect>')
    t += len(palette) * 0.08 + 0.3
    py = by + 46
    body.append(f'<text x="{TX}" y="{py}" font-family="{MONO}" font-size="{FS}" fill="{CYAN}" xml:space="preserve" '
                f'style="white-space:pre" opacity="1">$ {L.step("opacity", t, 0, 1)}</text>')
    body.append(f'<g opacity="1">{L.step("opacity", t, 0, 1)}<rect x="{TX + 2 * CW:.1f}" y="{py - 12}" width="8" '
                f'height="16" fill="{CYAN}"><animate attributeName="opacity" values="1;0;1" dur="1.1s" '
                f'repeatCount="indefinite"/></rect></g>')
    assert t < FADE0 - 0.5, f"hero timeline ({t:.1f}s) too long for loop"

    y0, y1 = PY, PY + ph
    scan_t = f'{L.sweep("y", START, START + scan_dur, y0, y1)}'
    scan_vis = animate("opacity", [0, 1, 1, 0, 0],
                       [0.0, L.f(START), L.f(START + scan_dur - .1), L.f(START + scan_dur + .25), 1.0], T)
    corner = (f"M{PX - 12},{PY - 12 + 16} V{PY - 12} H{PX - 12 + 16} "
              f"M{PX + pw + 12 - 16},{PY - 12} H{PX + pw + 12} V{PY - 12 + 16} "
              f"M{PX + pw + 12},{PY + ph + 12 - 16} V{PY + ph + 12} H{PX + pw + 12 - 16} "
              f"M{PX - 12 + 16},{PY + ph + 12} H{PX - 12} V{PY + ph + 12 - 16}")
    cap = "profile.jpg" if is_photo else "mk.svg"

    inner = f"""
<defs>
 <linearGradient id="dots" gradientUnits="userSpaceOnUse" x1="0" y1="{PY}" x2="0" y2="{PY + ph}"><stop offset="0" stop-color="{CYAN}"/><stop offset="1" stop-color="{INDIGO}"/></linearGradient>
 <linearGradient id="scan" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{CYAN}" stop-opacity="0"/><stop offset=".5" stop-color="{CYAN}"/><stop offset="1" stop-color="{CYAN}" stop-opacity="0"/></linearGradient>
 <radialGradient id="glow"><stop offset="0" stop-color="{INDIGO}" stop-opacity=".30"/><stop offset="1" stop-color="{INDIGO}" stop-opacity="0"/></radialGradient>
 <filter id="blur" x="-10%" y="-400%" width="120%" height="900%"><feGaussianBlur stdDeviation="3"/></filter>
 <pattern id="crt" width="4" height="4" patternUnits="userSpaceOnUse"><rect width="4" height="1" fill="#fff" opacity=".03"/></pattern>
 {"".join(defs)}
</defs>
<rect width="{W}" height="{H}" fill="#010409"/>
<rect x="10" y="10" width="980" height="410" rx="12" fill="{BG}" stroke="{BORDER}" stroke-width="1.5"/>
<path d="M10,46 V22 a12,12 0 0 1 12,-12 H978 a12,12 0 0 1 12,12 V46 Z" fill="{BAR}"/>
<line x1="10" y1="46" x2="990" y2="46" stroke="{BORDER}"/>
<circle cx="34" cy="28" r="6.5" fill="#FF5F56"/><circle cx="56" cy="28" r="6.5" fill="#FFBD2E"/><circle cx="78" cy="28" r="6.5" fill="#27C93F"/>
{text(500, 33, PROFILE["title"], 13, MUTED, anchor="middle", family=MONO)}
<g opacity="1">{L.fade_out(FADE0, FADE1)}
 <ellipse cx="{PX + pw / 2}" cy="{PY + ph / 2}" rx="{pw * .75}" ry="{ph * .62}" fill="url(#glow)"><animate attributeName="opacity" values=".55;1;.55" dur="5s" repeatCount="indefinite"/></ellipse>
 <g fill="url(#dots)">{"".join(rows_svg)}</g>
 <path d="{corner}" fill="none" stroke="{CYAN}" stroke-width="2" stroke-linecap="round" opacity=".85"/>
 <g opacity="0">
  <rect x="{PX - 12}" y="{y0}" width="{pw + 24}" height="4" fill="url(#scan)" filter="url(#blur)">{scan_t}</rect>
  <rect x="{PX - 12}" y="{y0}" width="{pw + 24}" height="1.5" fill="url(#scan)">{scan_t}</rect>{scan_vis}
 </g>
 {text(PX + pw / 2, PY + ph + 36, cap + "  >>  dot-raster " + f"{COLS}x{ROWS}", 12, MUTED, anchor="middle", family=MONO)}
</g>
<g opacity="1">{L.fade_out(FADE0, FADE1)}{"".join(body)}</g>
{text(970, 408, "main  |  utf-8  |  github.com/" + USER, 12, MUTED, anchor="end", family=MONO)}
<rect x="10" y="10" width="980" height="410" rx="12" fill="url(#crt)"/>
"""
    return svg_wrap(W, H, f"{data.get('user', {}).get('name', USER)} terminal profile", inner)


# ==========================================================================
# stack.svg  (scrolling marquee)
# ==========================================================================
def build_stack():
    W, ROW_H, GAP = 1000, 52, 12
    rows_svg, y = [], 8
    for direction, secs, items in STACK_ROWS:
        pills, x = [], 0
        for label, color in items:
            pw = int(len(label) * 8.6 + 48)
            pills.append(
                f'<g transform="translate({x},0)"><rect width="{pw}" height="36" rx="18" fill="#161B22" stroke="{BORDER}"/>'
                f'<circle cx="20" cy="18" r="5" fill="{color}"/>'
                f'{text(34, 23, label, 14, TEXT, 600, family=SANS)}</g>')
            x += pw + GAP
        unit_w = x
        copies = max(2, math.ceil(W / unit_w) + 1)
        strip = "".join(f'<g transform="translate({k * unit_w},0)">{"".join(pills)}</g>' for k in range(copies))
        a, b = (0, -unit_w) if direction < 0 else (-unit_w, 0)
        rows_svg.append(
            f'<g transform="translate(0,{y})"><g>{strip}'
            f'<animateTransform attributeName="transform" type="translate" values="{a} 0;{b} 0" '
            f'dur="{secs}s" repeatCount="indefinite"/></g></g>')
        y += ROW_H
    H = y + 4
    inner = f"""
<defs>
 <linearGradient id="fade" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#000"/><stop offset=".08" stop-color="#fff"/><stop offset=".92" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient>
 <mask id="m"><rect width="{W}" height="{H}" fill="url(#fade)"/></mask>
</defs>
<g mask="url(#m)">{"".join(rows_svg)}</g>"""
    return svg_wrap(W, H, "Tech stack", inner)


# ==========================================================================
# cards/*.svg
# ==========================================================================
def build_card(repo, idx):
    W, H = 316, 160
    color = repo.get("color") or LANG_COLORS.get(repo.get("lang") or "", MUTED)
    desc = wrap_text(clean_desc(repo.get("desc", "")) or "No description yet.", 40, 3)
    delay, D = 0.12 * idx, 1.6
    a, b = delay / D, (delay + 0.6) / D
    enter = (animate("opacity", [0, 0, 1, 1], [0, a, b, 1], D, repeat=False) +
             animate("transform", ["0 10", "0 10", "0 0", "0 0"], [0, a, b, 1], D, repeat=False,
                     tag="animateTransform", extra='type="translate"'))
    lines = "".join(text(22, 76 + i * 20, ln, 13, MUTED) for i, ln in enumerate(desc))
    stars = repo.get("stars", 0)
    foot_y = 144
    foot = ""
    if repo.get("lang"):
        foot += f'<circle cx="26" cy="{foot_y - 4}" r="5" fill="{color}"/>' + text(38, foot_y, repo["lang"], 12, MUTED)
    star_x = 38 + (len(repo.get("lang") or "") * 7 + 22 if repo.get("lang") else 0)
    foot += text(star_x, foot_y, f"★ {stars}", 12, MUTED)
    foot += text(W - 20, foot_y, month_year(repo.get("pushed", "")), 12, MUTED, anchor="end")
    name = repo["name"] if len(repo["name"]) <= 24 else repo["name"][:23] + "…"
    inner = f"""
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{color}"/><stop offset="1" stop-color="{INDIGO}"/></linearGradient>
<filter id="s" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="6" stdDeviation="8" flood-color="#000" flood-opacity=".5"/></filter></defs>
<g opacity="1" transform="translate(0 0)" filter="url(#s)">{enter}
 <rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="12" fill="{BAR}" stroke="{BORDER}"/>
 <rect x="1" y="1" width="{W - 2}" height="4" rx="2" fill="url(#g)"/>
 <path d="M22,26 h8 l3,4 h13 v14 h-24 z" fill="none" stroke="{color}" stroke-width="1.6" stroke-linejoin="round"/>
 {text(56, 42, name, 18, TEXT, 700)}
 {lines}
 {foot}
</g>"""
    return svg_wrap(W, H, f"{repo['name']} repository card", inner)


# ==========================================================================
# stats.svg
# ==========================================================================
def build_stats(data):
    W, H = 1000, 250
    u = data.get("user", {})
    items = [("Public repos", str(u.get("public_repos", "–"))),
             ("Stars earned", str(data.get("stars_total", 0))),
             ("Followers", str(u.get("followers", 0)))]
    cy = data.get("contributions_year")
    items.append(("Contributions · 1y", f"{cy:,}") if cy else ("On GitHub since", month_year(u.get("created_at", "")) or "–"))
    D = 2.2
    cells = []
    cw = (W - 80) / len(items)
    for i, (label, val) in enumerate(items):
        x = 40 + i * cw
        d0, d1 = 0.15 * i / D, (0.15 * i + 0.7) / D
        cells.append(
            f'<g opacity="1">{animate("opacity", [0, 0, 1, 1], [0, d0, d1, 1], D, repeat=False)}'
            f'{text(x, 78, val, 40, "url(#acc)", 800)}{text(x, 104, label, 14, MUTED)}'
            f'<rect x="{x}" y="116" width="{cw - 40:.0f}" height="3" rx="1.5" fill="{BORDER}"/>'
            f'<rect x="{x}" y="116" width="{cw - 40:.0f}" height="3" rx="1.5" fill="url(#acc)">'
            f'{animate("width", [0, 0, round(cw - 40), round(cw - 40)], [0, d0, d1 + .3 / D, 1], D, repeat=False)}</rect></g>')
    langs = data.get("languages") or []
    bar_x, bar_w, bar_y = 40, W - 80, 166
    segs, legend, x = [], [], bar_x
    for i, (name, pct) in enumerate(langs):
        w = bar_w * pct / 100
        col = LANG_COLORS.get(name, MUTED)
        segs.append(f'<rect x="{x:.1f}" y="{bar_y}" width="{max(w - 2, 1):.1f}" height="14" fill="{col}"/>')
        x += w
        lx, ly = 40 + (i % 3) * 300, 214 + (i // 3) * 24
        legend.append(f'<circle cx="{lx + 5}" cy="{ly - 4}" r="5" fill="{col}"/>'
                      f'{text(lx + 18, ly, f"{name}  {pct:.1f}%", 13, TEXT)}')
    bar = (f'<clipPath id="bc"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="14" rx="7">'
           f'{animate("width", [0, 0, bar_w, bar_w], [0, .2 / D, 1.8 / D, 1], D, repeat=False)}</rect></clipPath>'
           f'<g clip-path="url(#bc)">{"".join(segs)}</g>')
    H = 214 + (max(0, (len(langs) - 1)) // 3) * 24 + 30
    inner = f"""
<defs><linearGradient id="acc" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{CYAN}"/><stop offset="1" stop-color="{INDIGO}"/></linearGradient></defs>
<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="14" fill="{BG}" stroke="{BORDER}"/>
{"".join(cells)}
{text(40, 150, "Most used languages (by code size)", 12, MUTED, family=MONO)}
{bar}{"".join(legend)}"""
    return svg_wrap(W, H, "GitHub stats", inner)


# ==========================================================================
# README block injection
# ==========================================================================
def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def inject(readme, marker, content):
    pat = re.compile(rf"(<!--{marker}:START-->)(.*?)(<!--{marker}:END-->)", re.S)
    assert pat.search(readme), f"marker {marker} not found in README.md"
    return pat.sub(lambda m: f"{m.group(1)}\n{content}\n{m.group(3)}", readme)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--photo")
    ap.add_argument("--no-avatar", action="store_true", help="do not fall back to your GitHub avatar")
    ap.add_argument("--avatar", action="store_true", help=argparse.SUPPRESS)  # kept for compatibility
    ap.add_argument("--invert", action="store_true")
    args = ap.parse_args()

    data = load_data(args.offline)
    assets = ROOT / "assets"
    (assets / "cards").mkdir(parents=True, exist_ok=True)

    def write(path, svg):
        path.write_text(svg, encoding="utf-8")
        print(f"  wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1024:.0f} KB)")

    write(assets / "hero.svg", build_hero(data, args))
    write(assets / "stack.svg", build_stack())
    write(assets / "stats.svg", build_stats(data))

    by_name = {r["name"].lower(): r for r in data.get("repos", [])}
    cards = []
    for i, name in enumerate(FEATURED):
        repo = by_name.get(name.lower())
        if not repo:
            print(f"  ! featured repo '{name}' not found on {USER}; skipped")
            continue
        write(assets / "cards" / f"{slug(repo['name'])}.svg", build_card(repo, i))
        cards.append(repo)

    rows = []
    for i in range(0, len(cards), 3):
        imgs = "\n".join(
            f'  <a href="https://github.com/{USER}/{r["name"]}"><img src="./assets/cards/{slug(r["name"])}.svg" '
            f'width="32%" alt="{escape(r["name"])}"/></a>' for r in cards[i:i + 3])
        rows.append(f'<p align="center">\n{imgs}\n</p>')
    readme = ROOT / "README.md"
    if readme.exists():
        readme.write_text(inject(readme.read_text(encoding="utf-8"), "PROJECTS", "\n".join(rows)), encoding="utf-8")
        print("  updated README.md (PROJECTS block)")


if __name__ == "__main__":
    main()
