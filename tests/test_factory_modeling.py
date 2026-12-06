import asyncio
import json
from unittest.mock import AsyncMock

from agent.tool_routing import select_tools
from core.tool_catalog import TOOL_POLICIES
from tools import factory_modeling as fm, get_tool_func, process_context
from tools.tool_discovery import load_tool_group


ID = '00000000000000ab'


def run(coro):
    return json.loads(asyncio.run(coro))


def test_factory_modeling_registry_and_agent_routing():
    from agent.llm_client import register_tools

    names = {
        'list_factory_modeling_objects', 'get_factory_modeling_object',
        'get_factory_modeling_contract', 'count_factory_modeling_objects',
        'request_factory_modeling_selection_values', 'create_factory_modeling_object',
        'update_factory_modeling_object', 'delete_factory_modeling_object',
    }
    tools = run(load_tool_group('resource', include_writes=True))['tools']
    assert names <= set(tools)
    registered = asyncio.run(register_tools())
    assert names <= {tool['function']['name'] for tool in registered}
    assert all(get_tool_func(name) is getattr(fm, name) for name in names)
    for action in ('create', 'update', 'delete'):
        policy = TOOL_POLICIES[f'{action}_factory_modeling_object']
        assert policy.effect == action and policy.always_confirm
    descriptors = [{'function': {'name': name}} for name in names]
    selected = select_tools(descriptors, [{'role': 'user', 'content': '查询工作中心'}])
    assert {'list_factory_modeling_objects', 'get_factory_modeling_object'} <= {
        tool['function']['name'] for tool in selected
    }


def test_resource_group_contract_count_and_selection(monkeypatch):
    http = AsyncMock(side_effect=['3', '{"value":["R1"]}'])
    monkeypatch.setattr(fm, 'request', http)
    contract = run(fm.get_factory_modeling_contract('ResourceGroups'))
    assert contract['source'] == 'bundled' and 'entries' in contract['schema']['properties']
    assert run(fm.count_factory_modeling_objects('ResourceGroups')) == 3
    assert http.call_args.args == ('GET', '/api/ResourceGroups/$count')
    assert run(fm.request_factory_modeling_selection_values(
        'ResourceGroups', 'Entries', {'Name': 'G1'},
    )) == {'value': ['R1']}
    assert http.call_args.args == ('POST', '/api/ResourceGroups/RequestSelectionValues')
    assert http.call_args.kwargs['body'] == {'name': 'G1'}
    assert http.call_args.kwargs['params'] == {'selectionValuesExpression': 'Entries'}


def test_resource_group_write_and_verify(monkeypatch):
    http = AsyncMock(side_effect=[
        '✅ POST succeeded (HTTP 200, empty body).',
        '✅ PUT succeeded (HTTP 200, empty body).',
        '✅ DELETE succeeded (HTTP 200, empty body).',
        '❌ HTTP 404 Error\n',
    ])
    group = {'InstanceID': ID, 'Name': 'G1', 'Description': 'new'}
    reads = AsyncMock(side_effect=map(json.dumps, [
        {'value': []}, {'value': [group]}, group, group, group, group,
    ]))
    monkeypatch.setattr(fm, 'request', http)
    monkeypatch.setattr(process_context, 'request', reads)

    assert run(fm.create_factory_modeling_object('ResourceGroups', {'name': 'G1'}))['verified']
    assert run(fm.update_factory_modeling_object(
        'ResourceGroups', ID, 'G1', {'description': 'new'},
    ))['verified']
    assert run(fm.delete_factory_modeling_object('ResourceGroups', ID, 'G1'))['verified']
    path = f'/api/ResourceGroups/{ID}'
    assert [call.args for call in http.call_args_list] == [
        ('POST', '/api/ResourceGroups'), ('PUT', path), ('DELETE', path), ('GET', path),
    ]
    assert http.call_args_list[1].kwargs['body'] == {'description': 'new'}


def test_live_contract_and_safe_failures(monkeypatch):
    declared = {
        'paths': {'/api/Factories': {'post': {'requestBody': {'content': {
            'application/json': {'schema': {'$ref': '#/components/schemas/FactoryEntity'}},
        }}}}},
        'components': {'schemas': {'FactoryEntity': {
            'type': 'object', 'properties': {'name': {'type': 'string'}}, 'required': ['name'],
        }}},
    }
    http = AsyncMock(side_effect=[json.dumps(declared), '❌ HTTP 503 Error'])
    reads = AsyncMock(return_value='{"value":[]}')
    monkeypatch.setattr(fm, 'request', http)
    monkeypatch.setattr(process_context, 'request', reads)
    result = run(fm.create_factory_modeling_object('Factories', {'name': 'F1'}))
    assert not result['verified']
    assert [call.args for call in http.call_args_list] == [
        ('GET', '/swagger/Factories/swagger.json'), ('POST', '/api/Factories'),
    ]
    assert reads.await_count == 1

    http.reset_mock(side_effect=True)
    http.return_value = '{}'
    result = run(fm.delete_factory_modeling_object('Factories', ID, 'F1'))
    assert result['submission_state'] == 'not_submitted'
    http.assert_awaited_once()

    http.reset_mock()
    result = run(fm.create_factory_modeling_object('ResourceGroups', {'name': 'G1', 'instanceID': ID}))
    assert result['submission_state'] == 'not_submitted'
    http.assert_not_awaited()


def test_factory_hierarchy_tools_and_rules(monkeypatch):
    names = {'list_factory_hierarchy', 'create_factory_hierarchy_node', 'update_factory_hierarchy_node'}
    tools = run(load_tool_group('resource', include_writes=True))['tools']
    assert names <= set(tools)
    assert all(get_tool_func(n) is getattr(fm, n) for n in names)
    assert TOOL_POLICIES['list_factory_hierarchy'].effect == 'read'
    assert TOOL_POLICIES['create_factory_hierarchy_node'].always_confirm
    assert TOOL_POLICIES['update_factory_hierarchy_node'].always_confirm

    # Area cannot specify parent_name; Cell requires parent_name
    reads_empty = AsyncMock(return_value=json.dumps({'value': [{'InstanceID': ID, 'Name': 'SH01'}]}))
    monkeypatch.setattr(process_context, 'request', reads_empty)
    bad_area = run(fm.create_factory_hierarchy_node('A1', 'Area', 'SH01', parent_name='P1'))
    assert bad_area['submission_state'] == 'not_submitted' and 'Area' in bad_area['error']
    bad_cell = run(fm.create_factory_hierarchy_node('C1', 'Cell', 'SH01'))
    assert bad_cell['submission_state'] == 'not_submitted' and 'Cell' in bad_cell['error']

    # Valid Area create + verification
    res_swagger = {
        'paths': {
            '/api/Resources': {'post': {'requestBody': {'content': {'application/json': {'schema': {'$ref': '#/components/schemas/ResourceEntity'}}}}}},
            '/api/Resources/{key}': {'put': {'requestBody': {'content': {'application/json': {'schema': {'$ref': '#/components/schemas/ResourceEntity'}}}}}},
        },
        'components': {'schemas': {'ResourceEntity': {
            'type': 'object',
            'properties': {
                'name': {'type': 'string'},
                'factory': {'$ref': '#/components/schemas/NamedObjectRef'},
                'parentResource': {'$ref': '#/components/schemas/NamedObjectRef'},
                'factoryLevel': {'type': 'integer'},
                'factoryLevelIndex': {'type': 'integer'},
                'description': {'type': 'string'},
            },
            'required': ['name'],
        }, 'NamedObjectRef': {'type': 'object', 'properties': {'name': {'type': 'string'}}}}},
    }
    created_node = {
        'InstanceID': ID, 'Name': 'SH01-AREA-ASSY', 'Factory': {'Name': 'SH01'},
        'FactoryLevel': 1, 'Description': '装配车间',
    }
    http = AsyncMock(side_effect=[json.dumps(res_swagger), '✅ POST succeeded (HTTP 200, empty body).'])
    reads = AsyncMock(side_effect=map(json.dumps, [
        {'value': [{'InstanceID': ID, 'Name': 'SH01'}]},
        {'value': []},
        {'value': [created_node]},
        created_node,
    ]))
    monkeypatch.setattr(fm, 'request', http)
    monkeypatch.setattr(process_context, 'request', reads)
    ok_area = run(fm.create_factory_hierarchy_node('SH01-AREA-ASSY', 'Area', 'SH01', description='装配车间'))
    assert ok_area['verified'] and ok_area['factory_level'] == 1 and ok_area['hierarchy_level'] == 'Area'
    assert http.call_args_list[1].kwargs['body'] == {
        'name': 'SH01-AREA-ASSY', 'factory': {'name': 'SH01'}, 'factoryLevel': 1, 'description': '装配车间',
    }
