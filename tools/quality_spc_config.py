"""Bounded inspection of one chart's persisted native SPC dependencies."""
import json
import re
from decimal import Decimal, InvalidOperation

from config import CAMSTAR_QUERY_BASE_URL
from core.http_client import request
from tools import quality as q, quality_inspection as inspection, quality_spc_annotations as annotations
from tools.collection_submission import digest
from tools.modeling_details import raw_json, _has_next_link


DEPENDENCIES = {
    'chart_type': ('SPCChartTypeId', 'A_SPCChart', 'SPCChartId'),
    'rules': ('SPCRulesId', 'A_SPCRules', 'SPCRulesId'),
    'connection': ('SPCConnectionId', 'A_SPCConnection', 'SPCConnectionId'),
    'query': ('SPCQueryId', 'UserQuery', 'UserQueryId'),
}
# SPCQuery shares UserQuery storage with other query types in the standard model.
SPC_QUERY_CDO_TYPE = 4751424
CHART_FLAGS = ('IsFrozen', 'RecordAgainstCustomSPCDataSrc', 'TriggerOCAPs', 'RequireAnnotation')
CHART_FIELDS = (
    'SPCChartDefId,SPCChartDefName,ChangeCount,SPCChartTypeId,SPCRulesId,SPCQueryId,SPCConnectionId,'
    'IsFrozen,RecordAgainstCustomSPCDataSrc,TriggerOCAPs,RequireAnnotation,'
    "CASE WHEN NULLIF(EmailNotification,'') IS NULL AND NULLIF(EMailMessageId,'') IS NULL THEN 0 ELSE 1 END AS NotificationConfigured,"
    "CASE WHEN NULLIF(PutContainerOnHoldId,'') IS NULL THEN 0 ELSE 1 END AS HoldConfigured,"
    "CASE WHEN NULLIF(SetResourceStatusId,'') IS NULL THEN 0 ELSE 1 END AS ResourceStatusConfigured,"
    "CASE WHEN NULLIF(ChartProperties,'') IS NULL THEN 0 ELSE 1 END AS RulePathConfigured"
)
CHART_PRESENCE_FLAGS = ('NotificationConfigured', 'HoldConfigured', 'ResourceStatusConfigured', 'RulePathConfigured')
COLLECTIONS = {
    'chart_parameters': ('SPCChartParams', 'SPCChartParamsId'),
    'query_parameters': ('SPCChartQueryParams', 'SPCChartQueryParamsId'),
    'rule_members': ('SPCRuleViolations', 'SPCRulesViolationsId'),
}
DEPENDENCY_NAMES = {
    'chart_type':'SPCChartName', 'rules':'SPCRulesName',
    'connection':'SPCConnectionName', 'query':'UserQueryName',
}
CONTROL_PARAMETER_NAMES = {'lcl': 'lcl', 'cl': 'center', 'ucl': 'ucl'}


def optional_id(value, label):
    return None if value in ('', None) else annotations.iid(value, label)


def binary_flag(value, label):
    parsed = inspection.wire_int(value, label)
    if parsed not in (0, 1):
        raise ValueError(label+'须为0或1。')
    return parsed == 1


async def read_chart(name, chart_id):
    where = 'SPCChartDefId='+q.literal(chart_id) if chart_id else 'SPCChartDefName='+q.literal(name)
    rows = await q.sql_rows('SELECT TOP 2 '+CHART_FIELDS+' FROM SPCChartDef WHERE '+where, 2)
    if not rows:
        return None
    if len(rows) != 1:
        raise ValueError('SPC图名称或持久ID未唯一解析。')
    row = rows[0]
    key = annotations.iid(row['SPCChartDefId'], 'SPC图ID')
    actual_name = q.text(row['SPCChartDefName'], 'SPC图名称')
    if (chart_id is not None and key != chart_id) or (name is not None and actual_name != name):
        raise ValueError('SPC图的名称与持久ID不符。')
    return {
        'id': key, 'name': actual_name, 'change_count': inspection.wire_int(row['ChangeCount'], 'SPC图变更计数'),
        'references': {field: optional_id(row[field],field)
                       for field in ('SPCChartTypeId','SPCRulesId','SPCQueryId','SPCConnectionId')},
        'flags': {field: inspection.wire_bool(row[field],field,nullable=True) for field in CHART_FLAGS}
                 | {field: binary_flag(row[field],field) for field in CHART_PRESENCE_FLAGS},
    }


async def read_dependency(name, key):
    if key is None:
        return {'state': 'not_configured'}
    _, table, field = DEPENDENCIES[name]
    extra = {
        'connection': ",CASE WHEN NULLIF(SPCApiUrl,'') IS NULL THEN 0 ELSE 1 END AS EndpointConfigured",
        'query': ',CDOTypeId',
    }.get(name, '')
    rows = await q.sql_rows(f'SELECT TOP 2 {field},ChangeCount,IsFrozen{extra} FROM {table} WHERE {field}='+q.literal(key), 2)
    if not rows:
        return {'id': key, 'state': 'missing_reference'}
    if len(rows) != 1 or annotations.iid(rows[0][field],field) != key:
        raise ValueError('SPC配置依赖持久身份不符。')
    row = rows[0]
    if name == 'query' and inspection.wire_int(row['CDOTypeId'], 'SPC查询类型') != SPC_QUERY_CDO_TYPE:
        return {'id': key, 'state': 'wrong_type'}
    result = {'id': key, 'state': 'present', 'change_count': inspection.wire_int(row['ChangeCount'],field),
              'is_frozen': inspection.wire_bool(row['IsFrozen'],field,nullable=True)}
    if name == 'connection':
        result['endpoint_configured'] = binary_flag(row['EndpointConfigured'], 'SPC引擎地址配置')
    return result


async def read_members(name, parent):
    if parent is None:
        return None
    table, field = COLLECTIONS[name]
    extra = {
        'chart_parameters': ',m.IsDynamic',
        'query_parameters': ",CASE WHEN NULLIF(m.DynamicValue,'') IS NULL THEN 0 ELSE 1 END AS DynamicConfigured",
        'rule_members': ',m.SPCViolationId,v.SPCRuleViolationId,v.ChangeCount AS ViolationChangeCount,v.IsFrozen AS ViolationFrozen',
    }[name]
    join = ' LEFT JOIN SPCViolation v ON v.SPCRuleViolationId=m.SPCViolationId' if name == 'rule_members' else ''
    rows = await q.sql_rows(f'SELECT TOP 101 m.{field},m.ParentId,m.ChangeCount,m.IsFrozen{extra} FROM {table} m'+join
                            +' WHERE m.ParentId='+q.literal(parent)+f' ORDER BY m.{field}', 101)
    if len(rows) > 100:
        raise ValueError('SPC配置清单超过100项，不能使用部分清单。')
    members = {}
    for row in rows:
        key = annotations.iid(row[field],field)
        if annotations.iid(row['ParentId']) != parent or key in members:
            raise ValueError('SPC配置成员父关联不符或重复。')
        members[key] = {'id': key, 'change_count': inspection.wire_int(row['ChangeCount'],field),
                        'is_frozen': inspection.wire_bool(row['IsFrozen'],field,nullable=True)}
        if name == 'rule_members':
            violation = annotations.iid(row['SPCViolationId'], '规则违例定义ID')
            resolved = optional_id(row['SPCRuleViolationId'], '违例定义持久ID')
            if resolved is not None and resolved != violation:
                raise ValueError('规则成员与违例定义持久身份不符。')
            members[key].update(violation_id=violation, violation_reference_resolved=resolved is not None)
            if resolved is not None:
                members[key]['violation_change_count'] = inspection.wire_int(row['ViolationChangeCount'],'违例定义变更计数')
                members[key]['violation_is_frozen'] = inspection.wire_bool(row['ViolationFrozen'],'违例定义冻结状态',nullable=True)
        elif name == 'chart_parameters':
            members[key]['dynamic'] = inspection.wire_bool(row['IsDynamic'],'图参数动态标志',nullable=True)
        else:
            members[key]['dynamic'] = binary_flag(row['DynamicConfigured'], '查询参数动态配置')
    return list(members.values())


async def snapshot(chart):
    references = chart['references']
    dependencies = {}
    for name, (field, _, _) in DEPENDENCIES.items():
        dependencies[name] = await read_dependency(name, references[field])
    members = {
        'chart_parameters': await read_members('chart_parameters', chart['id']),
        'query_parameters': await read_members('query_parameters', chart['id']),
        'rule_members': await read_members('rule_members', references['SPCRulesId']),
    }
    return {'chart': chart, 'dependencies': dependencies, 'members': members}


async def chart_readiness(name, chart_id):
    name = q.text(name,'SPC图名称') if name is not None else None
    chart_id = annotations.iid(chart_id,'SPC图ID') if chart_id is not None else None
    chart = await read_chart(name, chart_id)
    if chart is None:
        return {'state': 'not_found', 'complete': True, 'blockers': ['chart_not_found']}
    first = await snapshot(chart)
    if await snapshot(chart) != first or await read_chart(name, chart_id) != chart:
        raise ValueError('读取期间SPC图、依赖或配置清单发生变化。')
    blockers = []
    for name, dependency in first['dependencies'].items():
        if dependency['state'] != 'present':
            blockers.append(name+'_'+dependency['state'])
        elif dependency['is_frozen'] is not False:
            blockers.append(name+'_frozen_or_unknown')
    if first['dependencies']['connection'].get('endpoint_configured') is False:
        blockers.append('connection_endpoint_not_configured')
    if first['members']['rule_members'] == []:
        blockers.append('rule_member_list_empty')
    if any(not member['violation_reference_resolved'] or member.get('violation_is_frozen') is not False
           for member in first['members']['rule_members'] or []):
        blockers.append('violation_reference_missing_frozen_or_unknown')
    if any(member['is_frozen'] is not False for members in first['members'].values() if members is not None for member in members):
        blockers.append('configuration_member_frozen_or_unknown')
    if any(member['dynamic'] is not False for group in ('chart_parameters','query_parameters') for member in first['members'][group]):
        blockers.append('dynamic_parameters_require_runtime_resolution')
    flags = chart['flags']
    if flags['IsFrozen'] is not False:
        blockers.append('chart_frozen_or_unknown')
    if flags['RecordAgainstCustomSPCDataSrc'] is not False:
        blockers.append('custom_data_source_or_unknown')
    if any(flags[field] is not False for field in ('TriggerOCAPs','RequireAnnotation','NotificationConfigured','HoldConfigured','ResourceStatusConfigured')):
        blockers.append('side_effect_or_annotation_review_required')
    return {'state': 'observed', 'complete': True, **first, 'configuration_digest': digest(first),
            'blockers': blockers, 'parameter_values_verified': False, 'compiled_rules_verified': False,
            'native_control_limits_verified': False, 'native_engine_result_verified': False,
            'ready_for_native_execution': False}


def numeric_control_values(rows):
    """Expose only known numeric chart parameters, never free-form values."""
    values = {}
    found = set()
    for raw in rows:
        if not isinstance(raw, str) or len(raw) > 2048 or '=' not in raw:
            raise ValueError('原生 SPC 参数回显格式无效。')
        name, value = raw.split('=', 1)
        mapped = CONTROL_PARAMETER_NAMES.get(name.strip().casefold())
        if mapped is None:
            continue
        if mapped in found:
            raise ValueError('原生 SPC 控制限参数重复。')
        found.add(mapped)
        value = value.strip()
        if not re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?', value) or len(value)>80:
            continue
        try:
            number = Decimal(value)
        except InvalidOperation:
            continue
        if number.is_finite():
            values[mapped] = value
    valid = values.keys() == {'lcl','center','ucl'} and Decimal(values['lcl']) < Decimal(values['center']) < Decimal(values['ucl'])
    return {'values':values, 'ordered_triplet':valid, 'effective_control_limits_verified':False}


async def descriptive_snapshot(graph):
    chart = graph['chart']
    key = chart['id']
    rows = await q.sql_rows(
        'SELECT TOP 2 SPCChartDefId,ChangeCount,ChartType,ChartVariable,IsNewSPC,SPCChartDisplayOption '
        'FROM SPCChartDef WHERE SPCChartDefId='+q.literal(key), 2)
    if len(rows)!=1 or rows[0]['SPCChartDefId']!=key or inspection.wire_int(rows[0]['ChangeCount'],'图版本')!=chart['change_count']:
        raise ValueError('SPC图显示配置已变化。')
    names = {}
    for kind, dep in graph['dependencies'].items():
        if dep['state'] != 'present':
            continue
        _, table, pk = DEPENDENCIES[kind]
        field = DEPENDENCY_NAMES[kind]
        item = await q.sql_rows(f'SELECT TOP 2 {pk},ChangeCount,{field} FROM {table} WHERE {pk}='+q.literal(dep['id']), 2)
        if len(item)!=1 or item[0][pk]!=dep['id'] or inspection.wire_int(item[0]['ChangeCount'],'依赖版本')!=dep['change_count']:
            raise ValueError('SPC图依赖在读取期间变化。')
        names[kind] = q.text(item[0][field],'SPC配置名称',255)
    ids = {item['violation_id'] for item in graph['members']['rule_members'] or () if item['violation_reference_resolved']}
    rules = []
    if ids:
        found = await q.sql_rows('SELECT TOP 101 SPCRuleViolationId,SPCRuleViolationName,ChangeCount,IsFrozen FROM SPCViolation '
                                 'WHERE SPCRuleViolationId IN ('+','.join(q.literal(v) for v in sorted(ids))
                                 +') ORDER BY SPCRuleViolationId',101)
        if len(found)!=len(ids) or {item['SPCRuleViolationId'] for item in found}!=ids:
            raise ValueError('SPC规则成员明细未完整返回。')
        versions = {item['violation_id']:item['violation_change_count'] for item in graph['members']['rule_members']
                    if item['violation_reference_resolved']}
        for item in found:
            iid=item['SPCRuleViolationId']
            if inspection.wire_int(item['ChangeCount'],'规则成员版本')!=versions[iid]:
                raise ValueError('SPC规则成员在读取期间变化。')
            rules.append({'id':iid,'name':q.text(item['SPCRuleViolationName'],'规则成员名称',255),
                          'frozen':inspection.wire_bool(item['IsFrozen'],'规则成员冻结',nullable=True)})
    control_rows = await q.sql_rows(
        "SELECT TOP 4 SPCChartParamsId,ParamName,ParamValue,IsDynamic,IsFrozen FROM SPCChartParams WHERE ParentId="
        +q.literal(key)+" AND LOWER(ParamName) IN ('lcl','cl','ucl') ORDER BY SPCChartParamsId",4)
    if len(control_rows)>3:
        raise ValueError('已保存的控制限参数超过唯一组范围。')
    mapped_ids={item['id'] for item in graph['members']['chart_parameters']}
    for item in control_rows:
        if annotations.iid(item['SPCChartParamsId']) not in mapped_ids:
            raise ValueError('已保存的控制限参数不属于当前图版本。')
    controls=numeric_control_values([item['ParamName']+'='+str(item['ParamValue'])
        for item in control_rows if inspection.wire_bool(item['IsDynamic'],'动态标志',nullable=True) is False
        and inspection.wire_bool(item['IsFrozen'],'冻结标志',nullable=True) is False])
    return {'chart_type_text':rows[0].get('ChartType'),'chart_variable':rows[0].get('ChartVariable'),
            'inline_spc_configured':inspection.wire_bool(rows[0].get('IsNewSPC'),'Inline SPC',nullable=True),
            'chart_display_option':rows[0].get('SPCChartDisplayOption'), 'dependency_names':names,
            'rule_definitions':rules,'stored_control_parameter_candidates':controls}


async def runtime_parameters(graph, container=None):
    chart=graph['chart']
    body={'spcChartDef':{'name':chart['name'],'instanceId':chart['id']}}
    fields='SPCChartDef,DynamicParamsString,SPCChartQueryParamsString'
    if container:
        body['container']=container
        fields+=',Container'
    outer=json.loads(await request('POST','/api/ProcessSPCChartDynamicParams',body=body,
        params={'execute':'false','$select':fields},base_url=CAMSTAR_QUERY_BASE_URL,response_formatter=raw_json))
    data=outer.get('data',outer) if isinstance(outer,dict) else None
    if (not isinstance(data,dict) or outer.get('error') or outer.get('ErrorCode') or data.get('error')
            or data.get('ErrorCode') or _has_next_link(outer)):
        raise ValueError('原生 SPC 参数解析回显不可用。')
    for field, ref in (('SPCChartDef',body['spcChartDef']),('Container',container)):
        if ref and (annotations.iid(q.identifier(data.get(field)))!=ref['instanceId'] or data[field].get('Name')!=ref['name']):
            raise ValueError('SPC 参数解析回显图表或容器身份不符。')
    values={name:data.get(name) for name in ('DynamicParamsString','SPCChartQueryParamsString')}
    if any(not isinstance(rows,list) or len(rows)>100 or any(not isinstance(row,str) or len(row)>2048 for row in rows)
           for rows in values.values()):
        raise ValueError('原生 SPC 图参数或查询参数回显不完整。')
    return {'source':'Query/ProcessSPCChartDynamicParams','scope':'chart_and_container' if container else 'chart',
            'chart_parameter_count':len(values['DynamicParamsString']),
            'query_parameter_count':len(values['SPCChartQueryParamsString']),
            'resolved_control_parameter_candidates':numeric_control_values(values['DynamicParamsString']),
            'engine_executed':False,'compiled_rules_verified':False,'effective_control_limits_verified':False}
