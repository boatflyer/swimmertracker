from bs4 import BeautifulSoup
from infra.database import connect_results_db
from tests.test_cleanup_workflows import populated


def test_global_email_entry_selects_accounts_without_authenticating(populated):
    fixture,app,client=populated
    client=app.test_client()
    page=client.get('/login')
    assert page.status_code==200
    csrf=BeautifulSoup(page.data,'html.parser').select_one('meta[name="swimresults-csrf-token"]')['content']
    assert client.post('/login',data={'email':'example@example.com'}).status_code==400
    choices=client.post('/login',data={'csrf_token':csrf,'email':'example@example.com'})
    assert choices.status_code==200
    assert b'Choose your account' in choices.data
    with client.session_transaction() as session:
        assert session.get('auth_role') is None
    connection=connect_results_db(fixture.db_path,club_slug='fmc')
    connection.execute("DELETE FROM coach_accounts WHERE email='example@example.com' AND club_slug='rise'");connection.commit();connection.close()
    selected=client.post('/login',data={'csrf_token':csrf,'email':'example@example.com'})
    assert selected.status_code==302 and '/club/fmc/login?' in selected.location
    assert b'Select your club to register' in client.get('/signup').data
