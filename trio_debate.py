#!/usr/bin/env python3
"""trio_debate.py — 3-way blind debate & synthesis harness across agy (Gemini), claude (Claude), and codex (GPT).

Orchestrates the three official agent CLIs in non-interactive read-only mode so you can run
cross-model peer review and adversarial rebuttal on existing flat-rate subscriptions (zero API keys).

License: MIT
Author: Hikaru Miyashita (https://researchnote.org/trio-debate/)
"""
import argparse
import concurrent.futures
import datetime as dt
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import time


def find_bin(name: str, extra_paths: list[str]) -> str:
    found = shutil.which(name)
    if found:
        return found
    for raw in extra_paths:
        p = pathlib.Path(raw).expanduser()
        if p.exists():
            return str(p)
    raise FileNotFoundError(f"CLI binary not found in PATH: {name}")


HOME = pathlib.Path.home()
AGY_BIN = find_bin("agy", [str(HOME / ".local/bin/agy")])
CLAUDE_BIN = find_bin("claude", [str(p) for p in sorted((HOME / ".nvm/versions/node").glob("*/bin/claude"), reverse=True)] if (HOME / ".nvm/versions/node").exists() else [])
CODEX_BIN = find_bin("codex", [str(p) for p in sorted((HOME / ".nvm/versions/node").glob("*/bin/codex"), reverse=True)] if (HOME / ".nvm/versions/node").exists() else [])


def detect_default_claude_model() -> str:
    p = HOME / ".claude/settings.json"
    if p.exists():
        try:
            m = json.loads(p.read_text(encoding="utf-8")).get("model")
            if m:
                return str(m)
        except Exception:
            pass
    return "claude-default"


def detect_default_codex_config() -> tuple[str, str | None]:
    p = HOME / ".codex/config.toml"
    model, effort = "codex-default", None
    if p.exists():
        try:
            txt = p.read_text(encoding="utf-8")
            m = re.search(r'^\s*model\s*=\s*"([^"]+)"', txt, re.M)
            e = re.search(r'^\s*model_reasoning_effort\s*=\s*"([^"]+)"', txt, re.M)
            if m:
                model = m.group(1)
            if e:
                effort = e.group(1)
        except Exception:
            pass
    return model, effort

MODE_PROFILES = {
    "general": {
        "persona": "シニアエンジニア・リサーチャー・意思決定アドバイザー",
        "roles": {
            "Gemini (agy)": "構造化分析・定量比較・費用対効果（ROI）に厳しいレビュアー",
            "Claude (claude)": "論理構成・前提の妥当性・見落としリスクに厳しいレビュアー",
            "GPT (codex)": "実装現実性・運用エッジケース・再現性に厳しいレビュアー",
        },
        "r1_sections": (
            "1. **評価できる強み**（最大3点）\n"
            "2. **致命的な弱点・前提の穴・見落とし**（根拠を添えて最大4点）\n"
            "3. **費用対効果が最も高い改善・検証アクション**（工数目安つきで最大3点）\n"
            "4. **全体方針・優先順位への提言**（2点）"
        ),
    },
    "code": {
        "persona": "シニアシステムエンジニア・セキュリティ／パフォーマンスレビュアー",
        "roles": {
            "Gemini (agy)": "計算量・並列安全性・メモリ／レイテンシ効率に厳しいレビュアー",
            "Claude (claude)": "設計の明快さ・境界条件・保守性と仕様漏れに厳しいレビュアー",
            "GPT (codex)": "バグ・競合状態・セキュリティ・テスト容易性に厳しいレビュアー",
        },
        "r1_sections": (
            "1. **良い設計ポイント**（最大3点）\n"
            "2. **バグ・競合・エッジケース・設計上の欠陥**（具体的なファイル名・関数名つきで最大4点）\n"
            "3. **最小差分で効く修正・テスト追加案**（最大3点）\n"
            "4. **リファクタリング・運用面の提言**（2点）"
        ),
    },
    "paper": {
        "persona": "トップ国際会議（ICML / NeurIPS / MICCAI 等）および実務 GPU 研究の査読者",
        "roles": {
            "Gemini (agy)": "統計的厳密性・交絡因子の切り分け・GPU実験の費用対効果に厳しい査読者",
            "Claude (claude)": "実験設計の妥当性・主張の論理性・論文ストーリー構成に厳しい査読者",
            "GPT (codex)": "実装・データパイプライン・評価リーク・再現性に厳しい査読者",
        },
        "r1_sections": (
            "1. **評価できる強み**（最大3点）\n"
            "2. **査読で必ず突かれる弱点・交絡・統計上の穴**（具体的な数値や箇所を根拠に最大4点）\n"
            "3. **GPU時間対効果が最も高い追加実験・分析提案**（所要時間見積もり付きで最大3点）\n"
            "4. **投稿戦略・主張の切り方への提言**（2点）"
        ),
    },
}


def run_agy(prompt: str, model: str, timeout: int) -> tuple[str, float]:
    t0 = time.time()
    cmd = [
        AGY_BIN, "-p", prompt,
        "--model", model,
        "--disable-slash-commands",
        "--output-format", "text",
        "--print-timeout", f"{timeout}s",
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 30)
    dt_s = time.time() - t0
    if r.returncode != 0:
        raise RuntimeError(f"agy failed (rc={r.returncode}): {(r.stderr or r.stdout)[-800:]}")
    return r.stdout.strip(), dt_s


def run_claude(prompt: str, model: str | None, timeout: int) -> tuple[str, float]:
    t0 = time.time()
    cmd = [
        CLAUDE_BIN, "-p",
        "--tools", "",
        "--output-format", "text",
        "--no-session-persistence",
    ]
    if model:
        cmd += ["--model", model]
    r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout)
    dt_s = time.time() - t0
    if r.returncode != 0:
        raise RuntimeError(f"claude failed (rc={r.returncode}): {(r.stderr or r.stdout)[-800:]}")
    return r.stdout.strip(), dt_s


def run_codex(prompt: str, model: str | None, workdir: str, timeout: int) -> tuple[str, float]:
    t0 = time.time()
    with tempfile.NamedTemporaryFile(prefix="codex_out_", suffix=".md", delete=False) as tf:
        out_path = tf.name
    try:
        cmd = [
            CODEX_BIN, "exec",
            "-s", "read-only",
            "--ephemeral",
            "--skip-git-repo-check",
            "-C", workdir,
            "-o", out_path,
            "-",
        ]
        if model:
            cmd[2:2] = ["-m", model]
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout)
        dt_s = time.time() - t0
        if r.returncode != 0:
            raise RuntimeError(f"codex failed (rc={r.returncode}): {(r.stderr or r.stdout)[-800:]}")
        text = pathlib.Path(out_path).read_text(encoding="utf-8").strip()
        return (text or r.stdout.strip()), dt_s
    finally:
        if os.path.exists(out_path):
            os.unlink(out_path)


def load_context(paths: list[str], max_chars_per_file: int = 24000) -> str:
    blocks = []
    for raw in paths:
        p = pathlib.Path(raw).expanduser().resolve()
        if not p.exists():
            raise FileNotFoundError(f"Context file not found: {p}")
        body = p.read_text(encoding="utf-8", errors="ignore")
        if len(body) > max_chars_per_file:
            body = body[:max_chars_per_file] + f"\n... [truncated at {max_chars_per_file} chars]"
        blocks.append(f"===== FILE: {p.name} =====\n{body}")
    return "\n\n".join(blocks)


def round1_prompt(topic: str, context: str, mode: str, name: str) -> str:
    prof = MODE_PROFILES[mode]
    return f"""あなたは {prof['persona']} です。
ツールや外部ファイル操作は一切使わず、以下に与えられた資料だけに基づいて回答してください（日本語）。

# 議題
{topic}

# あなたの視点
{prof['roles'][name]}

# 出力ルール
- 挨拶や前置きは不要。箇条書き中心で簡潔・鋭く（800〜1,200字程度）。
- 以下の4見出しで出力すること：
{prof['r1_sections']}

# 資料
{context}
"""


def round2_prompt(topic: str, context: str, me: str, r1_outputs: dict[str, str]) -> str:
    others = "\n\n".join(f"## {name} の Round 1 意見\n{text}" for name, text in r1_outputs.items())
    return f"""これは 3 者ディベート（Gemini / Claude / GPT）の **Round 2（相互反論・検証）** です。
あなたは **{me}** として参加しています。ツールは一切使わず、資料と 3 者の Round 1 意見を踏まえて日本語で回答してください。

# 議題
{topic}

# Round 1 の全意見
{others}

# Round 2 の出力ルール（600〜1,000字程度・鋭く具体的に）
単なる同調（「良い指摘です」）は禁止です。以下の3見出しで書いてください：
1. **他 2 者の指摘のうち「最重要で即採用すべき」もの**（理由を1〜2行で）
2. **他 2 者の指摘への反論・優先度の引き下げ・見落とし**（「今は不要」「前提が違う」など遠慮なく）
3. **最終的な推奨アクションプラン**（優先順位 1〜3）

# 参考資料（一次データ）
{context}
"""


def round3_prompt(topic: str, r1: dict[str, str], r2: dict[str, str]) -> str:
    r1_txt = "\n\n".join(f"### {k}\n{v}" for k, v in r1.items())
    r2_txt = "\n\n".join(f"### {k}\n{v}" for k, v in r2.items())
    return f"""あなたは 3 者ディベート（Gemini / Claude / GPT）の議長（モデレーター）です。
ツールは使わず、Round 1 と Round 2 の全議論を厳密に統合し、そのまま意思決定できる最終サマリーを日本語で作成してください。

# 議題
{topic}

# Round 1（独立レビュー）
{r1_txt}

# Round 2（相互反論）
{r2_txt}

# 出力形式
1. **3 者が合意した核心（採用すべきアクション）** — 優先度順テーブル（項目 / 手間・コスト / インパクト / 合意度）
2. **意見が割れた論点とトレードオフ**（誰が何を主張し、人間がどう判断すべきか）
3. **推奨実行タイムライン**
"""


def run_parallel_round(tasks: dict[str, callable], on_done=None) -> dict[str, tuple[str, float]]:
    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(tasks)) as ex:
        futs = {ex.submit(fn): name for name, fn in tasks.items()}
        for fut in concurrent.futures.as_completed(futs):
            name = futs[fut]
            try:
                results[name] = fut.result()
                print(f"  [OK] {name} ({results[name][1]:.1f}s)", flush=True)
            except Exception as e:
                results[name] = (f"[ERROR] {e}", 0.0)
                print(f"  [ERR] {name}: {e}", flush=True)
            if on_done:
                on_done(name, results[name][0], results[name][1])
    return results


def main():
    ap = argparse.ArgumentParser(description="3-way AI debate harness (agy + claude + codex)")
    ap.add_argument("--topic", required=True, help="Debate topic or review question")
    ap.add_argument("--files", nargs="+", required=True, help="Input files bundled identically for all 3 models")
    ap.add_argument("--out", required=True, help="Output Markdown transcript path")
    ap.add_argument("--mode", choices=["general", "code", "paper"], default="general", help="Reviewer persona preset")
    ap.add_argument("--agy-model", default="gemini-4-neon-high")
    ap.add_argument("--claude-model", default=None)
    ap.add_argument("--codex-model", default=None)
    ap.add_argument("--chair", choices=["agy", "claude", "codex"], default="agy", help="Model that synthesizes Round 3")
    ap.add_argument("--timeout", type=int, default=240)
    ap.add_argument("--workdir", default=os.getcwd())
    args = ap.parse_args()

    agy_model_eff = args.agy_model
    claude_model_eff = args.claude_model or detect_default_claude_model()
    codex_cfg_model, codex_effort = detect_default_codex_config()
    codex_model_eff = args.codex_model or codex_cfg_model
    codex_label = f"{codex_model_eff}, reasoning={codex_effort}" if codex_effort else codex_model_eff
    chair_model = {"agy": agy_model_eff, "claude": claude_model_eff, "codex": codex_model_eff}[args.chair]
    display_labels = {
        "Gemini (agy)": f"Gemini (agy / {agy_model_eff})",
        "Claude (claude)": f"Claude (claude / {claude_model_eff})",
        "GPT (codex)": f"GPT (codex / {codex_model_eff})",
    }

    context = load_context(args.files)
    out_p = pathlib.Path(args.out).expanduser().resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    live_p = out_p.with_suffix(".live.md")
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M JST")
    header = [
        f"# 3者ディベート議事録：{args.topic}",
        "",
        f"- 日時：{now}",
        f"- モード：`{args.mode}` ／ 議長：`{args.chair}` (`{chair_model}`)",
        f"- 参加者：Gemini (`{agy_model_eff}` via `agy`) / Claude (`{claude_model_eff}` via `claude`) / GPT (`{codex_label}` via `codex`)",
        f"- 対象資料：{', '.join(f'`{pathlib.Path(f).name}`' for f in args.files)}",
        "",
    ]
    live_p.write_text("\n".join(header + ["---", "", "# Round 1：ブラインド独立レビュー（リアルタイム記録）", ""]), encoding="utf-8")
    print(f"Models: Gemini={agy_model_eff} | Claude={claude_model_eff} | GPT={codex_label} | Chair={args.chair} ({chair_model})", flush=True)
    print(f"Live stream file: {live_p}  (watch with: tail -f {live_p})", flush=True)
    print(f"Loaded {len(args.files)} files ({len(context):,} chars). Starting Round 1 (3-way blind parallel)...", flush=True)

    def append_live(name: str, text: str, sec: float):
        with live_p.open("a", encoding="utf-8") as fp:
            fp.write(f"\n## {display_labels.get(name, name)} ({sec:.1f}s)\n\n{text}\n")

    r1_tasks = {
        "Gemini (agy)": lambda: run_agy(round1_prompt(args.topic, context, args.mode, "Gemini (agy)"), args.agy_model, args.timeout),
        "Claude (claude)": lambda: run_claude(round1_prompt(args.topic, context, args.mode, "Claude (claude)"), args.claude_model, args.timeout),
        "GPT (codex)": lambda: run_codex(round1_prompt(args.topic, context, args.mode, "GPT (codex)"), args.codex_model, args.workdir, args.timeout),
    }
    r1_raw = run_parallel_round(r1_tasks, on_done=append_live)
    r1_texts = {k: r1_raw[k][0] for k in ["Gemini (agy)", "Claude (claude)", "GPT (codex)"]}

    with live_p.open("a", encoding="utf-8") as fp:
        fp.write("\n---\n\n# Round 2：相互反論・クロスレビュー（リアルタイム記録）\n")
    print("Starting Round 2 (3-way cross-rebuttal parallel)...", flush=True)
    r2_tasks = {
        "Gemini (agy)": lambda: run_agy(round2_prompt(args.topic, context, "Gemini (agy)", r1_texts), args.agy_model, args.timeout),
        "Claude (claude)": lambda: run_claude(round2_prompt(args.topic, context, "Claude (claude)", r1_texts), args.claude_model, args.timeout),
        "GPT (codex)": lambda: run_codex(round2_prompt(args.topic, context, "GPT (codex)", r1_texts), args.codex_model, args.workdir, args.timeout),
    }
    r2_raw = run_parallel_round(r2_tasks, on_done=append_live)
    r2_texts = {k: r2_raw[k][0] for k in ["Gemini (agy)", "Claude (claude)", "GPT (codex)"]}

    print(f"Starting Round 3 (Consensus synthesis by {args.chair})...", flush=True)
    p3 = round3_prompt(args.topic, r1_texts, r2_texts)
    if args.chair == "claude":
        syn_text, syn_t = run_claude(p3, args.claude_model, args.timeout)
    elif args.chair == "codex":
        syn_text, syn_t = run_codex(p3, args.codex_model, args.workdir, args.timeout)
    else:
        syn_text, syn_t = run_agy(p3, args.agy_model, args.timeout)
    print(f"  [OK] Synthesis ({syn_t:.1f}s)", flush=True)
    with live_p.open("a", encoding="utf-8") as fp:
        fp.write(f"\n---\n\n# Round 3：最終合意＆アクションサマリー ({syn_t:.1f}s)\n\n{syn_text}\n")

    md = header + [
        "---", "", "# Round 3：最終合意＆アクションサマリー", "", syn_text, "",
        "---", "", "# Round 1：ブラインド独立レビュー", "",
    ]
    for k in ["Gemini (agy)", "Claude (claude)", "GPT (codex)"]:
        md += [f"## {display_labels[k]} ({r1_raw[k][1]:.1f}s)", "", r1_texts[k], ""]
    md += ["---", "", "# Round 2：相互反論・クロスレビュー", ""]
    for k in ["Gemini (agy)", "Claude (claude)", "GPT (codex)"]:
        md += [f"## {display_labels[k]} ({r2_raw[k][1]:.1f}s)", "", r2_texts[k], ""]

    out_p.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved debate transcript -> {out_p}", flush=True)


if __name__ == "__main__":
    main()
