# trio-debate

A lightweight, read-only **outer orchestration harness** (~270 lines of pure Python, zero third-party dependencies) that runs a structured **3-way blind debate and cross-rebuttal** across **Gemini (`agy`)**, **Claude (`claude`)**, and **GPT (`codex`)** using each official CLI's headless mode.

- **Walkthrough & Architecture Guide**: https://researchnote.org/trio-debate/
- **Author**: Hikaru Miyashita (https://researchnote.org/about/)

## Why an Outer CLI Wrapper Harness?

- **Zero extra pay-as-you-go API bills**: Runs strictly through the official CLIs (`agy -p`, `claude -p`, `codex exec`) on existing subscriptions—no unofficial token scraping.
- **Zero side effects (read-only)**: Bundles input files once in Python and invokes all three CLIs without write permissions (`--tools ""`, `-s read-only --ephemeral`, `--disable-slash-commands`), so running GPU training jobs or working trees are never touched.
- **Eliminates sycophancy bias**:
  1. **Round 1 (Blind parallel)**: All 3 models review the exact same bundled files concurrently without seeing each other.
  2. **Round 2 (Cross-rebuttal parallel)**: All 3 models read all Round 1 critiques and explicitly challenge, retract, or reprioritize points.
  3. **Round 3 (Consensus synthesis)**: A designated chair synthesizes agreed actions, split trade-offs, and an execution timeline.
- **Live streaming**: Writes each finished response immediately to `<out>.live.md` so you can watch with `tail -f`.

## Quick Start

```bash
python3 trio_debate.py \
  --mode paper \
  --topic "Review experimental design, confounders, and next GPU runs" \
  --files paper.tex tab_effects.tex README.md \
  --out out/debate.md

# Watch live in another terminal
tail -f out/debate.live.md
```

### Modes
- `--mode general` — Architecture, strategy, product/business reviews
- `--mode code` — Code review, concurrency bugs, performance, security
- `--mode paper` — ML/GPU empirical paper peer review, confounders, statistics

## Interactive Session (`trio`)

One session for both tools. `/research` and `/debate` switch modes; the last mode is remembered.

```bash
ln -s "$PWD/trio.py" ~/.local/bin/trio
trio                      # opens in the last mode
trio --debate paper       # or --research
```

| Mode | Rounds | Default models | Web search |
|---|---|---|---|
| `/research` | 1. research (blind, or split by `/angles`) → 2. verify only conflicting / unsourced claims → 3. synthesis (no new facts) | `gemini-helium-medium` / `sonnet`, medium / `gpt-6.2-sol`, medium; synthesis `opus`, high | on (30 + 10 per member) |
| `/debate [general\|code\|paper]` | prompts of `trio_debate.py`: blind review → cross-rebuttal → chair synthesis | `gemini-4-neon-high` / `opus` / `gpt-6.3-astra` (effort from `~/.codex/config.toml`); chair agy | off |

- Most of the cost of research is reading search results, so researchers run light models at medium effort and only the synthesis is deep.
- A follow-up carries the previous summary as context, also across modes (research, then `/debate` to argue over the findings). `/new` starts fresh.
- `/files` attaches files in both modes; `/model`, `/chair`, `/timeout` change the current mode; `/searches`, `/verify`, `/angles` are research-only; `/usage` shows the remaining Gemini quota.
- Claude runs with `--safe-mode --strict-mcp-config --disable-slash-commands` (skips CLAUDE.md, memory, skills, plugins, hooks, MCP: startup context ~79k → ~4k tokens per call). Prompts reach agy through stdin, so long files do not hit the 128 KB argv limit.
- Ctrl+C stops the round and the three CLIs (each in its own process group); the session stays open. Calls time out after 30 min (research) / 10 min (debate); `/timeout 0` removes the limit.
- Reports go to `out/research/` and `out/debate/`, each with a token table per round and member.
- One-shot research for scripts: `python3 trio_research.py --question "..." --out out/x.md`.

## Building the Documentation Site

```bash
python3 build_site.py
```

Generates `public/index.html` directly from `trio_debate.py` so every code block stays 100% in sync with the actual script.
