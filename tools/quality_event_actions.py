"""Native checklist assignment and logical deletion of a standalone Event draft."""
import json
import re

from config import CAMSTAR_SHOPFLOOR_BASE_URL
from core.http_client import request
from core.signature_channel import verified_channel
from tools import mcp, quality as q, quality_approval_authorization as auth, quality_event_checklist as checklist
from tools import quality_event_drafts as drafts, quality_event_triage as t, quality_event_update as u, quality_plans as plans
from tools.modeling_details import _has_next_link, raw_json
from tools.process_context import ReadContext
from tools.quality_definitions import resources
from tools.quality_spc_annotations import iid, schema_check


SERVICES = {
    'event_checklist_assignment': ('AssignChecklistToEvent', 8405),
    'event_delete': ('DeleteQualityObject', 7897),
}
DETAIL = 'Category,Status,Organization,Owner,Role,UserIsOwner,UserHasRole,ChecklistAssigned,ChecklistSaved,Attachments'
SELECT = ('QualityObject,Organization,Comments,Employee,AvailableActions,IgnoreProcessModel,ESigRequirement,'
          'AdditionalESigReqs,ESigDetails,QualityESigDetail,ProcessESignatures,DataCollectionDef,QualityObjectDetail')


async def template(args):
    name=q.text(args['template_name'])
    revision=q.text(args['template_revision'])
    escaped_name=name.replace("'","''")
    escaped_revision=revision.replace("'","''")
    ctx=ReadContext(3)
    page=await ctx.get('ChecklistTemplates',params={
        '$filter':f"Name eq '{escaped_name}' and Revision eq '{escaped_revision}'",
        '$select':'InstanceID,Name,Revision','$top':2})
    rows=page.get('value')
    if _has_next_link(page) or not isinstance(rows,list) or len(rows)!=1:
        raise ValueError('检查表模板名称和版本须唯一。')
    key=iid(q.identifier(rows[0]))
    await schema_check({'ChecklistTemplate':'ChecklistTemplateId,ChangeCount'})
    records=await q.sql_rows(f"SELECT TOP 2 ChecklistTemplateId,ChangeCount FROM ChecklistTemplate WHERE ChecklistTemplateId='{key}'",2)
    row=await ctx.get('ChecklistTemplates',key,{'$select':'InstanceID,Name,Revision,IsFrozen,ChecklistInstructions,ChecklistEntries',
                                               '$expand':'ChecklistEntries'})
    entries=row.get('ChecklistEntries')
    if (len(records)!=1 or iid(records[0]['ChecklistTemplateId'])!=key or iid(q.identifier(row))!=key
            or row.get('Name')!=name or row.get('Revision')!=revision or _has_next_link(row)
            or u.i.wire_bool(row.get('IsFrozen'),'模板冻结状态')
            or not isinstance(entries,list) or not 1<=len(entries)<=20 or any(not isinstance(v,dict) for v in entries)):
        raise ValueError('须使用明确、未冻结且完整读取的检查表模板版本，最多20项。')
    return dict(Name=name,Revision=revision,InstanceID=key,ChangeCount=u.i.wire_int(records[0]['ChangeCount'],'模板版本'),
                checklist_digest=plans.digest([row.get('ChecklistInstructions'),entries]),entry_count=len(entries))


async def source(kind,args):
    _,txn=SERVICES[kind]
    if kind=='event_delete':
        iid(args['event_instance_id'])
        before=await drafts.source(args)
        event_id=before['event']['EventId']
        await schema_check({'QualityCrossReference':'QualityCrossReferenceId,TrackingId,CrossReferenceId'})
        if await q.sql_rows("SELECT TOP 1 QualityCrossReferenceId FROM QualityCrossReference "
                            f"WHERE TrackingId='{event_id}' OR CrossReferenceId='{event_id}'",1):
            raise ValueError('草稿已有质量交叉引用，不能使用独立草稿删除。')
        before['organization']=await t.asset('organization',name=args['organization_name'],
            key=before['event']['OrganizationId'],signature_txn_type=txn)
    else:
        before=await u.context(args,signature_txn_type=txn)
        if before['event']['Category']!=1 or not before['event']['TriageComplete'] or before['linked_ncrs']:
            raise ValueError('仅已分流、无关联NCR的独立Category1 Active事件可挂接检查表。')
        before['template']=await template(args)
    return before


def body_for(before,args,marker):
    row=before['event']
    body=dict(qualityObject=dict(name=row['EventName'],instanceId=row['EventId']),
              organization=t.ref(before['organization']),comments=marker+' '+u.text_value(args['comments'],'操作说明',200,True))
    if 'template' in before:
        tpl=before['template']
        body['checklistTemplate']=dict(name=tpl['Name'],revision=tpl['Revision'],instanceId=tpl['InstanceID'])
    return body


async def check_contract(service):
    raw=await request('GET',f'/swagger/{service}/swagger.json',base_url=CAMSTAR_SHOPFLOOR_BASE_URL,response_formatter=raw_json)
    doc=json.loads(raw)
    specs=doc['components']['schemas']
    op=doc['paths'][f'/api/{service}']['post']['requestBody']['content']['application/json']['schema']
    props=specs[service]['properties']
    refs={'organization':'NamedObjectRef','qualityObject':'NamedObjectRef','employee':'NamedObjectRef'}
    if service=='AssignChecklistToEvent':
        refs['checklistTemplate']='RevisionedObjectRef'
    if (op['$ref'].rsplit('/',1)[-1]!=service or props['comments'].get('type')!='string'
            or any(props[field]['$ref'].rsplit('/',1)[-1]!=schema for field,schema in refs.items())):
        raise ValueError('原生事件操作的固定POST契约不匹配。')
    return plans.digest(props)


def verify(data,body,before):
    row=before['event']
    if not plans.wire_matches(body,data) or iid(q.identifier(data.get('Employee')))!=row['OwnerId']:
        raise ValueError('原生操作回显与原对象、模板或当前责任人不符。')
    for field in ('IgnoreProcessModel','ProcessESignatures'):
        if u.i.wire_bool(data.get(field),field)!=(field=='ProcessESignatures'):
            raise ValueError('原生流程或签名处理配置未知。')
    for field in ('ESigRequirement','QualityESigDetail','DataCollectionDef'):
        if field not in data or data[field] is not None:
            raise ValueError('存在签名或采集要求，或原生条件未完整回显。')
    for field in ('AdditionalESigReqs','ESigDetails'):
        if field not in data or data[field] not in (None,[]):
            raise ValueError('额外签名要求非空或未知。')
    detail=data['QualityObjectDetail']
    for field in ('Category','Status'):
        if u.i.wire_int(detail[field],field)!=row[field]:
            raise ValueError('原生事件的类别或状态变化。')
    for field in ('Organization','Owner','Role'):
        if iid(q.identifier(detail[field]))!=row[field+'Id']:
            raise ValueError('原生事件的组织、责任人或角色不符。')
    for field in ('UserIsOwner','UserHasRole','ChecklistAssigned','ChecklistSaved'):
        if u.i.wire_bool(detail[field],field)!=field.startswith('User'):
            raise ValueError('原生当前权限不符，或事件已有检查表。')
    if 'template' not in before and detail['Attachments'] is not None:
        raise ValueError('仅允许逻辑删除无附件的独立草稿。')
    available=u.i.wire_int(data['AvailableActions'],'原生动作')
    if available<=0:
        raise ValueError('原生会话未返回可用动作。')
    return available


async def build(kind,args,marker,execution_binding=None):
    service,_=SERVICES[kind]
    try:
        with verified_channel():
            before=await source(kind,args)
            digest=await check_contract(service)
            body=body_for(before,args,marker)
            bound=auth.capture_headers(service)
            fields=SELECT+(',ChecklistTemplate' if 'template' in before else '')
            raw=await request('POST',f'/api/{service}',base_url=CAMSTAR_SHOPFLOOR_BASE_URL,body=body,
                params={'execute':'false','$select':fields,'$expand':f'QualityObjectDetail($select={DETAIL})'},
                bound_headers=bound,require_stable_session=True,response_formatter=raw_json)
            available=verify(u.parse_reply(raw),body,before)
            actor=before['event']['OwnerId']
            grant=await auth.membership(actor,before['organization'],before['role'])
            if await source(kind,args)!=before:
                raise ValueError('原事件、原模板版本或引用在准备期间发生变化。')
            if execution_binding is not None:
                execution_binding.update(headers=bound,actor_id=actor)
    except (ValueError,TypeError,KeyError,AttributeError):
        raise ValueError('原事件状态、资料引用、权限、签名或原生事务契约未核实，未准备写入。') from None
    reads=set()
    for name in ('organization','owner','role'):
        reference=before[name]
        reads.update(resources(reference['entity'],reference))
    if 'template' in before:
        reads.update(resources('ChecklistTemplates',before['template']))
    row=before['event']
    scope='quality-event:id:'+row['EventId']
    return dict(kind=kind,action='assign' if 'template' in before else 'delete',service=service,
                name=row['EventName'],target_id=row['EventId'],scope_key=scope,before=before,body=body,
                arguments=args,marker=marker,environment=plans.environment(),actor_authorization=grant,
                resource_reads=sorted(reads),resource_writes=['runtime:'+scope],
                preview=dict(employee_id=actor,available_actions_raw=available,verified_input_echo=body,
                             contract_digest=digest,dynamic_validation_verified=False))


def validate_transport(snap):
    service,_=SERVICES[snap['kind']]
    row=snap['before']['event']
    assign=snap['kind']=='event_checklist_assignment'
    if (snap['service']!=service or snap['action']!=('assign' if assign else 'delete')
            or row['Category']!=1 or row['Status']!=(1 if assign else 2) or row['IsSubmitted'] is not assign
            or ('template' in snap['before'])!=assign
            or not re.fullmatch(r'MCP-QUAL:[0-9a-f]{32}',snap['marker'])
            or snap['target_id']!=row['EventId'] or snap['body']!=body_for(snap['before'],snap['arguments'],snap['marker'])):
        raise ValueError('事件生命周期服务、原目标或请求字段不匹配。')


async def inspect(snap):
    with verified_channel():
        event=await u.event_record(instance_id=snap['target_id'])
        evidence=dict(original_event_id=snap['target_id'],current_event=event,verified_success=False,
                      state_changed=False,retry_allowed=False)
        if snap['kind']=='event_checklist_assignment' and event and event['ChecklistId']:
            evidence['current_checklist']=await checklist.snapshot(event)
        if event:
            evidence['history']=json.loads(await q.get_quality_history('quality_object',event['EventName'],snap['target_id'],limit=20))
        return evidence


@mcp.tool
async def prepare_quality_event_checklist_assignment(event_name:str,organization_name:str,template_name:str,
        template_revision:str,comments:str,event_instance_id:str|None=None)->str:
    """准备给已分流的独立 Active 事件首次挂接指定版本检查表。确认后单次调用原生 AssignChecklistToEvent，现有检查表及回答不作为此入口的修改目标。"""
    return await plans.prepare('event_checklist_assignment',dict(event_name=event_name,organization_name=organization_name,
        template_name=template_name,template_revision=template_revision,comments=comments,event_instance_id=event_instance_id))


@mcp.tool
async def prepare_quality_event_draft_deletion(event_name:str,organization_name:str,event_instance_id:str,comments:str)->str:
    """准备将指定原ID的独立、未提交 Pending 事件逻辑标记为 Deleted。仅原责任人且具有原组织角色，无交叉引用、附件或复杂资料。确认后单次原生 DeleteQualityObject，按原ID检查历史，unknown不重试。"""
    return await plans.prepare('event_delete',dict(event_name=event_name,organization_name=organization_name,
        event_instance_id=event_instance_id,comments=comments))
