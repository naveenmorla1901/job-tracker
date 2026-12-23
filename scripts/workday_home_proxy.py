"""A tiny HTTPS proxy for Workday only, to run on a home machine (the ProBook).

Workday treats the Oracle server's cloud address far worse than a home
connection. This lets the tracker's Workday requests leave from home:

    ProBook:  python3 scripts/workday_home_proxy.py            (listens on 127.0.0.1:3128)
    ProBook:  ssh -N -R 127.0.0.1:3128:127.0.0.1:3128 oracle  (the server's 127.0.0.1:3128 -> this proxy)
    Oracle:   WORKDAY_HOME_PROXY_URL=http://127.0.0.1:3128    (in ~/.job_tracker/workday_home_proxy.env)

Only HTTPS CONNECT to *.myworkdayjobs.com and *.myworkdaysite.com on port 443
is allowed; everything else gets 403, so it can't be used to reach anything
else on the home network or the internet. It only listens on 127.0.0.1 and the
traffic stays encrypted end to end (it never sees the requests' contents).
Python standard library only, nothing to install.

    python3 scripts/workday_home_proxy.py --port 3128 --log-every 3600
"""
import argparse
import asyncio
import logging
import re
import time

ALLOWED_HOST = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)*\.(myworkdayjobs|myworkdaysite)\.com$", re.I)
ALLOWED_PORTS = (443,)

logger = logging.getLogger("workday_home_proxy")


def parse_connect(head: bytes):
    """(host, port) from a 'CONNECT host:port HTTP/1.1' request head, or None."""
    try:
        line = head.split(b"\r\n", 1)[0].decode("ascii")
    except UnicodeDecodeError:
        return None
    parts = line.split()
    if len(parts) != 3 or parts[0].upper() != "CONNECT" or not parts[2].startswith("HTTP/"):
        return None
    host, _, port = parts[1].rpartition(":")
    if not host or not port.isdigit():
        return None
    return host.strip("[]").lower(), int(port)


def allowed(host: str, port: int, pattern=ALLOWED_HOST, ports=ALLOWED_PORTS) -> bool:
    return port in ports and bool(pattern.match(host or ""))


class Stats:
    def __init__(self):
        self.started = time.monotonic()
        self.tunnels = 0
        self.refused = 0
        self.failed = 0


async def _pipe(reader, writer):
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


def make_handler(stats: Stats, pattern=ALLOWED_HOST, ports=ALLOWED_PORTS, timeout=15.0):
    async def handle(client_reader, client_writer):
        try:
            head = await asyncio.wait_for(client_reader.readuntil(b"\r\n\r\n"), timeout)
        except Exception:
            client_writer.close()
            return
        target = parse_connect(head)
        if target is None or not allowed(*target, pattern=pattern, ports=ports):
            stats.refused += 1
            client_writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
            await client_writer.drain()
            client_writer.close()
            return
        try:
            up_reader, up_writer = await asyncio.wait_for(asyncio.open_connection(*target), timeout)
        except Exception:
            stats.failed += 1
            client_writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
            await client_writer.drain()
            client_writer.close()
            return
        stats.tunnels += 1
        client_writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        await client_writer.drain()
        await asyncio.gather(_pipe(client_reader, up_writer), _pipe(up_reader, client_writer))

    return handle


async def serve(host, port, log_every, stats=None, **kwargs):
    stats = stats or Stats()
    server = await asyncio.start_server(make_handler(stats, **kwargs), host, port)
    logger.info("Workday-only proxy listening on %s:%s", host, port)

    async def report():
        while True:
            await asyncio.sleep(log_every)
            logger.info("tunnels %d, refused %d, upstream failed %d",
                        stats.tunnels, stats.refused, stats.failed)

    async with server:
        if log_every > 0:
            asyncio.get_running_loop().create_task(report())
        await server.serve_forever()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1", help="listen address (keep it 127.0.0.1)")
    parser.add_argument("--port", type=int, default=3128)
    parser.add_argument("--log-every", type=int, default=3600, help="seconds between count lines")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    asyncio.run(serve(args.host, args.port, args.log_every))


if __name__ == "__main__":
    main()
