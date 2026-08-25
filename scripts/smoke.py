#!/usr/bin/env python
"""Exercise every endpoint against a real deck and write the results to out/.

    python scripts/smoke.py                     # uses ../templates/boardroom
    python scripts/smoke.py ../templates/haze   # any deck directory
    python scripts/smoke.py ../templates/haze --url http://127.0.0.1:8000

A deck directory is the layout the lab produces: theme.css plus slides/NN.html.
With no --url the app is driven in-process, so no server needs to be running.
"""
from __future__ import annotations

import argparse
import io
import json
import pathlib
import re
import sys
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))


def load_deck(directory: pathlib.Path) -> dict:
    theme = (directory / "theme.css").read_text(encoding="utf-8")
    slides = sorted((directory / "slides").glob("*.html"))
    if not slides:
        sys.exit(f"no slides/*.html under {directory}")
    return {
        "title": directory.name,
        "slideCount": len(slides),
        "theme": theme,  # raw CSS: the service wraps it in <style> itself
        "slides": [
            {"id": i, "html": p.read_text(encoding="utf-8")}
            for i, p in enumerate(slides, start=1)
        ],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("deck", nargs="?", default="../templates/boardroom")
    ap.add_argument("--url", help="hit a running server instead of the in-process app")
    ap.add_argument("--out", default="out")
    args = ap.parse_args()

    directory = pathlib.Path(args.deck).resolve()
    deck = load_deck(directory)
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(deck).encode()
    print(f"{directory.name}: {len(deck['slides'])} slides, {len(payload) / 1024:.0f} KB payload\n")

    if args.url:
        import httpx

        client = httpx.Client(base_url=args.url, timeout=300)
        ctx = client
    else:
        from fastapi.testclient import TestClient

        from app.main import app

        ctx = TestClient(app)

    with ctx as client:
        calls = [
            ("/export/pdf", deck, "pdf"),
            ("/export/png", {**deck, "scale": 1}, "zip"),
            ("/export/pptx", {**deck, "scale": 2}, "pptx"),
            ("/thumbnail", {**deck, "width": 960}, "png"),
        ]
        failed = 0
        for path, body, ext in calls:
            r = client.post(path, json=body)
            name = path.strip("/").replace("/", "-")
            if r.status_code != 200:
                print(f"  {path:<16} FAILED {r.status_code} {r.text[:120]}")
                failed += 1
                continue
            blob = r.content
            target = out / f"{directory.name}-{name}.{ext}"
            target.write_bytes(blob)
            detail = ""
            if ext == "pdf":
                pages = len(re.findall(rb"/Type\s*/Page[^s]", blob))
                detail = f"{pages} pages"
            elif ext == "zip":
                with zipfile.ZipFile(io.BytesIO(blob)) as zf:
                    detail = f"{len(zf.namelist())} images"
            elif ext == "pptx":
                with zipfile.ZipFile(io.BytesIO(blob)) as zf:
                    detail = f"{sum(n.startswith('ppt/slides/slide') for n in zf.namelist())} slides"
            print(f"  {path:<16} {r.status_code}  {len(blob) / 1024:>7.0f} KB  {detail:<12} -> {target}")
    return failed


if __name__ == "__main__":
    raise SystemExit(main())
