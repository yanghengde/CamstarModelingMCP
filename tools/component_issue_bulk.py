"""Mode-2 source checks and serialization preview only; no executable plan."""
import asyncio
import json
from typing import Annotated

from pydantic import BaseModel, Field

from tools import mcp
from tools.boms import encode
from tools.component_issue import get_component_requirement
from tools.component_issue_payload import EXTERNAL_SOURCE_TYPES, apply_substitution, reference, quantity
from tools.component_issue_receipts import identifier, number
from tools.container_inquiry import get_container_details
from tools.modeling_details import raw_json, _has_next_link
from core.http_client import request
from config import CAMSTAR_QUERY_BASE_URL, CAMSTAR_SHOPFLOOR_BASE_URL


SOURCE_TYPES = {1: ('Serial', 6530, 6942), 2: ('Bulk', 6540, 6939)}


def checked_status(result, name, explicit_id=None):
    row = result.get('data', {}).get('ContainerStatusDetails', {})
    ref = reference(row.get('Container'))
    if (result.get('complete') is not True or result.get('error') or _has_next_link(result)
            or ref['name'] != name or explicit_id and ref['instanceId'] != explicit_id):
        raise ValueError('容器身份或完整状态未确认。')
    if type(row.get('Status')) is not int or row['Status'] != 1 or row.get('InProcess') is not True:
        raise ValueError('当前受限预览要求活动、在制容器。')
    if row.get('InRework') is not False:
        raise ValueError('返工状态未知或非正常状态，超出当前预览范围。')
    return row, ref


def build_preview(target, source, requirement, source_balance, children, qty, reason=None, *,
                  for_reason_selection=False, issue_control=2, return_evidence=None, substitution=None):
    """Check one increment against the current demand and one leaf source."""
    requested = quantity(qty)
    if requested <= 0:
        raise ValueError('本次数量必须为有限正数。')
    target_ref = reference(target['Container'])
    source_ref = reference(source['Container'])
    if source_ref['instanceId'] == target_ref['instanceId'] or source_ref['name'] == target_ref['name']:
        raise ValueError('来源与目标必须是不同容器。')
    if requirement.get('complete') is not True or requirement.get('status') != 'matched' or _has_next_link(requirement):
        raise ValueError('未取得完整单条物料需求。')
    data = requirement['data']; row = data['IssueDetails']
    product = reference(row['Product'], revisioned=True)
    selector = product['name'] if substitution else source_ref['name']
    if reference(data['ParentContainer']) != target_ref or data.get('ObjectName') != selector:
        raise ValueError('需求必须通过明确来源容器匹配到当前目标。')
    if issue_control not in SOURCE_TYPES or type(row.get('IssueControl')) is not int or row['IssueControl'] != issue_control:
        raise ValueError('需求行的实际发料模式与所请求的来源事务不同。')
    required = quantity(row.get('QtyRequired'))
    from tools.component_return_balance import effective_issued
    issued = effective_issued(row, return_evidence)
    remaining = quantity(row.get('NetQtyRequired'))
    if remaining != required - issued or quantity(row.get('ActualQtyIssued')) != 0 or requested > remaining:
        raise ValueError('需求余额不一致、存在待处理实际量或本次投料超出净需求。')
    if requested < required and reason is None and not for_reason_selection:
        raise ValueError('部分量或补投须明确选择当前需求的差异原因。')
    if requested == required and reason is not None:
        raise ValueError('完整首次投料无需差异原因。')
    if (type(row.get('ValidateQtyDifference')) is not bool
            or any(quantity(row.get(k)) != 0 for k in ('Qty2Required', 'NetQty2Required', 'Qty2Issued', 'ActualQty2Issued'))):
        raise ValueError('未知差异规则或第二数量超出当前来源预览范围。')
    actual = {'product': product, 'toContainer': target_ref, 'qtyIssued': qty, 'qty2Issued': 0}
    apply_substitution(row, actual, substitution)
    if reference(source.get('Product'), revisioned=True) != actual['product']:
        raise ValueError('来源产品固定版本须匹配原物料或明确选定的替代料。')
    line = reference(row['BOMLineItem'], parent=True)
    order = reference(target.get('MfgOrder'))
    if line['parent']['instanceId'] != order['instanceId']:
        raise ValueError('物料需求行不属于目标当前工单。')
    unit = reference(row['UOM'])
    if reference(source.get('UOM')) != unit:
        raise ValueError('来源与需求单位不匹配，不做单位换算。')
    reference(target.get('Spec'), revisioned=True)
    reference(target.get('Operation')); reference(target.get('Step'))
    balance = source_balance
    if (balance.get('ContainerId') != source_ref['instanceId'] or balance.get('ContainerName') != source_ref['name']
            or balance.get('ProductId') != actual['product']['instanceId'] or balance.get('UOMId') != unit['instanceId']
            or isinstance(balance.get('Status'), bool) or balance.get('Status') not in (1, '1')):
        raise ValueError('来源余额与状态/产品/单位身份不一致。')
    available = number(balance.get('Qty'))
    if available != quantity(source.get('Qty')) or requested > available:
        raise ValueError('来源数量不一致或不足；逐次读取不是锁定的可用库存。')
    # The fixed query retains explicit empty/null columns, unlike compact Inquiry.
    if (any(k not in balance for k in ('Qty2', 'UOM2Id', 'ParentContainerId'))
            or balance['Qty2'] not in ('', None, 0, '0') or isinstance(balance['Qty2'], bool)
            or balance['UOM2Id'] not in ('', None) or balance['ParentContainerId'] not in ('', None)):
        raise ValueError('来源第二数量/第二单位或父关系不明确或超出当前范围。')
    if not isinstance(children, list) or children:
        raise ValueError('来源必须是已核对无当前子容器的根叶子容器。')
    if issue_control == 1:
        from tools.production_reporting import sql_boolean
        if requested != 1 or required != 1 or issued != 0 or available != 1:
            raise ValueError('模式1限完整单件需求及单件序列来源，补投须先核实原发料已全退。')
        if (number(balance.get('CurrentHoldCount')) != 0 or sql_boolean(balance.get('isCarrier'), '序列来源载具状态')
                or any(k not in balance or balance[k] not in (None, '') for k in
                       ('CarrierId', 'isTrackedCarrierId', 'IssuedToContainerId', 'ActivityWorkflowStatusId'))):
            raise ValueError('序列来源有冻结、载具、已投料关联、活动流程或资格未核实。')
    body = {'container': target_ref, 'preventOverIssue': True, 'serviceDetails': [{
        'bomLineItem': line, 'product': product, 'uom': unit, 'issueControl': issue_control,
        'qtyRequired': row['QtyRequired'], 'actualQtyIssued': qty, 'actualQty2Issued': 0,
        'actuals': [actual]}],
        'issueActualDetails': [{'bomLineItem': line, 'fromContainer': source_ref, 'toContainer': target_ref,
                                'product': actual['product'], 'qtyIssued': qty, 'qty2Issued': 0}]}
    if reason is not None:
        line = body['serviceDetails'][0]
        line['issueDifferenceReason'] = reference(reason)
        line['actuals'][0]['issueDifferenceReason'] = line['issueDifferenceReason']
    return body, {'available_observed': str(available), 'quantity_this_request': str(requested),
                  'projected_source_quantity': str(available-requested), 'unit': unit,
                  'net_required_before': str(remaining), 'projected_net_required': str(remaining-requested),
                  'note': '预测不是库存预留；未提交事务，不证明未冻结/可被现场消费。'}


BULK_PREVIEW_PARAMS = {
    'execute': 'false', '$select': 'Container,PreventOverIssue',
    '$expand': 'ServiceDetails($select=BOMLineItem,Product,IssueControl,UOM,QtyRequired,ActualQtyIssued,ActualQty2Issued;'
               '$expand=Actuals($select=Product,ToContainer,QtyIssued,Qty2Issued)),'
               'IssueActualDetails($select=BOMLineItem,FromContainer,ToContainer,Product,QtyIssued,Qty2Issued)'}

DERIVED_PREVIEW_PARAMS = {
    'execute': 'false', '$select': 'Container,PreventOverIssue',
    '$expand': 'ServiceDetails($select=BOMLineItem,Product,IssueControl,UOM,QtyRequired,ActualQtyIssued,ActualQty2Issued;'
               '$expand=Actuals)'}


def derived_request(body):
    """Use the live EDM subtype, with exactly one source-bearing actual list."""
    import copy
    result = copy.deepcopy(body)
    source = result.pop('issueActualDetails')[0]['fromContainer']
    line = result['serviceDetails'][0]
    subtype = SOURCE_TYPES[line['issueControl']][0]
    line['@odata.type'] = '#shopfloor.IssueDetails' + subtype
    line['actuals'][0].update({'@odata.type': '#shopfloor.Actuals' + subtype, 'fromContainer': source})
    return result


def verify_echo(data, body):
    if not isinstance(data, dict) or data.get('error') or data.get('ErrorCode') or _has_next_link(data):
        raise ValueError('非执行回显错误或存在后续页。')
    data = data.get('data', data)
    if (not isinstance(data, dict) or reference(data.get('Container')) != body['container']
            or not (data.get('PreventOverIssue') is True or data.get('PreventOverIssue') == 'true')):
        raise ValueError('非执行回显未确认目标或防超量标志。')
    sections = [('ServiceDetails', 'serviceDetails')]
    if 'issueActualDetails' in body:
        sections.append(('IssueActualDetails', 'issueActualDetails'))
    for section, key in sections:
        rows = data.get(section)
        if not isinstance(rows, list) or len(rows) != 1:
            raise ValueError('非执行回显必须含唯一需求及唯一来源实际明细。')
        actual, expected = rows[0], body[key][0]
        for field, value in expected.items():
            if field == '@odata.type':
                # Camstar's serializer returns CDOTypeId on nested actuals;
                # it does not echo OData annotations. Check that ID below.
                continue
            label = {'bomLineItem': 'BOMLineItem', 'uom': 'UOM'}.get(field, field[0].upper()+field[1:])
            if field == 'actuals':
                nested = actual.get('Actuals')
                if not isinstance(nested, list) or len(nested) != 1:
                    raise ValueError('需求行实际量回显不完整。')
                child = nested[0]; planned = value[0]
                product = child.get('Product')
                if isinstance(product, dict) and product.get('UseROR', product.get('UseRor')) == 'false':
                    product = {**product, 'UseROR': False}
                if (reference(product, revisioned=True) != planned['product']
                        or reference(child.get('ToContainer')) != planned['toContainer']
                        or number(child.get('QtyIssued')) != quantity(planned['qtyIssued'])
                        or number(child.get('Qty2Issued')) != 0):
                    raise ValueError('需求行实际量/产品/目标回显不匹配。')
                if 'fromContainer' in planned and (
                        reference(child.get('FromContainer')) != planned['fromContainer']
                        or number(child.get('CDOTypeId')) != SOURCE_TYPES[expected['issueControl']][1]):
                    raise ValueError('原生派生实际类型或来源回显不匹配。')
                if 'issueDifferenceReason' in planned and reference(child.get('IssueDifferenceReason')) != planned['issueDifferenceReason']:
                    raise ValueError('批量来源实际明细的差异原因回显不匹配。')
                if 'substitutionReason' in planned and reference(child.get('SubstitutionReason')) != planned['substitutionReason']:
                    raise ValueError('来源实际明细的替代原因未按原计划回显。')
                if expected['issueControl'] in EXTERNAL_SOURCE_TYPES:
                    subtype = EXTERNAL_SOURCE_TYPES[expected['issueControl']][1]
                    if number(child.get('CDOTypeId')) != subtype:
                        raise ValueError('批号或库存点的原生实际类型回显不符。')
                    for wire, field in (('fromLot', 'FromLot'), ('fromStockPoint', 'FromStockPoint')):
                        if wire in planned and child.get(field) != planned[wire]:
                            raise ValueError('外部来源追溯值与明确输入不符。')
                        if wire not in planned and child.get(field) not in (None, ''):
                            raise ValueError('服务回显加入了未明确提供的外部来源。')
            elif isinstance(value, dict):
                echoed = actual.get(label)
                if isinstance(echoed, dict) and echoed.get('UseROR', echoed.get('UseRor')) == 'false':
                    echoed = {**echoed, 'UseROR': False}
                if reference(echoed, revisioned=field == 'product', parent=field == 'bomLineItem') != value:
                    raise ValueError('非执行回显引用不匹配：'+label)
            elif number(actual.get(label)) != quantity(value):
                raise ValueError('非执行回显数量/模式不匹配：'+label)


async def preview_source_issue(container_name, source_container_name, product_name, product_revision, qty,
                               container_instance_id, source_container_instance_id, verify_serialization,
                               issue_difference_reason, issue_control, substitution=None):
    out = {'executable': False, 'complete': False, 'submitted': False, 'issue_control': issue_control,
           'source_checks_passed': False, 'serialization_verified': False,
           'blockers': ['来源冻结、现场可消费性及其他业务规则未验收。',
                        '正式执行须使用相同的不可变计划ID和摘要。'],
           'note': '当前读取不是一致性快照或库存预留；不执行投料，不转换为模式5。'}
    async def inspect():
        for name in (container_name, source_container_name, product_name, product_revision):
            if not isinstance(name, str) or not name.strip():
                raise ValueError('明确目标、来源和产品固定版本必填。')
        quantity(qty)
        if qty <= 0 or type(verify_serialization) is not bool or not isinstance(issue_difference_reason, str):
            raise ValueError('数量必须为有限正数，回显选项须为布尔值，差异原因须为名称。')
        for value in (container_instance_id, source_container_instance_id):
            if value is not None:
                identifier(value)
        target_result = json.loads(await get_container_details(container_name.strip(), container_instance_id))
        source_result = json.loads(await get_container_details(source_container_name.strip(), source_container_instance_id))
        target, target_ref = checked_status(target_result, container_name.strip(), container_instance_id)
        source, source_ref = checked_status(source_result, source_container_name.strip(), source_container_instance_id)
        if source_ref['instanceId'] == target_ref['instanceId']:
            raise ValueError('来源不能是目标自身。')
        selector = product_name.strip() if substitution else source_ref['name']
        requirement = json.loads(await get_component_requirement(target_ref['name'], selector, target_ref['instanceId']))
        out.update(target_status=target_result, source_status=source_result, requirement=requirement)
        sid = identifier(source_ref['instanceId'])
        async def rows(query):
            raw = await request('POST', '/api/AdHoc', base_url=CAMSTAR_QUERY_BASE_URL,
                                body={'queryText': query}, response_formatter=raw_json, retry_read_only=True)
            result = json.loads(raw)
            if not isinstance(result, list) or any(not isinstance(row, dict) for row in result):
                raise ValueError('来源固定查询未返回记录数组。')
            return result
        balances = await rows('SELECT TOP 2 ContainerId,ContainerName,ProductId,Qty,Qty2,UOMId,UOM2Id,Status,ParentContainerId '
                              f"FROM Container WHERE ContainerId='{sid}'")
        if len(balances) != 1:
            raise ValueError('来源余额记录缺失或不唯一。')
        if issue_control == 1:
            from tools.container_lifecycle import persistent_state
            from tools.production_reporting import sql_boolean
            serial_state = await persistent_state(sid)
            if (serial_state.get('ContainerName') != source_ref['name'] or number(serial_state.get('Status')) != 1
                    or number(serial_state.get('Qty')) != 1 or number(serial_state.get('ChildCount')) != 0
                    or serial_state.get('ParentContainerId') not in ('', None)
                    or serial_state.get('UOMId') != balances[0].get('UOMId')
                    or not sql_boolean(serial_state.get('InProcess'), '序列来源进站状态')
                    or sql_boolean(serial_state.get('InRework'), '序列来源返工状态')):
                raise ValueError('序列来源的持久状态、数量、单位或层级与当前要求不符。')
            checks = ('CurrentHoldCount', 'isCarrier', 'CarrierId', 'isTrackedCarrierId',
                      'IssuedToContainerId', 'ActivityWorkflowStatusId', 'ChangeCount')
            balances[0].update({k: serial_state[k] for k in checks})
        children = await rows(f"SELECT TOP 1 ContainerId FROM Container WHERE ParentContainerId='{sid}'")
        out.update(source_balance=balances[0], current_children=children)
        from tools.component_return_balance import demand_return_evidence
        evidence = await demand_return_evidence(requirement)
        if evidence is not None:
            out['return_evidence'] = evidence
        preview_inputs = (target, source, requirement, balances[0], children, qty)
        body, balance = build_preview(*preview_inputs, for_reason_selection=True, issue_control=issue_control,
                                      return_evidence=evidence, substitution=substitution)
        body = derived_request(body)
        product = body['serviceDetails'][0]['product']
        if product['name'] != product_name.strip() or product['revision'] != product_revision.strip():
            raise ValueError('需求/来源产品与明确输入版本不匹配。')
        out.update(source_checks_passed=True, stage='source_checked', quantity_context=balance)
        reason_name = issue_difference_reason.strip()
        if quantity(qty) < quantity(body['serviceDetails'][0]['qtyRequired']):
            from tools.component_issue_reasons import choose, select_for_request
            choices = await select_for_request(body)
            out.update(requires_difference_reason=True, difference_reasons=choices)
            if not reason_name:
                return
            reason = choose(choices, reason_name)
            with_reason, _ = build_preview(*preview_inputs, reason, issue_control=issue_control, return_evidence=evidence,
                                           substitution=substitution)
            body = derived_request(with_reason)
            out['difference_reason'] = reason
        elif reason_name:
            raise ValueError('完整首次投料无需差异原因。')
        out['request_preview'] = body
        if verify_serialization:
            params = dict(DERIVED_PREVIEW_PARAMS)
            if out.get('difference_reason'):
                params['$expand'] = params['$expand'].replace(';', ',IssueDifferenceReason;', 1)
            raw = await request('POST', '/api/ComponentIssue', base_url=CAMSTAR_SHOPFLOOR_BASE_URL,
                                body=body, params=params, response_formatter=raw_json)
            data = json.loads(raw.split('Response: ', 1)[-1])
            out['service_echo'] = data
            verify_echo(data, body)
            out.update(serialization_verified=True, stage='serialization_preview')
    try:
        await asyncio.wait_for(inspect(), 90)
    except (ValueError, TypeError, KeyError, AttributeError, asyncio.TimeoutError) as error:
        out['error'] = str(error) or '投料来源预览超时。'
    return encode(out)


@mcp.tool
async def preview_bulk_component_issue(container_name: str, source_container_name: str, product_name: str,
        product_revision: str, qty: Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)],
        container_instance_id: str | None = None, source_container_instance_id: str | None = None,
        verify_serialization: bool = False, issue_difference_reason: str = '',
        substitute_product_name: str = '', substitute_product_revision: str = '', substitution_reason: str = '') -> str:
    """模式2单来源预览。部分量可查询差异原因，退料后补投核对原生发退料净额。正式单次计划使用prepare_bulk_component_issue。"""
    from tools.component_issue_plans import resolve_substitution
    try:
        selected = await resolve_substitution(substitute_product_name, substitute_product_revision, substitution_reason)
        return await preview_source_issue(container_name, source_container_name, product_name, product_revision, qty,
            container_instance_id, source_container_instance_id, verify_serialization, issue_difference_reason, 2, selected)
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        return encode({'complete': False, 'submitted': False, 'error': str(exc)})


class DistributionTarget(BaseModel):
    container_name: str
    qty: Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
    container_instance_id: str | None = None


async def distribution_observation(source_container_name, product_name, product_revision, destinations,
                                   source_container_instance_id):
    if not 2 <= len(destinations) <= 8:
        raise ValueError('一次须明确选择2到8个目标容器。')
    results = []
    for destination in destinations:
        if not isinstance(destination, DistributionTarget):
            destination = DistributionTarget.model_validate(destination)
        raw = await preview_bulk_component_issue(destination.container_name, source_container_name,
            product_name, product_revision, destination.qty, destination.container_instance_id,
            source_container_instance_id)
        result = json.loads(raw)
        if (not result.get('source_checks_passed') or result.get('error') or result.get('requires_difference_reason')
                or result.get('return_evidence') is not None):
            raise ValueError(result.get('error') or '各目标须匹配首次完整需求。')
        results.append(result)
    first = results[0]
    baseline = first['source_balance']
    unit = first['quantity_context']['unit']
    if any(item['source_balance'] != baseline or item['quantity_context']['unit'] != unit for item in results):
        raise ValueError('逐目标核对时来源余额、身份或单位发生变化。')
    targets = [item['request_preview']['container'] for item in results]
    if len({identifier(target['instanceId']).casefold() for target in targets}) != len(targets):
        raise ValueError('每个分配目标须是不同容器。')
    quantities = [quantity(item['request_preview']['serviceDetails'][0]['actualQtyIssued']) for item in results]
    total = sum(quantities)
    available = number(baseline['Qty'])
    if total > available:
        raise ValueError('各目标本次数量合计超过观察到的来源余额。')
    return ({'complete': True, 'source_container_id': identifier(baseline['ContainerId']),
             'unit': unit, 'observed_available': str(available), 'requested_total': str(total),
             'projected_source_quantity': str(available - total),
             'destinations': [{**target, 'qty': str(amount)} for target, amount in zip(targets, quantities)]},
            results)


@mcp.tool
async def preview_component_distribution(source_container_name: str, product_name: str, product_revision: str,
        destinations: Annotated[list[DistributionTarget], Field(min_length=2, max_length=8)],
        source_container_instance_id: str | None = None, prepare_plan: bool = False) -> str:
    """核对模式2一源多目标的首次完整需求和合计余额。prepare_plan=true 时经原生非执行回显生成确认计划，使用 issue_components 单次提交，reconcile_component_issue 逐目标核实。"""
    out = {'complete': False, 'submitted': False, 'executable': False, 'service': 'ComponentDistribute'}
    try:
        args = source_container_name, product_name, product_revision, destinations, source_container_instance_id
        if prepare_plan:
            from tools.component_distribution import prepare_distribution
            return encode(await asyncio.wait_for(prepare_distribution(*args), 90))
        overview, _ = await asyncio.wait_for(distribution_observation(*args), 90)
        out.update(overview)
    except (ValueError, TypeError, KeyError, AttributeError, asyncio.TimeoutError) as exc:
        out['error'] = str(exc) or '分配预检超时。'
    return encode(out)
