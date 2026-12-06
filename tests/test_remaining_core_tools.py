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
    service = AsyncMock(side_effect=[json.dumps(original), json.dumps(original), json.dumps(original),
                                    '✅ DELETE succeeded (HTTP 204, empty body).',
                                    '❌ HTTP 404 Error\n'])
    monkeypatch.setattr(uoms, 'request', service)
    usage = AsyncMock(return_value={'counts': {}, 'errors': {}, 'complete_for_checked_sources': True})
    monkeypatch.setattr(uoms, '_uom_usage', usage)
    assert run(uoms.delete_uom(ID, 'BOX'))['submission_state'] == 'not_submitted'
    assert run(uoms.delete_uom(ID, 'EACH'))['verified']
    assert [call.args[0] for call in service.call_args_list] == ['GET', 'GET', 'GET', 'DELETE', 'GET']
    usage.assert_awaited_once_with(ID, scope='extended')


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


def test_timer_history_can_include_only_the_current_container_status_timers(monkeypatch):
    monkeypatch.setattr(production, 'container_state', AsyncMock(return_value=({}, ID)))
    query = AsyncMock(side_effect=[[], [{'TimerId': OTHER}, {'TimerId': '3'*16}]])
    monkeypatch.setattr(production, 'query_rows', query)
    timeline = run(auxiliary.get_container_auxiliary_history('C', 'timers', limit=1, include_active_timers=True))
    assert timeline['rows'] == [] and timeline['active_timers'] == [{'TimerId': OTHER}]
    assert timeline['active_timers_truncated']
    sql = query.await_args_list[1].args[0]
    assert 't.ParentId=c.CurrentStatusId' in sql and f"c.ContainerId='{ID}' AND t.IsStoped=0" in sql


def test_timer_readiness_exposes_task_requirements_and_parallel_limit(monkeypatch):
    task = {'TimerId': OTHER, 'TaskStartTimerID': '3'*16, 'TaskItemId': '4'*16, 'ProcessTimerId': '5'*16,
            'TaskProcessTimerId': '5'*16, 'TaskIsFrozen': False, 'ESigRequirementId': '', 'TrainingReqGroupId': '6'*16}
    spec = {'TimerId': '7'*16, 'SpecStartTimerID': '8'*16}
    monkeypatch.setattr(production, 'container_state', AsyncMock(return_value=({}, ID)))
    query = AsyncMock(side_effect=[[], [task, spec]])
    monkeypatch.setattr(production, 'query_rows', query)
    timeline = run(auxiliary.get_container_auxiliary_history(
        'C', 'timers', limit=1, include_active_timers=True, include_timer_readiness=True))
    row = timeline['timer_readiness'][0]
    assert timeline['active_timers_truncated'] and row['origin'] == 'task'
    assert row['stop_blockers'] == ['任务配置了培训要求']
    assert '存在并行计时器，暂停目标尚未核实' in row['pause_blockers']
    assert 'task_timer.StartTimerId AS TaskProcessTimerId' in query.await_args.args[0]


def test_attachment_history_returns_only_the_resolved_container(monkeypatch):
    monkeypatch.setattr(production, 'container_state', AsyncMock(return_value=({}, ID)))
    query = AsyncMock(side_effect=[[{'ObjectInstanceId': ID, 'IsDetached': 'true'}], [{'ObjectInstanceId': OTHER}]])
    monkeypatch.setattr(production, 'query_rows', query)
    result = run(auxiliary.get_container_auxiliary_history('C', 'attachments'))
    assert result['rows'] == [{'ObjectInstanceId': ID, 'IsDetached': 'true'}]
    assert 'FilePath' not in query.await_args.args[0] and f"a.ObjectInstanceId='{ID}'" in query.await_args.args[0]
    assert 'error' in run(auxiliary.get_container_auxiliary_history('C', 'attachments'))


def test_current_attachment_requires_native_identity_and_excludes_file_locator(monkeypatch):
    reply = {'ContainerInstance': {'Name': 'C', 'InstanceId': ID}, 'ObjectInstance': {'InstanceId': ID},
             'AttachedDocuments': [{'ObjectInstanceID': ID, 'IsDetached': False, 'UseROR': False,
                                     'Document': {'Name': 'Guide', 'Revision': 'A', 'InstanceId': OTHER},
                                     'FilePath': 'nonpublic locator'}]}
    http = AsyncMock(return_value=json.dumps(reply))
    monkeypatch.setattr(auxiliary, 'request', http)
    container = {'name': 'C', 'instanceId': ID}
    expected = {'document_id': OTHER, 'name': 'Guide', 'revision': 'A', 'use_ror': False}
    assert asyncio.run(auxiliary.current_attachments(container, 2140)) == [expected]
    method, path = http.await_args.args
    assert (method, path) == ('POST', '/api/GetAttachedDocuments')
    assert http.await_args.kwargs['retry_read_only'] is True
    assert http.await_args.kwargs['body']['objectInstance']['instanceId'] == ID


def test_uom_conversion_exposes_only_explicit_mapped_direction(monkeypatch):
    lookup = AsyncMock(side_effect=[[{'InstanceID': ID}], [{'InstanceID': OTHER}]])
    monkeypatch.setattr(uoms, '_lookup', lookup)
    query = AsyncMock(return_value=[{'FromUOMId': ID, 'ToUOMId': OTHER, 'ConversionFactor': '1000'}])
    monkeypatch.setattr(production, 'query_rows', query)
    mapping = run(uoms.get_uom_conversion('KG', 'G'))
    assert mapping['rows'][0]['ConversionFactor'] == '1000' and not mapping['calculation_performed']
    assert f"FromUOMId='{ID}' AND ToUOMId='{OTHER}'" in query.await_args.args[0]


def test_attach_requires_absence_and_verifies_native_current_list(monkeypatch, tmp_path):
    import pytest

    monkeypatch.setattr(production, 'PLAN_DB', tmp_path / 'attachment.sqlite')
    monkeypatch.setattr(production, 'container_state', AsyncMock(return_value=({'Status': 1}, ID)))
    monkeypatch.setattr(auxiliary, 'persistent_state', AsyncMock(return_value={'Status': 1, 'CurrentHoldCount': 0, 'CDOTypeId': 2140}))
    monkeypatch.setattr(auxiliary, 'named_reference', AsyncMock(return_value=(
        {'name': 'Guide', 'revision': 'A', 'instanceId': OTHER, 'useROR': False}, {'Status': 1, 'IsFrozen': False},
    )))
    expected = {'name': 'Guide', 'revision': 'A', 'document_id': OTHER, 'use_ror': False}
    current = AsyncMock(side_effect=[[], [expected], [], [expected]])
    monkeypatch.setattr(auxiliary, 'current_attachments', current)
    monkeypatch.setattr(auxiliary, 'native_contract', AsyncMock(return_value=({}, {})))
    monkeypatch.setattr(auxiliary, 'normalize_modeling_payload', lambda _service, body, *_args, **_kwargs: body)
    prepared = run(auxiliary.prepare_container_auxiliary_action('attach_document', 'C', document_name='Guide', document_revision='A'))
    assert prepared['state'] == 'ready' and prepared['request']['attachedDocument']['useROR'] is False
    blocked = run(auxiliary.prepare_container_auxiliary_action('attach_document', 'C', document_name='Guide', document_revision='A'))
    assert blocked['executable'] is False
    header = {'HistoryMainlineId': '3'*16, 'TxnId': '4'*16}
    detail = {**header, 'ObjectInstanceId': ID, 'AttachedDocumentId': OTHER, 'DocumentName': 'Guide',
              'DocumentRevision': 'A', 'Comments': prepared['request']['comments'], 'AttachDocumentHistoryId': '5'*16,
              'AttachmentType': 3, 'IsDetached': False, 'UseROR': False}
    monkeypatch.setattr(production, 'query_rows', AsyncMock(return_value=[detail]))
    snap = {'service': 'AttachDocument', 'body': prepared['request'], 'container_id': ID,
            'dependencies': {'target_document': expected, 'attachments': []}}
    with pytest.raises(ValueError, match='当前有效附件'):
        asyncio.run(auxiliary.receipt(snap, header))
    assert asyncio.run(auxiliary.receipt(snap, header))['effect'] == 'mes_document_attached'


def test_attachment_round_trip_preserves_unrelated_document(monkeypatch, tmp_path):
    from tools.production_verification import verify_production_transaction

    monkeypatch.setattr(production, 'PLAN_DB', tmp_path / 'production.sqlite')
    monkeypatch.setattr(production, 'container_state', AsyncMock(return_value=({'Status': 1}, ID)))
    monkeypatch.setattr(auxiliary, 'persistent_state', AsyncMock(return_value={'Status': 1, 'CurrentHoldCount': 0, 'CDOTypeId': 2140}))
    monkeypatch.setattr(auxiliary, 'native_contract', AsyncMock(return_value=({}, {})))
    monkeypatch.setattr(auxiliary, 'normalize_modeling_payload', lambda _service, body, *_args, **_kwargs: body)
    monkeypatch.setattr(auxiliary, 'named_reference', AsyncMock(return_value=(
        {'name': 'Guide', 'revision': 'A', 'instanceId': OTHER, 'useROR': False}, {'Status': 1, 'IsFrozen': False},
    )))
    original = {'document_id': '3' * 16, 'name': 'Existing guide', 'revision': '1', 'use_ror': False}
    target = {'document_id': OTHER, 'name': 'Guide', 'revision': 'A', 'use_ror': False}
    active, headers, details = [original], [], []
    monkeypatch.setattr(auxiliary, 'current_attachments', AsyncMock(side_effect=lambda *_: list(active)))

    async def submit(method, path, **options):
        assert method == 'POST'
        service = path.rsplit('/', 1)[-1]
        detached = service == 'DetachDocument'
        if detached:
            active.remove(target)
        else:
            active.insert(0, target)
        comments = options['body']['comments']
        index = len(headers) + 4
        header = {'HistoryMainlineId': str(index) * 16, 'TxnId': str(index + 2) * 16, 'HistoryId': ID,
                  'ContainerId': ID, 'ContainerName': 'C', 'TxnTypeName': service, 'TxnServiceName': service,
                  'TxnParentTypeName': None, 'WorkflowStepId': None, 'StepPass': None, 'ReversalStatus': 1,
                  'Comments': comments}
        headers.append(header)
        details.append({**header, 'AttachDocumentHistoryId': str(index + 4) * 16, 'ObjectInstanceId': ID,
                        'AttachedDocumentId': OTHER, 'DocumentName': 'Guide', 'DocumentRevision': 'A',
                        'AttachmentType': 3, 'IsDetached': detached, 'UseROR': False})
        return '{"CompletionMsg":"ack"}'

    async def query(sql):
        if 'FROM HistoryMainline' in sql:
            return [row for row in headers if row['Comments'] in sql]
        if 'FROM AttachDocumentHistory' in sql:
            return [row for row in details if row['HistoryMainlineId'] in sql]
        return []

    http = AsyncMock(side_effect=submit)
    monkeypatch.setattr(production, 'request', http)
    monkeypatch.setattr(production, 'query_rows', query)
    for action, effect in (('attach_document', 'mes_document_attached'), ('detach_document', 'mes_document_detached')):
        plan = run(auxiliary.prepare_container_auxiliary_action(action, 'C', document_name='Guide', document_revision='A'))
        keys = {key: plan[key] for key in ('plan_id', 'plan_digest')}
        assert run(production_station.execute_production_station_transition(**keys))['state'] == 'unknown'
        verified = run(verify_production_transaction(**keys))
        assert verified['state'] == 'history_committed', verified
        assert verified['receipt']['details']['effect'] == effect
    assert active == [original] and http.await_count == 2


def test_pause_receipt_requires_original_task_reason_and_timer_stopped(monkeypatch):
    import pytest

    header = {'HistoryMainlineId': '3'*16, 'TxnId': '4'*16}
    task_id, reason_id, step_id = '5'*16, '6'*16, '7'*16
    detail = {**header, 'PauseTaskHistoryId': '8'*16, 'ContainerId': ID, 'TaskId': task_id,
              'PauseReasonId': reason_id, 'StepId': step_id, 'ElapsedTaskTime': '0.5'}
    query = AsyncMock(side_effect=[[detail], [{'TimerId': OTHER}], [detail], []])
    monkeypatch.setattr(production, 'query_rows', query)
    snap = {'service': 'PauseTaskTimer', 'container_id': ID,
            'body': {'task': {'instanceId': task_id}, 'pauseReason': {'instanceId': reason_id}},
            'counters': {'WorkflowStepId': step_id}, 'dependencies': {'timer': {'TimerId': OTHER}}}
    with pytest.raises(ValueError, match='当前计时状态'):
        asyncio.run(auxiliary.receipt(snap, header))
    assert asyncio.run(auxiliary.receipt(snap, header))['effect'] == 'mes_task_timer_paused'


def test_dated_delegation_lookup_binds_assigned_and_current_approver(monkeypatch):
    import pytest
    from tools import quality_approval_delegation as delegation

    entry = {'DelegationTaskId': ID, 'AssignedApproverId': OTHER, 'ApproverId': '3'*16}
    row = dict.fromkeys(delegation.DATED_COLUMNS.split(','))
    row.update(DelegationTaskId=ID, AssignedEmployeeId=OTHER, TargetEmployeeId='3'*16,
               StartDateGMT='2026-12-01T10:00:00Z', EndDateGMT='2026-12-07T10:00:00Z')
    monkeypatch.setattr(delegation, 'schema_check', AsyncMock())
    query = AsyncMock(return_value=[row])
    monkeypatch.setattr(delegation.q, 'sql_rows', query)
    assert asyncio.run(delegation.dated_assignment(entry))['StartDateGMT'].startswith('2026-12-01T10:00:00')
    assert f"DelegationTaskId='{ID}'" in query.await_args.args[0]
    with pytest.raises(ValueError, match='未与指定条目匹配'):
        asyncio.run(delegation.dated_assignment({**entry, 'ApproverId': '4'*16}))


def test_stop_timer_binds_the_original_timer_and_rejects_running_state(monkeypatch, tmp_path):
    import pytest

    status_id, process_id, start_id = '3'*16, '4'*16, '5'*16
    monkeypatch.setattr(production, 'PLAN_DB', tmp_path / 'production.sqlite')
    monkeypatch.setattr(production, 'container_state', AsyncMock(return_value=({'Status': 1}, ID)))
    monkeypatch.setattr(auxiliary, 'persistent_state', AsyncMock(return_value={
        'Status': 1, 'CurrentStatusId': status_id, 'CurrentHoldCount': 0, 'InRework': False,
    }))
    timer = {'TimerId': OTHER, 'CurrentStatusId': status_id, 'ProcessTimerId': process_id,
             'ProcessTimerName': 'Wait', 'ProcessTimerRevision': 'A', 'SpecStartTimerID': start_id,
             'TaskStartTimerID': '', 'StartTimeGMT': '2026-12-01T10:00:00', 'EndTimeGMT': ''}
    monkeypatch.setattr(auxiliary, 'active_timers', AsyncMock(return_value=[timer]))
    monkeypatch.setattr(auxiliary, 'native_contract', AsyncMock(return_value=(
        {'type': 'object', 'required': ['container'], 'properties': {'container': {'type': 'object', 'properties': {
            'name': {'type': 'string'}, 'instanceId': {'type': 'string'},
        }}, 'timerId': {'type': 'string'}, 'comments': {'type': 'string'}}}, {},
    )))
    sql = AsyncMock(return_value=[{'TimerId': OTHER}])
    monkeypatch.setattr(production, 'query_rows', sql)
    prepared = run(auxiliary.prepare_container_auxiliary_action('stop_timer', 'C', timer_instance_id=OTHER))
    assert prepared.get('state') == 'ready', prepared
    assert prepared['service'] == 'StopTimer' and prepared['request']['timerId'] == OTHER
    assert "peer.IsStoped=0" in sql.call_args.args[0]

    header = {'HistoryMainlineId': '6'*16, 'HistoryId': ID, 'TxnId': '7'*16}
    detail = {'ProcessTimerHistoryDetailId': '8'*16, 'HistoryId': ID, 'TxnId': '7'*16,
              'ProcessTimerName': 'Wait', 'StartTimeGMT': '2026-12-01T10:00:00+00:00',
              'EndTimeGMT': '2026-12-01T10:01:00', 'TimerCompletionStatusName': 'OnTime'}
    snap = {'service': 'StopTimer', 'body': prepared['request'], 'dependencies': {'timer': timer}}
    sql.side_effect = [[detail], [{'TimerId': OTHER, 'ParentId': status_id, 'IsStoped': False}], [detail], []]
    with pytest.raises(ValueError, match='仍在运行'):
        asyncio.run(auxiliary.receipt(snap, header))
    assert asyncio.run(auxiliary.receipt(snap, header))['effect'] == 'mes_process_timer_stopped'


def test_stop_task_origin_requires_explicit_task_and_does_not_send_pause(monkeypatch, tmp_path):
    status_id, process_id, start_id, task_id = '3'*16, '4'*16, '5'*16, '6'*16
    monkeypatch.setattr(production, 'PLAN_DB', tmp_path / 'production.sqlite')
    monkeypatch.setattr(production, 'container_state', AsyncMock(return_value=({'Status': 1}, ID)))
    monkeypatch.setattr(auxiliary, 'persistent_state', AsyncMock(return_value={
        'Status': 1, 'CurrentStatusId': status_id, 'CurrentHoldCount': 0, 'InRework': False, 'InProcess': True,
    }))
    timer = {'TimerId': OTHER, 'CurrentStatusId': status_id, 'ProcessTimerId': process_id,
             'ProcessTimerName': 'Wait', 'ProcessTimerRevision': 'A', 'SpecStartTimerID': None,
             'TaskStartTimerID': start_id, 'StartTimeGMT': '2026-12-01 10:00:00.0000001', 'EndTimeGMT': None}
    active = AsyncMock(return_value=[timer])
    monkeypatch.setattr(auxiliary, 'active_timers', active)
    monkeypatch.setattr(auxiliary, 'native_contract', AsyncMock(return_value=(
        {'type': 'object', 'properties': {'container': {'type': 'object', 'properties': {
            'name': {'type': 'string'}, 'instanceId': {'type': 'string'},
        }}, 'timerId': {'type': 'string'}, 'comments': {'type': 'string'}}}, {},
    )))
    task = {'StartTimerTaskDtlId': start_id, 'StartTimerId': process_id, 'TaskItemId': task_id,
            'TaskItemName': 'Inspect', 'TaskListId': '7'*16, 'IsFrozen': False,
            'ESigRequirementId': None, 'TrainingReqGroupId': None}
    definition = {'ProcessTimerId': process_id, 'TimerType': 1, 'ChangeCount': 2,
                  'MinId': '8'*16, 'MinAction': 2, 'MinSignature': None}

    async def sql(query):
        if 'FROM StartTimerTaskDtl' in query:
            return [dict(task)]
        if 'FROM ProcessTimer t ' in query:
            return [dict(definition)]
        return [{'TimerId': OTHER}]

    monkeypatch.setattr(production, 'query_rows', sql)
    prepare = lambda **args: run(auxiliary.prepare_container_auxiliary_action('stop_timer', 'C', timer_instance_id=OTHER, **args))
    assert prepare()['executable'] is False
    assert prepare(task_instance_id=ID)['executable'] is False
    plan = prepare(task_instance_id=task_id)
    assert plan.get('state') == 'ready', plan
    assert plan['service'] == 'StopTimer' and plan['request']['timerId'] == OTHER
    assert 'task' not in plan['request']
    assert plan['timer_context']['origin'] == 'task' and plan['timer_context']['task_id'] == task_id
    active.assert_awaited_with(ID, 2, OTHER)
    task['ESigRequirementId'] = ID
    assert '电子签名' in prepare(task_instance_id=task_id)['error']
    task['ESigRequirementId'] = None
    definition['MinSignature'] = ID
    assert '计时阈值的签名' in prepare(task_instance_id=task_id)['error']
    active.return_value = [timer, {**timer, 'TimerId': '9'*16}]
    pause = run(auxiliary.prepare_container_auxiliary_action(
        'pause_task_timer', 'C', timer_instance_id=OTHER, task_instance_id=task_id, pause_reason='Break'))
    assert pause['executable'] is False and '多个运行计时器' in pause['error']


def test_timer_history_keeps_native_100_nanosecond_resolution():
    from tools.container_auxiliary import gmt_timestamp

    assert gmt_timestamp('2026-12-01 10:00:00.0000001') == gmt_timestamp('2026-12-01T18:00:00.0000001+08:00')
    assert gmt_timestamp('2026-12-01 10:00:00.0000002') - gmt_timestamp('2026-12-01T10:00:00.0000001Z') == 1
