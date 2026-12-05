import asyncio
import hashlib
import json

from mitmproxy import http
from mitmproxy.test import tflow

from main import Database


class RecordingDatabase(Database):
    def __init__(self):
        super().__init__()
        self.executed = []

    async def execute(self, sql, params):
        self.executed.append(params)


def make_flow(request_headers=(), response_headers=(), response_body=b'ok'):
    flow = tflow.tflow(
        req=http.Request.make(
            'POST',
            'https://example.com:8443/a/b?x=1&x=2&y=3',
            b'{"q": 1}',
            list(request_headers),
        ),
        resp=http.Response.make(201, response_body, list(response_headers)),
    )
    return flow


def insert(flow):
    db = RecordingDatabase()
    asyncio.run(db.insert_response(flow))
    assert len(db.executed) == 1
    return db.executed[0]


def test_inserted_row_for_a_flow():
    flow = make_flow(
        request_headers=[(b'Content-Type', b'application/json')],
        response_headers=[(b'Content-Type', b'text/plain')],
    )

    params = insert(flow)

    assert params == (
        'example.com',
        8443,
        'POST',
        'https',
        '',
        '/a/b',
        hashlib.md5(b'/a/b').hexdigest(),
        json.dumps([['x', '1'], ['x', '2'], ['y', '3']]),
        b'{"q": 1}',
        'JSON',
        'HTTP/1.1',
        json.dumps([['Content-Type', 'application/json'], ['content-length', '8']]),
        201,
        json.dumps([['Content-Type', 'text/plain'], ['content-length', '2']]),
        b'ok',
        'TEXT',
    )


def test_repeated_headers_are_kept_in_order():
    flow = make_flow(
        request_headers=[(b'X-Trace', b'1'), (b'X-Trace', b'2')],
        response_headers=[(b'Set-Cookie', b'a=1'), (b'Set-Cookie', b'b=2')],
    )

    params = insert(flow)

    request_headers = json.loads(params[11])
    response_headers = json.loads(params[13])
    assert [v for k, v in request_headers if k == 'X-Trace'] == ['1', '2']
    assert [v for k, v in response_headers if k == 'Set-Cookie'] == ['a=1', 'b=2']

