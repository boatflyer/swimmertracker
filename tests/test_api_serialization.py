import pytest

from swimresults.api.query_serialization import serialize_query_result
from swimresults.api.serialization import public_value
from swimresults.shared.commands import CommandError


@pytest.mark.parametrize('maximum_rows', (6, 7))
def test_public_row_budget_counts_redacted_nested_sequences(maximum_rows):
    source = {
        'swimmers': ({'name': 'Allowed', 'dob': list(range(100)),
                      'nested': ([1, 2], {'token_hash': ['secret'], 'values': (3,)})},),
        'raw_record': list(range(100)),
    }
    expected = {'swimmers': [{'name': 'Allowed', 'nested': [[1, 2], {'values': [3]}]}]}
    assert public_value(source, maximum_rows=maximum_rows) == expected
    assert public_value(source) == expected
    assert serialize_query_result('swimmer.list', source) == expected


def test_public_row_budget_rejects_only_above_limit_and_checks_contract_first():
    with pytest.raises(CommandError) as caught:
        public_value({'items': ((1, 2),)}, maximum_rows=2)
    assert (caught.value.code, caught.value.status, caught.value.details) == ('query_limit', 422, {})
    assert public_value({'items': ((1, 2),)}, maximum_rows=3) == {'items': [[1, 2]]}
    assert public_value({'dob': list(range(100))}, maximum_rows=0) == {}
    with pytest.raises(RuntimeError, match='registered contract'):
        serialize_query_result('swimmer.list', {'other': [1]})


def test_query_serialization_enforces_registered_budget_after_redaction(monkeypatch):
    from dataclasses import replace
    from swimresults.api.registry import QUERY_SPECS

    spec = QUERY_SPECS['swimmer.list']
    monkeypatch.setitem(QUERY_SPECS, 'swimmer.list', replace(spec, maximum_rows=1))
    assert serialize_query_result('swimmer.list', {'swimmers': (1,), 'dob': [1, 2]}) == {'swimmers': [1]}
    with pytest.raises(CommandError, match='too large'):
        serialize_query_result('swimmer.list', {'swimmers': ((1,),)})
