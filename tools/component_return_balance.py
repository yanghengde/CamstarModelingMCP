"""Bind a material demand balance to original issue and removal history."""
from decimal import Decimal

from tools import production_reporting as p
from tools.component_issue_payload import quantity, reference
from tools.component_issue_receipts import number
from tools.modeling_details import _has_next_link


def ref_id(value):
    return p.identifier(value.get('InstanceId') or value.get('InstanceID'))


def effective_issued(row, evidence=None):
    issued = quantity(row.get('QtyIssued'))
    removal_refs = row.get('RemovalHistoryDetails')
    if not isinstance(removal_refs, list):
        raise ValueError('缺少明确的退料历史集合。')
    if not removal_refs and evidence is None:
        return issued
    if not isinstance(evidence, dict):
        raise ValueError('退料后补投须核对该需求行的原生退料及发料历史。')
    gross, returned, net = (number(evidence.get(k)) for k in ('gross_issued', 'returned', 'net_issued'))
    ids = sorted(ref_id(ref) for ref in removal_refs)
    if (len(set(ids)) != len(ids) or ids != evidence.get('removal_ids')
            or gross - returned != net or issued not in (gross, net)):
        raise ValueError('需求累计量与原生发料、退料和净额证据不一致。')
    return net


async def demand_return_evidence(requirement):
    row = requirement.get('data', {}).get('IssueDetails') or {}
    if requirement.get('complete') is True and requirement.get('status') == 'matched' and row.get('RemovalHistoryDetails'):
        return await history_balance(requirement)
    return None


async def history_balance(requirement):
    from tools.component_issue_bulk import SOURCE_TYPES
    from tools.component_issue_payload import EXTERNAL_SOURCE_TYPES

    data = requirement['data']
    row = data['IssueDetails']
    mode = row.get('IssueControl')
    if type(mode) is not int or mode not in (1, 2, 3, 4, 5):
        raise ValueError('此模式尚未接入退料净额核实。')
    container = reference(data.get('ParentContainer'))['instanceId']
    product = reference(row.get('Product'), revisioned=True)['instanceId']
    substitutes = row.get('ProductSubstitutes')
    allowed_substitutes = {
        reference(item, revisioned=True)['instanceId'] for item in substitutes
    } if row.get('AllowSubstitution') is True and isinstance(substitutes, list) else set()
    material = reference(row.get('BOMLineItem'), parent=True)['instanceId']
    unit = reference(row.get('UOM'))['instanceId']
    actuals = await p.query_rows(
        'SELECT TOP 201 a.IssueActualsHistoryId,a.TxnId,a.ProductId,a.ToContainerId,a.Qty,a.Qty2,'
        'a.FromContainerId,a.FromLot,a.FromStockPoint,a.FromBatchId,a.CDOTypeId,a.SubstitutionReasonId,d.IssueControl,d.UOMId,'
        'd.ProductMaterialListItemId,h.ReversalStatus '
        'FROM IssueActualsHistory a JOIN IssueHistoryDetail d ON d.IssueHistoryDetailId=a.IssueHistoryDetailId '
        'LEFT JOIN HistoryMainline h ON h.TxnId=a.TxnId AND h.ContainerId=a.ToContainerId '
        f"WHERE a.ToContainerId='{container}' AND d.ProductMaterialListItemId='{material}' "
        'ORDER BY a.IssueActualsHistoryId'
    )
    if len(actuals) > 200:
        raise ValueError('该物料行发料历史超过完整核对上限。')
    by_id = {}
    for actual in actuals:
        aid = p.identifier(actual.get('IssueActualsHistoryId'))
        actual_product = p.identifier(actual.get('ProductId'))
        if (aid in by_id or actual.get('ToContainerId') != container
                or actual.get('ProductMaterialListItemId') != material
                or actual.get('UOMId') != unit or number(actual.get('IssueControl')) != mode
                or number(actual.get('ReversalStatus')) != 1
                or number(actual.get('Qty2')) != 0):
            raise ValueError('发料历史包含冲销、第二数量或身份不一致。')
        if actual_product != product:
            if _has_next_link(requirement) or actual_product not in allowed_substitutes:
                raise ValueError('发料历史的实际物料不在明确允许的固定版本替代集合中。')
            p.identifier(actual.get('SubstitutionReasonId'))
        source = {key: actual[key] for key in ('FromContainerId', 'FromLot', 'FromStockPoint', 'FromBatchId')}
        if mode == 5 and any(source.values()):
            raise ValueError('模式5的原发料不应含来源追踪。')
        if mode != 5:
            native_type = (SOURCE_TYPES if mode in (1, 2) else EXTERNAL_SOURCE_TYPES)[mode][2]
            required_source = {1: 'FromContainerId', 2: 'FromContainerId', 3: 'FromLot', 4: 'FromStockPoint'}[mode]
            allowed = {1: {'FromContainerId'}, 2: {'FromContainerId', 'FromBatchId'},
                       3: {'FromLot', 'FromStockPoint'}, 4: {'FromStockPoint'}}[mode]
            if (number(actual.get('CDOTypeId')) != native_type or not isinstance(source[required_source], str)
                    or not source[required_source].strip() or any(value for key, value in source.items() if key not in allowed)):
                raise ValueError('原发料来源类型或追溯值不匹配。')
            for key in ('FromContainerId', 'FromBatchId'):
                if source[key]:
                    p.identifier(source[key])
        by_id[aid] = {'actual_id': aid, 'txn': p.identifier(actual.get('TxnId')),
                      'issued': str(number(actual.get('Qty'))), 'returned': Decimal('0')}
        if actual_product != product:
            by_id[aid]['actual_product_id'] = actual_product
            by_id[aid]['substitution_reason_id'] = actual['SubstitutionReasonId']
        if mode != 5:
            by_id[aid]['source'] = source
    removals = []
    if by_id:
        in_clause = ','.join(f"'{i}'" for i in by_id)
        removals = await p.query_rows(
            'SELECT TOP 201 d.RemoveHistoryDetailId,d.IssueActualsHistoryId,d.ProductId,d.IssueControl,'
            'd.QtyRemoved,d.Qty2Removed,d.UOMId,d.TxnId,h.ContainerId,h.ReversalStatus '
            'FROM RemoveHistoryDetail d LEFT JOIN HistoryMainline h ON h.TxnId=d.TxnId '
            f"AND h.ContainerId='{container}' WHERE d.IssueActualsHistoryId IN ({in_clause}) "
            'ORDER BY d.RemoveHistoryDetailId'
        )
    if len(removals) > 200:
        raise ValueError('该物料行退料历史超过完整核对上限。')
    removal_ids = set()
    for event in removals:
        rid = p.identifier(event.get('RemoveHistoryDetailId'))
        actual = by_id[p.identifier(event.get('IssueActualsHistoryId'))]
        if (rid in removal_ids or event.get('ProductId') != actual.get('actual_product_id', product)
                or event.get('ContainerId') != container
                or event.get('UOMId') != unit or number(event.get('IssueControl')) != mode
                or number(event.get('Qty2Removed')) != 0 or number(event.get('ReversalStatus')) != 1):
            raise ValueError('退料历史包含冲销、第二数量或不一致记录。')
        removal_ids.add(rid)
        if mode == 1 and number(event.get('QtyRemoved')) != 1:
            raise ValueError('序列容器的原生退料明细必须是完整单件。')
        actual['returned'] += number(event.get('QtyRemoved'))
    gross = sum((Decimal(a['issued']) for a in by_id.values()), Decimal('0'))
    returned = sum((a['returned'] for a in by_id.values()), Decimal('0'))
    if any(a['returned'] > Decimal(a['issued']) for a in by_id.values()):
        raise ValueError('原发料记录的退料累计超过该笔发料。')
    if mode == 1 and any(Decimal(a['issued']) != 1 or a['returned'] not in (0, 1) for a in by_id.values()):
        raise ValueError('序列容器发料与退料须能按原凭证逐笔核实为单件。')
    amounts = [{**a, 'returned': str(a['returned']), 'available': str(Decimal(a['issued']) - a['returned'])}
               for _, a in sorted(by_id.items())]
    evidence = {'complete': True, 'gross_issued': str(gross), 'returned': str(returned), 'net_issued': str(gross-returned),
                'removal_ids': sorted(removal_ids), 'actuals': amounts}
    effective_issued(row, evidence)
    return evidence
