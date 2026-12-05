"""Replay real isolated inspection histories, plus evidence corruption cases."""
import asyncio
import copy
import json
from pathlib import Path
from unittest.mock import AsyncMock
import pytest
from tools import quality_inspection_history as ih,quality_history as h,quality_plans as p

CAPTURE=json.loads(Path('tests/fixtures/inspection_combinations_native.json').read_text(encoding='utf8'))['cases']


@pytest.mark.parametrize('case',CAPTURE)
def test_all_native_combinations_match_exact_original_history(case):
    r=copy.deepcopy(CAPTURE[case]);s=r['snapshot']
    p.transport(s)
    assert ih.supported(s)and h.history_mode(s)=='inspection_native'
    assert all(ih.compare(s,r['attempt'],r['root'],r['evidence']).values())


@pytest.mark.parametrize('case',CAPTURE)
def test_current_original_task_and_balance_are_both_required(monkeypatch,case):
    r=copy.deepcopy(CAPTURE[case]);current=r['current']
    monkeypatch.setattr(ih.loss,'record',AsyncMock(return_value=current['container']))
    monkeypatch.setattr(ih.q,'sql_rows',AsyncMock(return_value=[current['original_task']]))
    checks,evidence=asyncio.run(ih.current_evidence(r['snapshot']))
    assert all(checks.values())and evidence==current
    current['original_task']['ChangeCount']+=1
    assert not all(asyncio.run(ih.current_evidence(r['snapshot']))[0].values())


@pytest.mark.parametrize('field,value',[
    ('IntegrationTxnId','0'*16),('ToQty','9'),('TxnType','8452'),('ContainerChangeCount','9'),
    ('ProductId','0'*16),('ReversalStatus','2'),('ContainerId','0'*16)])
def test_unrelated_or_changed_internal_child_cannot_prove_commit(field,value):
    r=copy.deepcopy(CAPTURE['reject_groups']);r['evidence']['native']['mainlines'][1][field]=value
    assert not all(ih.compare(r['snapshot'],r['attempt'],r['root'],r['evidence']).values())


@pytest.mark.parametrize('field,value',[
    ('ReasonCodeId','0'*16),('Qty','99'),('AdjustThruput','false'),('CountsAgainstProduction','false'),
    ('RecordAllQty','true'),('CloseWhenZero','false'),('ThisContainerDisassociated','true'),('IsRollup','true')])
def test_every_internal_loss_line_and_native_option_is_required(field,value):
    r=copy.deepcopy(CAPTURE['reason_groups']);r['evidence']['native']['details'][0][field]=value
    assert not all(ih.compare(r['snapshot'],r['attempt'],r['root'],r['evidence']).values())


def test_counted_running_rejects_are_not_incremental_group_rejects():
    r=copy.deepcopy(CAPTURE['reject_groups'])
    assert [v['sample_history']['Rejects']for v in r['evidence']['samples']]==['1','3','0']
    r['evidence']['samples'][1]['sample_history']['Rejects']='2'
    assert not ih.compare(r['snapshot'],r['attempt'],r['root'],r['evidence'])['all_groups_and_reason_increments']


@pytest.mark.parametrize('change',['missing_group','missing_reason','extra_child','wrong_submission_total','wrong_cumulative_total','wrong_original_task','wrong_comment','outside_window'])
def test_partial_and_unrelated_inspection_evidence_stays_unknown(change):
    r=copy.deepcopy(CAPTURE['reject_groups']);e=r['evidence']
    if change=='missing_group':e['samples'].pop()
    elif change=='missing_reason':e['samples'][0]['points'].clear()
    elif change=='extra_child':e['native']['mainlines'].append(copy.deepcopy(e['native']['mainlines'][1]))
    elif change=='wrong_submission_total':e['summary']['SamplesTested']='3'
    elif change=='wrong_cumulative_total':e['summary']['TotalRejects']='99'
    elif change=='wrong_original_task':e['summary']['SampleTestId']='0'*16
    elif change=='wrong_comment':r['root']['Comments']='different request'
    else:r['attempt']['started']+=1000;r['attempt']['finished']+=1000
    assert not all(ih.compare(r['snapshot'],r['attempt'],r['root'],e).values())


@pytest.mark.parametrize('field',['sampleType','samplesTested'])
def test_new_inspection_requires_explicit_native_input(field):
    r=copy.deepcopy(CAPTURE['reject_groups'])['snapshot'];r['body'].pop(field)
    with pytest.raises(ValueError):p.transport(r)


@pytest.mark.parametrize('field,value',[('sampleType',2),('samplesTested',True),('samplesTested',99)])
def test_pinned_inspection_input_cannot_be_changed(field,value):
    r=copy.deepcopy(CAPTURE['reject_groups'])['snapshot'];r['body'][field]=value
    with pytest.raises(ValueError):p.transport(r)


def test_original_task_zero_case_is_closed_without_inventing_task_cleanup():
    r=CAPTURE['zero'];assert r['current']['container']['Status']==2
    assert r['current']['original_task']['CompletedSamples']==3
    assert r['current']['original_task']['TotalSamplesRequired']==10
    assert r['current']['task_missing']is False


def test_schema_capture_contains_explicit_type_and_count_inputs():
    d=json.loads(Path('tests/fixtures/inspection_input_schema.json').read_text(encoding='utf8'))
    s=d['components']['schemas']['CollectSamplingData']['properties']
    assert s['sampleType']['type']=='integer'and s['samplesTested']['type']=='integer'


def test_full_conversion_requires_native_fail_and_original_task(monkeypatch):
    captured = copy.deepcopy(CAPTURE['reject_groups'])
    snap = captured['snapshot']
    snap['inspection_evidence_version'] = 2
    snap['arguments']['allow_full_inspection'] = True
    snap['inspection_effects']['context']['full_inspection'] = {'failure_rule_enabled': True, 'stored_inspect_all': False}
    task = snap['before']['task']
    task['InspectAllQtyOnFailure'] = True
    current = captured['current']
    current['original_task']['InspectAllQtyOnFailure'] = True
    remaining = int(ih.number(current['container']['Qty']))
    current['original_task']['TotalSamplesRequired'] = remaining
    assert remaining != task['TotalSamplesRequired']
    native = {'HistoryId':snap['target_id'], 'SampleTestId':task['SampleTestId'],
              'TxnId':captured['root']['TxnId'], 'SamplingStatus':'Fail'}
    async def sql(query, maximum):
        return [native] if 'FROM CollectSamplingDataHistory' in query else [current['original_task']]
    monkeypatch.setattr(ih.q,'sql_rows',sql)
    monkeypatch.setattr(ih.loss,'record',AsyncMock(return_value=current['container']))
    assert ih.supported(snap)
    with pytest.raises(ValueError, match='原生事务'):
        asyncio.run(ih.current_evidence(snap))
    checks, evidence = asyncio.run(ih.current_evidence(snap, native['TxnId']))
    assert all(checks.values()) and evidence['required_samples_changed']
    native['SamplingStatus'] = 'Pass'
    assert not all(asyncio.run(ih.current_evidence(snap, native['TxnId']))[0].values())
    native['SamplingStatus'] = 'Fail'
    current['original_task']['InspectAllContQty'] = True
    assert not all(asyncio.run(ih.current_evidence(snap, native['TxnId']))[0].values())


def test_measured_history_binds_each_fixed_point_and_keeps_native_quantity_chain():
    captured = copy.deepcopy(CAPTURE['zero'])
    snap, evidence = captured['snapshot'], captured['evidence']
    snap['inspection_evidence_version'] = 2
    snap['definition']['test']['SampleType'] = 2
    snap['inspection_effects']['context']['mode'] = 'measured_sample_size_loss'
    test_id = snap['definition']['test']['InstanceID']
    point_id = '1234567890abcdef'
    snap['definition']['points'] = [{'InstanceID':point_id, 'DataType':2, 'LowerLimit':'1', 'UpperLimit':'5'}]
    point = {'SampleDataPoint':{'InstanceID':point_id}, 'RejectReasonId':'', 'DataType':'2',
             'DataValue':'3', 'Passed':'true', 'LowerLimit':'1', 'UpperLimit':'5'}
    requested = {'sampleTest':{'instanceId':test_id}, 'totalSamplesCollected':1, 'rejected':False, 'rejects':0,
                 'samplingDataPointDetails':[{'sampleDataPoint':{'instanceId':point_id}, 'dataValue':'3', 'passed':True}]}
    report = {'sample_history':{'SampleTest':{'InstanceID':test_id},'Rejected':'false','Rejects':'0'}, 'points':[point]}
    num_samples = snap['preview']['samples_this_submission']
    snap['body']['serviceDetails'] = [copy.deepcopy(requested) for _ in range(num_samples)]
    evidence['samples'] = [copy.deepcopy(report) for _ in range(num_samples)]
    snap['preview']['rejects_this_submission'] = 0
    evidence['summary']['TotalRejects'] = str(snap['before']['task']['Rejects'])
    evidence['summary']['TotalPassedSamples'] = str(snap['before']['task']['CompletedSamples'] + num_samples -
                                                        snap['before']['task']['Rejects'])
    checks = ih.compare(snap,captured['attempt'],captured['root'],evidence)
    assert ih.supported(snap) and all(checks.values()), checks
    evidence['samples'][-1]['points'][0]['DataValue'] = '4'
    assert not ih.compare(snap,captured['attempt'],captured['root'],evidence)['all_measured_samples_and_points']


def test_full_inspection_without_loss_rejects_any_unplanned_quantity_history():
    captured = copy.deepcopy(CAPTURE['reject_groups'])
    snap, root, evidence = captured['snapshot'], captured['root'], captured['evidence']
    snap['inspection_evidence_version'] = 2
    snap['arguments']['allow_full_inspection'] = True
    snap['inspection_effects']['context'] = {
        'mode':'full_inspection', 'full_inspection':{'failure_rule_enabled':True,'stored_inspect_all':False}}
    root['ToQty'] = root['Qty']
    child = evidence['native']['details'][0]
    evidence['native'] = {'mainlines':[root], 'details':[], 'summaries':[]}
    assert ih.supported(snap)
    assert all(ih.compare(snap,captured['attempt'],root,evidence).values())
    evidence['native']['details'] = [child]
    assert not ih.compare(snap,captured['attempt'],root,evidence)['no_quantity_child_or_history']
