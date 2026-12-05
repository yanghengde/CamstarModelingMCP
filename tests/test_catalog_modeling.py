import asyncio
import json
from unittest.mock import AsyncMock

import pytest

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


@pytest.mark.parametrize('entity,collection', [('MasterRecipes', 'eProcedureDetails'),
                                               ('RecipeLists', 'tasks'), ('TrainingRequirements', 'trainers')])
def test_catalog_create_accepts_one_required_collection_form(monkeypatch, entity, collection):
    schema = {'type': 'object', 'required': ['name', 'revision', collection, collection+'-Expanded'],
              'properties': {'name': {'type': 'string'}, 'revision': {'type': 'string'},
                             **{key: {'type': 'array', 'items': {'type': 'string'}}
                                for key in (collection, collection+'-Expanded')}}}
    path = f'/api/{entity}'
    monkeypatch.setattr(catalog.native, 'read_operation_contract', AsyncMock(return_value=(
        {'requestBody': {'content': {'application/json': {'schema': schema}}}}, {},
    )))
    monkeypatch.setattr(catalog, '_find', AsyncMock(return_value=[]))
    submit = AsyncMock(return_value='{}')
    monkeypatch.setattr(catalog, '_submit', submit)
    fields = {'name': 'Demo', 'revision': 'A', collection: []}
    run(catalog.create_catalog_item(entity, fields))
    assert submit.await_args.args == (entity, 'POST', path, fields)
    assert run(catalog.create_catalog_item(entity, {**fields, collection+'-Expanded': []}))['submission_state'] == 'not_submitted'
    submit.assert_awaited_once()


def test_training_record_lookup_binds_employee_and_requirement(monkeypatch):
    from tools import production_reporting as production
    requirement_id = 'd' * 16
    resolve = AsyncMock(side_effect=[{'InstanceID': ID}, {'InstanceID': requirement_id, 'Revision': 'A'}])
    monkeypatch.setattr(process_context.ReadContext, 'resolve', resolve)
    query = AsyncMock(return_value=[{'EmployeeId': ID, 'TrainingRequirementId': requirement_id}])
    monkeypatch.setattr(production, 'query_rows', query)
    result = run(catalog.get_employee_training_records('Operator', 'Training', 'A'))
    assert result['rows'] and result['training_requirement_revision'] == 'A'
    assert f"EmployeeId='{ID}' AND TrainingRequirementId='{requirement_id}'" in query.await_args.args[0]


@pytest.mark.parametrize(('procedure', 'expected_task'), [('ElectronicProcedures', 'TaskLists'),
                                                       ('MfgOrderProcedures', 'MfgOrderTaskLists')])
def test_procedure_binds_to_fixed_version_in_correct_task_catalog(monkeypatch, procedure, expected_task):
    resolve = AsyncMock(return_value={'Name': 'Inspect', 'Revision': 'A', 'InstanceID': ID})
    monkeypatch.setattr(process_context.ReadContext, 'resolve', resolve)
    fields = {'eProcedureDetails': [{'sequence': 1, 'taskList': {'name': 'Inspect', 'revision': 'A'}}]}
    asyncio.run(catalog._check_procedure_task_lists(procedure, fields))
    assert resolve.await_args.args == (expected_task, {'Name': 'Inspect', 'Revision': 'A'})
    assert fields['eProcedureDetails'][0]['taskList'] == {
        'name': 'Inspect', 'revision': 'A', 'instanceId': ID, 'useROR': False,
    }
    fields['eProcedureDetails'][0]['taskList']['useROR'] = True
    with pytest.raises(ValueError, match='固定版本'):
        asyncio.run(catalog._check_procedure_task_lists(procedure, fields))
    resolve.assert_awaited_once()


def test_instruction_details_expands_original_instance_and_marks_pagination(monkeypatch):
    base = {'Name': 'Inspect', 'Revision': 'A', 'InstanceID': ID}
    read = AsyncMock(side_effect=[json.dumps(base), json.dumps({**base, 'Tasks': [{'Name': 'Count'}],
                                                              'Tasks@odata.nextLink': '/next'})])
    monkeypatch.setattr(process_context, 'request', read)
    result = run(catalog.get_catalog_item('MfgOrderTaskLists', instance_id=ID, include_details=True))
    assert result['data']['Tasks'] == [{'Name': 'Count'}] and not result['complete']
    assert read.await_args.args == ('GET', '/api/MfgOrderTaskLists/'+ID)
    assert read.await_args.kwargs['params'] == {'$expand': 'Tasks'}


@pytest.mark.parametrize(('entity', 'revisioned'), [
    ('ElectronicProcedures', True), ('DateReqs', True), ('ToolPlans', False), ('PrinterLabelDefinitions', True),
    ('ERPRoutes', True), ('ChecklistTemplates', True), ('Customers', False),
])
def test_seven_stage_entities_use_existing_catalog_routes(entity, revisioned):
    assert catalog._route(entity, 'create') == ('POST', '/api/' + entity)
    assert catalog._route(entity, 'update') == ('PUT', '/api/' + entity + '/{key}')
    assert catalog._native_service(entity).revisioned == revisioned
    assert entity in catalog.WRITABLE_CATALOG_ENTITIES


def test_identity_catalog_projects_server_rows_and_blocks_generic_writes(monkeypatch):
    row = {'Name': 'Operator', 'InstanceID': ID, 'Password': 'not-for-display'}
    read = AsyncMock(side_effect=[json.dumps({'value': [row]}), json.dumps(row)])
    monkeypatch.setattr(process_context, 'request', read)
    contract = AsyncMock()
    monkeypatch.setattr(catalog, '_contract', contract)
    listed = run(catalog.list_catalog_items('Employees'))
    result = run(catalog.get_catalog_item('Employees', instance_id=ID))
    assert listed['rows'] == [result['data']] == [{'Name': 'Operator', 'InstanceID': ID}]
    assert all(call.kwargs['params']['$select'] == 'InstanceID,Name' for call in read.await_args_list)
    for call in (catalog.create_catalog_item('RolePermissionses', {'name': 'Role'}),
                 catalog.update_catalog_item('ESigRequirements', ID, 'Sign', {'name': 'New'}),
                 catalog.update_catalog_item('Roles', ID, 'Role', {'permissions': []}),
                 catalog.update_catalog_item('ShopFloorSettingses', ID, 'Settings', {'aiServerToken': 'test'}),
                 catalog.delete_catalog_item('SetupAccesses', ID, 'Setup')):
        assert run(call)['submission_state'] == 'not_submitted'
    contract.assert_not_awaited()


def test_identity_metadata_update_verifies_only_explicit_fields(monkeypatch):
    schema = {'type': 'object', 'required': ['name'], 'properties': {
        'name': {'type': 'string'}, 'description': {'type': 'string'}, 'notes': {'type': 'string'},
    }}
    operation = {'requestBody': {'content': {'application/json': {'schema': schema}}}}
    monkeypatch.setattr(catalog, '_contract', AsyncMock(return_value=('PUT', '/api/Employees/{key}', operation, {})))
    before = {'Name': 'Operator', 'InstanceID': ID, 'Description': 'Old', 'IsFrozen': False, 'InstanceLocked': False}
    after = {**before, 'Description': 'New', 'Password': 'test-only'}
    read = AsyncMock(side_effect=[json.dumps(before), json.dumps(after)])
    monkeypatch.setattr(process_context, 'request', read)
    update = AsyncMock(return_value='✅ PUT succeeded (HTTP 204, empty body).')
    monkeypatch.setattr(catalog, 'request', update)
    result = run(catalog.update_catalog_item('Employees', ID, 'Operator', {'Description': 'New'}))
    assert result['verified'] and result['field_checks'] == {'Description': True}
    assert 'Password' not in result['readback']
    assert update.await_args.args == ('PUT', '/api/Employees/' + ID)
    assert update.await_args.kwargs['body'] == {'name': 'Operator', 'description': 'New'}

    read.side_effect = [json.dumps({**before, 'InstanceLocked': True})]
    assert run(catalog.update_catalog_item('Employees', ID, 'Operator', {'Description': 'New'}))['submission_state'] == 'not_submitted'
    update.assert_awaited_once()


def test_identity_definition_create_allows_only_name_description_and_notes(monkeypatch):
    schema = {'type': 'object', 'required': ['name'], 'properties': {
        'name': {'type': 'string'}, 'notes': {'type': 'string'},
    }}
    operation = {'requestBody': {'content': {'application/json': {'schema': schema}}}}
    monkeypatch.setattr(catalog, '_contract', AsyncMock(return_value=('POST', '/api/ESigMeanings', operation, {})))
    monkeypatch.setattr(catalog, '_find', AsyncMock(return_value=[]))
    submit = AsyncMock(return_value='{}')
    monkeypatch.setattr(catalog, '_submit', submit)
    assert run(catalog.create_catalog_item('ESigMeanings', {'name': 'Review', 'notes': 'Reviewed'})) == {}
    assert run(catalog.create_catalog_item('ESigMeanings', {'name': 'Review', 'eSigReqDetails': []}))['submission_state'] == 'not_submitted'
    submit.assert_awaited_once()
