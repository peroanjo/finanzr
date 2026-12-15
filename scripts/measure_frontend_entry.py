#!/usr/bin/env python3
"""Measure raw and gzip byte sizes of initial Vite /app/ JS entry resources."""

from __future__ import annotations

import argparse
import gzip
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

DEFAULT_DIST_DIR = Path(__file__).resolve().parents[1] / "frontend" / "dist"
APP_PREFIX = "/app/"
JS_SUFFIXES = {".js", ".mjs"}


class EntryHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.urls: dict[str, None] = {}
        self.has_module_script = False

    def _collect(self, raw_url: str | None) -> bool:
        parsed = urlsplit((raw_url or "").strip())
        if parsed.scheme or parsed.netloc or not parsed.path.startswith(APP_PREFIX):
            return False
        if Path(parsed.path).suffix.lower() not in JS_SUFFIXES:
            return False
        self.urls[parsed.path] = None
        return True

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {k: v for k, v in reversed(attrs) if v is not None}
        if tag == "script" and attr.get("type", "").strip().lower() == "module":
            self.has_module_script |= self._collect(attr.get("src"))
        elif tag == "link" and "modulepreload" in attr.get("rel", "").lower().split():
            if attr.get("as", "").strip().lower() in {"", "script"}:
                self._collect(attr.get("href"))


def measure(dist_dir: Path) -> list[tuple[str, int, int]]:
    dist_root = dist_dir.resolve()
    index_path = dist_root / "index.html"
    if not index_path.is_file():
        raise ValueError(f"entry HTML not found: {index_path}")

    parser = EntryHTMLParser()
    parser.feed(index_path.read_text(encoding="utf-8"))
    parser.close()
    if not parser.has_module_script:
        raise ValueError(f"no local {APP_PREFIX} module script found in {index_path}")

    rows: list[tuple[str, int, int]] = []
    seen: set[Path] = set()
    for url in parser.urls:
        rel = unquote(url.removeprefix(APP_PREFIX))
        asset = (dist_root / rel).resolve()
        if not rel or rel.startswith("/") or not asset.is_relative_to(dist_root):
            raise ValueError(f"resource escapes build directory: {url}")
        if not asset.is_file():
            raise ValueError(f"missing resource: {url} ({asset})")
        if asset in seen:
            continue
        seen.add(asset)
        data = asset.read_bytes()
        rows.append((url, len(data), len(gzip.compress(data, compresslevel=9, mtime=0))))
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist_dir", nargs="?", type=Path, default=DEFAULT_DIST_DIR)
    try:
        rows = measure(parser.parse_args(argv).dist_dir)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"{'Raw (B)':>10}  {'Gzip (B)':>10}  Resource")
    for url, raw, gz in rows:
        print(f"{raw:>10}  {gz:>10}  {url}")
    total_raw, total_gz = sum(r for _, r, _ in rows), sum(g for _, _, g in rows)
    print(f"{total_raw:>10}  {total_gz:>10}  TOTAL ({len(rows)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
