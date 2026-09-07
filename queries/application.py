from shared.commands import CommandError
from shared.championship_calendar import contexts_for_age_groups
from shared.constants import AGE_GROUPS, PARENT_SHARE_SCOPE_SPREADSHEET_GROUP
from swimmers.service import fetch_swimmer_summaries, fetch_swimmer_detail
from spreadsheet.service import build_spreadsheet_payload
from spreadsheet.application import season_options, default_season_key, scoped_meet_payload
from relays.service import build_relay_payload
from standards.service import national_standards_payload

age_groups = AGE_GROUPS
parent_share_scope_spreadsheet_group = PARENT_SHARE_SCOPE_SPREADSHEET_GROUP

def swimmers(connection, arguments, access):
    gender = arguments.get('gender', '')
    selected_age_groups = tuple(dict.fromkeys(arguments.getlist('age_group')))
    parent_permissions = access.parent_permissions
    coach_scope = access.coach_scope
    if parent_permissions and parent_permissions.get('scope') == 'results_page':
        gender = parent_permissions.get('allowed_gender') or gender
        allowed_age_group = str(parent_permissions.get('allowed_age_group') or '')
        if allowed_age_group:
            selected_age_groups = (allowed_age_group,)
    if coach_scope:
        gender = str(coach_scope.get('allowed_gender') or '') or gender
        allowed_age_group = str(coach_scope.get('allowed_age_group') or '')
        if allowed_age_group:
            selected_age_groups = (allowed_age_group,)
    payload = fetch_swimmer_summaries(connection, search=arguments.get('search', ''), gender=gender, age_groups=selected_age_groups, age_contexts=contexts_for_age_groups(selected_age_groups), season_key=arguments.get('roster_key', ''))
    return {'swimmers': payload}

def swimmer_detail(connection, arguments, access):
    swimmer_id = int(arguments['swimmer_id'])
    detail_age_groups = tuple(dict.fromkeys(arguments.getlist('age_group')))
    parent_permissions = access.parent_permissions
    coach_scope = access.coach_scope
    if parent_permissions and parent_permissions.get('scope') == 'results_page':
        allowed_age_group = str(parent_permissions.get('allowed_age_group') or '')
        if allowed_age_group:
            detail_age_groups = (allowed_age_group,)
    if coach_scope:
        allowed_age_group = str(coach_scope.get('allowed_age_group') or '')
        if allowed_age_group:
            detail_age_groups = (allowed_age_group,)
    payload = fetch_swimmer_detail(connection, swimmer_id, event_search=arguments.get('event_search', ''), roster_key=arguments.get('roster_key', ''), season_key=arguments.get('season_key', ''), meet_ids=tuple(dict.fromkeys(arguments.getlist('meet_id', type=int))), pb_only=arguments.get('pb_only', '').lower() in {'1', 'true', 'yes', 'on'}, age_contexts=contexts_for_age_groups(detail_age_groups))
    if payload is None:
        raise CommandError('query_failed', 'Swimmer not found', 404)
    if parent_permissions and parent_permissions.get('scope') == 'results_page':
        swimmer = payload.get('swimmer') or {}
        allowed_gender = parent_permissions.get('allowed_gender') or ''
        allowed_age_group = parent_permissions.get('allowed_age_group') or ''
        if allowed_gender and swimmer.get('gender') != allowed_gender:
            raise CommandError('query_failed', 'Swimmer not found', 404)
        if allowed_age_group and allowed_age_group not in (swimmer.get('current_groups') or []):
            raise CommandError('query_failed', 'Swimmer not found', 404)
    if coach_scope:
        swimmer = payload.get('swimmer') or {}
        allowed_gender = str(coach_scope.get('allowed_gender') or '')
        allowed_age_group = str(coach_scope.get('allowed_age_group') or '')
        if allowed_gender and swimmer.get('gender') != allowed_gender:
            raise CommandError('query_failed', 'Swimmer not found', 404)
        if allowed_age_group and allowed_age_group not in (swimmer.get('current_groups') or []):
            raise CommandError('query_failed', 'Swimmer not found', 404)
    if 'history' in arguments.get('include', '').split(','):
        from swimmers.history import build_history_projection
        payload['history'] = build_history_projection(payload, event_name=arguments.get('event_name', ''), course=arguments.get('course', ''))
    payload['swimmer'].pop('standards_age', None)
    return payload

def spreadsheet_options(connection, arguments, access):
    parent_permissions = access.parent_permissions
    coach_scope = access.coach_scope
    options = season_options(connection)
    if parent_permissions and parent_permissions['scope'] == parent_share_scope_spreadsheet_group:
        options = season_options(connection, allowed_season_id=int(parent_permissions['allowed_season_id']))
        response = {'seasons': options, 'genders': [{'value': parent_permissions['allowed_gender'], 'label': 'Male' if parent_permissions['allowed_gender'] == 'M' else 'Female'}], 'age_groups': [parent_permissions['allowed_age_group']], 'default_season': default_season_key(options)}
    elif coach_scope:
        allowed_gender = str(coach_scope.get('allowed_gender') or '')
        allowed_age_group = str(coach_scope.get('allowed_age_group') or '')
        genders = [{'value': 'M', 'label': 'Male'}, {'value': 'F', 'label': 'Female'}]
        if allowed_gender in {'M', 'F'}:
            genders = [{'value': allowed_gender, 'label': 'Male' if allowed_gender == 'M' else 'Female'}]
        groups = [allowed_age_group] if allowed_age_group else list(age_groups)
        response = {'seasons': options, 'genders': genders, 'age_groups': groups, 'default_season': default_season_key(options)}
    else:
        response = {'seasons': options, 'genders': [{'value': 'M', 'label': 'Male'}, {'value': 'F', 'label': 'Female'}], 'age_groups': list(age_groups), 'default_season': default_season_key(options)}
    return response

def spreadsheet_data(connection, arguments, access):
    parent_permissions = access.parent_permissions
    coach_scope = access.coach_scope
    season_id = arguments.get('season_id', '')
    gender = arguments.get('gender', '')
    selected_age_groups = tuple(dict.fromkeys(arguments.getlist('age_group')))
    course = arguments.get('course', '')
    season_key = arguments.get('season', '')
    if season_key:
        selected_season_id, separator, selected_course = season_key.partition(':')
        if separator:
            season_id = selected_season_id
            course = selected_course
    if parent_permissions and parent_permissions['scope'] == parent_share_scope_spreadsheet_group:
        season_id = str(parent_permissions['allowed_season_id'])
        gender = parent_permissions['allowed_gender']
        selected_age_groups = (parent_permissions['allowed_age_group'],)
    if coach_scope:
        gender = str(coach_scope.get('allowed_gender') or '') or gender
        allowed_age_group = str(coach_scope.get('allowed_age_group') or '')
        if allowed_age_group:
            selected_age_groups = (allowed_age_group,)
    try:
        payload = build_spreadsheet_payload(connection, season_id=season_id, gender=gender, age_groups=selected_age_groups, course=course)
    except ValueError as error:
        raise CommandError('query_failed', str(error), 400)
    return payload

def spreadsheet_meet_data(connection, arguments, access):
    planned_meet_id = int(arguments['planned_meet_id'])
    payload = scoped_meet_payload(connection, access, planned_meet_id, gender=arguments.get('gender', ''), age_groups=tuple(dict.fromkeys(arguments.getlist('age_group'))))
    if payload is None:
        raise CommandError('query_failed', 'That planned meet could not be found.', 404)
    return payload

def relays_data(connection, arguments, access):
    season_key = arguments.get('season', '').strip()
    gender = arguments.get('gender', '').strip()
    age_group = arguments.get('age_group', '').strip()
    relay_type = arguments.get('relay_type', '').strip()
    coach_scope = access.coach_scope
    if coach_scope:
        gender = str(coach_scope.get('allowed_gender') or '') or gender
        age_group = str(coach_scope.get('allowed_age_group') or '') or age_group
    if not season_key or gender not in {'M', 'F'} or (not age_group) or (not relay_type):
        raise CommandError('query_failed', 'season, gender, age_group, and relay_type are required', 400)
    season_id_text, separator, course = season_key.partition(':')
    try:
        season_id = int(season_id_text)
    except ValueError:
        raise CommandError('query_failed', 'Choose a valid season.', 400)
    if separator != ':' or course not in {'Y', 'S', 'L'}:
        raise CommandError('query_failed', 'Choose a valid season.', 400)
    try:
        payload = build_relay_payload(connection, season_id=season_id, gender=gender, age_group=age_group, relay_type=relay_type, course=course)
    except ValueError as error:
        raise CommandError('query_failed', str(error), 400)
    return payload

def national_standards(connection, arguments, access):
    response = {'standards': national_standards_payload()}
    return response
