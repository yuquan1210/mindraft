"""Local Dashboard server, exposing only UI assets and generated notes."""
import http.server
import json
import logging
import webbrowser
from html import escape
from io import BytesIO
from pathlib import Path
from time import time_ns
from urllib.parse import quote, unquote, urlsplit

from scripts.memory_state import load_memory
from scripts.note_sections import SECTION_ID, SECTION_ROUTE, read_section_bodies
from scripts.recent_notes import build_note_catalog, find_section_document
from scripts.utils import get_ai_note_index_path, get_memory_path, pixel_world_enabled

logger = logging.getLogger("mindraft")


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
                return self._send_note_section(route.removeprefix(SECTION_ROUTE), request.query == "body=1")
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

        def _send_note_section(self, section_id, body_only):
            document = (find_section_document(ai_notes_dir, note_index_path, section_id)
                        if SECTION_ID.fullmatch(section_id) else None)
            if document is None:
                self.send_error(404, "Generated section not found")
                return None
            path, entries = document
            try:
                bodies = read_section_bodies(ai_notes_dir / path, {entry["section_id"] for entry in entries})
            except (OSError, ValueError):
                bodies = {}
            if section_id not in bodies:
                self.send_error(404, "Generated section not found")
                return None
            if body_only:
                return self._send_content(bodies[section_id].encode("utf-8"), "text/plain; charset=utf-8")

            entries = [entry for entry in entries if entry["section_id"] in bodies]
            filename = Path(entries[0]["source"]).stem
            title = escape(filename)
            sections = []
            links = []
            for entry in entries:
                anchor = entry["section_id"]
                heading = escape(entry["title"] or filename)
                category = escape(f'{entry["category"]} / {entry["subcategory"]}')
                links.append(f'<li><a href="#{anchor}">{heading}</a></li>')
                sections.append(f'<section id="{anchor}"><h2>{heading}</h2>'
                                f'<p>{category}</p><pre>{escape(bodies[anchor])}</pre></section>')
            markdown_url = quote(f"/ai_notes/{path.as_posix()}")
            page = f"""<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Mindraft</title><script src="/theme.js?v=20261211"></script>
<link rel="stylesheet" href="/style.css?v=20261211"></head>
<body><main class="page-width journal note-document">
<header class="journal-heading"><h1>{title}</h1>
<button class="icon-button" data-theme-toggle type="button" hidden></button></header>
<p><a href="/notes.html">分类笔记</a> · <a href="{markdown_url}">查看 Markdown 文件</a></p>
<nav aria-label="分类段落"><ul>{''.join(links)}</ul></nav>{''.join(sections)}</main></body></html>"""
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
