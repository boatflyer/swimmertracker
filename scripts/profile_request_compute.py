"""Profile representative request compute on an isolated private SQLite backup."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import statistics
import sys
import tempfile
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark_individual_times as benchmark

p=argparse.ArgumentParser()
p.add_argument('--database', type=Path, required=True)
p.add_argument('--account-id', type=int, required=True)
p.add_argument('--club', required=True)
p.add_argument('--runs', type=int, default=5)
p.add_argument('--output', type=Path, required=True)
p.add_argument('--only', nargs='+', help='Run only named requests from the audit')
a=p.parse_args()
source=benchmark.fingerprint()
current=None

def instrument(label, fn, unique=False):
    def wrapped(*args, **kwargs):
        if current is None:
            return fn(*args, **kwargs)
        stage=current.setdefault(label, {'ms':0.0,'calls':0,'rows':0,'keys':set()})
        if unique:
            stage['keys'].add((args[0], args[1], tuple(args[2])))
        start=time.perf_counter()
        try:
            result=fn(*args, **kwargs)
        finally:
            stage['ms']+=(time.perf_counter()-start)*1000
            stage['calls']+=1
        if isinstance(result,list):
            stage['rows']+=len(result)
        return result
    return wrapped

def patch(module, name, label=None, unique=False):
    setattr(module,name,instrument(label or name,getattr(module,name),unique))

def summary(values):
    return {'median':statistics.median(values),'range':[min(values),max(values)]}

with tempfile.TemporaryDirectory(prefix='swimresults-compute-audit-') as temp:
    snapshot=Path(temp)/'snapshot.sqlite'
    with sqlite3.connect(a.database.resolve().as_uri()+'?mode=ro',uri=True) as source_db:
        with sqlite3.connect(snapshot) as copy:
            source_db.backup(copy)
    snapshot.chmod(0o600)
    args=SimpleNamespace(database=str(snapshot),club=a.club,account_id=a.account_id)
    app,client=benchmark.application(args)
    from swimresults.platform import database
    from swimresults.platform.database import connect_results_db
    from swimresults.results.groups import service as groups
    from swimresults.results.groups import options as group_options
    from swimresults.results.relays import service as relays
    from swimresults.results.exports import service as exports
    from swimresults.meets import service as meets
    from swimresults.meets import web as meets_web
    from swimresults.meets import application as meet_app
    from swimresults.clubs.dashboard import web as dashboard_web
    from swimresults.api import query_service

    patch(database,'install_club_namespace','namespace')
    app.config['CONNECT_RESULTS_DB']=instrument('connection',app.config['CONNECT_RESULTS_DB'])
    for mod,prefix in ((groups,'groups'),(relays,'relays'),(exports,'exports')):
        patch(mod,'group_metadata',prefix+'.group_metadata',True)
    patch(group_options,'fetch_spreadsheet_season_courses','groups.season_courses')
    patch(groups,'standards_age_for_contexts','groups.standards_age',True)
    for name in ('fetch_spreadsheet_rows','fetch_previous_best_rows','fetch_spreadsheet_roster_rows',
                 'fetch_spreadsheet_planned_meets','fetch_spreadsheet_planned_entries'):
        patch(groups,name,'groups.'+name)
    patch(exports,'load_group_times_data','exports.group_load')
    patch(exports,'project_group_times_payload','exports.group_projection')
    patch(relays,'fetch_relay_rows','relays.repository')
    patch(relays,'_medley_lineups','relays.solver')
    patch(meet_app,'build_meet_entry_sheet','meet.entry_sheet')
    for name in ('list_meet_entry_swimmers','list_planned_meet_entries','list_linked_meet_participation','fetch_planned_meet'):
        patch(meets,name,'meet.'+name)
    patch(meets_web,'meet_deletion_summary','meet.deletion_summary')
    patch(dashboard_web,'fetch_dashboard_snapshot','dashboard.snapshot')
    patch(query_service,'serialize_query_result','api.masking')
    app.json.loads=instrument('json.decode',app.json.loads)
    app.json.dumps=instrument('json.encode',app.json.dumps)
    with connect_results_db(snapshot,club_slug=a.club) as db:
        season,course,count=db.execute("SELECT season_id,event_course,COUNT(*) FROM results WHERE origin='official' AND season_id IS NOT NULL AND event_course IN ('Y','L') GROUP BY season_id,event_course ORDER BY COUNT(*) DESC LIMIT 1").fetchone()
        meet=db.execute('SELECT m.planned_meet_id,m.public_id,COUNT(l.imported_meet_id) AS links FROM planned_meets m LEFT JOIN planned_meet_result_links l USING(planned_meet_id) GROUP BY m.planned_meet_id ORDER BY links DESC LIMIT 1').fetchone()
        counts={table:db.execute('SELECT COUNT(*) FROM main.'+table).fetchone()[0] for table in ('clubs','club_athletes','result_facts','result_sources','result_grants','rosters','roster_members','club_meets','meet_source_links')}
    db.close()
    prefix=f'/club/{a.club}'
    jobs=[('dashboard',prefix+'/api/v1/reports/dashboard',None),
          ('group_options',prefix+'/api/v1/reports/group-times/options',None),
          ('group_results',prefix+f'/api/v1/reports/group-times?season={season}:{course}&gender=M&age_group=15-16',None),
          ('relays',prefix+'/api/v1/reports/relays?course=Y&gender=M&age_group=15-16&relay_type=200_medley',None),
          ('standards',prefix+'/api/v1/standards',None),
          ('meets',prefix+'/api/v1/meets?limit=100',None)]
    if meet:
        jobs.extend([('entry_sheet',prefix+f'/api/v1/meets/{meet[0]}/entry-sheet',None),
                     ('meet_page',prefix+f'/meets/{meet[1]}',None)])
    # Read-only export POST using the normal authenticated CSRF path.
    client.get(prefix+'/spreadsheet')
    with client.session_transaction() as session:
        csrf=session['csrf_token']
    jobs.append(('selected_export',prefix+'/spreadsheet/export/results/xlsx',
                 {'csrf_token':csrf,'season_id':str(season),'gender':'M','age_group':'15-16','course':course,'export_group':'M|15-16'}))
    report={'source_sha256':source,'runs':a.runs,'dataset':counts,'selected_season':season,
            'selected_course':course,'largest_season_result_rows':count,'meet_link_count':meet[2] if meet else None,
            'method':'Isolated Flask test client, warm standards, private SQLite backup; instrumented diagnostics, nested stages overlap; no browser/network claims','requests':{}}
    for label,url,form in jobs:
        if a.only and label not in a.only:
            continue
        def request():
            return client.post(url,data=form) if form else client.get(url)
        warm=request()
        samples=[]
        workbook_sheets = None
        if label == 'selected_export' and warm.status_code == 200:
            from io import BytesIO
            from zipfile import ZipFile
            from xml.etree import ElementTree
            with ZipFile(BytesIO(warm.data)) as archive:
                workbook = ElementTree.fromstring(archive.read('xl/workbook.xml'))
                workbook_sheets = len(workbook.find('{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheets'))
        expected=warm.json.get('data') if warm.is_json and warm.status_code==200 else None
        if warm.status_code != 200:
            report['requests'][label]={'status':warm.status_code}
            print(label,'status',warm.status_code,flush=True)
            continue
        for _ in range(a.runs):
            current={}
            start=time.perf_counter()
            response=request()
            elapsed=(time.perf_counter()-start)*1000
            stages=deepcopy(current)
            current=None
            assert response.status_code==200,(label,response.status_code)
            if expected is not None:
                assert response.json['data']==expected,label
            samples.append({'wall_ms':elapsed,'stages':stages,'bytes':len(response.data)})
        stage_names=set().union(*(sample['stages'] for sample in samples))
        stages={}
        for name in sorted(stage_names):
            vals=[sample['stages'].get(name,{'ms':0,'calls':0,'rows':0,'keys':set()}) for sample in samples]
            stages[name]={'ms':summary([v['ms'] for v in vals]),
                          'calls':summary([v['calls'] for v in vals]),
                          'rows':summary([v['rows'] for v in vals]),
                          'unique_inputs':summary([len(v['keys']) for v in vals])}
        report['requests'][label]={'status':200,'wall_ms':summary([v['wall_ms'] for v in samples]),
                                   'bytes':samples[0]['bytes'],'stages':stages}
        if workbook_sheets is not None:
            report['requests'][label]['workbook_sheets'] = workbook_sheets
        print(label,round(report['requests'][label]['wall_ms']['median'],2),'ms',flush=True)
    assert source==benchmark.fingerprint(),'App source changed during audit'
    a.output.write_text(json.dumps(report,indent=2))
