"""Verified Modeling schema details for process, activity and rule catalogs."""
from typing import Literal


BusinessRevision = Literal[
    'BusinessProcessSpecs', 'BusinessProcessWorkflows', 'ActivitySpecs', 'ActivityWorkflows', 'SwitchingRules',
]
BusinessCatalog = BusinessRevision | Literal[
    'BusinessRules', 'BusinessRuleHandlers', 'ScheduledBusinessRules', 'Actions', 'ActionRules', 'ActionCategories',
]

SERVICES = {
    'BusinessProcessSpecs': 'BusinessProcessSpecMaint',
    'BusinessProcessWorkflows': 'BusinessProcessWorkflowMaint',
    'ActivitySpecs': 'ActivitySpecMaint',
    'ActivityWorkflows': 'ActivityWorkflowMaint',
    'BusinessRules': 'BusinessRuleMaint',
    'BusinessRuleHandlers': 'BusinessRuleHandlerMaint',
    'ScheduledBusinessRules': 'ScheduledBusinessRuleMaint',
    'Actions': 'ActionMaint',
    'ActionRules': 'ActionRuleMaint',
    'ActionCategories': 'ActionCategoryMaint',
    'SwitchingRules': 'SwitchingRuleMaint',
}
# These keyed GETs invoke the native maintenance service. The collection
# exposes the read-only Modeling view, including its navigation properties.
PROCESS_COLLECTION_READS = frozenset({'BusinessProcessSpecs', 'BusinessProcessWorkflows'})
ACTIVITY_MAPS = {
    'associateActionTxnMap': 'AssociateActionTxnMap',
    'containerAutoHoldReqTxnMap': 'ContainerAutoHoldReqTxnMap',
    'endTimerTxnMap': 'EndTimerTxnMap',
    'eSigTxnMap': 'ESigTxnMap',
    'labelTxnMap': 'LabelTxnMap',
    'startTimerTxnMap': 'StartTimerTxnMap',
    'txnMap': 'TxnMap',
}
COLLECTIONS = {
    'BusinessProcessSpecs': {'bpSpecBizRuleTxnMap': 'BPSpecBizRuleTxnMap'},
    'ActivitySpecs': {'bpSpecBizRuleTxnMap': 'BPSpecBizRuleTxnMap', **ACTIVITY_MAPS,
                      'billOfProcessAssignments': 'BillOfProcessAssignments'},
    'BusinessProcessWorkflows': {'steps': 'Steps'},
    'ActivityWorkflows': {'steps': 'Steps', 'gates': 'Gates'},
    'Actions': {'actionRules': 'ActionRules', 'sourcePages': 'SourcePages'},
    'SwitchingRules': {'switchingRuleDetails': 'SwitchingRuleDetails'},
}
SINGLETONS = {
    'BusinessRules': {'data': 'Data'},
    'BusinessRuleHandlers': {'handlerData': 'HandlerData'},
    'Actions': {'uiAction': 'UIAction'},
    'ActivitySpecs': {'schedulingDetail': 'SchedulingDetail'},
}
STRUCTURAL = {'Actions': ('ActionRules',), 'ActivitySpecs': ('BillOfProcessAssignments',)}
EXPAND_CHILDREN = {
    'Steps': 'Paths,PathSelectors,ReworkPaths,ReworkPathSelectors,SchedulingDetail',
    'Data': 'Parameters', 'HandlerData': 'Parameters',
    'UIAction': 'HorizontalShift,Permissions', 'SourcePages': 'Conditions,Links',
}

OBJECT_REFERENCES = {
    'businessRule': 'BusinessRules', 'businessRuleToLoad': 'BusinessRules', 'onExecute': 'BusinessRules',
    'actionCategory': 'ActionCategories', 'uiVirtualPage': 'UIVirtualPages',
    'fromInspectionLevel': 'InspectionLevels', 'toInspectionLevel': 'InspectionLevels',
    'eMailDistribution': 'EMailDistributions', 'eMailMessage': 'EMailMessages',
    'operation': 'Operations', 'documentSet': 'DocumentSets', 'electronicProcedure': 'ElectronicProcedures',
    'recipeFile': 'Documents', 'resourceGroup': 'ResourceGroups', 'setup': 'Setups',
    'trainingReqGroup': 'TrainingReqGroups', 'schedulingRoute': 'SchedulingRoutes', 'erpRoute': 'ERPRoutes',
}
COLLECTION_REFERENCES = {
    'handlers': 'BusinessRuleHandlers', 'actionRules': 'ActionRules', 'billOfProcessAssignments': 'BillOfProcesses',
}
STEP_REFERENCES = {
    '#modeling.BusinessProcessSpecStepChanges': ('spec', 'BusinessProcessSpecs'),
    '#modeling.BPSubWorkflowStepChanges': ('subWorkflow', 'BusinessProcessWorkflows'),
    '#modeling.SpecStepChanges': ('spec', 'ActivitySpecs'),
    '#modeling.SubWorkflowStepChanges': ('subWorkflow', 'ActivityWorkflows'),
}
NESTED_COLLECTIONS = (
    'paths', 'pathSelectors', 'reworkPaths', 'reworkPathSelectors', 'activityPaths', 'activityPathSelectors',
    'handlers', 'parameters', 'conditions', 'links',
)


def write_schemas(schemas, entity, step_references=None):
    """Add the deployed EDM's Step subtypes to Swagger's base StepChanges."""
    if step_references is None and entity not in ('BusinessProcessWorkflows', 'ActivityWorkflows'):
        return schemas
    if 'StepChanges' not in schemas:
        return schemas
    prefix = '#/components/schemas/'
    revision = {'$ref': prefix + 'RevisionedObjectRef'}
    variants = {name: {field: revision} for name, (field, _) in (step_references or STEP_REFERENCES).items()}
    if '#modeling.SpecStepChanges' in variants:
        variants['#modeling.SpecStepChanges']['operation'] = {'$ref': prefix + 'NamedObjectRef'}
    path_types = ('MovePathChanges', 'MovePathSelectorChanges', 'ReworkPathChanges', 'ReworkPathSelectorChanges',
                  'GateChanges', 'StepSchedulingDetailChanges')
    return {**schemas, **{
                name: {**schemas[name], 'x-odata-types': {f'#modeling.{name}': {}}}
                for name in path_types if name in schemas
            }, 'StepChanges': {**schemas['StepChanges'], 'x-odata-types': variants},
            'BaseObjectRef': {**schemas['BaseObjectRef'], 'properties': {
                **schemas['BaseObjectRef']['properties'], **schemas['RevisionedObjectRef']['properties'],
            }}}
