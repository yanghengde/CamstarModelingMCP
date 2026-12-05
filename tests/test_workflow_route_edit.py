import asyncio
import copy
import json
from pathlib import Path
from unittest.mock import AsyncMock

from agent.llm_client import register_tools
from agent.tool_routing import select_tools
from tools import catalog_modeling, import_plans, workflow_route_edit as edit


ID = '000000000000000a'
CHILD = '000000000000000b'


def run(coro):
    return json.loads(asyncio.run(coro))


def contract(method, path):
    file = Path(__file__).resolve().parents[1] / 'Swagger/modeling-workflows-live-swagger.json'
    swagger = json.loads(file.read_text(encoding='utf-8'))
    return swagger['paths'][path][method.lower()], swagger['components']['schemas']


def test_registration_covers_workflow_maintenance_and_revision():
    tools = asyncio.run(register_tools())
    selected = select_tools(tools, [{'role': 'user', 'content': '修改 Workflow 的子流程和返工路径'}])
    assert {'prepare_workflow_route_change', 'execute_workflow_import_plan'} <= {
        row['function']['name'] for row in selected
    }
    selected = select_tools(tools, [{'role': 'user', 'content': '修改 WorkflowMaint 的变更包，给 Workflow 升版'}])
    assert {'revise_catalog_item', 'update_catalog_maintenance', 'get_catalog_contract'} <= {
        row['function']['name'] for row in selected
    }
    service = catalog_modeling._native_service('Workflows')
    assert (service.name, service.entity, service.revisioned) == ('WorkflowMaint', 'Workflows', True)


def test_advanced_plan_executes_once_and_checks_readback(monkeypatch, tmp_path):
    before = {'Name': 'WF', 'Revision': 'A', 'InstanceID': ID, 'Gates': [],
              'Steps': [{'Name': 'S1', 'StepType': 1, 'ReworkPaths': [], 'PathSelectors': []}]}
    after = copy.deepcopy(before)
    after['Steps'][0].update(
        ReworkPaths=[{'Name': 'Return', 'ToStep': {'Name': 'S1', 'Parent': {'Name': 'WF', 'Revision': 'A'}}}],
        SchedulingDetail={'SetupTime': 25},
        PathSelectors=[{'Expression': 'rule', 'Path': {'Name': 'Branch'}}],
    )
    after['Steps'].append({'Name': 'Child', 'StepType': 2, 'SubWorkflow': {'Name': 'WF2', 'Revision': 'B'}})
    after['Gates'] = [{'Name': 'G1'}]
    read = AsyncMock(side_effect=[before, before, after, after])
    refs = AsyncMock(return_value={'InstanceID': CHILD})
    write = AsyncMock(return_value='{"value":"Workflow updated"}')
    monkeypatch.setattr(import_plans, 'PLAN_DB', tmp_path / 'workflow-plans.sqlite3')
    monkeypatch.setattr(import_plans, 'request', write)
    monkeypatch.setattr(edit, '_snapshot', read)
    monkeypatch.setattr(edit.ReadContext, 'resolve', refs)
    monkeypatch.setattr(edit.native, 'read_operation_contract', AsyncMock(return_value=contract('PUT', '/api/Workflows/{key}')))
    changes = {
        'steps-Expanded': [
            {'listItemAction': 'change', 'key': {'name': 'S1'}, 'value': {
                '@odata.type': '#modeling.SpecStepChanges', 'name': 'S1',
                'reworkPaths-Expanded': [{'listItemAction': 'add', 'value': {
                    '@odata.type': '#modeling.ReworkPathChanges', 'name': 'Return',
                    'toStep': {'name': 'S1', 'parent': {'name': 'WF', 'revision': 'A'}},
                }}],
                'schedulingDetail': {'setupTime': 25},
                'pathSelectors-Expanded': [{'listItemAction': 'add', 'value': {
                    'expression': 'rule', 'path': {'name': 'Branch'},
                }}],
            }},
            {'listItemAction': 'add', 'value': {'@odata.type': '#modeling.SubWorkflowStepChanges', 'name': 'Child',
                                                'subWorkflow': {'name': 'WF2', 'revision': 'B'}}},
        ],
        'gates-Expanded': [{'listItemAction': 'add', 'value': {'name': 'G1'}}],
    }
    plan = run(edit.prepare_workflow_route_change(ID, 'WF', 'A', changes))
    assert plan['executable'], plan
    args = {k: plan[k] for k in ('plan_id', 'plan_digest')}
    assert 'SubWorkflowStepChanges' in import_plans.confirmation_summary(**{
        'plan_id': args['plan_id'], 'digest': args['plan_digest'],
    })
    assert run(import_plans.execute_workflow_import_plan(**args))['status'] == 'verified'
    assert write.call_args.args == ('PUT', '/api/Workflows/' + ID)
    assert write.call_args.kwargs['body'] == plan['changes']
    assert run(import_plans.reconcile_workflow_import_plan(args['plan_id']))['workflows'][0]['comparison'] == 'matches_planned_changes'
    assert 'error' in run(import_plans.execute_workflow_import_plan(**args))
    write.assert_awaited_once()


def test_workflow_revision_preserves_polymorphic_step_payload():
    path = '/api/Workflows'
    op, schemas = contract('PATCH', path)
    body = edit.normalize_workflow_revision({
        'name': 'WF', 'revision': 'B', 'isRevOfRcd': False, 'steps': [
            {'@odata.type': '#modeling.SubWorkflowStepChanges', 'name': 'S',
             'subWorkflow': {'Name': 'Child', 'Revision': 'A'}},
        ],
    }, ('PATCH', path, op, schemas))
    assert body['steps'][0]['subWorkflow'] == {'name': 'Child', 'revision': 'A'}


def test_drift_prevents_route_submission(monkeypatch, tmp_path):
    before = {'Name': 'WF', 'Revision': 'A', 'Gates': [], 'Steps': []}
    monkeypatch.setattr(import_plans, 'PLAN_DB', tmp_path / 'workflow-plans.sqlite3')
    monkeypatch.setattr(edit, '_snapshot', AsyncMock(side_effect=[before, {**before, 'Description': 'changed'}]))
    monkeypatch.setattr(edit.native, 'read_operation_contract', AsyncMock(return_value=contract('PUT', '/api/Workflows/{key}')))
    write = AsyncMock()
    monkeypatch.setattr(import_plans, 'request', write)
    plan = run(edit.prepare_workflow_route_change(ID, 'WF', 'A', {
        'gates-Expanded': [{'listItemAction': 'add', 'value': {'name': 'G1'}}],
    }))
    result = run(import_plans.execute_workflow_import_plan(plan['plan_id'], plan['plan_digest']))
    assert result['status'] == 'stopped'
    write.assert_not_awaited()
