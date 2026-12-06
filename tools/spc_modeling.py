"""Native SPC configuration metadata and credential-bearing Modeling writes."""
import os
import re
import ssl
from typing import Literal
from urllib.parse import urlsplit

import httpx

from config import CAMSTAR_BASE_URL, CAMSTAR_TIMEOUT, CAMSTAR_TRUST_ENV
from core.http_client import get_headers


Chart = Literal['SPCChartDefs']
Configuration = Literal['SPCChartTypes', 'SPCRules', 'SPCQueries', 'SPCConnections']
Control = Literal['SPCControls']
SERVICES = {
    'SPCChartDefs': 'SPCChartDefMaint', 'SPCChartTypes': 'SPCChartTypeMaint', 'SPCRules': 'SPCRulesMaint',
    'SPCQueries': 'SPCQueryMaint', 'SPCConnections': 'SPCConnectionMaint',
}
COLLECTIONS = {
    'SPCChartDefs': {
        'spcChartCustomInfo': 'SPCChartCustomInfo', 'spcChartParams': 'SPCChartParams',
        'spcChartQueryParams': 'SPCChartQueryParams', 'spcChartVisualParams': 'SPCChartVisualParams',
    },
    'SPCChartTypes': {'params': 'Params', 'visualParams': 'VisualParams'},
    'SPCRules': {'violations': 'Violations'},
    'SPCQueries': {'userQueryParameters': 'UserQueryParameters'},
}
REFERENCES = {
    'SPCChartDefs': {
        'spcChartType': 'SPCChartTypes', 'spcRules': 'SPCRules', 'spcQuery': 'SPCQueries',
        'spcConnection': 'SPCConnections', 'docToView': 'Documents', 'eMailMessage': 'EMailMessages',
        'putContainerOnHold': 'HoldReasons', 'setResourceStatus': 'ResourceStatusCodes',
    },
    'SPCRules': {'spcViolation': 'SPCViolations'},
}
CONNECTION_PUBLIC_FIELDS = ('InstanceID', 'Name', 'Description', 'Notes', 'IsFrozen', 'InstanceLocked')
CONNECTION_SETTING_FIELDS = ('DSN', 'Username', 'SPCApiUrl')
CONTROL_NOTE = ('现场 SPCControls 按名列表和计数返回 MES 2424886。实体未暴露图引用或控制限字段，'
                '图参数保存在 SPCChartParams，通过 ParentId 关联 SPCChartDef。参数保存本身不证明引擎采用该控制限。')
PASSWORD_PREFIX = 'CAMSTAR_SPC_CONNECTION_PASSWORD_'


def check_secret_alias(alias, label='SPC 连接'):
    if not isinstance(alias, str) or not re.fullmatch(r'[A-Z0-9_]{1,64}', alias):
        raise ValueError(f'password_secret 须为已配置的{label}口令别名，仅使用大写字母、数字和下划线。')


def public_connection(data):
    result = {key: data[key] for key in CONNECTION_PUBLIC_FIELDS if key in data}
    result['configured'] = {key: bool(data.get(key)) for key in CONNECTION_SETTING_FIELDS}
    return result


def require_formal_target(entity, name, instance_id=None):
    if name and name.upper().startswith('CDX-C6-MODEL-'):
        raise ValueError('该名称属于隔离的 SPC 建模测试。正式配置须使用独立对象。')
    if entity == 'SPCChartDefs':
        from tools.spc_chart_display import ID, NAME

        if (name or '').casefold() == NAME.casefold() or instance_id == ID:
            raise ValueError('原 C6 隔离测试图的显示配置使用 update_spc_test_chart_display。')


async def submit_with_password(method, path, body, alias, *, label='SPC 连接',
                               password_prefix=PASSWORD_PREFIX, ca_variable='CAMSTAR_SPC_CA_FILE'):
    check_secret_alias(alias, label)
    password = os.getenv(password_prefix + alias)
    if not password:
        raise ValueError(f'服务进程未配置指定的{label}口令别名。')
    base = urlsplit(CAMSTAR_BASE_URL)
    if base.scheme != 'https' or not base.hostname or base.username or base.password or base.query or base.fragment:
        raise ValueError(f'提交{label}口令需要可验证证书的 Modeling HTTPS 地址。')
    try:
        tls = ssl.create_default_context(cafile=os.getenv(ca_variable) or None)
    except (OSError, ssl.SSLError, ValueError):
        raise ValueError(f'{label}的受信任证书配置不可用。') from None
    async with httpx.AsyncClient(verify=tls, timeout=CAMSTAR_TIMEOUT, trust_env=CAMSTAR_TRUST_ENV,
                                 follow_redirects=False) as client:
        try:
            response = await client.request(method, CAMSTAR_BASE_URL.rstrip('/') + path, headers=get_headers(),
                                            json={**body, 'password': password})
        except httpx.HTTPError:
            return f'❌ {label}保存未收到可确认回执。'
    if not response.is_success:
        return f'❌ {label}保存未收到可确认回执。'
    if not response.content.strip():
        return f'✅ {method} succeeded (HTTP {response.status_code}, empty body).'
    try:
        envelope = response.json()
    except ValueError:
        return f'❌ {label}保存回执无法识别。'
    return '{}' if isinstance(envelope, dict) and not (envelope.get('error') or envelope.get('ErrorCode')) else (
        f'❌ {label}保存回执无法识别。'
    )
