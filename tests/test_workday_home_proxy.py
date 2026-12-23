"""scripts/workday_home_proxy.py: Workday-only CONNECT proxy for a home machine."""
import asyncio
import importlib.util
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("whp", os.path.join(ROOT, "scripts", "workday_home_proxy.py"))
proxy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(proxy)


def test_parse_connect():
    assert proxy.parse_connect(b"CONNECT acme.wd5.myworkdayjobs.com:443 HTTP/1.1\r\nHost: x\r\n\r\n") == \
        ("acme.wd5.myworkdayjobs.com", 443)
    assert proxy.parse_connect(b"GET http://example.com/ HTTP/1.1\r\n\r\n") is None
    assert proxy.parse_connect(b"CONNECT nohost HTTP/1.1\r\n\r\n") is None
    assert proxy.parse_connect(b"\xff\xfe\r\n\r\n") is None


def test_allowed_hosts_only():
    assert proxy.allowed("acme.wd5.myworkdayjobs.com", 443)
    assert proxy.allowed("wd3.myworkdaysite.com", 443)
    assert not proxy.allowed("acme.wd5.myworkdayjobs.com", 80)
    assert not proxy.allowed("myworkdayjobs.com.evil.example", 443)
    assert not proxy.allowed("evilmyworkdayjobs.com", 443)
    assert not proxy.allowed("192.168.1.1", 443)
    assert not proxy.allowed("localhost", 443)


def _run(coro):
    return asyncio.run(coro)


def test_tunnels_allowed_targets_and_refuses_others():
    async def scenario():
        async def echo(reader, writer):
            data = await reader.read(100)
            writer.write(b"echo:" + data)
            await writer.drain()
            writer.close()

        upstream = await asyncio.start_server(echo, "127.0.0.1", 0)
        up_port = upstream.sockets[0].getsockname()[1]
        stats = proxy.Stats()
        handler = proxy.make_handler(stats, pattern=re.compile(r"^127\.0\.0\.1$"), ports=(up_port,))
        server = await asyncio.start_server(handler, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]

        r, w = await asyncio.open_connection("127.0.0.1", port)
        w.write(f"CONNECT 127.0.0.1:{up_port} HTTP/1.1\r\n\r\n".encode())
        await w.drain()
        assert (await r.readuntil(b"\r\n\r\n")).startswith(b"HTTP/1.1 200")
        w.write(b"hello")
        await w.drain()
        assert await r.read(100) == b"echo:hello"
        w.close()

        r, w = await asyncio.open_connection("127.0.0.1", port)
        w.write(b"CONNECT example.com:443 HTTP/1.1\r\n\r\n")
        await w.drain()
        assert (await r.read(100)).startswith(b"HTTP/1.1 403")
        w.close()

        server.close()
        upstream.close()
        return stats

    stats = _run(scenario())
    assert stats.tunnels == 1 and stats.refused == 1
