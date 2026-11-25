# hpc-agents Singularity images

This directory holds the image definition for the agent runtime.

## Contents

- `hpc-agents.def` — the Singularity definition file. Builds an Ubuntu 24.04 image with:
  - Node.js 24 + the two agent CLIs, `@anthropic-ai/claude-code` and `@openai/codex`, at the
    versions given by the build arguments `CLAUDE_CODE_VERSION` / `CODEX_VERSION`
    (default `latest`; the versions installed are recorded in `/etc/hpc-agents-versions`)
  - Miniforge (conda + mamba) at `/opt/conda` — agents create their own envs at runtime
  - `uv` for fast pip installs; plus `git`, `curl`, `rsync`, `file`, `bubblewrap`, build tools, etc.
  - the system libraries and fonts headless Chromium needs (`playwright install-deps chromium`);
    no browser itself, Playwright downloads the matching one into the shared cache

- `describe-images.py` — writes `README.md` into the image directory: per image its versions,
  features (probed inside the image), sha256, which one is current, and the change note from the
  rebuild log below. Rerun it after every build (step 5 below).

The built `.sif` files live **outside the repo**, in a project directory such as
`/work/<project_dir>/agentic_ai/images/` on Curnagl (on Euler:
`/cluster/project/beltrao/jbuhmann/agentic_ai/images/`). The active image is selected by the
`image_path` key in `config/settings.local.json` (which overrides `config/settings.json` —
`hpc-agent-run` merges local over base, so the `.local` value wins).

**Rebuilding is how you pick up new CLI / model support** — the `.def` itself usually needs no
edit. Pass the CLI version you run on the host as a build argument so the container and your
terminal behave identically (same features, and `claude --resume` works across the boundary on
shared sessions); without it, the build takes whatever `latest` is that day.

## Rebuilding the image (versioned, no in-place swap)

Build each new image under a **dated filename** and repoint the config, rather than overwriting
the live `.sif`. This keeps the previous image as an instant rollback.

### 1. Get a node with internet and `--fakeroot`

A login node is usually enough:

```bash
module load singularityce    # Curnagl: the runtime is a module
# Euler instead: module load eth_proxy   (network access for apt/npm/conda during %post)
```

If the login node lacks resources or disallows the build, grab an interactive compute node
(SLURM) instead — request local scratch for the build tmpdir:

```bash
srun -p cpu --ntasks=1 --cpus-per-task=4 --mem-per-cpu=4G --time=01:00:00 --pty bash
module load singularityce    # Euler: drop -p cpu, add --tmp=20G, module load eth_proxy
```

### 2. Build to a dated filename

```bash
cd ~/src/euler_agents
export APPTAINER_TMPDIR="${TMPDIR:-/tmp}/apptainer_tmp"; mkdir -p "$APPTAINER_TMPDIR"

singularity build --fakeroot \
    --build-arg CLAUDE_CODE_VERSION="$(claude --version | awk '{print $1}')" \
    /work/<project_dir>/agentic_ai/images/hpc-agents-$(date +%Y%m%d).sif \
    images/hpc-agents.def
```

`claude --version` on the host prints e.g. `2.1.263 (Claude Code)`; the `awk` keeps the number.
Add `--build-arg CODEX_VERSION=...` likewise if you use Codex. The existing `.sif` files are
untouched: if the build fails, nothing in production breaks.

### 3. Smoke-test the new image

Confirm the installed versions and that the stored login works, without touching the config:

```bash
IMG=/work/<project_dir>/agentic_ai/images/hpc-agents-YYYYMMDD.sif
singularity exec --cleanenv --containall --home "$PWD/home-claude:/home" "$IMG" \
    bash -lc 'export HOME=/home; cat /etc/hpc-agents-versions; claude auth status'
```

`auth status` should report `loggedIn: true`. Then run a real task through the launcher after
step 4 (e.g. the interactive smoke test from the main README).

### 4. Point hpc-agents at the new image

Edit `image_path` in `config/settings.local.json` (the effective override; also update
`config/settings.json` to keep the committed default in sync):

```json
"image_path": "/work/<project_dir>/agentic_ai/images/hpc-agents-YYYYMMDD.sif",
```

Rollback = point `image_path` back at the previous `.sif`. No rebuild needed.

Auth is **not** affected by a rebuild: the Claude login lives in `home-claude/` and Codex tokens
in `home-codex/` (each mounted as the agent's `$HOME`) — both are outside the image.

### 5. Update the image directory's README

```bash
python3 images/describe-images.py     # probes every .sif next to image_path, writes README.md there
```

Add the rebuild-log entry below first: its heading (`### <date> — \`<file>\` (<summary>)`) is
the change note in the generated table.

## Rebuild log

Entries before the rename keep their original names: images were `euler-agents-*.sif`, built
from `euler-agents.def`, with versions in `/etc/euler-agents-versions`. Those images still work;
no script reads the versions file.

### 2026-11-25 — `hpc-agents-20261125.sif` (Chromium libs, rsync, file; Claude Code 2.1.327)

- **Reason:** headless Chromium (Playwright) failed in every agent with missing system libraries
  (`libglib-2.0.so.0`, `libcups.so.2`); agents cannot apt-get. `rsync` and `file` were missing too.
- **Change:** `npx -y playwright install-deps chromium` after the Node install; `rsync`, `file` in the
  base apt list. No browser in the image: Playwright downloads the matching one into the shared cache.
  Built on an Euler compute node with `--build-arg CLAUDE_CODE_VERSION` from the host; 0.91 GB
  (previous image 0.70 GB).
- **Verified:** `/etc/hpc-agents-versions` reports `claude-code: 2.1.327`, `codex-cli 0.172.0`;
  `ldd` of the cached `chromium_headless_shell-1254` finds all libraries and it reports
  `Google Chrome for Testing 158.0.8127.18`; `rsync` and `file` on PATH. Agent smoke test in
  `harness-test` (`image_test_20261125.md`, 18/18 checks): versions, briefing and mounts, shared
  dir read-only, shared envs import, Playwright 1.65.2 downloads Chromium 1255 into the shared
  cache and a headless screenshot renders, git commit with trailer, no permission prompts. Not
  tested: the commit hook rejecting a Claude commit without a trailer; Remote Control.

### 2026-10-01 — `euler-agents-20261001.sif` (Claude Code update to 2.1.286)

- **Reason:** keep the container's Claude Code in step with the updated host CLI (2.1.286).
- **Change:** rebuild from the unmodified `euler-agents.def` with
  `--build-arg CLAUDE_CODE_VERSION="$(claude --version | awk '{print $1}')"`; Codex came out as
  `codex-cli 0.159.3` (latest).
- **Verified:** `/etc/euler-agents-versions` reports `claude-code: 2.1.286` and
  `codex: codex-cli 0.159.3`; `claude auth status` with the stored login reports
  `loggedIn: true` (claude.ai, team subscription).
- **Action:** `image_path` repointed in `config/settings.json` and `config/settings.local.json`.

### 2026-09-07 — `euler-agents-20260907.sif` (Claude Code pinned to the host version)

- **Reason:** the container's Claude Code (2.1.185) lagged the host's (2.1.263). Since the
  launcher now shares session directories between host and container, the two should run the
  same version so `--resume` works in both directions.
- **Change:** `euler-agents.def` gained `%arguments` (`CLAUDE_CODE_VERSION`, `CODEX_VERSION`,
  default `latest`) and writes the installed versions to `/etc/euler-agents-versions`. Built with
  `--build-arg CLAUDE_CODE_VERSION=2.1.263`; Codex came out as `codex-cli 0.153.4` (latest).
- **Verified:** `/etc/euler-agents-versions` reports 2.1.263 and `claude auth status` with the
  stored login reports `loggedIn: true` (claude.ai, team subscription).
- **Action:** `image_path` repointed in `config/settings.json` and `config/settings.local.json`.

### 2026-06-22 — `euler-agents-20260622.sif` (Claude Code refresh for Opus 4.8)

- **Reason:** the previous image (`euler-agents.sif`, built 2026-04-20) shipped a Claude Code
  version that sends the legacy `thinking.type.enabled` parameter. `claude-opus-4-8` rejects it
  with `400 ... "thinking.type.enabled" is not supported for this model. Use
  "thinking.type.adaptive" and "output_config.effort"`. Sonnet 4.6 still accepts the legacy form,
  so only Opus runs failed.
- **Change:** rebuild from the unmodified `euler-agents.def`, which reinstalls
  `@anthropic-ai/claude-code@latest` (and `@openai/codex@latest`) — picking up Opus 4.8 support.
- **Action:** repoint `image_path` in `config/settings.local.json` to the new `.sif`.

### 2026-04-20 — `euler-agents.sif` (initial image)

- First built image: Ubuntu 24.04, Node 24, Codex + Claude Code CLIs, Miniforge, uv.
