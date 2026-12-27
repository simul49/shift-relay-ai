"""Rebuild the printable, offline emergency card from the same copy as the UI."""

import json
from html import escape
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
OUTPUT = WEB / "public" / "emergency.html"


def render() -> str:
    data = json.loads((WEB / "src" / "safety-copy.json").read_text(encoding="utf-8"))
    sections = []
    for language, terms in data.items():
        steps = "".join(f"<li>{escape(step)}</li>" for step in terms["steps"])
        sections.append(f"""<section id="{language}" lang="{language}">
  <h2>{escape(terms["urgent"])}</h2>
  <ol>{steps}</ol>
  <p>{escape(terms["tell"])}</p>
  <strong>{escape(terms["limits"])}</strong>
</section>""")
    return (
        """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ShiftRelay AI · Emergency help</title>
<style>
*{box-sizing:border-box}
body{max-width:760px;margin:0 auto;padding:20px;background:#f5f7f8;color:#182828;font:16px/1.6 system-ui,sans-serif}
header{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}
h1{font-size:1.2rem;letter-spacing:-.03em;margin:0}
nav{display:flex;gap:16px}
a{color:#006049;font-weight:600}
section{background:white;border:1px solid #e8d6d3;padding:20px;border-radius:14px;margin:18px 0;scroll-margin:10px}
h2{color:#8c291e;font-size:1.2rem;margin:0}
ol{padding-left:1.3em}
li+li{margin-top:8px}
li:nth-child(2){font-weight:650}
li::marker,strong{color:#922e23;font-weight:700}
footer{color:#465e59;font-size:.9rem}
@media(max-width:480px){body{padding:12px}section{padding:16px}}
@media print{body{padding:0;font-size:10pt;background:white}section{break-inside:avoid;margin:8pt 0;padding:9pt}h2{font-size:12pt}nav{display:none}li+li{margin-top:2pt}p,ol{margin-block:6pt}}
</style>
</head>
<body>
<header><h1>ShiftRelay AI · Emergency help</h1>
<nav><a href="#en">English</a><a href="#bn" lang="bn">বাংলা</a><a href="#zh" lang="zh">中文</a></nav></header>
<main>
"""
        + "\n".join(sections)
        + """
</main>
<footer>Offline reference only. This card has no connection to live readings or incident records.</footer>
</body>
</html>
"""
    )


if __name__ == "__main__":
    OUTPUT.write_text(render(), encoding="utf-8")
