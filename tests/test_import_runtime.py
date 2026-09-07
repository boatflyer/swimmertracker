from http.cookiejar import CookieJar
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener
from uuid import uuid4

from bs4 import BeautifulSoup

from tests.test_cleanup_workflows import populated, source_file
from tests.test_submission_api import BASE, headers


def test_confirmation_wakes_idle_processor_without_safety_poll(populated):
    from swimresults.imports.runtime import import_processing
    from tests.test_submission_api import upload
    fixture, app, client = populated
    with import_processing(fixture.db_path):
        job_id = upload(client, source_file(fixture).read_bytes()).json['data']['submissions'][0]['id']
        eventually(lambda: client.get(f'{BASE}/{job_id}').json['data']['status'] == 'needs_review')
        time.sleep(2)
        review = client.get(f'{BASE}/{job_id}/review')
        started = time.monotonic()
        confirmed = client.post(f'{BASE}/{job_id}/confirm', json={}, headers=headers(client, **{'If-Match': review.headers['ETag']}))
        assert confirmed.status_code == 202
        eventually(lambda: client.get(f'{BASE}/{job_id}').json['data']['status'] == 'completed')
        assert time.monotonic() - started < 10


def eventually(check):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.1)
    raise AssertionError('Backend did not complete the expected processing stage.')


def test_web_server_owns_upload_processing_and_resumes_confirmed_queue(populated):
    fixture, app, client = populated
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    origin = f'http://127.0.0.1:{port}'
    http = build_opener(HTTPCookieProcessor(CookieJar()))
    processes = []

    def start():
        process = subprocess.Popen(
            [sys.executable, '-m', 'swimresults.runtime.server', '--db', str(fixture.db_path), '--port', str(port)],
            env={**os.environ, 'SWIMRESULTS_LOCAL_DEV': '1'},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        processes.append(process)

        def ready():
            assert process.poll() is None, 'Backend exited during startup.'
            try:
                return http.open(origin + '/health', timeout=1).status == 200
            except OSError:
                return False
        eventually(ready)
        return process

    def csrf(path):
        page = http.open(origin + path, timeout=5).read()
        return BeautifulSoup(page, 'html.parser').select_one('meta[name="swimresults-csrf-token"]')['content']

    def status(job_id, expected):
        with http.open(origin + f'{BASE}/{job_id}', timeout=5) as response:
            return json.load(response)['data']['status'] == expected

    try:
        process = start()
        def first_heartbeat():
            with sqlite3.connect(fixture.db_path) as check:
                return check.execute('SELECT MAX(heartbeat_at) FROM import_worker_status').fetchone()[0]
        initial_heartbeat = eventually(first_heartbeat)
        time.sleep(2)
        with sqlite3.connect(fixture.db_path) as check:
            assert check.execute('SELECT MAX(heartbeat_at) FROM import_worker_status').fetchone()[0] == initial_heartbeat
        token = csrf('/login')
        http.open(origin + '/login', data=urlencode({
            'csrf_token': token, 'email': 'example@example.com', 'password': '1234',
            'next': '/club/fmc/',
        }).encode(), timeout=5).close()
        token = csrf('/club/fmc/upload/')
        boundary = uuid4().hex
        body = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="runtime.hy3"\r\n'
            'Content-Type: application/octet-stream\r\n\r\n'
        ).encode() + source_file(fixture).read_bytes() + f'\r\n--{boundary}--\r\n'.encode()
        request = Request(origin + BASE, data=body, headers={
            'Content-Type': f'multipart/form-data; boundary={boundary}',
            'X-CSRF-Token': token, 'Idempotency-Key': uuid4().hex,
        })
        uploaded_at = time.monotonic()
        with http.open(request, timeout=5) as response:
            assert response.status == 202
            job_id = json.load(response)['data']['submissions'][0]['id']
        eventually(lambda: status(job_id, 'needs_review'))
        assert time.monotonic() - uploaded_at < 10
        process.terminate()
        process.wait(timeout=10)
        review = client.get(f'{BASE}/{job_id}/review')
        response = client.post(f'{BASE}/{job_id}/confirm', json={},
                               headers=headers(client, **{'If-Match': review.headers['ETag']}))
        assert response.status_code == 202
        assert client.get(f'{BASE}/{job_id}').json['data']['status'] == 'ready'
        start()
        eventually(lambda: status(job_id, 'completed'))
        assert client.get(f'{BASE}/{job_id}').json['data']['completed_run_id'] is not None
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
