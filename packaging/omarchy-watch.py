#!/usr/bin/env python3
"""Watch Omarchy (https://github.com/omacom/omarchy) for releases AIWS has not caught up with.

AIWS's Omarchy parts are a port, not a copy: Omarchy is Arch-only and changes fast
(4.5 moved keys, 4.x replaced waybar/mako with its own shell), so its updates are
brought over by hand and shipped through the AIWS repository (`aiws update`).
This makes sure none is missed: it compares the release recorded in
data/hypr/OMARCHY_TRACKED with Omarchy's newest one and reports every key binding
that was added, removed or changed (default/hypr/bindings/**.lua), with the
release notes in between.

  packaging/omarchy-watch.py                       report to stdout
  packaging/omarchy-watch.py --report r.md --github-output "$GITHUB_OUTPUT"
                                                   (CI: .github/workflows/omarchy-watch.yml
                                                    opens an issue when there is news)
After porting, set "keys" in data/hypr/OMARCHY_TRACKED to the new tag.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

REPO = "omacom/omarchy"
ROOT = Path(__file__).resolve().parent.parent
TRACKED = ROOT / "data" / "hypr" / "OMARCHY_TRACKED"
BIND = re.compile(r"""\b\w+\.(?:re)?bind(?:_toggle)?\(\s*"([^"]+)"\s*,\s*(?:"((?:[^"\\]|\\.)*)"|nil)""")


def _get(url: str, *, raw: bool = False):
    headers = {"User-Agent": "aiws-omarchy-watch", "Accept": "application/vnd.github+json"}
    tok = os.environ.get("GITHUB_TOKEN")
    if tok and "api.github.com" in url:
        headers["Authorization"] = f"Bearer {tok}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
        data = r.read().decode("utf-8", errors="replace")
    return data if raw else json.loads(data)


def releases() -> list[dict]:
    return [r for r in _get(f"https://api.github.com/repos/{REPO}/releases?per_page=30")
            if not r.get("draft") and not r.get("prerelease")]


def bindings(tag: str) -> dict[str, str]:
    """key chord -> description, for every binding under default/hypr/bindings at tag."""
    tree = _get(f"https://api.github.com/repos/{REPO}/git/trees/{tag}?recursive=1")
    out: dict[str, str] = {}
    for e in tree.get("tree", []):
        p = e.get("path", "")
        if e.get("type") == "blob" and p.startswith("default/hypr/bindings/") and p.endswith(".lua"):
            text = _get(f"https://raw.githubusercontent.com/{REPO}/{tag}/{p}", raw=True)
            for key, desc in BIND.findall(text):
                out[re.sub(r"\s+", " ", key.strip())] = (desc or "").strip() or "(no description)"
    return out


def _vkey(tag: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", tag)[:4])


def report(tracked: str) -> tuple[str, str | None]:
    rels = releases()
    if not rels:
        return "No Omarchy releases found.", None
    latest = rels[0]["tag_name"]
    if _vkey(latest) <= _vkey(tracked):
        return f"AIWS is up to date with Omarchy {tracked} (newest release: {latest}).", None
    old, new = bindings(tracked), bindings(latest)
    added = sorted(k for k in new if k not in old)
    removed = sorted(k for k in old if k not in new)
    changed = sorted(k for k in new if k in old and new[k] != old[k])
    lines = [f"# Omarchy {latest}: changes since {tracked} (the release AIWS tracks)", ""]
    lines += ["## Releases", ""]
    for r in rels:
        if _vkey(r["tag_name"]) <= _vkey(tracked):
            break
        lines.append(f"- [{r['tag_name']}]({r['html_url']}) ({(r.get('published_at') or '')[:10]}) {r.get('name') or ''}".rstrip())
    lines += ["", f"## Key bindings: {len(added)} added, {len(removed)} removed, {len(changed)} changed", ""]
    if added:
        lines += ["### Added", "", "| Keys | Action |", "|---|---|"] + [f"| `{k}` | {new[k]} |" for k in added] + [""]
    if removed:
        lines += ["### Removed", "", "| Keys | Was |", "|---|---|"] + [f"| `{k}` | {old[k]} |" for k in removed] + [""]
    if changed:
        lines += ["### Changed", "", "| Keys | Before | Now |", "|---|---|---|"] + \
                 [f"| `{k}` | {old[k]} | {new[k]} |" for k in changed] + [""]
    lines += ["## Where this goes in AIWS", "",
              "- Hyprland session: `data/hypr/default/bindings/*.lua` (same layout as Omarchy's)",
              "- KDE Plasma: the tables in `src/aiws/keys.py` (KWin / kglobalaccel), cheat sheet `aiws keys`",
              "- Docs: `docs/HYPRLAND.md` (main keys), README",
              "- When done: set `keys` in `data/hypr/OMARCHY_TRACKED` to "
              f"`{latest}`; check with `Hyprland --verify-config` and `luac -p`; publish (`iso/publish-repo.sh`) "
              "and every install gets it with `aiws update`.",
              "", "Arch-only pieces (pacman/yay, omarchy-shell panels, Omarchy's own apps) are not ported; "
              "AIWS maps them to Tumbleweed packages and KDE equivalents."]
    return "\n".join(lines) + "\n", latest


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", help="also write the report to this file")
    ap.add_argument("--github-output", help="append changed=/latest= for GitHub Actions")
    ap.add_argument("--since", help="compare from this tag instead of data/hypr/OMARCHY_TRACKED")
    a = ap.parse_args()
    tracked = a.since or json.loads(TRACKED.read_text())["keys"]
    text, latest = report(tracked)
    print(text)
    if a.report:
        Path(a.report).write_text(text)
    if a.github_output:
        with open(a.github_output, "a") as f:
            f.write(f"changed={'true' if latest else 'false'}\nlatest={latest or tracked}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
