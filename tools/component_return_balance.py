"""Bind a mode-5 demand balance to active issue and native removal history."""
from decimal import Decimal

from tools import production_reporting as p
from tools.component_issue_payload import quantity, reference
from tools.component_issue_receipts import number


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


async def history_balance(requirement):
    data = requirement['data']
    row = data['IssueDetails']
    if row.get('IssueControl') != 5:
        raise ValueError('退料净额只适用于明确的模式 5 需求。')
    container = reference(data.get('ParentContainer'))['instanceId']
    product = reference(row.get('Product'), revisioned=True)['instanceId']
    material = reference(row.get('BOMLineItem'), parent=True)['instanceId']
    unit = reference(row.get('UOM'))['instanceId']
    actuals = await p.query_rows(
        'SELECT TOP 201 a.IssueActualsHistoryId,a.TxnId,a.ProductId,a.ToContainerId,a.Qty,a.Qty2,'
        'a.FromContainerId,a.FromLot,a.FromStockPoint,a.FromBatchId,d.IssueControl,d.UOMId,'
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
        if (aid in by_id or actual.get('ToContainerId') != container
                or actual.get('ProductMaterialListItemId') != material or actual.get('ProductId') != product
                or actual.get('UOMId') != unit or number(actual.get('IssueControl')) != 5
                or number(actual.get('ReversalStatus')) != 1
                or number(actual.get('Qty2')) != 0
                or any(key not in actual or actual[key] for key in ('FromContainerId','FromLot','FromStockPoint','FromBatchId'))):
            raise ValueError('发料历史包含冲销、来源追踪、替代料或不一致记录。')
        by_id[aid] = {'actual_id': aid, 'txn': p.identifier(actual.get('TxnId')),
                      'issued': str(number(actual.get('Qty'))), 'returned': Decimal('0')}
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
        if (rid in removal_ids or event.get('ProductId') != product or event.get('ContainerId') != container
                or event.get('UOMId') != unit or number(event.get('IssueControl')) != 5
                or number(event.get('Qty2Removed')) != 0 or number(event.get('ReversalStatus')) != 1):
            raise ValueError('退料历史包含冲销、第二数量或不一致记录。')
        removal_ids.add(rid)
        actual = by_id[p.identifier(event.get('IssueActualsHistoryId'))]
        actual['returned'] += number(event.get('QtyRemoved'))
    gross = sum((Decimal(a['issued']) for a in by_id.values()), Decimal('0'))
    returned = sum((a['returned'] for a in by_id.values()), Decimal('0'))
    if any(a['returned'] > Decimal(a['issued']) for a in by_id.values()):
        raise ValueError('原发料记录的退料累计超过该笔发料。')
    amounts = [{**a, 'returned': str(a['returned']), 'available': str(Decimal(a['issued']) - a['returned'])}
               for _, a in sorted(by_id.items())]
    evidence = {'complete': True, 'gross_issued': str(gross), 'returned': str(returned), 'net_issued': str(gross-returned),
                'removal_ids': sorted(removal_ids), 'actuals': amounts}
    effective_issued(row, evidence)
    return evidence
