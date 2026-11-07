"""Compare API response passes on an isolated database and frozen source trees."""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def summary(samples):
    return {'median_ms': statistics.median(samples), 'range_ms': [min(samples), max(samples)]}


def worker(args):
    sys.path[:0] = [str(args.source / 'src'), str(args.source / 'scripts')]
    from benchmark_individual_times import application, fingerprint
    from swimresults.api import dispatcher, query_serialization, query_service

    app, client = application(SimpleNamespace(database=args.database, club=args.club, account_id=args.account_id))
    prefix = f'/club/{args.club}/api/v1'
    cases = {
        'standards_200': (prefix + '/standards', {}),
        'standards_304': (prefix + '/standards', {'If-None-Match': client.get(prefix + '/standards').headers['ETag']}),
        'group': (prefix + '/reports/group-times?season_id=29&gender=M&age_group=15-16&course=Y', {}),
        'small': (prefix + '/meets?limit=1', {}),
    }
    report = {'source_sha256': fingerprint(), 'requests': {}}
    for name, (url, headers) in cases.items():
        warm = client.get(url, headers=headers)
        def projection(response):
            if response.status_code == 304:
                assert not response.data
                return None
            body = response.json
            assert body['meta']['request_id'] == response.headers['X-Request-ID']
            body['meta'].pop('request_id')
            return body
        expected = projection(warm)
        contract_headers = {key: warm.headers.get(key) for key in ('Cache-Control', 'Vary', 'Content-Type')}
        samples = []
        for _ in range(args.runs):
            start = time.perf_counter()
            response = client.get(url, headers=headers)
            samples.append((time.perf_counter() - start) * 1000)
            assert response.status_code == warm.status_code
            assert projection(response) == expected
            assert {key: response.headers.get(key) for key in contract_headers} == contract_headers
        counts, stages = Counter(), Counter()
        def wrap(label, fn):
            def measured(*positional, **keywords):
                counts[label] += 1
                if label == 'row_count_nodes':
                    return fn(*positional, **keywords)
                if label == 'flask_encode' and positional and isinstance(positional[0], dict):
                    kind = ('standards_fragment_encode' if 'standards' in positional[0] else
                            'envelope_encode' if 'data' in positional[0] else
                            'meta_encode' if 'effective_scope' in positional[0] else None)
                    if kind:
                        counts[kind] += 1
                start = time.perf_counter()
                try:
                    return fn(*positional, **keywords)
                finally:
                    stages[label] += (time.perf_counter() - start) * 1000
            return measured
        with ExitStack() as stack:
            stack.enter_context(patch.dict(query_service.HANDLERS, {
                'standards.list': wrap('standards_source_projection', query_service.HANDLERS['standards.list']),
            }))
            for target, attr, label in (
                (app.response_class, 'get_json', 'response_decode'),
                (app.json, 'dumps', 'flask_encode'),
                (query_service, 'serialize_query_result', 'public_projection'),
                (dispatcher, 'success', 'success_body'),
            ):
                stack.enter_context(patch.object(target, attr, wrap(label, getattr(target, attr))))
            # The old dispatcher imports stdlib json directly for the ETag pass.
            if hasattr(dispatcher, 'json'):
                stack.enter_context(patch.object(dispatcher, 'json', SimpleNamespace(dumps=wrap('etag_encode', dispatcher.json.dumps))))
            stack.enter_context(patch.object(query_serialization, 'public_value', wrap('public_walk', query_serialization.public_value)))
            if hasattr(query_service, '_row_count'):
                stack.enter_context(patch.object(query_service, '_row_count', wrap('row_count_nodes', query_service._row_count)))
            instrumented = client.get(url, headers=headers)
        assert projection(instrumented) == expected
        report['requests'][name] = {
            **summary(samples), 'samples_ms': samples, 'status': warm.status_code,
            'uncompressed_bytes': len(warm.data), 'public_sha256': digest(expected),
            'contract_headers': contract_headers, 'counts': dict(counts), 'nested_stage_ms': dict(stages),
        }
    assert fingerprint() == report['source_sha256']
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--database', type=Path, required=True)
    p.add_argument('--before-source', type=Path)
    p.add_argument('--source', type=Path)
    p.add_argument('--club', default='fmc')
    p.add_argument('--account-id', type=int, default=6)
    p.add_argument('--runs', type=int, default=10)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    if args.source:
        report = worker(args)
    else:
        if not args.before_source:
            p.error('--before-source is required for alternating measurements')
        with tempfile.TemporaryDirectory(prefix='swimresults-api-passes-') as temporary:
            snapshot = Path(temporary) / 'snapshot.sqlite'
            with sqlite3.connect(args.database.resolve().as_uri() + '?mode=ro', uri=True) as source, sqlite3.connect(snapshot) as target:
                source.backup(target)
            snapshot.chmod(0o600)
            blocks = []
            for condition in ('before', 'after', 'before', 'after'):
                output = Path(temporary) / 'worker.json'
                tree = args.before_source.resolve() if condition == 'before' else Path(__file__).resolve().parents[1]
                subprocess.run([sys.executable, str(Path(__file__).resolve()), '--source', str(tree),
                                '--database', str(snapshot), '--club', args.club, '--account-id', str(args.account_id),
                                '--runs', str(args.runs), '--output', str(output)], check=True, cwd=tree, env={**os.environ, 'PYTHONHASHSEED': '0'})
                blocks.append({'condition': condition, **json.loads(output.read_text())})
            report = {'method': 'Two alternating before/after blocks; warm Flask test client and source cache, no network/browser. Timings exclude instrumentation; nested diagnostic stages overlap.', 'blocks': blocks, 'summary': {}}
            args.output.write_text(json.dumps(report, indent=2) + '\n')
            for condition in ('before', 'after'):
                matching = [block for block in blocks if block['condition'] == condition]
                assert len({block['source_sha256'] for block in matching}) == 1
                report['summary'][condition] = {}
                for name in matching[0]['requests']:
                    values = [block['requests'][name] for block in matching]
                    assert len({v['public_sha256'] for v in values}) == 1, (condition, name, [v['public_sha256'] for v in values])
                    report['summary'][condition][name] = summary([sample for v in values for sample in v['samples_ms']])
            for name in blocks[0]['requests']:
                assert len({block['requests'][name]['public_sha256'] for block in blocks}) == 1
                assert all(block['requests'][name]['contract_headers'] == blocks[0]['requests'][name]['contract_headers'] for block in blocks)
    args.output.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
