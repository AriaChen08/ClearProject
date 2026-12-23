"""Loopback-only workbench: same-origin requests and per-process write capability."""
import hmac
import http.client
import json
import mimetypes
import os
import secrets
import shutil
import subprocess
import sys
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .cli import is_redirect, safe_path
from .commands import connection_prompt
from .service import act
from .storage import Conflict, fingerprint, json_read, json_write, locked
from .workspace import Workspace

WEB = Path(__file__).parent / 'web'
MAX_BODY = 2 * 1024 * 1024
WORKBENCH_API = 5  # The overview reads the project agreement separately from task state.
WORKBENCH_FILE = '.clearproject/workbench.json'


def workbench_links(root, origin):
    return {'project': str(root), 'url': origin + '/',
            'changes_url': origin + '/#changes', 'handoff_url': origin + '/#tasks'}


def running_workbench(root):
    marker = root / WORKBENCH_FILE
    if is_redirect(marker):
        return None
    try:
        record = json_read(marker)
        if not isinstance(record, dict):
            return None
        port = record.get('port')
        instance = record.get('instance')
        if type(port) is not int or not 1 <= port <= 65535 or not isinstance(instance, str):
            return None
        expected = {'api': WORKBENCH_API, 'instance': instance, 'project_id': fingerprint(str(root))}
        connection = http.client.HTTPConnection('127.0.0.1', port, timeout=.4)
        try:
            connection.request('GET', '/api/instance')
            response = connection.getresponse()
            if response.status == 200 and json.loads(response.read(1024)) == expected:
                return workbench_links(root, 'http://127.0.0.1:' + str(port))
        finally:
            connection.close()
    except (OSError, ValueError, http.client.HTTPException):
        return None
    return None


def ensure_workbench(root):
    from .agent_link import tool_argv

    with locked(root):
        links = running_workbench(root)
        if links:
            return links
        argv = [*tool_argv(), 'serve', '--root', str(root), '--port', '0']
        detached = (
            {'creationflags': subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
            if os.name == 'nt' else {'start_new_session': True}
        )
        process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, **detached)
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            links = running_workbench(root)
            if links:
                return links
            if process.poll() is not None:
                break
            time.sleep(.05)
        if process.poll() is None:
            process.terminate()
        raise OSError('本机工作台未能启动或无法访问，请从可运行本机服务的终端启动。')


class Workbench(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, root, port=0):
        self.workspace = Workspace(root)
        self.capability = secrets.token_urlsafe(32)
        self.instance = secrets.token_hex(16)
        super().__init__(('127.0.0.1', port), Handler)
        self.origin = 'http://127.0.0.1:' + str(self.server_port)


class Handler(BaseHTTPRequestHandler):
    server_version = 'ClearProject'

    def log_message(self, fmt, *args):
        pass  # Do not log URL capability tokens or private project paths.

    def send(self, data, status=200, content_type='application/json; charset=utf-8', headers=None):
        if isinstance(data, (dict, list)):
            data = json.dumps(data, ensure_ascii=False).encode()
        elif isinstance(data, str):
            data = data.encode()
        self.begin_response(len(data), status, content_type, headers)
        self.wfile.write(data)

    def begin_response(self, length, status, content_type, headers=None):
        self.send_response(status)
        for k, v in {'Content-Type': content_type, 'Content-Length': str(length),
                     'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
                     'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY',
                     'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                     **(headers or {})}.items():
            self.send_header(k, v)
        self.end_headers()

    def boundary(self):
        host = self.headers.get('Host')
        if host not in ('127.0.0.1:' + str(self.server.server_port), 'localhost:' + str(self.server.server_port)):
            raise PermissionError('请求主机不匹配')
        origin = self.headers.get('Origin')
        if origin and origin not in (self.server.origin, 'http://localhost:' + str(self.server.server_port)):
            raise PermissionError('只允许本机工作台的同源操作')

    def authorize(self, query=False):
        supplied = self.headers.get('X-ClearProject-Token', '')
        if query:
            supplied = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('token', [''])[0]
        if not hmac.compare_digest(supplied, self.server.capability):
            raise PermissionError('工作台会话已失效，请重新打开页面')

    def do_GET(self):
        try:
            self.boundary()
            url = urllib.parse.urlsplit(self.path)
            q = urllib.parse.parse_qs(url.query)
            if url.path == '/api/instance':
                return self.send({'api': WORKBENCH_API, 'instance': self.server.instance,
                                  'project_id': fingerprint(str(self.server.workspace.root))})
            if url.path in ('/', '/app.js', '/i18n.js', '/style.css'):
                name = 'index.html' if url.path == '/' else url.path[1:]
                data = (WEB / name).read_bytes()
                if name == 'index.html':
                    data = data.replace(b'__CAPABILITY__', self.server.capability.encode())
                content_type = {'index.html': 'text/html; charset=utf-8', 'app.js': 'text/javascript; charset=utf-8',
                                'i18n.js': 'text/javascript; charset=utf-8',
                                'style.css': 'text/css; charset=utf-8'}[name]
                return self.send(data, content_type=content_type)
            self.authorize(query=url.path == '/api/download')
            ws = self.server.workspace
            if url.path == '/api/language':
                return self.send({'language': ws.language(), 'project': fingerprint(str(ws.root))})
            if url.path == '/api/state':
                return self.send(ws.view())
            if url.path == '/api/connect':
                return self.send({'prompt': connection_prompt(ws.root)})
            if url.path == '/api/protocol':
                rules = ws.meta / 'RULES.md'
                if (is_redirect(ws.meta) or is_redirect(rules) or not rules.is_file()
                        or rules.stat().st_size > 1024 * 1024):
                    return self.send({'text': None})
                return self.send({'text': rules.read_text(encoding='utf-8-sig')})
            if url.path == '/api/context':
                return self.send(ws.context())
            if url.path == '/api/file':
                return self.send(ws.file(q.get('path', [''])[0], q.get('ref', [None])[0], q.get('to', [None])[0]))
            if url.path == '/api/proposal':
                return self.send(ws.proposal(q.get('id', [''])[0]))
            if url.path == '/api/history':
                return self.send(ws.history())
            if url.path == '/api/download':
                path = q.get('path', [''])[0]
                target = safe_path(ws.root, path)
                view = ws.view()
                if path not in {f['path'] for f in view.get('files', [])}:
                    raise ValueError('文件被忽略或未扫描')
                mime = mimetypes.guess_type(path)[0] or 'application/octet-stream'
                inline = mime in ('image/png', 'image/jpeg', 'image/gif', 'image/webp')
                with target.open('rb') as stream:
                    self.begin_response(os.fstat(stream.fileno()).st_size, 200,
                                        mime if inline else 'application/octet-stream',
                                        {'Content-Disposition': ('inline' if inline else 'attachment') + "; filename*=UTF-8''" + urllib.parse.quote(target.name)})
                    shutil.copyfileobj(stream, self.wfile, length=65536)
                return
            self.send({'error': '接口不存在'}, 404)
        except Exception as exc:
            self.failure(exc)

    def do_POST(self):
        try:
            self.boundary()
            self.authorize()
            if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                raise ValueError('只接受 JSON 请求')
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= MAX_BODY:
                raise ValueError('请求为空或超过 2 MB')
            self.connection.settimeout(10)
            data = json.loads(self.rfile.read(length).decode('utf-8'))
            path = urllib.parse.urlsplit(self.path).path
            if not path.startswith('/api/'):
                return self.send({'error': '接口不存在'}, 404)
            result = act(self.server.workspace.root, path[len('/api/'):], data)
            self.send(result)
        except Exception as exc:
            self.failure(exc)

    def failure(self, exc):
        if isinstance(exc, (BrokenPipeError, ConnectionResetError)):
            return
        status = 409 if isinstance(exc, Conflict) else 403 if isinstance(exc, PermissionError) else 400
        if not isinstance(exc, (ValueError, OSError, KeyError, TypeError, PermissionError)):
            status = 500
            print('ClearProject error:', type(exc).__name__, str(exc), file=sys.stderr)
        self.send({'error': str(exc) if status != 500 else '操作失败，请查看本地终端并刷新'}, status)


def serve(root, port=18765, open_browser=False, as_json=False):
    server = Workbench(root, port)
    try:
        root = server.workspace.root
        marker = root / WORKBENCH_FILE
        if marker.parent.is_dir() and not is_redirect(marker.parent) and not is_redirect(marker):
            json_write(marker, {'port': server.server_port, 'instance': server.instance})
        if as_json:
            print(json.dumps(workbench_links(root, server.origin), ensure_ascii=False), flush=True)
        else:
            print('ClearProject 工作台：' + server.origin, flush=True)
            print('项目：' + str(root) + '\n仅监听本机；按 Ctrl+C 停止。', flush=True)
        if open_browser:
            webbrowser.open(server.origin)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
