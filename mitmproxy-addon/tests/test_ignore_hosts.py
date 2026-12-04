import asyncio

import pytest

from main import Database


class FakeRowDatabase(Database):
    def __init__(self, row):
        super().__init__()
        self.row = row
        self.queries = []

    async def fetchone(self, sql, params):
        self.queries.append(params)
        return self.row


@pytest.mark.parametrize(
    'phase, now, expected',
    [
        (1, 1000 + 60, False),
        (1, 1000 + 61, True),
        (9, 1000 + 48 * 3600, False),
        (9, 1000 + 48 * 3600 + 1, True),
        (10, 1000 + 10 ** 9, False),
    ],
)
def test_is_next_check_boundaries(phase, now, expected):
    assert Database().is_next_check(1000, phase, now) is expected


def test_host_without_record_is_not_ignored():
    db = FakeRowDatabase(None)

    assert asyncio.run(db.is_ignore_hosts('example.com')) is False
    assert db.queries == [('example.com',)]


def test_host_is_ignored_until_its_recheck_time():
    last_seen_at, phase = 1000, 1

    ignored = FakeRowDatabase((last_seen_at, phase, last_seen_at + 30))
    due = FakeRowDatabase((last_seen_at, phase, last_seen_at + 61))

    assert asyncio.run(ignored.is_ignore_hosts('example.com')) is True
    assert asyncio.run(due.is_ignore_hosts('example.com')) is False
