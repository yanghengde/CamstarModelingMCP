"""Factory master-data tools using named Modeling entity sets and their Swagger contracts."""
import json
from pathlib import Path
import re
from typing import Literal, get_args
from urllib.parse import quote

from core.http_client import request
from core.modeling_payload import normalize_modeling_payload
from tools import mcp
from tools.modeling_details import _has_next_link, raw_json
from tools.process_context import ReadContext
from tools.resources import _list_configuration, reference


FactoryEntity = Literal[
    'Enterprises', 'Factories', 'WorkCenters', 'Organizations', 'PhysicalLocations',
    'MfgCalendars', 'Shifts', 'ResourceGroups', 'ResourceTypes', 'ResourceFamilies',
    'ResourceStatusModels', 'ResourceStatusCodes', 'ResourceStatusReasons', 'ResourceLayouts',
]
FactoryHierarchyLevel = Literal['Area', 'Cell', 'Equipment']
FACTORY_LEVEL_MAP = {'Area': 1, 'Cell': 2, 'Equipment': 3}
FACTORY_LEVEL_NAMES = {1: 'Area', 2: 'Cell', 3: 'Equipment'}
ContractOperation = Literal['create', 'update', 'delete', 'count', 'selection_values']
OPERATIONS = {
    'create': ('POST', ''),
    'update': ('PUT', '/{key}'),
    'delete': ('DELETE', '/{key}'),
    'count': ('GET', '/$count'),
    'selection_values': ('POST', '/RequestSelectionValues'),
}
RESOURCE_GROUP_SWAGGER = (
    Path(__file__).resolve().parents[1] / 'Swagger' / 'extensions' / 'Modeling-ResourceGroups.json'
)
INSTANCE_ID = re.compile(r'[0-9a-fA-F]{16}')


def _entity_path(entity, *, allow_internal=False):
    if not allow_internal and entity not in get_args(FactoryEntity):
        raise ValueError('实体不在工厂建模工具支持范围内。')
    return f'/api/{entity}'


def _check_instance_id(instance_id):
    if not isinstance(instance_id, str) or not INSTANCE_ID.fullmatch(instance_id):
        raise ValueError('请使用查询取得的实际 16 位 InstanceID。')


async def _contract(entity, operation, *, allow_internal=False):
    base = _entity_path(entity, allow_internal=allow_internal)
    method, suffix = OPERATIONS[operation]
    path = base + suffix
    if entity == 'ResourceGroups':
        raw = RESOURCE_GROUP_SWAGGER.read_text(encoding='utf-8')
        source = 'bundled'
    else:
        raw = await request('GET', f'/swagger/{entity}/swagger.json', response_formatter=raw_json)
        source = 'live'
    try:
        doc = json.loads(raw)
        endpoint = doc['paths'][path][method.lower()]
        if not isinstance(endpoint, dict):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise ValueError(f'{entity} 的 Swagger 无法确认 {method} {path}。') from None
    return method, path, endpoint, doc.get('components', {}).get('schemas', {}), source


def _body_schema(endpoint, schemas):
    try:
        schema = endpoint['requestBody']['content']['application/json']['schema']
        if '$ref' in schema:
            ref = schema['$ref']
            if not ref.startswith('#/components/schemas/'):
                raise KeyError(ref)
            schema = schemas[ref.rsplit('/', 1)[1]]
        if schema.get('type') != 'object' or not isinstance(schema.get('properties'), dict):
            raise TypeError
    except (KeyError, TypeError, AttributeError):
        raise ValueError('Swagger 未提供可校验的 JSON 写入对象。') from None
    return schema


def _payload(entity, fields, endpoint, schemas, *, create=False):
    schema = _body_schema(endpoint, schemas)
    changes = normalize_modeling_payload(entity, fields, schema, schemas, strict=True)
    if create:
        required = set(schema.get('required', ()))
        missing = required.difference(key for key, value in changes.items() if value is not None)
        if missing:
            raise ValueError('缺少创建必填字段 ' + ', '.join(sorted(missing)))
        if not any(key.casefold() == 'name' for key in changes):
            raise ValueError('创建须提供 name。')
    return changes


def _error(exc):
    return raw_json({'error': str(exc)})


@mcp.tool
async def list_factory_modeling_objects(
    entity: FactoryEntity, name: str = '', offset: int = 0, limit: int = 20,
) -> str:
    """查询工厂、企业、工作中心、组织、位置、日历、班次及资源分类等 Modeling 主数据。name 为精确筛选。"""
    try:
        _entity_path(entity)
    except ValueError as exc:
        return _error(exc)
    return await _list_configuration(entity, 'rows', name, offset, limit)


@mcp.tool
async def get_factory_modeling_object(
    entity: FactoryEntity, name: str = '', instance_id: str | None = None,
) -> str:
    """读取工厂建模主数据详情。名称匹配须唯一，必要时用列表返回的实际 InstanceID。"""
    try:
        _entity_path(entity)
        if instance_id is not None:
            _check_instance_id(instance_id)
        data = await ReadContext(2).resolve(entity, reference(name, instance_id), revisioned=False)
        return raw_json({'source': f'Modeling/{entity}', 'data': data, 'complete': not _has_next_link(data)})
    except ValueError as exc:
        return _error(exc)


@mcp.tool
async def get_factory_modeling_contract(
    entity: FactoryEntity, operation: ContractOperation = 'create', schema_name: str = '',
) -> str:
    """查询实体操作的 Swagger 路径及请求字段。schema_name 可查看字段所引用的本地组件 schema。"""
    try:
        method, path, endpoint, schemas, source = await _contract(entity, operation)
        result = {'method': method, 'path': path, 'source': source, 'parameters': endpoint.get('parameters', [])}
        if schema_name:
            if schema_name not in schemas:
                raise ValueError('契约中找不到该组件 schema。')
            result['schema'] = schemas[schema_name]
        elif 'requestBody' in endpoint:
            result['schema'] = _body_schema(endpoint, schemas)
        return raw_json(result)
    except (ValueError, OSError) as exc:
        return _error(exc)


@mcp.tool
async def count_factory_modeling_objects(entity: FactoryEntity) -> str:
    """通过 Modeling 的 $count 读取实体总数。"""
    try:
        method, path, _, _, _ = await _contract(entity, 'count')
        return await request(method, path, response_formatter=raw_json)
    except (ValueError, OSError) as exc:
        return _error(exc)


@mcp.tool
async def request_factory_modeling_selection_values(
    entity: FactoryEntity, selection_values_expression: str | None = None, fields: dict | None = None,
) -> str:
    """查询 Modeling 原生选择值。fields 为可选表单上下文，按该实体的选择值契约校验。"""
    try:
        method, path, endpoint, schemas, _ = await _contract(entity, 'selection_values')
        body = _payload(entity, fields, endpoint, schemas) if fields is not None else None
        params = None
        if selection_values_expression is not None:
            if not any(p.get('in') == 'query' and p.get('name') == 'selectionValuesExpression'
                       for p in endpoint.get('parameters', [])):
                raise ValueError('当前契约未声明 selectionValuesExpression 参数。')
            params = {'selectionValuesExpression': selection_values_expression}
        return await request(method, path, params=params, body=body, response_formatter=raw_json)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        return _error(exc)


async def _find_by_name(entity, name):
    data = await ReadContext(1).get(entity, params={
        '$filter': "Name eq '" + name.replace("'", "''") + "'", '$top': 2,
    })
    rows = data.get('value')
    if _has_next_link(data) or not isinstance(rows, list) or any(
        not isinstance(row, dict) or row.get('Name') != name for row in rows
    ):
        raise ValueError('同名检查的返回结果无法核实。')
    return rows


def _matches_fields(actual, requested):
    if isinstance(requested, dict):
        if not isinstance(actual, dict):
            return False
        lookup = {key.casefold(): value for key, value in actual.items()}
        return all(key.casefold() in lookup and _matches_fields(lookup[key.casefold()], value)
                   for key, value in requested.items())
    if isinstance(requested, list):
        return (isinstance(actual, list) and len(actual) == len(requested)
                and all(_matches_fields(a, b) for a, b in zip(actual, requested)))
    return type(actual) is type(requested) and actual == requested


async def _verify_write(entity, operation, instance_id, name, body):
    if operation == 'delete':
        raw = await request('GET', f'/api/{entity}/{instance_id}', response_formatter=raw_json)
        return instance_id, raw.startswith('❌ HTTP 404 Error\n')
    if operation == 'create':
        rows = await _find_by_name(entity, name)
        if len(rows) != 1:
            return instance_id, False
        instance_id = rows[0].get('InstanceID')
        _check_instance_id(instance_id)
    current = await ReadContext(1).resolve(
        entity, {'InstanceID': instance_id, 'Name': name}, revisioned=False,
    )
    return instance_id, not _has_next_link(current) and _matches_fields(current, body)


async def _write(entity, operation, fields=None, instance_id=None, expected_name=None, *, allow_internal=False):
    try:
        method, path, endpoint, schemas, _ = await _contract(entity, operation, allow_internal=allow_internal)
        body = None
        if operation != 'delete':
            if not isinstance(fields, dict) or not fields:
                raise ValueError('请提供明确的写入字段。')
            body = _payload(entity, fields, endpoint, schemas, create=operation == 'create')
        names = [value for key, value in (body or {}).items() if key.casefold() == 'name']
        new_name = names[0] if names else None
        if names and (not isinstance(new_name, str) or not new_name.strip()
                      or new_name != new_name.strip() or '\x00' in new_name):
            raise ValueError('name 须为非空字符串，且首尾不能包含空白字符。')
        if operation != 'create':
            _check_instance_id(instance_id)
            if not expected_name or not expected_name.strip():
                raise ValueError('请提供用于核验目标的当前名称 expected_name。')
            before = await ReadContext(1).resolve(
                entity, {'InstanceID': instance_id, 'Name': expected_name}, revisioned=False,
            )
            if before.get('IsFrozen') is True or before.get('InstanceLocked') is True:
                raise ValueError('对象已冻结或锁定。')
            path = path.replace('{key}', quote(instance_id, safe=''))
        if new_name is not None and new_name != expected_name and await _find_by_name(entity, new_name):
            raise ValueError('目标名称已存在。')
    except (ValueError, KeyError, TypeError, OSError) as exc:
        return raw_json({'submission_state': 'not_submitted', 'error': str(exc)})

    response = await request(method, path, body=body, response_formatter=raw_json)
    result = {
        'method': method, 'entity': entity, 'instance_id': instance_id,
        'name': new_name or expected_name, 'write_response': response, 'verified': False,
    }
    try:
        decoded = json.loads(response)
    except (ValueError, TypeError):
        decoded = None
    acknowledged = response.startswith('✅') or (
        isinstance(decoded, dict) and not (decoded.get('error') or decoded.get('ErrorCode'))
    )
    result['submission_state'] = 'acknowledged' if acknowledged else 'unconfirmed'
    if acknowledged:
        try:
            result['instance_id'], result['verified'] = await _verify_write(
                entity, operation, instance_id, result['name'], body,
            )
        except ValueError as exc:
            result['verification_error'] = str(exc)
    if not result['verified']:
        result['message'] = '写入结果尚未回读核实。请先查询当前状态再决定是否需要另行提交。'
    return raw_json(result)


@mcp.tool
async def create_factory_modeling_object(entity: FactoryEntity, fields: dict) -> str:
    """按 Swagger 契约新建工厂建模主数据。fields 需包含 name 及该实体必填字段。"""
    return await _write(entity, 'create', fields=fields)


@mcp.tool
async def update_factory_modeling_object(
    entity: FactoryEntity, instance_id: str, expected_name: str, fields: dict,
) -> str:
    """按实际 InstanceID 和当前名称核对目标后更新主数据。fields 只传明确要改的字段。"""
    return await _write(entity, 'update', fields=fields, instance_id=instance_id, expected_name=expected_name)


@mcp.tool
async def delete_factory_modeling_object(entity: FactoryEntity, instance_id: str, expected_name: str) -> str:
    """删除指定的工厂建模主数据。使用列表或详情返回的 InstanceID 和当前名称核对目标。"""
    return await _write(entity, 'delete', instance_id=instance_id, expected_name=expected_name)


async def _resolve_unique(entity: str, name: str) -> dict:
    rows = await _find_by_name(entity, name)
    if len(rows) != 1:
        raise ValueError(f'{entity} 中未找到唯一名称「{name}」（匹配 {len(rows)} 条）。')
    return rows[0]


def _ref_name(val) -> str:
    if isinstance(val, dict):
        return str(val.get('Name') or val.get('name') or '').strip()
    return str(val or '').strip()


def _validate_hierarchy_parent(level: FactoryHierarchyLevel, parent_obj: dict | None, parent_name: str) -> None:
    if level == 'Area':
        if parent_name:
            raise ValueError('Area（Level=1）直接挂载在 Factory 下，不能指定 parent_name。')
        return
    if level == 'Cell':
        if not parent_name:
            raise ValueError('Cell（Level=2）必须指定所属上级 Area 的 parent_name。')
        if parent_obj and parent_obj.get('FactoryLevel') not in (None, 1):
            raise ValueError('Cell（Level=2）的上级节点必须是 Area（FactoryLevel=1）。')
        return
    if level == 'Equipment' and parent_name and parent_obj and parent_obj.get('FactoryLevel') not in (None, 1, 2):
        raise ValueError('Equipment（Level=3）的上级节点须为 Area（1）或 Cell（2）。')


@mcp.tool
async def list_factory_hierarchy(enterprise_name: str = '', factory_name: str = '', limit: int = 200) -> str:
    """查询 Opcenter 原生工厂层级树（Enterprise -> Factory -> Area[1] -> Cell[2] -> Equipment[3]）。"""
    try:
        cap = max(1, min(int(limit or 200), 500))
        ctx = ReadContext(max(20, min(cap + 10, 200)))
        ent_params = {'$top': cap, '$select': 'InstanceID,Name,Description'}
        if enterprise_name.strip():
            ent_params['$filter'] = "Name eq '" + enterprise_name.strip().replace("'", "''") + "'"
        fac_params = {'$top': cap, '$select': 'InstanceID,Name,Description,Enterprise,MfgCalendar,Organization,FactoryLevelIndex'}
        if factory_name.strip():
            fac_params['$filter'] = "Name eq '" + factory_name.strip().replace("'", "''") + "'"
        res_filter = 'FactoryLevel ne null'
        if factory_name.strip():
            res_filter += " and Factory/Name eq '" + factory_name.strip().replace("'", "''") + "'"
        res_params = {
            '$top': cap,
            '$filter': res_filter,
            '$select': 'InstanceID,Name,Description,Factory,ParentResource,FactoryLevel,FactoryLevelIndex,ResourceType,ResourceFamily,ResourceStatusModel',
        }
        ent_data = await ctx.get('Enterprises', params=ent_params)
        fac_data = await ctx.get('Factories', params=fac_params)
        res_data = await ctx.get('Resources', params=res_params)

        enterprises = ent_data.get('value') or []
        raw_factories = fac_data.get('value') or []
        # Camstar OData collection GET leaves navigation refs null; enrich single entities when bounded.
        factories: list[dict] = []
        for f in raw_factories:
            if f.get('Enterprise') is None and f.get('InstanceID') and len(raw_factories) <= 50:
                try:
                    factories.append(await ctx.resolve('Factories', {'InstanceID': f['InstanceID'], 'Name': f.get('Name', '')}, revisioned=False))
                    continue
                except ValueError:
                    pass
            factories.append(f)
        if enterprise_name.strip() and not factory_name.strip():
            ent_target = enterprise_name.strip()
            factories = [f for f in factories if _ref_name(f.get('Enterprise')) == ent_target]
        allowed_factories = {str(f.get('Name') or '').strip() for f in factories}
        raw_nodes_list = res_data.get('value') or []
        raw_nodes: list[dict] = []
        for n in raw_nodes_list:
            if n.get('Factory') is None and n.get('InstanceID') and len(raw_nodes_list) <= 100:
                try:
                    raw_nodes.append(await ctx.resolve('Resources', {'InstanceID': n['InstanceID'], 'Name': n.get('Name', '')}, revisioned=False))
                    continue
                except ValueError:
                    pass
            raw_nodes.append(n)
        if enterprise_name.strip() and allowed_factories:
            raw_nodes = [n for n in raw_nodes if _ref_name(n.get('Factory')) in allowed_factories]

        nodes_by_name: dict[str, dict] = {}
        nodes: list[dict] = []
        for n in raw_nodes:
            lvl = n.get('FactoryLevel')
            item = {
                'instance_id': n.get('InstanceID') or '',
                'name': n.get('Name') or '',
                'description': n.get('Description') or '',
                'factory': _ref_name(n.get('Factory')),
                'parent': _ref_name(n.get('ParentResource')),
                'factory_level': lvl,
                'level_name': FACTORY_LEVEL_NAMES.get(lvl, str(lvl)),
                'factory_level_index': n.get('FactoryLevelIndex'),
                'children': [],
            }
            nodes_by_name[item['name']] = item
            nodes.append(item)

        roots_by_factory: dict[str, list[dict]] = {}
        for item in nodes:
            pname = item['parent']
            if pname and pname in nodes_by_name:
                nodes_by_name[pname]['children'].append(item)
            else:
                roots_by_factory.setdefault(item['factory'], []).append(item)

        fac_by_ent: dict[str, list[dict]] = {}
        for f in factories:
            fname = str(f.get('Name') or '').strip()
            ent_ref = _ref_name(f.get('Enterprise')) or '(Unassigned)'
            fac_by_ent.setdefault(ent_ref, []).append({
                'instance_id': f.get('InstanceID') or '',
                'name': fname,
                'mfg_calendar': _ref_name(f.get('MfgCalendar')),
                'organization': _ref_name(f.get('Organization')),
                'children': roots_by_factory.get(fname, []),
            })

        tree = [
            {
                'instance_id': e.get('InstanceID') or '',
                'name': e.get('Name') or '',
                'factories': fac_by_ent.get(str(e.get('Name') or '').strip(), []),
            }
            for e in enterprises
        ]
        complete = not (_has_next_link(ent_data) or _has_next_link(fac_data) or _has_next_link(res_data))
        return raw_json({
            'source': 'Modeling/FactoryHierarchy',
            'level_enum': FACTORY_LEVEL_MAP,
            'enterprises': enterprises,
            'factories': factories,
            'nodes': [{k: v for k, v in n.items() if k != 'children'} for n in nodes],
            'tree': tree,
            'complete': complete,
        })
    except (ValueError, KeyError, TypeError, OSError) as exc:
        return _error(exc)


@mcp.tool
async def create_factory_hierarchy_node(
    name: str,
    level: FactoryHierarchyLevel,
    factory_name: str,
    parent_name: str = '',
    level_index: int | None = None,
    description: str = '',
    notes: str = '',
    resource_type_name: str = '',
    resource_family_name: str = '',
    status_model_name: str = '',
) -> str:
    """在指定 Factory 下创建 Opcenter 原生工厂层级节点（Area[1] -> Cell[2] -> Equipment[3]），底层以带 FactoryLevel 的 Resource 落库并在 Hierarchy 树展示。"""
    try:
        clean_name = (name or '').strip()
        if not clean_name:
            raise ValueError('节点名称 name 不能为空。')
        if level not in FACTORY_LEVEL_MAP:
            raise ValueError('level 仅支持 Area、Cell 或 Equipment。')
        clean_factory = (factory_name or '').strip()
        if not clean_factory:
            raise ValueError('所属工厂 factory_name 不能为空。')
        clean_parent = (parent_name or '').strip()
        if level == 'Area' and clean_parent:
            raise ValueError('Area（Level=1）直接挂载在 Factory 下，不能指定 parent_name。')
        if level == 'Cell' and not clean_parent:
            raise ValueError('Cell（Level=2）必须指定所属上级 Area 的 parent_name。')

        await _resolve_unique('Factories', clean_factory)
        parent_obj = await _resolve_unique('Resources', clean_parent) if clean_parent else None
        _validate_hierarchy_parent(level, parent_obj, clean_parent)

        fields: dict = {
            'name': clean_name,
            'factory': {'name': clean_factory},
            'factoryLevel': FACTORY_LEVEL_MAP[level],
        }
        if clean_parent:
            fields['parentResource'] = {'name': clean_parent}
        if level_index is not None:
            fields['factoryLevelIndex'] = int(level_index)
        if description.strip():
            fields['description'] = description.strip()
        if notes.strip():
            fields['notes'] = notes.strip()
        if resource_type_name.strip():
            fields['resourceType'] = {'name': resource_type_name.strip()}
        if resource_family_name.strip():
            fields['resourceFamily'] = {'name': resource_family_name.strip()}
        if status_model_name.strip():
            fields['resourceStatusModel'] = {'name': status_model_name.strip()}
    except (ValueError, KeyError, TypeError, OSError) as exc:
        return raw_json({'submission_state': 'not_submitted', 'error': str(exc)})

    res = await _write('Resources', 'create', fields=fields, allow_internal=True)
    try:
        decoded = json.loads(res)
        decoded['hierarchy_level'] = level
        decoded['factory_level'] = FACTORY_LEVEL_MAP[level]
        return raw_json(decoded)
    except (ValueError, TypeError):
        return res


@mcp.tool
async def update_factory_hierarchy_node(
    instance_id: str,
    expected_name: str,
    level: FactoryHierarchyLevel | None = None,
    factory_name: str | None = None,
    parent_name: str | None = None,
    level_index: int | None = None,
    description: str | None = None,
    notes: str | None = None,
    resource_type_name: str | None = None,
    resource_family_name: str | None = None,
    status_model_name: str | None = None,
) -> str:
    """将已有节点或设备挂载/调整到 Factory Hierarchy（设置 Factory、ParentResource 与 FactoryLevel: Area[1]/Cell[2]/Equipment[3]）。"""
    try:
        _check_instance_id(instance_id)
        if not expected_name or not expected_name.strip():
            raise ValueError('请提供目标当前名称 expected_name。')
        if level is not None and level not in FACTORY_LEVEL_MAP:
            raise ValueError('level 仅支持 Area、Cell 或 Equipment。')
        fields: dict = {}
        if level is not None:
            fields['factoryLevel'] = FACTORY_LEVEL_MAP[level]
        if factory_name is not None:
            clean_fac = factory_name.strip()
            if not clean_fac:
                raise ValueError('factory_name 不能为空字符串。')
            await _resolve_unique('Factories', clean_fac)
            fields['factory'] = {'name': clean_fac}
        parent_obj = None
        if parent_name is not None:
            clean_par = parent_name.strip()
            if clean_par == '':
                fields['parentResource'] = None
            else:
                parent_obj = await _resolve_unique('Resources', clean_par)
                fields['parentResource'] = {'name': clean_par}
        if level is not None and parent_name is not None:
            _validate_hierarchy_parent(level, parent_obj, (parent_name or '').strip())
        if level_index is not None:
            fields['factoryLevelIndex'] = int(level_index)
        if description is not None:
            fields['description'] = description.strip()
        if notes is not None:
            fields['notes'] = notes.strip()
        if resource_type_name is not None:
            fields['resourceType'] = {'name': resource_type_name.strip()} if resource_type_name.strip() else None
        if resource_family_name is not None:
            fields['resourceFamily'] = {'name': resource_family_name.strip()} if resource_family_name.strip() else None
        if status_model_name is not None:
            fields['resourceStatusModel'] = {'name': status_model_name.strip()} if status_model_name.strip() else None
        if not fields:
            raise ValueError('请至少提供一项要更新的层级或属性字段。')
    except (ValueError, KeyError, TypeError, OSError) as exc:
        return raw_json({'submission_state': 'not_submitted', 'error': str(exc)})

    return await _write(
        'Resources',
        'update',
        fields=fields,
        instance_id=instance_id,
        expected_name=expected_name.strip(),
        allow_internal=True,
    )
