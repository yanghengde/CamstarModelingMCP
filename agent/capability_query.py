"""Capability questions must refresh discovery instead of reusing old answers."""
import re
import json
import html

from agent.context_budget import _discovery_view
from core.user_errors import diagnostic_text
from config import AGENT_CAPABILITY_FAST_REPLY


BUSINESS_CAPABILITIES = (
    ('工单与容器', (
        ('get_mfgorder_production_summary', '查询工单进度、完工量和关联容器'),
        ('get_container_details', '查询容器状态与当前位置'),
        ('prepare_production_station_transition', '准备进站、移站和关闭操作'),
    )),
    ('工艺与主数据', (
        ('get_workflow_structure', '查看工艺路线、步骤及分支'),
        ('list_specs', '查询规格'),
        ('list_operations', '查询工序'),
        ('list_products', '查询产品'),
        ('update_catalog_item', '维护已接入的配置'),
    )),
    ('物料与用料', (
        ('get_component_requirement', '核对当前用料需求'),
        ('prepare_component_issue', '准备投料与补投'),
        ('prepare_component_correction', '准备适用场景的退料和换料'),
    )),
    ('质量与数据采集', (
        ('list_quality_objects', '查询质量事件和处理进度'),
        ('get_container_inspection_tasks', '查询检验任务'),
        ('get_spc_parameter_trend', '查看参数趋势'),
        ('get_container_collection_history', '查询采集历史'),
    )),
    ('设备与维修', (
        ('get_resource_operational_state', '查询设备状态'),
        ('prepare_resource_activation', '准备启停保养要求'),
        ('get_resource_history', '查询设备事务历史'),
    )),
    ('发运、标签与附件', (
        ('prepare_container_auxiliary_action', '准备适用场景的发运、标签打印与补打、附件挂接与移除'),
        ('get_container_auxiliary_history', '查询相关历史'),
    )),
    ('查询与导入', (
        ('run_camstar_read_template', '批量查询工单计划与实际开工日期'),
        ('preview_workflow_import', '预览 Excel 工艺路线导入'),
    )),
)


def needs_capability_refresh(messages):
    start = max((i for i, m in enumerate(messages) if m.get('role') == 'user'), default=-1)
    if start < 0:
        return False
    text = str(messages[start].get('content', ''))
    intent = re.search(r'你(?:目前|现在|当前)?(?:具备|有|支持|能做).{0,15}(?:能力|功能|什么|哪些)|'
                       r'(?:能力|功能)(?:目录|清单|列表|介绍)|(?:介绍|列出|更新|刷新).{0,12}能力|'
                       r'哪些能力.{0,10}(?:未完成|没完成|待验收|未接入|没封装|没有封装)|'
                       r'(?:支持|查看).{0,6}哪些(?:业务|操作|能力|功能)|'
                       r'what can you do|your capabilities', text, re.I)
    return bool(intent) and not any(m.get('role') == 'tool' and m.get('name') == 'get_capabilities'
                                    for m in messages[start+1:])


async def read_capability_directory(messages, selected_tools, lookup):
    """Application-owned read, before inference; no provider forced tool choice.

    This executes the real local tool. Do not invent an assistant tool call or
    reasoning_content: thinking providers require their own continuation data.
    """
    if not needs_capability_refresh(messages) or not any(
            t['function']['name'] == 'get_capabilities' for t in selected_tools):
        return ''
    try:
        tool = lookup('get_capabilities')
        if tool is None:
            raise ValueError('本地能力目录工具不可用。')
        return await tool()
    except Exception as exc:
        return json.dumps({'complete': False, 'error': diagnostic_text(exc)}, ensure_ascii=False)


def capability_context(raw):
    if not raw:
        return ''
    # Reuse the same bounded projection as actual directory tool responses.
    # Raw source remains in graph state; provider messages contain no fake tool exchange.
    projected = _discovery_view({'role': 'tool', 'name': 'get_capabilities', 'content': raw})['content']
    return ('以下是应用在本轮推理前实际读取的能力目录证据，仅用于回答本次能力问题。'
            '本轮已经刷新目录，无需重复读取；若包含error或不可用说明，必须说明无法完整核实，不能沿用旧答案。'
            '不显示处理时长或历史核查日期；不把工具注册等同现场验收。\n' + projected)


def render_capability_overview(message, raw):
    """Render only an unambiguous generic overview from actual registry data.

    Detailed, domain-specific and gap questions use the full directory.
    """
    if not AGENT_CAPABILITY_FAST_REPLY or not needs_capability_refresh([{'role': 'user', 'content': message}]):
        return None
    if re.search(r'详细|参数|schema|对比|比较|为什么|如何|接口|原理|只|仅|特别|重点|针对|关于|方面|'
                 r'质量|工单|产品|资源|采集|物料|设备|容器|工艺|路线|审批|检验|生产|BOM|SPC|'
                 r'SQL|JSON|英文|English|格式|不要|修改|修复|代码|开发|文件|调整|设置|'
                 r'尚不支持|不支持哪些|尚未完成|没完成|未完成|待验收|待现场验收|缺口|未接入|没封装|没有封装|具体限制', message, re.I):
        return None
    try:
        data = json.loads(raw)
        if data.get('error') or not isinstance(data.get('groups'), list):
            return None
        gaps = data['capability_gaps']
        if gaps.get('available') is False or not isinstance(gaps.get('items'), list):
            return None
        available = {tool['name'] for group in data['groups'] for tool in group['tools']
                     if tool.get('status') != 'disabled'}
        if not available:
            return None

        def cell(value):
            return html.escape(re.sub(r'(?:于)?20\d\d-\d\d-\d\d', '', str(value))).replace('|', '\\|').replace('\n', '<br>')

        business_rows = []
        for title, operations in BUSINESS_CAPABILITIES:
            supported = [description for tool, description in operations if tool in available]
            if supported:
                business_rows.append('| ' + cell(title) + ' | ' + cell('，'.join(supported) + '。') + ' |')
        if not business_rows:
            return None
        lines = ['# 系统能力', '', '在聊天中可以查询 MES 资料、维护配置，并为支持的现场事务准备操作。', '',
                 '| 业务场景 | 可以做什么 |', '|---|---|', *business_rows]
        if data.get('freshness', {}).get('reload_required'):
            lines += ['', '部分功能更新将在服务重新加载后可用。']
        modeling = gaps.get('modeling_overview', [])
        if modeling:
            lines += ['', '<details><summary>查看可维护的配置</summary>', '']
            for item in modeling:
                lines.append('- **' + cell(item['title']) + '**。' + cell(item['summary']))
            lines += ['', '</details>']
        lines += ['', '能否提交取决于 MES 权限、现场配置和对象状态。预览后可根据提示核对条件及提交结果。']
        return '\n'.join(lines)
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
