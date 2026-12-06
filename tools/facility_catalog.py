"""Modeling metadata for shop-floor, notification and compliance configuration."""
from ipaddress import ip_address
from typing import Literal
from urllib.parse import urlsplit


Configuration = Literal[
    'PhysicalPositions', 'Sites', 'Teams', 'Terminals', 'NotificationTargets', 'EMailNotifications',
    'RegulatoryAgencies', 'RegulatoryReportTypes', 'MasterDataCatalogs',
]
SERVICES = {
    'PhysicalPositions': 'PhysicalPositionMaint', 'Sites': 'SiteMaint', 'Teams': 'TeamMaint',
    'Terminals': 'TerminalMaint', 'NotificationTargets': 'NotificationTargetMaint',
    'EMailNotifications': 'EMailNotificationMaint', 'RegulatoryAgencies': 'RegulatoryAgencyMaint',
    'RegulatoryReportTypes': 'RegulatoryReportTypeMaint', 'MasterDataCatalogs': 'MasterDataCatalogMaint',
}
COLLECTIONS = {
    'RegulatoryAgencies': {'regulatoryReportMap': 'RegulatoryReportMap'},
    'MasterDataCatalogs': {'masterDataCatalogDtl': 'MasterDataCatalogDtl'},
}
TERMINAL_PROFILE = 'UIPortalProfile'
SITE_FIELDS = ('InstanceID', 'Name', 'Description', 'Notes', 'IsFrozen', 'InstanceLocked',
               'URL', 'User', 'DefaultDataTransport', 'EMailTransport')
SITE_PASSWORD_PREFIX = 'CAMSTAR_SITE_PASSWORD_'
SITE_CA_VARIABLE = 'CAMSTAR_SITE_CA_FILE'
REFERENCES = {
    'Sites': {'user': 'Employees', 'defaultDataTransport': 'DataTransports', 'eMailTransport': 'SMTPTransports'},
    'Terminals': {
        'operation': 'Operations', 'resource': 'Resources', 'spec': 'Specs', 'workCenter': 'WorkCenters',
        'portalMenuDefinition': 'PortalMenuDefinitions', 'portalMobileMenuDefinition': 'PortalMenuDefinitions',
        'portalV8MenuDefinition': 'PortalMenuDefinitions',
    },
    'RegulatoryAgencies': {'decisionTreePageFlow': 'UIPageFlows'},
}
REGULATORY_MAP_REFERENCES = {'regulatoryReportType': 'RegulatoryReportTypes', 'reportMappingConfig': 'ReportMappingConfigs'}
NOTIFICATION_TYPES = {'NotificationTargets': 6918, 'EMailNotifications': 6923}


def valid_site_url(value):
    if not isinstance(value, str) or not value or any(ch.isspace() or ord(ch) < 32 for ch in value):
        return False
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError:
        return False
    return (url.scheme in {'http', 'https'} and bool(url.hostname) and port != 0 and '\\' not in value
            and url.username is None and url.password is None and not url.query and not url.fragment)


def validate_terminal_address(value):
    try:
        ip_address(value)
    except (ValueError, TypeError):
        raise ValueError('ipAddress 须为有效的 IPv4 或 IPv6 地址。') from None


def notification_filter(entity, ref):
    from tools.production_reporting import identifier
    from tools.quality import literal

    filters = [f'CDOTypeId={NOTIFICATION_TYPES[entity]}']
    if ref.get('InstanceID'):
        filters.append('NotificationTargetId=' + literal(identifier(ref['InstanceID'])))
    if ref.get('Name'):
        filters.append('NotificationTargetName=' + literal(ref['Name']))
    return ' AND '.join(filters)


async def notification_rows(entity, ref, offset=0, limit=2):
    from tools.production_reporting import identifier, query_rows, sql_boolean

    rows = await query_rows(
        'SELECT NotificationTargetId AS InstanceID,NotificationTargetName AS Name,'
        'Description,IsFrozen,ChangeCount FROM NotificationTarget WHERE ' + notification_filter(entity, ref)
        + f' ORDER BY NotificationTargetName,NotificationTargetId OFFSET {offset} ROWS FETCH NEXT {limit} ROWS ONLY'
    )
    if len(rows) > limit or any({'InstanceID', 'Name', 'Description', 'IsFrozen', 'ChangeCount'} - row.keys()
                               for row in rows):
        raise ValueError('通知配置分页未完整核实。')
    return [
        {'InstanceID': identifier(row['InstanceID']), 'Name': row['Name'], 'Description': row['Description'],
         'IsFrozen': sql_boolean(row['IsFrozen'], '通知配置冻结'), 'ChangeCount': row['ChangeCount']}
        for row in rows
    ]


async def count_notifications(entity):
    from tools.production_reporting import query_rows, sql_number

    rows = await query_rows('SELECT COUNT_BIG(*) AS RecordCount FROM NotificationTarget WHERE '
                            + notification_filter(entity, {}))
    if len(rows) != 1:
        raise ValueError('通知配置总数未核实。')
    return sql_number(rows[0].get('RecordCount'), '通知配置总数', integer=True)
