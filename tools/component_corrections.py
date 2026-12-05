"""Native mode-5 material removal/replacement on the shared component plan store."""
import asyncio
import json
import time
import uuid

from config import CAMSTAR_SHOPFLOOR_BASE_URL
from core.http_client import request
from core.modeling_payload import normalize_modeling_payload
from tools.boms import encode
from tools.component_issue import get_component_requirement
from tools.component_issue_payload import quantity, reference
from tools.component_issue_receipts import number
from tools.component_return_balance import history_balance
from tools.modeling_maintenance import request_body_schema
from tools.modeling_details import _has_next_link, raw_json
from tools.process_context import ReadContext
from tools import mcp, production_reporting as p
from typing import Literal


CORRECTIONS = {'remove': 'ComponentRemove', 'replace': 'ComponentReplace'}


async def verify_tracked_remove_preview(body):
    from tools.quality_plans import wire_matches
    raw = await request('POST', '/api/ComponentRemove', base_url=CAMSTAR_SHOPFLOOR_BASE_URL,
                        body=body, params={'execute': 'false', '$select': 'Container,ProcessESignatures,ESigRequirement,AdditionalESigReqs',
                                           '$expand': 'ServiceDetails($expand=RemovalDetail)'},
                        response_formatter=raw_json)
    try:
        outer = json.loads(raw)
    except (ValueError, TypeError):
        raise ValueError('MES 未返回可核实的带来源退料预检。') from None
    if not isinstance(outer, dict) or _has_next_link(outer):
        raise ValueError('原生退料候选回显不完整。')
    data = outer.get('data', outer)
    rows = data.get('ServiceDetails')
    candidate = body['serviceDetails'][0]
    detail = candidate['removalDetail']
    if (outer.get('error') or data.get('ErrorCode') or not wire_matches({'container': body['container']}, data)
            or not p.sql_boolean(data.get('ProcessESignatures'), '原生签名校验')
            or data.get('ESigRequirement') is not None or data.get('AdditionalESigReqs') not in (None, [])
            or not isinstance(rows, list) or len(rows) != 1):
        raise ValueError('原生预检未确认退料容器、候选明细或签名校验。')
    row = rows[0]
    actual = row.get('RemovalDetail') or {}
    for value, expected in ((row, candidate), (actual, detail)):
        if (not wire_matches({'issueActualHistory': expected['issueActualHistory']}, value)
                or number(value.get('IssueControl')) != expected['issueControl']
                or p.identifier((value.get('Product') or {}).get('InstanceId') or (value.get('Product') or {}).get('InstanceID'))
                != expected['product']['instanceId']):
            raise ValueError('原生退料候选未绑定同一原发料凭证、模式及实际产品。')
    if (number(actual.get('QtyRemoved')) != quantity(detail['qtyRemoved'])
            or number(actual.get('Qty2Removed')) != 0
            or reference(actual.get('UOM')) != detail['uom']
            or not wire_matches({'removeAllQty': detail['removeAllQty'], 'removalReason': detail['removalReason']}, actual)
            or 'removeDifferenceReason' in detail and not wire_matches(
                {'removeDifferenceReason': detail['removeDifferenceReason']}, actual)):
        raise ValueError('原生退料明细的数量、单位或原因回显不符。')


async def native_contract(service):
    path = f'/api/{service}'
    raw = await request('GET', f'/swagger/{service}/swagger.json',
                        base_url=CAMSTAR_SHOPFLOOR_BASE_URL, response_formatter=raw_json)
    try:
        doc = json.loads(raw)
        op = doc['paths'][path]['post']
        schemas = doc['components']['schemas']
        return request_body_schema(op, schemas, 'POST', path), schemas
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError(f'无法确认现场 {service} 请求契约。') from exc


async def reason(ctx, entity, name):
    if not isinstance(name, str) or not name.strip():
        raise ValueError('请明确指定对应原生原因名称。')
    row = await ctx.resolve(entity, {'Name': name.strip()}, revisioned=False)
    if row.get('IsFrozen') is not False:
        raise ValueError('原因已冻结或冻结状态未知。')
    return row


def wire_ref(row):
    return {'name': row['Name'], 'instanceId': p.identifier(row['InstanceID'])}


async def correction_snapshot(action, container_name, product_name, product_revision, issue_actual_history_id,
                              qty, removal_reason, container_instance_id=None, remove_difference_reason='',
                              replacement_product_name='', replacement_product_revision='', replace_reason='',
                              substitution_reason='', scrap_replaced=False):
    from tools.component_issue_plans import CONTEXT_FIELDS
    if action not in CORRECTIONS or not all(isinstance(v, str) and v.strip()
                                            for v in (container_name, product_name, product_revision)):
        raise ValueError('请明确动作、目标容器、原产品及固定版本。')
    aid = p.identifier(issue_actual_history_id)
    requested = quantity(qty)
    if requested <= 0:
        raise ValueError('本次退换数量须为正数。')
    status, cid = await p.container_state(container_name, container_instance_id)
    p.ensure_no_unresolved_throughput(cid)
    p.ensure_no_unresolved_quality(cid)
    target = reference(status.get('Container'))
    if status.get('Status') != 1 or status.get('InProcess') is not True or status.get('InRework') is not False:
        raise ValueError('材料退换限活动、在制且正式状态为非返工的目标容器。')
    order = reference(status.get('MfgOrder'))
    reference(status.get('Spec'), revisioned=True)
    reference(status.get('Step'))
    reference(status.get('Operation'))
    requirement = json.loads(await get_component_requirement(target['name'], product_name.strip(), cid))
    if requirement.get('complete') is not True or requirement.get('status') != 'matched':
        raise ValueError('无法取得明确的原物料需求。')
    data = requirement['data']
    row = data['IssueDetails']
    original = reference(row.get('Product'), revisioned=True)
    line = reference(row.get('BOMLineItem'), parent=True)
    unit = reference(row.get('UOM'))
    mode = row.get('IssueControl')
    if (reference(data.get('ParentContainer')) != target or original['name'] != product_name.strip()
            or original['revision'] != product_revision.strip() or line['parent']['instanceId'] != order['instanceId']
            or type(mode) is not int or mode not in (1, 2, 3, 4, 5) or action == 'replace' and mode != 5
            or any(quantity(row.get(f)) != 0 for f in (
                'Qty2Required', 'NetQty2Required', 'Qty2Issued', 'ActualQty2Issued', 'ActualQtyIssued'))):
        raise ValueError('原需求、固定版本、工单或单数量契约不符。替换目前限模式5。')
    balance = await history_balance(requirement)
    originals = [entry for entry in balance['actuals'] if entry['actual_id'] == aid]
    if len(originals) != 1 or requested > number(originals[0]['available']):
        raise ValueError('原发料凭证不属于需求行、已退尽或数量超出可退余额。')
    actual_product_id = originals[0].get('actual_product_id')
    issued_product = original
    if actual_product_id:
        if action != 'remove':
            raise ValueError('已投替代料可按原凭证退料，替换组合须单独验证。')
        matching = [reference(entry, revisioned=True) for entry in row.get('ProductSubstitutes', [])
                    if isinstance(entry, dict) and (entry.get('InstanceId') or entry.get('InstanceID')) == actual_product_id]
        if len(matching) != 1:
            raise ValueError('实际投料的固定版本替代料身份不唯一。')
        issued_product = matching[0]
    source = originals[0].get('source') if mode != 5 else None
    source_states = {}
    if mode != 5:
        if not source or mode == 1 and requested != 1:
            raise ValueError('带来源退料须核实原生追溯，序列退料必须整件。')
        from tools.container_lifecycle import persistent_state
        for source_id in sorted({source[key] for key in ('FromContainerId', 'FromBatchId') if source.get(key)}):
            p.ensure_no_unresolved_throughput(source_id)
            p.ensure_no_unresolved_quality(source_id)
            source_state = await persistent_state(source_id)
            if source_state['ContainerId'] == cid:
                raise ValueError('原发料来源与目标相同，不能准备带来源退料。')
            source_states[source_id] = source_state
    if quantity(row['QtyRequired']) != number(balance['net_issued']) + quantity(row['NetQtyRequired']):
        raise ValueError('需求余额与原生发料和退料证据不一致。')
    ctx = ReadContext(10)
    removal = await reason(ctx, 'RemovalReasons', removal_reason)
    removal_detail = {'issueActualHistory': {'instanceId': aid}, 'issueControl': mode,
                      'product': issued_product, 'uom': unit, 'qtyRemoved': qty, 'qty2Removed': 0,
                      'removalReason': wire_ref(removal), 'removeAllQty': mode == 1}
    reference_designator = row.get('ReferenceDesignator')
    if reference_designator:
        removal_detail['referenceDesignator'] = reference_designator
    difference = None
    if remove_difference_reason:
        difference = await reason(ctx, 'RemoveDifferenceReasons', remove_difference_reason)
        removal_detail['removeDifferenceReason'] = wire_ref(difference)
    candidate = {'issueActualHistory': {'instanceId': aid}, 'issueControl': mode, 'product': issued_product,
                 'qtyIssued': float(number(originals[0]['issued'])),
                 'netQtyIssued': float(number(originals[0]['available'])), 'netQty2Issued': 0,
                 'removalDetail': removal_detail}
    if reference_designator:
        candidate['referenceDesignator'] = reference_designator
    replacement = replacement_reason = substitution = None
    if action == 'remove':
        if any((replacement_product_name, replacement_product_revision, replace_reason, substitution_reason, scrap_replaced)):
            raise ValueError('只退料时不要传入替换或报废参数。')
        detail = candidate
    else:
        if not all(isinstance(v, str) and v.strip() for v in (replacement_product_name, replacement_product_revision)):
            raise ValueError('替换须明确新产品及固定版本。')
        obj = await ctx.resolve('Products', {'Name': replacement_product_name.strip(),
                                             'Revision': replacement_product_revision.strip()})
        replacement = reference(obj, revisioned=True)
        if obj.get('Status') != 1 or obj.get('IsFrozen') is True:
            raise ValueError('替换产品版本须为活动且未冻结。')
        replacement_reason = await reason(ctx, 'ReplaceReasons', replace_reason)
        if p.sql_boolean(replacement_reason.get('IsScrapRemoved'), '替换原因报废选项') != scrap_replaced:
            raise ValueError('替换原因的报废配置与明确的 scrap_replaced 选项不一致。')
        if replacement != original:
            substitutes = row.get('ProductSubstitutes')
            if (row.get('AllowSubstitution') is not True or not isinstance(substitutes, list)
                    or replacement not in [reference(s, revisioned=True) for s in substitutes]):
                raise ValueError('替换产品并非此需求认可的固定版本替代料。')
            substitution = await reason(ctx, 'SubstitutionReasons', substitution_reason)
        elif substitution_reason:
            raise ValueError('同产品版本替换不填写替代原因。')
        detail = {'bomLineItem': line, 'issueActualHistory': {'instanceId': aid},
                  'container': target, 'product': replacement, 'uom': unit, 'issueControl': 5,
                  'qtyReplaced': qty, 'qty2Replaced': 0, 'qtyIssued': qty, 'qty2Issued': 0,
                  'isScrapReplaced': scrap_replaced, 'replaceReason': wire_ref(replacement_reason),
                  'removalCandidate': candidate}
        if substitution:
            detail['substitutionReason'] = wire_ref(substitution)
    service = CORRECTIONS[action]
    schema, schemas = await native_contract(service)
    body = normalize_modeling_payload(service, {'container': target, 'serviceDetails': [detail]},
                                     schema, schemas, strict=True)
    if source or actual_product_id:
        await verify_tracked_remove_preview(body)
    args = {'action': action, 'container_name': target['name'], 'container_instance_id': cid,
            'product_name': original['name'], 'product_revision': original['revision'], 'issue_actual_history_id': aid,
            'qty': qty, 'removal_reason': removal['Name'], 'remove_difference_reason': remove_difference_reason,
            'replacement_product_name': replacement_product_name, 'replacement_product_revision': replacement_product_revision,
            'replace_reason': replace_reason, 'substitution_reason': substitution_reason, 'scrap_replaced': scrap_replaced}
    snapshot = {'environment': CAMSTAR_SHOPFLOOR_BASE_URL.rstrip('/'), 'service': service, 'issue_control': mode,
            'body': body, 'context': {key: status.get(key) for key in CONTEXT_FIELDS}, 'arguments': args,
            'balance': balance, 'line': line, 'unit': unit, 'original': original, 'replacement': replacement,
            'reasons': {'remove': removal, 'difference': difference, 'replace': replacement_reason, 'substitute': substitution}}
    if actual_product_id:
        snapshot['issued_product'] = issued_product
    if source:
        snapshot['original_source'] = source
        snapshot['original_source_states'] = source_states
    return snapshot


@mcp.tool
async def prepare_component_correction(
    action: Literal['remove', 'replace'], container_name: str, product_name: str, product_revision: str,
    issue_actual_history_id: str, qty: float, removal_reason: str, container_instance_id: str | None = None,
    remove_difference_reason: str = '', replacement_product_name: str = '', replacement_product_revision: str = '',
    replace_reason: str = '', substitution_reason: str = '', scrap_replaced: bool = False,
) -> str:
    """准备单笔退料（模式1–5）或模式5替换。带来源退料须先通过原生非执行预检，使用原发料凭证绑定来源。实际退回去向以 MES 历史为准。替换须指定产品版本与替换原因。"""
    from tools import component_issue_plans as plans
    try:
        snap = await asyncio.wait_for(correction_snapshot(
            action, container_name, product_name, product_revision, issue_actual_history_id, qty, removal_reason,
            container_instance_id, remove_difference_reason, replacement_product_name, replacement_product_revision,
            replace_reason, substitution_reason, scrap_replaced,
        ), 90)
        key = uuid.uuid4().hex
        snap['marker'] = 'Codex issue ' + key
        digest = plans.digest(snap)
        with plans.db_connect() as db:
            db.execute('INSERT INTO plans VALUES (?,?,?,?,?,NULL)', (key, digest,
                       raw_json({'plan_id': key, 'marker': snap['marker'], 'snapshot': snap}), 'ready', time.time()))
        return encode({'plan_id': key, 'plan_digest': digest, 'state': 'ready',
                       'service': snap['service'], 'request_preview': snap['body'], 'balance': plans.plan_quantities(snap),
                       'submitted': False, 'confirmation_required': True, 'native_execution_verified': False})
    except (ValueError, TypeError, KeyError, AttributeError, asyncio.TimeoutError) as exc:
        return encode({'submitted': False, 'error': str(exc) or '物料退换准备超时。'})


async def correction_receipt(payload):
    """Require the native history for both incoming and outgoing sides of a replacement."""
    evidence = {'complete': False, 'verified_success': False, 'reads': []}

    async def one(label, sql):
        rows = await p.query_rows(sql)
        evidence['reads'].append({'table': label, 'rows': rows})
        if len(rows) != 1:
            raise ValueError(f'{label} 未返回唯一因果记录。')
        return rows[0]

    try:
        snap = payload['snapshot']
        service = CORRECTIONS[snap['arguments']['action']]
        cid = p.identifier(snap['body']['container']['instanceId'])
        marker = payload['marker'].replace("'", "''")
        main = await one('HistoryMainline',
            'SELECT TOP 2 HistoryMainlineId,TxnId,ContainerId,TxnTypeName,TxnServiceName,'
            'TxnParentTypeName,ReversalStatus,Comments FROM HistoryMainline '
            f"WHERE ContainerId='{cid}' AND Comments=N'{marker}'")
        mid = p.identifier(main.get('HistoryMainlineId'))
        txn = p.identifier(main.get('TxnId'))
        if (main.get('ContainerId') != cid or main.get('Comments') != payload['marker']
                or main.get('TxnTypeName') != service or main.get('TxnServiceName') != service
                or main.get('TxnParentTypeName') or number(main.get('ReversalStatus')) != 1):
            raise ValueError('物料退换主线服务、目标、标记或冲销状态不符。')
        replacing = service == 'ComponentReplace'
        table = 'ComponentReplaceHistory' if replacing else 'ComponentRemoveHistory'
        header = await one(table, f"SELECT TOP 2 {table}Id,HistoryMainlineId FROM {table} WHERE HistoryMainlineId='{mid}'")
        if header.get('HistoryMainlineId') != mid:
            raise ValueError('退换历史头与主线不符。')
        hid = p.identifier(header.get(table + 'Id'))
        swap = None
        if replacing:
            swap = await one('ComponentReplaceHistoryDetail',
                'SELECT TOP 2 ParentId,RemovalDetailsId,IssueDetailsId,ReplaceReasonId,SubstitutionReasonId,'
                f"IsScrapReplaced FROM ComponentReplaceHistoryDetail WHERE ParentId='{hid}'")
            criteria = f"RemoveHistoryDetailId='{p.identifier(swap.get('RemovalDetailsId'))}'"
        else:
            criteria = f"ComponentRemoveHistoryId='{hid}'"
        mode = snap.get('issue_control', 5)
        source = snap.get('original_source')
        destination_columns = ',TxnId,DestinationContainerId,DestinationLot,DestinationStockPoint ' if source else ' '
        removed = await one('RemoveHistoryDetail',
            'SELECT TOP 2 RemoveHistoryDetailId,ComponentRemoveHistoryId,IssueActualsHistoryId,ProductId,'
            'QtyRemoved,Qty2Removed,IssueControl,UOMId,RemovalReasonId,RemoveDifferenceReasonId' + destination_columns +
            f'FROM RemoveHistoryDetail WHERE {criteria}')
        old = snap['arguments']
        reasons = snap['reasons']
        difference = wire_ref(reasons['difference'])['instanceId'] if reasons['difference'] else None
        if (removed.get('IssueActualsHistoryId') != old['issue_actual_history_id']
                or removed.get('ProductId') != snap.get('issued_product', snap['original'])['instanceId']
                or removed.get('UOMId') != snap['unit']['instanceId'] or number(removed.get('IssueControl')) != mode
                or number(removed.get('QtyRemoved')) != quantity(old['qty']) or number(removed.get('Qty2Removed')) != 0
                or removed.get('RemovalReasonId') != wire_ref(reasons['remove'])['instanceId']
                or (removed.get('RemoveDifferenceReasonId') or None) != difference
                or not replacing and removed.get('ComponentRemoveHistoryId') != hid):
            raise ValueError('退料明细与原发料、单位、原因或本次数量不匹配。')
        if source:
            aid = p.identifier(old['issue_actual_history_id'])
            origin = await one('IssueActualsHistory',
                'SELECT TOP 2 IssueActualsHistoryId,ProductId,ToContainerId,TxnId,FromContainerId,FromLot,FromStockPoint,FromBatchId '
                f"FROM IssueActualsHistory WHERE IssueActualsHistoryId='{aid}'")
            original_txn = next((entry['txn'] for entry in snap['balance']['actuals'] if entry['actual_id'] == aid), None)
            if (not original_txn or removed.get('TxnId') != txn or origin.get('IssueActualsHistoryId') != aid
                    or origin.get('TxnId') != original_txn or origin.get('ToContainerId') != cid
                    or origin.get('ProductId') != removed.get('ProductId')
                    or any(k not in origin or origin[k] != v for k, v in source.items())):
                raise ValueError('退料原凭证、来源或事务归因不一致。')
            evidence['original_issue_source'] = source
            evidence['native_return_destination'] = {
                key: removed.get(key) for key in ('DestinationContainerId', 'DestinationLot', 'DestinationStockPoint')
            }
        if replacing:
            substitute = wire_ref(reasons['substitute'])['instanceId'] if reasons['substitute'] else None
            if (swap.get('ParentId') != hid or swap.get('ReplaceReasonId') != wire_ref(reasons['replace'])['instanceId']
                    or (swap.get('SubstitutionReasonId') or None) != substitute
                    or p.sql_boolean(swap.get('IsScrapReplaced'), '原生替换报废选项') != old['scrap_replaced']):
                raise ValueError('替换原因、报废选项或原生父子链不匹配。')
            issue_id = p.identifier(swap.get('IssueDetailsId'))
            new = await one('IssueActualsHistory',
                'SELECT TOP 2 a.IssueActualsHistoryId,a.IssueHistoryDetailId,a.ToContainerId,a.ProductId,a.Qty,a.Qty2,'
                'a.FromContainerId,a.FromLot,a.FromStockPoint,d.ProductMaterialListItemId,d.UOMId,d.IssueControl '
                'FROM IssueActualsHistory a JOIN IssueHistoryDetail d ON d.IssueHistoryDetailId=a.IssueHistoryDetailId '
                f"WHERE a.IssueHistoryDetailId='{issue_id}'")
            p.identifier(new.get('IssueActualsHistoryId'))
            if (new.get('IssueHistoryDetailId') != issue_id or new.get('ToContainerId') != cid
                    or new.get('ProductId') != snap['replacement']['instanceId']
                    or new.get('ProductMaterialListItemId') != snap['line']['instanceId']
                    or new.get('UOMId') != snap['unit']['instanceId'] or number(new.get('IssueControl')) != 5
                    or number(new.get('Qty')) != quantity(old['qty']) or number(new.get('Qty2')) != 0
                    or any(key not in new or new[key] for key in ('FromContainerId', 'FromLot', 'FromStockPoint'))):
                raise ValueError('替换后的实际投料与原需求和替换数量不符。')
        evidence.update(complete=True, verified_success=True, transaction_id=txn, mainline_id=mid,
                        verification_method='unique_marker_native_material_correction_chain')
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        evidence['error'] = str(exc)
    return evidence
