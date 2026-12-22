"""Bounded private stdin/stdout bridge; never exposes a public network endpoint."""
import base64
import json
import os
import resource
import sys
from bca import MAX_BYTES, StatementError, parse_statement, reviewed_selection


def main():
    resource.setrlimit(resource.RLIMIT_CPU, (45, 45))
    resource.setrlimit(resource.RLIMIT_AS, (768 * 1024 * 1024, 768 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_FSIZE, (32 * 1024 * 1024, 32 * 1024 * 1024))
    os.environ['OMP_THREAD_LIMIT'] = '1'
    raw = sys.stdin.buffer.read(15 * 1024 * 1024 + 1)
    if len(raw) > 15 * 1024 * 1024:
        raise StatementError('Parser request budget exceeded')
    request = json.loads(raw)
    content = base64.b64decode(request['content_base64'], validate=True)
    if len(content) > MAX_BYTES:
        raise StatementError('Statement file budget exceeded')
    statement = parse_statement(content, request['format'], request['context'])
    if 'selected_ids' in request:
        statement['selected_rows'] = reviewed_selection(statement, request['selected_ids'], request.get('confirmed_ocr_ids', []))
    result = json.dumps(statement, default=str, ensure_ascii=False)
    if len(result.encode()) > 8 * 1024 * 1024:
        raise StatementError('Parser result budget exceeded; use a smaller statement period')
    sys.stdout.write(result)


if __name__ == '__main__':
    try:
        main()
    except (StatementError, ValueError, KeyError, TypeError, MemoryError):
        # Private file text and native parser tracebacks are never copied to public logs.
        sys.stdout.write(json.dumps({'error': 'Statement parsing requires review. Check the format, period, number locale, account identity and balances.'}))
        raise SystemExit(2)
