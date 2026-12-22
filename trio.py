#!/usr/bin/env python3
"""trio — one interactive session for Gemini (agy), Claude (claude) and GPT (codex).

  /research   research mode: light models with web search, verify each other, deep synthesis (trio_research.py)
  /debate     debate mode: blind review, cross-rebuttal, chair synthesis, no tools (prompts of trio_debate.py)

A follow-up carries the previous summary into the next run, also across modes
(research something, then /debate to argue over the findings). /new starts fresh.

License: MIT
Author: Hikaru Miyashita (https://researchnote.org/trio-debate/)
"""
import argparse
import dataclasses
import datetime as dt
import json
import os
import pathlib
import select
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import trio_debate as td  # noqa: E402
import trio_research as tr  # noqa: E402

STATE = pathlib.Path(os.environ.get("TRIO_STATE") or pathlib.Path.home() / ".trio_state.json")
HISTORY = pathlib.Path.home() / ".trio_history"
DEBATE_DIR = tr.REPO / "out" / "debate"
KINDS = list(td.MODE_PROFILES)  # general, code, paper


# ---------------------------------------------------------------- debate mode

@dataclasses.dataclass
class DebateOpt:
    """Defaults follow trio_debate.py: deep models, no tools."""
    kind: str = "general"
    agy_model: str = "gemini-4-neon-high"
    claude_model: str = "opus"
    claude_effort: str | None = None  # None: the CLI's default depth
    codex_model: str | None = "gpt-6.3-astra"  # what past debates used; ~/.codex/config.toml still says gpt-6-astra
    codex_effort: str | None = None  # None: ~/.codex/config.toml (max)
    chair: str = "agy"
    chair_model: str | None = None  # None: the chair's own debate model
    chair_effort: str | None = None
    timeout: int = 600

    def cfg(self):
        return {"Gemini (agy)": (self.agy_model, None), "Claude (claude)": (self.claude_model, self.claude_effort),
                "GPT (codex)": (self.codex_model, self.codex_effort)}

    def chair_name(self):
        return tr.CHAIR_NAME[self.chair]

    def chair_cfg(self):
        m, e = self.cfg()[self.chair_name()]
        return self.chair_model or m, self.chair_effort or e

    def label(self, n, m=None, e=None, chair=False):
        if not chair:
            m, e = self.cfg()[n]
        if n == "GPT (codex)":
            cm, ce = tr.codex_config()
            return f"{n} / {m or cm}, {e or ce}" + ("" if m and e else "（codex の設定）")
        if n == "Gemini (agy)":
            return f"{n} / {m}"
        return f"{n} / {m}, {e or '既定の深さ'}"

    def lines(self):
        cm, ce = self.chair_cfg()
        return [
            f"議論の型：{self.kind}（{td.MODE_PROFILES[self.kind]['persona']}）",
            f"参加者：{' ／ '.join(self.label(n) for n in tr.NAMES)}（検索なし）",
            f"議長：{self.label(self.chair_name(), cm, ce, chair=True)}",
            f"時間の上限：1 回 {self.timeout // 60} 分" if self.timeout else "時間の上限：なし",
        ]


def debate(topic, opt, files, ui, out_p, followup=None, runners=tr.RUNNERS):
    context = tr.load_context(files)
    if followup:
        context = tr.followup_block(followup).strip() + ("\n\n" + context if context else "")
    cfg = opt.cfg()
    chair = opt.chair_name()
    t_start = time.time()

    out_p = pathlib.Path(out_p).expanduser().resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    live_p = out_p.with_suffix(".live.md")
    header = [f"# 3者ディベート議事録：{topic}", "", f"- 日時：{dt.datetime.now().strftime('%Y-%m-%d %H:%M')}"]
    header += [f"- {l}" for l in opt.lines()]
    header.append(f"- 対象資料：{', '.join(f'`{pathlib.Path(f).name}`' for f in files)}" if files else "- 対象資料：なし")
    if followup:
        header.append(f"- 前の続き：{followup['question']}")
    header.append("")
    live_p.write_text("\n".join(header + ["---", "", "# Round 1：ブラインド独立レビュー", ""]), encoding="utf-8")

    def append_live(name, x):
        with live_p.open("a", encoding="utf-8") as fp:
            fp.write(f"\n## {name} ({x['sec']:.0f}s)\n\n{x['text']}\n")

    work = tempfile.mkdtemp(prefix="trio_debate_")

    def job(name, prompt):
        model, effort = cfg[name]
        return lambda: runners[name](prompt, model, effort, False, opt.timeout, work)

    usage_rows, r2 = [], {}
    try:
        r1 = tr.run_round({n: job(n, td.round1_prompt(topic, context, opt.kind, n)) for n in tr.NAMES},
                          1, "ブラインド独立レビュー", ui, append_live)
        usage_rows += [("1", n, r1[n]) for n in tr.NAMES]
        ok1 = {n: r1[n]["text"] for n in tr.NAMES if not r1[n].get("error")}
        if not ok1:
            raise RuntimeError("3 者ともレビューに失敗しました。")
        if len(ok1) >= 2:
            with live_p.open("a", encoding="utf-8") as fp:
                fp.write("\n---\n\n# Round 2：相互反論・クロスレビュー\n")
            r2 = tr.run_round({n: job(n, td.round2_prompt(topic, context, n, ok1)) for n in ok1},
                              2, "相互反論", ui, append_live)
            usage_rows += [("2", n, r2[n]) for n in ok1]
        ok2 = {n: x["text"] for n, x in r2.items() if not x.get("error")}
        cm, ce = opt.chair_cfg()
        p3 = td.round3_prompt(topic, ok1, ok2)
        syn = tr.run_round({chair: lambda: runners[chair](p3, cm, ce, False, opt.timeout, work)},
                           3, "合意のまとめ", ui, lambda *_: None)[chair]
        usage_rows.append(("3", chair, syn))
        with live_p.open("a", encoding="utf-8") as fp:
            fp.write(f"\n---\n\n# Round 3：最終合意＆アクションサマリー ({syn['sec']:.0f}s)\n\n{syn['text']}\n")
    finally:
        shutil.rmtree(work, ignore_errors=True)

    table, tot_read, tot_out = tr.usage_table(usage_rows)
    md = header + ["---", "", "# Round 3：最終合意＆アクションサマリー", "", syn["text"], "",
                   "---", "", "# 使った量", "", table, "", "---", "", "# Round 1：ブラインド独立レビュー", ""]
    for n in tr.NAMES:
        md += [f"## {opt.label(n)} ({r1[n]['sec']:.0f}s)", "", r1[n]["text"], ""]
    if r2:
        md += ["---", "", "# Round 2：相互反論・クロスレビュー", ""]
        for n, x in r2.items():
            md += [f"## {opt.label(n)} ({x['sec']:.0f}s)", "", x["text"], ""]
    out_p.write_text("\n".join(md) + "\n", encoding="utf-8")
    live_p.unlink(missing_ok=True)
    return {"summary": syn["text"], "ok": not syn.get("error"), "path": out_p, "sec": time.time() - t_start,
            "read": tot_read, "out": tot_out}


# ---------------------------------------------------------------- session

HELP = """モード
  /research                調べるモード：軽いモデル＋検索で 3 者が調べ、確かめ合い、深いモデルがまとめる
  /debate [general|code|paper]   議論モード：検索なしで 3 者がレビューし、反論し合い、議長がまとめる
共通
  /settings                今のモードの設定
  /files PATH ...          資料を渡す（両方のモードで使う。/files off で外す）
  /model gemini|claude|gpt モデル [深さ]   例：/model claude opus high（今のモードだけ）
  /chair claude|codex|agy [モデル] [深さ]  まとめ役・議長
  /timeout 秒              1 回の時間の上限（0 でなし）
  /new                     前のまとめを引き継がずに新しく始める
  /last                    前のまとめをもう一度表示
  /usage                   Gemini の残りの枠
  /quit                    終わる（Ctrl+D でも）
調べるモードだけ
  /searches N              調べる段の検索の上限（1 者あたり）
  /verify N | off | on     確かめの段の検索の上限、または確かめをしない
  /angles A | B | C        切り口を Gemini・Claude・GPT に 1 つずつ（/angles off で戻す）
/ で始まらない行は、今のモードで 3 者に渡します。動いている間は Ctrl+C で止められます（3 者の CLI も止めます）。"""


def gemini_quota():
    try:
        r = subprocess.run([tr.AGY_BIN, "usage"], capture_output=True, text=True, timeout=15)
    except Exception:
        return None
    parts = []
    for line in r.stdout.splitlines():
        cols = line.split("\t")
        if len(cols) >= 3 and cols[0].startswith("Gemini"):
            when = ""
            if len(cols) >= 4 and cols[3]:
                try:
                    when = "（" + dt.datetime.fromisoformat(cols[3].replace("Z", "+00:00")).astimezone().strftime("%m/%d %H:%M") + " に戻る）"
                except ValueError:
                    pass
            kind = "週" if "Weekly" in cols[1] else "5 時間" if "Five" in cols[1] else cols[1]
            parts.append(f"{kind} {cols[2]}{when}")
    return "Gemini の残り：" + "・".join(parts) if parts else None


def read_question(prompt):
    """One question per Enter. On a terminal, lines pasted together arrive back to back and become one question."""
    lines = [input(prompt)]
    while sys.stdin.isatty() and select.select([sys.stdin], [], [], 0.05)[0]:
        try:
            lines.append(input())
        except EOFError:
            break
    return "\n".join(lines).strip()


def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(S):
    try:
        STATE.write_text(json.dumps({"mode": S["mode"], "kind": S["dopt"].kind}), encoding="utf-8")
    except OSError:
        pass


def show_settings(S, ui):
    if S["mode"] == "research":
        ui.info("モード：調べる（/debate で議論へ）")
        lines = S["ropt"].lines()
    else:
        ui.info("モード：議論（/research で調べるへ）")
        lines = S["dopt"].lines() + ([f"資料：{', '.join(S['ropt'].files)}"] if S["ropt"].files else ["資料：なし（/files で渡せます）"])
    for l in lines:
        ui.info("  " + l)


def command(line, S, ui):
    """Returns False to quit."""
    cmd, _, rest = line[1:].partition(" ")
    args = rest.split()
    ropt, dopt = S["ropt"], S["dopt"]
    cur = ropt if S["mode"] == "research" else dopt
    try:
        if cmd in ("quit", "exit", "q"):
            return False
        elif cmd == "help":
            ui.info(HELP)
        elif cmd == "research":
            S["mode"] = "research"
            save_state(S)
            show_settings(S, ui)
            if S["prev"]:
                ui.info("  前のまとめを引き継ぎます（/new で新しく）。")
        elif cmd == "debate":
            if args:
                if args[0] not in KINDS:
                    raise ValueError(args[0])
                dopt.kind = args[0]
            S["mode"] = "debate"
            save_state(S)
            show_settings(S, ui)
            if S["prev"]:
                ui.info("  前のまとめを資料として引き継ぎます（/new で新しく）。")
        elif cmd == "settings":
            show_settings(S, ui)
        elif cmd == "files":
            if args == ["off"]:
                ropt.files = []
                ui.info("資料：なし")
            else:
                missing = [a for a in args if not pathlib.Path(a).expanduser().is_file()]
                if missing or not args:
                    ui.info(f"見つからない：{', '.join(missing) or '（ファイル名がない）'}")
                else:
                    ropt.files = [str(pathlib.Path(a).expanduser().resolve()) for a in args]
                    ui.info(f"資料：{', '.join(ropt.files)}")
        elif cmd == "model":
            who = args[0]
            if who == "gemini":
                cur.agy_model = args[1]
            elif who == "claude":
                cur.claude_model = args[1]
                cur.claude_effort = args[2] if len(args) > 2 else cur.claude_effort
            elif who == "gpt":
                cur.codex_model = args[1]
                cur.codex_effort = args[2] if len(args) > 2 else cur.codex_effort
            else:
                raise ValueError(who)
            show_settings(S, ui)
        elif cmd == "chair":
            if args[0] not in tr.CHAIR_NAME:
                raise ValueError(args[0])
            cur.chair = args[0]
            cur.chair_model = args[1] if len(args) > 1 else None
            cur.chair_effort = args[2] if len(args) > 2 else (cur.chair_effort if S["mode"] == "research" else None)
            show_settings(S, ui)
        elif cmd == "timeout":
            cur.timeout = int(args[0])
            show_settings(S, ui)
        elif cmd == "new":
            S["prev"] = None
            ui.info("前のまとめを引き継がずに、新しく始めます。")
        elif cmd == "last":
            if S["last"]:
                ui.markdown(S["last"]["summary"])
                ui.info(f"保存：{S['last']['path']}")
            else:
                ui.info("まだ何もしていません。")
        elif cmd == "usage":
            ui.info(gemini_quota() or "Gemini の残りを読めませんでした。")
        elif cmd in ("searches", "verify", "angles"):
            if S["mode"] != "research":
                ui.info(f"/{cmd} は調べるモードだけです（/research で切り替え）。")
            elif cmd == "searches":
                ropt.searches = int(args[0])
                show_settings(S, ui)
            elif cmd == "verify":
                if args[0] == "off":
                    ropt.verify = False
                elif args[0] == "on":
                    ropt.verify = True
                else:
                    ropt.verify, ropt.verify_searches = True, int(args[0])
                show_settings(S, ui)
            else:
                if rest.strip() == "off":
                    ropt.angles = None
                else:
                    parts = [p.strip() for p in rest.replace("｜", "|").split("|") if p.strip()]
                    if len(parts) != 3:
                        ui.info("切り口は 3 つ、| で区切ってください（Gemini | Claude | GPT の順）")
                        return True
                    ropt.angles = parts
                show_settings(S, ui)
        else:
            ui.info(f"知らないコマンド：/{cmd}（/help で一覧）")
    except (IndexError, ValueError):
        ui.info(f"使い方が違います：{line}（/help で一覧）")
    return True


def make_ui():
    if (sys.stdin.isatty() and sys.stdout.isatty()) or os.environ.get("TRIO_FORCE_RICH"):
        try:
            from rich.console import Console
            return tr.RichUI(Console(force_terminal=True) if os.environ.get("TRIO_FORCE_RICH") else Console())
        except ImportError:
            pass
    return tr.PlainUI(excerpts=True)


def session(mode=None, first=None, ropt=None, dopt=None, runners=None, kind=None):
    runners = runners or tr.RUNNERS
    saved = load_state()
    dopt = dopt or DebateOpt()
    dopt.kind = kind or (saved.get("kind") if saved.get("kind") in KINDS else None) or dopt.kind
    S = {"mode": mode or saved.get("mode") or "research", "ropt": ropt or tr.Opt(), "dopt": dopt,
         "prev": None, "last": None}
    ui = make_ui()
    if sys.stdin.isatty():
        try:
            import atexit
            import readline
            if HISTORY.exists():
                readline.read_history_file(HISTORY)
            readline.set_history_length(1000)
            atexit.register(lambda: readline.write_history_file(HISTORY))
        except Exception:
            pass

    ui.info("trio — Gemini・Claude・GPT の 3 者（/research で調べる、/debate で議論）")
    show_settings(S, ui)
    quota = gemini_quota() if runners is tr.RUNNERS else None
    if quota:
        ui.info("  " + quota)
    ui.info("  /help でコマンド一覧。続けて打つと前のまとめを踏まえます（/new で新しく）。")

    pending = first
    while True:
        if S["mode"] == "research":
            prompt = "\n続けて調べる（/new で新しく） > " if S["prev"] else "\n調べたいこと > "
        else:
            prompt = f"\n続けて議論（{S['dopt'].kind}・/new で新しく） > " if S["prev"] else f"\n議題（{S['dopt'].kind}） > "
        if pending:
            q, pending = pending, None
            ui.info(prompt.lstrip("\n") + q)
        else:
            try:
                q = read_question(prompt)
            except EOFError:
                ui.info("")
                break
            except KeyboardInterrupt:
                ui.info("")
                continue
        if not q:
            continue
        if q.startswith("/"):
            if not command(q, S, ui):
                break
            continue
        base = (tr.OUT_DIR if S["mode"] == "research" else DEBATE_DIR) / f"{dt.datetime.now():%Y-%m-%d-%H%M%S}"
        out_p, i = base.with_suffix(".md"), 2
        while out_p.exists() or out_p.with_suffix(".live.md").exists():
            out_p, i = base.parent / f"{base.name}-{i}.md", i + 1
        try:
            if S["mode"] == "research":
                res = tr.research(q, S["ropt"], ui, out_p, S["prev"], runners)
            else:
                res = debate(q, S["dopt"], S["ropt"].files, ui, out_p, S["prev"], runners)
        except KeyboardInterrupt:
            tr.kill_all()
            ui.info("\n止めました。途中の記録は " + str(out_p.with_suffix(".live.md")) + " にあります。")
            continue
        except RuntimeError as e:
            ui.info(f"\n{e}")
            continue
        ui.info("")
        ui.markdown(res["summary"])
        m, s = divmod(int(res["sec"]), 60)
        ui.info(f"\n保存：{res['path']} ／ {m} 分 {s} 秒 ／ 読んだ量 {res['read'] / 10000:.1f} 万・書いた量 {res['out'] / 10000:.1f} 万トークン")
        S["last"] = res
        if res["ok"]:
            S["prev"] = {"question": q, "summary": res["summary"]}


def main():
    ap = argparse.ArgumentParser(description="trio: Gemini + Claude + GPT in one session (/research, /debate)")
    ap.add_argument("first", nargs="?", help="Start the session with this question or topic")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--research", action="store_true", help="Start in research mode")
    g.add_argument("--debate", nargs="?", const="", choices=[""] + KINDS, help="Start in debate mode (general, code, paper)")
    ap.add_argument("--dry-run", action="store_true", help=argparse.SUPPRESS)  # no model calls (for testing the screen)
    args = ap.parse_args()
    mode = "research" if args.research else "debate" if args.debate is not None else None
    session(mode=mode, first=args.first, kind=args.debate or None, runners=tr.fake_runners() if args.dry_run else None)


if __name__ == "__main__":
    main()
