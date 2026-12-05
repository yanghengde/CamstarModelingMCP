"""Read-only material receipts for native container-source transactions."""
import hashlib
import json
import re

from config import CAMSTAR_QUERY_BASE_URL, CAMSTAR_SHOPFLOOR_BASE_URL
from core.http_client import request
from tools.component_issue_bulk import SOURCE_TYPES, build_preview, derived_request
from tools.component_issue_payload import EXTERNAL_SOURCE_TYPES, build_external_issue, reference
from tools.component_issue_receipts import identifier, number
from tools.modeling_details import raw_json


async def receipt(report, *, marker_prefix='Codex bulk '):
    out = {'complete': False, 'verified_success': False, 'reads': [],
           'mes_write_performed': False, 'original_probe_reusable': False,
           'scope': 'original container-source transaction; later source/balance changes are outside this proof'}
    try:
        body = report['body']; before = report['preview']; marker = report['marker']
        if (report.get('environment') != CAMSTAR_SHOPFLOOR_BASE_URL.rstrip('/') or report.get('request_sent') is not True
                or not isinstance(marker, str) or not re.fullmatch(re.escape(marker_prefix)+'[0-9a-f]{32}', marker)
                or body.get('comments') != marker
                or hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest() != report.get('body_digest')):
            raise ValueError('Probe environment/attempt/marker/digest does not match; no history query.')
        line = body['serviceDetails'][0]
        mode = line['issueControl']
        if mode in EXTERNAL_SOURCE_TYPES:
            rebuilt = build_external_issue(before['requirement'], line['actualQtyIssued'], mode,
                                           before.get('external_lot'), before.get('external_stock_point'),
                                           before.get('difference_reason'), return_evidence=before.get('return_evidence'),
                                           substitution=before.get('substitution'))
        else:
            base, _ = build_preview(before['target_status']['data']['ContainerStatusDetails'],
                before['source_status']['data']['ContainerStatusDetails'], before['requirement'],
                before['source_balance'], before['current_children'], line['actualQtyIssued'],
                before.get('difference_reason'), issue_control=mode, return_evidence=before.get('return_evidence'),
                substitution=before.get('substitution'))
            rebuilt = derived_request(base)
        if body != {**rebuilt, 'comments': marker}:
            raise ValueError('Request does not match the native single-source contract.')
        actual = line['actuals'][0]
        target = identifier(body['container']['instanceId'])
        source = identifier(actual['fromContainer']['instanceId']) if 'fromContainer' in actual else None
        source_type = (EXTERNAL_SOURCE_TYPES if mode in EXTERNAL_SOURCE_TYPES else SOURCE_TYPES)[mode][2]
        product = identifier(line['product']['instanceId']); unit = identifier(line['uom']['instanceId'])
        actual_product = identifier(actual['product']['instanceId'])
        substitution = actual.get('substitutionReason')
        material = identifier(line['bomLineItem']['instanceId']); qty = number(actual['qtyIssued'])
        reason = line.get('issueDifferenceReason')
        reason_column = ',IssueDifferenceReasonId ' if reason else ' '
        check_reversal = mode != 2 or reason is not None or substitution is not None or before.get('return_evidence') is not None
        context = before['target_status']['data']['ContainerStatusDetails']
        spec = identifier(reference(context['Spec'], revisioned=True)['instanceId'])
        operation = identifier(reference(context['Operation'])['instanceId'])
        async def one(table, query):
            raw = await request('POST', '/api/AdHoc', base_url=CAMSTAR_QUERY_BASE_URL,
                body={'queryText': query}, response_formatter=raw_json, retry_read_only=True)
            out['reads'].append({'table': table, 'query': query, 'response': raw})
            rows = json.loads(raw)
            if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
                raise ValueError(table+': missing, duplicate or failed history is inconclusive.')
            return rows[0]
        main = await one('HistoryMainline', 'SELECT TOP 2 HistoryMainlineId,TxnId,ContainerId,TxnTypeName,SpecId,OperationId,Comments '
            + (',ReversalStatus ' if check_reversal else '') +
            f"FROM HistoryMainline WHERE ContainerId='{target}' AND Comments='{marker}'")
        main_id = identifier(main.get('HistoryMainlineId')); txn = identifier(main.get('TxnId'))
        if (main.get('ContainerId') != target or main.get('Comments') != marker or main.get('TxnTypeName') != 'ComponentIssue'
                or main.get('SpecId') != spec or main.get('OperationId') != operation
                or check_reversal and number(main.get('ReversalStatus')) != 1):
            raise ValueError('Mainline target/type/marker/context does not match.')
        detail = await one('IssueHistoryDetail', 'SELECT TOP 2 IssueHistoryDetailId,ComponentIssueHistoryId,TxnId,IntegrationTxnId,HistoryId,'
            'ProductMaterialListItemId,ProductId,IssueControl,UOMId,QtyRequired,Qty2Required,ActualQtyIssued,ActualQty2Issued'
            + reason_column +
            f"FROM IssueHistoryDetail WHERE TxnId='{txn}'")
        detail_id = identifier(detail.get('IssueHistoryDetailId')); header_id = identifier(detail.get('ComponentIssueHistoryId'))
        if (detail.get('TxnId') != txn or detail.get('IntegrationTxnId') != main_id or detail.get('HistoryId') != target
                or detail.get('ProductMaterialListItemId') != material or detail.get('ProductId') != product
                or detail.get('UOMId') != unit or number(detail.get('IssueControl')) != mode
                or number(detail.get('QtyRequired')) != number(line['qtyRequired']) or number(detail.get('ActualQtyIssued')) != qty
                or number(detail.get('Qty2Required')) != 0 or number(detail.get('ActualQty2Issued')) != 0):
            raise ValueError('Demand identity/quantity/mode/transaction does not match.')
        header = await one('ComponentIssueHistory', 'SELECT TOP 2 ComponentIssueHistoryId,HistoryMainlineId,IntegrationTxnId,HistoryId '
            f"FROM ComponentIssueHistory WHERE ComponentIssueHistoryId='{header_id}'")
        if (header.get('ComponentIssueHistoryId') != header_id or header.get('HistoryMainlineId') != main_id
                or header.get('IntegrationTxnId') != main_id or header.get('HistoryId') != target):
            raise ValueError('The history header is not linked to the same transaction.')
        row = await one('IssueActualsHistory', 'SELECT TOP 2 IssueActualsHistoryId,CDOTypeId,IssueHistoryDetailId,TxnId,HistoryId,'
            'ToContainerId,FromContainerId,FromLot,FromStockPoint,ProductId,Qty,Qty2'
            + (',SubstitutionReasonId' if substitution else '') + reason_column +
            f"FROM IssueActualsHistory WHERE TxnId='{txn}'")
        actual_id = identifier(row.get('IssueActualsHistoryId'))
        if (number(row.get('CDOTypeId')) != source_type or row.get('IssueHistoryDetailId') != detail_id
                or row.get('TxnId') != txn or row.get('HistoryId') != target or row.get('ToContainerId') != target
                or row.get('ProductId') != actual_product
                or substitution and row.get('SubstitutionReasonId') != substitution['instanceId']
                or number(row.get('Qty')) != qty or number(row.get('Qty2')) != 0
                or any(key not in row or (None if row[key] == '' else row[key]) != expected for key, expected in
                       (('FromContainerId', source), ('FromLot', actual.get('fromLot')),
                        ('FromStockPoint', actual.get('fromStockPoint'))))):
            raise ValueError('History subtype/source/target/quantity does not match the original request.')
        if reason and any(record.get('IssueDifferenceReasonId') != reason['instanceId'] for record in (detail, row)):
            raise ValueError('Mode-2 demand and actual history must both match the selected difference reason.')
        out.update(complete=True, verified_success=True, transaction_id=txn, mainline_id=main_id,
                   issue_detail_id=detail_id, actual_issue_id=actual_id, source_container_id=source,
                   target_container_id=target, verification_method=(
                       'unique_marker_mode2_bulk_source_history_chain' if mode == 2 else
                       'unique_marker_mode1_serial_source_history_chain' if mode == 1 else
                       'unique_marker_external_source_history_chain'))
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        out['error'] = str(error)
    return out


async def planned_receipt(payload):
    """Adapt a checked source-tracked snapshot, without changing state."""
    from tools.component_issue_plans import bulk_requirement, issue_mode
    snap = payload['snapshot']
    body = {**snap['body'], 'comments': payload['marker']}
    before = {'target_status': {'data': {'ContainerStatusDetails': snap['context']}}}
    if snap.get('return_evidence') is not None:
        before['return_evidence'] = snap['return_evidence']
    if snap.get('substitution'):
        before['substitution'] = snap['substitution']
    if issue_mode(snap) in EXTERNAL_SOURCE_TYPES:
        args = snap['arguments']
        before.update(requirement={'complete': True, 'status': 'matched', 'data': {
            'ParentContainer': snap['context']['Container'], 'IssueDetails': snap['constraints']}},
            external_lot=args['external_lot'], external_stock_point=args['external_stock_point'],
            difference_reason=snap.get('difference_reason'))
    else:
        before.update(source_status={'data': {'ContainerStatusDetails': snap['source_context']}},
                      requirement=bulk_requirement(snap), source_balance=snap['source_balance'], current_children=[],
                      difference_reason=snap.get('difference_reason'))
    report = {'environment': snap['environment'], 'request_sent': True, 'body': body, 'marker': payload['marker'],
        'body_digest': hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest(),
        'preview': before}
    return await receipt(report, marker_prefix='Codex issue ')
