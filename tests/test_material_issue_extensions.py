import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from scripts.component_issue_fault_harness import echo
from tools import component_issue_bulk as bulk, component_issue_bulk_receipts as receipts
from tools import component_issue_receipts as quantity_receipts
from tools import component_issue_plans as plans, component_issue_reasons as reasons, production_reporting as production


TARGET, SOURCE, PRODUCT, ORDER, MATERIAL, UOM, SPEC, OP, STEP, REASON, TXN, MAIN, DETAIL, HEADER, ACTUAL = (
    f'{index:016x}' for index in range(1, 16)
)


def ref(name, instance_id):
    return {'Name': name, 'InstanceId': instance_id}


def result(call):
    return json.loads(asyncio.run(call))


@pytest.mark.parametrize(('mode', 'already_issued', 'substitution'), [
    (2, 0, False), (2, 1, False), (1, 0, False), (3, 0, False), (3, 1, False), (4, 0, False),
    (4, 1, False), (5, 0, False), (5, 0, True),
])
def test_issue_plan_rechecks_context_and_verifies_original_history(monkeypatch, tmp_path, mode, already_issued, substitution):
    needs_reason = mode == 2 or already_issued > 0
    required = 2 if needs_reason else 1
    source_qty = 1 if mode == 1 else 3
    product = {**ref('Part', PRODUCT), 'Revision': 'A'}
    context = {'MfgOrder': ref('Order', ORDER), 'Spec': {**ref('Spec', SPEC), 'Revision': 'A'},
               'Operation': ref('Op', OP), 'Step': ref('Step', STEP), 'UOM': ref('EA', UOM), 'Status': 1,
               'InProcess': True, 'InRework': False, 'Qty': 3}
    target = {**context, 'Container': ref('Target', TARGET)}
    source = {**context, 'Container': ref('Source', SOURCE), 'Product': product, 'Qty': source_qty}
    requirement = {'complete': True, 'status': 'matched', 'data': {
        'ParentContainer': target['Container'], 'ObjectName': 'Source' if mode in (1, 2) else 'Part', 'IssueDetails': {
            'IssueControl': mode, 'Product': product, 'UOM': context['UOM'],
            'BOMLineItem': {**ref('Line', MATERIAL), 'Parent': context['MfgOrder']},
            'QtyRequired': required, 'NetQtyRequired': required - already_issued, 'QtyIssued': already_issued,
            'ActualQtyIssued': 0, 'Qty2Required': 0, 'NetQty2Required': 0, 'Qty2Issued': 0,
            'ActualQty2Issued': 0, 'RemovalHistoryDetails': [], 'ValidateQtyDifference': True,
        },
    }}
    dual = mode == 5 and not substitution
    unit2_id, substitute_id = '9' * 16, 'a' * 16
    if dual:
        requirement['data']['IssueDetails'].update(Qty2Required=2.5, NetQty2Required=2.5, UOM2=ref('KG', unit2_id))
    if substitution:
        from tools import component_corrections, process_context
        alternate = {**ref('Alternate', substitute_id), 'Revision': 'B'}
        requirement['data']['IssueDetails'].update(AllowSubstitution=True, ProductSubstitutes=[alternate])
        model = {'Name': 'Alternate', 'InstanceID': substitute_id, 'Revision': 'B', 'Status': 1, 'IsFrozen': False}
        monkeypatch.setattr(process_context.ReadContext, 'resolve', AsyncMock(return_value=model))
        monkeypatch.setattr(component_corrections, 'reason', AsyncMock(return_value={'Name': 'Replace', 'InstanceID': REASON}))
    balance = {'ContainerId': SOURCE, 'ContainerName': 'Source', 'ProductId': PRODUCT, 'UOMId': UOM,
               'Status': '1', 'Qty': str(source_qty), 'Qty2': '', 'UOM2Id': '', 'ParentContainerId': ''}
    serial_state = {**balance, 'CurrentHoldCount': '0', 'isCarrier': 'false', 'CarrierId': '', 'isTrackedCarrierId': '',
                    'IssuedToContainerId': '', 'ActivityWorkflowStatusId': '', 'ChangeCount': '4',
                    'ChildCount': '0', 'InProcess': 'true', 'InRework': 'false'}
    from tools import container_lifecycle
    monkeypatch.setattr(container_lifecycle, 'persistent_state', AsyncMock(side_effect=lambda _: dict(serial_state)))
    options = AsyncMock(return_value=[{**ref('Short issue', REASON), 'IsFrozen': False}])
    monkeypatch.setattr(reasons, 'select_for_request', options)
    monkeypatch.setattr(plans, 'PLAN_DB', tmp_path / 'material.sqlite3')
    monkeypatch.setattr(production, 'PLAN_DB', tmp_path / 'production.sqlite3')
    monkeypatch.setattr(bulk, 'get_container_details', AsyncMock(side_effect=lambda name, *_: json.dumps({
        'complete': True, 'data': {'ContainerStatusDetails': source if name == 'Source' else target},
    })))
    req = AsyncMock(return_value=json.dumps(requirement))
    monkeypatch.setattr(bulk, 'get_component_requirement', req)
    monkeypatch.setattr(plans, 'get_component_requirement', req)
    monkeypatch.setattr(reasons, 'get_component_requirement', req)
    monkeypatch.setattr(plans, 'get_container_details', bulk.get_container_details)
    for name in ('get_component_issue_history', 'get_container_history'):
        monkeypatch.setattr(plans, name, AsyncMock(return_value='{}'))

    async def read_only(method, path, **kwargs):
        assert method == 'POST'
        if path == '/api/AdHoc':
            return json.dumps([] if 'WHERE ParentContainerId=' in kwargs['body']['queryText'] else [balance])
        assert path == '/api/ComponentIssue' and kwargs['params']['execute'] == 'false'
        assert ('IssueDifferenceReason' in kwargs['params']['$expand']) == needs_reason
        response = echo(kwargs['body'])
        line = response['ServiceDetails'][0]
        if dual:
            line['UOM2'] = line.pop('Uom2')
            assert 'UOM2,QtyRequired,Qty2Required' in kwargs['params']['$expand']
        elif mode != 5:
            line['Actuals'][0]['CDOTypeId'] = {1: 6530, 2: 6540, 3: 6550, 4: 6560}[mode]
        return json.dumps(response)

    monkeypatch.setattr(bulk, 'request', read_only)
    submit = AsyncMock(return_value='{}')

    async def plan_http(method, path, **kwargs):
        if kwargs['params']['execute'] == 'false':
            return await read_only(method, path, **kwargs)
        return await submit(method, path, **kwargs)

    monkeypatch.setattr(plans, 'request', plan_http)
    inputs = ('Target', 'Source', 'Part', 'A', 1)
    if mode == 2:
        preview = result(bulk.preview_bulk_component_issue(*inputs, verify_serialization=True))
        assert preview['requires_difference_reason'] and preview['difference_reasons'][0]['Name'] == 'Short issue'
        assert not preview['serialization_verified'] and 'request_preview' not in preview
        prepared = result(plans.prepare_bulk_component_issue(*inputs, issue_difference_reason='Short issue'))
    elif mode == 1:
        prepared = result(plans.prepare_component_issue('Target', 'Part', 'A', 1, serial_container_name='Source'))
        options.assert_not_awaited()
    elif mode in (3, 4):
        external = {'external_stock_point': 'Stock-5'}
        if mode == 3:
            external['external_lot'] = 'Lot-17'
        if needs_reason:
            found = result(reasons.get_component_issue_difference_reasons('Target', 'Part', 'A', 1, **external))
            assert found['reasons'][0]['Name'] == 'Short issue'
            external['issue_difference_reason'] = 'Short issue'
        prepared = result(plans.prepare_component_issue('Target', 'Part', 'A', 1, **external))
    elif dual:
        prepared = result(plans.prepare_component_issue('Target', 'Part', 'A', 1, qty2=2.5))
    else:
        prepared = result(plans.prepare_component_issue('Target', 'Part', 'A', 1, substitute_product_name='Alternate',
                                                        substitute_product_revision='B', substitution_reason='Replace'))
    assert prepared['state'] == 'ready', prepared
    assert prepared['quantity_context']['projected_net_required'] == str(required - 1 - already_issued)
    keys = prepared['plan_id'], prepared['plan_digest']

    options.return_value[0]['IsFrozen'] = True
    serial_state['CurrentHoldCount'] = '1'
    if mode in (3, 4, 5):
        requirement['data']['IssueDetails']['NetQtyRequired'] = 0
        req.return_value = json.dumps(requirement)
    assert result(plans.issue_components(*keys))['submitted'] is False
    submit.assert_not_awaited()
    options.return_value[0]['IsFrozen'] = False
    serial_state['CurrentHoldCount'] = '0'
    requirement['data']['IssueDetails']['NetQtyRequired'] = required - already_issued
    req.return_value = json.dumps(requirement)
    assert result(plans.issue_components(*keys))['state'] == 'unknown'
    assert result(plans.issue_components(*keys))['submitted'] is False
    submit.assert_awaited_once()
    body = submit.call_args.kwargs['body']
    posted_actual = body['serviceDetails'][0]['actuals'][0]
    if needs_reason:
        assert posted_actual['issueDifferenceReason']['instanceId'] == REASON
    if mode == 1:
        assert posted_actual['@odata.type'] == '#shopfloor.ActualsSerial'
    elif mode == 3:
        assert posted_actual['@odata.type'] == '#shopfloor.ActualsLotStock'
        assert posted_actual['fromLot'] == 'Lot-17' and posted_actual['fromStockPoint'] == 'Stock-5'
    elif mode == 4:
        assert posted_actual['@odata.type'] == '#shopfloor.ActualsStock' and posted_actual['fromStockPoint'] == 'Stock-5'
    elif dual:
        assert posted_actual['qty2Issued'] == 2.5 and body['serviceDetails'][0]['uom2']['instanceId'] == unit2_id
    elif substitution:
        assert body['serviceDetails'][0]['product']['instanceId'] == PRODUCT
        assert posted_actual['product']['instanceId'] == substitute_id
        assert posted_actual['substitutionReason']['instanceId'] == REASON

    rows = {
        'HistoryMainline': {'HistoryMainlineId': MAIN, 'TxnId': TXN, 'ContainerId': TARGET,
                            'TxnTypeName': 'ComponentIssue', 'SpecId': SPEC, 'OperationId': OP,
                            'Comments': body['comments'], 'ReversalStatus': 1},
        'IssueHistoryDetail': {'IssueHistoryDetailId': DETAIL, 'ComponentIssueHistoryId': HEADER, 'TxnId': TXN,
                               'IntegrationTxnId': MAIN, 'HistoryId': TARGET, 'ProductMaterialListItemId': MATERIAL,
                               'ProductId': PRODUCT, 'IssueControl': mode, 'UOMId': UOM, 'QtyRequired': required,
                               'ActualQtyIssued': 1, 'Qty2Required': 0, 'ActualQty2Issued': 0,
                               'IssueDifferenceReasonId': REASON},
        'ComponentIssueHistory': {'ComponentIssueHistoryId': HEADER, 'HistoryMainlineId': MAIN,
                                  'IntegrationTxnId': MAIN, 'HistoryId': TARGET},
        'IssueActualsHistory': {'IssueActualsHistoryId': ACTUAL, 'CDOTypeId': 0, 'IssueHistoryDetailId': DETAIL,
                                'TxnId': TXN, 'HistoryId': TARGET, 'ToContainerId': TARGET,
                                'FromContainerId': SOURCE if mode in (1, 2) else '',
                                'FromLot': 'Lot-17' if mode == 3 else '', 'FromStockPoint': '',
                                'ProductId': PRODUCT, 'Qty': 1, 'Qty2': 0,
                                'IssueDifferenceReasonId': ''},
    }
    if dual:
        rows['IssueHistoryDetail'].update(ActualQty2Issued=2.5, Qty2Required=2.5, UOM2Id='')
        rows['IssueActualsHistory']['Qty2'] = 2.5
    if substitution:
        rows['IssueActualsHistory'].update(ProductId=substitute_id, SubstitutionReasonId='')

    async def history(_method, _path, **kwargs):
        query = kwargs['body']['queryText']
        table = next(name for name in rows if f'FROM {name} WHERE' in query)
        if table in ('IssueHistoryDetail', 'IssueActualsHistory'):
            assert ('IssueDifferenceReasonId' in query) == needs_reason
        if table == 'IssueHistoryDetail' and dual:
            assert 'UOM2Id' in query
        if table == 'IssueActualsHistory' and substitution:
            assert 'SubstitutionReasonId' in query
        return json.dumps([rows[table]])

    monkeypatch.setattr(receipts, 'request', history)
    monkeypatch.setattr(quantity_receipts, 'request', history)
    rows['IssueActualsHistory']['CDOTypeId'] = 6939
    assert result(plans.reconcile_component_issue(*keys))['verified_success'] is False
    rows['IssueActualsHistory']['CDOTypeId'] = {1: 6942, 2: 6939, 3: 6940, 4: 6943, 5: 6630}[mode]
    if dual:
        rows['IssueHistoryDetail']['UOM2Id'] = unit2_id
    if substitution:
        rows['IssueActualsHistory']['SubstitutionReasonId'] = REASON
    if mode in (3, 4):
        assert result(plans.reconcile_component_issue(*keys))['verified_success'] is False
        rows['IssueActualsHistory']['FromStockPoint'] = 'Stock-5'
    rows['IssueActualsHistory']['IssueDifferenceReasonId'] = REASON
    assert result(plans.reconcile_component_issue(*keys))['verified_success'] is True
