"""Status definitions and read-only contracts for personnel record services."""
from typing import Literal


Configuration = Literal['TrainingRecordStatuses', 'OrderStatuses', 'MfgOrderTaskStatuses']
RecordService = Literal['TrainingRecordMaint', 'DelegationTaskMaint']

SERVICES = {
    'TrainingRecordStatuses': 'TrainingRecordStatusMaint',
    'OrderStatuses': 'OrderStatusMaint',
    'MfgOrderTaskStatuses': 'MfgOrderTaskStatusMaint',
}
TRAINING_PERMISSION = {'Allow': 1, 'Disallow': 2, 'AllowWithESig': 3}
RECORD_CONTRACTS = {
    'TrainingRecordMaint': (
        '员工培训记录。服务根对象要求员工和培训要求引用，记录明细要求培训状态。',
        'Swagger 列出 GetTrainingRecord、ValidateTrainer、ValidateEmployeeRoleCombination、'
        'ValidateESigRequirement 和 SetTrainingRecordExpirationDateGMT。'
        '培训权限、签名及保存次序仍须核实。记录查询使用 get_employee_training_records。',
    ),
    'DelegationTaskMaint': (
        '按日期的变更管理委托。现场 ApplicationType 选择值为 ChangeManagement（1）。',
        '任务要求委托双方、原因和起止 GMT。创建、改期、撤销的事件次序、授权、撤销时点和实际应用范围仍须核实。'
        '日期记录查询使用 list_approval_date_delegations，审批条目转派沿用其原生计划。',
    ),
}
RECORD_ENVELOPES_NOTE = (
    '集合 PerformEvent 只声明 event；按键 PerformEvent 另接收 data。'
    'AdvancedPerformEvent 声明前后数据和两步事件，具体可执行组合仍待核实。'
)
