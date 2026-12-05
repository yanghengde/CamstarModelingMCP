import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from scripts.component_issue_fault_harness import echo
from tools import component_distribution as distribution, component_issue_bulk as bulk, component_issue_plans as plans
from tools import container_lifecycle, production_reporting as production


def key(value):
    return f'{value:016x}'


SOURCE, FIRST, SECOND, PRODUCT, UNIT, STEP, LINE1, LINE2, ORDER, MID, TXN = map(key, range(1, 12))


def ref(name, instance_id):
    return {'name': name, 'instanceId': instance_id}


def run(coroutine):
    return json.loads(asyncio.run(coroutine))


def test_distribution_submits_once_and_keeps_claims_until_every_target_is_verified(monkeypatch, tmp_path):
    monkeypatch.setattr(plans, 'PLAN_DB', tmp_path / 'materials.sqlite')
    source = ref('Source', SOURCE)
    targets = {'First': (FIRST, LINE1, 1), 'Second': (SECOND, LINE2, 2)}
    available = 4
    change_count = '1'

    async def observe(name, source_name, product_name, revision, qty, target_id, source_id):
        target_id, line_id, requested = targets[name]
        target = ref(name, target_id)
        unit = ref('Each', UNIT)
        issue = {'bomLineItem': {**ref('Line', line_id), 'parent': {'instanceId': ORDER}},
                 'product': {**ref('Part', PRODUCT), 'revision': 'A'}, 'uom': unit, 'issueControl': 2,
                 'qtyRequired': requested, 'actualQtyIssued': qty, 'actualQty2Issued': 0}
        return json.dumps({'source_checks_passed': True, 'source_balance': {'ContainerId': SOURCE, 'Qty': available},
                           'quantity_context': {'unit': unit},
                           'request_preview': {'container': target, 'serviceDetails': [issue]},
                           'source_status': {'data': {'ContainerStatusDetails': {'Container': echo(source)}}},
                           'target_status': {'data': {'ContainerStatusDetails': {'Container': echo(target),
                                                                                  'Step': echo(ref('Step', STEP))}}},
                           'requirement': {'data': {'IssueDetails': {}}}})

    async def state(cid):
        return {'ContainerId': cid, 'CDOTypeId': '1040', 'Status': '1', 'InProcess': 'true', 'InRework': 'false',
                'isCarrier': 'false', 'ChildCount': '0', 'CurrentHoldCount': '0', 'Qty': str(available),
                'UOMId': UNIT, 'WorkflowStepId': STEP, 'ChangeCount': change_count if cid == SECOND else '1'}

    monkeypatch.setattr(bulk, 'preview_bulk_component_issue', observe)
    monkeypatch.setattr(container_lifecycle, 'persistent_state', state)
    monkeypatch.setattr(distribution, 'native_contract', AsyncMock(return_value=({}, {})))
    monkeypatch.setattr(distribution, 'normalize_modeling_payload', lambda service, body, *a, **k: body)
    drop_target = True

    async def native_preview(method, path, *, body, params, **kwargs):
        assert (method, path, params['execute']) == ('POST', '/api/ComponentDistribute', 'false')
        data = {**echo(body), 'ProcessESignatures': 'true'}
        if drop_target:
            data['ServiceDetails'].pop()
        return json.dumps({'data': data})

    monkeypatch.setattr(distribution, 'request', native_preview)
    submit = AsyncMock(return_value='{}')
    monkeypatch.setattr(plans, 'request', submit)
    args = ('Source', 'Part', 'A', [{'container_name': name, 'qty': fields[2]} for name, fields in targets.items()])
    assert run(bulk.preview_component_distribution(*args))['complete']
    assert run(bulk.preview_component_distribution(*args, prepare_plan=True))['submitted'] is False
    drop_target = False
    plan = run(bulk.preview_component_distribution(*args, prepare_plan=True))
    assert plan['state'] == 'ready', plan
    ids = plan['plan_id'], plan['plan_digest']
    assert all(name in plans.confirmation_summary(*ids) for name in targets)
    change_count = '2'
    assert run(plans.issue_components(*ids))['submitted'] is False
    submit.assert_not_awaited()
    change_count = '1'
    assert run(plans.issue_components(*ids))['state'] == 'unknown'
    assert run(plans.issue_components(*ids))['submitted'] is False
    submit.assert_awaited_once()
    assert submit.call_args.args == ('POST', '/api/ComponentDistribute')
    for cid in (SOURCE, FIRST, SECOND):
        with pytest.raises(ValueError, match='未核实'):
            plans.ensure_no_unresolved_material(cid)

    main = {'HistoryMainlineId': MID, 'TxnId': TXN, 'ContainerId': SOURCE, 'TxnTypeName': distribution.SERVICE,
            'TxnServiceName': distribution.SERVICE, 'ReversalStatus': '1',
            'Comments': submit.call_args.kwargs['body']['comments']}
    head = {'HistoryMainlineId': MID, 'TxnId': TXN, 'HistoryId': SOURCE, 'ComponentDistributeHistoryId': key(12),
            'IssueControl': '2', 'BillControl': 'true'}
    def actual(target, line, qty, txn):
        return {'IssueActualsHistoryId': key(20 + qty), 'IssueHistoryDetailId': key(30 + qty), 'TxnId': txn,
                'CDOTypeId': '6939', 'ActualProductId': PRODUCT, 'ToContainerId': target, 'FromContainerId': SOURCE,
                'FromBatchId': '', 'FromLot': '', 'FromStockPoint': '', 'Qty': str(qty), 'Qty2': '0', 'DetailTxnId': txn,
                'IntegrationTxnId': MID, 'ProductMaterialListItemId': line, 'DetailContainerId': target,
                'ProductId': PRODUCT, 'IssueControl': '2', 'UOMId': UNIT, 'UOM2Id': '',
                'ActualQtyIssued': str(qty), 'ActualQty2Issued': '0'}

    first = actual(FIRST, LINE1, 1, TXN)
    second = {**actual(SECOND, LINE2, 2, key(13)), 'ChildContainerId': SECOND,
              'TxnParentTypeName': distribution.SERVICE, 'ChildIntegrationTxnId': MID, 'ChildReversalStatus': '1'}
    rows = [first]

    async def history(sql):
        if 'FROM HistoryMainline WHERE' in sql:
            return [main]
        if 'FROM ComponentDistributeHistory' in sql:
            return [head]
        return rows

    monkeypatch.setattr(production, 'query_rows', history)
    assert run(plans.reconcile_component_issue(*ids))['verified_success'] is False
    with pytest.raises(ValueError, match='未核实'):
        plans.ensure_no_unresolved_material(SECOND)
    rows = [first, {**second, 'IntegrationTxnId': key(99), 'ChildIntegrationTxnId': key(99)}]
    assert run(plans.reconcile_component_issue(*ids))['verified_success'] is False
    rows = [first, second]
    verified = run(plans.reconcile_component_issue(*ids))
    assert verified['verified_success'], verified
    for cid in (SOURCE, FIRST, SECOND):
        plans.ensure_no_unresolved_material(cid)
