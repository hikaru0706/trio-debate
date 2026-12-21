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

## Building the Documentation Site

```bash
python3 build_site.py
```

Generates `public/index.html` directly from `trio_debate.py` so every code block stays 100% in sync with the actual script.
