import asyncio
import copy
import json
import re
from unittest.mock import AsyncMock

import pytest

from tools import quality_spc_config as config, quality_spc_history as history


def key(number):
    return f'{number:016x}'


CHART, TYPE, RULE, QUERY, CONNECTION, MEMBER, VIOLATION = map(key, range(1, 8))


@pytest.fixture
def env(monkeypatch):
    chart = {'SPCChartDefId': CHART, 'SPCChartDefName': "Line A's diameter", 'ChangeCount': '1',
             'SPCChartTypeId': TYPE, 'SPCRulesId': RULE, 'SPCQueryId': QUERY, 'SPCConnectionId': CONNECTION}
    chart.update({flag: 'false' for flag in config.CHART_FLAGS})
    chart.update({flag: '0' for flag in config.CHART_PRESENCE_FLAGS})
    frozen = {'IsFrozen': 'false', 'ChangeCount': '2'}
    state = {
        'SPCChartDef': [chart], 'A_SPCChart': [frozen | {'SPCChartId': TYPE}],
        'A_SPCRules': [frozen | {'SPCRulesId': RULE}],
        'UserQuery': [frozen | {'UserQueryId': QUERY, 'CDOTypeId': str(config.SPC_QUERY_CDO_TYPE)}],
        'A_SPCConnection': [frozen | {'SPCConnectionId': CONNECTION, 'EndpointConfigured': '1'}],
        'SPCChartParams': [frozen | {'SPCChartParamsId': key(50), 'ParentId': CHART, 'IsDynamic': 'false'}],
        'SPCChartQueryParams': [frozen | {'SPCChartQueryParamsId': key(51), 'ParentId': CHART, 'DynamicConfigured': '0'}],
        'SPCRuleViolations': [frozen | {'SPCRulesViolationsId': MEMBER, 'ParentId': RULE, 'SPCViolationId': VIOLATION,
            'SPCRuleViolationId': VIOLATION, 'ViolationChangeCount': '3', 'ViolationFrozen': 'false'}],
        'DataPointHistoryDetail': [],
    }
    queries = []

    async def sql(query, maximum):
        queries.append(query)
        assert query.startswith('SELECT TOP ')
        assert not re.search(r'\b(?:Username|Password|DSN|QueryText|ParamValue|DefaultValue)\b', query, re.I)
        table = re.search(r'\bFROM (\w+)', query).group(1)
        rows = copy.deepcopy(state[table])
        if maximum == 1:
            field = query.split()[3]
            return [{field: rows[0][field]}] if rows else []
        if state.get('changed') == table and sum(f'FROM {table} ' in sql for sql in queries) == 2:
            rows[0]['ChangeCount'] = '100'
        return rows

    monkeypatch.setattr(config.q, 'sql_rows', sql)
    return state, queries


def readiness(name=None, chart_id=CHART):
    return asyncio.run(config.chart_readiness(name, chart_id))


def test_named_chart_snapshots_fixed_graph_without_connection_values(env):
    state, queries = env
    result = readiness(state['SPCChartDef'][0]['SPCChartDefName'], None)
    assert result['state'] == 'observed' and result['complete'] and not result['blockers']
    assert result['chart']['id'] == CHART
    assert result['dependencies']['query']['change_count'] == 2
    assert result['dependencies']['connection']['endpoint_configured']
    assert result['members']['rule_members'][0]['violation_reference_resolved']
    assert result['configuration_digest'] == config.digest({field: result[field] for field in ('chart','dependencies','members')})
    assert not result['native_engine_result_verified'] and not result['ready_for_native_execution']
    assert sum("SPCChartDefName=N'Line A''s diameter'" in query for query in queries) == 2


@pytest.mark.parametrize(('table','field','value','blocker'), [
    ('SPCChartDef','SPCChartTypeId','','chart_type_not_configured'),
    ('A_SPCConnection','EndpointConfigured','0','connection_endpoint_not_configured'),
    ('A_SPCRules','IsFrozen','true','rules_frozen_or_unknown'),
    ('SPCChartDef','RequireAnnotation','','side_effect_or_annotation_review_required'),
    ('SPCChartDef','HoldConfigured','1','side_effect_or_annotation_review_required'),
    ('SPCChartDef','RecordAgainstCustomSPCDataSrc','true','custom_data_source_or_unknown'),
    ('SPCChartQueryParams','DynamicConfigured','1','dynamic_parameters_require_runtime_resolution'),
    ('SPCChartParams','IsDynamic','','dynamic_parameters_require_runtime_resolution'),
    ('SPCRuleViolations','SPCRuleViolationId','','violation_reference_missing_frozen_or_unknown'),
    ('UserQuery','CDOTypeId','10','query_wrong_type'),
])
def test_graph_surfaces_specific_blockers(env, table, field, value, blocker):
    env[0][table][0][field] = value
    assert blocker in readiness()['blockers']


@pytest.mark.parametrize('table', ['SPCChartDef', 'UserQuery', 'SPCRuleViolations'])
def test_readback_rejects_changed_graph(env, table):
    env[0]['changed'] = table
    with pytest.raises(ValueError, match='发生变化'):
        readiness()


def test_invalid_identity_and_ambiguous_members_fail_closed(env):
    with pytest.raises(ValueError):
        readiness(chart_id="bad' ID")
    assert not env[1]
    with pytest.raises(ValueError):
        readiness('Another chart')
    env[0]['SPCChartParams'] *= 2
    with pytest.raises(ValueError, match='重复'):
        readiness()


def test_missing_reference_is_distinct_from_missing_chart(env):
    state, _ = env
    state['A_SPCConnection'] = []
    assert readiness()['dependencies']['connection'] == {'id': CONNECTION, 'state': 'missing_reference'}
    state['SPCChartDef'] = []
    assert readiness()['state'] == 'not_found'


def test_readiness_tool_exposes_graph_without_opening_execution(env, monkeypatch):
    async def model_presence(entity):
        return {'state': 'empty' if entity == 'SPCQueries' else 'present'}
    monkeypatch.setattr(history,'model_presence',model_presence)
    out = json.loads(asyncio.run(history.get_spc_native_readiness(spc_chart_instance_id=CHART)))
    assert out['complete'] and out['chart_configuration']['state'] == 'observed'
    assert out['checks']['SPCConnection']['state'] == 'present'
    assert not out['ready_for_native_execution'] and not out['release_authorized']


def test_native_runtime_parameters_masks_unrelated_values_and_limits_are_only_candidates(env, monkeypatch):
    state, _ = env
    chart = state['SPCChartDef'][0]
    answer = {'data':{'SPCChartDef':{'Name':chart['SPCChartDefName'],'InstanceId':CHART},
                      'DynamicParamsString':['LCL=1.5','CL=2','UCL=3','Other=secret-value'],
                      'SPCChartQueryParamsString':['Hidden=secret-value']}}
    transport = AsyncMock(side_effect=lambda *a, **kw: json.dumps(answer))
    monkeypatch.setattr(config,'request',transport)
    monkeypatch.setattr(history,'model_presence',AsyncMock(return_value={'state':'present'}))
    result = json.loads(asyncio.run(history.get_spc_native_readiness(
        spc_chart_instance_id=CHART, resolve_runtime_parameters=True)))
    assert result['complete'],result
    assert 'secret-value' not in json.dumps(result)
    native = result['runtime_parameters']
    assert not result['native_control_limits_verified'] and not native['engine_executed']
    assert native['resolved_control_parameter_candidates']=={
        'values':{'lcl':'1.5','center':'2','ucl':'3'},'ordered_triplet':True,'effective_control_limits_verified':False}
    assert transport.call_args.args == ('POST','/api/ProcessSPCChartDynamicParams')
    assert transport.call_args.kwargs['params']['execute']=='false'
    answer['data']['DynamicParamsString'].append('lcl=2')
    duplicate = json.loads(asyncio.run(history.get_spc_native_readiness(
        spc_chart_instance_id=CHART, resolve_runtime_parameters=True)))
    assert not duplicate['complete'] and 'runtime_parameters' not in duplicate


def test_configuration_details_bind_names_rules_and_control_parameters_to_chart_version(env, monkeypatch):
    graph=readiness()
    key_for_control=graph['members']['chart_parameters'][0]['id']
    responses={
        'SPCChartDef':[{'SPCChartDefId':CHART,'ChangeCount':'1','ChartType':'Native','ChartVariable':'Diameter',
                        'IsNewSPC':'true','SPCChartDisplayOption':'2'}],
        'A_SPCChart':[{'SPCChartId':TYPE,'SPCChartName':'Individuals','ChangeCount':'2'}],
        'A_SPCRules':[{'SPCRulesId':RULE,'SPCRulesName':'Test rules','ChangeCount':'2'}],
        'UserQuery':[{'UserQueryId':QUERY,'UserQueryName':'Scope','ChangeCount':'2'}],
        'A_SPCConnection':[{'SPCConnectionId':CONNECTION,'SPCConnectionName':'Configured','ChangeCount':'2'}],
        'SPCViolation':[{'SPCRuleViolationId':VIOLATION,'SPCRuleViolationName':'Single beyond limit',
                        'ChangeCount':'3','IsFrozen':'false'}],
        'SPCChartParams':[{'SPCChartParamsId':key_for_control,'ParamName':'UCL','ParamValue':'2',
                           'IsDynamic':'false','IsFrozen':'false'}],
    }
    async def sql(query, maximum):
        assert 'Username' not in query and 'Password' not in query and 'QueryText' not in query
        return responses[re.search(r'\bFROM (\w+)',query).group(1)]
    monkeypatch.setattr(config.q,'sql_rows',sql)
    result=asyncio.run(config.descriptive_snapshot(graph))
    assert result['dependency_names']['chart_type']=='Individuals'
    assert result['rule_definitions'][0]['name']=='Single beyond limit'
    assert result['stored_control_parameter_candidates']['values']=={'ucl':'2'}
    responses['SPCViolation'][0]['ChangeCount']='4'
    with pytest.raises(ValueError,match='变'):
        asyncio.run(config.descriptive_snapshot(graph))


def test_runtime_parameter_container_context_ignores_transient_view_id_but_checks_persistent_revision(env,monkeypatch):
    from tools import container_lifecycle
    container_id=key(90)
    target={'name':'C','instanceId':container_id}
    counter=0
    states={'ContainerId':container_id,'ChangeCount':'2'}
    async def identity(*args):
        nonlocal counter
        counter+=1
        return target, {'InstanceID':key(100+counter),'Spec':{'InstanceId':key(95)}}
    monkeypatch.setattr(history.q,'container_identity',identity)
    monkeypatch.setattr(container_lifecycle,'persistent_state',AsyncMock(side_effect=lambda *_:dict(states)))
    monkeypatch.setattr(history,'model_presence',AsyncMock(return_value={'state':'present'}))
    answer={'SPCChartDef':{'Name':env[0]['SPCChartDef'][0]['SPCChartDefName'],'InstanceId':CHART},
            'Container':{'Name':'C','InstanceId':container_id},'DynamicParamsString':[],'SPCChartQueryParamsString':[]}
    drift=False
    async def native(*args,**kwargs):
        assert kwargs['body']['container']==target
        if drift:
            states['ChangeCount']='3'
        return json.dumps(answer)
    monkeypatch.setattr(config,'request',native)
    async def diagnose():
        return json.loads(await history.get_spc_native_readiness(spc_chart_instance_id=CHART,
            resolve_runtime_parameters=True,container_name='C',container_instance_id=container_id))
    assert asyncio.run(diagnose())['runtime_parameters']['scope']=='chart_and_container'
    drift=True
    changed=asyncio.run(diagnose())
    assert not changed['complete'] and 'runtime_parameters' not in changed
