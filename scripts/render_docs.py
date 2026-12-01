"""Render the markdown docs as POHF-branded PDFs (for the digital office governance folder)."""
import sys
from pathlib import Path
import markdown
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from observatory.outputs import FONTS, LOGO_WHITE, env, render_pdf

css = env.get_template("_brand.css").render(fonts=FONTS)
def render(md_path, out):
    body = markdown.markdown(Path(md_path).read_text(encoding="utf-8"), extensions=["tables", "fenced_code"])
    h = f"""<!DOCTYPE html><html lang="en-ZA"><head><meta charset="utf-8"><style>{css}
    html{{font-size:10.5pt;background:#fff}} body{{background:#fff}} h1{{font-size:20pt;margin:14px 0 8px}} h2{{font-size:14pt;margin:18px 0 6px;padding-top:6px;border-top:4px solid #008AAD}}
    h3{{font-size:12pt;margin:12px 0 4px}} table{{font-size:9pt;margin:8px 0}} th{{position:static}} pre,code{{font-size:8.5pt;background:#F5F8FA}} pre{{padding:8px;white-space:pre-wrap}}
    .band{{background:#00334A;padding:14px 20px;margin-bottom:8px}} .band img{{height:40px}}</style></head><body>
    <div class="band"><img src="data:image/svg+xml;base64,{LOGO_WHITE}" alt="Public Oral Health Forum"></div>{body}</body></html>"""
    render_pdf(h, out, footer="POHF Oral Health Jobs Observatory")
if __name__ == "__main__":
    render(sys.argv[1], sys.argv[2])
