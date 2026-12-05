"""Native Close and MoveNonStd adapters for the shared production plan."""
from tools import production_reporting as production
from tools.modeling_details import _has_next_link
from tools.process_context import ReadContext


SERVICES = {'close': 'Close', 'nonstandard_move': 'MoveNonStd'}


def object_id(ref):
    return production.identifier((ref or {}).get('InstanceId') or (ref or {}).get('InstanceID'))


async def persistent_state(cid):
    rows = await production.query_rows(
        'SELECT c.ContainerId,c.ContainerName,c.CDOTypeId,c.ChangeCount,c.Status,c.Qty,c.Qty2,c.UOMId,c.UOM2Id,'
        'c.CurrentStatusId,c.ParentContainerId,c.ChildCount,COALESCE(c.CurrentHoldCount,0) CurrentHoldCount,'
        'c.ProductionComplete,c.isCarrier,c.isTrackedCarrierId,c.IssuedToContainerId,'
        's.WorkflowStepId,s.SpecId,s.CurrentStepPass,s.InProcess,s.InRework,s.CarrierId,s.ActivityWorkflowStatusId '
        'FROM Container c LEFT JOIN CurrentStatus s ON s.CurrentStatusId=c.CurrentStatusId '
        f"WHERE c.ContainerId='{production.identifier(cid)}'"
    )
    if len(rows) != 1 or rows[0].get('ContainerId') != cid:
        raise ValueError('容器持久身份未唯一核实。')
    return rows[0]


async def persistent_step(step_id):
    rows = await production.query_rows(
        'SELECT WorkflowStepId,WorkflowId,WorkflowStepName,StepType,IsLastStep,IsFrozen,'
        f"SpecId,SpecBaseId,ChangeCount FROM WorkflowStep WHERE WorkflowStepId='{production.identifier(step_id)}'"
    )
    if len(rows) != 1 or rows[0].get('WorkflowStepId') != step_id:
        raise ValueError('工艺步骤的持久身份未唯一核实。')
    return rows[0]


async def destination(ctx, name, revision, step_name, current_step_id):
    workflow = await ctx.resolve('Workflows', {'Name': name, 'Revision': revision})
    wid = production.identifier(workflow['InstanceID'])
    # WorkflowStep supplies the persistent identity. Expanded Modeling Steps can have transient IDs.
    text = step_name.replace("'", "''")
    rows = await production.query_rows(
        'SELECT TOP 2 WorkflowStepId,WorkflowId,WorkflowStepName,StepType,IsLastStep,IsFrozen,'
        f"SpecId,SpecBaseId,ChangeCount FROM WorkflowStep WHERE WorkflowId='{wid}' AND WorkflowStepName=N'{text}'"
    )
    if len(rows) != 1 or rows[0].get('WorkflowId') != wid or rows[0].get('WorkflowStepName') != step_name:
        raise ValueError('目标步骤在指定路线版本内未唯一核实。')
    row = rows[0]
    sid = production.identifier(row.get('WorkflowStepId'))
    if sid == current_step_id or production.sql_number(row.get('StepType'), '目标步骤类型', integer=True) != 1:
        raise ValueError('目标须为不同的实际 Spec 步骤。')
    if (production.sql_boolean(row.get('IsFrozen'), '目标冻结状态') or
            production.sql_boolean(row.get('IsLastStep'), '末步骤状态')):
        raise ValueError('目标已冻结或是生产完成节点。')
    expanded = await ctx.get('Workflows', wid, {'$expand': 'Steps'})
    items = expanded.get('Steps')
    if (expanded.get('Name') != name or expanded.get('Revision') != revision or _has_next_link(expanded)
            or not isinstance(items, list)):
        raise ValueError('目标路线步骤无法完整核实。')
    steps = [s for s in items if isinstance(s, dict) and s.get('Name') == step_name]
    if len(steps) != 1 or steps[0].get('StepType') != 1 or steps[0].get('IsLastStep') is not False:
        raise ValueError('目标步骤类型及完成状态在展开数据中不一致。')
    spec = await ctx.resolve('Specs', steps[0].get('Spec'))
    if spec.get('Status') != 1 or spec.get('IsFrozen') is True:
        raise ValueError('目标 Spec 须为活动且未冻结。')
    spec_id = production.identifier(spec.get('InstanceID'))
    if row.get('SpecId') and not row.get('SpecBaseId') and row['SpecId'] != spec_id:
        raise ValueError('持久步骤绑定与展开 Spec 不符。')
    operation = await ctx.resolve('Operations', spec.get('Operation'), revisioned=False)
    return {'workflow': {'name': name, 'revision': revision, 'instanceId': wid, 'useROR': False},
            'step': row, 'spec': {'name': spec['Name'], 'revision': spec['Revision'], 'instanceId': spec_id,
                                   'IsRevOfRcd': spec.get('IsRevOfRcd')},
            'operation': {'name': operation['Name'], 'instanceId': production.identifier(operation['InstanceID'])}}


async def snapshot(args):
    action = args['action']
    if SERVICES.get(action) != args.get('service'):
        raise ValueError('容器生命周期计划与原生服务不匹配。')
    status, cid = await production.container_state(args['container_name'], args.get('container_instance_id'))
    production.ensure_no_unresolved_throughput(cid)
    production.ensure_no_unresolved_quality(cid)
    production.ensure_no_unresolved_collection(cid)
    from tools.component_issue_plans import ensure_no_unresolved_material
    ensure_no_unresolved_material(cid)
    row = await persistent_state(cid)
    if (status.get('Status') != 1 or production.sql_number(row.get('Status'), '容器状态', integer=True) != 1
            or production.sql_boolean(row.get('InProcess'), '持久进站状态')
            or production.sql_boolean(row.get('InRework'), '返工状态') or row.get('ActivityWorkflowStatusId')
            or row.get('ParentContainerId') or row.get('CarrierId') or row.get('isTrackedCarrierId')
            or row.get('IssuedToContainerId') or production.sql_boolean(row.get('isCarrier'), '载具标志')
            or production.sql_number(row.get('ChildCount'), '子容器数', integer=True) != 0
            or production.sql_number(row.get('CurrentHoldCount'), '冻结数', integer=True) != 0):
        raise ValueError('此入口支持活动、未进站、无返工/冻结/载具/物料来源占用和父子关系的独立容器。')
    step_id = object_id(status.get('Step'))
    if row.get('WorkflowStepId') != step_id:
        raise ValueError('容器持久步骤与状态查询不符。')
    source = await persistent_step(step_id)
    if source.get('WorkflowId') != object_id(status.get('Workflow')):
        raise ValueError('容器持久步骤所属路线不符。')
    ctx = ReadContext(10)
    body = {'container': {'name': args['container_name'].strip(), 'instanceId': cid},
            'comments': production.receipt_comments(args)}
    selected = args.get('target_workflow_name'), args.get('target_workflow_revision'), args.get('target_step_name')
    target = None
    if action == 'close':
        if any(selected):
            raise ValueError('独立关闭不接收移站目标。')
        if args.get('change_status_reason'):
            reason = await ctx.resolve('ChangeStatusReasons', {'Name': args['change_status_reason']}, revisioned=False)
            if reason.get('IsFrozen') is not False:
                raise ValueError('关闭原因已冻结或冻结状态未知。')
            body['changeStatusReason'] = {'name': reason['Name'], 'instanceId': production.identifier(reason['InstanceID'])}
    else:
        if not all(isinstance(v, str) and v.strip() and '\x00' not in v for v in selected) or args.get('change_status_reason'):
            raise ValueError('非标准移站须明确目标路线、固定版本和步骤。')
        if production.sql_boolean(row.get('ProductionComplete'), '生产完成状态'):
            raise ValueError('已生产完成的容器不进入非标准移站。')
        level = await ctx.resolve('ContainerLevels', status.get('ContainerLevel'), revisioned=False)
        if level.get('AllowMove') is not True:
            raise ValueError('容器层级未明确允许移站。')
        target = await destination(ctx, *(v.strip() for v in selected), step_id)
        body.update(moveAllQty=True, close=False, toWorkflow=target['workflow'],
                    toSpecStep={'name': target['step']['WorkflowStepName'],
                                'instanceId': target['step']['WorkflowStepId'],
                                'parent': {'instanceId': target['workflow']['instanceId']}})
    return {'service': args['service'], 'action': action, 'environment': production.CAMSTAR_SHOPFLOOR_BASE_URL.rstrip('/'),
            'query_environment': production.CAMSTAR_QUERY_BASE_URL.rstrip('/'), 'container_id': cid, 'body': body,
            'receipt_marker': args['_receipt_marker'],
            'status': {k: status.get(k) for k in ('Step', 'Workflow', 'InProcess')},
            'counters': row, 'workflow_step': source, 'destination': target, 'history_baseline': []}


async def receipt(snap, mainline):
    cid = snap['container_id']
    actual = await persistent_state(cid)
    before = snap['counters']
    if any(actual.get(k) != before.get(k) for k in ('Qty', 'Qty2', 'UOMId', 'UOM2Id')):
        raise ValueError('当前原容器数量或单位与原计划不符。')
    if snap['service'] == 'Close':
        if production.sql_number(actual.get('Status'), '当前关闭状态', integer=True) != 2:
            raise ValueError('原容器尚未证实为关闭状态。')
        return {'persisted_container': actual}
    mid = production.identifier(mainline['HistoryMainlineId'])
    rows = await production.query_rows(
        'SELECT TOP 2 MoveHistoryId,HistoryMainlineId,HistoryId,TxnId,StepId,ToStepId,ToSpecId,'
        f"Qty,Qty2,UOMId,UOM2Id,CloseFlag,MoveAllQty FROM MoveHistory WHERE HistoryMainlineId='{mid}'"
    )
    if len(rows) != 1:
        raise ValueError('非标准移站的持久明细未唯一匹配。')
    move = rows[0]
    production.identifier(move.get('MoveHistoryId'))
    target = snap['destination']
    if (any(move.get(k) != mainline.get(k) for k in ('HistoryMainlineId', 'HistoryId', 'TxnId'))
            or move.get('StepId') != before['WorkflowStepId'] or move.get('ToStepId') != target['step']['WorkflowStepId']
            or move.get('ToSpecId') != target['spec']['instanceId'] or actual.get('WorkflowStepId') != move.get('ToStepId')
            or production.sql_number(actual.get('Status'), '当前容器状态', integer=True) != 1
            or production.sql_boolean(move.get('CloseFlag'), '移站关闭标志')
            or not production.sql_boolean(move.get('MoveAllQty'), '移站全部数量标志')
            or any(move.get(k) != before.get(k) for k in ('Qty', 'Qty2', 'UOMId', 'UOM2Id'))):
        raise ValueError('原生移站明细、实际去向、数量或状态与计划不符。')
    return {'movement': move, 'persisted_container': actual}
