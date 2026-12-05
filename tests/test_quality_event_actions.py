import asyncio
import copy
import json
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from tools import quality_event_actions as actions, quality_plans as plans
from tests.test_quality_event_triage import EVENT, ORG, OWNER, ROLE, OTHER, echo


def run(coro):
    return json.loads(asyncio.run(coro))


@pytest.fixture
def native(monkeypatch,tmp_path):
    monkeypatch.setattr(plans,'PLAN_DB',tmp_path/'plans.sqlite3')
    monkeypatch.setattr(actions,'verified_channel',nullcontext)
    from core import signature_channel
    monkeypatch.setattr(signature_channel,'verified_channel',nullcontext)
    client=SimpleNamespace(request=AsyncMock(return_value=SimpleNamespace(status_code=200)))
    monkeypatch.setattr(plans,'get_client',lambda:client)
    monkeypatch.setattr(actions.auth,'capture_headers',lambda service:{'Authorization':'test-only'})
    monkeypatch.setattr(actions.auth,'membership',AsyncMock(return_value={'verified':True}))
    reference=lambda entity,name,key:dict(entity=entity,Name=name,InstanceID=key)
    base=dict(event=dict(EventId=EVENT,EventName='E',OrganizationId=ORG,OwnerId=OWNER,RoleId=ROLE,
                         Category=1,ChangeCount=1,IsSubmitted=False,Status=2),
              organization=reference('Organizations','Org',ORG),owner=reference('Employees','Owner',OWNER),
              role=reference('Roles','Role',ROLE))
    state={'base':base,'preview_changes':{}}

    async def source(kind,args):
        before=copy.deepcopy(base)
        if kind=='event_checklist_assignment':
            before['event'].update(IsSubmitted=True,Status=1)
            before['template']=dict(Name='Review',Revision='A',InstanceID=OTHER,ChangeCount=state.get('template_version',1))
        return before

    async def request(method,path,**options):
        service=path.strip('/').split('/')[-1] if method=='POST' else path.split('/')[-2]
        assign=service=='AssignChecklistToEvent'
        if method=='GET':
            schema=lambda name: {'$ref':'#/components/schemas/'+name}
            properties={k:schema('NamedObjectRef') for k in ('employee','organization','qualityObject')}
            properties['comments']={'type':'string'}
            if assign:
                properties['checklistTemplate']=schema('RevisionedObjectRef')
            return json.dumps({'paths':{f'/api/{service}':{'post':{'requestBody':{'content':{'application/json':{
                'schema':schema(service)}}}}}},'components':{'schemas':{service:{'properties':properties}}}})
        assert options['params']['execute']=='false'
        data=echo(options['body'])
        data.update(Employee={'InstanceId':OWNER},IgnoreProcessModel=False,ProcessESignatures=True,ESigRequirement=None,
                    QualityESigDetail=None,DataCollectionDef=None,AdditionalESigReqs=[],ESigDetails=[],AvailableActions=129,
                    QualityObjectDetail=dict(Category=1,Status=1 if assign else 2,Organization={'InstanceId':ORG},
                        Owner={'InstanceId':OWNER},Role={'InstanceId':ROLE},UserIsOwner=True,UserHasRole=True,
                        ChecklistAssigned=False,ChecklistSaved=False,Attachments=None))
        data.update(state['preview_changes'])
        return json.dumps({'data':data})

    monkeypatch.setattr(actions,'source',source)
    monkeypatch.setattr(actions,'request',AsyncMock(side_effect=request))
    return state,client


def prepare(assign):
    if assign:
        return run(actions.prepare_quality_event_checklist_assignment('E','Org','Review','A','Assign',EVENT))
    return run(actions.prepare_quality_event_draft_deletion('E','Org',EVENT,'Withdraw duplicate draft'))


@pytest.mark.parametrize('assign,service',[(True,'AssignChecklistToEvent'),(False,'DeleteQualityObject')])
def test_event_action_submits_once_on_bound_session(native,assign,service):
    _,client=native
    ready=prepare(assign)
    assert ready.get('state')=='ready',ready
    assert ready['confirmation_required']
    body=ready['request_preview']['body']
    assert ('checklistTemplate' in body) is assign and 'submit' not in body
    args=(ready['plan_id'],ready['plan_digest'])
    assert run(plans.execute_quality_transaction(*args))['state']=='unknown'
    assert 'error' in run(plans.execute_quality_transaction(*args))
    client.request.assert_awaited_once()
    assert client.request.await_args.args[1].endswith('/api/'+service)
    assert client.request.await_args.kwargs['headers']=={'Authorization':'test-only'}


def test_template_change_and_signature_requirement_block_writes(native):
    state,client=native
    ready=prepare(True)
    assert ready.get('state')=='ready',ready
    state['template_version']=2
    assert 'error' in run(plans.execute_quality_transaction(ready['plan_id'],ready['plan_digest']))
    state['preview_changes']['ESigRequirement']={'InstanceId':OTHER}
    assert 'error' in prepare(False)
    client.request.assert_not_awaited()


def test_recall_and_rma_map_to_standard_fields():
    from tools import quality_event_data as event_data
    args={'changes':{'recall_number':'Recall-3','rma_number':'RMA-21'}}
    values=event_data.changes(args)
    original={'root':{},'data':{'recallNumber':'Recall-2','rmaNumber':'RMA-20','deviceLocation':'Line A'}}
    before={'event':{'EventName':'E','EventId':EVENT},'organization':{'Name':'Org','InstanceID':ORG}}
    body=event_data.body_for(before,original,values,'MCP-QUAL:'+'a'*32,'Correct recorded numbers')
    assert body['eventDataDetail']=={'recallNumber':'Recall-3','rmaNumber':'RMA-21','deviceLocation':'Line A'}
