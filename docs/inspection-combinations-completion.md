# 第6部分：高级抽样检验组合

2026-11-09：代码、计数扣量现场验收及服务接入已补齐；**事件创建正向验收仍待 MES 管理员开通 `Create Production Event` 权限，不能把第6部分宣称全部现场完成。** 用户选择“原检验核对成功后由 MCP 显式创建关联事件”，并保留账号主组织设置。当前账号主组织未修改，也没有修改账号角色或权限。

## 已完成的现场验收

独立前缀 `CDX-L6-20261109`。13个建模配置、4个显式 Container，共17个根对象；工单数量33 EACH，容器 S/R/M/Z 初始数量分别10/10/10/3，BOX层级。Start前核对固定产品版本、工单容量及上下文唯一 Owner=PRODUCTION、StartReason=NORMAL，autoNumber=false。只引用既有 BOX/EACH、IQC_DEMO_LVL 等基础配置，不修改生产对象。

| 场景 | 原生事务 | 实际结果 |
|---|---|---|
| S 首次计数按样本数扣量 | `4000000000010444` | 采样1、拒收0；库存10→9，原任务累计0→1。 |
| S 续检累计 | `4000000000010446` | 再采样1、拒收0；库存9→8，同一原任务累计1→2。 |
| R 三组按不良数扣量 | `4000000000010447` | 三组分别采样2/3/1、拒收1/2/0；本次采样6、拒收3，库存10→7。 |
| M 同一组逐原因扣量 | `4000000000010448` | 采样4；A原因1、B原因2；两条内部损失明细，合计扣3，库存10→7。 |
| Z 扣至零 | `4000000000010449` | 明确允许归零，采样3、拒收0，库存3→0，原生关闭为Status=2；原任务保留，累计3、要求10，不能虚构任务已清理或检验已完成。 |

以上5笔均通过唯一原请求评论、尝试时间窗口、检验父历史、内部 ChangeQty、全部损失原因/数量/选项及原任务的重读核对，正式计划状态均为 `history_committed`。分组是否互不重叠仍是用户声明；历史可证明根级本次采样总量和各原因增量，**不能单独证明每组样本数的分配**。

原始现场证据：本地 `tmp/inspection-combinations/manifest.json`、追加日志 `manifest.journal.jsonl` 和质量计划库。可移植的非空历史回放保存在 `tests/fixtures/inspection_combinations_native.json`，已替换环境地址，未包含凭据。

## 本轮修复

- 新快照使用 `inspection_input_version=2`，显式提交固定 SampleType 和本次计数 SamplesTested，避免原生非执行预览采用 SampleType=0 等默认值。
- 新建原任务的 CompletedSamples/Rejects 在库中可为NULL；仅对这两个已知加法计数列使用 COALESCE，配置、阈值、类型、标志缺失仍拒绝。
- 原生计数历史中，带原因组的 Rejects 保存**父级运行累计值**。本例为1、3、0，不是1、2、0；原因子明细 DataValue 才是各组本次增量。不相加运行累计导致重复扣量。
- 版本化原生核对同时要求一个8452父检验、一个4000内部扣量、正确 IntegrationTxnId、完整原因明细和恰好一次原任务/容器版本变化。只提交父检验，不补发 ChangeQty。
- `reconcile_quality_execution` 提供只读匹配；`review_quality_transaction(action="resolve_history")` 再次核对原对象与历史才可结案。旧快照不补造新输入或证据版本。

## 独立关联事件

`prepare_inspection_quality_event` 要求：原计数扣量检验已按原生证据结案，MES SamplingStatus=Fail，本次确有不良，当前原容器及原任务仍精确匹配。明确组织、分类、子分类、优先级、报告人、发现人及带时区报告时间；发生时间来自原检验GMT历史。

准备阶段只读，不调用 CreateEvent/派生服务的非执行预览。执行为一条 `CreateProductionEvent`：自动编号、Submit=true、HoldContainers=false，不打印标签，不发送通知，不覆盖原生签名校验，不修改 Employee.PrimaryOrganization。事件记录来源计划摘要、原生检验汇总和事务标记，借助原生 EventData/EventLot/交叉引用关联容器。同来源存在事件时拒绝重复创建。

这是**原检验后的独立事务**。事件失败不重做检验、不再扣量，也不宣称两笔事务原子提交。正向验收将核对原生创建历史、事件内容/归属/时间、容器关联及原检验保持一致；目前没有创建成功证据。

用户批准本部分累计22个测试根对象。新增独立失败模式组、优先级、编号规则和组织已创建，共21个根对象；最后1个Event尚未创建。组织 `CDX-L6-20261109-ORG`，编号规则 `…-EVENTRULE`。生产事件使用 **Nonconformance类别3**，与普通Event类别1不同；质量事件编号前后缀按表达式求值，本入口仅接受空值或双引号包围的字面值。编号映射在Modeling回显中的ID会变化，改用NumberingRuleMap表的持久ID及版本绑定。

现场先后收到明确原生缺少类别编号规则（13501022）、编号字面值表达式错误（2424841）及服务权限拒绝（13369354）。前两项已修正隔离配置。三次请求均保留原记录并按精确原响应、原检验/组织/编号配置不变、无事件及创建历史两次核对，登记原生拒绝终态；没有伪造人工“未提交”结论，没有重放原计划。`resolve_rejection` 仅支持这些明确拒绝；超时、其他错误、历史缺失或状态变化不能据此自动解锁。

最近被拒绝计划 `57cdf3c928f7401ab8625dca0b8120db`，错误13369354：当前用户没有“Create Production Event”权限。用户表示会请MES管理员开通；**这不代表权限已经开通**。等待管理员确认后，以新计划继续最后1个事件验收。不能自行修改权限或重放被拒绝计划。

## 范围及复验

本次已验收的自动最终核对仅适用于新版本、非全检、主单位明确的基础Container计数扣量组合；无冻结、返工、父子关系、载具、第二单位或SamplingLot。全检转换、测量扣量组合、批自动处置、多组逐原因报废、检验内自动事件及签名场景保留各自原有边界，未据本次验收放开。

复验脚本：`scripts/inspection_combinations_acceptance.py` 生成只读清单并创建17个隔离对象，各案例只准备/提交一次；`scripts/inspection_event_acceptance.py plan 原清单` 生成额外5个根对象的具体清单，累计22须明确授权。后续依次apply/prepare/execute/reconcile，保留每次请求前日志，不领养同名对象、不自动重试。原场景继续时不重建已有对象。

## 验证结果

2026-11-10完成相关回归：**909项通过，1项旧CAPA测试因缺少本地归档回显文件而排除**。离线网络守卫记录实际HTTPX网络尝试0。没有将此结果宣称为全项目测试通过。另行尝试旧Event生命周期回归时，7项通过、82项在初始化阶段因既有 `docs/quality-fixtures/contracts.json` 缺失而无法运行，未补造旧现场响应；本次新计数/事件及三种真实拒绝的可移植回放均已纳入上述909项。

909项覆盖5笔真实非空检验历史回放、原任务/库存、运行累计与原因增量差异、缺失/重复/串错父子历史、错误原因/生产数量选项、额外版本变化、新快照强制输入、来源与通知/签名配置变化、单次提交/unknown互斥，以及三类明确原生拒绝与负向证据变异。

8030已更新为本轮源码。通过真实HTTP MCP initialize、tools/list及只读tools/call验证：333个工具，新 `prepare_inspection_quality_event` 已加载且输入禁止额外字段；外部初始化引导和权限限制可见。S/R/M/Z库存分别8/7/7/0，原检验累计分别2/6/4/3、拒收0/3/3/0，Z为Closed；来源计划仍history_committed，权限拒绝原记录保留。Employee.PrimaryOrganization仍为空，未改变账号设置。运行验证业务写入0。

本地原始结果位于 `tmp/l6-final-relevant.xml`、`tmp/l6-offline-network.json`、`tmp/l6-runtime-verification.json`。等待管理员确认权限开通后继续最后1个事件；当前进度停在此明确的外部前置条件。
## 全检、测量及整批处置扩展

- 单容器失败转全检沿用 `prepare_container_inspection(allow_full_inspection=true)`。结合唯一原生检验历史的 Fail 结果、原任务 ID、累计计数及转换后的要求数核实。全检与扣量组合按 MES 扣量后数量核对，并保留原全检配置标志。
- 测量按样本数扣量沿用 `allow_automatic_quantity_loss=true`。新计划支持核对每个样本的固定检验点、实测值、限值、原生内部扣量历史和原任务累计。按样本行数核对扣量，保留重复样本数量。
- 整批处置使用 `prepare_sampling_lot_completion`。默认准备 MES 已完成且通过的 OK 计划。明确提供 `failure_action="rework"` 或 `"scrap"` 及对应 `failure_reason_name` 后，MES 已判未通过且任务确有拒收超阈值时，可选择对应原生处置计划。实际提交仍经单次确认，继续沿用既有返工或报废前置核对。
- 本次已核对现场接口和持久字段。当前部署未查到全检规则任务或测量点历史，新增组合尚待现场写入验收。关联事件权限没有新的正向证据，待具备 `Create Production Event` 权限后用新计划验证。
