#!/usr/bin/env python3
import argparse
import html
import json
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HTML_PAGE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>Plannotator - Revue interactive</title>
<style>
  body { font-family: system-ui, sans-serif; margin: 0; background: #0f172a; color: #e2e8f0; display: flex; height: 100vh; }
  main { flex: 1; overflow-y: auto; padding: 20px 28px; }
  aside { width: 360px; background: #1e293b; border-left: 1px solid #334155; padding: 20px; display: flex; flex-direction: column; gap: 12px; }
  h1 { font-size: 18px; margin: 0 0 12px; color: #38bdf8; }
  .line { display: flex; gap: 12px; padding: 4px 8px; border-radius: 4px; cursor: pointer; font-family: ui-monospace, monospace; font-size: 13px; white-space: pre-wrap; }
  .line:hover { background: #1e293b; }
  .line.annotated { background: #1d4ed833; border-left: 3px solid #38bdf8; }
  .num { color: #64748b; user-select: none; min-width: 32px; text-align: right; }
  textarea, select, button { font: inherit; border-radius: 6px; border: 1px solid #475569; padding: 8px 10px; background: #0f172a; color: #f8fafc; }
  button.primary { background: #0284c7; border-color: #0284c7; font-weight: 600; cursor: pointer; }
  button.primary:hover { background: #0369a1; }
  .note-item { background: #0f172a; padding: 8px; border-radius: 6px; font-size: 12px; border: 1px solid #334155; }
  #notes-list { flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; }
</style>
</head>
<body>
<main>
  <h1>Plannotator : clique sur une ligne pour ajouter une annotation</h1>
  <div id="code">__LINES_HTML__</div>
</main>
<aside>
  <strong>Annotations (<span id="count">0</span>)</strong>
  <div id="selected-label" style="font-size:12px;color:#94a3b8;">Aucune ligne selectionnee</div>
  <textarea id="comment" rows="3" placeholder="Ex: Remplacer par une route async, garder SQLite WAL..."></textarea>
  <button type="button" onclick="addNote()">Ajouter l'annotation</button>
  <div id="notes-list"></div>
  <select id="verdict">
    <option value="APPROVE">APPROVE : Executer le plan</option>
    <option value="REVISE">REVISE : Corriger selon mes notes</option>
  </select>
  <button type="button" class="primary" onclick="submitReview()">Valider et renvoyer a l'agent</button>
</aside>
<script>
let selectedLine = null;
const notes = [];
function selectLine(num, text) {
  selectedLine = { num, text };
  document.getElementById('selected-label').textContent = 'Ligne ' + num + ' : ' + text.slice(0, 60);
  document.getElementById('comment').focus();
}
function addNote() {
  const comment = document.getElementById('comment').value.trim();
  if (!selectedLine || !comment) return;
  notes.push({ line: selectedLine.num, content: selectedLine.text, comment });
  document.getElementById('line-' + selectedLine.num).classList.add('annotated');
  document.getElementById('comment').value = '';
  renderNotes();
}
function renderNotes() {
  document.getElementById('count').textContent = notes.length;
  const list = document.getElementById('notes-list');
  list.innerHTML = notes.map((n, i) =>
    `<div class="note-item"><b>L${n.line}</b>: ${n.comment} <a href="#" onclick="notes.splice(${i},1);renderNotes();return false;" style="color:#f87171;float:right;">x</a></div>`
  ).join('');
}
async function submitReview() {
  const verdict = document.getElementById('verdict').value;
  await fetch('/submit', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ verdict, notes })
  });
  document.body.innerHTML = '<div style="margin:auto;font-size:18px;color:#38bdf8;">Revue enregistree. Tu peux fermer cet onglet.</div>';
}
</script>
</body>
</html>
"""

def main():
    parser = argparse.ArgumentParser(description="Revue interactive locale de plan ou diff")
    parser.add_argument("--file", default="-", help="Fichier Markdown/diff a relire (- pour stdin)")
    parser.add_argument("--out", default="", help="Fichier de sortie Markdown pour les annotations")
    parser.add_argument("--no-browser", action="store_true", help="Ne pas ouvrir automatiquement le navigateur")
    args = parser.parse_args()

    if args.file == "-":
        raw = sys.stdin.read()
    else:
        raw = Path(args.file).read_text(encoding="utf-8")

    lines = raw.splitlines() or ["(contenu vide)"]
    lines_html = []
    for idx, line in enumerate(lines, start=1):
        escaped = html.escape(line) or " "
        js_arg = json.dumps(line)
        lines_html.append(
            f'<div class="line" id="line-{idx}" onclick=\'selectLine({idx}, {js_arg})\'>'
            f'<span class="num">{idx}</span><span>{escaped}</span></div>'
        )

    page = HTML_PAGE.replace("__LINES_HTML__", "\n".join(lines_html))
    result_holder = {}
    done_event = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *a):
            return

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(page.encode("utf-8"))

        def do_POST(self):
            if self.path != "/submit":
                self.send_response(404)
                self.end_headers()
                return
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            result_holder["data"] = payload
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')
            done_event.set()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    url = f"http://127.0.0.1:{port}"
    print(f"Plannotator actif sur : {url}", flush=True)

    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    if not args.no_browser:
        webbrowser.open(url)

    done_event.wait()
    srv.shutdown()

    data = result_holder.get("data", {"verdict": "APPROVE", "notes": []})
    md_lines = [f"# Revue Plannotator ({data.get('verdict', 'APPROVE')})", ""]
    if not data.get("notes"):
        md_lines.append("Aucune annotation bloquante. Plan valide tel quel.")
    else:
        for item in data["notes"]:
            md_lines.append(f"- Ligne {item['line']} (`{item['content'].strip()}`) : {item['comment']}")

    report = "\n".join(md_lines) + "\n"
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report, encoding="utf-8")
    print(report)

if __name__ == "__main__":
    main()
