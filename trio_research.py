#!/usr/bin/env python3
"""trio_research.py — 3-way web research harness across agy (Gemini), claude (Claude), and codex (GPT).

Research is different from debate: most of the cost is reading search results, not thinking.
So the three researchers run light models at medium effort with web search on, and only the
final synthesis uses a deep model (no tools, it reads just the three notes).

  Round 1  research  (3 in parallel, web search on, search cap per model)
  Round 2  verify    (3 in parallel: check only conflicting / unsourced claims of the others)
  Round 3  synthesis (1 deep model, no tools, no new facts)

Usage:
  trio                                interactive session; /research and /debate switch modes (see trio.py)
  trio_research.py --question "..." --out report.md     one-shot research, for scripts

License: MIT
Author: Hikaru Miyashita (https://researchnote.org/trio-debate/)
"""
import argparse
import concurrent.futures
import dataclasses
import datetime as dt
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

REPO = pathlib.Path(__file__).resolve().parent
OUT_DIR = REPO / "out" / "research"


def find_bin(name: str, extra: list[pathlib.Path]) -> str:
    found = shutil.which(name)
    if found:
        return found
    for p in extra:
        if p.exists():
            return str(p)
    raise FileNotFoundError(f"CLI binary not found in PATH: {name}")


HOME = pathlib.Path.home()
NVM = sorted((HOME / ".nvm/versions/node").glob("*/bin"), reverse=True) if (HOME / ".nvm/versions/node").exists() else []
AGY_BIN = find_bin("agy", [HOME / ".local/bin/agy"])
CLAUDE_BIN = find_bin("claude", [p / "claude" for p in NVM])
CODEX_BIN = find_bin("codex", [p / "codex" for p in NVM])

NAMES = ["Gemini (agy)", "Claude (claude)", "GPT (codex)"]
SHORT = {"Gemini (agy)": "Gemini", "Claude (claude)": "Claude", "GPT (codex)": "GPT"}
CHAIR_NAME = {"claude": "Claude (claude)", "codex": "GPT (codex)", "agy": "Gemini (agy)"}
CHAIR_DEFAULT = {"claude": "opus", "codex": "gpt-6.3-astra", "agy": "gemini-4-neon-high"}


# ---------------------------------------------------------------- child processes
# Every CLI runs in its own process group so Ctrl+C (or a timeout) can stop it and its children.

RUNNING: set[subprocess.Popen] = set()
RUNNING_LOCK = threading.Lock()


def _killpg(p, sig):
    try:
        os.killpg(p.pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def _stop(p):
    _killpg(p, signal.SIGTERM)
    try:
        p.wait(timeout=3)
    except subprocess.TimeoutExpired:
        _killpg(p, signal.SIGKILL)


def kill_all():
    with RUNNING_LOCK:
        procs = list(RUNNING)
    for p in procs:
        _stop(p)


def _run(cmd, stdin, timeout, cwd):
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, cwd=cwd, start_new_session=True)
    with RUNNING_LOCK:
        RUNNING.add(p)
    try:
        out, err = p.communicate(stdin, timeout=timeout or None)
    except subprocess.TimeoutExpired:
        _stop(p)
        p.communicate()
        raise RuntimeError(f"時間切れ（{timeout}秒）")
    except BaseException:
        _stop(p)
        raise
    finally:
        with RUNNING_LOCK:
            RUNNING.discard(p)
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


# ---------------------------------------------------------------- runners
# Each returns {"text", "sec", "model", "read", "out", "think", "searches", "turns"}; raises on failure.

def run_claude(prompt, model, effort, search, timeout, cwd):
    t0 = time.time()
    # --safe-mode / --strict-mcp-config / --disable-slash-commands: skip CLAUDE.md, memory, skills, plugins,
    # hooks and MCP servers. Measured 12/22: startup context ~79k tokens -> ~4k tokens per call.
    cmd = [CLAUDE_BIN, "-p", "--model", model] + (["--effort", effort] if effort else []) + [
           "--output-format", "json", "--no-session-persistence", "--safe-mode", "--strict-mcp-config",
           "--disable-slash-commands"]
    cmd += ["--tools", "WebSearch,WebFetch", "--allowedTools", "WebSearch,WebFetch"] if search else ["--tools", ""]
    r = _run(cmd, prompt, timeout, cwd)
    try:
        j = json.loads(r.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"claude failed (rc={r.returncode}): {(r.stderr or r.stdout)[-600:]}")
    if r.returncode != 0 or j.get("is_error"):
        raise RuntimeError(f"claude failed (rc={r.returncode}): {str(j.get('result') or r.stderr)[-600:]}")
    u = j.get("usage") or {}
    models = [m for m in (j.get("modelUsage") or {}) if "haiku" not in m] or [model]
    return {
        "text": (j.get("result") or "").strip(), "sec": time.time() - t0, "model": ", ".join(models),
        "read": u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0),
        "out": u.get("output_tokens", 0), "think": (u.get("output_tokens_details") or {}).get("thinking_tokens"),
        "searches": None, "turns": j.get("num_turns"),
    }


def run_codex(prompt, model, effort, search, timeout, cwd):
    t0 = time.time()
    out_path = pathlib.Path(cwd) / f"codex_out_{time.time_ns()}.md"
    cmd = [CODEX_BIN] + (["--search"] if search else []) + ["exec"]  # --search must come before `exec`
    cmd += (["-m", model] if model else []) + (["-c", f'model_reasoning_effort="{effort}"'] if effort else [])
    cmd += ["-s", "read-only", "--ephemeral", "--skip-git-repo-check", "-C", cwd, "--json", "-o", str(out_path), "-"]
    r = _run(cmd, prompt, timeout, cwd)
    if r.returncode != 0:
        raise RuntimeError(f"codex failed (rc={r.returncode}): {(r.stderr or r.stdout)[-600:]}")
    read = out = think = searches = turns = 0
    for line in r.stdout.splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e.get("type") == "turn.completed":
            u = e.get("usage") or {}
            read += u.get("input_tokens", 0)
            out += u.get("output_tokens", 0)
            think += u.get("reasoning_output_tokens", 0)
            turns += 1
        elif e.get("type") == "item.completed" and (e.get("item") or {}).get("type") == "web_search":
            searches += 1
    text = out_path.read_text(encoding="utf-8").strip() if out_path.exists() else ""
    out_path.unlink(missing_ok=True)
    cfg_model, cfg_effort = codex_config()
    return {"text": text, "sec": time.time() - t0, "model": f"{model or cfg_model}, reasoning={effort or cfg_effort}",
            "read": read, "out": out + think, "think": think, "searches": searches, "turns": turns}


def run_agy(prompt, model, _effort, _search, timeout, cwd):
    # The prompt goes through stdin (stream-json), not argv: Linux caps one argument at 128 KB.
    # agy model names carry the effort (e.g. gemini-helium-medium), and agy has no switch to turn web search
    # off, so `_effort` and `_search` are unused (the synthesis prompt tells it not to use tools).
    t0 = time.time()
    cmd = [AGY_BIN, "--model", model, "--disable-slash-commands",
           "--input-format", "stream-json", "--output-format", "stream-json"]
    if timeout:
        cmd += ["--print-timeout", f"{timeout}s"]
    cmd += ["-p="]
    msg = json.dumps({"event": "user", "message": {"role": "user", "content": prompt}}, ensure_ascii=False) + "\n"
    r = _run(cmd, msg, timeout + 60 if timeout else None, cwd)
    result, searches = None, 0
    for line in r.stdout.splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e.get("event") == "result":
            result = e.get("result") or {}
        elif e.get("event") == "step_update" and "search_web" in line and '"done"' in line.lower():
            searches += 1
    if not result or result.get("status") != "SUCCESS":
        err = (result or {}).get("error") or r.stderr or r.stdout
        raise RuntimeError(f"agy failed (rc={r.returncode}): {str(err)[-600:]}")
    u = result.get("usage") or {}
    return {"text": (result.get("response") or "").strip(), "sec": time.time() - t0, "model": model,
            "read": u.get("input_tokens", 0) + u.get("cache_read_tokens", 0),
            "out": u.get("output_tokens", 0) + u.get("thinking_tokens", 0), "think": u.get("thinking_tokens"),
            "searches": searches or None, "turns": result.get("num_turns")}


def codex_config():
    """(model, reasoning effort) from ~/.codex/config.toml, used when no model / effort is given."""
    model = effort = None
    p = HOME / ".codex/config.toml"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "model" and model is None:
                model = v.strip().strip('"')
            elif k.strip() == "model_reasoning_effort" and effort is None:
                effort = v.strip().strip('"')
    return model or "codex-default", effort or "default"


RUNNERS = {"Gemini (agy)": run_agy, "Claude (claude)": run_claude, "GPT (codex)": run_codex}


def fake_runners():
    """--dry-run: no model is called. Each member sleeps TRIO_FAKE_SLEEP seconds in a child process."""
    def make(name):
        def run(prompt, model, effort, search, timeout, cwd):
            t0 = time.time()
            _run(["sleep", os.environ.get("TRIO_FAKE_SLEEP", "1")], None, timeout, cwd)
            follow = "あり" if "# これまでの調査・議論" in prompt else "なし"
            text = (f"## 答え\n（試し）{SHORT[name]} の答え。指示 {len(prompt)} 字、検索 {'あり' if search else 'なし'}、前の調査 {follow}。\n"
                    f"## わかったこと\n| 主張 | 出典 URL | 出典の日付 | 確かさ |\n|---|---|---|---|\n| 試し | https://example.com | 2026-12-22 | 未確認 |\n")
            return {"text": text, "sec": time.time() - t0, "model": f"{model}（試し）", "read": len(prompt),
                    "out": 100, "think": 10, "searches": 0 if search else None, "turns": 1}
        return run
    return {n: make(n) for n in NAMES}


# ---------------------------------------------------------------- prompts

def load_context(paths, max_chars_per_file=24000):
    blocks = []
    for raw in paths or []:
        p = pathlib.Path(raw).expanduser().resolve()
        body = p.read_text(encoding="utf-8", errors="ignore")
        if len(body) > max_chars_per_file:
            body = body[:max_chars_per_file] + f"\n... [truncated at {max_chars_per_file} chars]"
        blocks.append(f"===== FILE: {p.name} =====\n{body}")
    return "\n\n".join(blocks)


def followup_block(followup, max_chars=12000):
    if not followup:
        return ""
    s = followup["summary"]
    if len(s) > max_chars:
        s = s[:max_chars] + "\n...（以下略）"
    return f"""
# これまでの調査・議論（今回の問いはこの続き）
## 前の問い
{followup['question']}
## 前のまとめ
{s}
"""


def r1_prompt(question, today, angle, context, cap, followup=None):
    angle_txt = f"\n# あなたの担当（この切り口だけを調べる）\n{angle}\n" if angle else ""
    ctx_txt = f"\n# 手元の資料（参考。ここに書いてあることも出典で確かめる）\n{context}\n" if context else ""
    fu_txt = followup_block(followup)
    fu_rule = "\n- 「これまでの調査・議論」で確かめ済みのことは繰り返し調べない。今回の問いに関わる点だけを調べる。" if followup else ""
    return f"""あなたは調査担当です。ウェブ検索で調べ、日本語で報告してください。今日は {today} です。
{fu_txt}
# 問い
{question}
{angle_txt}{ctx_txt}
# 調べ方
- 検索とページの取得は、合わせて {cap} 回まで。上限に近づいたら、そこまでに分かったことでまとめる。
- 公式・一次資料（法令、公式のヘルプ、統計、論文、発表）を先に当たる。まとめサイトや個人のブログは裏づけにだけ使う。
- 数字・日付・料金・条件は、出典のページで確かめたものだけ「確認済み」にする。
- 1 年以上前の情報は日付を書いて区別する。推測は推測と書く。
- 出典 URL は、検索結果の転送用の URL（vertexaisearch… など）ではなく、実際に開いたページの URL を書く。
- 手元のファイルの読み書きやコマンドの実行はしない。{fu_rule}

# 出力（前置きなし、2,000 字以内）
## 答え
（3〜5 行）
## わかったこと
| 主張 | 出典 URL | 出典の日付 | 確かさ（確認済み／たぶん／未確認） |
|---|---|---|---|
## 食い違い・分からなかったこと
## 使った出典
- URL — 何のページか
"""


def r2_prompt(question, today, me, notes, cap):
    body = "\n\n".join(f"## {n}{'（あなた）' if n == me else ''} の報告\n{t}" for n, t in notes.items())
    return f"""あなたは調査担当（{me}）です。今日は {today} です。
{len(notes)} 人が同じ問いを別々に調べました。ほかの人の報告を、出典に当たって確かめてください。

# 問い
{question}

# 報告
{body}

# やること
- 「報告どうしで食い違う点」「出典がない・弱い点」「あなたの報告と違う点」だけを選んで確かめる。全部を調べ直さない。
- 検索とページの取得は、合わせて {cap} 回まで。
- 自分の報告の誤りに気づいたら、はっきり取り下げる。同調だけの感想は書かない。
- 手元のファイルの読み書きやコマンドの実行はしない。

# 出力（前置きなし、1,200 字以内）
## 確かめた結果
| 主張（誰の） | 判定（正しい／違う／確かめられない） | 根拠の出典 URL | ひとこと |
|---|---|---|---|
## 全員が見落としている大事な点（あれば 2 つまで、出典つき）
"""


def r3_prompt(question, today, r1, r2, followup=None):
    r1_txt = "\n\n".join(f"### {k}\n{v}" for k, v in r1.items())
    r2_txt = "\n\n".join(f"### {k}\n{v}" for k, v in r2.items()) or "（なし）"
    fu_txt = followup_block(followup)
    fu_rule = "\n今回の問いは「これまでの調査・議論」の続きです。前のまとめと食い違う点があれば、どちらが正しいかを書いてください。" if followup else ""
    return f"""あなたは調査のまとめ役です。今日は {today} です。
ツールは使わず、下の報告と確かめの結果だけから、日本語で最終報告を書いてください。報告にない事実は足さないこと。{fu_rule}
{fu_txt}
# 問い
{question}

# Round 1：{len(r1)} 人の調査
{r1_txt}

# Round 2：お互いの確かめ
{r2_txt}

# 出力
## 結論
（3〜5 行。確かさの程度も書く）
## 確かな事実（2 人以上が一致した、または確かめで「正しい」になったもの）
| 事実 | 出典 URL | 根拠 |
|---|---|---|
## 割れている点・確かめられなかった点
（誰が何を言い、どの出典が強いか。人が判断すべき点）
## 次に確かめるとよいこと（あれば）
## 出典一覧
"""


# ---------------------------------------------------------------- settings and screen

@dataclasses.dataclass
class Opt:
    searches: int = 30
    verify_searches: int = 10
    verify: bool = True
    timeout: int = 1800
    chair_timeout: int = 900
    agy_model: str = "gemini-helium-medium"
    claude_model: str = "sonnet"
    claude_effort: str = "medium"
    codex_model: str = "gpt-6.2-sol"
    codex_effort: str = "medium"
    chair: str = "claude"
    chair_model: str | None = None
    chair_effort: str = "high"
    angles: list | None = None
    files: list = dataclasses.field(default_factory=list)

    def cfg(self):
        return {"Gemini (agy)": (self.agy_model, None), "Claude (claude)": (self.claude_model, self.claude_effort),
                "GPT (codex)": (self.codex_model, self.codex_effort)}

    def chair_name(self):
        return CHAIR_NAME[self.chair]

    def chair_model_eff(self):
        return self.chair_model or CHAIR_DEFAULT[self.chair]

    def label(self, n):
        m, e = self.cfg()[n]
        return f"{n} / {m}" + (f", {e}" if e else "")

    def lines(self):
        return [
            f"調べる：{' ／ '.join(self.label(n) for n in NAMES)}（検索 各 {self.searches} 回まで）",
            f"確かめ：{'あり（検索 各 ' + str(self.verify_searches) + ' 回まで）' if self.verify else 'なし'}"
            f" ／ まとめ：{self.chair_name()} / {self.chair_model_eff()}, {self.chair_effort}（検索なし）",
            f"分け方：{'切り口を分ける（' + ' ／ '.join(f'{SHORT[n]}：{a}' for n, a in zip(NAMES, self.angles)) + '）' if self.angles else '3 者が同じ問いを別々に（ブラインド）'}",
            f"時間の上限：1 回 {self.timeout // 60} 分（まとめ {self.chair_timeout // 60} 分）" if self.timeout else "時間の上限：なし",
        ] + ([f"手元の資料：{', '.join(self.files)}"] if self.files else [])


def answer_excerpt(text, max_lines=5):
    lines = text.splitlines()
    for i, l in enumerate(lines):
        if l.strip().startswith("## 答え"):
            out = []
            for m in lines[i + 1:]:
                if m.startswith("## "):
                    break
                if m.strip():
                    out.append(m.strip())
            return out[:max_lines]
    return [l.strip() for l in lines if l.strip()][:3]


class PlainUI:
    """One-shot mode and non-terminal input: plain lines, no colors."""

    def __init__(self, excerpts=False):
        self.excerpts = excerpts

    def round_start(self, n, title, names):
        print(f"Round {n}: {title}...", flush=True)

    def member_done(self, n, name, x):
        if x.get("error"):
            print(f"  [ERR] {name}: {x['error']}", flush=True)
            return
        print(f"  [OK] {name} ({x['sec']:.0f}s)", flush=True)
        if self.excerpts and n == 1:
            for l in answer_excerpt(x["text"]):
                print(f"      {l}", flush=True)

    def round_end(self):
        pass

    def info(self, msg):
        print(msg, flush=True)

    def markdown(self, md):
        print(md, flush=True)


class RichUI:
    """Interactive mode on a terminal: spinner with a clock and per-member marks, markdown rendering."""

    def __init__(self, console):
        from rich.markdown import Markdown
        from rich.text import Text
        self.c, self.Markdown, self.Text = console, Markdown, Text
        self.status = None
        self.ticker = None
        self.halt = threading.Event()

    def _text(self):
        el = int(time.time() - self.t0)
        marks = " ・ ".join(f"{SHORT[k]} {'…' if v is None else ('✓' if v else '✗')}" for k, v in self.state.items())
        return f"{self.title}  {el // 60}:{el % 60:02d}   {marks}"

    def _tick(self):
        while not self.halt.wait(0.5):
            if self.status:
                self.status.update(self._text())

    def round_start(self, n, title, names):
        self.state = {k: None for k in names}
        self.t0, self.title = time.time(), f"Round {n}：{title}"
        self.halt.clear()
        self.status = self.c.status(self._text(), spinner="dots")
        self.status.start()
        self.ticker = threading.Thread(target=self._tick, daemon=True)
        self.ticker.start()

    def member_done(self, n, name, x):
        self.state[name] = not x.get("error")
        t = self.Text("  ")
        if x.get("error"):
            t.append("✗ ", style="red")
            t.append(f"{SHORT[name]}：{x['error'][:300]}")
            self.c.print(t)
            return
        t.append("✓ ", style="green")
        t.append(f"{SHORT[name]}（{x['sec']:.0f} 秒）")
        self.c.print(t)
        if n == 1:
            for l in answer_excerpt(x["text"]):
                self.c.print(self.Text(f"      {l}", style="dim"))

    def round_end(self):
        self.halt.set()
        if self.ticker:
            self.ticker.join(timeout=2)
            self.ticker = None
        if self.status:
            self.status.stop()
            self.status = None

    def info(self, msg):
        self.c.print(self.Text(msg))

    def markdown(self, md):
        self.c.print(self.Markdown(md))


# ---------------------------------------------------------------- one research run

def fmt_tokens(n):
    return "—" if n is None else f"{n / 1000:.1f}k"


def usage_table(rows):
    lines = ["| 回 | 担当 | モデル | 時間 | 読んだ量 | 書いた量（うち考えた量） | 検索 | 手数 |", "|---|---|---|---|---|---|---|---|"]
    tot_read = tot_out = 0
    for rnd, name, x in rows:
        if x.get("error"):
            lines.append(f"| {rnd} | {name} | — | — | — | — | — | 失敗：{x['error'][:80]} |")
            continue
        tot_read += x["read"] or 0
        tot_out += x["out"] or 0
        lines.append(f"| {rnd} | {name} | {x['model']} | {x['sec']:.0f}s | {fmt_tokens(x['read'])} | "
                     f"{fmt_tokens(x['out'])}（{fmt_tokens(x['think'])}） | {x['searches'] if x['searches'] is not None else '—'} | {x['turns'] if x['turns'] is not None else '—'} |")
    lines.append(f"| 計 | | | | {fmt_tokens(tot_read)} | {fmt_tokens(tot_out)} | | |")
    return "\n".join(lines), tot_read, tot_out


def run_round(jobs, rnd, title, ui, on_done):
    """jobs: {name: callable}. A failure becomes {"error": ...} so the other members keep going.
    On Ctrl+C every running CLI is stopped before the exception goes up."""
    results = {}
    ui.round_start(rnd, title, list(jobs))
    ex = concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(jobs)))
    try:
        futs = {ex.submit(fn): name for name, fn in jobs.items()}
        for fut in concurrent.futures.as_completed(futs):
            name = futs[fut]
            try:
                results[name] = fut.result()
            except Exception as e:
                results[name] = {"error": str(e), "text": f"[ERROR] {e}", "sec": 0.0}
            ui.member_done(rnd, name, results[name])
            on_done(name, results[name])
    except BaseException:
        kill_all()
        raise
    finally:
        ex.shutdown(wait=True, cancel_futures=True)
        ui.round_end()
    return results


def research(question, opt, ui, out_p, followup=None, runners=RUNNERS):
    today = dt.date.today().isoformat()
    cfg = opt.cfg()
    angles = dict(zip(NAMES, opt.angles)) if opt.angles else {}
    context = load_context(opt.files)
    chair = opt.chair_name()
    t_start = time.time()

    out_p = pathlib.Path(out_p).expanduser().resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    live_p = out_p.with_suffix(".live.md")
    header = [f"# 3者調査：{question}", "", f"- 日時：{dt.datetime.now().strftime('%Y-%m-%d %H:%M')}"]
    header += [f"- {l}" for l in opt.lines()]
    if followup:
        header.append(f"- 前の問いの続き：{followup['question']}")
    header.append("")
    live_p.write_text("\n".join(header + ["---", "", "# Round 1：調べる", ""]), encoding="utf-8")

    def append_live(name, x):
        with live_p.open("a", encoding="utf-8") as fp:
            fp.write(f"\n## {name} ({x['sec']:.0f}s)\n\n{x['text']}\n")

    work = tempfile.mkdtemp(prefix="trio_research_")  # empty dir: the CLIs see no project files

    def job(name, prompt, search, timeout):
        model, effort = cfg[name]
        return lambda: runners[name](prompt, model, effort, search, timeout, work)

    usage_rows, r2 = [], {}
    try:
        r1 = run_round({n: job(n, r1_prompt(question, today, angles.get(n), context, opt.searches, followup), True, opt.timeout)
                        for n in NAMES}, 1, "調べる", ui, append_live)
        usage_rows += [("1", n, r1[n]) for n in NAMES]
        notes = {n: r1[n]["text"] for n in NAMES if not r1[n].get("error")}
        if not notes:
            raise RuntimeError("3 者とも調べるのに失敗しました。")

        if opt.verify and len(notes) >= 2:
            with live_p.open("a", encoding="utf-8") as fp:
                fp.write("\n---\n\n# Round 2：お互いの確かめ\n")
            r2 = run_round({n: job(n, r2_prompt(question, today, n, notes, opt.verify_searches), True, opt.timeout)
                            for n in notes}, 2, "お互いの確かめ", ui, append_live)
            usage_rows += [("2", n, r2[n]) for n in notes]
        checks = {n: x["text"] for n, x in r2.items() if not x.get("error")}

        p3 = r3_prompt(question, today, notes, checks, followup)
        syn = run_round({chair: lambda: runners[chair](p3, opt.chair_model_eff(), opt.chair_effort, False,
                                                       opt.chair_timeout, work)}, 3, "まとめ", ui, lambda *_: None)[chair]
        usage_rows.append(("3", chair, syn))
        with live_p.open("a", encoding="utf-8") as fp:
            fp.write(f"\n---\n\n# Round 3：まとめ ({syn['sec']:.0f}s)\n\n{syn['text']}\n")
    finally:
        shutil.rmtree(work, ignore_errors=True)

    table, tot_read, tot_out = usage_table(usage_rows)
    md = header + ["---", "", "# まとめ", "", syn["text"], "", "---", "", "# 使った量", "", table, "",
                   "---", "", "# Round 1：調べる", ""]
    for n in NAMES:
        md += [f"## {opt.label(n)} ({r1[n]['sec']:.0f}s)", "", r1[n]["text"], ""]
    if r2:
        md += ["---", "", "# Round 2：お互いの確かめ", ""]
        for n, x in r2.items():
            md += [f"## {opt.label(n)} ({x['sec']:.0f}s)", "", x["text"], ""]
    out_p.write_text("\n".join(md) + "\n", encoding="utf-8")
    live_p.unlink(missing_ok=True)
    return {"summary": syn["text"], "ok": not syn.get("error"), "path": out_p, "sec": time.time() - t_start,
            "read": tot_read, "out": tot_out}


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="3-way web research harness (agy + claude + codex). "
                                             "Without --question it opens an interactive session.")
    ap.add_argument("first", nargs="?", help="Interactive: start the session with this question")
    ap.add_argument("--question", help="One-shot: research this and exit (needs no terminal)")
    ap.add_argument("--angles", nargs=3, metavar=("GEMINI", "CLAUDE", "GPT"),
                    help="Split the question into 3 angles, one per model (default: all 3 research the whole question blind)")
    ap.add_argument("--files", nargs="*", default=[], help="Optional context files given to all researchers")
    ap.add_argument("--out", help=f"One-shot: report path (default: {OUT_DIR}/<time>.md)")
    ap.add_argument("--searches", type=int, default=30, help="Search + fetch cap per researcher in Round 1")
    ap.add_argument("--verify-searches", type=int, default=10, help="Search + fetch cap per researcher in Round 2")
    ap.add_argument("--no-verify", action="store_true", help="Skip Round 2")
    ap.add_argument("--timeout", type=int, default=1800, help="Seconds per call in Rounds 1-2 (0 = no limit)")
    ap.add_argument("--chair-timeout", type=int, default=900, help="Seconds for Round 3 (0 = no limit)")
    ap.add_argument("--agy-model", default="gemini-helium-medium")
    ap.add_argument("--claude-model", default="sonnet")
    ap.add_argument("--claude-effort", default="medium")
    ap.add_argument("--codex-model", default="gpt-6.2-sol")
    ap.add_argument("--codex-effort", default="medium")
    ap.add_argument("--chair", choices=["claude", "codex", "agy"], default="claude")
    ap.add_argument("--chair-model", default=None, help="Default: opus (claude), gpt-6.3-astra (codex), gemini-4-neon-high (agy)")
    ap.add_argument("--chair-effort", default="high")
    ap.add_argument("--dry-run", action="store_true", help=argparse.SUPPRESS)  # no model calls (for testing the screen)
    args = ap.parse_args()

    opt = Opt(searches=args.searches, verify_searches=args.verify_searches, verify=not args.no_verify,
              timeout=args.timeout, chair_timeout=args.chair_timeout, agy_model=args.agy_model,
              claude_model=args.claude_model, claude_effort=args.claude_effort, codex_model=args.codex_model,
              codex_effort=args.codex_effort, chair=args.chair, chair_model=args.chair_model,
              chair_effort=args.chair_effort, angles=args.angles,
              files=[str(pathlib.Path(f).expanduser().resolve()) for f in args.files])
    runners = fake_runners() if args.dry_run else RUNNERS

    if args.question:
        out_p = args.out or OUT_DIR / f"{dt.datetime.now():%Y-%m-%d-%H%M%S}.md"
        try:
            res = research(args.question, opt, PlainUI(), out_p, None, runners)
        except KeyboardInterrupt:
            kill_all()
            sys.exit(130)
        print(f"Saved -> {res['path']}", flush=True)
        sys.exit(0 if res["ok"] else 1)
    import trio  # the interactive session lives in trio.py (/research and /debate)
    trio.session(mode="research", first=args.first, ropt=opt, runners=runners)


if __name__ == "__main__":
    main()
