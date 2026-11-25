#!/usr/bin/env python3
"""Write README.md into the agent-image directory: which .sif is which, what it contains.

Run on the host (login node), where singularity/apptainer is available:
    python3 images/describe-images.py [IMAGE_DIR]     (default: the directory of image_path)

For every *.sif in IMAGE_DIR it records file facts (size, date, sha256, cached in
.sha256 files next to the images) and probes the image itself: the CLI versions file, tool
versions and features (Chromium libs, rsync, ...). The change note of each image comes from the
rebuild log in images/README.md of this repo ("### <date> — `<file>` (<summary>)"). The image
image_path points to is marked as current. The README is fully generated: edit the rebuild
log or this script, not the README.
"""
import datetime
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Shell probe run inside each image; prints key=value lines. Add a feature here, and it gets a column.
PROBE = r"""
v=$(cat /etc/hpc-agents-versions /etc/euler-agents-versions 2>/dev/null | head -1)
echo "claude=$(echo "$v" | sed -n 's/.*claude-code: \([^ ]*\).*/\1/p')"
echo "codex=$(echo "$v" | sed -n 's/.*codex-cli \([^ ]*\).*/\1/p')"
echo "os=$(. /etc/os-release 2>/dev/null; echo "$PRETTY_NAME")"
echo "node=$(node --version 2>/dev/null)"
echo "conda=$(/opt/conda/bin/conda --version 2>/dev/null | awk '{print $2}')"
echo "uv=$(uv --version 2>/dev/null | awk '{print $2}')"
echo "python=$(python3 --version 2>/dev/null | awk '{print $2}')"
ldconfig -p 2>/dev/null | grep -q 'libnss3.so' && ldconfig -p | grep -q 'libatk-1.0.so' && echo chromium_libs=yes || echo chromium_libs=no
for t in rsync file pdftoppm; do command -v $t >/dev/null && echo "$t=yes" || echo "$t=no"; done
"""
FEATURES = [("chromium_libs", "Chromium libs (Playwright)"), ("rsync", "rsync"), ("file", "file"),
            ("pdftoppm", "poppler (pdftoppm)")]


def settings():
    s = {}
    for f in ("config/settings.json", "config/settings.local.json"):
        p = os.path.join(REPO, f)
        if os.path.exists(p):
            s.update(json.load(open(p)))
    return s


def sha256(path):
    """sha256 of the image, cached in <image>.sha256 (recomputed if the image is newer)."""
    cache = path + ".sha256"
    if os.path.exists(cache) and os.path.getmtime(cache) >= os.path.getmtime(path):
        return open(cache).read().split()[0]
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(64 << 20), b""):
            h.update(b)
    try:
        with open(cache, "w") as f:
            f.write(f"{h.hexdigest()}  {os.path.basename(path)}\n")
    except OSError:
        pass
    return h.hexdigest()


def probe(runtime, path):
    r = subprocess.run([runtime, "exec", "--cleanenv", "--containall", path, "bash", "-c", PROBE],
                       capture_output=True, text=True)
    out = dict(l.split("=", 1) for l in r.stdout.splitlines() if "=" in l)
    if r.returncode != 0 and not out:
        out["error"] = r.stderr.strip().splitlines()[-1] if r.stderr.strip() else f"rc {r.returncode}"
    return out


def changelog():
    """{file name: (date, summary)} from the rebuild log headings."""
    notes = {}
    text = open(os.path.join(REPO, "images", "README.md")).read()
    for date, name, summary in re.findall(r"^### (\S+) — `([^`]+)`\s*\(([^)]*)\)", text, re.M):
        notes[name] = (date, summary)
    return notes


def main():
    s = settings()
    current = s.get("image_path") or ""
    image_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(current)
    runtime = shutil.which("apptainer") or shutil.which("singularity")
    if not runtime:
        sys.exit("no apptainer/singularity on PATH (Euler: run on the host, outside a container)")
    notes = changelog()
    rows = []
    for path in sorted(glob.glob(os.path.join(image_dir, "*.sif")), key=os.path.getmtime, reverse=True):
        name = os.path.basename(path)
        print(f"probing {name}", file=sys.stderr, flush=True)
        st = os.stat(path)
        rows.append(dict(name=name, current=os.path.realpath(path) == os.path.realpath(current),
                         size=f"{st.st_size / 1e9:.2f} GB",
                         date=datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d"),
                         sha=sha256(path), note=notes.get(name, ("", "not in the rebuild log"))[1],
                         **probe(runtime, path)))

    yes = lambda v: {"yes": "✓", "no": "–"}.get(v, "?")
    md = [f"# Agent container images",
          "",
          f"_Generated {datetime.date.today().isoformat()} by `hpc_agents/images/describe-images.py`; "
          "rerun it after adding an image, do not edit by hand._",
          "",
          "- Images are built from `hpc_agents/images/hpc-agents.def` under a **dated filename** and never "
          "overwritten; older ones stay as rollbacks. How to build: `hpc_agents/images/README.md`.",
          "- The launcher uses the image in `image_path` (`config/settings.local.json`), marked **current** below.",
          "- What changed and how each image was verified: the rebuild log in `hpc_agents/images/README.md`.",
          "",
          "## Versions",
          "",
          "| Image | | Built | Size | Claude Code | Codex | OS | Node | conda | uv | Change |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| `{r['name']}` | {'**current**' if r['current'] else ''} | {r['date']} | {r['size']} "
                  f"| {r.get('claude') or '?'} | {r.get('codex') or '?'} | {r.get('os') or '?'} "
                  f"| {r.get('node') or '?'} | {r.get('conda') or '?'} | {r.get('uv') or '?'} | {r['note']} |")
    md += ["", "## Features", "", "Probed inside each image (`?` = could not run it).", "",
           "| Image | " + " | ".join(label for _, label in FEATURES) + " |",
           "|---|" + "---|" * len(FEATURES)]
    for r in rows:
        md.append(f"| `{r['name']}` | " + " | ".join(yes(r.get(k)) for k, _ in FEATURES) + " |")
    md += ["", "## Checksums", "", "| Image | sha256 |", "|---|---|"]
    md += [f"| `{r['name']}` | `{r['sha']}` |" for r in rows]
    errors = [r for r in rows if "error" in r]
    if errors:
        md += ["", "## Could not probe", ""] + [f"- `{r['name']}`: {r['error']}" for r in errors]
    out = os.path.join(image_dir, "README.md")
    with open(out, "w") as f:
        f.write("\n".join(md) + "\n")
    print(f"wrote {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
