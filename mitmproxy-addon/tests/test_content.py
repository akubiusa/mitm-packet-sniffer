import base64

import pytest
from mitmproxy import http

from main import Database


@pytest.fixture
def db():
    return Database()


@pytest.mark.parametrize(
    'content, expected',
    [
        (None, 'NULL'),
        (b'\xff\xfe\x00', 'BINARY'),
        (b'{"a": [1, 2]}', 'JSON'),
        (b'123', 'JSON'),
        (b'<root><child/></root>', 'XML'),
        (b'plain text', 'TEXT'),
        (b'{"truncated": ', 'TEXT'),
        (b'', 'TEXT'),
    ],
)
def test_get_contenttype(db, content, expected):
    assert db.get_contenttype(content) == expected


def test_binary_body_is_stored_as_base64(db):
    raw = b'\x89PNG\r\n\x1a\n\xff\xfe'
    response = http.Response.make(200, raw)

    content, content_type = db.get_stored_content(response)

    assert content_type == 'BINARY'
    assert content == base64.b64encode(raw).decode('ascii')


def test_text_body_is_stored_as_decoded_bytes(db):
    response = http.Response.make(200, b'{"ok": true}')

    assert db.get_stored_content(response) == (b'{"ok": true}', 'JSON')


def test_empty_body_is_stored_as_empty_text(db):
    response = http.Response.make(200, b'')

    assert db.get_stored_content(response) == (b'', 'TEXT')


def test_missing_body_is_null(db):
    response = http.Response.make(200, b'')
    response.raw_content = None

    assert db.get_stored_content(response) == (None, 'NULL')


def test_undecodable_body_keeps_raw_bytes_as_base64(db):
    # Response.make compresses the body itself, so set the invalid payload afterwards.
    response = http.Response.make(200, b'', {'Content-Encoding': 'gzip'})
    response.raw_content = b'not gzip'

    content, content_type = db.get_stored_content(response)

    assert content_type == 'DECODE_ERR'
    assert content == base64.b64encode(b'not gzip').decode('ascii')
