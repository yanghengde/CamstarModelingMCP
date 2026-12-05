"""Native Shopfloor jobs for one resource and one technician."""
import re
from datetime import datetime

from core.modeling_payload import normalize_modeling_payload
from tools import resource_operations as resource
from tools.component_corrections import native_contract
from tools.process_context import ReadContext


SERVICES = {'create': 'JobCreate', 'assign': 'JobAssign', 'acknowledge': 'JobAcknowledge',
            'clock_on': 'JobClockOn', 'clock_off': 'JobClockOff', 'complete': 'JobComplete'}
CODE_ENTITIES = {'symptom_code': ('JobSymptomCodes', 'symptomCode'),
                 'cause_code': ('JobCauseCodes', 'causeCode'),
                 'repair_code': ('JobRepairCodes', 'repairCode')}


def count(row, field):
    return resource.sql_number(row.get(field), field, integer=True)


def active_timer(row):
    if not row.get('ClockOnDate'):
        return False
    if not row.get('LastClockOffDate'):
        return True
    return datetime.fromisoformat(row['ClockOnDate']) > datetime.fromisoformat(row['LastClockOffDate'])


async def job_rows(*, resource_id=None, order_id=None):
    if order_id:
        where = "JobOrderId='" + resource.identifier(order_id) + "'"
    else:
        where = "ResourceId='" + resource.identifier(resource_id) + "' AND CompleteDate IS NULL AND CancelDate IS NULL"
    return await resource.query_rows(
        'SELECT TOP 2 JobId,JobOrderId,JobOrderName,ResourceId,JobModelId,JobStatus,StageId,StageSequence,IsFrozen,'
        'ChangeCount,AssignCount,AcknowledgeCount,ClockOnCount,ActiveClockOnCount,CreateDate,CompleteDate,CancelDate,'
        'LastIntegrationTxnId,SymptomCodeId,CauseCodeId,RepairCodeId FROM A_Job WHERE ' + where + ' ORDER BY JobId')


async def order_job(order_id, rid):
    jobs = await job_rows(order_id=order_id)
    if (len(jobs) != 1 or jobs[0].get('JobOrderId') != order_id or jobs[0].get('ResourceId') != rid):
        raise ValueError('该维修单须唯一对应当前独立设备的一个原生任务。')
    return jobs[0]


async def technicians(job_id):
    return await resource.query_rows(
        'SELECT TOP 2 JobTechnicianId,JobId,TechnicianId,TechnicianStatus,AcknowledgeCount,ClockOnCount,'
        "ClockOnDate,LastClockOffDate,ChangeCount FROM A_JobTechnician WHERE JobId='"
        + resource.identifier(job_id) + "' ORDER BY JobTechnicianId")


async def job_model(ref, deps):
    model = await ReadContext(3).resolve('JobModels', ref, revisioned=False)
    if model.get('IsFrozen') is not False or model.get('InstanceLocked') is True or model.get('DocumentSet'):
        raise ValueError('维修模型须明确未冻结、未锁定及无文档要求。')
    model_id = resource.identifier(model['InstanceID'])
    stages = await resource.query_rows(
        'SELECT TOP 2 d.JobModelDetailId,d.StageId,d.StageSequence,d.AllowComplete,d.RequireCauseCode,'
        'd.RequireRepairCode,d.RequireSymptomCode,d.IsFrozen,d.DataCollectionDefId,d.DataCollectionDefBaseId,d.DocumentSetId,'
        '(SELECT COUNT(*) FROM A_JobModelDetailChecklist c WHERE c.JobModelDetailId=d.JobModelDetailId) AS ChecklistCount '
        f"FROM A_JobModelDetail d WHERE d.JobModelId='{model_id}' ORDER BY d.StageSequence")
    if (len(stages) != 1 or count(stages[0], 'ChecklistCount') != 0
            or resource.sql_boolean(stages[0].get('IsFrozen'), '维修阶段冻结')
            or any(stages[0].get(k) for k in ('DataCollectionDefId', 'DataCollectionDefBaseId', 'DocumentSetId'))):
        raise ValueError('当前限单阶段且无检查表、采集或文档的维修模型。')
    resource.identifier(stages[0].get('StageId'))
    deps.append({'entity': 'JobModels', 'id': model_id, 'configuration': resource.stable(model)})
    return {'name': model['Name'], 'instanceId': model_id}, stages[0]


async def native_job_preview(service, body, before, technician):
    selection = ('Resource', 'JobModel', 'JobOrder', 'Job', 'JobStatus',
                 'JobStatusExpected', 'MaintenanceStatuses', 'ChecklistSelection', 'JobModelDocumentSet',
                 'JobModelDetailDocumentSet', 'RequireCauseCode', 'RequireRepairCode', 'RequireSymptomCode',
                 'AutoClockOn', 'AutoClockOff', 'AutoCompleteMaintenance', 'SymptomCode', 'CauseCode', 'RepairCode')
    if 'jobOrderNumberingRule' in body:
        selection += ('JobOrderNumberingRule',)
    detail_key = 'Technicians' if 'technicians' in body else 'ServiceDetails' if 'serviceDetails' in body else None
    echo = await resource.guarded_preview(service, body, selection, expand=detail_key)
    for key in ('resource', 'jobModel', 'jobOrder', 'jobOrderNumberingRule', 'job', 'symptomCode', 'causeCode', 'repairCode'):
        if key in body and resource.ref_id(echo.get(key[0].upper() + key[1:])) != body[key]['instanceId']:
            raise ValueError('原生维修预检引用身份不符：' + key)
    for key in ('autoClockOn', 'autoClockOff', 'autoCompleteMaintenance'):
        if key in body and resource.sql_boolean(echo.get(key[0].upper() + key[1:]), key):
            raise ValueError('原生维修预检包含未请求的联动动作。')
    if any(echo.get(field) for field in ('MaintenanceStatuses', 'ChecklistSelection', 'JobModelDocumentSet', 'JobModelDetailDocumentSet')):
        raise ValueError('维修任务预检返回关联保养、检查表或文档，须通过对应流程处理。')
    if before:
        current = echo.get('JobStatus')
        expected = echo.get('JobStatusExpected')
        if (not isinstance(current, str) or current != before['JobStatus']
                or expected and (not isinstance(expected, str) or current not in {s.strip() for s in expected.split(',')})):
            raise ValueError('原生维修状态与持久状态不符，或该动作未允许当前状态。')
    if detail_key:
        rows = echo.get(detail_key)
        if (not isinstance(rows, list) or len(rows) != 1
                or resource.ref_id(rows[0].get('Technician')) != technician['instanceId']):
            raise ValueError('原生维修预检未完整确认唯一技术员。')
    if service == 'JobComplete':
        for key in ('symptomCode', 'causeCode', 'repairCode'):
            required = echo.get('Require' + key[0].upper() + key[1:])
            if required is not None and resource.sql_boolean(required, key) and key not in body:
                raise ValueError('MES 要求明确的维修原因引用：' + key)
    return {'resource_id': body['resource']['instanceId'], 'native_signature_checks_enabled': True,
            'job_status_before': echo.get('JobStatus'), 'job_status_expected': echo.get('JobStatusExpected'),
            'technician_id': technician['instanceId'] if technician else None}


async def snapshot(args):
    action = args['action']
    service = SERVICES[action]
    device = await resource.read_resource(args['resource_name'], args.get('resource_instance_id'))
    state = await resource.operational(device)
    resource.runtime_allowed(device, state)
    rid = resource.identifier(device['InstanceID'])
    marker = args['_marker']
    if not re.fullmatch(r'MCP-RES:[0-9a-f]{32}', marker):
        raise ValueError('维修事务标记无效。')
    comments = resource.text(args.get('comments', ''), '维修备注', 180)
    body = {'resource': {'name': device['Name'], 'instanceId': rid},
            'comments': marker + (' ' + comments if comments else '')}
    before = None
    tech_before = None
    deps = []
    model_args = args.get('job_model_name'), args.get('numbering_rule_name')
    order_args = args.get('job_order_name'), args.get('job_order_instance_id')
    if action == 'create':
        if any(order_args) or not all(model_args) or args.get('technician_name'):
            raise ValueError('开单须提供维修模型、编号规则，派工在开单后单独确认。')
        if await job_rows(resource_id=rid):
            raise ValueError('设备已有开放维修任务，请先核对现有工单。')
        model, stage = await job_model({'Name': resource.name(model_args[0])}, deps)
        rule, config = await resource.resolve_ref('NumberingRules', model_args[1], deps)
        if config.get('IsFrozen') is not False or config.get('InstanceLocked') is True:
            raise ValueError('维修单编号规则须为未冻结、未锁定。')
        body.update(jobModel=model, jobOrderNumberingRule=rule)
    else:
        if not order_args[0] or any(model_args):
            raise ValueError('指定维修单名称，沿用该工单现有的模型及编号。')
        ref = {'Name': resource.name(order_args[0])}
        if order_args[1]:
            ref['InstanceID'] = resource.identifier(order_args[1])
        order = await ReadContext(2).resolve('JobOrders', ref, revisioned=False)
        oid = resource.identifier(order['InstanceID'])
        if order.get('IsFrozen') is not False or order.get('InstanceLocked') is True:
            raise ValueError('维修工单已冻结、锁定或状态未知。')
        before = await order_job(oid, rid)
        jid = resource.identifier(before.get('JobId'))
        if (before.get('CompleteDate') or before.get('CancelDate') or not before.get('JobStatus')
                or resource.sql_boolean(before.get('IsFrozen'), '维修任务冻结')):
            raise ValueError('维修任务已完成、取消、冻结或状态未知。')
        scope = await resource.query_rows(
            f"SELECT TOP 2 ResourceId FROM A_JobOrderDetail WHERE JobOrderId='{oid}' ORDER BY ResourceSequence")
        if scope and (len(scope) != 1 or scope[0].get('ResourceId') != rid):
            raise ValueError('工单配置关联多个设备或与当前设备不符。')
        if await resource.query_rows(f"SELECT TOP 1 MaintenanceStatusId FROM MaintenanceStatus WHERE JobId='{jid}'"):
            raise ValueError('维修任务关联保养要求，须经对应保养流程处理。')
        mid = resource.identifier(before.get('JobModelId'))
        if resource.ref_id(order.get('JobModel')) != mid:
            raise ValueError('持久维修任务与工单模型不一致。')
        model, stage = await job_model({'InstanceID': mid}, deps)
        if before.get('StageId') != stage['StageId'] or count(before, 'StageSequence') != count(stage, 'StageSequence'):
            raise ValueError('当前任务阶段与单阶段维修模型不一致。')
        deps.append({'entity': 'JobOrders', 'id': oid, 'configuration': resource.stable(order)})
        body.update(jobOrder={'name': order['Name'], 'instanceId': oid}, job={'instanceId': jid})

    technician = None
    if action in ('assign', 'acknowledge', 'clock_on', 'clock_off'):
        if not args.get('technician_name'):
            raise ValueError('派工、接单或计时须明确一个技术员。')
        technician, emp = await resource.resolve_ref('Employees', args['technician_name'], deps)
        if emp.get('IsFrozen') is not False or emp.get('InstanceLocked') is True:
            raise ValueError('技术员已冻结、锁定或状态未知。')
        assigned = await technicians(jid)
        if action == 'assign':
            if assigned:
                raise ValueError('已有技术员的维修任务须走明确的重新分派流程。')
            body['technicians'] = [{'technician': technician}]
        else:
            if len(assigned) != 1 or assigned[0].get('JobId') != jid or assigned[0].get('TechnicianId') != technician['instanceId']:
                raise ValueError('当前任务须已分派给该唯一技术员。')
            tech_before = assigned[0]
            active = active_timer(tech_before)
            if action == 'acknowledge' and (active or count(tech_before, 'AcknowledgeCount') != 0):
                raise ValueError('当前技术员已接单或已有运行中的计时。')
            if action == 'clock_on' and (active or count(tech_before, 'AcknowledgeCount') == 0
                                         or count(before, 'ActiveClockOnCount') != 0):
                raise ValueError('开始计时须已接单且当前无运行中的计时。')
            if action == 'clock_off' and (not active or count(before, 'ActiveClockOnCount') != 1):
                raise ValueError('停止计时须有同一技术员的一条运行中计时。')
            body['serviceDetails'] = [{'technician': technician}]
            if action == 'acknowledge':
                body['autoClockOn'] = False
    elif args.get('technician_name'):
        raise ValueError('开单与完工不在同一步操作技术员。')
    if action == 'complete':
        if count(before, 'ActiveClockOnCount') != 0 or not resource.sql_boolean(stage.get('AllowComplete'), '阶段允许完工'):
            raise ValueError('完工须结束运行中的维修计时，且当前阶段明确允许完工。')
        body.update(autoClockOff=False, autoCompleteMaintenance=False)
    for key, (entity, wire) in CODE_ENTITIES.items():
        value = args.get(key)
        if value:
            if action not in ('create', 'complete') or action == 'create' and key != 'symptom_code':
                raise ValueError('开单可登记现象码，完工可登记现象、原因及维修码。')
            body[wire], code = await resource.resolve_ref(entity, value, deps)
            if code.get('IsFrozen') is not False:
                raise ValueError('维修代码须未冻结。')
        if (action == 'complete' and resource.sql_boolean(stage.get('Require' + wire[0].upper() + wire[1:]), wire)
                and wire not in body):
            raise ValueError('完工缺少阶段配置要求的代码：' + key)
    schema, schemas = await native_contract(service)
    body = normalize_modeling_payload(service, body, schema, schemas, strict=True)
    if set(schema.get('required', ())) - body.keys():
        raise ValueError('现场维修契约包含额外必填字段。')
    preview = await native_job_preview(service, body, before, technician)
    return {'kind': 'repair_job', 'action': action, 'name': device['Name'], 'resource_id': rid,
            'resources': ['resource:' + rid] + (['job-order:' + before['JobOrderId']] if before else []),
            'service': service, 'method': 'POST', 'path': '/api/' + service,
            'execute_params': {'execute': 'true'}, 'body': body, 'before': before, 'state_before': state,
            'technician_before': tech_before, 'dependencies': deps, 'native_preview': preview,
            'expected': {'job_model_id': model['instanceId'], 'stage_id': stage['StageId'],
                         'technician_id': technician['instanceId'] if technician else None}}


async def receipt(snap):
    rid, service = resource.identifier(snap['resource_id']), snap['service']
    root = await resource.history_headers(rid, snap['body']['comments'], limit=2)
    if len(root) != 1:
        raise ValueError('原维修计划未找到唯一标记的原生主历史。')
    header = root[0]
    mid, txn, hid = (resource.identifier(header.get(key)) for key in ('HistoryMainlineId', 'TxnId', 'HistoryId'))
    if (header.get('ResourceId') != rid or header.get('Comments') != snap['body']['comments']
            or header.get('TxnTypeName') != service or header.get('TxnServiceName') != service
            or header.get('TxnParentTypeName') or count(header, 'ReversalStatus') != 1):
        raise ValueError('维修主历史的资源、服务、标记或冲销状态不符。')
    rows = await resource.query_rows(
        'SELECT TOP 2 JobTxnHistoryId,HistoryMainlineId,HistoryId,TxnId,IntegrationTxnId,JobId,JobOrderId,JobOrderName,'
        'JobModelId,StageId,FromJobStatus,JobStatus,AssignCount,AcknowledgeCount,ClockOnCount,'
        f"SymptomCodeId,CauseCodeId,RepairCodeId FROM A_JobTxnHistory WHERE HistoryMainlineId='{mid}'")
    if len(rows) != 1:
        raise ValueError('维修原生明细未唯一匹配。')
    history = rows[0]
    job_id, order_id, detail_id, integration = (resource.identifier(history.get(key)) for key in
        ('JobId', 'JobOrderId', 'JobTxnHistoryId', 'IntegrationTxnId'))
    before = snap['before']
    if (history.get('HistoryMainlineId') != mid or history.get('HistoryId') != hid or history.get('TxnId') != txn
            or history.get('JobModelId') != snap['expected']['job_model_id'] or not history.get('JobOrderName')
            or before and (before['JobOrderId'] != order_id or before['JobId'] != job_id
                           or before['JobStatus'] != history.get('FromJobStatus'))):
        raise ValueError('维修历史的工单、任务、模型或前一状态不符。')
    after = await order_job(order_id, rid)
    if (after.get('JobId') != job_id or after.get('JobModelId') != snap['expected']['job_model_id']
            or after.get('JobOrderName') != history['JobOrderName'] or after.get('StageId') != snap['expected']['stage_id']
            or after.get('JobStatus') != history.get('JobStatus') or not after.get('JobStatus')
            or after.get('LastIntegrationTxnId') != integration
            or before and count(after, 'ChangeCount') <= count(before, 'ChangeCount')
            or not before and not after.get('CreateDate')):
        raise ValueError('维修任务回读未证明本次事务的状态变化。')
    for _, wire in CODE_ENTITIES.values():
        wanted = snap['body'].get(wire)
        field = wire[0].upper() + wire[1:] + 'Id'
        if wanted and (after.get(field) != wanted['instanceId'] or history.get(field) != wanted['instanceId']):
            raise ValueError('维修原因代码未同时匹配事务及当前任务。')
    evidence = {'header': header, 'history': history, 'current_job': after}
    action = snap['action']
    worker_id = snap['expected']['technician_id']
    if worker_id:
        workers = await technicians(job_id)
        proofs = await resource.query_rows(
            'SELECT TOP 2 JobTxnHistoryDetailId,JobTxnHistoryId,TxnId,TechnicianId,TechnicianStatus,AcknowledgeCount,ClockOnCount '
            f"FROM A_JobTxnHistoryDetail WHERE JobTxnHistoryId='{detail_id}'")
        if (len(workers) != 1 or len(proofs) != 1 or workers[0].get('JobId') != job_id
                or workers[0].get('TechnicianId') != worker_id or proofs[0].get('TechnicianId') != worker_id
                or proofs[0].get('JobTxnHistoryId') != detail_id or proofs[0].get('TxnId') != txn):
            raise ValueError('原生技术员事务或当前指派未绑定到同一人。')
        worker, proof = workers[0], proofs[0]
        resource.identifier(proof.get('JobTxnHistoryDetailId'))
        if (not worker.get('TechnicianStatus') or worker['TechnicianStatus'] != proof.get('TechnicianStatus')
                or any(count(worker, key) != count(proof, key) for key in ('AcknowledgeCount', 'ClockOnCount'))):
            raise ValueError('维修技术员持久计数或状态与原生事务不符。')
        old = snap['technician_before']
        if (action == 'assign' and count(after, 'AssignCount') <= count(before, 'AssignCount')
                or action == 'acknowledge' and count(worker, 'AcknowledgeCount') <= count(old, 'AcknowledgeCount')
                or action == 'clock_on' and (not active_timer(worker) or count(after, 'ActiveClockOnCount') != 1
                                              or count(worker, 'ClockOnCount') <= count(old, 'ClockOnCount'))
                or action == 'clock_off' and (active_timer(worker) or not worker.get('LastClockOffDate')
                                               or count(after, 'ActiveClockOnCount') != 0
                                               or worker['LastClockOffDate'] == old.get('LastClockOffDate'))):
            raise ValueError('维修指派、接单或计时的预期动作效果未核实。')
        evidence.update(technician=worker, technician_history=proof)
    if action == 'complete' and (not after.get('CompleteDate') or after.get('CancelDate') or count(after, 'ActiveClockOnCount') != 0):
        raise ValueError('原任务尚未确认完工。')
    return {'verified_success': True, 'verification_basis': 'native_job_history_and_persisted_state',
            'transaction_id': txn, 'job_id': job_id, 'job_order': {'name': history['JobOrderName'], 'instance_id': order_id},
            'job_status': after['JobStatus'], 'evidence': evidence}
