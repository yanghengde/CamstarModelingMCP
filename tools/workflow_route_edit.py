"""Contract-checked Workflow topology changes using the existing Workflow plan executor."""
import json
import time
from uuid import uuid4

from core.modeling_payload import normalize_modeling_payload
from tools import mcp, modeling_maintenance as native
from tools.modeling_details import _has_next_link, raw_json
from tools.process_context import ReadContext
from tools.production_reporting import identifier


ROUTE_FIELDS = {'steps-expanded', 'gates-expanded', 'firststep', 'schedulingroute', 'remainingprocesstimeenabled'}
EXPAND = 'Steps($expand=Paths,PathSelectors,ReworkPaths,ReworkPathSelectors,SchedulingDetail),Gates'


def _typed_schema(schemas):
    """Swagger describes the base Step type. Modeling EDM documents these derived types."""
    schemas = dict(schemas)
    variants = {
        'StepChanges': {
            '#modeling.SpecStepChanges': {'spec': {'$ref': '#/components/schemas/RevisionedObjectRef'}},
            '#modeling.SubWorkflowStepChanges': {'subWorkflow': {'$ref': '#/components/schemas/RevisionedObjectRef'}},
        },
        **{name: {f'#modeling.{name}': {}} for name in (
            'MovePathChanges', 'ReworkPathChanges', 'MovePathSelectorChanges', 'ReworkPathSelectorChanges',
            'GateChanges', 'StepSchedulingDetailChanges',
        )},
    }
    for name, mapping in variants.items():
        if name in schemas:
            schemas[name] = {**schemas[name], 'x-odata-types': mapping}
    # Existing MovePath writes use a revisioned parent for a named step reference.
    if 'BaseObjectRef' in schemas and 'RevisionedObjectRef' in schemas:
        base = schemas['BaseObjectRef']
        schemas['BaseObjectRef'] = {
            **base, 'properties': {**base['properties'], **schemas['RevisionedObjectRef']['properties']},
        }
    return schemas


def _normalize(payload, contract):
    method, path, op, schemas = contract
    native._check_credentials(payload)
    root = native.request_body_schema(op, schemas, method, path)
    return normalize_modeling_payload(
        'Workflows', payload, root, _typed_schema(schemas), strict=True, odata_deltas=True,
    )


def normalize_workflow_revision(payload, contract):
    body = _normalize(payload, contract)
    for key in ('name', 'revision'):
        if not body.get(key):
            raise ValueError(f'创建路线版本须明确提供 {key}。')
    if _has_deltas(body):
        raise ValueError('创建后续版本使用完整 steps/gates 集合。增量修改现有路线使用 prepare_workflow_route_change。')
    return body


def _has_deltas(value):
    if isinstance(value, dict):
        return any(key.endswith('-Expanded') or _has_deltas(item) for key, item in value.items())
    if isinstance(value, list):
        return any(_has_deltas(item) for item in value)
    return False


def _lookup(data, field):
    return next((v for k, v in data.items() if k.casefold() == field.casefold()), None)


def _values_match(actual, expected):
    if isinstance(expected, dict):
        return isinstance(actual, dict) and _effect_valid(actual, expected)
    if isinstance(expected, list):
        return isinstance(actual, list) and len(actual) == len(expected) and all(
            _values_match(a, b) for a, b in zip(actual, expected)
        )
    if isinstance(actual, bool) or isinstance(expected, bool):
        return actual is expected
    return actual == expected


def _selectors(rows, key):
    return [row for row in rows if isinstance(row, dict) and all(
        _lookup(row, k) == v for k, v in key.items()
    )]


def _step_kind(value):
    discriminator = value.get('@odata.type')
    return {'#modeling.SpecStepChanges': 1, '#modeling.SubWorkflowStepChanges': 2}.get(discriminator)


def _effect_valid(actual, changes):
    for field, expected in changes.items():
        if field == '@odata.type':
            kind = _step_kind(changes)
            if kind is not None and _lookup(actual, 'StepType') != kind:
                return False
        elif field.endswith('-Expanded'):
            rows = _lookup(actual, field.removesuffix('-Expanded'))
            if not isinstance(rows, list):
                return False
            for delta in expected:
                action, value = delta['listItemAction'], delta.get('value', {})
                if action == 'add':
                    if sum(isinstance(row, dict) and _effect_valid(row, value) for row in rows) != 1:
                        return False
                    continue
                found = _selectors(rows, delta['key'])
                if action == 'delete':
                    if found:
                        return False
                elif len(found) != 1 or not _effect_valid(found[0], value):
                    return False
        # Fixed-version references can read back UseROR=null.
        elif not (field.casefold() == 'useror' and expected is False and _lookup(actual, field) is None):
            if not _values_match(_lookup(actual, field), expected):
                return False
    return True


def _validate_deltas(actual, changes):
    for field, operations in changes.items():
        if not field.endswith('-Expanded'):
            continue
        rows = _lookup(actual, field.removesuffix('-Expanded'))
        if not isinstance(rows, list) or not operations:
            raise ValueError(f'{field} 需要完整的现有集合和至少一项变更。')
        seen = set()
        for delta in operations:
            if not isinstance(delta, dict):
                raise ValueError(f'{field} 的变更项须为 JSON 对象。')
            action, key, value = delta.get('listItemAction'), delta.get('key'), delta.get('value')
            if 'index' in delta or action not in ('add', 'change', 'delete'):
                raise ValueError(f'{field} 须明确 add/change/delete，并使用名称或实例 ID 定位。')
            if action == 'add':
                if key or not value:
                    raise ValueError(f'{field} 新增须提供 value。')
                if field == 'steps-Expanded' and _step_kind(value) is None:
                    raise ValueError('新增步骤须指定已核实的 SpecStepChanges 或 SubWorkflowStepChanges 类型。')
                identity = ('name', value['name']) if value.get('name') else ('value', raw_json(value))
                if (value.get('name') and _selectors(rows, {'name': value['name']})) or any(
                    isinstance(row, dict) and _effect_valid(row, value) for row in rows
                ):
                    raise ValueError(f'{field} 新增项已存在。')
                nested = {name.removesuffix('-Expanded'): [] for name in value if name.endswith('-Expanded')}
                _validate_deltas(nested, value)
            else:
                if not key or set(key) not in ({'name'}, {'instanceId'}):
                    raise ValueError(f'{field} 修改或删除须提供唯一名称或实例 ID。')
                key_field, key_value = next(iter(key.items()))
                if not isinstance(key_value, str) or not key_value.strip():
                    raise ValueError(f'{field} 的集合项键为空。')
                found = _selectors(rows, key)
                if len(found) != 1:
                    raise ValueError(f'{field} 的目标集合项不存在或不唯一。')
                identity = (key_field, key_value)
                if action == 'change':
                    if not value or ('name' in value and value['name'] != _lookup(found[0], 'name')):
                        raise ValueError(f'{field} 修改须明确字段，并保留集合项身份。')
                    if _step_kind(value) is not None and _step_kind(value) != _lookup(found[0], 'StepType'):
                        raise ValueError('修改步骤须保留已有步骤类型。')
                    _validate_deltas(found[0], value)
                elif value:
                    raise ValueError(f'{field} 删除仅提交集合项键。')
            if identity in seen:
                raise ValueError(f'{field} 在同一计划中重复维护同一项。')
            seen.add(identity)


async def resolve_route_references(ctx, changes, workflow_id=None):
    if isinstance(changes, list):
        for item in changes:
            await resolve_route_references(ctx, item, workflow_id)
    elif isinstance(changes, dict):
        for key, value in changes.items():
            entity = {'spec': 'Specs', 'subworkflow': 'Workflows', 'schedulingroute': 'Workflows'}.get(key.casefold())
            if entity and value is not None:
                if not value.get('name') or not value.get('revision') or value.get('useROR') is True:
                    raise ValueError(f'{key} 须指定明确名称及固定版本。')
                ref = {'Name': value['name'], 'Revision': value['revision']}
                if value.get('instanceId'):
                    ref['InstanceID'] = identifier(value['instanceId'])
                target = await ctx.resolve(entity, ref)
                if entity == 'Workflows' and target['InstanceID'] == workflow_id:
                    raise ValueError('Workflow 不能直接引用自身。')
            elif isinstance(value, (dict, list)):
                await resolve_route_references(ctx, value, workflow_id)


async def _snapshot(workflow):
    ctx = ReadContext(2)
    ref = {'InstanceID': workflow['id'], 'Name': workflow['name'], 'Revision': workflow['revision']}
    root = await ctx.resolve('Workflows', ref)
    if root.get('IsFrozen') is True or root.get('InstanceLocked') is True:
        raise ValueError('Workflow 已冻结或锁定。')
    expanded = await ctx.get('Workflows', workflow['id'], {'$expand': EXPAND})
    if (expanded.get('Name'), expanded.get('Revision')) != (workflow['name'], workflow['revision']):
        raise ValueError('展开的 Workflow 与指定版本不一致。')
    if _has_next_link(expanded) or not all(isinstance(expanded.get(key), list) for key in ('Steps', 'Gates')):
        raise ValueError('现场未返回完整 Steps 和 Gates，无法建立路线快照。')
    return {**root, 'Steps': expanded['Steps'], 'Gates': expanded['Gates']}


@mcp.tool
async def prepare_workflow_route_change(workflow_id: str, name: str, revision: str, changes: dict) -> str:
    """预览现有 Workflow 的子流程、分支、返工、路径选择器、Gates 和调度配置增量。用 Steps-Expanded/Gates-Expanded 包装明确的 add/change/delete 操作。通过既有 Workflow 计划执行及核实入口提交。"""
    from tools import import_plans as plans

    try:
        if not name.strip() or not revision.strip() or not changes or set(map(str.casefold, changes)) - ROUTE_FIELDS:
            raise ValueError('须明确名称、版本和路线字段。仅收步骤/关口增量及路线导航配置。')
        workflow = {'id': identifier(workflow_id), 'name': name, 'revision': revision, 'after_rows': []}
        method, path = 'PUT', '/api/Workflows/{key}'
        op, schemas = await native.read_operation_contract('Workflows', method, path)
        body = _normalize(changes, (method, path, op, schemas))
        before = await _snapshot(workflow)
        _validate_deltas(before, body)
        await resolve_route_references(ReadContext(), body, workflow_id)
        workflow.update(before=plans._stable(before), body=body)
        plan = {'kind': 'route_change', 'environment_id': plans._environment_id(), 'workflows': [workflow],
                'warning': '高级路线使用单个 Modeling PUT，确认实际变更后提交。'}
        plan_id, digest = uuid4().hex, plans._digest(plan)
        with plans._db() as db:
            db.execute('INSERT INTO plans VALUES (?,?,?,?,?,NULL)',
                       (plan_id, digest, raw_json(plan), 'ready', time.time()))
        return raw_json({'executable': True, 'plan_id': plan_id, 'plan_digest': digest,
                         'target': {'instance_id': workflow_id, 'name': name, 'revision': revision},
                         'before': workflow['before'], 'changes': body,
                         'execute_with': 'execute_workflow_import_plan',
                         'reconcile_with': 'reconcile_workflow_import_plan'})
    except (ValueError, KeyError, TypeError) as exc:
        return raw_json({'executable': False, 'error': str(exc)})


async def execute_route_plan(workflow, outcomes, plan_id):
    from tools import import_plans as plans

    before = await _snapshot(workflow)
    if plans._stable(before) != workflow['before']:
        raise ValueError('Workflow 配置在预览后发生变化，请重新预览。')
    _validate_deltas(before, workflow['body'])
    await resolve_route_references(ReadContext(), workflow['body'], workflow['id'])
    await plans._write('PUT', '/api/Workflows/' + workflow['id'], workflow['body'], outcomes, plan_id, workflow)
    after = await _snapshot(workflow)
    if not _effect_valid(after, workflow['body']):
        raise ValueError('MES 已返回，写入效果尚未匹配预览。请只读核实当前配置。')


async def reconcile_route_plan(workflow):
    from tools import import_plans as plans

    try:
        actual = await _snapshot(workflow)
        comparison = ('matches_planned_changes' if _effect_valid(actual, workflow['body'])
                      else 'matches_before' if plans._stable(actual) == workflow['before'] else 'different')
        return {'name': workflow['name'], 'revision': workflow['revision'], 'comparison': comparison}
    except (ValueError, KeyError, TypeError) as exc:
        return {'name': workflow['name'], 'revision': workflow['revision'], 'comparison': 'unknown', 'error': str(exc)}
