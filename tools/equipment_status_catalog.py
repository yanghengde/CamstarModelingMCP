"""Equipment and scale status configuration contracts."""
from typing import Literal


Configuration = Literal[
    'ResStatusCodeGroups', 'ResStatusReasonGroups', 'ScaleStatusCodes', 'ScaleStatusReasons',
    'ReturnedEquipmentActions',
]
AssignmentService = Literal['AssignedMaintReqMaint', 'ResourceMaintReqMaint', 'MaintClassMaintReqMaint']

SERVICES = {
    'ResStatusCodeGroups': 'ResStatusCodeGroupMaint',
    'ResStatusReasonGroups': 'ResStatusReasonGroupMaint',
    'ScaleStatusCodes': 'ScaleStatusCodeMaint',
    'ScaleStatusReasons': 'ScaleStatusReasonMaint',
    'ReturnedEquipmentActions': 'ReturnedEquipmentActionMaint',
}
GROUP_MEMBERS = {
    'ResStatusCodeGroups': 'ResourceStatusCodes',
    'ResStatusReasonGroups': 'ResourceStatusReasons',
}
STATUS_SUBTYPES = {
    'ResourceStatusCodes': {'CarrierStatusCode': 'CarrierStatusCodes', 'ScaleStatusCode': 'ScaleStatusCodes'},
    'ResourceStatusReasons': {'CarrierStatusReason': 'CarrierStatusReasons', 'ScaleStatusReason': 'ScaleStatusReasons'},
}
ASSIGNMENT_SCOPES = {
    'AssignedMaintReqMaint': '通用保养关联，parentDataObject 为基础对象引用。',
    'ResourceMaintReqMaint': '设备保养关联，契约包含 parentDataObject 和 resourceGroup。',
    'MaintClassMaintReqMaint': '维护类保养关联，契约包含 parentDataObject 和 resource。',
}
ASSIGNMENT_NOTE = (
    '现场 Swagger 声明 New、ExecuteAdd、Load、Delete 和 ExecuteDelete。集合 PerformEvent 请求体只声明 event，'
    '按键路由另接收 data。新增与解绑的完整调用、父对象/关联键及影响范围仍待核实。'
    '单设备直接启用和停用使用 prepare_resource_activation。'
)


def status_catalog(base, ref):
    subtype = ref.get('cdoTypeName')
    if subtype is None or subtype == base.removesuffix('s'):
        return base
    try:
        return STATUS_SUBTYPES[base][subtype]
    except KeyError:
        raise ValueError(f'{base} 不支持该状态引用类型。') from None
