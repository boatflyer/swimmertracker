from bs4 import BeautifulSoup
import sqlite3
from tests.test_cleanup_workflows import populated


def test_global_login_authenticates_then_selects_a_matching_club(populated):
    fixture,app,client=populated
    client=app.test_client()
    page=client.get('/login')
    assert page.status_code==200
    page_soup=BeautifulSoup(page.data,'html.parser')
    csrf=page_soup.select_one('meta[name="swimresults-csrf-token"]')['content']
    assert page_soup.select_one('input[name="email"]') is not None
    assert page_soup.select_one('input[name="password"]') is not None
    assert client.post('/login',data={'email':'example@example.com'}).status_code==400
    choices=client.post('/login',data={'csrf_token':csrf,'email':'example@example.com','password':'1234'})
    assert choices.status_code==200
    assert b'Choose an account' in choices.data
    with client.session_transaction() as session:
        assert session.get('auth_role') is None

    choice_soup=BeautifulSoup(choices.data,'html.parser')
    fmc_form=next(form for form in choice_soup.select('form') if 'FMC Swim' in form.get_text())
    selected=client.post('/login',data={
        'csrf_token':fmc_form.select_one('input[name="csrf_token"]')['value'],
        'account_id':fmc_form.select_one('input[name="account_id"]')['value'],
    })
    assert selected.status_code==302 and selected.location == '/club/fmc/'
    with client.session_transaction() as session:
        assert session.get('auth_role') == 'coach'

    retired=app.test_client().get('/club/fmc/login',follow_redirects=False)
    assert retired.status_code==302 and retired.location.startswith('/login?')

    connection=sqlite3.connect(fixture.db_path)
    connection.execute("DELETE FROM coach_accounts WHERE email='example@example.com' AND club_slug='rise'")
    connection.commit();connection.close()
    direct_client=app.test_client()
    direct_page=direct_client.get('/login')
    direct_csrf=BeautifulSoup(direct_page.data,'html.parser').select_one('input[name="csrf_token"]')['value']
    direct=direct_client.post('/login',data={'csrf_token':direct_csrf,'email':'example@example.com','password':'1234'})
    assert direct.status_code==302 and direct.location == '/club/fmc/'

    signup_page = client.get('/signup')
    assert b'Select your club to register' in signup_page.data
    signup_soup = BeautifulSoup(signup_page.data, 'html.parser')
    assert signup_soup.find('input', {'type': 'search', 'x-model.debounce.120ms': 'search'}) is not None
    assert [row['data-club-name'] for row in signup_soup.select('tr[data-club-name]')] == [
        'FMC Swim', 'Rise Aquatic Club'
    ]
    assert len(signup_soup.select('.club-directory-table a[aria-label^="Register for"]')) == 2
