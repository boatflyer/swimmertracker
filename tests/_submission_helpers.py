"""Exercise the same API sequence as the browser, with explicit worker steps."""
from uuid import uuid4
from pathlib import Path
from bs4 import BeautifulSoup

from imports.worker import process_next

BASE='/club/fmc/api/v1/meet-results/submissions'


def drain(client):
    while process_next(client.application.config['RESULTS_DB_PATH']):
        pass


def upload_review(client, *, data, content_type=None, follow_redirects=False):
    data=dict(data)
    data['files']=data.pop('hy3_files', [])
    response=client.post(BASE,data=data,headers={'Idempotency-Key':uuid4().hex})
    if response.status_code!=202:
        return response
    drain(client)
    return client.get(response.json['data']['location'],follow_redirects=True)


def confirm_review(client, *, data, follow_redirects=False):
    filenames=data.getlist('filenames') if hasattr(data,'getlist') else data.get('filenames',[])
    if isinstance(filenames,str):filenames=[filenames]
    jobs=client.get(BASE+'?limit=100').json['data']['submissions']
    ids=[]
    for index,filename in enumerate(filenames):
        job=next(j for j in jobs if j['filename']==filename)
        review=client.get(f'{BASE}/{job["id"]}/review')
        planned=str(data.get(f'planned_meet_id_{index}',''))
        command={'mode':data.get(f'mode_{index}',''),'create_meet':planned=='new',
                 'planned_meet_id':int(planned) if planned.isdigit() else None,
                 'decisions':{k[len(f'decision_{index}_'):]:v for k,v in data.items() if k.startswith(f'decision_{index}_')}}
        response=client.post(f'{BASE}/{job["id"]}/confirm',json=command,
                            headers={'X-CSRF-Token':data.get('csrf_token',''),'Idempotency-Key':uuid4().hex,'If-Match':review.headers['ETag']})
        if response.status_code!=202:return response
        ids.append(job['id'])
    drain(client)
    return client.get('/club/fmc/upload/jobs?ids='+','.join(map(str,ids)),follow_redirects=follow_redirects)


def reprocess_submission(client, filename, token):
    item=next(j for j in client.get(BASE+'?limit=100').json['data']['submissions'] if j['filename']==filename)
    response=client.post(f'{BASE}/{item["id"]}/reprocess',json={},headers={'X-CSRF-Token':token,'Idempotency-Key':uuid4().hex})
    assert response.status_code==202,response.json
    drain(client)


def save_meet_form(client, *, data, meet_id=None, follow_redirects=False):
    data=dict(data)
    token=data.pop('csrf_token','')
    url='/club/fmc/api/v1/meets'+(f'/{meet_id}' if meet_id else '')
    headers={'X-CSRF-Token':token,'Idempotency-Key':uuid4().hex}
    if meet_id:
        headers['If-Match']=client.get(url).headers['ETag']
    response=client.open(url,method='PATCH' if meet_id else 'POST',json=data,headers=headers)
    if follow_redirects and response.status_code in (200,201):
        return client.get(f'/club/fmc/meets/{response.json["data"]["id"]}')
    return response
