# -*- coding: utf-8 -*-
"""
Запуск системы:  python run.py
Откроется браузер с адресом http://127.0.0.1:8000
Остановить: Ctrl + C в терминале.

Сервер – FastAPI (uvicorn). Если эти библиотеки не установлены,
используется встроенный сервер Python – работает так же, только проще.
"""
import json
import mimetypes
import os
import sys
import threading
import time
import urllib.parse
import webbrowser

BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(BASE, 'static')
HOST, PORT = '127.0.0.1', 8000

print('Загрузка данных и обучение поиска...', flush=True)
t0 = time.time()
import engine  # noqa: E402

E = engine.Engine()
print(f'Готово за {time.time() - t0:.1f} с: закупок {len(E.p)}, товаров в каталоге {len(E.catalog)}, '
      f'смысловой поиск: {E.sem_kind}', flush=True)


def handle(method, path, query, body, raw=b''):
    """Единый обработчик запросов к API. Возвращает (код, объект)."""
    q = {k: v[0] if isinstance(v, list) else v for k, v in query.items()}
    if path == '/api/doc_upload' and method == 'POST':
        if not raw:
            return 400, {'ok': False, 'error': 'пустой файл'}
        return 200, E.doc_analyze(raw, q.get('name', 'file'), reg=q.get('reg') or None, save=bool(q.get('reg')))
    if path.startswith('/api/docs/'):
        return 200, E.docs_list(path.rsplit('/', 1)[-1])
    if path == '/api/doc_local':
        return 200, E.doc_local(q.get('reg', ''), q.get('name', ''))
    if path == '/api/overview':
        return 200, E.overview()
    if path == '/api/purchases':
        return 200, E.purchases(q=q.get('q', ''), open_only=q.get('open', ''), group=q.get('group', ''), region=q.get('region', ''),
                                msp=q.get('msp', ''), core=q.get('core', ''), sort=q.get('sort', 'date'),
                                limit=int(q.get('limit', 60)), offset=int(q.get('offset', 0)))
    if path.startswith('/api/purchase/'):
        d = E.purchase(path.rsplit('/', 1)[-1])
        return (200, d) if d else (404, {'error': 'закупка не найдена'})
    if path == '/api/similar':
        alpha = float(q['alpha']) if q.get('alpha') else None
        return 200, E.similar(q.get('q', ''), alpha=alpha, okpd_filter=q.get('okpd', ''))
    if path == '/api/learn' and method == 'POST':
        return 200, {'ok': E.learn(body.get('query', ''), body.get('name', ''))}
    if path == '/api/settings':
        if method == 'POST':
            return 200, engine.save_settings(body)
        return 200, engine.load_settings()
    if path == '/api/analyze' and method == 'POST':
        f = lambda k: float(body[k]) if body.get(k) not in (None, '') else None
        return 200, E.analyze(nmck=f('nmck'), group=body.get('group', ''), msp=int(body.get('msp', 1)),
                              app_guarantee=f('app_guarantee'), contract_guarantee=f('contract_guarantee'),
                              cost=f('cost'))
    if path == '/api/groups':
        return 200, [{'code': k, 'name': v} for k, v in engine.GROUPS.items()]
    return 404, {'error': 'нет такого адреса'}


def static_file(path):
    if path in ('/', ''):
        path = '/index.html'
    full = os.path.normpath(os.path.join(STATIC, path.lstrip('/')))
    if not full.startswith(STATIC) or not os.path.isfile(full):
        return None, None
    ctype = mimetypes.guess_type(full)[0] or 'application/octet-stream'
    if ctype.startswith('text/') or ctype in ('application/javascript',):
        ctype += '; charset=utf-8'
    return open(full, 'rb').read(), ctype


def open_browser():
    time.sleep(1.5)
    webbrowser.open(f'http://127.0.0.1:{PORT}')


def run_fastapi():
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse, Response
    import uvicorn

    app = FastAPI(title='Анализ тендерной документации')

    @app.api_route('/{full_path:path}', methods=['GET', 'POST'])
    async def router(full_path: str, request: Request):
        path = '/' + full_path
        if path.startswith('/api/'):
            body, raw = {}, b''
            if request.method == 'POST':
                raw = await request.body()
                if path != '/api/doc_upload':
                    try:
                        body = json.loads(raw or b'{}')
                    except ValueError:
                        body = {}
            code, obj = handle(request.method, path, dict(request.query_params), body, raw)
            return JSONResponse(obj, status_code=code)
        data, ctype = static_file(path)
        if data is None:
            return Response('Не найдено', status_code=404)
        return Response(data, media_type=ctype)

    if '--no-browser' not in sys.argv:
        threading.Thread(target=open_browser, daemon=True).start()
    print(f'Сервер FastAPI: http://{HOST}:{PORT}  (остановить: Ctrl + C)', flush=True)
    uvicorn.run(app, host=HOST, port=PORT, log_level='warning')


def run_builtin():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class H(BaseHTTPRequestHandler):
        def _send(self, code, data, ctype):
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _do(self, method):
            u = urllib.parse.urlparse(self.path)
            if u.path.startswith('/api/'):
                body, raw = {}, b''
                if method == 'POST':
                    n = int(self.headers.get('Content-Length') or 0)
                    raw = self.rfile.read(n)
                    if u.path != '/api/doc_upload':
                        try:
                            body = json.loads(raw or b'{}')
                        except ValueError:
                            body = {}
                code, obj = handle(method, u.path, urllib.parse.parse_qs(u.query), body, raw)
                self._send(code, json.dumps(obj, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8')
                return
            data, ctype = static_file(u.path)
            if data is None:
                self._send(404, 'Не найдено'.encode('utf-8'), 'text/plain; charset=utf-8')
            else:
                self._send(200, data, ctype)

        def do_GET(self):
            self._do('GET')

        def do_POST(self):
            self._do('POST')

        def log_message(self, *args):
            pass

    srv = ThreadingHTTPServer((HOST, PORT), H)
    if '--no-browser' not in sys.argv:
        threading.Thread(target=open_browser, daemon=True).start()
    print(f'Встроенный сервер: http://{HOST}:{PORT}  (остановить: Ctrl + C)', flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    if os.environ.get('PORT'):          # запуск на облачном хостинге (Render и т.п.)
        HOST, PORT = '0.0.0.0', int(os.environ['PORT'])
        sys.argv.append('--no-browser')
    if '--port' in sys.argv:
        PORT = int(sys.argv[sys.argv.index('--port') + 1])
    if '--lan' in sys.argv:
        import socket
        HOST = '0.0.0.0'
        try:
            sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sk.connect(('8.8.8.8', 80))
            ip = sk.getsockname()[0]
            sk.close()
        except OSError:
            ip = 'адрес-ноутбука'
        print(f'Для iPad/телефона в той же сети: http://{ip}:{PORT}', flush=True)
    try:
        if '--builtin' in sys.argv:
            raise ImportError
        import fastapi  # noqa: F401
        import uvicorn  # noqa: F401
        run_fastapi()
    except ImportError:
        try:
            run_builtin()
        except KeyboardInterrupt:
            print('Остановлено.')
    except KeyboardInterrupt:
        print('Остановлено.')
