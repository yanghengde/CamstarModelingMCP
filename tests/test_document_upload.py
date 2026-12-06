import asyncio
import base64
import hashlib
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx

from tools import document_files as docs


def upload(payload=b'test document'):
    return json.loads(asyncio.run(docs.create_document_with_file('work-instruction.txt', base64.b64encode(payload).decode())))


def test_upload_verifies_multipart_response_identity_and_hash(monkeypatch, tmp_path):
    client = SimpleNamespace(post=AsyncMock(return_value=httpx.Response(200)))
    monkeypatch.setattr(docs, 'UPLOAD_DB', tmp_path / 'uploads.sqlite3')
    monkeypatch.setattr(docs, 'get_client', lambda: client)
    monkeypatch.setattr(docs, 'get_headers', lambda: {'Content-Type': 'application/json', 'Authorization': 'Bearer mock'})
    row = {'Name': 'work-instruction', 'Revision': '1', 'InstanceID': 'a' * 16}
    monkeypatch.setattr(docs, 'document_name_matches', AsyncMock(side_effect=[[], [row]]))
    verify = AsyncMock(return_value=json.dumps({'complete': True, 'document': row,
                                               'sha256': hashlib.sha256(b'test document').hexdigest()}))
    monkeypatch.setattr(docs, 'read_document_file', verify)
    assert upload()['submission_state'] == 'verified_created'
    assert upload()['submission_state'] == 'not_submitted'
    client.post.assert_awaited_once()
    verify.assert_awaited_once_with('work-instruction', '1')
    assert client.post.call_args.args[0].endswith('/api/CreateDocuments')
    assert 'Content-Type' not in client.post.call_args.kwargs['headers']
    assert client.post.call_args.kwargs['files'] == {'Documents': ('work-instruction.txt', b'test document', 'text/plain')}


def test_upload_folder_rejection_allows_recovery_but_unknown_does_not(monkeypatch, tmp_path):
    client = SimpleNamespace(post=AsyncMock(side_effect=[
        httpx.Response(400, json={'message': "Upload folder doesn't exist"}),
        httpx.ReadTimeout('injected response loss'),
    ]))
    monkeypatch.setattr(docs, 'UPLOAD_DB', tmp_path / 'uploads.sqlite3')
    monkeypatch.setattr(docs, 'get_client', lambda: client)
    monkeypatch.setattr(docs, 'get_headers', lambda: {})
    monkeypatch.setattr(docs, 'document_name_matches', AsyncMock(return_value=[]))
    assert upload()['submission_state'] == 'rejected'
    assert upload()['submission_state'] == 'unknown'
    assert upload()['submission_state'] == 'not_submitted'
    assert client.post.await_count == 2


def test_unknown_upload_can_be_verified_without_replaying(monkeypatch, tmp_path):
    client = SimpleNamespace(post=AsyncMock(side_effect=httpx.ReadTimeout('response lost')))
    monkeypatch.setattr(docs, 'UPLOAD_DB', tmp_path / 'uploads.sqlite3')
    monkeypatch.setattr(docs, 'get_client', lambda: client)
    monkeypatch.setattr(docs, 'get_headers', lambda: {})
    document = {'Name': 'work-instruction', 'Revision': '1', 'InstanceID': 'a' * 16}
    lookup = AsyncMock(side_effect=[[], [document], [document]])
    monkeypatch.setattr(docs, 'document_name_matches', lookup)
    checksum = hashlib.sha256(b'test document').hexdigest()
    monkeypatch.setattr(docs, 'read_document_file', AsyncMock(side_effect=[
        json.dumps({'complete': True, 'document': document, 'sha256': '0' * 64}),
        json.dumps({'complete': True, 'document': document, 'sha256': checksum}),
    ]))
    assert upload()['submission_state'] == 'unknown'
    verify = lambda: json.loads(asyncio.run(docs.verify_document_upload('work-instruction.txt')))
    assert verify()['state'] == 'unverified'
    matched = verify()
    assert matched['state'] == 'matching_document_verified'
    assert matched['verified'] and not matched['original_request_attribution_verified']
    assert upload()['submission_state'] == 'not_submitted'
    client.post.assert_awaited_once()
