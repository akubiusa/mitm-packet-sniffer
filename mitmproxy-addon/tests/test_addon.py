import asyncio
import logging
from types import SimpleNamespace

import pytest

from main import Addon


class FakeDatabase:
    def __init__(self, ignored=False):
        self.ignored = ignored
        self.calls = []

    async def is_ignore_hosts(self, address):
        self.calls.append(('is_ignore_hosts', address))
        return self.ignored

    async def upsert_ignore_host(self, address):
        self.calls.append(('upsert_ignore_host', address))

    async def delete_ignore_host(self, address):
        self.calls.append(('delete_ignore_host', address))

    async def close(self):
        self.calls.append(('close',))


def make_addon(db=None):
    addon = Addon()
    addon.db = db if db is not None else FakeDatabase()
    return addon


def test_failed_write_is_logged_without_payload_and_does_not_raise(caplog):
    async def failing(secret):
        raise RuntimeError(f'cannot write {secret}')

    addon = make_addon()

    with caplog.at_level(logging.ERROR):
        asyncio.run(addon.write(failing, 'secret-body'))

    assert [r.getMessage() for r in caplog.records] == ['Database write failed']
    assert 'secret-body' not in caplog.text
    assert addon.writes == {}


def test_successful_write_runs_the_operation_and_clears_the_registry():
    calls = []

    async def operation(value):
        calls.append(value)

    addon = make_addon()
    asyncio.run(addon.write(operation, 'v'))

    assert calls == ['v']
    assert addon.writes == {}


def test_write_is_skipped_during_shutdown(caplog):
    calls = []

    async def operation():
        calls.append('ran')

    addon = make_addon()
    addon.stopping = True

    with caplog.at_level(logging.WARNING):
        asyncio.run(addon.write(operation))

    assert calls == []
    assert [r.getMessage() for r in caplog.records] == ['Database write skipped during shutdown']


def test_done_waits_for_in_flight_writes_before_closing_the_pool():
    db = FakeDatabase()
    addon = make_addon(db)

    async def scenario():
        release = asyncio.Event()
        started = asyncio.Event()

        async def operation():
            started.set()
            await release.wait()
            db.calls.append(('write finished',))

        write = asyncio.create_task(addon.write(operation))
        await started.wait()
        done = asyncio.create_task(addon.done())
        await asyncio.sleep(0)
        assert db.calls == []
        release.set()
        await asyncio.gather(write, done)

    asyncio.run(scenario())

    assert db.calls == [('write finished',), ('close',)]


def test_at_most_ten_writes_run_concurrently():
    addon = make_addon()

    async def scenario():
        release = asyncio.Event()
        running = []
        peak = 0

        async def operation(n):
            nonlocal peak
            running.append(n)
            peak = max(peak, len(running))
            await release.wait()
            running.remove(n)

        tasks = [asyncio.create_task(addon.write(operation, n)) for n in range(11)]
        for _ in range(20):
            await asyncio.sleep(0)
        assert sorted(running) == list(range(10))

        release.set()
        await asyncio.gather(*tasks)
        return peak

    assert asyncio.run(scenario()) == 10


def client_hello(sni, address=('192.0.2.1', 443)):
    return SimpleNamespace(
        client_hello=SimpleNamespace(sni=sni),
        context=SimpleNamespace(server=SimpleNamespace(address=address)),
        ignore_connection=False,
    )


def tls_data(sni, address=('192.0.2.1', 443), error=None):
    return SimpleNamespace(
        conn=SimpleNamespace(sni=sni, error=error),
        context=SimpleNamespace(server=SimpleNamespace(address=address)),
    )


@pytest.mark.parametrize(
    'sni, destination',
    [('example.com', 'example.com'), (None, '192.0.2.1:443')],
)
@pytest.mark.parametrize('ignored', [True, False])
def test_clienthello_ignores_only_hosts_marked_ignored(sni, destination, ignored):
    db = FakeDatabase(ignored=ignored)
    data = client_hello(sni)

    asyncio.run(make_addon(db).tls_clienthello(data))

    assert db.calls == [('is_ignore_hosts', destination)]
    assert data.ignore_connection is ignored


@pytest.mark.parametrize(
    'sni, destination',
    [('example.com', 'example.com'), (None, '192.0.2.1:443')],
)
def test_established_client_upserts_the_destination(sni, destination):
    db = FakeDatabase()

    asyncio.run(make_addon(db).tls_established_client(tls_data(sni)))

    assert db.calls == [('upsert_ignore_host', destination)]


@pytest.mark.parametrize(
    'sni, destination',
    [('example.com', 'example.com'), (None, '192.0.2.1:443')],
)
def test_failed_client_deletes_the_destination(sni, destination):
    db = FakeDatabase()

    asyncio.run(make_addon(db).tls_failed_client(tls_data(sni, error='handshake failure')))

    assert db.calls == [('delete_ignore_host', destination)]
