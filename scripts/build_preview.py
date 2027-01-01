"""Assemble the offline single-file preview from the Vite build and the fixtures.

Run ``npm run build`` in ui/ first. The output is byte-identical for the same inputs.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "ui"
DIST = UI / "dist"
OUTPUT = UI / "preview/evo-demo.html"
FIXTURES = ("seed42", "recusas")
BANNER = "DEMONSTRAÇÃO: execução roteirizada, dados de fixture, sem LLM"

# React, ReactDOM and Scheduler are distributed inside the page, so their notice goes with it.
NOTICE = """<!--
Includes React, ReactDOM and Scheduler. Copyright (c) Meta Platforms, Inc. and affiliates.
MIT License. Permission is hereby granted, free of charge, to any person obtaining a copy of this
software and associated documentation files (the "Software"), to deal in the Software without
restriction, including without limitation the rights to use, copy, modify, merge, publish,
distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the
Software is furnished to do so, subject to the following conditions: The above copyright notice and
this permission notice shall be included in all copies or substantial portions of the Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT
NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT
OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
-->"""


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _inline_script(source: str) -> str:
    # Keep the HTML parser from ending (or re-interpreting) the script element early.
    source = re.sub(r"</(script)", r"<\\/\1", source, flags=re.IGNORECASE)
    return source.replace("<!--", "<\\!--")


def _csp_hash(body: str) -> str:
    return "sha256-" + base64.b64encode(hashlib.sha256(body.encode("utf-8")).digest()).decode()


def embedded_data() -> str:
    fixtures = [json.loads(_text(UI / f"fixtures/{name}.json")) for name in FIXTURES]
    text = json.dumps(fixtures, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return text.replace("<", "\\u003c")


def render(script: str, style: str) -> bytes:
    script = _inline_script(script)
    if "</style" in style.lower():
        raise ValueError("stylesheet would close the style element")
    # No network at all: only the two hashed inline blocks may load.
    policy = (
        f"default-src 'none'; script-src '{_csp_hash(script)}'; "
        f"style-src '{_csp_hash(style)}'; base-uri 'none'; form-action 'none'"
    )
    lines = [
        "<!doctype html>",
        NOTICE,
        '<html lang="pt-BR">',
        "<head>",
        '<meta charset="utf-8">',
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>EVO · Demonstração do observatório</title>",
        f"<style>{style}</style>",
        "</head>",
        "<body>",
        f'<div id="root"><p><strong>{BANNER}</strong></p>'
        "<p>Esta página precisa de JavaScript.</p></div>",
        f'<script type="application/json" id="evo-data">{embedded_data()}</script>',
        f"<script>{script}</script>",
        "</body>",
        "</html>",
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true", help="fail if the committed file differs")
    args = cli.parse_args()
    missing = [str(p) for p in (DIST / "app.js", DIST / "app.css") if not p.is_file()]
    if missing:
        cli.error(f"missing build output {missing}; run 'npm run build' in ui/")
    data = render(_text(DIST / "app.js"), _text(DIST / "app.css"))
    digest = hashlib.sha256(data).hexdigest()
    if args.check:
        current = OUTPUT.read_bytes() if OUTPUT.is_file() else None
        print(f"{'OK' if current == data else 'STALE'} sha256={digest}")
        return 0 if current == data else 1
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(data)
    print(f"{OUTPUT.relative_to(ROOT)}: {len(data)} bytes, sha256={digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
