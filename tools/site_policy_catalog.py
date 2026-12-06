"""Modeling catalogs for container policies and production reason definitions."""
from typing import Literal


Policies = Literal['ContainerGroups', 'DynamicNumberingRules', 'SmartScanRules']
ExistingPolicies = Literal['ContainerAutoHoldReqs', 'NumberingRules']
Reasons = Literal[
    'IssueConditions', 'IssueReasons', 'IssueDifferenceReasons', 'RemovalReasons', 'ReplaceReasons',
    'ScrapReasons', 'QtyAdjustReasons', 'PauseReasons', 'ReprintReasons', 'ShippingReasons',
]
ExistingQualityReasons = Literal['HoldReasons', 'LossReasons', 'LossReasonGroups']
ReasonGroups = Literal['QtyAdjustReasonGroups', 'PauseReasonGroups', 'ShippingReasonGroups']

SERVICES = {
    'ContainerGroups': 'ContainerGroupMaint',
    'ContainerAutoHoldReqs': 'ContainerAutoHoldReqMaint',
    'NumberingRules': 'NumberingRuleMaint',
    'DynamicNumberingRules': 'DynamicNumberingRuleMaint',
    'SmartScanRules': 'SmartScanRuleMaint',
    'IssueConditions': 'IssueConditionMaint',
    'IssueReasons': 'IssueReasonMaint',
    'IssueDifferenceReasons': 'IssueDifferenceReasonMaint',
    'RemovalReasons': 'RemovalReasonMaint',
    'ReplaceReasons': 'ReplaceReasonMaint',
    'HoldReasons': 'HoldReasonMaint',
    'ScrapReasons': 'ScrapReasonMaint',
    'LossReasons': 'LossReasonMaint',
    'QtyAdjustReasons': 'QtyAdjustReasonMaint',
    'PauseReasons': 'PauseReasonMaint',
    'ReprintReasons': 'ReprintReasonMaint',
    'ShippingReasons': 'ShippingReasonMaint',
    'LossReasonGroups': 'LossReasonGroupMaint',
    'QtyAdjustReasonGroups': 'QtyAdjustReasonGroupMaint',
    'PauseReasonGroups': 'PauseReasonGroupMaint',
    'ShippingReasonGroups': 'ShippingReasonGroupMaint',
}

GROUP_MEMBERS = {
    'ContainerGroups': 'Containers',
    'LossReasonGroups': 'LossReasons',
    'QtyAdjustReasonGroups': 'QtyAdjustReasons',
    'PauseReasonGroups': 'PauseReasons',
    'ShippingReasonGroups': 'ShippingReasons',
}
GROUP_COLLECTIONS = {'entries': 'Entries', 'groups': 'Groups', 'defaultForObjectTypes': 'DefaultForObjectTypes'}
GROUP_DETAILS = {**GROUP_COLLECTIONS, 'resolvedEntries': 'ResolvedEntries'}
NUMBERING = frozenset({'NumberingRules', 'DynamicNumberingRules'})
NUMBERING_COUNTERS = {'lastAssignedSequence', 'lastAssignedSequenceHex', 'lastAssignedSequenceAlphaNumeric'}
NUMBERING_RUNTIME = {'lastSequenceValue', 'newDynamicNumberingRule', 'resolvedNumberingRule'}
AUTO_HOLD_LISTS = {'containerList': 'ContainerList', 'lotList': 'LotList'}
COLLECTIONS = {
    **dict.fromkeys(GROUP_MEMBERS, GROUP_COLLECTIONS),
    **dict.fromkeys(NUMBERING, {'excludeLettersMap': 'ExcludeLettersMap'}),
    'SmartScanRules': {'smartScanPattern': 'SmartScanPattern'},
    'ContainerAutoHoldReqs': AUTO_HOLD_LISTS,
}
