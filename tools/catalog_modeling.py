"""Shared interfaces for catalog Modeling entities with verified contracts."""
import json
from typing import Literal, get_args

from core.http_client import request
from core.modeling_payload import normalize_modeling_payload
from tools import mcp, modeling_maintenance as native
from tools.modeling_details import _has_next_link, raw_json
from tools.process_context import ReadContext
from tools.production_reporting import identifier
from tools.resources import _list_configuration, reference


MaterialEntity = Literal[
    'ProductFamilies', 'Parts', 'PartFamilies', 'ResourceMaterialParts', 'ERPBOMs', 'ResourceBOMs',
    'BillTypes', 'SubstitutionReasons',
]
ProductionDefinition = Literal['ProcessTimers', 'MasterRecipes', 'Recipes', 'RecipeLists', 'TrainingRequirements']
ProductionReference = Literal['ProcessTimerTypes', 'DispatchRules', 'JobRepairCodes', 'TrainingPlans']
WorkInstructionEntity = Literal['ElectronicProcedures', 'TaskLists', 'MfgOrderProcedures', 'MfgOrderTaskLists']
MaintenanceConfiguration = Literal['Setups', 'MaintenanceClasses', 'MaintenanceReasons', 'DateReqs', 'RecurringDateReqs', 'ThruputReqs']
EquipmentCatalog = Literal['Carriers', 'CarrierFamilies', 'CarrierGroups', 'CarrierStatusCodes', 'CarrierStatusReasons',
                           'Tools', 'ToolPlans', 'ToolGroups', 'ToolFamilies', 'Scales', 'ScaleGroups', 'ScaleFamilies']
ShippingCatalog = Literal['ShipmentDestinations', 'ShipmentDestinationGrps', 'PrinterLabelDefinitions', 'PrintQueues']
RoutingCatalog = Literal['SchedulingRoutes', 'ERPRoutes', 'BillOfProcesses', 'ProductionProcesses']
QualityConfiguration = Literal['ChecklistTemplates', 'ResponseSets', 'ProcessModelTemplates', 'ActivityTemplates',
                               'TriageSpecs', 'TrainingReqGroups', 'StartReasons']
OrderCatalog = Literal['SalesOrders', 'Customers', 'Vendors', 'OrderTypes', 'Owners']
IdentityCatalog = Literal['SetupAccesses', 'Employees', 'EmployeeGroups', 'Roles', 'RolePermissionses',
                          'ESigRequirements', 'ESigRoleGroups', 'ESigMeanings', 'ShopFloorSettingses']
ListedCatalogEntity = (MaterialEntity | ProductionDefinition | ProductionReference | WorkInstructionEntity
                  | MaintenanceConfiguration | EquipmentCatalog | ShippingCatalog | RoutingCatalog
                  | QualityConfiguration | OrderCatalog | Literal['Documents', 'DocumentSets'])
ExtendedEntity = ListedCatalogEntity | Literal['ReleaseReasons']
IdentityCreatableEntity = Literal['ESigMeanings', 'SetupAccesses']
CatalogCreateEntity = ExtendedEntity | IdentityCreatableEntity
CatalogUpdateEntity = ExtendedEntity | IdentityCatalog
MaintenanceEntity = MaterialEntity | Literal['Products', 'ProductTypes', 'BOMs', 'Workflows']
CatalogEntity = MaintenanceEntity | ExtendedEntity | IdentityCatalog
DetailEntity = ExtendedEntity | IdentityCatalog
BrowsableEntity = ListedCatalogEntity | IdentityCatalog | Literal['BOMs']
RevisionEntity = Literal['Products', 'ResourceMaterialParts', 'ERPBOMs', 'ResourceBOMs', 'Workflows', 'Documents',
                         'ProcessTimers', 'MasterRecipes', 'Recipes', 'RecipeLists', 'TrainingRequirements',
                         'ElectronicProcedures', 'TaskLists', 'MfgOrderProcedures', 'MfgOrderTaskLists',
                         'Setups', 'DateReqs', 'RecurringDateReqs', 'ThruputReqs', 'PrinterLabelDefinitions',
                         'SchedulingRoutes', 'ERPRoutes', 'BillOfProcesses', 'ProductionProcesses',
                         'ChecklistTemplates', 'ProcessModelTemplates']
CatalogOperation = Literal['list', 'get', 'count', 'selection_values', 'create', 'update', 'delete', 'revise']
EntityService = {
    'Products': 'ProductMaint', 'ProductTypes': 'ProductTypeMaint', 'ProductFamilies': 'ProductFamilyMaint',
    'Parts': 'PartMaint', 'PartFamilies': 'PartFamilyMaint', 'ResourceMaterialParts': 'ResourceMaterialPartMaint',
    'BOMs': 'BOMMaint', 'ERPBOMs': 'ERPBOMMaint', 'ResourceBOMs': 'ResourceBOMMaint',
    'BillTypes': 'BillTypeMaint', 'SubstitutionReasons': 'SubstitutionReasonMaint',
    'Workflows': 'WorkflowMaint',
    'Documents': 'DocumentMaint', 'DocumentSets': 'DocumentSetMaint',
    'ProcessTimers': 'ProcessTimerMaint', 'ProcessTimerTypes': 'ProcessTimerTypeMaint',
    'MasterRecipes': 'MasterRecipeMaint', 'Recipes': 'RecipeMaint', 'RecipeLists': 'RecipeListMaint',
    'TrainingRequirements': 'TrainingRequirementMaint', 'TrainingPlans': 'TrainingPlanMaint',
    'DispatchRules': 'DispatchRuleMaint', 'JobRepairCodes': 'JobRepairCodeMaint',
    'ElectronicProcedures': 'ElectronicProcedureMaint', 'TaskLists': 'TaskListMaint',
    'MfgOrderProcedures': 'MfgOrderProcedureMaint', 'MfgOrderTaskLists': 'MfgOrderTaskListMaint',
    'Setups': 'SetupMaint', 'SetupAccesses': 'SetupAccessMaint', 'MaintenanceClasses': 'MaintenanceClassMaint',
    'MaintenanceReasons': 'MaintenanceReasonMaint', 'DateReqs': 'DateReqMaint',
    'RecurringDateReqs': 'RecurringDateReqMaint', 'ThruputReqs': 'ThruputReqMaint',
    'Carriers': 'CarrierMaint', 'CarrierFamilies': 'CarrierFamilyMaint', 'CarrierGroups': 'CarrierGroupMaint',
    'CarrierStatusCodes': 'CarrierStatusCodeMaint', 'CarrierStatusReasons': 'CarrierStatusReasonMaint',
    'Tools': 'ToolMaint', 'ToolPlans': 'ToolPlanMaint', 'ToolGroups': 'ToolGroupMaint', 'ToolFamilies': 'ToolFamilyMaint',
    'Scales': 'ScaleMaint', 'ScaleGroups': 'ScaleGroupMaint', 'ScaleFamilies': 'ScaleFamilyMaint',
    'ShipmentDestinations': 'ShipmentDestinationMaint', 'ShipmentDestinationGrps': 'ShipmentDestinationGrpMaint',
    'PrinterLabelDefinitions': 'PrinterLabelDefinitionMaint', 'PrintQueues': 'PrintQueueMaint',
    'SchedulingRoutes': 'SchedulingRouteMaint', 'ERPRoutes': 'ERPRouteMaint',
    'BillOfProcesses': 'BillOfProcessMaint', 'ProductionProcesses': 'ProductionProcessMaint',
    'ChecklistTemplates': 'ChecklistTemplateMaint', 'ResponseSets': 'ResponseSetMaint',
    'ProcessModelTemplates': 'ProcessModelTemplateMaint', 'ActivityTemplates': 'ActivityTemplateMaint',
    'TriageSpecs': 'TriageSpecMaint', 'TrainingReqGroups': 'TrainingReqGroupMaint',
    'ShopFloorSettingses': 'ShopFloorSettingsMaint', 'StartReasons': 'StartReasonMaint', 'ReleaseReasons': 'ReleaseReasonMaint',
    'SalesOrders': 'SalesOrderMaint', 'Customers': 'CustomerMaint', 'Vendors': 'VendorMaint',
    'OrderTypes': 'OrderTypeMaint', 'Owners': 'OwnerMaint',
    'Employees': 'EmployeeMaint', 'EmployeeGroups': 'EmployeeGroupMaint', 'Roles': 'RoleMaint',
    'RolePermissionses': 'RolePermissionsMaint', 'ESigRequirements': 'ESigRequirementMaint',
    'ESigRoleGroups': 'ESigRoleGroupMaint', 'ESigMeanings': 'ESigMeaningMaint',
}
REVISIONED = {*get_args(RevisionEntity), 'BOMs'}
IDENTITY_ENTITIES = frozenset(get_args(IdentityCatalog))
IDENTITY_FIELDS = ('InstanceID', 'Name')
IDENTITY_METADATA = {'description': 'Description', 'notes': 'Notes'}
WRITABLE_CATALOG_ENTITIES = frozenset(value for group in get_args(ExtendedEntity) for value in get_args(group))
INSTRUCTION_DETAILS = {'ElectronicProcedures': 'EProcedureDetails', 'MfgOrderProcedures': 'EProcedureDetails',
                       'TaskLists': 'Tasks', 'MfgOrderTaskLists': 'Tasks'}
PROCEDURE_TASK_LIST = {'ElectronicProcedures': 'TaskLists', 'MfgOrderProcedures': 'MfgOrderTaskLists'}
DELTA_COLLECTIONS = {
    'DocumentSets': ('documentEntries',), 'MasterRecipes': ('eProcedureDetails',),
    'RecipeLists': ('tasks',), 'TrainingRequirements': ('trainers',),
    'ElectronicProcedures': ('eProcedureDetails', 'eProcedureVariantDetails'),
    'MfgOrderProcedures': ('eProcedureDetails', 'eProcedureVariantDetails'),
    'TaskLists': ('tasks', 'variantTasks'), 'MfgOrderTaskLists': ('tasks', 'variantTasks'),
    'ProductionProcesses': ('eProcedureDetails',), 'BillOfProcesses': ('billOfProcessOverrides',),
    'ChecklistTemplates': ('checklistEntries',),
    'CarrierGroups': ('entries', 'groups'), 'ToolPlans': ('details',),
    'ShipmentDestinationGrps': ('entries', 'groups'), 'PrinterLabelDefinitions': ('labelTags',),
    'SchedulingRoutes': ('routeSteps',), 'ERPRoutes': ('routeSteps',),
    'ProcessModelTemplates': ('details', 'organizations', 'onCompleteRules', 'onStartRules'),
    'ActivityTemplates': ('details', 'organizations', 'onExecuteRules'),
    'TriageSpecs': ('triageSpecDetails', 'businessRules'), 'TrainingReqGroups': ('entries', 'groups'),
}
ROUTES = {
    'list': ('GET', ''), 'get': ('GET', '/{key}'), 'count': ('GET', '/$count'),
    'selection_values': ('POST', '/RequestSelectionValues'), 'create': ('POST', ''),
    'update': ('PUT', '/{key}'), 'delete': ('DELETE', '/{key}'), 'revise': ('PATCH', ''),
}


def _native_service(entity):
    return native.MaintenanceService(EntityService[entity], entity, 'item', revisioned=entity in REVISIONED)


def _error(exc):
    return raw_json({'submission_state': 'not_submitted', 'error': str(exc)})


def _require_writable_catalog(entity):
    if entity not in WRITABLE_CATALOG_ENTITIES:
        raise ValueError('该实体未开放目录写入。')


async def _identity_record(entity, ref, fields):
    ctx = ReadContext(1)
    params = {'$select': ','.join(fields)}
    instance_id = ref.get('InstanceID')
    if instance_id is None:
        params.update({'$top': 2, '$filter': "Name eq '" + ref['Name'].replace("'", "''") + "'"})
        found = await ctx.get(entity, params=params)
        rows = found.get('value')
        if _has_next_link(found) or not isinstance(rows, list) or len(rows) != 1:
            raise ValueError('名称查询未唯一匹配。')
        data = rows[0]
    else:
        data = await ctx.get(entity, instance_id, params)
    if not isinstance(data, dict):
        raise ValueError('目录项响应须为对象。')
    actual_id = identifier(data.get('InstanceID'))
    if (_has_next_link(data) or not data.get('Name') or ref.get('Name', data['Name']) != data['Name']
            or instance_id is not None and actual_id != instance_id or not set(fields) <= data.keys()):
        raise ValueError('目录返回身份或指定字段不完整。')
    return {key: data[key] for key in fields}


def _identity_metadata_fields(fields, *, creating=False):
    allowed = set(IDENTITY_METADATA)
    if creating:
        allowed.add('name')
    if not fields or any(not isinstance(key, str) or key.casefold() not in allowed for key in fields):
        raise ValueError('管理目录只接受 description、notes；创建定义时另提供 name。')
    if any(not isinstance(value, str) for value in fields.values()):
        raise ValueError('管理目录描述和备注须使用明确文本，清空请使用空字符串。')


async def _update_identity_metadata(entity, instance_id, expected_name, fields, expected_revision):
    if expected_revision is not None:
        raise ValueError('该管理资料按名称管理。')
    _identity_metadata_fields(fields)
    contract = await _contract(entity, 'update')
    target = {'InstanceID': identifier(instance_id), 'Name': _nonempty(expected_name, 'expected_name')}
    body = _body(entity, {'name': target['Name'], **fields}, contract, require_fields=True)
    changes = {IDENTITY_METADATA[key.casefold()]: value for key, value in body.items() if key.casefold() != 'name'}
    projection = (*IDENTITY_FIELDS, 'IsFrozen', 'InstanceLocked', *changes)
    before = await _identity_record(entity, target, projection)
    if before['IsFrozen'] is not False or before['InstanceLocked'] is not False:
        raise ValueError('该对象已冻结、锁定或状态未知。')
    if all(before[key] == value for key, value in changes.items()):
        return raw_json({'entity': entity, 'instance_id': instance_id, 'submission_state': 'not_needed', 'readback': before})
    method, template, _, _ = contract
    path = template.format(key=instance_id)
    response = await request(method, path, body=body, response_formatter=raw_json)
    outcome = {'entity': entity, 'instance_id': instance_id, 'route': path, 'submission_state': 'unknown', 'verified': False}
    if response.startswith(('❌', 'Error')):
        return raw_json({**outcome, 'readback_required': True})
    try:
        after = await _identity_record(entity, target, projection)
        checks = {key: after[key] == value for key, value in changes.items()}
        ack = response.startswith('✅ PUT succeeded (HTTP 204, empty body).')
        if not ack:
            envelope = json.loads(response)
            ack = isinstance(envelope, dict) and not (envelope.get('error') or envelope.get('ErrorCode'))
        outcome.update(readback=after, field_checks=checks,
                       submission_state='acknowledged' if ack else 'unknown', verified=ack and all(checks.values()))
    except (ValueError, KeyError, TypeError, AttributeError):
        outcome['readback_required'] = True
    return raw_json(outcome)


def _route(entity, operation):
    if entity not in EntityService:
        raise ValueError('实体不在此目录工具范围。')
    method, suffix = ROUTES[operation]
    return method, f'/api/{entity}{suffix}'


async def _contract(entity, operation, key_format='path'):
    method, path = _route(entity, operation)
    if key_format == 'odata' and path.endswith('/{key}'):
        path = path.removesuffix('/{key}') + '({key})'
    op, schemas = await native.read_operation_contract(entity, method, path)
    return method, path, op, schemas


def _body(entity, fields, contract, *, require_fields=False):
    method, path, op, schemas = contract
    if require_fields and not fields:
        raise ValueError('请提供明确的实体字段。')
    native._check_credentials(fields)
    if entity == 'Documents' and any(key.casefold() == 'uploadfile' for key in fields):
        raise ValueError('文件上传需要已核实的部署文件服务。此入口维护文档记录。')
    schema = native.request_body_schema(op, schemas, method, path)
    collections = DELTA_COLLECTIONS.get(entity, ())
    allowed_deltas = {collection + '-Expanded' for collection in collections}
    payload = normalize_modeling_payload(entity, fields, schema, schemas, strict=True, odata_deltas=bool(collections))
    for key in payload:
        if key.endswith('-Expanded') and key not in allowed_deltas:
            raise ValueError('该集合未开放增量维护。')
    for collection in collections:
        if collection in payload and collection + '-Expanded' in payload:
            raise ValueError(f'{collection} 请明确使用一种表示方式。')
    if require_fields and method in ('POST', 'PATCH'):
        present = {key for key, value in payload.items() if value is not None}
        for collection in collections:
            alternate = collection + '-Expanded'
            if present & {collection, alternate}:
                # Swagger lists both wire forms as required for the same collection.
                present.update((collection, alternate))
        if missing := set(schema.get('required', ())) - present:
            raise ValueError('缺少必填字段 ' + ', '.join(sorted(missing)))
    return payload


def _value(fields, key):
    return next((value for name, value in fields.items() if name.casefold() == key.casefold()), None)


def _nonempty(value, field):
    if not isinstance(value, str) or not value.strip() or value != value.strip() or '\x00' in value:
        raise ValueError(f'{field} 须为无首尾空白的非空字符串。')
    return value


async def _check_procedure_task_lists(entity, payload):
    task_entity = PROCEDURE_TASK_LIST.get(entity)
    if not task_entity:
        return
    links = list(payload.get('eProcedureDetails') or ())
    links.extend(item.get('value') for item in payload.get('eProcedureDetails-Expanded') or () if item.get('value'))
    if len(links) > 100:
        raise ValueError('一次最多核对100条作业指导明细。')
    ctx = ReadContext(200)
    for link in links:
        if 'taskList' not in link:
            continue
        ref = link['taskList']
        if (not isinstance(ref, dict) or ref.get('useROR') not in (None, False)
                or not ref.get('revision') or not (ref.get('name') or ref.get('instanceId'))):
            raise ValueError('作业指导中的任务清单须明确指定固定版本。')
        row = await ctx.resolve(task_entity, reference(ref.get('name', ''),
            identifier(ref['instanceId']) if ref.get('instanceId') is not None else None, ref['revision']))
        if row.get('IsFrozen') is True:
            raise ValueError('作业指导引用的任务清单已冻结。')
        link['taskList'] = {**ref, 'name': row['Name'], 'revision': row['Revision'],
                            'instanceId': identifier(row['InstanceID']), 'useROR': False}


async def _find(entity, name, revision=None):
    filters = ["Name eq '" + name.replace("'", "''") + "'"]
    if revision is not None:
        filters.append("Revision eq '" + revision.replace("'", "''") + "'")
    result = await ReadContext(1).get(entity, params={'$top': 2, '$filter': ' and '.join(filters)})
    rows = result.get('value')
    if not isinstance(rows, list) or any(
        not isinstance(row, dict) or str(row.get('Name', '')).casefold() != name.casefold()
        or (revision is not None and str(row.get('Revision', '')).casefold() != revision.casefold()) for row in rows
    ):
        raise ValueError('同名检查的返回结果无法核实。')
    if not rows and _has_next_link(result):
        raise ValueError('同名检查出现空分页，无法核实名称是否可用。')
    return rows


async def _target(entity, instance_id, name, revision):
    ref = {'InstanceID': identifier(instance_id), 'Name': _nonempty(name, 'expected_name')}
    if entity in REVISIONED:
        ref['Revision'] = _nonempty(revision, 'expected_revision')
    row = await ReadContext(1).resolve(entity, ref, revisioned=entity in REVISIONED)
    if row.get('IsFrozen') is True or row.get('InstanceLocked') is True:
        raise ValueError('该对象已冻结或锁定。')
    return row


async def _submit(entity, method, path, body, *, instance_id=None, name=None, revision=None):
    response = await request(method, path, body=body, response_formatter=raw_json)
    result = {'entity': entity, 'instance_id': instance_id, 'route': path, 'mes_response': response}
    if response.startswith(('❌', 'Error')):
        return raw_json(result)
    try:
        if method == 'DELETE':
            readback = await request('GET', path, response_formatter=raw_json)
            result['original_instance_missing'] = readback.startswith('❌ HTTP 404 Error\n')
        else:
            ref = {'InstanceID': instance_id} if instance_id else {'Name': name}
            if revision is not None:
                ref['Revision'] = revision
            if entity in IDENTITY_ENTITIES:
                result['readback'] = await _identity_record(entity, ref, (*IDENTITY_FIELDS, *IDENTITY_METADATA.values()))
            else:
                result['readback'] = await ReadContext(2).resolve(entity, ref, revisioned=entity in REVISIONED)
    except ValueError as exc:
        result['readback_error'] = str(exc)
    return raw_json(result)


@mcp.tool
async def list_catalog_items(
    entity: BrowsableEntity, name: str = '', revision: str | None = None, offset: int = 0, limit: int = 20,
) -> str:
    """分页查询 Modeling 目录。人员、权限、签名及现场设置仅返回名称和实例ID。"""
    try:
        _route(entity, 'list')
        if revision is not None and entity not in REVISIONED:
            raise ValueError('该实体按名称管理，无版本筛选。')
        if entity in IDENTITY_ENTITIES:
            return await _list_configuration(entity, 'rows', name, offset, limit, select=IDENTITY_FIELDS)
        return await _list_configuration(entity, 'rows', name, offset, limit, revision=revision)
    except (ValueError, TypeError) as exc:
        return _error(exc)


@mcp.tool
async def get_catalog_item(
    entity: DetailEntity, name: str = '', revision: str | None = None, instance_id: str | None = None,
    include_details: bool = False,
) -> str:
    """读取目录实体详情。版本化实体须明确名称及版本，或使用真实 InstanceID。作业指导和任务清单可用include_details展开明细。"""
    try:
        _route(entity, 'get')
        ref = reference(name, identifier(instance_id) if instance_id is not None else None, revision)
        ctx = ReadContext(3 if include_details else 2)
        if entity in IDENTITY_ENTITIES:
            if revision is not None:
                raise ValueError('该管理资料按名称管理。')
            fields = (*IDENTITY_FIELDS, *IDENTITY_METADATA.values()) if include_details else IDENTITY_FIELDS
            return raw_json({'entity': entity, 'data': await _identity_record(entity, ref, fields), 'complete': True})
        data = await ctx.resolve(entity, ref, revisioned=entity in REVISIONED)
        if include_details:
            field = INSTRUCTION_DETAILS.get(entity)
            if not field:
                raise ValueError('该实体当前未提供明细展开。')
            base = data
            data = await ctx.get(entity, identifier(base['InstanceID']), {'$expand': field})
            if (any(data.get(key) != base.get(key) for key in ('InstanceID', 'Name', 'Revision'))
                    or not isinstance(data.get(field), list)):
                raise ValueError('明细展开未核实实体身份或缺少集合。')
        return raw_json({'entity': entity, 'data': data, 'complete': not _has_next_link(data)})
    except (ValueError, TypeError) as exc:
        return _error(exc)


@mcp.tool
async def get_catalog_contract(
    entity: CatalogEntity, operation: CatalogOperation | native.MaintenanceOperation,
    maintenance: bool = False, keyed: bool = True, key_format: native.KeyFormat = 'path',
    schema_name: str = '',
) -> str:
    """读取现场 Swagger。maintenance=true 查看原生维护服务，schema_name 查看请求引用类型。"""
    try:
        if maintenance:
            return await native.get_contract(_native_service(entity), operation, keyed, key_format, schema_name)
        method, path, op, schemas = await _contract(entity, operation, key_format)
        out = {'method': method, 'path': path, 'parameters': op.get('parameters', [])}
        if schema_name:
            out['schema'] = schemas[schema_name]
        elif 'requestBody' in op:
            out['schema'] = native.request_body_schema(op, schemas, method, path)
        return raw_json(out)
    except (ValueError, KeyError, TypeError) as exc:
        return _error(exc)


@mcp.tool
async def count_catalog_items(entity: BrowsableEntity) -> str:
    """读取 BOM 或新增目录实体的现场 OData 总数。"""
    try:
        method, path, _, _ = await _contract(entity, 'count')
        return await request(method, path, response_formatter=raw_json)
    except (ValueError, KeyError, TypeError) as exc:
        return _error(exc)


@mcp.tool
async def get_employee_training_records(employee_name: str, requirement_name: str, requirement_revision: str) -> str:
    """按明确员工和固定培训要求版本读取持久培训记录，最多100条。返回原状态和有效期资料。"""
    from tools.production_reporting import query_rows

    try:
        ctx = ReadContext(4)
        employee = await ctx.resolve('Employees', {'Name': _nonempty(employee_name, 'employee_name')}, revisioned=False)
        definition = await ctx.resolve('TrainingRequirements', {
            'Name': _nonempty(requirement_name, 'requirement_name'),
            'Revision': _nonempty(requirement_revision, 'requirement_revision'),
        })
        employee_id = identifier(employee['InstanceID'])
        requirement_id = identifier(definition['InstanceID'])
        rows = await query_rows(
            'SELECT TOP 101 TrainingRecordId,EmployeeId,TrainingRequirementId,StatusId,Permission,SetupAccessId,'
            'ExpirationDateGMT,IsFrozen FROM TrainingRecord '
            f"WHERE EmployeeId='{employee_id}' AND TrainingRequirementId='{requirement_id}' ORDER BY TrainingRecordId"
        )
        if any(row.get('EmployeeId') != employee_id or row.get('TrainingRequirementId') != requirement_id for row in rows):
            raise ValueError('培训记录与指定员工或培训要求版本不符。')
        return raw_json({'employee_id': employee_id, 'training_requirement_id': requirement_id,
                         'training_requirement_revision': definition['Revision'], 'rows': rows[:100],
                         'truncated': len(rows) > 100})
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        return raw_json({'error': str(exc), 'complete': False})


@mcp.tool
async def request_catalog_selection_values(
    entity: CatalogEntity, selection_values_expression: str | None = None, fields: dict | None = None,
    maintenance: bool = False,
) -> str:
    """读取目录选择值。Products 和 ProductTypes 的普通表单沿用各自既有入口，maintenance=true 使用原生维护表单。"""
    try:
        if entity in IDENTITY_ENTITIES:
            raise ValueError('该实体仅提供名称和实例ID查询。')
        if maintenance:
            return await native.invoke(_native_service(entity), 'selection_values', fields,
                                       selection_values_expression=selection_values_expression)
        existing = {'Products': 'request_product_selection_values', 'ProductTypes': 'request_producttype_selection_values',
                    'Workflows': 'request_workflow_selection_values'}
        if entity in existing:
            raise ValueError('请选择 ' + existing[entity] + '。')
        contract = await _contract(entity, 'selection_values')
        method, path, op, _ = contract
        body = _body(entity, fields, contract) if fields is not None else None
        params = None
        if selection_values_expression is not None:
            if not any(p.get('name') == 'selectionValuesExpression' and p.get('in') == 'query'
                       for p in op.get('parameters', [])):
                raise ValueError('现场契约未声明选择值表达式参数。')
            params = {'selectionValuesExpression': selection_values_expression}
        return await request(method, path, body=body, params=params, response_formatter=raw_json)
    except (ValueError, KeyError, TypeError) as exc:
        return _error(exc)


@mcp.tool
async def create_catalog_item(entity: CatalogCreateEntity, fields: dict) -> str:
    """创建新增目录实体。按现场契约填写字段，版本化实体须提供版本。同名版本系列走专用升版入口。"""
    try:
        if entity in get_args(IdentityCreatableEntity):
            _identity_metadata_fields(fields, creating=True)
        else:
            _require_writable_catalog(entity)
        contract = await _contract(entity, 'create')
        body = _body(entity, fields, contract, require_fields=True)
        name = _nonempty(_value(body, 'name'), 'name')
        revision = _nonempty(_value(body, 'revision'), 'revision') if entity in REVISIONED else None
        await _check_procedure_task_lists(entity, body)
        if await _find(entity, name):
            raise ValueError('目标名称已存在，请查询现有对象或使用显式升版。')
        method, path, _, _ = contract
        return await _submit(entity, method, path, body, name=name, revision=revision)
    except (ValueError, KeyError, TypeError) as exc:
        return _error(exc)


@mcp.tool
async def update_catalog_item(
    entity: CatalogUpdateEntity, instance_id: str, expected_name: str, fields: dict, expected_revision: str | None = None,
) -> str:
    """按 ID 和预期名称修改目录。员工、权限、签名及现场设置仅支持描述和备注，按原 ID 核实。"""
    try:
        if entity in IDENTITY_ENTITIES:
            return await _update_identity_metadata(entity, instance_id, expected_name, fields, expected_revision)
        _require_writable_catalog(entity)
        contract = await _contract(entity, 'update')
        body = _body(entity, fields, contract, require_fields=True)
        target = await _target(entity, instance_id, expected_name, expected_revision)
        if any(key.casefold() in {'revision', 'isrevofrcd'} for key in body):
            raise ValueError('升版或 ROR 切换请使用 revise_catalog_item。')
        await _check_procedure_task_lists(entity, body)
        if any(key.casefold() == 'name' for key in body):
            new_name = _nonempty(_value(body, 'name'), 'name')
            if new_name != target['Name'] and await _find(entity, new_name):
                raise ValueError('新名称已存在。')
        method, path, _, _ = contract
        return await _submit(entity, method, path.format(key=instance_id), body, instance_id=instance_id,
                             revision=expected_revision)
    except (ValueError, KeyError, TypeError) as exc:
        return _error(exc)


@mcp.tool
async def delete_catalog_item(
    entity: ExtendedEntity, instance_id: str, expected_name: str, expected_revision: str | None = None,
) -> str:
    """删除新增目录实体的明确实例。标准 BOM 整份删除使用 prepare_bom_change(action=delete)。"""
    try:
        _require_writable_catalog(entity)
        method, path, _, _ = await _contract(entity, 'delete')
        await _target(entity, instance_id, expected_name, expected_revision)
        return await _submit(entity, method, path.format(key=instance_id), None, instance_id=instance_id)
    except (ValueError, KeyError, TypeError) as exc:
        return _error(exc)


@mcp.tool
async def revise_catalog_item(
    entity: RevisionEntity, action: Literal['create_revision', 'set_current'], name: str, revision: str,
    instance_id: str, expected_revision: str, fields: dict | None = None,
) -> str:
    """显式创建后续版本或设为 ROR。创建时 instance_id 指当前源 ROR，fields 指新区明确配置。切换时 ID 和版本指现有目标。"""
    try:
        revision = _nonempty(revision, 'revision')
        target = await _target(entity, instance_id, name, expected_revision)
        if action == 'create_revision':
            if target.get('IsRevOfRcd') is not True or revision.casefold() == expected_revision.casefold():
                raise ValueError('升版须指定现行 ROR 源及不同的目标版本。')
            if not fields or any(k.casefold() in {'name', 'revision', 'isrevofrcd'} for k in fields):
                raise ValueError('请提供明确的新版本配置，身份和 ROR 字段由工具设置。')
            contract = await _contract(entity, 'revise')
            payload = {'name': name, 'revision': revision, 'isRevOfRcd': False, **fields}
            if entity == 'Workflows':
                from tools.workflow_route_edit import normalize_workflow_revision, resolve_route_references
                body = normalize_workflow_revision(payload, contract)
                await resolve_route_references(ReadContext(), body)
            else:
                body = _body(entity, payload, contract, require_fields=True)
            await _check_procedure_task_lists(entity, body)
            if await _find(entity, name, revision):
                raise ValueError('目标版本已存在。')
            method, path, _, _ = contract
            return await _submit(entity, method, path, body, name=name, revision=revision)
        if expected_revision != revision or fields is not None:
            raise ValueError('切换 ROR 时版本须与目标实例一致，fields 应省略。')
        if target.get('IsRevOfRcd') is True:
            return raw_json({'submission_state': 'not_needed', 'readback': target})
        contract = await _contract(entity, 'update')
        body = _body(entity, {'isRevOfRcd': True}, contract, require_fields=True)
        method, path, _, _ = contract
        return await _submit(entity, method, path.format(key=instance_id), body, instance_id=instance_id, revision=revision)
    except (ValueError, KeyError, TypeError) as exc:
        return _error(exc)


@mcp.tool
async def update_catalog_maintenance(
    entity: MaintenanceEntity, instance_id: str, expected_name: str, fields: dict,
    expected_revision: str | None = None, key_format: native.KeyFormat = 'path',
) -> str:
    """按实体选择原生维护服务的 PUT，用于变更包等原生维护字段。普通 CRUD 沿用实体工具。"""
    try:
        _check_specialized_actions(entity, fields)
        return await native.update(_native_service(entity), instance_id, expected_name, fields, key_format,
                                   expected_revision)
    except (ValueError, KeyError, TypeError) as exc:
        return _error(exc)


@mcp.tool
async def perform_catalog_maintenance_event(
    entity: MaintenanceEntity, event_name: str | None = None, parameters: list[dict] | None = None, fields: dict | None = None,
    instance_id: str | None = None, expected_name: str | None = None, expected_revision: str | None = None,
    key_format: native.KeyFormat = 'path', advanced: bool = False, second_event_name: str | None = None,
    second_parameters: list[dict] | None = None, before_event_data: dict | None = None,
    after_event_data: dict | None = None,
) -> str:
    """调用明确的现场原生维护事件。advanced=true 使用高级事件契约。已有专用流程的业务动作使用专用工具。"""
    try:
        service = _native_service(entity)
        for context in (fields, before_event_data, after_event_data):
            if context is not None:
                _check_specialized_actions(entity, context)
        if advanced:
            if fields is not None:
                raise ValueError('高级事件使用 before_event_data 或 after_event_data。')
            return await native.advanced_event(service, event_name, parameters, second_event_name, second_parameters,
                                               before_event_data, after_event_data, instance_id, expected_name,
                                               key_format, expected_revision)
        if any(value is not None for value in (second_event_name, second_parameters, before_event_data, after_event_data)):
            raise ValueError('高级事件参数须使用 advanced=true。')
        return await native.perform_event(service, event_name, parameters, fields, instance_id, expected_name,
                                          key_format, expected_revision)
    except (ValueError, KeyError, TypeError) as exc:
        return _error(exc)


def _check_specialized_actions(entity, fields):
    changes = _value(fields, 'objectChanges')
    if not changes:
        return
    if not isinstance(changes, dict):
        raise ValueError('objectChanges 须为 JSON 对象。')
    if entity == 'BOMs':
        raise ValueError('标准 BOM 内容维护使用 prepare_bom_change。')
    if entity == 'Workflows' and any(k.casefold() in {
        'steps', 'steps-expanded', 'gates', 'gates-expanded', 'firststep', 'schedulingroute', 'revision', 'isrevofrcd',
    } for k in changes):
        raise ValueError('Workflow 路线修改和版本维护分别使用其专用入口。')
    if entity == 'Products' and any(k.casefold() in ('bom', 'isrevofrcd', 'revision') for k in changes):
        raise ValueError('产品 BOM 关联及升版分别使用其专用工具。')
    if len(fields) == 1:
        raise ValueError('普通实体字段更新使用对应的实体更新工具。')
