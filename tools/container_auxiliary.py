"""Container shipping, label operations and read-only history."""
import asyncio
import time
import uuid
from datetime import datetime, timezone
from typing import Literal

from core.modeling_payload import normalize_modeling_payload
from tools import mcp, production_reporting as p
from tools.component_corrections import native_contract
from tools.container_lifecycle import persistent_state
from tools.modeling_details import raw_json
from tools.process_context import ReadContext


SERVICES = {'ship': 'Ship', 'print_label': 'PrintContainerLabel', 'reprint_label': 'ReprintContainerLabel',
            'stop_timer': 'StopTimer'}
LABEL_COUNT_FIELD = {'PrintContainerLabel': ('7309', '17185'), 'ReprintContainerLabel': ('7313', '21194')}


def label_request_schema(service, schema):
    field_ids = LABEL_COUNT_FIELD.get(service)
    if field_ids is None:
        return schema
    properties = schema.get('properties', {})
    count = properties.get('labelCount', {})
    cdo_id, field_id = field_ids
    # The deployed EDM marks these two exact fields Required. The Swagger
    # generator also sets readOnly on their request properties.
    if (count.get('readOnly') is True and count.get('type') == 'integer'
            and 'labelCount' in schema.get('required', ())
            and count.get('description', '').startswith(
                f'CdoId: {cdo_id}; FieldId: {field_id}; Workspace: csi; Flags: Required;'
            )):
        return {**schema, 'properties': {**properties, 'labelCount': {**count, 'readOnly': False}}}
    return schema


async def named_reference(ctx, entity, name, revision=None):
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f'{entity} 需要明确名称。')
    ref = {'Name': name.strip()}
    if revision is not None:
        if not revision.strip():
            raise ValueError('请明确提供打印标签定义版本。')
        ref['Revision'] = revision.strip()
    row = await ctx.resolve(entity, ref, revisioned=revision is not None)
    if row.get('IsFrozen') is True:
        raise ValueError(f'{entity} 已冻结。')
    wire = {'name': row['Name'], 'instanceId': p.identifier(row['InstanceID'])}
    if revision is not None:
        wire.update(revision=row['Revision'], useROR=False)
    return wire, row


async def label_history(cid, summary_id=None, limit=20):
    condition = f" AND l.LabelHistorySummaryId='{p.identifier(summary_id)}'" if summary_id else ''
    return await p.query_rows(
        f'SELECT TOP {limit} l.LabelHistorySummaryId,l.HistoryMainlineId,l.TxnId,'
        'l.LabelCount,l.PrinterLabelDefinitionId,l.PrintQueueId,h.TxnDateGMT,h.ReversalStatus '
        'FROM LabelHistorySummary l JOIN HistoryMainline h ON h.HistoryMainlineId=l.HistoryMainlineId '
        f"WHERE h.ContainerId='{p.identifier(cid)}'{condition} ORDER BY h.TxnDateGMT DESC,l.LabelHistorySummaryId"
    )


async def active_timers(cid, limit, timer_id=None):
    exact_timer = f" AND t.TimerId='{p.identifier(timer_id)}'" if timer_id is not None else ''
    return await p.query_rows(
        f'SELECT TOP {limit} t.TimerId,t.ParentId AS CurrentStatusId,t.ProcessTimerId,'
        't.ProcessTimerName,t.ProcessTimerRevision,t.StartTimeGMT,t.EndTimeGMT,t.IsStoped,'
        't.SpecStartTimerID,t.TaskStartTimerID,t.ChangeCount '
        'FROM Container c JOIN Timer t ON t.ParentId=c.CurrentStatusId '
        f"WHERE c.ContainerId='{p.identifier(cid)}' AND t.IsStoped=0{exact_timer} "
        'ORDER BY t.StartTimeGMT DESC,t.TimerId'
    )


@mcp.tool
async def get_container_auxiliary_history(
    container_name: str, kind: Literal['labels', 'timers', 'shipping'], container_instance_id: str | None = None,
    limit: int = 20, include_active_timers: bool = False,
) -> str:
    """读取容器原生标签、过程计时或发运历史。读取计时时可附带当前状态下未停止的计时器。"""
    try:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('limit 应为 1..100。')
        if include_active_timers and kind != 'timers':
            raise ValueError('include_active_timers 仅适用于 timers。')
        _, cid = await p.container_state(container_name, container_instance_id)
        extra = {}
        if kind == 'labels':
            rows = await label_history(cid, limit=limit + 1)
        elif kind == 'timers':
            rows = await p.query_rows(
                f'SELECT TOP {limit + 1} d.ProcessTimerHistoryDetailId,d.ProcessTimerName,d.StartTimeGMT,'
                'd.EndTimeGMT,d.TimerCompletionStatusName,d.TxnId '
                f"FROM ProcessTimerHistoryDetail d WHERE d.HistoryId='{cid}' "
                'ORDER BY d.StartTimeGMT DESC,d.ProcessTimerHistoryDetailId'
            )
            if include_active_timers:
                active = await active_timers(cid, limit + 1)
                extra.update(active_timers=active[:limit], active_timers_truncated=len(active) > limit,
                             active_scope='容器当前状态下未停止的原生计时器')
        elif kind == 'shipping':
            rows = await p.query_rows(
                f'SELECT TOP {limit + 1} h.HistoryMainlineId,h.TxnId,h.TxnDateGMT,h.ReversalStatus,'
                'm.ShipmentDestinationId,m.Qty,m.UOMId,m.CloseFlag '
                'FROM HistoryMainline h JOIN MoveHistory m ON m.HistoryMainlineId=h.HistoryMainlineId '
                f"WHERE h.ContainerId='{cid}' AND h.TxnTypeName='Ship' ORDER BY h.TxnDateGMT DESC,m.MoveHistoryId"
            )
        else:
            raise ValueError('未知历史类别。')
        return raw_json({'container_id': cid, 'kind': kind, 'rows': rows[:limit], 'truncated': len(rows) > limit, **extra})
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        return raw_json({'error': str(exc)})


def gmt_timestamp(value):
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


async def snapshot(args):
    service = SERVICES.get(args['action'])
    if service is None or service != args['service']:
        raise ValueError('计划服务和动作不匹配。')
    status, cid = await p.container_state(args['container_name'], args.get('container_instance_id'))
    from tools.component_issue_plans import ensure_no_unresolved_material
    ensure_no_unresolved_material(cid)
    p.ensure_no_unresolved_throughput(cid)
    p.ensure_no_unresolved_quality(cid)
    p.ensure_no_unresolved_collection(cid)
    row = await persistent_state(cid)
    ctx = ReadContext(8)
    dependencies = {}
    body = {'container': {'name': args['container_name'].strip(), 'instanceId': cid},
            'comments': p.receipt_comments(args)}
    if service == 'Ship':
        if (status.get('Status') != 1 or p.sql_number(row['Status'], '容器状态', integer=True) != 1
                or p.sql_boolean(row['InProcess'], '持久进站状态') or p.sql_boolean(row['InRework'], '返工状态')
                or p.sql_number(row['CurrentHoldCount'], '冻结数', integer=True) != 0
                or p.sql_number(row['ChildCount'], '子容器数', integer=True) != 0
                or any(row.get(k) for k in ('ParentContainerId', 'CarrierId', 'isTrackedCarrierId',
                                            'IssuedToContainerId', 'ActivityWorkflowStatusId'))
                or p.sql_boolean(row['isCarrier'], '载具状态')
                or not p.sql_boolean(row['ProductionComplete'], '生产完成')):
            raise ValueError('发运范围为生产已完成、活动、未进站且无冻结、返工及层级关系的独立容器。')
        body['shipmentDestination'], dependencies['destination'] = await named_reference(
            ctx, 'ShipmentDestinations', args.get('shipment_destination'),
        )
        body['moveAllQty'] = True
    elif service == 'StopTimer':
        timer_id = p.identifier(args.get('timer_instance_id'))
        if (status.get('Status') != 1 or p.sql_number(row['Status'], '容器状态', integer=True) != 1
                or p.sql_boolean(row['InRework'], '返工状态')
                or p.sql_number(row['CurrentHoldCount'], '冻结数', integer=True) != 0):
            raise ValueError('停止计时须使用活动且无冻结及返工的容器。')
        rows = await active_timers(cid, 2, timer_id)
        current_status = p.identifier(row['CurrentStatusId'])
        if len(rows) != 1 or rows[0].get('TimerId') != timer_id or rows[0].get('CurrentStatusId') != current_status:
            raise ValueError('该计时器不属于容器当前状态，或已停止。')
        timer = rows[0]
        p.identifier(timer.get('ProcessTimerId'))
        p.identifier(timer.get('SpecStartTimerID'))
        if (timer.get('TaskStartTimerID') or not timer.get('ProcessTimerName')
                or not timer.get('ProcessTimerRevision') or timer.get('EndTimeGMT')):
            raise ValueError('当前仅接入明确由 Spec 启动且尚未结束的过程计时器。')
        gmt_timestamp(timer['StartTimeGMT'])
        same_start = await p.query_rows(
            'SELECT TOP 2 peer.TimerId FROM Timer t JOIN Timer peer ON peer.ParentId=t.ParentId '
            'AND peer.ProcessTimerName=t.ProcessTimerName AND peer.StartTimeGMT=t.StartTimeGMT '
            f"WHERE t.TimerId='{timer_id}' AND peer.IsStoped=0"
        )
        if len(same_start) != 1 or same_start[0].get('TimerId') != timer_id:
            raise ValueError('同名同起始时间的计时器未唯一匹配，无法归因结束历史。')
        body['timerId'] = timer_id
        dependencies['timer'] = timer
    else:
        count = args.get('label_count')
        if type(count) is not int or not 1 <= count <= 2147483647:
            raise ValueError('label_count 须为正的 32 位整数。')
        body['labelCount'] = count
        if service == 'PrintContainerLabel':
            if not args.get('label_revision'):
                raise ValueError('打印须明确提供标签定义版本。')
            body['printerLabelDefinition'], dependencies['label'] = await named_reference(
                ctx, 'PrinterLabelDefinitions', args.get('label_definition'), args['label_revision'],
            )
            body['printQueue'], dependencies['queue'] = await named_reference(ctx, 'PrintQueues', args.get('print_queue'))
        else:
            summary_id = p.identifier(args.get('label_history_id'))
            labels = await label_history(cid, summary_id, limit=2)
            if (len(labels) != 1 or labels[0].get('LabelHistorySummaryId') != summary_id
                    or p.sql_number(labels[0].get('ReversalStatus'), '原打印状态', integer=True) != 1):
                raise ValueError('原标签历史须属于此容器且未冲销。')
            body['labelHistorySummary'] = {'instanceId': summary_id}
            dependencies['original_label'] = labels[0]
            if args.get('reprint_reason'):
                body['reprintReason'], dependencies['reason'] = await named_reference(
                    ctx, 'ReprintReasons', args['reprint_reason'],
                )
    schema, schemas = await native_contract(service)
    body = normalize_modeling_payload(service, body, label_request_schema(service, schema), schemas, strict=True)
    if missing := set(schema.get('required', ())) - body.keys():
        raise ValueError('现场契约增加了未提供的必填字段 ' + ', '.join(sorted(missing)))
    return {'service': service, 'action': args['action'], 'container_id': cid, 'body': body,
            'counters': row, 'dependencies': dependencies, 'receipt_marker': args['_receipt_marker'],
            'environment': p.CAMSTAR_SHOPFLOOR_BASE_URL.rstrip('/'),
            'query_environment': p.CAMSTAR_QUERY_BASE_URL.rstrip('/')}


async def receipt(snap, header):
    service, body = snap['service'], snap['body']
    mid = p.identifier(header['HistoryMainlineId'])
    if service == 'StopTimer':
        timer = snap['dependencies']['timer']
        tid = p.identifier(body['timerId'])
        txn = p.identifier(header['TxnId'])
        history_id = p.identifier(header['HistoryId'])
        history = await p.query_rows(
            'SELECT TOP 2 ProcessTimerHistoryDetailId,HistoryId,TxnId,ProcessTimerName,StartTimeGMT,'
            'EndTimeGMT,TimerCompletionStatusName FROM ProcessTimerHistoryDetail '
            f"WHERE TxnId='{txn}' AND HistoryId='{history_id}'"
        )
        start = gmt_timestamp(timer['StartTimeGMT'])
        if len(history) != 1:
            raise ValueError('缺少同一事务的唯一原生计时历史。')
        detail = history[0]
        p.identifier(detail.get('ProcessTimerHistoryDetailId'))
        if (detail.get('TxnId') != txn or detail.get('HistoryId') != history_id
                or detail.get('ProcessTimerName') != timer['ProcessTimerName']
                or not detail.get('TimerCompletionStatusName') or gmt_timestamp(detail['StartTimeGMT']) != start
                or gmt_timestamp(detail['EndTimeGMT']) < start):
            raise ValueError('原生计时结束记录与原计时器不符。')
        remaining = await p.query_rows(
            "SELECT TOP 2 TimerId,ParentId,IsStoped,EndTimeGMT FROM Timer "
            f"WHERE TimerId='{tid}'"
        )
        if len(remaining) > 1 or remaining and (
                remaining[0].get('TimerId') != tid or remaining[0].get('ParentId') != timer['CurrentStatusId']
                or not p.sql_boolean(remaining[0].get('IsStoped'), '计时器停止状态')
                or gmt_timestamp(remaining[0]['EndTimeGMT']) != gmt_timestamp(detail['EndTimeGMT'])):
            raise ValueError('原计时器仍在运行或最终状态与历史不符。')
        return {'effect': 'mes_process_timer_stopped', 'timer_id': tid, 'native_detail': detail}
    if service == 'Ship':
        candidates = await p.query_rows(
            'SELECT TOP 2 MoveHistoryId,HistoryMainlineId,HistoryId,TxnId,ShipmentDestinationId,'
            f"MoveAllQty,Qty,Qty2,UOMId,UOM2Id FROM MoveHistory WHERE HistoryMainlineId='{mid}'"
        )
        expected = {'ShipmentDestinationId': body['shipmentDestination']['instanceId'],
                    **{k: snap['counters'][k] for k in ('Qty', 'Qty2', 'UOMId', 'UOM2Id')}}
        effect = 'mes_shipment_recorded'
    else:
        candidates = await p.query_rows(
            'SELECT TOP 2 LabelHistorySummaryId,HistoryMainlineId,HistoryId,TxnId,LabelCount,'
            f"PrinterLabelDefinitionId,PrintQueueId FROM LabelHistorySummary WHERE HistoryMainlineId='{mid}'"
        )
        original = snap['dependencies'].get('original_label')
        expected = (
            {key: original[key] for key in ('PrinterLabelDefinitionId', 'PrintQueueId')}
            if original else {'PrinterLabelDefinitionId': body['printerLabelDefinition']['instanceId'],
                              'PrintQueueId': body['printQueue']['instanceId']}
        )
        effect = 'mes_label_request_recorded'
    if len(candidates) != 1:
        raise ValueError('原生事务明细未唯一匹配，保留未知状态。')
    detail = candidates[0]
    if any(detail.get(k) != v for k, v in expected.items()) or any(
        detail.get(k) != header[k] for k in ('HistoryMainlineId', 'HistoryId', 'TxnId')
    ):
        raise ValueError('原生明细身份、来源或目的地不符。')
    if service == 'Ship':
        p.identifier(detail.get('MoveHistoryId'))
        if not p.sql_boolean(detail.get('MoveAllQty'), '是否整份发运'):
            raise ValueError('发运历史未核实为全量。')
    else:
        p.identifier(detail.get('LabelHistorySummaryId'))
        if p.sql_number(detail.get('LabelCount'), '标签数', integer=True) != body['labelCount']:
            raise ValueError('原生标签数与本次请求不符。')
    result = {'effect': effect, 'native_detail': detail}
    if service != 'Ship':
        result['physical_print_verified'] = False
    return result


@mcp.tool
async def prepare_container_auxiliary_action(
    action: Literal['ship', 'print_label', 'reprint_label', 'stop_timer'], container_name: str,
    container_instance_id: str | None = None, shipment_destination: str | None = None,
    label_count: int | None = None, label_definition: str | None = None, label_revision: str | None = None,
    print_queue: str | None = None, label_history_id: str | None = None, reprint_reason: str | None = None,
    comments: str = '', timer_instance_id: str | None = None,
) -> str:
    """准备发运、打印、补打或停止当前指定Spec过程计时器的计划。使用execute_production_station_transition提交。"""
    try:
        inputs = dict(shipment_destination=shipment_destination, label_count=label_count,
                      label_definition=label_definition, label_revision=label_revision, print_queue=print_queue,
                      label_history_id=label_history_id, reprint_reason=reprint_reason,
                      timer_instance_id=timer_instance_id)
        allowed = {'ship': {'shipment_destination'},
                   'print_label': {'label_count', 'label_definition', 'label_revision', 'print_queue'},
                   'reprint_label': {'label_count', 'label_history_id', 'reprint_reason'},
                   'stop_timer': {'timer_instance_id'}}
        if action not in allowed or any(v is not None and k not in allowed[action] for k, v in inputs.items()):
            raise ValueError('动作与参数不匹配。')
        args = dict(action=action, service=SERVICES[action], container_name=container_name,
                    container_instance_id=container_instance_id, comments=comments,
                    _receipt_marker='MCP-PROD:' + uuid.uuid4().hex, **inputs)
        snap = await asyncio.wait_for(snapshot(args), 60)
        args['container_instance_id'] = snap['container_id']
        key, signature = uuid.uuid4().hex, p.digest(snap)
        with p.db_connect() as db:
            db.execute('INSERT INTO plans VALUES (?,?,?,?,?,NULL)', (key, signature,
                       raw_json({'arguments': args, 'snapshot': snap}), 'ready', time.time()))
        return raw_json({'plan_id': key, 'plan_digest': signature, 'state': 'ready', 'request': snap['body'],
                         'service': snap['service'], 'execute_tool': 'execute_production_station_transition',
                         'verify_tool': 'verify_production_transaction',
                         'outcome_review_tool': 'review_container_throughput', 'writes_executed': False})
    except (ValueError, TypeError, KeyError, AttributeError, asyncio.TimeoutError) as exc:
        return raw_json({'executable': False, 'error': str(exc) or '准备超时。'})
