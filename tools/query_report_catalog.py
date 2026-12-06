"""Modeling metadata and exact identity reads for query and report definitions."""
import re
from typing import Literal


Configuration = Literal[
    'UserQueries', 'UserQueryGroups', 'OnlineQuerySetups', 'WhereUsedConfigs',
    'HistoryViews', 'ReportTemplates', 'ReportMappingConfigs',
]
SERVICES = {
    'UserQueries': 'UserQueryMaint',
    'UserQueryGroups': 'UserQueryGroupMaint',
    'OnlineQuerySetups': 'OnlineQuerySetupMaint',
    'WhereUsedConfigs': 'WhereUsedConfigMaint',
    'HistoryViews': 'HistoryViewMaint',
    'ReportTemplates': 'ReportTemplateMaint',
    'ReportMappingConfigs': 'ReportMappingConfigMaint',
}
QUERY_TYPES = {'UserQueries': 7068, 'OnlineQuerySetups': 4751422}
QUERY_REFERENCE_TYPES = {'UserQuery': 'UserQueries', 'OnlineQuerySetup': 'OnlineQuerySetups', 'SPCQuery': 'SPCQueries'}
QUERY_ENTITIES = QUERY_TYPES.keys() | {'SPCQueries'}
COLLECTIONS = {
    'UserQueries': {'userQueryParameters': 'UserQueryParameters'},
    'OnlineQuerySetups': {'userQueryParameters': 'UserQueryParameters'},
    'WhereUsedConfigs': {'whereUsedConfigDetails': 'WhereUsedConfigDetails'},
    'HistoryViews': {'histViewDtls': 'HistViewDtls'},
}
MAINLINE_FIELD = ('histViewHistMainlineDtl', 'HistViewHistMainlineDtl')

# These values are identifiers in the native WhereUsed table/column mapping.
SQL_IDENTIFIER = r'(?:[A-Za-z_][A-Za-z0-9_$#]*|\[[A-Za-z_][A-Za-z0-9_$# ]*\])'
QUALIFIED_IDENTIFIER = re.compile(rf'{SQL_IDENTIFIER}(?:\.{SQL_IDENTIFIER}){{0,2}}')


def query_group_member(ref):
    subtype = ref.get('cdoTypeName') or 'UserQuery'
    try:
        return QUERY_REFERENCE_TYPES[subtype]
    except KeyError:
        raise ValueError('查询组成员须指定 UserQuery、OnlineQuerySetup 或 SPCQuery。') from None


def query_where(entity, ref):
    from tools.production_reporting import identifier
    from tools.quality import literal

    if entity == 'SPCQueries':
        from tools.quality_spc_config import SPC_QUERY_CDO_TYPE
        kind = SPC_QUERY_CDO_TYPE
    else:
        kind = QUERY_TYPES[entity]
    filters = [f'CDOTypeId={kind}']
    if ref.get('InstanceID'):
        filters.append('UserQueryId=' + literal(identifier(ref['InstanceID'])))
    if ref.get('Name'):
        filters.append('UserQueryName=' + literal(ref['Name']))
    return ' AND '.join(filters)


async def query_rows(entity, ref, offset=0, limit=2):
    from tools.production_reporting import identifier, query_rows as read_rows, sql_boolean

    rows = await read_rows(
        'SELECT UserQueryId,UserQueryName,Description,IsFrozen,ChangeCount FROM UserQuery WHERE ' + query_where(entity, ref)
        + f' ORDER BY UserQueryName,UserQueryId OFFSET {offset} ROWS FETCH NEXT {limit} ROWS ONLY'
    )
    columns = {'UserQueryId', 'UserQueryName', 'Description', 'IsFrozen', 'ChangeCount'}
    if len(rows) > limit or any(columns - row.keys() for row in rows):
        raise ValueError('查询定义分页未完整核实。')
    return [
        {'InstanceID': identifier(row['UserQueryId']), 'Name': row['UserQueryName'], 'Description': row['Description'],
         'IsFrozen': sql_boolean(row['IsFrozen'], '查询定义冻结'), 'ChangeCount': row['ChangeCount']}
        for row in rows
    ]


async def count_queries(entity):
    from tools.production_reporting import query_rows as read_rows, sql_number

    rows = await read_rows('SELECT COUNT_BIG(*) AS RecordCount FROM UserQuery WHERE ' + query_where(entity, {}))
    if len(rows) != 1:
        raise ValueError('查询定义总数未核实。')
    return sql_number(rows[0].get('RecordCount'), '查询定义总数', integer=True)
