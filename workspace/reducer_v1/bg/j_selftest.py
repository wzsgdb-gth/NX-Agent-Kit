"""Read-only live bridge checks. Run with the desktop Python, not run_journal."""
import json
import os
import socket
import time
from pathlib import Path


def call(method, params):
    path = Path(os.environ['LOCALAPPDATA']) / 'nx-mcp' / 'bridge.json'
    desc = json.loads(path.read_text(encoding='utf-8'))
    request = dict(jsonrpc='2.0', protocol_version=1, id='selftest',
                   token=desc['token'], method=method, params=params)
    with socket.create_connection((desc['host'], desc['port']), 8) as sock:
        sock.settimeout(15)
        sock.sendall((json.dumps(request) + '\n').encode('utf-8'))
        data = b''
        while not data.endswith(b'\n'):
            chunk = sock.recv(65536)
            if not chunk:
                raise RuntimeError('Bridge closed without a complete response')
            data += chunk
    response = json.loads(data)
    if not response.get('ok'):
        raise RuntimeError(str(response.get('error')))
    result = response['result']
    if isinstance(result, dict) and result.get('ok') is False:
        raise RuntimeError(str(result))
    return result


def main():
    rows = []
    def check(method, params):
        try:
            result = call(method, params)
            rows.append(dict(method=method, status='PASS', result=result))
            return result
        except Exception as error:
            rows.append(dict(method=method, status='FAIL', error=str(error)))
    check('nx_status', {})
    check('nx_capabilities', {})
    check('nx_list_attributes', {})
    bodies = check('nx_list_bodies', {})
    check('nx_list_features', {})
    check('nx_tree', {})
    def body_id(value):
        if isinstance(value, dict):
            if value.get('kind') == 'body' and value.get('id'):
                return value['id']
            for child in value.values():
                found = body_id(child)
                if found:
                    return found
        if isinstance(value, list):
            for child in value:
                found = body_id(child)
                if found:
                    return found
    target = body_id(bodies)
    for method in ('nx_list_faces', 'nx_list_edges'):
        if target:
            check(method, dict(body_id=target))
        else:
            rows.append(dict(method=method, status='SKIP', reason='No current body'))
    image = Path(__file__).parent / ('observation_%d.png' % time.time())
    check('nx_screenshot', dict(path=str(image)))
    output = Path(__file__).with_name('selftest_%d.json' % time.time())
    output.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
    for row in rows:
        print(row['status'], row['method'], row.get('error', row.get('reason', '')))
    print(output)
    return 1 if any(row['status'] == 'FAIL' for row in rows) else 0


if __name__ == '__main__':
    raise SystemExit(main())
