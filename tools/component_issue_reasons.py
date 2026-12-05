"""Fixed read-only difference-reason selections for partial/incremental mode-5 issues."""
import json
from tools import mcp
from tools.boms import encode
from tools.component_issue import get_component_requirement
from tools.component_issue_payload import build_external_issue, quantity, reason_selection_body, reference
from tools.modeling_details import raw_json, _has_next_link
from core.http_client import request
from config import CAMSTAR_SHOPFLOOR_BASE_URL


async def selections(requirement, qty, return_evidence=None):
    return await select_for_request(reason_selection_body(requirement, qty, return_evidence))


async def select_for_request(body):
    raw = await request('POST', '/api/ComponentIssue/RequestSelectionValues', base_url=CAMSTAR_SHOPFLOOR_BASE_URL,
                        body=body, params={'selectionValuesExpression': 'ServiceDetails.IssueDifferenceReason', '$top': 100, '$skip': 0},
                        response_formatter=raw_json, retry_read_only=True)
    data = json.loads(raw.split('Response: ', 1)[-1])
    rows = data.get('ServiceDetails')
    if data.get('error') or data.get('ErrorCode') or _has_next_link(data) or not isinstance(rows, list) or len(rows) != 1:
        raise ValueError('Difference reason selection context is missing, ambiguous or incomplete.')
    table = rows[0].get('IssueDifferenceReason', {})
    values = table.get('SelectionValuesEx')
    if (not isinstance(values, list) or len(values) > 100 or str(table.get('RecordCount')) != str(len(values))
            or str(table.get('RowCount')) != str(len(values))):
        raise ValueError('Difference reason selection is truncated or lacks complete counts.')
    result = []
    for value in values:
        ref = reference(value)
        frozen = value.get('IsFrozen')
        if not (type(frozen) is bool or type(frozen) is str and frozen in ('true', 'false')):
            raise ValueError('Reason frozen state is unknown.')
        result.append({'Name': ref['name'], 'InstanceId': ref['instanceId'],
                       'IsFrozen': frozen is True or frozen == 'true', 'Description': value.get('Description')})
    ids = [r['InstanceId'] for r in result]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate reason identities returned.')
    return result


def choose(values, name):
    matches = [r for r in values if r['Name'] == name]
    if len(matches) != 1 or matches[0]['IsFrozen'] is not False:
        raise ValueError('Explicit difference reason is missing, ambiguous or frozen in this context.')
    return {key: matches[0][key] for key in ('Name', 'InstanceId')}


@mcp.tool
async def get_component_issue_difference_reasons(container_name: str, product_name: str, product_revision: str,
                                                qty: float, container_instance_id: str | None = None,
                                                external_lot: str | None = None,
                                                external_stock_point: str | None = None) -> str:
    """只读查询模式3/4/5部分投料或补投的差异原因。若对应批号或库存点投料，传入同一明确外部来源。要求固定产品版本，qty须小于原需求且不超净剩余。"""
    try:
        if not all(isinstance(v, str) and v.strip() for v in (container_name, product_name, product_revision)):
            raise ValueError('Container and explicit product revision are required.')
        req = json.loads(await get_component_requirement(container_name, product_name, container_instance_id))
        detail = req.get('data', {}).get('IssueDetails') or {}
        if external_lot is not None or external_stock_point is not None:
            from tools.component_return_balance import demand_return_evidence
            if quantity(qty) >= quantity(detail.get('QtyRequired')):
                raise ValueError('完整首次投料无需差异原因。')
            body = build_external_issue(req, qty, 3 if external_lot is not None else 4, external_lot,
                                        external_stock_point, selection_only=True,
                                        return_evidence=await demand_return_evidence(req))
        else:
            from tools.component_return_balance import history_balance
            evidence = await history_balance(req) if detail.get('RemovalHistoryDetails') else None
            body = reason_selection_body(req, qty, evidence)
        product = body['serviceDetails'][0]['product']
        if product['name'] != product_name.strip() or product['revision'] != product_revision.strip():
            raise ValueError('Product revision mismatch or substitution is unsupported.')
        return encode({'complete': True, 'source': 'ComponentIssue/RequestSelectionValues',
                       'reasons': await select_for_request(body),
                       'auto_selected': False, 'submitted': False})
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        return encode({'complete': False, 'submitted': False, 'error': str(error)})
