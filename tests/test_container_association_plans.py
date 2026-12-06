import asyncio,json
from unittest.mock import AsyncMock
import pytest
from tools import container_transfer_plans as p
from core.tool_catalog import TOOL_POLICIES

@pytest.fixture
def env(monkeypatch,tmp_path):
 monkeypatch.setattr(p,'PLAN_DB',tmp_path/'plans.sqlite')
 def node(n):return {'id':n,'container':{'Name':n},'family_complete':True,'parent_known':True,'parent_id':None,'family':[],'status':{'Status':1}}
 data={'parent':node('P'),'relationships':[{'child':node('C'),'parent_before':None}], 'server_echo_verified':True,'relationship_checks_complete':True,'relationship_conflicts':[], 'ancestor_check':{'complete':True,'cycle':False,'nodes':[]},'level_rules':{'complete':True,'checks':[{'child_id':'C','parent_allows_child':'listed','child_allows_parent':'listed'}]},'request_preview':{'body':{'container':{'name':'P','instanceId':'P'},'childContainers':[{'name':'C','instanceId':'C'}]}}}
 preview=AsyncMock(return_value=json.dumps(data));req=AsyncMock(return_value='{"ok":true}')
 monkeypatch.setattr(p,'preview_container_associate',preview);monkeypatch.setattr(p,'request',req)
 monkeypatch.setattr(p,'get_container_trace',AsyncMock(return_value='{"sections":{}}'))
 return data,preview,req

def run(c):return json.loads(asyncio.run(c))
def prepare():return run(p.prepare_container_association('P',['C']))

def test_confirm_execute(env):
 _,_,req=env;r=prepare()
 assert r['capacity_verified'] is False
 assert '容量' in p.confirmation_summary(r['plan_id'],r['plan_digest'])
 assert TOOL_POLICIES['execute_container_association'].always_confirm
 out=run(p.execute_container_association(r['plan_id'],r['plan_digest']))
 assert out['state']=='unknown' and not out['verified_success']
 assert req.call_args.args==('POST','/api/Associate')
 assert set(req.call_args.kwargs['body'])=={'container','childContainers'}
 other=prepare();assert not run(p.execute_container_association(other['plan_id'],other['plan_digest']))['submitted']
 assert req.call_count==1

@pytest.mark.parametrize('bad',['parent','child_tree','level','unknown_level','cycle','status','body'])
def test_blocked(env,bad):
 data,preview,req=env
 if bad=='parent':data['relationships'][0]['parent_before']='other'
 if bad=='child_tree':data['relationships'][0]['child']['family']=[{'ParentContainerId':'C'}]
 if bad=='level':data['level_rules']['checks'][0]['child_allows_parent']='not_listed'
 if bad=='unknown_level':data['level_rules']['complete']=False
 if bad=='cycle':data['ancestor_check']['cycle']=True
 if bad=='status':data['parent']['status']['Status']=2
 if bad=='body':data['request_preview']['body']['skipValidation']=True
 preview.return_value=json.dumps(data)
 assert 'error' in prepare();req.assert_not_called()

def test_changed_rules(env):
 data,preview,req=env;r=prepare()
 data['level_rules']['checks'][0]['child_allows_parent']='not_listed';preview.return_value=json.dumps(data)
 assert not run(p.execute_container_association(r['plan_id'],r['plan_digest']))['submitted'];req.assert_not_called()

def test_wrong_operation(env):
 _,_,req=env;r=prepare()
 assert not run(p.execute_container_disassociation(r['plan_id'],r['plan_digest']))['submitted'];req.assert_not_called()


@pytest.fixture
def nested(env,monkeypatch):
    data,preview,req=env
    parent,child,grandchild='1'*16,'2'*16,'3'*16
    data['parent']['id']=parent
    data['relationships'][0]['child'].update(id=child,family=[{'ParentContainerId':child}])
    data['level_rules']['checks'][0]['child_id']=child
    data['request_preview']['body']['container']['instanceId']=parent
    data['request_preview']['body']['childContainers'][0]['instanceId']=child
    preview.return_value=json.dumps(data)

    def row(cid,name,owner,count,qty,qty2,status):
        return dict(ContainerId=cid,ContainerName=name,ParentContainerId=owner,ChildCount=count,Qty=qty,Qty2=qty2,
                    CurrentStatusId=status,UOMId='4'*16,UOM2Id='5'*16,WorkflowStepId='6'*16,Status=1,CDOTypeId=1040,
                    ChangeCount=1,InProcess=False,InRework=False,CurrentHoldCount=0,IssuedToContainerId=None,
                    isCarrier=False,isTrackedCarrierId=None,CarrierId=None,SamplingLotId=None,ActivityWorkflowStatusId=None)

    rows={parent:row(parent,'P',None,0,'0','0','7'*16),child:row(child,'C',None,1,'2','4.5','8'*16),
          grandchild:row(grandchild,'G',child,0,'2','4.5','8'*16)}
    monkeypatch.setattr(p,'persistent_state',AsyncMock(side_effect=lambda cid:dict(rows[cid])))

    async def query(sql):
        return [{'ContainerId':cid,'ContainerName':node['ContainerName']} for cid,node in rows.items()
                if node['ParentContainerId'] and node['ParentContainerId'] in sql]

    monkeypatch.setattr(p.production,'query_rows',query)
    return rows,parent,child,grandchild,req


def test_nested_association_projects_both_quantities_and_preserves_descendant(nested):
    from tools.container_transfer_reconciliation import reconcile_container_transfer_plan
    rows,parent,child,grandchild,req=nested
    plan=run(p.prepare_container_association('P',['C'],allow_nested_children=True))
    assert plan.get('state')=='ready',plan
    assert plan['request']['childContainers']==[{'instanceId':child,'name':'C'}]
    assert plan['hierarchy_expected'][parent]=={'ParentContainerId':None,'Qty':'2','Qty2':'4.5','ChildCount':1}
    assert plan['hierarchy_expected'][grandchild]['ParentContainerId']==child
    assert grandchild in p.confirmation_summary(plan['plan_id'],plan['plan_digest'])
    out=run(p.execute_container_association(plan['plan_id'],plan['plan_digest']))
    assert out['state']=='unknown' and {x['container_id'] for x in out['evidence']}==set(rows)
    req.assert_awaited_once()
    for cid, projected in plan['hierarchy_expected'].items():
        rows[cid].update(projected)
    reconciliation=run(reconcile_container_transfer_plan(plan['plan_id']))
    assert reconciliation['comparison']=='current_state_matches' and not reconciliation['verified_success']


def test_nested_association_detects_child_changes_and_rejects_mixed_units(nested):
    rows,_,_,grandchild,req=nested
    plan=run(p.prepare_container_association('P',['C'],allow_nested_children=True))
    assert plan.get('state')=='ready',plan
    rows[grandchild]['ChangeCount']+=1
    assert not run(p.execute_container_association(plan['plan_id'],plan['plan_digest']))['submitted']
    rows[grandchild]['UOM2Id']='9'*16
    blocked=run(p.prepare_container_association('P',['C'],allow_nested_children=True))
    assert '一致的主单位和第二单位' in blocked['error']
    req.assert_not_awaited()


def test_nested_association_is_blocked_by_unknown_descendant_transfer(nested):
    _,_,_,grandchild,req=nested
    plan=run(p.prepare_container_association('P',['C'],allow_nested_children=True))
    assert plan.get('state')=='ready',plan
    other={'environment':p.CAMSTAR_SHOPFLOOR_BASE_URL.rstrip('/'),
           'parent':{'id':grandchild,'container':{'Name':'G'}},'children':[]}
    with p.db_connect() as db:
        db.execute('INSERT INTO plans VALUES (?,?,?,?,?,?)',
                   ('held','held',json.dumps({'snapshot':other}),'unknown',p.time.time(),None))
    result=run(p.execute_container_association(plan['plan_id'],plan['plan_digest']))
    assert not result['submitted'] and '未核实事务' in result['error']
    req.assert_not_awaited()


def test_nested_association_accepts_empty_secondary_only_without_secondary_unit(nested):
    rows,parent,_,grandchild,_=nested
    for row in rows.values():
        row.update(UOM2Id=None,Qty2='')
    plan=run(p.prepare_container_association('P',['C'],allow_nested_children=True))
    assert plan.get('state')=='ready',plan
    assert plan['hierarchy_expected'][parent]['Qty2']=='0'
    rows[grandchild]['Qty2']='1'
    assert '未绑定第二单位' in run(p.prepare_container_association('P',['C'],allow_nested_children=True))['error']
