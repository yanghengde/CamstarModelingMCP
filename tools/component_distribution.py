"""Prepare and reconcile one native ComponentDistribute transaction."""
import json
import time
import uuid
from decimal import Decimal

from config import CAMSTAR_SHOPFLOOR_BASE_URL
from core.http_client import request
from core.modeling_payload import normalize_modeling_payload
from tools import production_reporting as production
from tools.component_corrections import native_contract
from tools.component_issue_bulk import SOURCE_TYPES, distribution_observation
from tools.component_issue_payload import reference
from tools.component_issue_receipts import number
from tools.modeling_details import _has_next_link, raw_json


SERVICE = 'ComponentDistribute'


async def verify_native_preview(body):
    raw = await request('POST', '/api/' + SERVICE, base_url=CAMSTAR_SHOPFLOOR_BASE_URL, body=body,
        params={'execute': 'false',
                '$select': 'Container,BillControl,IssueControl,ActualQtyIssued,ActualQty2Issued,ProcessESignatures,ESigRequirement,AdditionalESigReqs',
                '$expand': 'ServiceDetails($expand=IssueDetails)'}, response_formatter=raw_json)
    try:
        outer = json.loads(raw)
    except (ValueError, TypeError):
        raise ValueError('MES 未返回可核实的分配非执行预检。') from None
    if not isinstance(outer, dict) or _has_next_link(outer):
        raise ValueError('分配预检响应不完整。')
    current = outer.get('data', outer)
    if not isinstance(current, dict):
        raise ValueError('分配预检数据无效。')
    rows = current.get('ServiceDetails')
    if (outer.get('error') or current.get('ErrorCode') or reference(current.get('Container')) != body['container']
            or not production.sql_boolean(current.get('BillControl'), '原生工单材料校验')
            or number(current.get('IssueControl')) != 2
            or number(current.get('ActualQtyIssued')) != number(body['actualQtyIssued'])
            or number(current.get('ActualQty2Issued')) != 0
            or not production.sql_boolean(current.get('ProcessESignatures'), '原生签名校验')
            or current.get('ESigRequirement') is not None or current.get('AdditionalESigReqs') not in (None, [])
            or not isinstance(rows, list) or len(rows) != len(body['serviceDetails'])):
        raise ValueError('原生预检未确认来源、BOM 校验、数量、模式或签名状态。')
    expected = {item['toContainer']['instanceId']: item for item in body['serviceDetails']}
    for item in rows:
        target = reference(item.get('ToContainer'))
        planned = expected.pop(target['instanceId'], None)
        details = item.get('IssueDetails')
        if (not planned or target != planned['toContainer'] or number(item.get('IssueControl')) != 2
                or number(item.get('ActualQtyIssued')) != number(planned['actualQtyIssued'])
                or number(item.get('ActualQty2Issued')) != 0
                or not isinstance(details, list) or len(details) != 1):
            raise ValueError('原生预检的分配目标、模式或数量不一致。')
        details = details[0]
        line = planned['issueDetails'][0]
        product = details.get('Product') or {}
        if product.get('UseRor', product.get('UseROR')) == 'false':
            product = {**product, 'UseROR': False}
        if (reference(details.get('BOMLineItem'), parent=True) != line['bomLineItem']
                or reference(product, revisioned=True) != line['product']
                or reference(details.get('UOM')) != line['uom'] or number(details.get('IssueControl')) != 2
                or number(details.get('QtyRequired')) != number(line['qtyRequired'])
                or number(details.get('ActualQtyIssued')) != number(line['actualQtyIssued'])
                or number(details.get('ActualQty2Issued')) != 0):
            raise ValueError('原生预检未逐目标确认工单材料行、固定物料版本及本次数量。')


async def distribution_snapshot(source_container_name, product_name, product_revision, destinations,
                                source_container_instance_id=None):
    from tools.component_issue_plans import CONTEXT_FIELDS, TRANSIENT_FIELDS
    from tools.container_lifecycle import persistent_state

    overview, observations = await distribution_observation(source_container_name, product_name, product_revision,
                                                              destinations, source_container_instance_id)
    source = reference(observations[0]['source_status']['data']['ContainerStatusDetails']['Container'])
    target_details, contexts = [], []
    all_ids = {source['instanceId']}
    for item in observations:
        target = item['request_preview']['container']
        issue = item['request_preview']['serviceDetails'][0]
        line = {key: issue[key] for key in ('bomLineItem', 'product', 'uom', 'issueControl',
                                             'qtyRequired', 'actualQtyIssued', 'actualQty2Issued')}
        target_details.append({'toContainer': target, 'issueControl': 2,
                               'actualQtyIssued': line['actualQtyIssued'], 'actualQty2Issued': 0, 'issueDetails': [line]})
        all_ids.add(target['instanceId'])
        status = item['target_status']['data']['ContainerStatusDetails']
        constraints = item['requirement']['data']['IssueDetails']
        contexts.append({'status': {key: status.get(key) for key in CONTEXT_FIELDS},
                         'constraint': {key: value for key, value in constraints.items() if key not in TRANSIENT_FIELDS}})
    if len(all_ids) != len(observations) + 1:
        raise ValueError('来源与所有分配目标须为不同的容器。')
    states = {}
    for cid in sorted(all_ids):
        production.ensure_no_unresolved_throughput(cid)
        production.ensure_no_unresolved_quality(cid)
        production.ensure_no_unresolved_collection(cid)
        state = await persistent_state(cid)
        if (number(state.get('CDOTypeId')) != 1040 or number(state.get('Status')) != 1
                or not production.sql_boolean(state.get('InProcess'), '分配容器进站状态')
                or production.sql_boolean(state.get('InRework'), '分配容器返工状态')
                or number(state.get('CurrentHoldCount')) != 0
                or production.sql_boolean(state.get('isCarrier'), '分配容器载具状态')
                or number(state.get('ChildCount')) != 0 or any(state.get(field) for field in (
                    'ParentContainerId', 'CarrierId', 'isTrackedCarrierId', 'IssuedToContainerId', 'ActivityWorkflowStatusId',
                    'SamplingLotId'))):
            raise ValueError('分配限活动在制且无冻结、返工、层级、载具、活动流程或抽样批的基础容器。')
        states[cid] = state
    source_state = states[source['instanceId']]
    if (number(source_state.get('Qty')) != number(overview['observed_available'])
            or source_state.get('UOMId') != overview['unit']['instanceId']):
        raise ValueError('分配来源的持久数量或单位与原观察不一致。')
    for detail, context in zip(target_details, contexts):
        status = context['status']
        state = states[detail['toContainer']['instanceId']]
        if state.get('WorkflowStepId') != reference(status['Step'])['instanceId']:
            raise ValueError('分配目标的持久步骤与当前工单需求上下文不符。')
    total = Decimal(overview['requested_total'])
    if Decimal(str(float(total))) != total:
        raise ValueError('分配总量无法无损通过原生数值契约传输。')
    body = {'container': source, 'billControl': True, 'issueControl': 2, 'actualQtyIssued': float(total),
            'actualQty2Issued': 0, 'serviceDetails': target_details}
    schema, schemas = await native_contract(SERVICE)
    body = normalize_modeling_payload(SERVICE, body, schema, schemas, strict=True)
    await verify_native_preview(body)
    return {'service': SERVICE, 'issue_control': 2, 'environment': CAMSTAR_SHOPFLOOR_BASE_URL.rstrip('/'),
            'body': body, 'overview': overview, 'contexts': contexts, 'participant_states': states,
            'arguments': {'source_container_name': source['name'], 'source_container_instance_id': source['instanceId'],
                          'product_name': product_name.strip(), 'product_revision': product_revision.strip(),
                          'destinations': [{'container_name': target['toContainer']['name'],
                                            'container_instance_id': target['toContainer']['instanceId'],
                                            'qty': target['actualQtyIssued']} for target in target_details]}}


async def prepare_distribution(*args):
    from tools import component_issue_plans as plans

    snapshot = await distribution_snapshot(*args)
    plan_id = uuid.uuid4().hex
    marker = 'Codex issue ' + plan_id
    snapshot['marker'] = marker
    fingerprint = plans.digest(snapshot)
    payload = {'plan_id': plan_id, 'marker': marker, 'snapshot': snapshot}
    with plans.db_connect() as db:
        db.execute('INSERT INTO plans VALUES (?,?,?,?,?,NULL)',
                   (plan_id, fingerprint, raw_json(payload), 'ready', time.time()))
    return {**snapshot['overview'], 'plan_id': plan_id, 'plan_digest': fingerprint, 'state': 'ready',
            'service': SERVICE, 'request_preview': snapshot['body'],
            'submitted': False, 'confirmation_required': True, 'serialization_verified': True}


async def distribution_receipt(payload):
    evidence = {'complete': False, 'verified_success': False, 'targets': []}
    try:
        snap = payload['snapshot']
        source = production.identifier(snap['body']['container']['instanceId'])
        marker = payload['marker'].replace("'", "''")
        root = await production.query_rows(
            'SELECT TOP 2 HistoryMainlineId,TxnId,ContainerId,TxnTypeName,TxnServiceName,TxnParentTypeName,ReversalStatus,Comments '
            f"FROM HistoryMainline WHERE ContainerId='{source}' AND Comments=N'{marker}'")
        if len(root) != 1:
            raise ValueError('分配来源尚无唯一原生主历史。')
        head = root[0]
        mid, txn = (production.identifier(head[key]) for key in ('HistoryMainlineId', 'TxnId'))
        if (head.get('ContainerId') != source or head.get('Comments') != payload['marker']
                or head.get('TxnTypeName') != SERVICE or head.get('TxnServiceName') != SERVICE
                or head.get('TxnParentTypeName') or number(head.get('ReversalStatus')) != 1):
            raise ValueError('分配根历史身份、服务或冲销状态不符。')
        headers = await production.query_rows(
            'SELECT TOP 2 ComponentDistributeHistoryId,HistoryMainlineId,HistoryId,TxnId,IssueControl,BillControl '
            f"FROM ComponentDistributeHistory WHERE HistoryMainlineId='{mid}'")
        if len(headers) != 1:
            raise ValueError('分配原生历史头未唯一匹配。')
        header = headers[0]
        production.identifier(header.get('ComponentDistributeHistoryId'))
        if (header.get('HistoryMainlineId') != mid or header.get('HistoryId') != source
                or header.get('TxnId') != txn or number(header.get('IssueControl')) != 2
                or not production.sql_boolean(header.get('BillControl'), '分配历史工单材料校验')):
            raise ValueError('分配历史头未归属同一原生事务。')
        rows = await production.query_rows(
            'SELECT TOP 9 a.IssueActualsHistoryId,a.IssueHistoryDetailId,a.TxnId,a.CDOTypeId,a.ProductId AS ActualProductId,'
            'a.ToContainerId,a.FromContainerId,a.FromBatchId,a.FromLot,a.FromStockPoint,a.Qty,a.Qty2,'
            'd.TxnId AS DetailTxnId,d.IntegrationTxnId,d.ProductMaterialListItemId,d.HistoryId AS DetailContainerId,'
            'd.ProductId,d.IssueControl,d.UOMId,d.UOM2Id,d.ActualQtyIssued,d.ActualQty2Issued,'
            'h.ContainerId AS ChildContainerId,h.TxnParentTypeName,h.IntegrationTxnId AS ChildIntegrationTxnId,'
            'h.ReversalStatus AS ChildReversalStatus '
            'FROM IssueActualsHistory a JOIN IssueHistoryDetail d ON d.IssueHistoryDetailId=a.IssueHistoryDetailId '
            'LEFT JOIN HistoryMainline h ON h.TxnId=a.TxnId AND h.ContainerId=a.ToContainerId '
            f"WHERE a.TxnId='{txn}' OR d.IntegrationTxnId='{mid}' "
            f"OR (h.IntegrationTxnId='{mid}' AND h.TxnParentTypeName='{SERVICE}') ORDER BY a.IssueActualsHistoryId")
        expected = {item['toContainer']['instanceId']: item for item in snap['body']['serviceDetails']}
        actual_ids, detail_ids = set(), set()
        for row in rows:
            target = row.get('ToContainerId')
            actual_id = production.identifier(row.get('IssueActualsHistoryId'))
            detail_id = production.identifier(row.get('IssueHistoryDetailId'))
            actual_txn = production.identifier(row.get('TxnId'))
            planned = expected.pop(target, None)
            if not planned or actual_id in actual_ids or detail_id in detail_ids:
                raise ValueError('原生历史出现重复、额外或未计划的分配目标。')
            actual_ids.add(actual_id)
            detail_ids.add(detail_id)
            line = planned['issueDetails'][0]
            child = (row.get('ChildContainerId') == target and row.get('TxnParentTypeName') == SERVICE
                     and mid in (row.get('IntegrationTxnId'), row.get('ChildIntegrationTxnId'))
                     and number(row.get('ChildReversalStatus')) == 1)
            if (row.get('DetailTxnId') != actual_txn or (actual_txn != txn and not child)
                    or row.get('ChildContainerId') and number(row.get('ChildReversalStatus')) != 1
                    or row.get('DetailContainerId') != target or row.get('FromContainerId') != source
                    or number(row.get('CDOTypeId')) != SOURCE_TYPES[2][2]
                    or row.get('ProductMaterialListItemId') != line['bomLineItem']['instanceId']
                    or row.get('ProductId') != line['product']['instanceId'] or row.get('ActualProductId') != row.get('ProductId')
                    or row.get('UOMId') != line['uom']['instanceId'] or number(row.get('IssueControl')) != 2
                    or number(row.get('Qty')) != number(line['actualQtyIssued'])
                    or number(row.get('ActualQtyIssued')) != number(row.get('Qty'))
                    or number(row.get('Qty2')) != 0 or number(row.get('ActualQty2Issued')) != 0
                    or any(key not in row or row[key] for key in ('FromBatchId', 'FromLot', 'FromStockPoint', 'UOM2Id'))):
                raise ValueError('某目标的来源、事务归因、需求身份、数量或单位不符：' + str(target))
            evidence['targets'].append({'container_id': target, 'issue_detail_id': detail_id,
                                        'actual_issue_id': actual_id, 'transaction_id': actual_txn, 'qty': str(number(row['Qty']))})
        if expected:
            raise ValueError('仍有计划目标缺少唯一原生回执。')
        evidence.update(complete=True, verified_success=True, transaction_id=txn, mainline_id=mid,
                        verification_method='native_distribution_root_and_exact_target_receipts')
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        evidence['error'] = str(exc)
    return evidence
