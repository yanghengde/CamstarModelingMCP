import asyncio
import json
from unittest.mock import AsyncMock

from agent.llm_client import register_tools
from agent.tool_routing import select_tools
from core.tool_catalog import TOOL_POLICIES
from tools import catalog_modeling as catalog, get_tool_func, process_context


ID = '00000000000000ab'


def run(coro):
    return json.loads(asyncio.run(coro))


def test_catalog_registration_and_routing():
    tools = asyncio.run(register_tools())
    names = {item['function']['name'] for item in tools}
    expected = {
        'list_catalog_items', 'get_catalog_item', 'get_catalog_contract', 'count_catalog_items',
        'request_catalog_selection_values', 'create_catalog_item', 'update_catalog_item',
        'delete_catalog_item', 'revise_catalog_item', 'update_catalog_maintenance',
        'perform_catalog_maintenance_event',
    }
    assert expected <= names
    assert all(get_tool_func(name) is getattr(catalog, name) for name in expected)
    assert TOOL_POLICIES['delete_catalog_item'].effect == 'delete'
    for name in expected:
        policy = TOOL_POLICIES[name]
        assert policy.always_confirm == (policy.effect != 'read')
    selected = select_tools(tools, [{'role': 'user', 'content': '修改产品族配置'}])
    assert 'update_catalog_item' in {item['function']['name'] for item in selected}


def test_standard_bom_list_and_native_contract(monkeypatch):
    reads = AsyncMock(return_value='{"value":[]}')
    monkeypatch.setattr(process_context, 'request', reads)
    assert run(catalog.list_catalog_items('BOMs', "B'1", 'R2'))['complete']
    assert reads.call_args.args == ('GET', '/api/BOMs')
    assert reads.call_args.kwargs['params']['$filter'] == "Name eq 'B''1' and Revision eq 'R2'"
    contract = AsyncMock(return_value='{}')
    monkeypatch.setattr(catalog.native, 'get_contract', contract)
    run(catalog.get_catalog_contract('ERPBOMs', 'advanced_event', maintenance=True))
    service = contract.await_args.args[0]
    assert (service.name, service.entity, service.revisioned) == ('ERPBOMMaint', 'ERPBOMs', True)


def test_product_revision_requires_exact_ror_and_no_existing_target(monkeypatch):
    contract = AsyncMock(return_value=(
        'PATCH', '/api/Products', {'requestBody': {'content': {'application/json': {'schema': {
            'type': 'object', 'required': ['name', 'revision', 'productType'], 'properties': {
                'name': {'type': 'string'}, 'revision': {'type': 'string'}, 'isRevOfRcd': {'type': 'boolean'},
                'productType': {'type': 'object', 'properties': {'name': {'type': 'string'}}},
            },
        }}}}}, {},
    ))
    monkeypatch.setattr(catalog, '_contract', contract)
    base = {'Name': 'P', 'Revision': 'A', 'InstanceID': ID, 'IsRevOfRcd': True}
    reads = AsyncMock(side_effect=[json.dumps(base), '{"value":[]}', '{"value":[]}'])
    monkeypatch.setattr(process_context, 'request', reads)
    http = AsyncMock(return_value='{"value":"Applied"}')
    monkeypatch.setattr(catalog, 'request', http)
    result = run(catalog.revise_catalog_item('Products', 'create_revision', 'P', 'B', ID, 'A',
                                             {'productType': {'Name': 'Known'}}))
    assert result['route'] == '/api/Products'
    assert http.call_args.args == ('PATCH', '/api/Products')
    assert http.call_args.kwargs['body'] == {
        'name': 'P', 'revision': 'B', 'isRevOfRcd': False, 'productType': {'name': 'Known'},
    }
    assert reads.call_args_list[1].kwargs['params']['$filter'] == "Name eq 'P' and Revision eq 'B'"
    http.reset_mock()
    reads.side_effect = [json.dumps({**base, 'IsRevOfRcd': False})]
    result = run(catalog.revise_catalog_item('Products', 'create_revision', 'P', 'B', ID, 'A',
                                             {'productType': {'name': 'Known'}}))
    assert result['submission_state'] == 'not_submitted'
    http.assert_not_awaited()


def test_existing_primary_writes_are_not_reintroduced(monkeypatch):
    update = AsyncMock()
    monkeypatch.setattr(catalog.native, 'update', update)
    assert run(catalog.update_catalog_maintenance('Products', ID, 'P', {
        'objectChanges': {'BOM': None},
    }, 'A'))['submission_state'] == 'not_submitted'
    assert run(catalog.update_catalog_maintenance('BOMs', ID, 'B', {
        'objectChanges': {'materialList': []},
    }, '1'))['submission_state'] == 'not_submitted'
    assert run(catalog.request_catalog_selection_values('Products'))['submission_state'] == 'not_submitted'
    update.assert_not_awaited()
