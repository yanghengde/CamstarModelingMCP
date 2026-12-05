"""Strict incremental mode-5 payload; never write cumulative issued quantities."""
import math
import re
from decimal import Decimal
from tools.modeling_details import _has_next_link

PREVIEW_PARAMS = {'execute': 'false', '$select': 'Container,PreventOverIssue',
                  '$expand': 'ServiceDetails($select=BOMLineItem,Product,IssueControl,UOM,QtyRequired,ActualQtyIssued,ActualQty2Issued;$expand=Actuals)'}


def preview_params(body):
    params = dict(PREVIEW_PARAMS)
    line = body['serviceDetails'][0]
    if line.get('issueDifferenceReason'):
        params['$expand'] = params['$expand'].replace('ActualQty2Issued;', 'ActualQty2Issued,IssueDifferenceReason;')
    if 'uom2' in line:
        params['$expand'] = params['$expand'].replace('UOM,QtyRequired', 'UOM,UOM2,QtyRequired,Qty2Required')
    return params


def quantity(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError('Quantity must be a finite nonnegative JSON number.')
    return Decimal(str(value))


def reference(value, revisioned=False, parent=False):
    if not isinstance(value, dict):
        raise ValueError('Reference is missing.')
    identifier = value.get('InstanceId') or value.get('InstanceID')
    if (not isinstance(identifier, str) or not re.fullmatch('[0-9a-fA-F]{16}', identifier)
            or not isinstance(value.get('Name'), str) or not value['Name'].strip()):
        raise ValueError('Reference needs an explicit name and 16-digit identity.')
    out = {'name': value['Name'], 'instanceId': identifier}
    if revisioned:
        ror = value.get('UseROR', value.get('UseRor'))
        if not isinstance(value.get('Revision'), str) or not value['Revision'] or not (ror is None or ror is False):
            raise ValueError('An explicit fixed product revision is required.')
        out['revision'] = value['Revision']
    if parent:
        owner = value.get('Parent')
        identifier = (owner.get('InstanceId') or owner.get('InstanceID')) if isinstance(owner, dict) else None
        if not isinstance(identifier, str) or not re.fullmatch('[0-9a-fA-F]{16}', identifier):
            raise ValueError('Material line parent identity is required.')
        out['parent'] = {'instanceId': identifier}
    return out


def apply_substitution(row, actual, substitution):
    if substitution is None:
        return
    if (row.get('AllowSubstitution') is not True or _has_next_link(row)
            or not isinstance(row.get('ProductSubstitutes'), list)):
        raise ValueError('需求未允许替代，或可用替代料集合不完整。')
    substitute = reference(substitution['product'], revisioned=True)
    if (substitute == actual['product']
            or sum(reference(candidate, revisioned=True) == substitute for candidate in row['ProductSubstitutes']) != 1):
        raise ValueError('替代料固定版本未在此需求的可用替代料中唯一匹配。')
    actual.update(product=substitute, substitutionReason=reference(substitution['reason']))


def _build_quantity_issue(requirement, qty, difference_reason=None, selection_only=False, return_evidence=None,
                          qty2=None, substitution=None):
    if requirement.get('status') != 'matched' or requirement.get('complete') is not True:
        raise ValueError('A complete matched requirement is required.')
    data = requirement['data']; row = data['IssueDetails']
    requested = quantity(qty)
    if type(row.get('IssueControl')) is not int or row['IssueControl'] != 5:
        raise ValueError('Only quantity-only mode 5 is supported.')
    required = quantity(row.get('QtyRequired'))
    from tools.component_return_balance import effective_issued
    issued = effective_issued(row, return_evidence)
    pending = quantity(row.get('ActualQtyIssued'))
    remaining = quantity(row.get('NetQtyRequired'))
    if pending != 0 or issued > required or remaining != required-issued-pending:
        raise ValueError('Demand balance is inconsistent, contains pending actuals, or exceeds supported requirements.')
    if requested <= 0 or requested > remaining:
        raise ValueError('Requested increment must be positive and must not exceed current net requirement.')
    if requested < required and difference_reason is None and not selection_only:
        raise ValueError('Partial issue requires an explicitly selected difference reason.')
    if requested == required and difference_reason is not None:
        raise ValueError('Full-demand issue does not accept an unused difference reason.')
    required2, remaining2, issued2, pending2 = (quantity(row.get(field)) for field in
                                                ('Qty2Required', 'NetQty2Required', 'Qty2Issued', 'ActualQty2Issued'))
    if qty2 is None:
        if any((required2, remaining2, issued2, pending2)):
            raise ValueError('Secondary quantities require an explicit qty2 in a full first issue.')
    elif (required2 <= 0 or quantity(qty2) != required2 or remaining2 != required2 or issued2 or pending2
          or requested != required or issued or row.get('RemovalHistoryDetails') != [] or return_evidence is not None):
        raise ValueError('双单位投料限两种数量均为正且满足首次完整需求，无历史退料及待处理量。')
    if type(row.get('ValidateQtyDifference')) is not bool:
        raise ValueError('Quantity difference rule is unknown.')
    target = reference(data['ParentContainer'])
    product = reference(row['Product'], revisioned=True)
    line = reference(row['BOMLineItem'], parent=True)
    unit = reference(row['UOM'])
    actual = {'product': product, 'toContainer': target, 'qtyIssued': qty, 'qty2Issued': 0}
    result = {'container': target, 'preventOverIssue': True, 'serviceDetails': [{
        'bomLineItem': line, 'product': product, 'issueControl': 5, 'uom': unit,
        'qtyRequired': row['QtyRequired'], 'actualQtyIssued': qty, 'actualQty2Issued': 0,
        'actuals': [actual]}]}
    if qty2 is not None:
        unit2 = reference(row.get('UOM2'))
        result['serviceDetails'][0].update(uom2=unit2, qty2Required=row['Qty2Required'], actualQty2Issued=qty2)
        actual['qty2Issued'] = qty2
    if difference_reason is not None:
        reason = reference(difference_reason)
        result['serviceDetails'][0]['issueDifferenceReason'] = reason
        actual['issueDifferenceReason'] = reason
    if substitution is not None and _has_next_link(requirement):
        raise ValueError('替代料需求集合含后续页。')
    apply_substitution(row, actual, substitution)
    return result


def build_quantity_issue(requirement, qty, difference_reason=None, return_evidence=None, *, qty2=None, substitution=None):
    return _build_quantity_issue(requirement, qty, difference_reason, return_evidence=return_evidence, qty2=qty2,
                                 substitution=substitution)


EXTERNAL_SOURCE_TYPES = {3: ('LotStock', 6550, 6940), 4: ('Stock', 6560, 6943)}


def build_external_issue(requirement, qty, mode, lot=None, stock_point=None, difference_reason=None, *,
                         selection_only=False, return_evidence=None, substitution=None):
    """Use the native lot or stock-point subtype for its external tracking fields."""
    if requirement.get('complete') is not True or requirement.get('status') != 'matched' or _has_next_link(requirement):
        raise ValueError('外部物料来源须匹配完整的单条需求。')
    data = requirement['data']; row = data['IssueDetails']
    if type(mode) is not int or mode not in EXTERNAL_SOURCE_TYPES or type(row.get('IssueControl')) is not int or row['IssueControl'] != mode:
        raise ValueError('需求行发料模式与明确指定的批号或库存点模式不符。')
    if (mode == 3 and lot is None) or (mode == 4 and (lot is not None or stock_point is None)):
        raise ValueError('模式3须提供批号，模式4须只提供库存点。')
    actual_fields = {}
    for key, value in (('fromLot', lot), ('fromStockPoint', stock_point)):
        if value is not None:
            if not isinstance(value, str) or not value or value != value.strip() or any(ord(c) < 32 for c in value):
                raise ValueError('批号和库存点须提供明确的单行标识。')
            actual_fields[key] = value
    required = quantity(row.get('QtyRequired'))
    requested = quantity(qty)
    remaining = quantity(row.get('NetQtyRequired'))
    from tools.component_return_balance import effective_issued
    if (requested <= 0 or requested > remaining or remaining != required - effective_issued(row, return_evidence)
            or type(row.get('ValidateQtyDifference')) is not bool
            or any(quantity(row.get(field)) != 0 for field in ('ActualQtyIssued',
                       'Qty2Required', 'NetQty2Required', 'Qty2Issued', 'ActualQty2Issued'))):
        raise ValueError('批号及库存点投料要求本次增量不超过已核实净需求，且无待处理量或第二数量。')
    if requested < required and difference_reason is None and not selection_only:
        raise ValueError('部分量及补投须明确选择该批号或库存点投料的差异原因。')
    if requested == required and difference_reason is not None:
        raise ValueError('完整首次投料无需差异原因。')
    target = reference(data['ParentContainer'])
    product = reference(row['Product'], revisioned=True)
    subtype = EXTERNAL_SOURCE_TYPES[mode][0]
    actual = {'@odata.type': '#shopfloor.Actuals' + subtype, 'product': product, 'toContainer': target,
              'qtyIssued': qty, 'qty2Issued': 0, **actual_fields}
    apply_substitution(row, actual, substitution)
    line = {
        '@odata.type': '#shopfloor.IssueDetails' + subtype, 'bomLineItem': reference(row['BOMLineItem'], parent=True),
        'product': product, 'issueControl': mode, 'uom': reference(row['UOM']), 'qtyRequired': row['QtyRequired'],
        'actualQtyIssued': qty, 'actualQty2Issued': 0, 'actuals': [actual],
    }
    if difference_reason is not None:
        line['issueDifferenceReason'] = reference(difference_reason)
        actual['issueDifferenceReason'] = line['issueDifferenceReason']
    return {'container': target, 'preventOverIssue': True, 'serviceDetails': [line]}


def reason_selection_body(requirement, qty, return_evidence=None, *, substitution=None):
    """Read-only selection context; no reason is guessed or selected here."""
    required = requirement['data']['IssueDetails']['QtyRequired']
    if not 0 < quantity(qty) < quantity(required):
        raise ValueError('Difference reason selection requires a positive increment smaller than the original requirement.')
    return _build_quantity_issue(requirement, qty, selection_only=True, return_evidence=return_evidence,
                                 substitution=substitution)


def quantity_context(snapshot):
    """Review-only original balance and incremental intent, never a server field."""
    from tools.component_return_balance import effective_issued
    row = snapshot['constraints']
    issued = effective_issued(row, snapshot.get('return_evidence'))
    remaining = quantity(row['NetQtyRequired'])
    requested = quantity(snapshot['body']['serviceDetails'][0]['actualQtyIssued'])
    result = {'scope': 'post_return_issue' if snapshot.get('return_evidence') else 'incremental_issue' if issued > 0 else 'first_issue',
            'required': str(quantity(row['QtyRequired'])), 'cumulative_issued_before': str(issued),
            'net_required_before': str(remaining), 'quantity_this_request': str(requested),
            'projected_cumulative_issued': str(issued+requested), 'projected_net_required': str(remaining-requested),
            'note': '预测仅供审阅；实际提交及历史仍须由服务端校验，不把累计量写回请求。'}
    if snapshot.get('return_evidence'):
        result['gross_issued'] = snapshot['return_evidence']['gross_issued']
        result['returned'] = snapshot['return_evidence']['returned']
    line = snapshot['body']['serviceDetails'][0]
    if 'uom2' in line:
        result.update(quantity2_this_request=str(quantity(line['actualQty2Issued'])), unit2=line['uom2'],
                      projected_net_required2='0')
    if snapshot.get('substitution'):
        actual = line['actuals'][0]
        result.update(actual_product=actual['product'], substitution_reason=actual['substitutionReason'])
    return result


def verify_quantity_echo(response, body):
    """Only serialization proof, not execution or eligibility proof."""
    data = response.get('data', response)
    if response.get('error') or response.get('ErrorCode') or not isinstance(data, dict) or _has_next_link(response):
        raise ValueError('Service preview returned an error.')

    def echo_ref(value, revisioned=False, parent=False):
        if isinstance(value, dict):
            value = dict(value)
            ror = value.get('UseROR', value.get('UseRor'))
            if ror == 'false':
                value['UseROR'] = False
        return reference(value, revisioned, parent)

    def echo_number(value):
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise ValueError('Invalid echoed quantity.')
        try:
            parsed = Decimal(str(value))
        except ArithmeticError:
            raise ValueError('Invalid echoed quantity.') from None
        if not parsed.is_finite() or parsed < 0:
            raise ValueError('Invalid echoed quantity.')
        return parsed

    flag = data.get('PreventOverIssue')
    if echo_ref(data.get('Container')) != body['container'] or not (flag is True or type(flag) is str and flag == 'true'):
        raise ValueError('Target or over-issue prevention changed.')
    rows = data.get('ServiceDetails')
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError('Exactly one echoed requirement is required.')
    row = rows[0]; expected = body['serviceDetails'][0]
    for field, key, rev, parent in [('Product', 'product', True, False), ('BOMLineItem', 'bomLineItem', False, True), ('UOM', 'uom', False, False)]:
        if echo_ref(row.get(field), rev, parent) != expected[key]:
            raise ValueError('Requirement reference changed: ' + field)
    for field, key in [('QtyRequired', 'qtyRequired'), ('ActualQtyIssued', 'actualQtyIssued'), ('ActualQty2Issued', 'actualQty2Issued'), ('IssueControl', 'issueControl')]:
        if echo_number(row.get(field)) != Decimal(str(expected[key])):
            raise ValueError('Requirement amount/mode changed: ' + field)
    actuals = row.get('Actuals')
    if not isinstance(actuals, list) or len(actuals) != 1:
        raise ValueError('Exactly one nested actual is required.')
    actual = actuals[0]; expected = expected['actuals'][0]
    if (echo_ref(actual.get('Product'), True) != expected['product']
            or echo_ref(actual.get('ToContainer')) != expected['toContainer']
            or echo_number(actual.get('QtyIssued')) != Decimal(str(expected['qtyIssued']))
            or echo_number(actual.get('Qty2Issued')) != quantity(expected['qty2Issued'])):
        raise ValueError('Nested actual product, target or quantity changed.')
    line = body['serviceDetails'][0]
    if 'uom2' in line and (echo_ref(row.get('UOM2')) != line['uom2']
                           or echo_number(row.get('Qty2Required')) != quantity(line['qty2Required'])):
        raise ValueError('Secondary quantity requirement or unit changed.')
    if 'substitutionReason' in expected and echo_ref(actual.get('SubstitutionReason')) != expected['substitutionReason']:
        raise ValueError('替代原因未匹配实际投料回显。')
    reason = body['serviceDetails'][0].get('issueDifferenceReason')
    if reason is not None:
        if echo_ref(row.get('IssueDifferenceReason')) != reason or echo_ref(actual.get('IssueDifferenceReason')) != reason:
            raise ValueError('Selected difference reason was not echoed at both requirement and actual levels.')
    return True
