"""HTTPS application client; cookie material lives only in the run's private mount."""
import http.client
import http.cookiejar
import json
import os
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

ORIGIN = 'https://tripilot.test'
SUPPLIER = 'https://llm.tripilot.test'


def main(body):
    account = body.get('account', 'success')
    if account not in ('success', 'failure'):
        raise ValueError('Unknown synthetic account')
    path = Path('/state') / (account + '-cookies.txt')
    jar = http.cookiejar.MozillaCookieJar(str(path))
    if path.exists():
        jar.load(ignore_discard=True, ignore_expires=True)
    context = ssl.create_default_context(cafile='/certs/ca.pem')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=context), urllib.request.HTTPCookieProcessor(jar))
    action = body['action']
    if action == 'login':
        url, method, data = ORIGIN + '/api/v1/auth/login', 'POST', {
            'email': account + '@tripilot.example', 'password': 'E2e-password-2099!'}
    else:
        route = body['path']
        if not route.startswith(('/api/v1/', '/control/')):
            raise ValueError('Unexpected test route')
        url = (SUPPLIER if route.startswith('/control/') else ORIGIN) + route
        method, data = body.get('method', 'GET'), body.get('data')
    headers = {'Origin': ORIGIN, 'Content-Type': 'application/json'}
    if body.get('operation_id'):
        headers['Idempotency-Key'] = body['operation_id']
    request = urllib.request.Request(url, method=method, headers=headers,
        data=json.dumps(data).encode() if data is not None else None)
    try:
        response = opener.open(request, timeout=8)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        if action == 'stream':
            ending = 'closed'
            try:
                raw = response.read(8192)
            except http.client.IncompleteRead as error:
                raw, ending = error.partial, 'incomplete'
            except (TimeoutError, ConnectionError):
                raw, ending = b'', 'read_failed'
            result = {'ending': ending, 'bytes_received': len(raw),
                      'status_events': raw.count(b'event: status')}
        else:
            raw = response.read(1024 * 1024)
            try:
                result = json.loads(raw) if raw else None
            except ValueError:
                result = {'body_kind': 'non_json'}
        status = response.status
    jar.save(ignore_discard=True, ignore_expires=True)
    os.chmod(path, 0o600)
    if action == 'login':
        result = {'authenticated': status == 200}
    return {'status': status, 'data': result}


if __name__ == '__main__':
    try:
        print(json.dumps(main(json.load(sys.stdin)), ensure_ascii=False))
    except Exception:  # noqa: BLE001 - never echo cookie or supplier content on failure
        print('Synthetic application client failed', file=sys.stderr)
        raise SystemExit(1) from None
