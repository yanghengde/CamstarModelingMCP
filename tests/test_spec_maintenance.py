import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from core.tool_catalog import TOOL_POLICIES
from tools import get_tool_func, process_context, spec_maintenance as sm


ID = '00000000000000ab'
SPEC = {'Name': 'Spec-1', 'Revision': 'A', 'InstanceID': ID}
KEY = {'instance_id': ID, 'expected_name': 'Spec-1', 'expected_revision': 'A'}


def model(**fields):
    return {'type': 'object', 'properties': fields}


def ref(name):
    return {'$ref': f'#/components/schemas/{name}'}


def endpoint(method, schema, params=None):
    return {method: {'parameters': params or [], 'requestBody': {
        'content': {'application/json': {'schema': ref(schema)}},
    }}}


@pytest.fixture
def camstar(monkeypatch):
    string = {'type': 'string'}
    schemas = {
        'SpecMaint': model(objectToChange=ref('RevisionedObjectRef'), objectChanges=ref('SpecEntity'),
                           comments=string, password=string),
        'SpecEntity': model(description=string, displayName={**string, 'readOnly': True}),
        'RevisionedObjectRef': model(name=string, revision=string, instanceId=string,
                                     useROR={'type': 'boolean'}),
        'EventToPerform': model(eventName=string, parameters={'type': 'array', 'items': ref('QueryParameter')}),
        'QueryParameter': model(name=string, value=string),
        'PerformEventModel': model(event=ref('EventToPerform')),
        'SpecMaintPerformEventWithKeyModel': model(event=ref('EventToPerform'), data=ref('SpecMaint')),
        'SpecMaintAdvancedPerformEventModel': model(firstEvent=ref('EventToPerform'), secondEvent=ref('EventToPerform'),
                                                   beforeEventData=ref('SpecMaint'), afterEventData=ref('SpecMaint')),
    }
    paths = {
        '/api/SpecMaint/PerformEvent': endpoint('post', 'PerformEventModel'),
        '/api/SpecMaint/AdvancedPerformEvent': endpoint('post', 'SpecMaintAdvancedPerformEventModel'),
        '/api/SpecMaint/RequestSelectionValues': endpoint(
            'post', 'SpecMaint', [{'name': 'selectionValuesExpression', 'in': 'query'}],
        ),
    }
    for key in ('/{key}', '({key})'):
        path = '/api/SpecMaint' + key
        paths[path] = endpoint('put', 'SpecMaint')
        paths[path + '/PerformEvent'] = endpoint('post', 'SpecMaintPerformEventWithKeyModel')
        paths[path + '/AdvancedPerformEvent'] = endpoint('post', 'SpecMaintAdvancedPerformEventModel')
    spec = {'paths': paths, 'components': {'schemas': schemas}}

    async def dispatch(method, path, **kwargs):
        if (method, path) == ('GET', '/swagger/SpecMaint/swagger.json'):
            return json.dumps(spec)
        return '{"ok":true}'

    http = AsyncMock(side_effect=dispatch)
    read = AsyncMock(return_value=json.dumps(SPEC))
    monkeypatch.setattr(sm, 'request', http)
    monkeypatch.setattr(process_context, 'request', read)
    return http, read


def run(coro):
    return json.loads(asyncio.run(coro))


def test_startup_registers_all_spec_maintenance_tools():
    from agent.llm_client import register_tools

    tools = {tool['function']['name'] for tool in asyncio.run(register_tools())}
    read = {'get_spec_maintenance_contract', 'request_spec_maintenance_selection_values'}
    writes = {'update_spec_maintenance', 'perform_spec_maintenance_event', 'perform_spec_maintenance_advanced_event'}
    assert read | writes <= tools
    for name in read | writes:
        assert get_tool_func(name) is getattr(sm, name)
        assert TOOL_POLICIES[name].always_confirm == (name in writes)
        assert TOOL_POLICIES[name].effect == ('update' if name in writes else 'read')


@pytest.mark.parametrize('key_format,segment', [('path', '/' + ID), ('odata', f"('{ID}')")])
@pytest.mark.parametrize('operation,suffix,method', [
    ('update', '', 'PUT'), ('event', '/PerformEvent', 'POST'),
    ('advanced', '/AdvancedPerformEvent', 'POST'),
])
def test_keyed_routes(camstar, key_format, segment, operation, suffix, method):
    http, read = camstar
    arguments = {**KEY, 'key_format': key_format}
    body = {'ObjectToChange': {'Name': 'Spec-1', 'Revision': 'A'}}
    if operation == 'update':
        result = run(sm.update_spec_maintenance(fields=body, **arguments))
        data = http.call_args.kwargs['body']
    elif operation == 'event':
        result = run(sm.perform_spec_maintenance_event('ExampleEvent', fields=body, **arguments))
        data = http.call_args.kwargs['body']['data']
    else:
        result = run(sm.perform_spec_maintenance_advanced_event(
            'ExampleEvent', second_event_name='SecondEvent', before_event_data=body, **arguments,
        ))
        data = http.call_args.kwargs['body']['beforeEventData']
        assert http.call_args.kwargs['body']['secondEvent'] == {'eventName': 'SecondEvent'}
    assert data == {'objectToChange': {'name': 'Spec-1', 'revision': 'A'}}
    path = '/api/SpecMaint' + segment + suffix
    assert http.call_args.args == (method, path)
    assert result['route'] == path and result['spec_after'] == SPEC
    assert [call.args for call in read.call_args_list] == [('GET', f'/api/Specs/{ID}')] * 2


def test_collection_routes_and_selection(camstar):
    http, read = camstar
    event = {'eventName': 'ExampleEvent', 'parameters': [{'name': 'mode', 'value': 'test'}]}
    run(sm.perform_spec_maintenance_event('ExampleEvent', event['parameters']))
    assert http.call_args.args == ('POST', '/api/SpecMaint/PerformEvent')
    assert http.call_args.kwargs['body'] == {'event': event}
    run(sm.perform_spec_maintenance_advanced_event(second_event_name='ExampleEvent'))
    assert http.call_args.args == ('POST', '/api/SpecMaint/AdvancedPerformEvent')
    assert http.call_args.kwargs['body'] == {'secondEvent': {'eventName': 'ExampleEvent'}}
    assert run(sm.request_spec_maintenance_selection_values('ObjectToChange', {'Comments': 'sample'})) == {'ok': True}
    assert http.call_args.args == ('POST', '/api/SpecMaint/RequestSelectionValues')
    assert http.call_args.kwargs['params'] == {'selectionValuesExpression': 'ObjectToChange'}
    assert http.call_args.kwargs['body'] == {'comments': 'sample'}
    contract = run(sm.get_spec_maintenance_contract('perform_event', schema_name='EventToPerform'))
    assert 'eventName' in contract['schema']['properties']
    read.assert_not_awaited()


def test_rejects_unsafe_or_unverifiable_inputs_before_mutation(camstar):
    http, _ = camstar
    calls = [
        sm.update_spec_maintenance(fields={'objectToChange': {'revision': 'B'}}, **KEY),
        sm.update_spec_maintenance(fields={'objectChanges': {'displayName': 'Read-only'}}, **KEY),
        sm.update_spec_maintenance(fields={'password': 'placeholder'}, **KEY),
        sm.perform_spec_maintenance_event('ExampleEvent', [{'name': 'Password', 'value': 'placeholder'}]),
        sm.perform_spec_maintenance_event('ExampleEvent', fields={'comments': 'no keyed data'}),
        sm.perform_spec_maintenance_event('ExampleEvent', instance_id=ID, expected_name='Wrong', expected_revision='A'),
    ]
    for call in calls:
        assert run(call)['submission_state'] == 'not_submitted'
    assert all(call.args[0] == 'GET' for call in http.call_args_list)
