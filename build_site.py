#!/usr/bin/env python3
"""Build static technical walkthrough site for trio-debate from the real trio_debate.py source."""
import html
import json
import pathlib
import re
import shutil

ROOT = pathlib.Path(__file__).resolve().parent
SRC_PY = ROOT / "trio_debate.py"
PUB = ROOT / "public"
BASE = "https://researchnote.org/trio-debate/"
REPO_URL = "https://github.com/hikaru0706/trio-debate"
NAME = "Trio Debate ハーネス"
TITLE = "Trio Debate ハーネス｜Gemini・Claude・GPT を Python で自動ディベートさせる外側ラッパー"
DESC = "Antigravity CLI (agy)・Claude Code・Codex CLI を Python 標準ライブラリだけで並列オーケストレーションし、定額サブスク枠・読み取り専用で 3 者ブラインドディベート＆相互反論を回すハーネスの設計と全コード解説。"


def extract_func(src: str, func_names: list[str]) -> str:
    lines = src.splitlines()
    out = []
    for fn in func_names:
        start = None
        for i, ln in enumerate(lines):
            if ln.startswith(f"def {fn}("):
                start = i
                break
        if start is None:
            continue
        end = len(lines)
        for j in range(start + 1, len(lines)):
            if re.match(r"^(def |class |[A-Z_]+ =|if __name__)", lines[j]):
                end = j
                break
        while end > start and not lines[end - 1].strip():
            end -= 1
        out.append("\n".join(lines[start:end]))
    return "\n\n\n".join(out)


def build():
    PUB.mkdir(parents=True, exist_ok=True)
    code_full = SRC_PY.read_text(encoding="utf-8")
    n_lines = len(code_full.splitlines())

    code_runners = extract_func(code_full, ["run_agy", "run_claude", "run_codex"])
    code_parallel = extract_func(code_full, ["load_context", "run_parallel_round"])
    code_prompts = extract_func(code_full, ["round2_prompt", "round3_prompt"])

    # Copy shared og.png if available
    og_cand = pathlib.Path.home() / "personal/researchnote/hub/og.png"
    if og_cand.exists():
        shutil.copy2(og_cand, PUB / "og.png")

    faqs = [
        (
            "従量課金の API キーは必要ですか？",
            "不要です。agy・claude・codex の各公式 CLI の正規ヘッドレス実行モードを呼び出す外側ラッパー設計なので、それぞれの既存の定額サブスク枠の範囲で規約準拠のまま動作します。",
        ),
        (
            "実行中にプロジェクトのファイルや稼働中の GPU 学習を壊しませんか？",
            "壊しません。入力ファイルは外側 Python が読み込んでテキストとして渡し、Claude は --tools \"\"、Codex は -s read-only --ephemeral、agy は --disable-slash-commands＋ツール不使用指示で起動するため、対象リポジトリへ書き込みを行いません。",
        ),
        (
            "なぜ Round 1 を並列・ブラインドにして、Round 2 で相互反論させるのですか？",
            "1 社ずつ順番に意見を見せると、後から発言するモデルが前のモデルに同調するバイアスが強く働きます。最初に独立レビューを並列取得し、Round 2 で互いの主張へ反論・撤回を強制することで、単体モデルでは見落とす穴や前提ミスが浮き彫りになります。",
        ),
        (
            "外部 Python パッケージのインストールは必要ですか？",
            "不要です。concurrent.futures・subprocess・argparse・tempfile など Python 3 標準ライブラリのみで完結しており、pip install なしで動きます。",
        ),
    ]

    ld_article = {
        "@context": "https://schema.org",
        "@type": "TechArticle",
        "headline": TITLE,
        "description": DESC,
        "url": BASE,
        "inLanguage": "ja",
        "datePublished": "2026-12-21",
        "dateModified": "2026-12-21",
        "author": {
            "@type": "Person",
            "name": "Hikaru Miyashita",
            "alternateName": "宮下 晃",
            "url": "https://researchnote.org/about/",
        },
        "codeRepository": REPO_URL,
        "programmingLanguage": "Python",
    }
    ld_faq = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
            for q, a in faqs
        ],
    }

    e = html.escape
    faq_html = "".join(f"<dt>{e(q)}</dt><dd>{e(a)}</dd>" for q, a in faqs)

    page = f'''<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(TITLE)}</title>
<meta name="description" content="{e(DESC)}">
<link rel="canonical" href="{BASE}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="Research Note">
<meta property="og:title" content="{e(TITLE)}">
<meta property="og:description" content="{e(DESC)}">
<meta property="og:url" content="{BASE}">
<meta property="og:image" content="https://researchnote.org/trio-debate/og.png">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{json.dumps(ld_article, ensure_ascii=False)}</script>
<script type="application/ld+json">{json.dumps(ld_faq, ensure_ascii=False)}</script>
<style>
:root{{
  color-scheme: light;
  --bg:#f4f3ef; --paper:#ffffff; --ink:#1d1d1b; --sub:#5a5852; --line:#dcd9d0;
  --code-bg:#191c22; --code-ink:#e8eaed; --code-dim:#8d94a0;
  --accent:#2563eb; --accent-soft:#e6effd; --green:#0f766e; --warm:#d97706;
}}
@media (prefers-color-scheme: dark){{
  :root{{
    color-scheme: dark;
    --bg:#121316; --paper:#1b1d22; --ink:#ecebe7; --sub:#a3a6ad; --line:#2e313a;
    --accent:#60a5fa; --accent-soft:#1c2940; --green:#2dd4bf; --warm:#fbbf24;
  }}
}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:"Hiragino Sans","Noto Sans JP","Yu Gothic",system-ui,sans-serif;line-height:1.85;font-size:16px}}
a{{color:var(--accent)}}
code,pre{{font-family:"SFMono-Regular",Menlo,Consolas,"Noto Sans Mono CJK JP",monospace}}
:not(pre)>code{{background:var(--accent-soft);padding:1px 6px;border-radius:4px;font-size:.88em}}
.wrap{{max-width:880px;margin:0 auto;padding:0 20px}}
header.hero{{background:var(--code-bg);color:#f3f4f6;padding:48px 0 42px;border-bottom:4px solid var(--accent)}}
.eyebrow{{font-size:12.5px;letter-spacing:.12em;color:#93c5fd;margin:0 0 10px;text-transform:uppercase}}
.hero h1{{font-size:clamp(25px,4.8vw,38px);line-height:1.38;margin:0 0 14px}}
.hero .lead{{font-size:16.5px;max-width:44em;margin:0 0 18px;color:#d1d5db}}
.hero-links{{display:flex;flex-wrap:wrap;gap:10px;margin-top:16px}}
.btn{{display:inline-block;padding:8px 16px;border-radius:999px;font-size:14px;font-weight:700;text-decoration:none;border:1px solid #475569;color:#f3f4f6}}
.btn.primary{{background:var(--accent);border-color:var(--accent);color:#fff}}
.btn:hover{{opacity:.9}}
.stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin-top:24px}}
.stat{{background:#111318;border:1px solid #2b303b;border-radius:10px;padding:12px 14px}}
.stat b{{display:block;font-size:20px;color:#fff}}
.stat span{{font-size:12.5px;color:#9ca3af}}
main{{padding:12px 0 64px}}
section{{margin:48px 0}}
h2{{font-size:23px;line-height:1.45;margin:0 0 14px;padding-top:10px;border-top:3px solid var(--ink)}}
h2 .no{{color:var(--accent);margin-right:.4em}}
h3{{font-size:18px;margin:26px 0 8px}}
p{{margin:0 0 1em}}
.card{{background:var(--paper);border:1px solid var(--line);border-radius:10px;padding:18px 20px;margin:16px 0}}
.callout{{background:var(--paper);border-left:5px solid var(--accent);padding:14px 18px;border-radius:0 10px 10px 0;margin:16px 0}}
.tblwrap{{overflow-x:auto;border:1px solid var(--line);border-radius:10px;margin:16px 0}}
table{{width:100%;border-collapse:collapse;font-size:14.5px;background:var(--paper)}}
th,td{{border-bottom:1px solid var(--line);padding:10px 12px;text-align:left;vertical-align:top}}
th{{font-size:13px;color:var(--sub);font-weight:700;background:var(--bg)}}
td.num,th.num{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}
.codebox{{position:relative;margin:14px 0}}
.codehead{{display:flex;justify-content:space-between;align-items:center;background:#111318;color:#cbd5e1;padding:7px 14px;border-radius:10px 10px 0 0;font-size:12.5px;border:1px solid #2b303b;border-bottom:0}}
.copybtn{{background:#2563eb;color:#fff;border:0;border-radius:6px;padding:3px 10px;font-size:12px;cursor:pointer;font-weight:600}}
.copybtn:hover{{opacity:.88}}
pre.code{{background:var(--code-bg);color:var(--code-ink);margin:0;padding:15px 16px;border-radius:0 0 10px 10px;border:1px solid #2b303b;font-size:12.8px;line-height:1.62;overflow:auto;max-height:560px}}
pre.code.solo{{border-radius:10px}}
.arch{{background:var(--paper);border:1px solid var(--line);border-radius:12px;padding:18px;margin:18px 0;overflow-x:auto}}
.arch svg{{width:100%;min-width:620px;height:auto;display:block}}
.bars{{margin:14px 0}}
.barrow{{display:grid;grid-template-columns:150px 1fr 72px;gap:10px;align-items:center;margin:8px 0;font-size:14px}}
.bartrack{{background:var(--bg);border:1px solid var(--line);border-radius:6px;height:22px;overflow:hidden}}
.barfill{{height:100%;border-radius:5px}}
.barfill.gem{{background:#2563eb}}
.barfill.cla{{background:#d97706}}
.barfill.gpt{{background:#0f766e}}
dl.faq{{margin:0}}
dl.faq dt{{font-weight:700;margin-top:16px;color:var(--ink)}}
dl.faq dd{{margin:4px 0 0;color:var(--sub)}}
details.fullcode summary{{cursor:pointer;font-weight:700;padding:12px 16px;background:var(--paper);border:1px solid var(--line);border-radius:10px}}
details.fullcode[open] summary{{border-radius:10px 10px 0 0;border-bottom:0}}
@media(max-width:600px){{.barrow{{grid-template-columns:1fr 64px}}.barrow .lbl{{grid-column:1/-1}}}}
</style>
</head>
<body>
<header class="hero">
  <div class="wrap">
    <p class="eyebrow">Outer Orchestration Harness · Zero Dependencies · Python {n_lines} Lines</p>
    <h1>Trio Debate ハーネス<br>Gemini・Claude・GPT を 3 者自動ディベートさせる</h1>
    <p class="lead"><b>Antigravity CLI (<code>agy</code>)</b>・<b>Claude Code (<code>claude</code>)</b>・<b>Codex CLI (<code>codex</code>)</b> の 3 大公式 CLI を Python 標準ライブラリだけで並列オーケストレーションし、<b>定額サブスク枠のまま・読み取り専用</b>で「ブラインド独立レビュー → 相互反論 → 合意統合」を回す軽量ハーネスの仕組みと全ソースコードです。</p>
    <div class="hero-links">
      <a class="btn primary" href="{REPO_URL}" target="_blank" rel="noopener">GitHub リポジトリを見る ↗</a>
      <a class="btn" href="#full-code">全ソースコード（{n_lines}行）</a>
      <a class="btn" href="#usage">使い方・コマンド例</a>
      <a class="btn" href="/harness/">姉妹ノート：生のレスポンスとハーネス</a>
    </div>
    <div class="stats">
      <div class="stat"><b>{n_lines} 行</b><span>Python 標準ライブラリのみ</span></div>
      <div class="stat"><b>API 課金 ¥0</b><span>3社の公式CLI・定額枠を活用</span></div>
      <div class="stat"><b>Read-Only</b><span>稼働中GPUやリポジトリに無干渉</span></div>
      <div class="stat"><b>6分26秒</b><span>3.5万字・3ラウンド実測完走</span></div>
    </div>
  </div>
</header>

<main class="wrap">

<section id="why">
  <h2><span class="no">01</span>なぜ「外側ラッパー・ハーネス」なのか</h2>
  <p>AI エージェントのハーネスには 2 つの層があります。1 つは 1 回のタスク内でファイル読み込みやコマンド実行を回す<strong>内側ループ（Micro-loop）</strong>、もう 1 つは複数モデル・複数フェーズ・決定論的チェックを束ねる<strong>外側ループ（Macro-loop）</strong>です。</p>
  <div class="callout">
    <strong>設計のコア判断：</strong>内側ループまで自前で書くと従量課金 API キーが必須になりますが、各社公式 CLI の正規ヘッドレス口（<code>agy -p</code> / <code>claude -p</code> / <code>codex exec</code>）を関数として呼び出す<strong>外側ラッパー</strong>に徹すれば、既存の定額サブスク枠・規約準拠のまま、異種フロンティア 3 モデルを自在にオーケストレーションできます。
  </div>
  <div class="arch" aria-label="Trio Debate アーキテクチャ図">
    <svg viewBox="0 0 760 270" role="img">
      <defs>
        <marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
          <path d="M 0 1 L 10 5 L 0 9 z" fill="#64748b"/>
        </marker>
      </defs>
      <!-- Input -->
      <rect x="10" y="95" width="125" height="80" rx="10" fill="var(--bg)" stroke="var(--accent)" stroke-width="2"/>
      <text x="72" y="126" text-anchor="middle" font-size="13" font-weight="700" fill="var(--ink)">入力ファイル群</text>
      <text x="72" y="146" text-anchor="middle" font-size="11" fill="var(--sub)">load_context()</text>
      <text x="72" y="162" text-anchor="middle" font-size="10.5" fill="var(--sub)">同一条件で束ねる</text>

      <!-- Round 1 -->
      <rect x="170" y="16" width="175" height="238" rx="10" fill="var(--bg)" stroke="var(--line)" stroke-width="1.5" stroke-dasharray="5 3"/>
      <text x="257" y="38" text-anchor="middle" font-size="12" font-weight="700" fill="var(--accent)">Round 1：ブラインド並列</text>
      <rect x="186" y="52" width="143" height="52" rx="8" fill="var(--paper)" stroke="#2563eb" stroke-width="1.8"/>
      <text x="257" y="74" text-anchor="middle" font-size="12.5" font-weight="700" fill="var(--ink)">Gemini (agy -p)</text>
      <text x="257" y="92" text-anchor="middle" font-size="10.5" fill="var(--sub)">統計・ROI 視点</text>
      <rect x="186" y="116" width="143" height="52" rx="8" fill="var(--paper)" stroke="#d97706" stroke-width="1.8"/>
      <text x="257" y="138" text-anchor="middle" font-size="12.5" font-weight="700" fill="var(--ink)">Claude (claude -p)</text>
      <text x="257" y="156" text-anchor="middle" font-size="10.5" fill="var(--sub)">論理・設計 視点</text>
      <rect x="186" y="180" width="143" height="52" rx="8" fill="var(--paper)" stroke="#0f766e" stroke-width="1.8"/>
      <text x="257" y="202" text-anchor="middle" font-size="12.5" font-weight="700" fill="var(--ink)">GPT (codex exec)</text>
      <text x="257" y="220" text-anchor="middle" font-size="10.5" fill="var(--sub)">実装・リーク 視点</text>

      <!-- Round 2 -->
      <rect x="385" y="16" width="175" height="238" rx="10" fill="var(--bg)" stroke="var(--line)" stroke-width="1.5" stroke-dasharray="5 3"/>
      <text x="472" y="38" text-anchor="middle" font-size="12" font-weight="700" fill="var(--warm)">Round 2：相互反論並列</text>
      <rect x="401" y="52" width="143" height="52" rx="8" fill="var(--paper)" stroke="#2563eb" stroke-width="1.8"/>
      <text x="472" y="74" text-anchor="middle" font-size="12.5" font-weight="700" fill="var(--ink)">Gemini 反論</text>
      <text x="472" y="92" text-anchor="middle" font-size="10.5" fill="var(--sub)">他2者の採否・修正</text>
      <rect x="401" y="116" width="143" height="52" rx="8" fill="var(--paper)" stroke="#d97706" stroke-width="1.8"/>
      <text x="472" y="138" text-anchor="middle" font-size="12.5" font-weight="700" fill="var(--ink)">Claude 反論</text>
      <text x="472" y="156" text-anchor="middle" font-size="10.5" fill="var(--sub)">他2者の採否・修正</text>
      <rect x="401" y="180" width="143" height="52" rx="8" fill="var(--paper)" stroke="#0f766e" stroke-width="1.8"/>
      <text x="472" y="202" text-anchor="middle" font-size="12.5" font-weight="700" fill="var(--ink)">GPT 反論</text>
      <text x="472" y="220" text-anchor="middle" font-size="10.5" fill="var(--sub)">他2者の採否・修正</text>

      <!-- Round 3 -->
      <rect x="600" y="62" width="150" height="146" rx="10" fill="var(--accent-soft)" stroke="var(--accent)" stroke-width="2"/>
      <text x="675" y="94" text-anchor="middle" font-size="12.5" font-weight="700" fill="var(--ink)">Round 3：議長統合</text>
      <text x="675" y="116" text-anchor="middle" font-size="11" fill="var(--sub)">合意テーブル</text>
      <text x="675" y="134" text-anchor="middle" font-size="11" fill="var(--sub)">対立点と判断基準</text>
      <text x="675" y="152" text-anchor="middle" font-size="11" fill="var(--sub)">推奨タイムライン</text>
      <text x="675" y="184" text-anchor="middle" font-size="11" font-weight="700" fill="var(--accent)">debate.md / .live.md</text>

      <!-- Arrows -->
      <line x1="135" y1="135" x2="180" y2="78" stroke="#64748b" stroke-width="1.8" marker-end="url(#arr)"/>
      <line x1="135" y1="135" x2="180" y2="142" stroke="#64748b" stroke-width="1.8" marker-end="url(#arr)"/>
      <line x1="135" y1="135" x2="180" y2="206" stroke="#64748b" stroke-width="1.8" marker-end="url(#arr)"/>

      <line x1="345" y1="135" x2="395" y2="78" stroke="#64748b" stroke-width="1.8" marker-end="url(#arr)"/>
      <line x1="345" y1="135" x2="395" y2="142" stroke="#64748b" stroke-width="1.8" marker-end="url(#arr)"/>
      <line x1="345" y1="135" x2="395" y2="206" stroke="#64748b" stroke-width="1.8" marker-end="url(#arr)"/>

      <line x1="560" y1="135" x2="594" y2="135" stroke="#64748b" stroke-width="2" marker-end="url(#arr)"/>
    </svg>
  </div>
</section>

<section id="clis">
  <h2><span class="no">02</span>3 大公式 CLI を安全に叩く実装の詳細</h2>
  <p>各 CLI はヘッドレス実行の引数・標準入力の受け取り方・読み取り専用ガードの方法が少しずつ異なります。ハーネス側で 3 つのラッパー関数（<code>run_agy</code>・<code>run_claude</code>・<code>run_codex</code>）に吸収し、共通の <code>(text, elapsed_sec)</code> インタフェースへ揃えています。</p>
  <div class="tblwrap">
    <table>
      <thead><tr><th>モデル / CLI</th><th>非対話起動フラグ</th><th>読み取り専用・副作用防止</th><th>出力の取り方</th></tr></thead>
      <tbody>
        <tr><td><b>Gemini</b><br><code>agy</code></td><td><code>-p &lt;prompt&gt; --output-format text</code></td><td><code>--disable-slash-commands</code>＋ツール不使用明示</td><td><code>stdout</code> を直接取得</td></tr>
        <tr><td><b>Claude</b><br><code>claude</code></td><td><code>-p --output-format text</code>（<code>stdin</code> 入力）</td><td><code>--tools ""</code>（全ツール無効）＋<code>--no-session-persistence</code></td><td><code>stdout</code> を直接取得</td></tr>
        <tr><td><b>GPT</b><br><code>codex</code></td><td><code>exec -</code>（<code>stdin</code> 入力）</td><td><code>-s read-only --ephemeral --skip-git-repo-check</code></td><td><code>-o &lt;tempfile&gt;</code> で最終応答だけ安全抽出</td></tr>
      </tbody>
    </table>
  </div>

  <div class="codebox">
    <div class="codehead"><span>trio_debate.py — 3 つの CLI ランナー関数（実コード）</span><button class="copybtn" data-copy="runners">コピー</button></div>
    <pre class="code" id="runners">{e(code_runners)}</pre>
  </div>
  <p>特に <code>codex exec</code> は標準出力に思考ログや実行メタデータが混ざることがあるため、<code>-o</code> で一時ファイルへ<strong>最終メッセージのみ</strong>を書き出させて読み戻し、<code>finally</code> で確実に掃除しています。<code>claude</code> は <code>--tools ""</code> を渡すことでファイル変更やシェル実行を物理的にゼロ化しています。</p>
</section>

<section id="orchestration">
  <h2><span class="no">03</span>並列実行・リアルタイム観戦・同調バイアス除去</h2>
  <h3>同一コンテキスト配布と並列実行（<code>ThreadPoolExecutor</code>）</h3>
  <p>各モデルに自分でファイル探索をさせると、読んだ範囲の違いでレビュー品質がブレたり、作業ツリーを汚すリスクが出ます。そこで外側 Python の <code>load_context()</code> が対象ファイルを 1 回だけ読み込んで 1 つのテキストに束ね、<code>ThreadPoolExecutor(max_workers=3)</code> で 3 社へ同時投入します。<code>as_completed()</code> で終わったモデルから即座に <code>.live.md</code> へ追記するため、別ターミナルから <code>tail -f</code> でリアルタイムに議論の進行を観戦できます。</p>
  <div class="codebox">
    <div class="codehead"><span>trio_debate.py — コンテキスト梱包と並列実行＋逐次書き出し</span><button class="copybtn" data-copy="parallel">コピー</button></div>
    <pre class="code" id="parallel">{e(code_parallel)}</pre>
  </div>

  <h3>同調バイアスを壊す Round 2 / Round 3 プロンプト</h3>
  <p>LLM に他者の意見を見せると「素晴らしい指摘です」と同調しがちです。Round 1 を完全ブラインドにした上で、Round 2 では<strong>「単なる同調は禁止」「反論・優先度の引き下げ・見落としを遠慮なく書く」</strong>と明示的に対立を要求し、最後に Round 3 の議長が「3/3 完全合意」と「意見が割れたトレードオフ」を分離してテーブル化します。</p>
  <div class="codebox">
    <div class="codehead"><span>trio_debate.py — 相互反論（Round 2）と議長統合（Round 3）</span><button class="copybtn" data-copy="prompts">コピー</button></div>
    <pre class="code" id="prompts">{e(code_prompts)}</pre>
  </div>
</section>

<section id="bench">
  <h2><span class="no">04</span>実測データ：3.5 万字の ML 研究論文査読で回した結果</h2>
  <p>実際に手元の機械学習論文ドラフト・結果テーブル・実験 README の 5 ファイル（計 <b>35,580 文字</b>）を入力し、RTX 5070 で本実験の学習を回したまま裏側で 3 ラウンド完走させたときの実測タイムです。</p>
  <div class="card">
    <div class="bars">
      <div class="barrow"><span class="lbl">R1 Gemini (agy)</span><div class="bartrack"><div class="barfill gem" style="width:42.3%"></div></div><span class="num">67.0 s</span></div>
      <div class="barrow"><span class="lbl">R1 Claude (claude)</span><div class="bartrack"><div class="barfill cla" style="width:92.6%"></div></div><span class="num">146.7 s</span></div>
      <div class="barrow"><span class="lbl">R1 GPT (codex)</span><div class="bartrack"><div class="barfill gpt" style="width:100%"></div></div><span class="num">158.4 s</span></div>
      <div class="barrow"><span class="lbl">R2 Gemini (agy)</span><div class="bartrack"><div class="barfill gem" style="width:30.6%"></div></div><span class="num">48.4 s</span></div>
      <div class="barrow"><span class="lbl">R2 GPT (codex)</span><div class="bartrack"><div class="barfill gpt" style="width:78.8%"></div></div><span class="num">124.8 s</span></div>
      <div class="barrow"><span class="lbl">R2 Claude (claude)</span><div class="bartrack"><div class="barfill cla" style="width:98.9%"></div></div><span class="num">156.6 s</span></div>
      <div class="barrow"><span class="lbl">R3 議長統合 (agy)</span><div class="bartrack"><div class="barfill gem" style="width:44.6%"></div></div><span class="num">70.7 s</span></div>
    </div>
    <p style="margin:10px 0 0;font-size:14px;color:var(--sub)">7 回のモデル呼び出しの合計処理時間は <b>772.6 秒（約 12.9 分）</b>ですが、Round 1・Round 2 を 3 並列化したことで実経過時間は <b>386 秒（6 分 26 秒）</b>・約 2 倍に短縮されました。</p>
  </div>
  <div class="card">
    <h3 style="margin-top:0">単体モデルでは起きなかった「異種衝突の効用」</h3>
    <ul style="margin:0;padding-left:1.3em">
      <li><b>1 社だけが気づいたデータ前処理の盲点</b>：GPT が前処理パイプラインのゼロ埋め領域とタイルサイズ拡大の交絡を発見し、Round 2 で Gemini・Claude の双方が「最優先で監査すべき仮説」として即採用。</li>
      <li><b>相互批判による自己撤回（収束）</b>：Round 1 で Gemini が出した「実験の早期打ち切り案」を他 2 社が統計的検出力・optional stopping の観点で批判 → Round 2 で Gemini が自ら撤回。逆に Claude が出した「階層モデル案」も巻物自由度の不足を指摘され Round 2 で撤回。</li>
      <li><b>合意と未解決論点の分離</b>：3 者が完全一致した必須アクションと、意見が割れた判断ポイント（実行タイミング・追加実験の採否）が自動で整理され、人間の意思決定コストが大幅に下がりました。</li>
    </ul>
  </div>
</section>

<section id="usage">
  <h2><span class="no">05</span>使い方（コピペで即実行）</h2>
  <p><code>agy</code>・<code>claude</code>・<code>codex</code> の 3 つがログイン済みであれば、Python 3 だけで追加インストールなしに動きます。</p>
  <div class="codebox">
    <div class="codehead"><span>基本コマンド（general / code / paper モード切替対応）</span><button class="copybtn" data-copy="cmd">コピー</button></div>
    <pre class="code" id="cmd">git clone {REPO_URL}.git
cd trio-debate

# 1. 論文・実験設計の査読ディベート
python3 trio_debate.py \\
  --mode paper \\
  --topic "実験設計の交絡と次の一手を厳密に議論する" \\
  --files paper.tex tab_effects.tex README.md \\
  --out out/debate_paper.md

# 2. コードレビュー（バグ・競合・設計欠陥の洗い出し）
python3 trio_debate.py \\
  --mode code \\
  --topic "競合状態・エッジケース・性能ボトルネックのレビュー" \\
  --files src/worker.py src/queue.py \\
  --out out/debate_code.md

# 3. 別ターミナルでリアルタイム観戦（1発言ごとに追記）
tail -f out/debate_paper.live.md</pre>
  </div>
</section>

<section id="full-code">
  <h2><span class="no">06</span>全ソースコード（<code>trio_debate.py</code>）</h2>
  <p>このページはビルド時に実際の <code>trio_debate.py</code>（{n_lines} 行）を読み込んで埋め込んでいるため、GitHub リポジトリ上の実コードと常に完全一致しています。</p>
  <details class="fullcode" open>
    <summary>trio_debate.py 全文を表示（{n_lines} 行・MIT License）</summary>
    <div class="codebox" style="margin:0">
      <div class="codehead" style="border-radius:0"><span>trio_debate.py</span><button class="copybtn" data-copy="fullsrc">全文コピー</button></div>
      <pre class="code" id="fullsrc" style="max-height:680px">{e(code_full)}</pre>
    </div>
  </details>
</section>

<section id="faq">
  <h2><span class="no">07</span>よくある質問</h2>
  <dl class="faq">{faq_html}</dl>
</section>

</main>

<script>
document.querySelectorAll('.copybtn').forEach(btn => {{
  btn.addEventListener('click', () => {{
    const el = document.getElementById(btn.dataset.copy);
    if (!el) return;
    navigator.clipboard.writeText(el.textContent).then(() => {{
      const orig = btn.textContent;
      btn.textContent = 'コピーしました';
      setTimeout(() => btn.textContent = orig, 1500);
    }});
  }});
}});
</script>
<script async src="https://unei-dash.web.app/pv.js" data-site="researchnote"></script>
</body>
</html>
'''
    (PUB / "index.html").write_text(page, encoding="utf-8")
    print(f"Built {PUB / 'index.html'} ({len(page):,} bytes, embedded {n_lines} lines of trio_debate.py)")


if __name__ == "__main__":
    build()
