"""
Relais TCP minimaliste vers une base PostgreSQL externe pour les modules CICADA.

Rôle de sécurité :
Lorsque l'instance CICADA utilise une base PostgreSQL hors conteneur Docker
(serveur dédié ou PostgreSQL installé sur l'hôte), ce relais est l'unique
passerelle autorisée vers `TARGET_DB_HOST:TARGET_DB_PORT`.
`cicada-module-agent` le raccorde sous l'alias `db` au réseau isolé de chaque
module (`cicada_mod_net_<code>`), qui conserve ainsi `Internal=True` (zéro accès
Internet sortant depuis les conteneurs de modules).
"""
from __future__ import annotations

import asyncio
import http.server
import os
import signal
import threading

LISTEN_HOST = os.environ.get('LISTEN_HOST', '0.0.0.0').strip() or '0.0.0.0'
LISTEN_PORT = int(os.environ.get('LISTEN_PORT', '5432'))
HEALTH_PORT = int(os.environ.get('HEALTH_PORT', '9091'))
TARGET_DB_HOST = os.environ.get('TARGET_DB_HOST', '').strip()
TARGET_DB_PORT = int(os.environ.get('TARGET_DB_PORT', '5432'))
MAX_CONNECTIONS = max(10, int(os.environ.get('MAX_CONNECTIONS', '100')))
CONNECT_TIMEOUT_S = max(1.0, float(os.environ.get('CONNECT_TIMEOUT_S', '5')))
IDLE_TIMEOUT_S = max(30.0, float(os.environ.get('IDLE_TIMEOUT_S', '600')))
CHUNK_SIZE = 65536


class _HealthHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def do_GET(self):
        if self.path.rstrip('/') == '/health':
            body = b'{"status":"ok","service":"cicada-module-db-relay"}'
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()


def _demarrer_sonde_sante() -> None:
    srv = http.server.HTTPServer(('127.0.0.1', HEALTH_PORT), _HealthHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()


async def _pomper(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            data = await asyncio.wait_for(reader.read(CHUNK_SIZE), timeout=IDLE_TIMEOUT_S)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except (asyncio.TimeoutError, ConnectionError, OSError):
        pass
    finally:
        try:
            writer.write_eof()
        except Exception:
            pass


async def _gerer_client(
    sem: asyncio.Semaphore,
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
) -> None:
    if sem.locked():
        client_writer.close()
        await client_writer.wait_closed()
        return

    async with sem:
        upstream_writer: asyncio.StreamWriter | None = None
        try:
            upstream_reader, upstream_writer = await asyncio.wait_for(
                asyncio.open_connection(TARGET_DB_HOST, TARGET_DB_PORT),
                timeout=CONNECT_TIMEOUT_S,
            )
            t1 = asyncio.create_task(_pomper(client_reader, upstream_writer))
            t2 = asyncio.create_task(_pomper(upstream_reader, client_writer))
            done, pending = await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            for task in done:
                task.exception()
        except (asyncio.TimeoutError, OSError, ConnectionError):
            pass
        finally:
            for writer in (upstream_writer, client_writer):
                if writer is not None:
                    try:
                        writer.close()
                        await writer.wait_closed()
                    except Exception:
                        pass


async def main() -> None:
    if not TARGET_DB_HOST:
        raise SystemExit('[cicada-module-db-relay] ERREUR : TARGET_DB_HOST est obligatoire.')
    _demarrer_sonde_sante()
    sem = asyncio.Semaphore(MAX_CONNECTIONS)
    server = await asyncio.start_server(
        lambda r, w: _gerer_client(sem, r, w),
        host=LISTEN_HOST,
        port=LISTEN_PORT,
    )
    print(
        f'[cicada-module-db-relay] Relais {LISTEN_HOST}:{LISTEN_PORT} -> '
        f'{TARGET_DB_HOST}:{TARGET_DB_PORT} (max_conn={MAX_CONNECTIONS})',
        flush=True,
    )
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass
    async with server:
        await stop_event.wait()


if __name__ == '__main__':
    asyncio.run(main())
