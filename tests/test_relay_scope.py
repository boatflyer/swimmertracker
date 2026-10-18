from datetime import date, timedelta
import re

import pytest

from swimresults.platform.database import connect_results_db
from swimresults.results.relays.service import build_relay_payload
from swimresults.shared.championship_calendar import contexts_for_age_groups
from swimresults.shared.season import current_course_season
from tests.test_cleanup_workflows import populated


def test_relay_api_uses_live_scope_championship_age_and_exact_current_roster(populated):
    from swimresults.imports.repository import upsert_identity_profile

    fixture, _, client = populated
    current = current_course_season(date.today())
    fixture._configure_roster(swimmer_ids=(1,2))
    context = contexts_for_age_groups(('15-16',),course='Y',cycle_year=current.end_year)[0]
    basis = date.fromisoformat(context.basis_date)
    birthday = basis.replace(year=basis.year-15)
    with connect_results_db(fixture.db_path,club_slug='fmc') as connection:
        connection.execute("UPDATE swimmers SET gender='F',swimmer_age=7,last_error=NULL WHERE swimmer_id IN (1,2)")
        for swimmer_id,birth in ((1,birthday),(2,birthday+timedelta(days=1))):
            upsert_identity_profile(connection,swimmer_id,first_name='Scope',last_name=str(swimmer_id),preferred_name='',birth_date=birth.isoformat(),updated_at='now')
        connection.execute("UPDATE coach_accounts SET scope_gender='F',scope_age_group='15-16' WHERE club_slug='fmc'")
    fixture._configure_roster(swimmer_ids=(1,2))
    url='/club/fmc/api/v1/reports/relays?course=Y&gender=M&age_group=11-12&relay_type=400_free'
    response=client.get(url)
    assert response.status_code==200 and 'no-store' in response.headers['Cache-Control']
    data=response.json['data']
    assert data['filters']['gender']=='F' and data['filters']['age_group']=='15-16'
    assert [(row['swimmer_id'],row['free'],row['group_age'],row['group_basis_date']) for row in data['available_swimmers']]==[(1,52.1,15,basis.isoformat())]
    assert data['optimal']['total_seconds'] is None
    assert 'birth_date' not in response.text and 'source_url' not in response.text
    with connect_results_db(fixture.db_path,club_slug='fmc') as connection:
        connection.execute("UPDATE coach_accounts SET scope_gender='M' WHERE club_slug='fmc'")
    assert client.get(url).json['data']['available_swimmers']==[]
    assert client.get('/api/v1/reports/relays?course=Y&gender=F&age_group=15-16&relay_type=400_free').status_code!=200
    with connect_results_db(fixture.db_path,club_slug='fmc') as connection:
        connection.execute("UPDATE coach_accounts SET scope_gender='F' WHERE club_slug='fmc'")
        connection.execute('DELETE FROM team_rosters WHERE season_id=? AND course_type=?',(current.season_id,current.course_type))
    assert client.get(url).json['data']['available_swimmers']==[]


def test_family_session_cannot_read_relay_candidates(populated):
    fixture,app,coach=populated
    token=fixture._csrf_token(coach,'/club/fmc/share-links')
    created=coach.post('/club/fmc/share-links',data={
        'csrf_token':token,'label':'Relay denial','expires_hours':'24',
        'share_scope':'spreadsheet_all','allowed_season_id':'29',
    },follow_redirects=True)
    assert created.status_code==200
    path=re.search(r'/club/fmc/share/access/[A-Za-z0-9_-]+',created.text).group(0)
    parent=app.test_client()
    assert parent.get(path).status_code==302
    response=parent.get('/club/fmc/api/v1/reports/relays?course=Y&gender=F&age_group=15-16&relay_type=400_free')
    assert response.status_code==403


@pytest.mark.parametrize('history_policy',['none','existing'])
def test_relay_transfer_visibility_uses_grants_without_origin_paths(populated,history_policy):
    from swimresults.athletes.transfers.service import transfer_athlete
    from swimresults.platform.club_namespace import install_club_namespace
    from tests.test_shared_athletes import prepare_destination

    fixture,_,_=populated
    values=prepare_destination(fixture)
    values['history_policy']=history_policy
    current=current_course_season(date.today())
    with connect_results_db(fixture.db_path,club_slug='fmc') as connection:
        moved=transfer_athlete(connection,values,actor='system-owner')
        install_club_namespace(connection,'rise',include_results_tables=True,include_hy3_tables=True)
        connection.execute('UPDATE team_rosters SET season_id=?,course_type=? WHERE team_roster_id=?',(current.season_id,current.course_type,values['roster_id']))
        payload=build_relay_payload(connection,gender='F',age_group='15-16',relay_type='400_free',course='Y')
        if history_policy=='none':
            assert payload['available_swimmers']==[]
        else:
            assert [(row['swimmer_id'],row['free'],row['back']) for row in payload['available_swimmers']]==[(moved['swimmer_id'],52.1,57.1)]
            assert [(leg['swimmer_id'],leg['time_seconds'],leg['meet_name']) for leg in payload['optimal']['legs']][:1]==[(moved['swimmer_id'],52.1,'Spring Invite')]
        assert 'https://' not in str(payload) and 'transfer://' not in str(payload)
        connection.execute('DELETE FROM result_grants')
        assert build_relay_payload(connection,gender='F',age_group='15-16',relay_type='400_free',course='Y')['available_swimmers']==[]
