import asyncio
import json
from unittest.mock import AsyncMock

from agent.llm_client import register_tools
from tools import catalog_modeling as catalog, container_auxiliary as auxiliary
from tools import production_reporting as production, production_station, uoms


ID = '1' * 16
OTHER = '2' * 16


def run(call):
    return json.loads(asyncio.run(call))


def test_new_tools_and_catalog_entities_register():
    entries = {tool['function']['name']: tool['function'] for tool in asyncio.run(register_tools())}
    assert {'delete_uom', 'prepare_container_auxiliary_action', 'get_container_auxiliary_history',
            'prepare_resource_maintenance_completion'} <= entries.keys()
    assert catalog._native_service('Documents').revisioned
    assert not catalog._native_service('DocumentSets').revisioned


def test_uom_requires_matched_identity_and_readback(monkeypatch):
    original = {'InstanceID': ID, 'Name': 'EACH', 'IsFrozen': False, 'InstanceLocked': False}
    service = AsyncMock(side_effect=[json.dumps(original), json.dumps(original),
                                    '✅ DELETE succeeded (HTTP 204, empty body).',
                                    '❌ HTTP 404 Error\n'])
    monkeypatch.setattr(uoms, 'request', service)
    assert run(uoms.delete_uom(ID, 'BOX'))['submission_state'] == 'not_submitted'
    assert run(uoms.delete_uom(ID, 'EACH'))['verified']
    assert [call.args[0] for call in service.call_args_list] == ['GET', 'GET', 'DELETE', 'GET']


def test_auxiliary_plan_is_single_use_and_uses_fixed_service(monkeypatch, tmp_path):
    monkeypatch.setattr(production, 'PLAN_DB', tmp_path / 'production.sqlite')

    async def snapshot(args):
        return {'service': args['service'], 'action': args['action'], 'container_id': ID,
                'body': {'container': {'instanceId': ID, 'name': 'C'}, 'comments': production.receipt_comments(args)},
                'environment': production.CAMSTAR_SHOPFLOOR_BASE_URL.rstrip('/'),
                'query_environment': production.CAMSTAR_QUERY_BASE_URL.rstrip('/')}

    monkeypatch.setattr(auxiliary, 'snapshot', snapshot)
    http = AsyncMock(return_value='{"CompletionMsg":"ack"}')
    monkeypatch.setattr(production, 'request', http)
    monkeypatch.setattr(production, 'query_rows', AsyncMock(return_value=[]))
    output = run(auxiliary.prepare_container_auxiliary_action('ship', 'C', shipment_destination='D'))
    ids = {key: output[key] for key in ('plan_id', 'plan_digest')}
    assert 'Ship' in production.confirmation_summary(**ids)
    assert run(production_station.execute_production_station_transition(**ids))['state'] == 'unknown'
    assert run(production_station.execute_production_station_transition(**ids))['submitted'] is False
    assert http.call_args.args == ('POST', '/api/Ship')
    http.assert_awaited_once()


def test_label_receipt_does_not_claim_physical_print(monkeypatch):
    head = {'TxnId': '3'*16, 'HistoryId': ID, 'HistoryMainlineId': '4'*16}
    snap = {'service': 'PrintContainerLabel', 'dependencies': {}, 'body': {
        'printerLabelDefinition': {'instanceId': ID}, 'printQueue': {'instanceId': OTHER}, 'labelCount': 3,
    }}
    row = {**head, 'LabelHistorySummaryId': '5'*16, 'PrinterLabelDefinitionId': ID, 'PrintQueueId': OTHER,
           'LabelCount': '3'}
    monkeypatch.setattr(production, 'query_rows', AsyncMock(return_value=[row]))
    found = asyncio.run(auxiliary.receipt(snap, head))
    assert found['effect'] == 'mes_label_request_recorded'
    assert not found['physical_print_verified']


def test_label_count_schema_override_requires_exact_required_native_field():
    for service, (cdo, field) in auxiliary.LABEL_COUNT_FIELD.items():
        count = {'type': 'integer', 'readOnly': True,
                 'description': f'CdoId: {cdo}; FieldId: {field}; Workspace: csi; Flags: Required;'}
        schema = {'required': ['labelCount'], 'properties': {'labelCount': count}}
        assert auxiliary.label_request_schema(service, schema)['properties']['labelCount']['readOnly'] is False
        assert count['readOnly'] is True
        assert auxiliary.label_request_schema('OtherService', schema) is schema
        count['description'] = count['description'].replace('Flags: Required', 'Flags: ReadOnly')
        assert auxiliary.label_request_schema(service, schema) is schema
