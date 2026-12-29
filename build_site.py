#!/usr/bin/env python3
"""Build static technical walkthrough site AND Trio Debate Library from real trio_debate.py and case Markdown files."""
import html
import json
import pathlib
import re
import shutil
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent
SRC_PY = ROOT / "trio_debate.py"
CAT_JSON = ROOT / "library/catalog.json"
PUB = ROOT / "public"
BASE = "https://researchnote.org/trio-debate"
REPO_URL = "https://github.com/hikaru0706/trio-debate"
TITLE = "Trio Debate ハーネス｜Gemini・Claude・GPT を Python で自動ディベートさせる外側ラッパー"
DESC = "Antigravity CLI (agy)・Claude Code・Codex CLI を Python 標準ライブラリだけで並列オーケストレーションし、定額サブスク枠・読み取り専用で 3 者ブラインドディベート＆相互反論を回すハーネスの設計・全コード・公開ディベート図書館。"

E = html.escape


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


def md_inline(s: str) -> str:
    # Escape HTML first, preserve inline code spans
    parts = re.split(r"(`[^`]+`)", s)
    out = []
    for i, part in enumerate(parts):
        if i % 2 == 1:
            out.append(f"<code>{E(part[1:-1])}</code>")
        else:
            t = E(part)
            t = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
            t = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", t)
            t = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r'<a href="\2" target="_blank" rel="noopener">\1</a>', t)
            t = t.replace("&lt;br&gt;", "<br>")
            out.append(t)
    return "".join(out)


def md_to_html(md: str) -> str:
    lines = md.splitlines()
    out = []
    i = 0
    n = len(lines)
    while i < n:
        ln = lines[i]
        stripped = ln.strip()
        if not stripped:
            i += 1
            continue
        if stripped == "---":
            out.append("<hr>")
            i += 1
            continue
        if stripped.startswith("```"):
            code_lines = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            out.append(f'<pre class="code solo">{E(chr(10).join(code_lines))}</pre>')
            continue
        m_h = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if m_h:
            lvl = min(5, len(m_h.group(1)) + 1)
            out.append(f"<h{lvl}>{md_inline(m_h.group(2))}</h{lvl}>")
            i += 1
            continue
        # Table
        if stripped.startswith("|") and i + 1 < n and re.match(r"^\|[\s:|\-]+\|?$", lines[i + 1].strip()):
            hdr = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            th = "".join(f"<th>{md_inline(c)}</th>" for c in hdr)
            tb = "".join("<tr>" + "".join(f"<td>{md_inline(c)}</td>" for c in r) + "</tr>" for r in rows)
            out.append(f'<div class="tblwrap"><table><thead><tr>{th}</tr></thead><tbody>{tb}</tbody></table></div>')
            continue
        # Blockquote
        if stripped.startswith("> "):
            q_lines = []
            while i < n and lines[i].strip().startswith("> "):
                q_lines.append(lines[i].strip()[2:])
                i += 1
            out.append("<blockquote>" + "<br>".join(md_inline(x) for x in q_lines) + "</blockquote>")
            continue
        # Unordered list
        if re.match(r"^[-*•]\s+", stripped):
            items = []
            while i < n and re.match(r"^\s*[-*•]\s+", lines[i]):
                item = re.sub(r"^\s*[-*•]\s+", "", lines[i])
                i += 1
                while i < n and lines[i].startswith("  ") and not re.match(r"^\s*[-*•\d]+[.)]?\s+", lines[i]) and lines[i].strip():
                    item += " " + lines[i].strip()
                    i += 1
                items.append(f"<li>{md_inline(item)}</li>")
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        # Ordered list
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\s*\d+\.\s+", lines[i]):
                item = re.sub(r"^\s*\d+\.\s+", "", lines[i])
                i += 1
                while i < n and lines[i].startswith("  ") and not re.match(r"^\s*(\d+\.|[-*•])\s+", lines[i]) and lines[i].strip():
                    item += " " + lines[i].strip()
                    i += 1
                items.append(f"<li>{md_inline(item)}</li>")
            out.append("<ol>" + "".join(items) + "</ol>")
            continue
        # Paragraph
        p_lines = []
        while i < n and lines[i].strip() and not re.match(r"^(#{1,4}\s+|```|---$|\||> |[-*•]\s+|\d+\.\s+)", lines[i].strip()):
            p_lines.append(lines[i].strip())
            i += 1
        out.append("<p>" + " ".join(md_inline(x) for x in p_lines) + "</p>")
    return "\n".join(out)


def parse_debate_md(text: str) -> dict:
    """Split trio_debate.py output Markdown into metadata, Round 3, Round 1 (3 models), Round 2 (3 models)."""
    m_date = re.search(r"^- 日時：(.+)$", text, re.M)
    m_part = re.search(r"^- 参加者：(.+)$", text, re.M)

    def section(header_pat: str, next_pat: str | None) -> str:
        m = re.search(header_pat, text, re.M)
        if not m:
            return ""
        s = m.end()
        if next_pat:
            m2 = re.search(next_pat, text[s:], re.M)
            if m2:
                return text[s:s + m2.start()].strip()
        return text[s:].strip()

    r3 = section(r"^# Round 3：.*$", r"^---\s*\n+# Round 1：")
    r1_raw = section(r"^# Round 1：.*$", r"^---\s*\n+# Round 2：")
    r2_raw = section(r"^# Round 2：.*$", None)

    def split_models(blob: str) -> list[dict]:
        # Matches: ## Gemini (agy) (67.0s) or ## Gemini (agy / gemini-4-neon-high) (67.0s)
        pat = re.compile(r"^## ((?:Gemini|Claude|GPT) \([^)]+\)) \(([0-9.]+)s\)\s*$", re.M)
        ms = list(pat.finditer(blob))
        items = []
        for idx, m in enumerate(ms):
            end = ms[idx + 1].start() if idx + 1 < len(ms) else len(blob)
            name = m.group(1)
            sec = float(m.group(2))
            cls = "gem" if name.startswith("Gemini") else ("cla" if name.startswith("Claude") else "gpt")
            items.append({"name": name, "sec": sec, "cls": cls, "body": blob[m.end():end].strip()})
        return items

    r1 = split_models(r1_raw)
    r2 = split_models(r2_raw)
    r1_max = max((x["sec"] for x in r1), default=0.0)
    r2_max = max((x["sec"] for x in r2), default=0.0)
    total_cpu = sum(x["sec"] for x in r1) + sum(x["sec"] for x in r2)
    return {
        "date": m_date.group(1).strip() if m_date else "2026-12-21",
        "participants": m_part.group(1).strip() if m_part else "Gemini / Claude / GPT",
        "r3": r3,
        "r1": r1,
        "r2": r2,
        "r1_wall": r1_max,
        "r2_wall": r2_max,
        "total_model_sec": total_cpu,
    }


SHARED_CSS = """
:root{
  color-scheme: light;
  --bg:#f4f3ef; --paper:#ffffff; --ink:#1d1d1b; --sub:#5a5852; --line:#dcd9d0;
  --code-bg:#191c22; --code-ink:#e8eaed; --code-dim:#8d94a0;
  --accent:#2563eb; --accent-soft:#e6effd; --green:#0f766e; --warm:#d97706;
  --gem:#2563eb; --cla:#d97706; --gpt:#0f766e;
}
@media (prefers-color-scheme: dark){
  :root{
    color-scheme: dark;
    --bg:#121316; --paper:#1b1d22; --ink:#ecebe7; --sub:#a3a6ad; --line:#2e313a;
    --accent:#60a5fa; --accent-soft:#1c2940; --green:#2dd4bf; --warm:#fbbf24;
    --gem:#60a5fa; --cla:#fbbf24; --gpt:#2dd4bf;
  }
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:"Hiragino Sans","Noto Sans JP","Yu Gothic",system-ui,sans-serif;line-height:1.85;font-size:16px}
a{color:var(--accent)}
code,pre{font-family:"SFMono-Regular",Menlo,Consolas,"Noto Sans Mono CJK JP",monospace}
:not(pre)>code{background:var(--accent-soft);padding:1px 6px;border-radius:4px;font-size:.88em}
.wrap{max-width:920px;margin:0 auto;padding:0 20px}
header.hero{background:var(--code-bg);color:#f3f4f6;padding:44px 0 38px;border-bottom:4px solid var(--accent)}
.eyebrow{font-size:12.5px;letter-spacing:.12em;color:#93c5fd;margin:0 0 10px;text-transform:uppercase}
.hero h1{font-size:clamp(24px,4.6vw,36px);line-height:1.38;margin:0 0 14px}
.hero .lead{font-size:16px;max-width:46em;margin:0 0 16px;color:#d1d5db}
.hero :not(pre)>code{background:#2b313d;color:#f3f4f6}
.hero-links{display:flex;flex-wrap:wrap;gap:10px;margin-top:16px}
.btn{display:inline-block;padding:8px 16px;border-radius:999px;font-size:14px;font-weight:700;text-decoration:none;border:1px solid #475569;color:#f3f4f6}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}
.btn:hover{opacity:.9}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:10px;margin-top:22px}
.stat{background:#111318;border:1px solid #2b303b;border-radius:10px;padding:12px 14px}
.stat b{display:block;font-size:19px;color:#fff}
.stat span{font-size:12.5px;color:#9ca3af}
main{padding:12px 0 64px}
section{margin:44px 0}
h2{font-size:22px;line-height:1.45;margin:0 0 14px;padding-top:10px;border-top:3px solid var(--ink)}
h2 .no{color:var(--accent);margin-right:.4em}
h3{font-size:18px;margin:22px 0 8px}
h4{font-size:16px;margin:16px 0 6px}
p{margin:0 0 .95em}
ul,ol{margin:0 0 1em;padding-left:1.35em}
li{margin:.35em 0}
blockquote{margin:12px 0;padding:10px 16px;border-left:4px solid var(--accent);background:var(--bg);border-radius:0 8px 8px 0}
hr{border:0;border-top:1px solid var(--line);margin:24px 0}
.crumb{font-size:13.5px;color:#cbd5e1;margin:0 0 12px}
.crumb a{color:#93c5fd;text-decoration:none}
.card{background:var(--paper);border:1px solid var(--line);border-radius:10px;padding:18px 20px;margin:16px 0}
.callout{background:var(--paper);border-left:5px solid var(--accent);padding:14px 18px;border-radius:0 10px 10px 0;margin:16px 0}
.tblwrap{overflow-x:auto;border:1px solid var(--line);border-radius:10px;margin:14px 0}
table{width:100%;border-collapse:collapse;font-size:14px;background:var(--paper)}
th,td{border-bottom:1px solid var(--line);padding:9px 11px;text-align:left;vertical-align:top}
th{font-size:12.5px;color:var(--sub);font-weight:700;background:var(--bg)}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.codebox{position:relative;margin:14px 0}
.codehead{display:flex;justify-content:space-between;align-items:center;background:#111318;color:#cbd5e1;padding:7px 14px;border-radius:10px 10px 0 0;font-size:12.5px;border:1px solid #2b303b;border-bottom:0}
.copybtn{background:#2563eb;color:#fff;border:0;border-radius:6px;padding:3px 10px;font-size:12px;cursor:pointer;font-weight:600}
pre.code{background:var(--code-bg);color:var(--code-ink);margin:0;padding:15px 16px;border-radius:0 0 10px 10px;border:1px solid #2b303b;font-size:12.8px;line-height:1.62;overflow:auto;max-height:560px}
pre.code.solo{border-radius:10px;margin:12px 0}
.arch{background:var(--paper);border:1px solid var(--line);border-radius:12px;padding:18px;margin:18px 0;overflow-x:auto}
.arch svg{width:100%;min-width:620px;height:auto;display:block}
.bars{margin:14px 0}
.barrow{display:grid;grid-template-columns:150px 1fr 72px;gap:10px;align-items:center;margin:8px 0;font-size:14px}
.bartrack{background:var(--bg);border:1px solid var(--line);border-radius:6px;height:22px;overflow:hidden}
.barfill{height:100%;border-radius:5px}
.barfill.gem{background:var(--gem)}.barfill.cla{background:var(--cla)}.barfill.gpt{background:var(--gpt)}
dl.faq{margin:0}dl.faq dt{font-weight:700;margin-top:16px}dl.faq dd{margin:4px 0 0;color:var(--sub)}
details.fullcode summary,details.brief summary{cursor:pointer;font-weight:700;padding:12px 16px;background:var(--paper);border:1px solid var(--line);border-radius:10px}
details.fullcode[open] summary,details.brief[open] summary{border-radius:10px 10px 0 0;border-bottom:0}
details.brief .brief-body{background:var(--paper);border:1px solid var(--line);border-radius:0 0 10px 10px;padding:16px 20px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:14px;margin:16px 0}
.lib-card{display:flex;flex-direction:column;background:var(--paper);border:1px solid var(--line);border-radius:12px;padding:18px;text-decoration:none;color:inherit;transition:.15s}
.lib-card:hover{border-color:var(--accent);transform:translateY(-2px);box-shadow:0 6px 18px rgba(0,0,0,.07)}
.lib-cat{display:inline-block;font-size:12px;font-weight:700;color:var(--accent);background:var(--accent-soft);padding:2px 9px;border-radius:999px;margin-bottom:8px;align-self:flex-start}
.lib-card h3{margin:0 0 8px;font-size:17px;line-height:1.45;color:var(--ink)}
.lib-card p{margin:0 0 12px;font-size:13.8px;color:var(--sub);flex:1}
.lib-meta{display:flex;flex-wrap:wrap;gap:6px;font-size:12px;color:var(--sub);border-top:1px solid var(--line);padding-top:10px}
.pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:600;border:1px solid var(--line);background:var(--bg)}
.pill.gem{border-color:var(--gem);color:var(--gem)}.pill.cla{border-color:var(--cla);color:var(--cla)}.pill.gpt{border-color:var(--gpt);color:var(--gpt)}
.filters{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0}
.fbtn{font:inherit;font-size:13.5px;padding:6px 14px;border-radius:999px;border:1px solid var(--line);background:var(--paper);color:var(--ink);cursor:pointer;font-weight:600}
.fbtn.on{background:var(--accent);border-color:var(--accent);color:#fff}
.tabs{display:flex;flex-wrap:wrap;gap:8px;margin:20px 0 16px;position:sticky;top:0;background:var(--bg);padding:10px 0;z-index:10;border-bottom:1px solid var(--line)}
.tab{font:inherit;font-size:14px;padding:7px 14px;border-radius:999px;border:1px solid var(--line);background:var(--paper);color:var(--ink);cursor:pointer;font-weight:700}
.tab.on{background:var(--accent);border-color:var(--accent);color:#fff}
.panel.hide{display:none}
.speaker{background:var(--paper);border:1px solid var(--line);border-left:5px solid var(--accent);border-radius:10px;padding:18px 20px;margin:16px 0}
.speaker.gem{border-left-color:var(--gem)}.speaker.cla{border-left-color:var(--cla)}.speaker.gpt{border-left-color:var(--gpt)}
.speaker-head{display:flex;justify-content:space-between;align-items:baseline;gap:10px;margin-bottom:10px;padding-bottom:8px;border-bottom:1px solid var(--line)}
.speaker-name{font-weight:800;font-size:16.5px}
.speaker.gem .speaker-name{color:var(--gem)}.speaker.cla .speaker-name{color:var(--cla)}.speaker.gpt .speaker-name{color:var(--gpt)}
.speaker-time{font-size:12.5px;color:var(--sub);font-variant-numeric:tabular-nums}
.share-row{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:24px 0}
.share-btn{display:inline-block;padding:7px 15px;border-radius:999px;font-size:13.5px;font-weight:700;text-decoration:none;background:var(--ink);color:var(--bg)}
@media(max-width:600px){.barrow{grid-template-columns:1fr 64px}.barrow .lbl{grid-column:1/-1}}
"""


def render_case_card(item: dict, parsed: dict | None, prefix: str) -> str:
    href = f"{prefix}{item['slug']}/"
    meta = ""
    if parsed and parsed["r1"]:
        pills = "".join(f'<span class="pill {m["cls"]}">{m["name"].split()[0]} {m["sec"]:.0f}s</span>' for m in parsed["r1"])
        meta = f'<div class="lib-meta">{pills}</div>'
    else:
        meta = '<div class="lib-meta"><span class="pill">準備中</span></div>'
    return (
        f'<a class="lib-card" data-cat="{E(item["category"])}" href="{href}">'
        f'<span class="lib-cat">{E(item["category_label"])}</span>'
        f'<h3>{E(item["title"])}</h3>'
        f'<p>{E(item["subtitle"])}</p>'
        f'{meta}</a>'
    )


def build_case_page(item: dict, parsed: dict, brief_md: str, all_items: list[dict]) -> str:
    slug = item["slug"]
    url = f"{BASE}/library/{slug}/"
    page_title = f"{item['title']}｜Trio Debate 図書館"
    desc = f"{item['subtitle']} Gemini・Claude・GPT による3者ブラインド独立レビュー・相互反論・最終合意の全記録。"
    ld_art = {
        "@context": "https://schema.org",
        "@type": "TechArticle",
        "headline": item["title"],
        "description": desc,
        "url": url,
        "inLanguage": "ja",
        "datePublished": "2026-12-21",
        "author": {"@type": "Person", "name": "Hikaru Miyashita", "alternateName": "宮下 晃", "url": "https://researchnote.org/about/"},
    }
    ld_bc = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Trio Debate ハーネス", "item": f"{BASE}/"},
            {"@type": "ListItem", "position": 2, "name": "公開ディベート図書館", "item": f"{BASE}/library/"},
            {"@type": "ListItem", "position": 3, "name": item["title"], "item": url},
        ],
    }

    def speaker_cards(items_list):
        blocks = []
        for sp in items_list:
            blocks.append(
                f'<article class="speaker {sp["cls"]}">'
                f'<div class="speaker-head"><span class="speaker-name">{E(sp["name"])}</span>'
                f'<span class="speaker-time">応答 {sp["sec"]:.1f} 秒</span></div>'
                f'{md_to_html(sp["body"])}</article>'
            )
        return "\n".join(blocks)

    r3_html = md_to_html(parsed["r3"])
    r2_html = speaker_cards(parsed["r2"])
    r1_html = speaker_cards(parsed["r1"])
    brief_html = md_to_html(brief_md)

    r1_pills = "".join(f'<span class="pill {m["cls"]}">R1 {m["name"].split()[0]} {m["sec"]:.1f}s</span>' for m in parsed["r1"])
    r2_pills = "".join(f'<span class="pill {m["cls"]}">R2 {m["name"].split()[0]} {m["sec"]:.1f}s</span>' for m in parsed["r2"])
    x_text = urllib.parse.quote(f"Gemini×Claude×GPT の3者自動ディベート実録：{item['title']}\n#TrioDebate #LLM")
    x_url = urllib.parse.quote(url)

    others = "".join(
        f'<li><a href="/library/{o["slug"]}/">{E(o["title"])}</a>（{E(o["category_label"])}）</li>'
        for o in all_items if o["slug"] != slug
    )

    return f'''<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(page_title)}</title>
<meta name="description" content="{E(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="Research Note">
<meta property="og:title" content="{E(page_title)}">
<meta property="og:description" content="{E(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{BASE}/og.png">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{json.dumps(ld_art, ensure_ascii=False)}</script>
<script type="application/ld+json">{json.dumps(ld_bc, ensure_ascii=False)}</script>
<style>{SHARED_CSS}</style>
</head>
<body>
<header class="hero">
  <div class="wrap">
    <p class="crumb"><a href="/">Trio Debate ハーネス</a> › <a href="/library/">公開ディベート図書館</a> › {E(item["category_label"])}</p>
    <h1>{E(item["title"])}</h1>
    <p class="lead">{E(item["subtitle"])}</p>
    <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:12px">{r1_pills} {r2_pills}</div>
  </div>
</header>

<main class="wrap">
  <details class="brief" style="margin:20px 0">
    <summary>3 社に同一条件で渡した論点ブリーフ（入力テキスト）を見る</summary>
    <div class="brief-body">{brief_html}</div>
  </details>

  <nav class="tabs" role="tablist" aria-label="ラウンド切替">
    <button class="tab on" type="button" data-tab="r3">🏆 Round 3：最終合意＆結論</button>
    <button class="tab" type="button" data-tab="r2">⚔️ Round 2：相互反論（3社）</button>
    <button class="tab" type="button" data-tab="r1">🔍 Round 1：ブラインド独立意見</button>
    <button class="tab" type="button" data-tab="all">📜 全文を通しで読む</button>
  </nav>

  <section class="panel" id="panel-r3" data-round="r3" style="margin-top:12px">
    <h2><span class="no">Round 3</span>最終合意＆対立点の整理</h2>
    <div class="card">{r3_html}</div>
  </section>

  <section class="panel hide" id="panel-r2" data-round="r2" style="margin-top:12px">
    <h2><span class="no">Round 2</span>相互反論・クロスレビュー（他2者の意見を読んで反論・撤回）</h2>
    {r2_html}
  </section>

  <section class="panel hide" id="panel-r1" data-round="r1" style="margin-top:12px">
    <h2><span class="no">Round 1</span>ブラインド独立レビュー（互いの意見を見ずに回答）</h2>
    {r1_html}
  </section>

  <div class="share-row">
    <a class="share-btn" href="https://x.com/intent/tweet?text={x_text}&url={x_url}" target="_blank" rel="noopener">X でこのディベートをシェア ↗</a>
    <a class="btn" style="color:var(--ink);border-color:var(--line)" href="/library/">← 図書館一覧へ戻る</a>
    <a class="btn" style="color:var(--accent);border-color:var(--accent)" href="/">このハーネスの仕組み＆コードを見る →</a>
  </div>

  <section class="card">
    <h3 style="margin-top:0">他の公開ディベートを読む</h3>
    <ul style="margin:0">{others}</ul>
  </section>
</main>

<script>
const tabs = document.querySelectorAll('.tab');
const panels = document.querySelectorAll('.panel');
tabs.forEach(t => t.addEventListener('click', () => {{
  tabs.forEach(x => x.classList.remove('on'));
  t.classList.add('on');
  const k = t.dataset.tab;
  panels.forEach(p => {{
    p.classList.toggle('hide', k !== 'all' && p.dataset.round !== k);
  }});
  window.scrollTo({{top: Math.min(window.scrollY, 260), behavior: 'smooth'}});
}}));
</script>
<script async src="https://unei-dash.web.app/pv.js" data-site="researchnote"></script>
</body>
</html>
'''


def build_library_index(catalog: list[dict], parsed_map: dict[str, dict]) -> str:
    url = f"{BASE}/library/"
    page_title = "Trio Debate 公開ディベート図書館｜Gemini・Claude・GPT の 3 者討論アーカイブ"
    desc = "Gemini (agy)・Claude (claude)・GPT (codex) の 3 大 AI に同一資料を渡し、ブラインド独立意見→相互反論→最終合意までを自動実行した実録ディベート図書館。AIハーネス、GPU/CUDA、ML評価の実務論争を収録。"
    cats = []
    seen = set()
    for it in catalog:
        if it["category"] not in seen:
            seen.add(it["category"])
            cats.append((it["category"], it["category_label"]))
    filter_btns = '<button class="fbtn on" type="button" data-cat="">すべて</button>' + "".join(
        f'<button class="fbtn" type="button" data-cat="{E(c)}">{E(lbl)}</button>' for c, lbl in cats
    )
    cards = "".join(render_case_card(it, parsed_map.get(it["slug"]), "/library/") for it in catalog)
    ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": page_title,
        "description": desc,
        "url": url,
        "mainEntity": {
            "@type": "ItemList",
            "itemListElement": [
                {"@type": "ListItem", "position": i + 1, "name": it["title"], "url": f"{BASE}/library/{it['slug']}/"}
                for i, it in enumerate(catalog)
            ],
        },
    }
    return f'''<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(page_title)}</title>
<meta name="description" content="{E(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Research Note">
<meta property="og:title" content="{E(page_title)}">
<meta property="og:description" content="{E(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{BASE}/og.png">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
<style>{SHARED_CSS}</style>
</head>
<body>
<header class="hero">
  <div class="wrap">
    <p class="crumb"><a href="/">Trio Debate ハーネス</a> › 公開ディベート図書館</p>
    <h1>Trio Debate 公開ディベート図書館</h1>
    <p class="lead"><b>Gemini・Claude・GPT</b> の 3 大フロンティアモデルに同じ論点ブリーフを渡し、<b>Round 1（ブラインド独立意見）→ Round 2（相互反論）→ Round 3（最終合意）</b> を自動実行した生の討論アーカイブです。1 社だけでは出ない盲点の発見と、相互批判による撤回・収束の過程をそのまま読めます。</p>
    <div class="hero-links">
      <a class="btn primary" href="/">ハーネスの仕組み・全コードを見る</a>
      <a class="btn" href="{REPO_URL}" target="_blank" rel="noopener">GitHub でコードを動かす ↗</a>
    </div>
  </div>
</header>

<main class="wrap">
  <section style="margin-top:24px">
    <div class="filters">{filter_btns}</div>
    <div class="grid" id="libGrid">{cards}</div>
  </section>

  <section class="card">
    <h3 style="margin-top:0">この図書館のディベートはどうやって作っているか</h3>
    <p style="margin-bottom:0">すべての記事は <a href="/">trio_debate.py</a>（Python 標準ライブラリのみの 320 行ハーネス）で <code>agy</code>・<code>claude</code>・<code>codex</code> を実際に並列実行し、生成された生の Markdown ログをそのままページ化しています（人手による結論の捏造や改変はしていません）。</p>
  </section>
</main>

<script>
document.querySelectorAll('.fbtn').forEach(btn => btn.addEventListener('click', () => {{
  document.querySelectorAll('.fbtn').forEach(b => b.classList.remove('on'));
  btn.classList.add('on');
  const c = btn.dataset.cat;
  document.querySelectorAll('#libGrid .lib-card').forEach(card => {{
    card.style.display = (!c || card.dataset.cat === c) ? '' : 'none';
  }});
}}));
</script>
<script async src="https://unei-dash.web.app/pv.js" data-site="researchnote"></script>
</body>
</html>
'''


def build():
    PUB.mkdir(parents=True, exist_ok=True)
    code_full = SRC_PY.read_text(encoding="utf-8")
    n_lines = len(code_full.splitlines())

    code_runners = extract_func(code_full, ["run_agy", "run_claude", "run_codex"])
    code_parallel = extract_func(code_full, ["load_context", "run_parallel_round"])
    code_prompts = extract_func(code_full, ["round2_prompt", "round3_prompt"])

    og_cand = pathlib.Path.home() / "personal/researchnote/hub/og.png"
    if og_cand.exists():
        shutil.copy2(og_cand, PUB / "og.png")

    catalog = json.loads(CAT_JSON.read_text(encoding="utf-8")) if CAT_JSON.exists() else []
    parsed_map: dict[str, dict] = {}
    ready_items: list[dict] = []
    for it in catalog:
        cf = ROOT / it["case"]
        bf = ROOT / it["brief"]
        if cf.exists():
            p = parse_debate_md(cf.read_text(encoding="utf-8"))
            parsed_map[it["slug"]] = p
            ready_items.append(it)
            brief_md = bf.read_text(encoding="utf-8") if bf.exists() else ""
            dst = PUB / "library" / it["slug"] / "index.html"
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(build_case_page(it, p, brief_md, catalog), encoding="utf-8")

    # Library index
    lib_dst = PUB / "library" / "index.html"
    lib_dst.parent.mkdir(parents=True, exist_ok=True)
    lib_dst.write_text(build_library_index(ready_items or catalog, parsed_map), encoding="utf-8")

    lib_cards_html = "".join(render_case_card(it, parsed_map.get(it["slug"]), "/library/") for it in (ready_items or catalog))

    faqs = [
        ("従量課金の API キーは必要ですか？", "不要です。agy・claude・codex の各公式 CLI の正規ヘッドレス実行モードを呼び出す外側ラッパー設計なので、それぞれの既存の定額サブスク枠の範囲で規約準拠のまま動作します。"),
        ("実行中にプロジェクトのファイルや稼働中の GPU 学習を壊しませんか？", "壊しません。入力ファイルは外側 Python が読み込んでテキストとして渡し、Claude は --tools \"\"、Codex は -s read-only --ephemeral、agy は --disable-slash-commands＋ツール不使用指示で起動するため、対象リポジトリへ書き込みを行いません。"),
        ("なぜ Round 1 を並列・ブラインドにして、Round 2 で相互反論させるのですか？", "1 社ずつ順番に意見を見せると、後から発言するモデルが前のモデルに同調するバイアスが強く働きます。最初に独立レビューを並列取得し、Round 2 で互いの主張へ反論・撤回を強制することで、単体モデルでは見落とす穴や前提ミスが浮き彫りになります。"),
        ("外部 Python パッケージのインストールは必要ですか？", "不要です。concurrent.futures・subprocess・argparse・tempfile など Python 3 標準ライブラリのみで完結しており、pip install なしで動きます。"),
    ]
    ld_article = {
        "@context": "https://schema.org",
        "@type": "TechArticle",
        "headline": TITLE,
        "description": DESC,
        "url": f"{BASE}/",
        "inLanguage": "ja",
        "datePublished": "2026-12-21",
        "dateModified": "2026-12-21",
        "author": {"@type": "Person", "name": "Hikaru Miyashita", "alternateName": "宮下 晃", "url": "https://researchnote.org/about/"},
        "codeRepository": REPO_URL,
        "programmingLanguage": "Python",
    }
    ld_faq = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs],
    }
    faq_html = "".join(f"<dt>{E(q)}</dt><dd>{E(a)}</dd>" for q, a in faqs)

    page = f'''<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(TITLE)}</title>
<meta name="description" content="{E(DESC)}">
<link rel="canonical" href="{BASE}/">
<meta property="og:type" content="article">
<meta property="og:site_name" content="Research Note">
<meta property="og:title" content="{E(TITLE)}">
<meta property="og:description" content="{E(DESC)}">
<meta property="og:url" content="{BASE}/">
<meta property="og:image" content="{BASE}/og.png">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{json.dumps(ld_article, ensure_ascii=False)}</script>
<script type="application/ld+json">{json.dumps(ld_faq, ensure_ascii=False)}</script>
<style>{SHARED_CSS}</style>
</head>
<body>
<header class="hero">
  <div class="wrap">
    <p class="eyebrow">Outer Orchestration Harness · Zero Dependencies · Python {n_lines} Lines</p>
    <h1>Trio Debate ハーネス<br>Gemini・Claude・GPT を 3 者自動ディベートさせる</h1>
    <p class="lead"><b>Antigravity CLI (<code>agy</code>)</b>・<b>Claude Code (<code>claude</code>)</b>・<b>Codex CLI (<code>codex</code>)</b> の 3 大公式 CLI を Python 標準ライブラリだけで並列オーケストレーションし、<b>定額サブスク枠のまま・読み取り専用</b>で「ブラインド独立レビュー → 相互反論 → 合意統合」を回す軽量ハーネスと公開ディベート図書館です。</p>
    <div class="hero-links">
      <a class="btn primary" href="/library/">📚 公開ディベート図書館を読む（{len(ready_items)}本）→</a>
      <a class="btn" href="{REPO_URL}" target="_blank" rel="noopener">GitHub リポジトリ ↗</a>
      <a class="btn" href="#full-code">全ソースコード（{n_lines}行）</a>
      <a class="btn" href="https://researchnote.org/harness/">姉妹ノート：生のレスポンスとハーネス</a>
    </div>
    <div class="stats">
      <div class="stat"><b>{n_lines} 行</b><span>Python 標準ライブラリのみ</span></div>
      <div class="stat"><b>API 課金 ¥0</b><span>3社の公式CLI・定額枠を活用</span></div>
      <div class="stat"><b>Read-Only</b><span>稼働中GPUやリポジトリに無干渉</span></div>
      <div class="stat"><b>{len(ready_items)} 本公開中</b><span>3者討論の実録アーカイブ</span></div>
    </div>
  </div>
</header>

<main class="wrap">

<section id="library-preview">
  <h2><span class="no">00</span>公開ディベート図書館（3 社の実録討論を読む）</h2>
  <p>実際にこの <code>trio_debate.py</code> で <b>Gemini・Claude・GPT</b> を戦わせた生ログを収録しています。各ページで <b>Round 3（最終合意）・Round 2（相互反論）・Round 1（ブラインド独立意見）</b> をタブで切り替えられます。</p>
  <div class="grid">{lib_cards_html}</div>
  <p><a href="/library/" style="font-weight:700">すべてのディベートを図書館一覧で見る →</a></p>
</section>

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
      <rect x="10" y="95" width="125" height="80" rx="10" fill="var(--bg)" stroke="var(--accent)" stroke-width="2"/>
      <text x="72" y="126" text-anchor="middle" font-size="13" font-weight="700" fill="var(--ink)">入力ファイル群</text>
      <text x="72" y="146" text-anchor="middle" font-size="11" fill="var(--sub)">load_context()</text>
      <text x="72" y="162" text-anchor="middle" font-size="10.5" fill="var(--sub)">同一条件で束ねる</text>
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
      <rect x="600" y="62" width="150" height="146" rx="10" fill="var(--accent-soft)" stroke="var(--accent)" stroke-width="2"/>
      <text x="675" y="94" text-anchor="middle" font-size="12.5" font-weight="700" fill="var(--ink)">Round 3：議長統合</text>
      <text x="675" y="116" text-anchor="middle" font-size="11" fill="var(--sub)">合意テーブル</text>
      <text x="675" y="134" text-anchor="middle" font-size="11" fill="var(--sub)">対立点と判断基準</text>
      <text x="675" y="152" text-anchor="middle" font-size="11" fill="var(--sub)">推奨タイムライン</text>
      <text x="675" y="184" text-anchor="middle" font-size="11" font-weight="700" fill="var(--accent)">debate.md / .live.md</text>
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
  <p>各 CLI の非対話起動・読み取り専用ガード・出力取得の差異を 3 つのラッパー関数（<code>run_agy</code>・<code>run_claude</code>・<code>run_codex</code>）に吸収し、共通の <code>(text, elapsed_sec)</code> インタフェースへ揃えています。</p>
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
    <pre class="code" id="runners">{E(code_runners)}</pre>
  </div>
</section>

<section id="orchestration">
  <h2><span class="no">03</span>並列実行・リアルタイム観戦・同調バイアス除去</h2>
  <p>外側 Python の <code>load_context()</code> が対象ファイルを 1 回だけ束ね、<code>ThreadPoolExecutor(max_workers=3)</code> で 3 社へ同時投入します。<code>as_completed()</code> で終わったモデルから即座に <code>.live.md</code> へ追記するため、<code>tail -f</code> でリアルタイムに議論の進行を観戦できます。</p>
  <div class="codebox">
    <div class="codehead"><span>trio_debate.py — コンテキスト梱包と並列実行＋逐次書き出し</span><button class="copybtn" data-copy="parallel">コピー</button></div>
    <pre class="code" id="parallel">{E(code_parallel)}</pre>
  </div>
  <div class="codebox">
    <div class="codehead"><span>trio_debate.py — 相互反論（Round 2）と議長統合（Round 3）</span><button class="copybtn" data-copy="prompts">コピー</button></div>
    <pre class="code" id="prompts">{E(code_prompts)}</pre>
  </div>
</section>

<section id="bench">
  <h2><span class="no">04</span>実測データ：3.5 万字の ML 研究論文査読で回した結果</h2>
  <p>機械学習論文ドラフト・結果テーブル・実験 README の 5 ファイル（計 <b>35,580 文字</b>）を入力し、RTX 5070 で本実験の学習を回したまま裏側で 3 ラウンド完走させた実測タイムです。</p>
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
    <p style="margin:10px 0 0;font-size:14px;color:var(--sub)">7 回の呼び出し合計は <b>772.6 秒（約 12.9 分）</b>ですが、3 並列化により実経過時間は <b>386 秒（6 分 26 秒）</b>に短縮されました。</p>
  </div>
</section>

<section id="usage">
  <h2><span class="no">05</span>使い方（コピペで即実行）</h2>
  <div class="codebox">
    <div class="codehead"><span>基本コマンド（general / code / paper モード切替対応）</span><button class="copybtn" data-copy="cmd">コピー</button></div>
    <pre class="code" id="cmd">git clone {REPO_URL}.git
cd trio-debate

python3 trio_debate.py \\
  --mode paper \\
  --topic "実験設計の交絡と次の一手を厳密に議論する" \\
  --files paper.tex tab_effects.tex README.md \\
  --out out/debate_paper.md

# 別ターミナルでリアルタイム観戦
tail -f out/debate_paper.live.md</pre>
  </div>
</section>

<section id="full-code">
  <h2><span class="no">06</span>全ソースコード（<code>trio_debate.py</code>）</h2>
  <details class="fullcode">
    <summary>trio_debate.py 全文を表示（{n_lines} 行・MIT License）</summary>
    <div class="codebox" style="margin:0">
      <div class="codehead" style="border-radius:0"><span>trio_debate.py</span><button class="copybtn" data-copy="fullsrc">全文コピー</button></div>
      <pre class="code" id="fullsrc" style="max-height:680px">{E(code_full)}</pre>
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
    print(f"Built main + library index + {len(ready_items)} case pages in {PUB}")


if __name__ == "__main__":
    build()
