"""Local Dashboard server, exposing only UI assets and generated notes."""
import http.server
import json
import logging
import webbrowser
from html import escape
from io import BytesIO
from pathlib import Path
from time import time_ns
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

from scripts.memory_state import load_memory
from scripts.note_graph import render_note_graph
from scripts.note_sections import SECTION_ID, SECTION_ROUTE, read_section_bodies, section_href
from scripts.recent_notes import build_note_catalog, index_note_documents, unique_sections
from scripts.related_notes import related_sections
from scripts.utils import get_ai_note_index_path, get_memory_path, get_relationships_path, pixel_world_enabled

logger = logging.getLogger("mindraft")


def _render_note_reader(entry, entries, bodies, links, context, heading):
    section_id = entry["section_id"]
    filename = Path(entry["source"]).stem
    category = escape(" / ".join(filter(None, (entry["category"], entry["subcategory"]))))
    graph_href = section_href(section_id, query="&".join(filter(None, (context, "view=graph"))))
    graph_link = f'<a class="note-graph-link" href="{escape(graph_href)}">查看关系图</a>' if links else ""
    related_items = []
    for target, reason in links[:5]:
        target_title = escape(target["title"] or Path(target["source"]).stem)
        href = escape(section_href(target["section_id"], query=context))
        related_items.append(f'<li><a href="{href}">{target_title}</a><p>{escape(reason)}</p></li>')
    related_html = ('<aside class="related-notes" aria-labelledby="related-notes-heading">'
                    f'<h2 id="related-notes-heading">相关笔记</h2><ul>{"".join(related_items)}</ul></aside>'
                    if related_items else "")
    siblings = []
    for sibling in entries:
        anchor = sibling["section_id"]
        if anchor == section_id or anchor not in bodies:
            continue
        href = escape(section_href(anchor, query=context))
        siblings.append(f'<li><a href="{href}">{escape(sibling["title"] or filename)}</a></li>')
    sibling_html = ('<details class="note-siblings"><summary>同篇其他段落</summary>'
                    f'<ul>{"".join(siblings)}</ul></details>' if siblings else "")
    return f"""<section id="{section_id}" class="note-reader-section">
<div class="note-reader-heading"><div><h1>{heading}</h1><p class="note-meta">{category}</p></div>{graph_link}</div>
<pre>{escape(bodies[section_id])}</pre>{related_html}</section>{sibling_html}"""


def make_handler(config, dashboard_dir):
    dashboard_dir = Path(dashboard_dir).resolve()
    ai_notes_dir = (Path(config["notes_vault_path"]).expanduser() / "ai_notes").resolve()
    memory_path = get_memory_path(config)
    note_index_path = get_ai_note_index_path(config)
    world = config.get("pixel_world", {})
    world = world if isinstance(world, dict) else {"enabled": False}
    renderer = world.get("renderer", "pixel_world")
    supported = renderer == "pixel_world"
    title = config.get("dashboard_title")
    runtime_config = json.dumps({
        "dashboard_title": title.strip() if isinstance(title, str) and title.strip() else None,
        "pixel_world": {
            "enabled": pixel_world_enabled(config),
            "renderer": "pixel_world" if supported else None,
            "fixture": "fixtures/studio-scene.json",
        },
    }, ensure_ascii=False).encode("utf-8")

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(dashboard_dir), **kwargs)

        def translate_path(self, path):
            relative = unquote(urlsplit(path).path).lstrip('/')
            root = ai_notes_dir if relative.startswith('ai_notes/') else dashboard_dir
            if root == ai_notes_dir:
                relative = relative[len('ai_notes/'):]
            target = (root / relative).resolve()
            if not target.is_relative_to(root):
                # send_head will treat a non-existent path as 404.
                return str(dashboard_dir / '.forbidden' / 'not-found')
            return str(target)

        def guess_type(self, path):
            if Path(path).suffix == ".md" and Path(path).is_relative_to(ai_notes_dir):
                return "text/plain; charset=utf-8"
            return super().guess_type(path)

        def end_headers(self):
            path = urlsplit(self.path).path
            if path == "/" or Path(path).suffix in {".html", ".css", ".js", ".mjs"}:
                self.send_header("Cache-Control", "no-cache")
            super().end_headers()

        def send_head(self):
            request = urlsplit(self.path)
            route = request.path
            if route.startswith(SECTION_ROUTE):
                return self._send_note_section(route.removeprefix(SECTION_ROUTE), request.query)
            if route == "/runtime-config.json":
                return self._send_content(runtime_config, "application/json; charset=utf-8")
            if route == "/note-catalog.json":
                try:
                    memory = load_memory(memory_path)
                except ValueError as exc:
                    logger.warning("分类笔记无法读取原处理顺序：%s", exc)
                    memory = {}
                catalog = build_note_catalog(memory, ai_notes_dir, note_index_path)
                return self._send_content(json.dumps(catalog, ensure_ascii=False).encode("utf-8"),
                                          "application/json; charset=utf-8")
            return super().send_head()

        def _send_note_section(self, section_id, query):
            if not SECTION_ID.fullmatch(section_id):
                self.send_error(404, "Generated section not found")
                return None
            indexed = index_note_documents(ai_notes_dir, note_index_path, read_only=True)
            documents = unique_sections(indexed)
            match = documents.get(section_id)
            if match is None:
                self.send_error(404, "Generated section not found")
                return None
            path, entry = match
            entries = indexed[path][1]
            try:
                bodies = read_section_bodies(ai_notes_dir / path, {entry["section_id"] for entry in entries})
            except (OSError, ValueError):
                bodies = {}
            if section_id not in bodies:
                self.send_error(404, "Generated section not found")
                return None
            if query == "body=1":
                return self._send_content(bodies[section_id].encode("utf-8"), "text/plain; charset=utf-8")

            params = parse_qs(query)
            context = urlencode({name: params[name][0] for name in ("domain", "subcategory", "page") if name in params})
            search = f"?{context}" if context else ""
            filename = Path(entry["source"]).stem
            heading = escape(entry["title"] or filename)
            related = related_sections(get_relationships_path(config), ai_notes_dir, indexed, documents, path,
                                       {section_id: bodies[section_id]})
            links = related.get(section_id, [])
            graph_view = params.get("view") == ["graph"]
            if graph_view:
                content = render_note_graph(entry, links, context)
                back_url, back_label = section_href(section_id, query=context), "返回段落"
                title = f"{heading} · 笔记关系图"
                graph_script = '<script type="module" src="/note-graph.mjs"></script>' if links else ""
            else:
                content = _render_note_reader(entry, entries, bodies, links, context, heading)
                back_url, back_label = f"/notes.html{search}", "返回分类笔记"
                title, graph_script = heading, ""
            markdown_url = quote(f"/ai_notes/{path.as_posix()}")
            page = f"""<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Mindraft</title><script src="/theme.js?v=20261211"></script>{graph_script}
<link rel="stylesheet" href="/style.css?v=20261212-graph"></head>
<body><main class="page-width note-document">
<header class="note-reader-toolbar">
<a class="icon-button" data-icon="back" href="{escape(back_url)}" aria-label="{back_label}" title="{back_label}"></a>
<span class="note-meta">{escape(filename)}</span>
<div class="note-reader-actions">
<a class="icon-button" data-icon="file" href="{markdown_url}" aria-label="查看 Markdown 文件" title="查看 Markdown 文件"></a>
<button class="icon-button" data-theme-toggle type="button" hidden></button>
</div></header>
{content}</main></body></html>"""
            return self._send_content(page.encode("utf-8"), "text/html; charset=utf-8")

        def _send_content(self, content, content_type):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return BytesIO(content)

        def list_directory(self, path):
            self.send_error(404, "Directory listing is disabled")
            return None

        def log_message(self, format, *args):
            logger.info("%s - %s", self.address_string(), format % args)

    return Handler


def start_server(config: dict, open_browser: bool = False):
    dashboard_dir = Path(__file__).parent.parent / "dashboard"
    port = config.get("dashboard_port", 8765)
    handler = make_handler(config, dashboard_dir)
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
        url = f"http://localhost:{httpd.server_port}"
        logger.info("Dashboard 服务器启动: %s", url)
        if open_browser:
            webbrowser.open(f"{url}/?open={time_ns()}")
        logger.info("按 Ctrl+C 停止服务器")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            logger.info("服务器已停止")
