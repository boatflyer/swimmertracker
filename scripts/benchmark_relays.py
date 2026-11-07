"""Compare complete relay requests and uncached interactive readiness on a private backup."""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import ExitStack
from functools import wraps
import hashlib
import json
import os
from pathlib import Path
import platform
import sqlite3
import statistics
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

from benchmark_individual_times import application


def summary(values):
    return {"median": statistics.median(values), "range": [min(values), max(values)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--club', required=True)
    parser.add_argument('--account-id', type=int, required=True)
    parser.add_argument('--runs', type=int, default=10)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--expected', type=Path)
    parser.add_argument('--save-expected', type=Path)
    parser.add_argument('--browser', action='store_true')
    args = parser.parse_args()
    if args.runs < 1:
        parser.error('--runs must be positive')
    from swimresults.shared.paths import PROJECT_ROOT

    def fingerprint():
        digest = hashlib.sha256()
        for folder in ('src', 'static', 'templates', 'migrations'):
            for path in sorted((PROJECT_ROOT / folder).rglob('*')):
                if path.is_file() and '__pycache__' not in path.parts:
                    digest.update(str(path.relative_to(PROJECT_ROOT)).encode())
                    digest.update(path.read_bytes())
        return digest.hexdigest()

    source = fingerprint()
    expected = json.loads(args.expected.read_text()) if args.expected else {}
    report = {'source_sha256':source, 'database_sha256':hashlib.sha256(args.database.read_bytes()).hexdigest(),
              'host':platform.platform(), 'python':platform.python_version(), 'runs':args.runs, 'plans':[]}
    with tempfile.TemporaryDirectory(prefix='swimresults-relay-benchmark-') as temporary:
        snapshot = Path(temporary) / 'snapshot.sqlite'
        with sqlite3.connect(args.database.resolve().as_uri()+'?mode=ro',uri=True) as original:
            with sqlite3.connect(snapshot) as backup:
                original.backup(backup)
        snapshot.chmod(0o600)
        app, client = application(SimpleNamespace(database=str(snapshot), club=args.club, account_id=args.account_id))
        from swimresults.results.relays import service
        prefix = f'/club/{args.club}'
        url = prefix+'/api/v1/reports/relays?course=Y&gender=M&age_group=15-16&relay_type=200_medley'
        current = None
        captured = []

        def instrument(original, label, trace=False):
            @wraps(original)
            def wrapped(*values, **kwargs):
                if trace:
                    values[0].set_trace_callback(captured.append)
                started = time.perf_counter()
                try:
                    result = original(*values, **kwargs)
                finally:
                    if trace:
                        values[0].set_trace_callback(None)
                if current is not None:
                    current[label+'.ms'] += (time.perf_counter()-started)*1000
                    current[label+'.calls'] += 1
                    if isinstance(result,list):
                        current[label+'.rows'] += len(result)
                return result
            return wrapped

        with ExitStack() as stack:
            for name,label in (('fetch_relay_rows','repository'),('_medley_lineups','solver')):
                stack.enter_context(patch.object(service,name,instrument(getattr(service,name),label, name=='fetch_relay_rows')))
            response = client.get(url)
            assert response.status_code==200
            data = response.json['data']
            if 'payload' in expected:
                assert data==expected['payload'], 'Complete relay payload changed'
            else:
                expected['payload']=data
            samples=[]
            for _ in range(args.runs):
                current=defaultdict(float)
                started=time.perf_counter()
                response=client.get(url)
                current['handler.ms']=(time.perf_counter()-started)*1000
                samples.append(dict(current));current=None
                assert response.status_code==200 and response.json['data']==data
                assert 'no-store' in response.headers.get('Cache-Control','')
        report['requests']={'samples':samples,'summary':{k:summary([s.get(k,0) for s in samples]) for k in sorted(set().union(*samples))},
                            'payload_sha256':hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest(),
                            'available_swimmers':len(data['available_swimmers'])}
        print('request',report['requests']['summary'],flush=True)
        from swimresults.platform.database import connect_results_db
        with connect_results_db(snapshot,club_slug=args.club) as connection:
            report['dataset']={table:connection.execute('SELECT COUNT(*) FROM main.'+table).fetchone()[0]
                               for table in ('clubs','club_athletes','result_facts','result_sources','result_grants','rosters','roster_members')}
            statements=list(dict.fromkeys(s for s in captured if s.lstrip().upper().startswith(('SELECT','WITH'))))
            for statement in statements:
                report['plans'].append({'statement_sha256':hashlib.sha256(statement.encode()).hexdigest(),
                                       'details':[r[3] for r in connection.execute('EXPLAIN QUERY PLAN '+statement)]})
                if 'WITH selected_results AS MATERIALIZED' in statement:
                    ctes=statement[:statement.rindex('SELECT * FROM ranked WHERE')]
                    report['candidate_counts']=dict(zip(('selected_results','manual_values','active_manual','performances','winners'),
                        connection.execute(ctes+'''SELECT (SELECT COUNT(*) FROM selected_results),
                          (SELECT COUNT(*) FROM ranked_manual),(SELECT COUNT(*) FROM active_manual),
                          (SELECT COUNT(*) FROM performances),(SELECT COUNT(*) FROM ranked WHERE performance_rank=1)''').fetchone()))
        connection.close()
        if args.browser:
            from playwright.sync_api import sync_playwright
            from waitress import create_server
            server=create_server(app,host='127.0.0.1',port=0,threads=8)
            thread=threading.Thread(target=server.run,daemon=True);thread.start()
            origin=f'http://127.0.0.1:{server.effective_port}'
            report['browser']={'settings':{'width':1440,'height':1000,'latency_ms':50,'cpu_rate':1},'samples':[]}
            try:
                with sync_playwright() as playwright:
                    browser=playwright.chromium.launch();report['browser']['version']=browser.version
                    context=browser.new_context(viewport={'width':1440,'height':1000},service_workers='block')
                    context.add_cookies([{'name':'session','value':client.get_cookie('session').value,'url':origin}])
                    page=context.new_page();errors=[];reads=[]
                    page.on('pageerror',lambda error:errors.append(str(error)))
                    page.on('requestfailed',lambda request:errors.append(request.failure))
                    page.on('response',lambda response:reads.append(response) if '/api/v1/' in response.url else None)
                    page.add_init_script('''window.relayCsp=[];addEventListener('securitypolicyviolation',e=>relayCsp.push(e.violatedDirective));
                      localStorage.setItem('swimresults.relaySelections:'+location.pathname.split('/relays')[0],
                        JSON.stringify({course:'Y',gender:'M',ageGroup:'15-16',relayType:'200_medley'}));''')
                    cdp=context.new_cdp_session(page);cdp.send('Network.enable');cdp.send('Network.setCacheDisabled',{'cacheDisabled':True})
                    cdp.send('Network.emulateNetworkConditions',{'offline':False,'latency':50,'downloadThroughput':-1,'uploadThroughput':-1})
                    cdp.send('Emulation.setCPUThrottlingRate',{'rate':1})

                    def ready():
                        page.wait_for_function("(()=>{const a=Alpine.$data(document.querySelector('[x-data=relayApp]'));return !a.loading&&!!a.card})()")
                        return page.evaluate('''()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>{
                          const app=Alpine.$data(document.querySelector('[x-data=relayApp]'));
                          resolve({ready_ms:performance.now(),payload:app.card.payload,csp:relayCsp,
                            rendered:document.querySelector('.relay-card').outerHTML,
                            requests:performance.getEntriesByType('resource').filter(e=>e.name.includes('/api/v1/'))
                              .map(e=>({path:new URL(e.name).pathname,start:e.startTime,end:e.responseEnd}))});})))''')

                    for index in range(args.runs+1):
                        reads.clear();cdp.send('Network.clearBrowserCache')
                        page.goto(origin+prefix+'/relays',wait_until='domcontentloaded')
                        state=ready();assert state.pop('payload')==expected['payload']
                        content_hash=hashlib.sha256(state.pop('rendered').encode()).hexdigest()
                        if 'rendered_sha256' in expected:assert content_hash==expected['rendered_sha256']
                        else:expected['rendered_sha256']=content_hash
                        started=page.evaluate('performance.now()')
                        page.locator('.detail-toolbar select').nth(3).select_option('400_medley')
                        page.wait_for_function("Alpine.$data(document.querySelector('[x-data=relayApp]')).card?.key==='400_medley'")
                        interactive=ready();interactive_payload=interactive.pop('payload');interactive.pop('rendered')
                        if 'interactive_payload' in expected:assert interactive_payload==expected['interactive_payload']
                        else:expected['interactive_payload']=interactive_payload
                        state['interactive_ms']=interactive['ready_ms']-started
                        assert not errors and not state['csp'] and not interactive['csp']
                        paths=sorted(response.url.split('/api/v1/')[-1] for response in reads)
                        assert len([path for path in paths if path.startswith('reports/relays?')])==2
                        if 'api_request_paths' in expected:assert paths==expected['api_request_paths']
                        else:expected['api_request_paths']=paths
                        for response in reads:
                            assert response.status==200 and 'no-store' in response.headers.get('cache-control','')
                        state['interactive_request_count']=len(reads)
                        if index:report['browser']['samples'].append(state)
                    report['browser']['rendered_sha256']=content_hash
                    for key in ('ready_ms','interactive_ms'):
                        report['browser'][key]=summary([s[key] for s in report['browser']['samples']])
                    print('browser',report['browser']['ready_ms'],report['browser']['interactive_ms'],flush=True)
                    browser.close()
            finally:
                server.close();thread.join(timeout=5)
    assert fingerprint()==source,'Source changed during measurement'
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    if args.save_expected:
        with os.fdopen(os.open(args.save_expected,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as stream:
            json.dump(expected,stream)


if __name__=='__main__':
    main()
