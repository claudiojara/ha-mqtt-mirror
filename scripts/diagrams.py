#!/usr/bin/env python3
"""Render the README diagrams (docs/diagrams/*.mmd) to PNG and keep the <img> widths in the READMEs in sync.

The GitHub mobile app and the HACS/Marketplace README viewer do not render Mermaid, so the READMEs show PNGs and
the Mermaid sources live next to them. Edit a .mmd file, then run:

    python3 scripts/diagrams.py

Needs Node.js (npx downloads @mermaid-js/mermaid-cli). Set PUPPETEER_CONFIG to a puppeteer JSON config if mermaid-cli
cannot download its own Chromium.
"""

import glob
import os
import re
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIAGRAMS = os.path.join(ROOT, "docs", "diagrams")
READMES = ["README.md", "README.es.md"]
CONFIG = os.path.join(DIAGRAMS, "mermaid-config.json")
SCALE = 2  # PNGs are rendered at 2x and shown at their 1x width, so they stay sharp on phones


def png_size(path: str) -> tuple[int, int]:
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


def render(mmd: str) -> str:
    png = mmd[:-4] + ".png"
    cmd = [
        "npx",
        "-y",
        "@mermaid-js/mermaid-cli@11.4.2",
        "-i",
        mmd,
        "-o",
        png,
        "-b",
        "white",
        "-s",
        str(SCALE),
        "-c",
        CONFIG,
    ]
    if os.environ.get("PUPPETEER_CONFIG"):
        cmd += ["-p", os.environ["PUPPETEER_CONFIG"]]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    return png


def main() -> None:
    widths = {}
    for mmd in sorted(glob.glob(os.path.join(DIAGRAMS, "*.mmd"))):
        png = render(mmd)
        w, h = png_size(png)
        widths[os.path.basename(png)] = w // SCALE
        print(f"{os.path.relpath(png, ROOT)}: {w}x{h}")
    for name in READMES:
        path = os.path.join(ROOT, name)
        text = open(path, encoding="utf-8").read()

        def fix(m: re.Match) -> str:
            file = m.group(2)
            return f'{m.group(1)}{file}" width="{widths[file]}"' if file in widths else m.group(0)

        new = re.sub(r'(<img src="[^"]*/docs/diagrams/)([^"]+\.png)" width="\d+"', fix, text)
        if new != text:
            open(path, "w", encoding="utf-8").write(new)
            print(f"{name}: widths updated")


if __name__ == "__main__":
    sys.exit(main())
