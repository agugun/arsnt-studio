"""Strict loopback-only JSON client for ARSNT Core's local ReviewApp API."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlparse


class ReviewClientError(RuntimeError):
    """refused: Core answered and said no, so nothing was written. False: no answer (a lost connection, a timeout,
    an unreadable reply), so a write may or may not have happened (#69)."""

    def __init__(self, message: str, *, refused: bool = False):
        super().__init__(message)
        self.refused = refused


class ReviewClient:
    """Talks strictly to Core's 127.0.0.1 ReviewApp server using its per-session token."""

    def __init__(self, base_url: str, token: str, *, timeout: float = 15.0):
        parsed = urlparse(base_url)
        if parsed.scheme != 'http' or parsed.hostname != '127.0.0.1' or not parsed.port:
            raise ValueError('ReviewClient only allows http://127.0.0.1:<port> loopback URLs.')
        if not token:
            raise ValueError('Review session token is required.')
        self.base_url = f'http://127.0.0.1:{parsed.port}'
        self.port = parsed.port
        self._token = token
        self.timeout = timeout

    @classmethod
    def from_workbench_url(cls, url: str, *, timeout: float = 15.0) -> tuple['ReviewClient', int]:
        parsed = urlparse(url)
        if parsed.scheme != 'http' or parsed.hostname != '127.0.0.1' or not parsed.port:
            raise ValueError('Unsupported workbench URL; expected http://127.0.0.1:<port>.')
        frag = parse_qs(parsed.fragment)
        token = (frag.get('token') or [''])[0]
        q = parse_qs(parsed.query)
        version_id = int((q.get('version_id') or ['0'])[0])
        return cls(f'http://127.0.0.1:{parsed.port}', token, timeout=timeout), version_id

    def _request(self, method: str, path: str, payload: dict | None = None, *, auth: bool = False) -> dict:
        headers = {'Accept': 'application/json'}
        data = None
        if payload is not None:
            data = json.dumps(payload).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        if auth:
            headers['X-Review-Token'] = self._token
        req = urllib.request.Request(f'{self.base_url}{path}', data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode('utf-8', errors='replace')
            try:
                err = json.loads(raw)
                msg = err.get('message') or raw
                refused = isinstance(err, dict) and err.get('ok') is False       # Core's own answer
            except ValueError:
                msg, refused = raw or f'HTTP {exc.code}', False
            raise ReviewClientError(msg, refused=refused) from None
        except (OSError, ValueError) as exc:
            raise ReviewClientError(str(exc)) from None
        if not isinstance(body, dict) or not body.get('ok'):
            if isinstance(body, dict) and body.get('ok') is False:
                raise ReviewClientError(str(body.get('message')), refused=True)
            raise ReviewClientError('Invalid Core response')
        return body

    def meta(self, version_id: int) -> dict:
        return self._request('GET', f'/api/meta?version_id={int(version_id)}')

    def view(self, spec: dict) -> dict:
        return self._request('POST', '/api/view', {'spec': spec})

    def locate(self, spec: dict, role: str, point: dict) -> dict:
        return self._request('POST', '/api/locate', {'spec': spec, 'role': role, 'point': point})

    def comments(self, version_id: int) -> dict:
        return self._request('GET', f'/api/comments?version_id={int(version_id)}')

    def diff(self, version_id: int, base: int | None = None) -> dict:
        q = f'?version_id={int(version_id)}' + (f'&base={int(base)}' if base else '')
        return self._request('GET', f'/api/diff{q}')

    def add_comment(self, version_id: int, comment: str, *, anchor: dict | None = None,
                    view: dict | None = None, severity: str = 'change') -> dict:
        return self._request('POST', '/api/comments', {
            'version_id': int(version_id),
            'comment': comment,
            'anchor': anchor or {},
            'view': view,
            'severity': severity,
        }, auth=True)

    def reply(self, feedback_id: int, body: str) -> dict:
        return self._request('POST', '/api/messages', {
            'feedback_id': int(feedback_id),
            'body': body,
        }, auth=True)

    def decide(self, version_id: int, action: str, confirm: str, comment: str = '', *,
               qc_report_file_id: int | None = None, qc_ready_at: str | None = None,
               justifications: dict[str, str] | None = None) -> dict:
        """qc_report_file_id and qc_ready_at: the QC report and submission the engineer was shown. Core refuses the
        decision, recording nothing, if the version has another one now (#69, Core #336). An older Core, which
        doesn't send them in its decision state, gets neither."""
        body = {'version_id': int(version_id), 'action': action, 'confirm': confirm, 'comment': comment}
        if qc_report_file_id is not None:
            body['qc_report_file_id'] = int(qc_report_file_id)
        if qc_ready_at:
            body['qc_ready_at'] = qc_ready_at
        if justifications:                       # by Core's finding id (agugun/arsnt#815)
            body['justifications'] = justifications
        return self._request('POST', '/api/decide', body, auth=True)
