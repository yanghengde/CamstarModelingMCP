import asyncio
import copy
import json
from unittest.mock import AsyncMock

import pytest

from agent.llm_client import register_tools
from tools import component_corrections as correction, component_issue_plans as issues
from tools import container_lifecycle as life, production_reporting as production, production_station as station
from tools import production_verification as verification
from tools.component_issue_payload import build_quantity_issue, quantity_context
from tools.component_return_balance import history_balance


def key(char):
    return char * 16


C, A, B, P, L, U, M, W, S, T, F = map(key, 'abcdef01234')


def ref(name, id_, **extra):
    return {'Name': name, 'InstanceId': id_, **extra}


def run(coro):
    return json.loads(asyncio.run(coro))


def requirement(removal=True):
    return {'complete': True, 'status': 'matched', 'data': {
        'ParentContainer': ref('C', C),
        'IssueDetails': {
            'IssueControl': 5, 'QtyRequired': 10, 'QtyIssued': 10, 'NetQtyRequired': 3 if removal else 0,
            'ActualQtyIssued': 0, 'Qty2Required': 0, 'NetQty2Required': 0, 'Qty2Issued': 0, 'ActualQty2Issued': 0,
            'RemovalHistoryDetails': [ref('History', B)] if removal else [], 'ValidateQtyDifference': True,
            'Product': ref('Part', P, Revision='1'), 'BOMLineItem': ref('Line', L, Parent=ref('MO', M)),
            'UOM': ref('EA', U),
        },
    }}


def history_rows():
    actual = {'IssueActualsHistoryId': A, 'TxnId': F, 'ProductId': P, 'ToContainerId': C, 'Qty': '10',
              'Qty2': '0', 'FromContainerId': None, 'FromLot': None, 'FromStockPoint': None,
              'FromBatchId': None, 'IssueControl': '5', 'UOMId': U, 'ProductMaterialListItemId': L,
              'ReversalStatus': '1'}
    removed = {'RemoveHistoryDetailId': B, 'IssueActualsHistoryId': A, 'TxnId': F, 'ProductId': P,
               'ContainerId': C, 'QtyRemoved': '3', 'Qty2Removed': '0', 'IssueControl': '5',
               'UOMId': U, 'ReversalStatus': '1'}
    return actual, removed


def test_post_return_issue_reuses_incremental_builder_and_validates_history(monkeypatch):
    actual, removed = history_rows()
    query = AsyncMock(side_effect=[[actual], [removed], [actual], [{**removed, 'ReversalStatus': '2'}]])
    monkeypatch.setattr(production, 'query_rows', query)
    req = requirement()
    evidence = asyncio.run(history_balance(req))
    assert (evidence['gross_issued'], evidence['returned'], evidence['net_issued']) == ('10', '3', '7')
    assert evidence['actuals'][0]['available'] == '7'
    body = build_quantity_issue(req, 3, ref('Partial', F), evidence)
    assert body['serviceDetails'][0]['actualQtyIssued'] == 3
    assert 'qtyIssued' not in body['serviceDetails'][0]
    preview = quantity_context({'constraints': req['data']['IssueDetails'], 'body': body, 'return_evidence': evidence})
    assert (preview['scope'], preview['projected_net_required']) == ('post_return_issue', '0')
    with pytest.raises(ValueError):
        build_quantity_issue(req, 4, ref('Partial', F), evidence)
    with pytest.raises(ValueError):
        build_quantity_issue(req, 3, ref('Partial', F))
    with pytest.raises(ValueError, match='冲销'):
        asyncio.run(history_balance(req))


def test_material_correction_runs_existing_executor_once(monkeypatch, tmp_path):
    monkeypatch.setattr(issues, 'PLAN_DB', tmp_path / 'material.sqlite')
    monkeypatch.setattr(production, 'PLAN_DB', tmp_path / 'production.sqlite')

    async def build(action, *args, **kwargs):
        return {'service': correction.CORRECTIONS[action], 'issue_control': 5,
                'environment': issues.CAMSTAR_SHOPFLOOR_BASE_URL.rstrip('/'),
                'arguments': {'action': action, 'container_name': 'C', 'container_instance_id': C,
                              'product_name': 'Part', 'qty': 3},
                'context': {'Container': ref('C', C)}, 'balance': {'net_issued': '10'},
                'body': {'container': {'name': 'C', 'instanceId': C}, 'serviceDetails': [{'example': 'stub'}]}}

    monkeypatch.setattr(correction, 'correction_snapshot', build)
    for callback in ('get_component_requirement', 'get_component_issue_history', 'get_container_history'):
        monkeypatch.setattr(issues, callback, AsyncMock(return_value='{}'))
    post = AsyncMock(return_value='{"CompletionMsg":"committed"}')
    monkeypatch.setattr(issues, 'request', post)
    verify = AsyncMock(return_value={'complete': True, 'verified_success': True, 'verification_method': 'native'})
    monkeypatch.setattr(correction, 'correction_receipt', verify)
    for action, service in correction.CORRECTIONS.items():
        plan = run(correction.prepare_component_correction(action, 'C', 'Part', '1', A, 3, 'Reason', C))
        metadata = {k: plan[k] for k in ('plan_id', 'plan_digest')}
        assert service in issues.confirmation_summary(**metadata)
        out = run(issues.issue_components(**metadata))
        assert out['state'] == 'unknown'
        assert post.call_args.args == ('POST', '/api/' + service)
        assert post.call_args.kwargs['params']['execute'] == 'true'
        assert run(issues.issue_components(**metadata))['submitted'] is False
        assert run(issues.reconcile_component_issue(**metadata))['verified_success']
    assert post.await_count == 2


def test_removal_receipt_binds_original_actual_and_native_quantities(monkeypatch):
    mid, txn, hid, rid = map(key, '5678')
    payload = {'marker': 'Codex issue ' + 'b' * 32, 'snapshot': {
        'arguments': {'action': 'remove', 'issue_actual_history_id': A, 'qty': 3},
        'body': {'container': {'instanceId': C}},
        'unit': {'instanceId': U}, 'original': {'instanceId': P},
        'reasons': {'remove': {'Name': 'Reason', 'InstanceID': F}, 'difference': None},
    }}
    head = {'HistoryMainlineId': mid, 'TxnId': txn, 'ContainerId': C, 'Comments': payload['marker'],
            'TxnTypeName': 'ComponentRemove', 'TxnServiceName': 'ComponentRemove', 'ReversalStatus': '1'}
    header = {'ComponentRemoveHistoryId': hid, 'HistoryMainlineId': mid}
    detail = {'RemoveHistoryDetailId': rid, 'ComponentRemoveHistoryId': hid, 'IssueActualsHistoryId': A,
              'ProductId': P, 'UOMId': U, 'QtyRemoved': '3', 'Qty2Removed': '0', 'IssueControl': '5',
              'RemovalReasonId': F}
    monkeypatch.setattr(production, 'query_rows', AsyncMock(side_effect=[
        [head], [header], [detail], [head], [header], [{**detail, 'IssueActualsHistoryId': B}],
    ]))
    assert asyncio.run(correction.correction_receipt(payload))['verified_success']
    assert not asyncio.run(correction.correction_receipt(payload))['verified_success']


@pytest.mark.parametrize('action,service', life.SERVICES.items())
def test_lifecycle_uses_station_executor_and_native_receipt(monkeypatch, tmp_path, action, service):
    monkeypatch.setattr(production, 'PLAN_DB', tmp_path / 'production.sqlite')
    monkeypatch.setattr(issues, 'PLAN_DB', tmp_path / 'material.sqlite')
    status = {'Status': 1, 'InProcess': False, 'Workflow': ref('WF', W, Revision='A'), 'Step': ref('S', S),
              'ContainerLevel': ref('BOX', L)}
    state = {'ContainerId': C, 'Status': '1', 'InProcess': 'false', 'InRework': 'false', 'isCarrier': 'false',
             'ChildCount': '0', 'CurrentHoldCount': '0', 'ProductionComplete': 'false',
             'WorkflowStepId': S, 'CurrentStepPass': '1', 'Qty': '10', 'Qty2': '0', 'UOMId': U, 'UOM2Id': None}
    after = {**state, 'Status': '2'} if action == 'close' else {**state, 'WorkflowStepId': T}
    monkeypatch.setattr(production, 'container_state', AsyncMock(return_value=(status, C)))
    state_read = AsyncMock(side_effect=[copy.deepcopy(state), copy.deepcopy(state), after, after])
    monkeypatch.setattr(life, 'persistent_state', state_read)
    monkeypatch.setattr(life, 'persistent_step', AsyncMock(return_value={'WorkflowId': W}))
    monkeypatch.setattr(life.ReadContext, 'resolve', AsyncMock(return_value={'AllowMove': True}))
    monkeypatch.setattr(life, 'destination', AsyncMock(return_value={
        'workflow': {'name': 'New', 'revision': 'B', 'instanceId': W, 'useROR': False},
        'step': {'WorkflowStepName': 'Target', 'WorkflowStepId': T}, 'spec': {'instanceId': F},
    }))
    monkeypatch.setattr(production, 'request', AsyncMock(return_value='{"CompletionMsg":"Submitted"}'))
    opts = {} if action == 'close' else {'target_workflow_name': 'New', 'target_workflow_revision': 'B',
                                       'target_step_name': 'Target'}
    result = run(station.prepare_production_station_transition('C', action, C, **opts))
    assert result['state'] == 'ready', result
    mid, hid, txn = key('7'), key('8'), key('9')
    marker = result['request']['comments']
    head = {'HistoryMainlineId': mid, 'HistoryId': hid, 'TxnId': txn, 'ContainerId': C, 'ContainerName': 'C',
            'TxnTypeName': service, 'TxnServiceName': service, 'TxnParentTypeName': None, 'Comments': marker,
            'WorkflowStepId': S, 'StepPass': '1', 'ReversalStatus': '1'}
    move = {'MoveHistoryId': key('6'), 'HistoryMainlineId': mid, 'HistoryId': hid, 'TxnId': txn,
            'StepId': S, 'ToStepId': T, 'ToSpecId': F, 'MoveAllQty': 'true', 'CloseFlag': 'false',
            **{k: state[k] for k in ('Qty', 'Qty2', 'UOMId', 'UOM2Id')}}

    async def query(sql):
        return [move] if 'FROM MoveHistory' in sql else [head]

    monkeypatch.setattr(production, 'query_rows', query)
    ids = {k: result[k] for k in ('plan_id', 'plan_digest')}
    assert run(station.execute_production_station_transition(**ids))['state'] == 'unknown'
    assert production.request.call_args.args == ('POST', '/api/' + service)
    assert run(verification.verify_production_transaction(**ids))['transaction_verified']
    assert run(station.execute_production_station_transition(**ids))['submitted'] is False
    production.request.assert_awaited_once()


def test_recovery_tools_register():
    tools = {entry['function']['name'] for entry in asyncio.run(register_tools())}
    assert {'prepare_component_correction', 'issue_components', 'reconcile_component_issue',
            'prepare_production_station_transition', 'execute_production_station_transition',
            'verify_production_transaction'} <= tools
