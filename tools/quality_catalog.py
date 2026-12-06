"""Modeling entity definitions for quality dictionaries and process templates."""
from typing import Literal


Dictionary = Literal[
    'Classifications', 'SubClassifications', 'PriorityLevels', 'Dispositions', 'QualityResolutionCodes',
    'NCRFailureCodes', 'NCRCauseCodes', 'NCRResolutionCodes', 'NCRFailureTypes',
    'FailureModes', 'FailureSeverities', 'FailureActionTypes',
]
CodeGroup = Literal[
    'FailureActionTypeGroups', 'FailureModeGroups', 'NCRCauseCodeGroups',
    'NCRFailureCodeGroups', 'NCRResolutionCodeGroups',
]
ProcessTemplate = Literal[
    'PlanTemplates', 'PhaseTemplates', 'ActivityTemplateInvestigations',
    'PlanTemplateDispositions', 'PhaseTemplateDispositions',
]
BaseTemplate = Literal['ProcessObjectTemplates']

SERVICES = {
    'Classifications': 'ClassificationMaint',
    'SubClassifications': 'SubClassificationMaint',
    'PriorityLevels': 'PriorityLevelMaint',
    'Dispositions': 'DispositionMaint',
    'QualityResolutionCodes': 'QualityResolutionCodeMaint',
    'NCRFailureCodes': 'NCRFailureCodeMaint',
    'NCRCauseCodes': 'NCRCauseCodeMaint',
    'NCRResolutionCodes': 'NCRResolutionCodeMaint',
    'NCRFailureTypes': 'NCRFailureTypeMaint',
    'FailureModes': 'FailureModeMaint',
    'FailureSeverities': 'FailureSeverityMaint',
    'FailureActionTypes': 'FailureActionTypeMaint',
    'FailureActionTypeGroups': 'FailureActionTypeGroupMaint',
    'FailureModeGroups': 'FailureModeGroupMaint',
    'NCRCauseCodeGroups': 'NCRCauseCodeGroupMaint',
    'NCRFailureCodeGroups': 'NCRFailureCodeGroupMaint',
    'NCRResolutionCodeGroups': 'NCRResolutionCodeGroupMaint',
    'PlanTemplates': 'PlanTemplateMaint',
    'PhaseTemplates': 'PhaseTemplateMaint',
    'ActivityTemplateInvestigations': 'ActivityTemplateInvestigationMaint',
    'PlanTemplateDispositions': 'PlanTemplateDispositionMaint',
    'PhaseTemplateDispositions': 'PhaseTemplateDispositionMaint',
    'ProcessObjectTemplates': 'ProcessObjectTemplateMaint',
}
GROUP_MEMBERS = {
    'FailureActionTypeGroups': 'FailureActionTypes', 'FailureModeGroups': 'FailureModes',
    'NCRCauseCodeGroups': 'NCRCauseCodes', 'NCRFailureCodeGroups': 'NCRFailureCodes',
    'NCRResolutionCodeGroups': 'NCRResolutionCodes',
}
DICTIONARY_REFERENCES = {
    'FailureModes': {'defaultSeverity': 'FailureSeverities', 'defaultType': 'FailureActionTypes'},
    'NCRCauseCodes': {'ncrResolutionCodeGroup': 'NCRResolutionCodeGroups'},
}
GROUP_COLLECTIONS = {'entries': 'Entries', 'groups': 'Groups', 'defaultForObjectTypes': 'DefaultForObjectTypes'}
GROUP_DETAILS = (*GROUP_COLLECTIONS.values(), 'ResolvedEntries')
TEMPLATE_COLLECTIONS = {'details': 'Details', 'organizations': 'Organizations'}
PLAN_COLLECTIONS = {**TEMPLATE_COLLECTIONS, 'approvalSheets': 'ApprovalSheets',
                    'onStartRules': 'onStartRules', 'onCompleteRules': 'onCompleteRules'}
COLLECTIONS = {
    **dict.fromkeys(GROUP_MEMBERS, GROUP_COLLECTIONS),
    'PlanTemplates': PLAN_COLLECTIONS, 'PhaseTemplates': PLAN_COLLECTIONS,
    'PlanTemplateDispositions': PLAN_COLLECTIONS, 'PhaseTemplateDispositions': PLAN_COLLECTIONS,
    'ActivityTemplateInvestigations': {
        **TEMPLATE_COLLECTIONS, 'failures': 'Failures', 'onExecuteRules': 'onExecuteRules',
    },
}
TEMPLATE_DETAILS = {
    **{key: {**fields, 'checklist': 'Checklist'} for key, fields in COLLECTIONS.items() if key not in GROUP_MEMBERS},
    'ProcessObjectTemplates': {**TEMPLATE_COLLECTIONS, 'checklist': 'Checklist'},
}
BASE_READ_ERROR = ('现场 ProcessObjectTemplates 的列表和计数返回 MES 2424886，基类型的 Name 不可查询。'
                   '请按确切实例 ID 查询详情，或列出具体的计划、阶段、调查和处置模板。')

TEMPLATE_REFERENCES = {
    'approvalSheetTemplate': 'ApprovalSheetTemplates', 'approvalDecisionList': 'ApprovalDecisionLists',
    'approver': 'Employees', 'approverRole': 'Roles',
    'failureMode': 'FailureModes', 'failureSeverity': 'FailureSeverities', 'failureType': 'FailureActionTypes',
    'disposition': 'Dispositions',
}
