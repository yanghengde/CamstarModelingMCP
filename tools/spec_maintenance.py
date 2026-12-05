"""Native Modeling SpecMaint routes with live request-contract validation."""
import json
import re
from typing import Literal

from core.http_client import request
from core.modeling_payload import normalize_modeling_payload
from tools import mcp
from tools.modeling_details import raw_json
from tools.process_context import ReadContext


BASE = '/api/SpecMaint'
KeyFormat = Literal['path', 'odata']
MaintenanceOperation = Literal['perform_event', 'advanced_event', 'selection_values', 'update']
ROUTES = {
    'perform_event': ('POST', '/PerformEvent'),
    'advanced_event': ('POST', '/AdvancedPerformEvent'),
    'selection_values': ('POST', '/RequestSelectionValues'),
    'update': ('PUT', ''),
}
SECRET_FIELDS = {'password', 'passwd', 'passphrase', 'esignaturepassword', 'token', 'authorization', 'credential'}


def _route(operation, instance_id, key_format):
    method, suffix = ROUTES[operation]
    key = ''
    if instance_id is not None:
        if not re.fullmatch(r'[0-9a-fA-F]{16}', instance_id):
            raise ValueError('请使用实际的 16 位 Spec InstanceID。')
        key = '({key})' if key_format == 'odata' else '/{key}'
    elif operation == 'update' or key_format == 'odata':
        raise ValueError('该路由须提供 Spec InstanceID。')
    return method, BASE + key + suffix


async def _contract(method, path):
    raw = await request('GET', '/swagger/SpecMaint/swagger.json', response_formatter=raw_json)
    try:
        doc = json.loads(raw)
        op = doc['paths'][path][method.lower()]
        schemas = doc['components']['schemas']
        schema = op['requestBody']['content']['application/json']['schema']
        if '$ref' in schema:
            ref = schema['$ref']
            if not ref.startswith('#/components/schemas/'):
                raise KeyError(ref)
            schema = schemas[ref.rsplit('/', 1)[1]]
        if schema.get('type') != 'object':
            raise TypeError
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ValueError(f'现场 Swagger 无法确认 {method} {path} 的 JSON 契约。') from None
    return op, schema, schemas


def _check_credentials(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key.casefold() in SECRET_FIELDS:
                raise ValueError('SpecMaint 使用当前连接的 MES 身份，工具参数须省略口令和令牌。')
            _check_credentials(child)
    elif isinstance(value, list):
        for child in value:
            _check_credentials(child)


def _event(name, parameters):
    if not name or name != name.strip() or not name.strip():
        raise ValueError('请提供明确的、已知的原生事件名。')
    result = {'eventName': name}
    if parameters is not None:
        for parameter in parameters:
            if not isinstance(parameter, dict):
                raise ValueError('事件参数须为 name/value 对象。')
            for key, value in parameter.items():
                if key.casefold() == 'name' and isinstance(value, str) and value.strip().casefold() in SECRET_FIELDS:
                    raise ValueError('事件参数须省略口令和令牌。')
        result['parameters'] = parameters
    return result


def _check_target(body, target):
    for context in (body, body.get('data'), body.get('beforeEventData'), body.get('afterEventData')):
        if context is None:
            continue
        if any(key in context for key in ('user', 'employee', 'serverName', 'isRemoteService', 'liveRelayInfo')):
            raise ValueError('SpecMaint 服务身份和连接由当前会话确定。')
        ref = context.get('objectToChange')
        if target is None or ref is None:
            continue
        if ref.get('useROR') is True or any(
            ref.get(key) is not None and ref[key] != target[field]
            for key, field in (('name', 'Name'), ('revision', 'Revision'), ('instanceId', 'InstanceID'))
        ):
            raise ValueError('请求体 ObjectToChange 与路径指定的 Spec 版本不一致。')


def _error(error):
    return raw_json({'submission_state': 'not_submitted', 'error': str(error)})


async def _invoke(operation, payload, instance_id=None, expected_name=None, expected_revision=None,
                  key_format='path', selection_values_expression=None):
    try:
        method, template = _route(operation, instance_id, key_format)
        op, schema, schemas = await _contract(method, template)
        body = None
        if payload is not None:
            _check_credentials(payload)
            body = normalize_modeling_payload(
                'SpecMaint', payload, schema, schemas, strict=True, allow_object_to_change=True,
            )
        target = None
        if instance_id is not None:
            if not expected_name or not expected_revision:
                raise ValueError('按 ID 执行时须提供该 Spec 的当前名称和明确版本。')
            target = await ReadContext(1).resolve('Specs', {
                'InstanceID': instance_id, 'Name': expected_name, 'Revision': expected_revision,
            })
        if body is not None:
            _check_target(body, target)
        params = None
        if selection_values_expression is not None:
            if not any(p.get('name') == 'selectionValuesExpression' and p.get('in') == 'query'
                       for p in op.get('parameters', [])):
                raise ValueError('现场契约未声明选择值表达式参数。')
            params = {'selectionValuesExpression': selection_values_expression}
        path = template
        if instance_id is not None:
            key = f"'{instance_id}'" if key_format == 'odata' else instance_id
            path = template.replace('{key}', key)
    except (ValueError, KeyError, TypeError) as exc:
        return _error(exc)

    response = await request(method, path, body=body, params=params, response_formatter=raw_json)
    if operation == 'selection_values':
        return response
    result = {'route': path, 'spec_instance_id': instance_id, 'mes_response': response}
    if target is not None and not response.startswith(('❌', 'Error')):
        try:
            result['spec_after'] = await ReadContext(1).resolve('Specs', {'InstanceID': instance_id})
        except ValueError as exc:
            result['readback_error'] = str(exc)
    return raw_json(result)


@mcp.tool
async def get_spec_maintenance_contract(
    operation: MaintenanceOperation, keyed: bool = True, key_format: KeyFormat = 'path',
    schema_name: str = '',
) -> str:
    """查看现场 SpecMaint 路由及其 JSON 请求契约。schema_name 可查看引用类型，如 EventToPerform。"""
    try:
        use_key = operation == 'update' or (keyed and operation != 'selection_values')
        method, path = _route(operation, '0' * 16 if use_key else None, key_format)
        op, schema, schemas = await _contract(method, path)
        return raw_json({'method': method, 'path': path, 'parameters': op.get('parameters', []),
                         'schema': schemas[schema_name] if schema_name else schema})
    except (TypeError, KeyError, ValueError) as exc:
        return _error(exc)


@mcp.tool
async def request_spec_maintenance_selection_values(
    selection_values_expression: str | None = None, fields: dict | None = None,
) -> str:
    """查询 SpecMaint 维护表单的选择值，可传已核实的选择值表达式和部分表单字段。"""
    return await _invoke('selection_values', fields, selection_values_expression=selection_values_expression)


@mcp.tool
async def update_spec_maintenance(
    instance_id: str, expected_name: str, expected_revision: str, fields: dict,
    key_format: KeyFormat = 'path',
) -> str:
    """使用原生 SpecMaint PUT 维护指定 Spec 版本。仅提供明确字段，例如 objectChanges 或变更包字段。"""
    if not fields:
        return _error('请提供明确的 SpecMaint 维护字段。')
    return await _invoke('update', fields, instance_id, expected_name, expected_revision, key_format)


@mcp.tool
async def perform_spec_maintenance_event(
    event_name: str, parameters: list[dict] | None = None, fields: dict | None = None,
    instance_id: str | None = None, expected_name: str | None = None, expected_revision: str | None = None,
    key_format: KeyFormat = 'path',
) -> str:
    """单次调用明确的原生 SpecMaint PerformEvent。省略 ID 时使用集合事件路由，只发送 event。"""
    try:
        body = {'event': _event(event_name, parameters)}
        if fields is not None:
            if instance_id is None:
                raise ValueError('SpecMaint 集合 PerformEvent 契约仅接收 event。')
            body['data'] = fields
    except (ValueError, TypeError) as exc:
        return _error(exc)
    return await _invoke('perform_event', body, instance_id, expected_name, expected_revision, key_format)


@mcp.tool
async def perform_spec_maintenance_advanced_event(
    first_event_name: str | None = None, first_parameters: list[dict] | None = None,
    second_event_name: str | None = None, second_parameters: list[dict] | None = None,
    before_event_data: dict | None = None, after_event_data: dict | None = None,
    instance_id: str | None = None, expected_name: str | None = None, expected_revision: str | None = None,
    key_format: KeyFormat = 'path',
) -> str:
    """向原生 AdvancedPerformEvent 单次提交一或两个明确事件及其前后维护数据。"""
    try:
        if first_event_name is None and second_event_name is None:
            raise ValueError('至少提供一个明确的原生事件名。')
        body = {}
        if first_event_name is not None:
            body['firstEvent'] = _event(first_event_name, first_parameters)
        elif first_parameters is not None:
            raise ValueError('提供第一事件参数时须同时提供第一事件名称。')
        if second_event_name is not None:
            body['secondEvent'] = _event(second_event_name, second_parameters)
        elif second_parameters is not None:
            raise ValueError('提供第二事件参数时须同时提供第二事件名称。')
        if before_event_data is not None:
            body['beforeEventData'] = before_event_data
        if after_event_data is not None:
            body['afterEventData'] = after_event_data
    except (ValueError, TypeError) as exc:
        return _error(exc)
    return await _invoke('advanced_event', body, instance_id, expected_name, expected_revision, key_format)
