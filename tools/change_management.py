"""Modeling entities for change workflows and package configuration."""
from typing import Literal


Revisioned = Literal['ChangeMgtSpecs', 'ChangeMgtWorkflows']
Configuration = Revisioned | Literal[
    'ChangeMgtApplications', 'CollaboratorTemplates', 'PackageCreationTemplates', 'PackageTypes',
    'ChangePackagePriorities', 'ChangePackageReasons', 'ChangeStatusReasons',
]

SERVICES = {
    'ChangeMgtApplications': 'ChangeMgtApplicationMaint',
    'ChangeMgtSpecs': 'ChangeMgtSpecMaint',
    'ChangeMgtWorkflows': 'ChangeMgtWorkflowMaint',
    'CollaboratorTemplates': 'CollaboratorTemplateMaint',
    'PackageCreationTemplates': 'PackageCreationTemplateMaint',
    'PackageTypes': 'PackageTypeMaint',
    'ChangePackagePriorities': 'ChangePackagePriorityMaint',
    'ChangePackageReasons': 'ChangePackageReasonMaint',
    'ChangeStatusReasons': 'ChangeStatusReasonMaint',
}
COLLECTIONS = {
    'ChangeMgtApplications': {
        'contentCollaborationReminders': 'ContentCollaborationReminders',
        'notificationEvents': 'NotificationEvents',
        'packageApprovalReminders': 'PackageApprovalReminders',
    },
    'ChangeMgtSpecs': {'bpSpecBizRuleTxnMap': 'BPSpecBizRuleTxnMap', 'allowableRoles': 'AllowableRoles'},
    'ChangeMgtWorkflows': {'steps': 'Steps'},
    'CollaboratorTemplates': {'collaboratorEntries': 'CollaboratorEntries'},
    'PackageCreationTemplates': {'targetSystems': 'TargetSystems'},
}
STRUCTURAL = {'ChangeMgtSpecs': ('AllowableRoles',), 'PackageCreationTemplates': ('TargetSystems',)}

OBJECT_REFERENCES = {
    'ChangeMgtApplications': {'eMailMessage': 'EMailMessages', 'eMailDistribution': 'EMailDistributions'},
    'ChangeMgtSpecs': {'businessRule': 'BusinessRules', 'moveStdValidation': 'BusinessRules'},
    'CollaboratorTemplates': {'collaborator': 'Employees', 'role': 'Roles'},
    'PackageCreationTemplates': {
        'approvalTemplate': 'ApprovalSheetTemplates', 'collaboratorTemplate': 'CollaboratorTemplates',
        'ownerRole': 'Roles', 'packageOwner': 'Employees', 'packageCreationReason': 'ChangePackageReasons',
        'packagePriorityCode': 'ChangePackagePriorities', 'packageType': 'PackageTypes',
        'sourceSystem': 'TargetSystems', 'workflow': 'ChangeMgtWorkflows',
    },
}
COLLECTION_REFERENCES = {'allowableRoles': 'Roles', 'targetSystems': 'TargetSystems'}
STEP_REFERENCES = {
    '#modeling.ChangeMgtSpecStepChanges': ('spec', 'ChangeMgtSpecs'),
    '#modeling.BPSubWorkflowStepChanges': ('subWorkflow', 'ChangeMgtWorkflows'),
}
