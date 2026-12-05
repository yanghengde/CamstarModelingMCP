# 核心能力缺口与支持边界

核查时间：2026-11-01T11:38:39.466069+08:00（Asia/Shanghai）。

本次仅 GET 现场 Swagger 目录和契约，没有执行业务事务或 execute=false 预览。以当前 MCP 注册清单和代码限制人工对照；Swagger HTTP 200 仅说明接口定义可读，不证明业务许可或现场效果。

2026-11-09补充：第4部分已完成父子层级与跟踪载具六笔独立现场验收；G09仍按覆盖边界保留“部分支持”，真实Batch被MES原生禁止。见[当前实现及验收](quantity-loss-complex.md)。

## 范围与证据

核心生产/质量/建模能力的人工审阅清单；不是所有Swagger端点的全量覆盖率。

Modeling 586 个分组、Shopfloor 249 个分组、Query 61 个分组；针对核心缺口核对 76 份契约，76 份可读。目录分组数含基类、维护服务和重复路由，不是业务功能数，不能据此计算覆盖率。

- [机器可读盘点及契约证据](core-capability-gaps.json)：保留目录分组、HTTP状态、相对地址、方法、请求schema字段/只读字段和响应摘要哈希。
- `python scripts/audit_core_capability_gaps.py`：重新读取现场Swagger并更新本文及JSON；支持状态和优先级仍须随实现人工复核。
- P1：生产/质量闭环优先候选；P2：扩展能力候选。优先级为本次建议，未自动排期。

## 当前缺口总表

| 编号 | 核心能力 | 状态 | 优先级 | 已有能力 | 尚缺范围 |
|---|---|---|---|---|---|
| G01 | 独立工单下发 | 业务契约待确认 | P1 | 已有工单建模维护、开工和过程任务。 | 尚未确认带业务校验的独立下发事务；orderStatus/releaseDate字段维护不能当作下发。 |
| G02 | 吞吐量及整单报工 | 已实现并限定验收 | P1 | 第1部分六项已实现并完成独立现场闭环验收：部分吞吐、明确分步进出站、原生工单进度、两种不良处置及声明良品关联、MES人工分钟落账与自动历时分别统计、原生过站触发整单生产完成。19个独立测试对象保留证据。 | 原生复合MoveOut仍有服务端Transaction Details错误；当前采用明确分步MoveIn/Thruput/MoveStd。复杂父子容器、返工、签名及必填采集路线不属于本次验收范围。TaskTime不是本方案人工分钟的存储字段。 |
| G03 | 容器关闭与非标准移站 | 受限封装，现场写入待验收 | P1 | 共用容器流转计划，支持独立 Close 和指定固定路线版本与步骤的 MoveNonStd。 | 限独立活动容器，复杂层级、载具或活动流程场景待扩展。 |
| G04 | 完整物料投料模式 | 部分支持 | P1 | 模式2批量来源和模式5数量投料已接入。模式5退料后补投核对原生净额和需求。 | 模式1序列容器、3批号、4库存点仍待执行封装，第二数量及新增写入待验收。 |
| G05 | 退料、替换与分配物料 | 部分支持 | P1 | 模式5的 ComponentRemove 和 ComponentReplace 接入原投料计划、单次执行及历史核实。 | 新增写入待现场验收。ComponentDistribute 及带来源的退换料未接入。 |
| G06 | BOM维护 | 已实现并限定验收 | P1 | 标准BOM创建、基本信息、明细增删改/重命名、数量/单位/发料控制、复制升版且旧版保留、固定产品版本关联/换绑/解绑及查询比较已完成2026-11-09独立现场验收。 | ResourceBOM、幻影BOM/替代料表、整BOM删除和既有工单/容器批量迁移不在本次范围；不能把发料控制建模当作全部实际投料模式已开放。 |
| G07 | 设备主数据与资源生产事务 | 已实现并限定验收 | P1 | 第3部分五项核心能力已完成2026-11-09独立现场验收：主数据、维护要求启停、设置/模型转换、主副单位吞吐、普通采集及实际历史。 | 分组资源采集未保存样本，执行关闭；层级/零件/HV、删除、已有模型迁移及维修任务不在本轮；另两类维护触发规则未验收。 |
| G08 | 设备保养及维修闭环 | 未接入 | P2 | 资源上下文可供只读检查。 | 尚无保养请求、保养完成及维护状态专项工具；不是已支持的OEE/排程。 |
| G09 | 容器数量损失的复杂场景 | 部分支持 | P1 | 六笔独立现场验收完成：子容器部分/全量、父子树级联、最后子容器/生产数量选项、跟踪载具部分/归零脱离，原生历史及全部原对象核实结案。 | 原生Batch7939禁止；复杂范围最多8个、实物成员同产品/主单位/步骤、单单位，父容器部分分摊及无跟踪载具未开放。 |
| G10 | 多成员抽样批报废 | 已实现并限定验收 | P1 | 第5部分于2026-11-09完成独立正向报废、冻结成员原生拒绝及旧计划拦截、完整父子历史、归零关闭和任务清理/归属保留核实。 | 限完整1..20个受支持基础成员；不保证所有故障原子性。未知继续占用、不重放，不支持复杂签名/全检/层级载具双单位组合。 |
| G11 | 高级抽样检验组合 | 部分支持 | P1 | 第6部分计数按样本/不良扣量、跨次累计、三组原因累计、单组多原因扣量及扣至零关闭已完成5笔原生父子历史和原任务最终核对。独立关联事件计划/防重及拒绝取证已接入，保留账号设置。 | 最后1个关联事件正向验收被MES权限拒绝13369354阻止；用户将请管理员开通Create Production Event。当前没有事件创建成功证据。全检转换、测量组合、批自动处置及检验内自动事件不在本次已验收范围。 |
| G12 | 现场SPC引擎及自动处置 | 部分支持 | P1 | 已有配置诊断、本地i_mr/xbar_r及p/np/c/u计数图；四笔隔离采集历史到本地判异已核实，受限登记代码已接入完整历史核对。 | 引擎未接通；注释缺签名回显，正式登记待验收；区内/派生登记、批量、排除/恢复及自动处置未开放。 |
| G13 | 日期委托与连续转委托 | 部分支持 | P2 | 当前指定审批人的单次DelegateTask及受委托人受限签批已实现。 | 日期自动委托、连续转委托、批量转派、撤销委托和委托配置维护未开放。 |
| G14 | 通用多签与协签 | 执行门禁关闭 | P1 | 已有单人质量签名页面及严格条件审批；NCR通用多签有条件接入代码。 | 保存的标准REST契约尚缺已验证的ESigPasswordCapture/原生认证映射，通用NCR多签执行门禁关闭。 |
| G15 | 质量事件完整维护与通用生命周期 | 部分支持 | P1 | 已有受限创建、Pending资料补齐/正式提交、文字/标准扩展资料修改、开启、分派和条件关闭。 | 既有草稿分类修改无核实写入路径；任意自定义EventData、复杂检查表/明细和通用对象生命周期尚未完整开放。 |
| G16 | 文档集维护与现场附件 | 部分支持 | P2 | 支持Spec文档关联查询及受限正式下载。 | 文档/文档集专用维护与AttachDocument/DetachDocument现场附件尚无工具；不能把下载当作附件维护。 |
| G17 | 标签打印与补打 | 未接入 | P2 | 已有容器和对象身份查询。 | 无标签打印/补打专用工具；不能声称开工后自动打印已完成。 |
| G18 | 生产计时器 | 未接入 | P2 | 已有工序和容器基础状态。 | 未接入暂停任务计时、停止计时和过程计时器专项查询。 |
| G19 | 生产发运 | 未接入 | P2 | 现有容器开工、流转及追溯。 | Ship专用事务未接入；工序完成不代表已发运。 |
| G20 | 单位及全局基础资料的扩展维护 | 部分支持 | P2 | UOM已有列表/详情/新建/修改；已有部分层级、编号、产线、类型工具。 | 无UOM删除及单位换算专项闭环；其他原因/状态/组织等资料多为查询，不代表全部可维护。 |
| G21 | 事务结果自动核对与现场验收 | 验收与自动核对待补 | P1 | 已有多类不可变计划、单次提交、历史证据查询和人工最终核对。 | 多类写入尚待非空现场验收，unknown不能仅凭同值回读认领成功；尚无统一自动对账解锁。 |
| G22 | 复杂容器拆合与层级关系 | 部分支持 | P2 | 已有受限拆分、合并、装箱/拆箱计划、基础关系和数量核对。 | 多层已有子容器装箱、跨产品/工序/单位合批及复杂双数量场景未形成通用执行能力；不会隐式全部合批。 |

## 每项契约与后续验证

### G01 独立工单下发

Swagger分组：`Modeling/MfgOrders`、`Shopfloor/MfgOrderTxn`。

代码依据：[mfgorders.py](../tools/mfgorders.py)、[mfgorder_tasks.py](../tools/mfgorder_tasks.py)。

下一步：结合现场下发页面查明实际原生调用和历史证据。

### G02 吞吐量及整单报工

Swagger分组：`Shopfloor/Thruput`、`Shopfloor/MoveWithThruput`、`Query/MfgOrderInquiry`。

代码依据：[container_moves.py](../tools/container_moves.py)、[order_progress.py](../tools/order_progress.py)、[production_reporting.py](../tools/production_reporting.py)、[production_records.py](../tools/production_records.py)。

验收与限制见[生产过站与报工](production-reporting.md)及[现场验收](production-acceptance.md)。按现场实际配置扩展复杂路线验收；原生MoveOut修复单独处理，不在失败容器上自动换事务。

### G03 容器关闭与非标准移站

Swagger分组：`Shopfloor/Close`、`Shopfloor/MoveNonStd`。

代码依据：[container_moves.py](../tools/container_moves.py)、[tool_catalog.py](../core/tool_catalog.py)。

下一步：核实目标步骤、当前状态、关闭前置及回读历史。

### G04 完整物料投料模式

Swagger分组：`Shopfloor/ComponentIssue`、`Modeling/BOMs`。

代码依据：[component_issue.py](../tools/component_issue.py)、[component_issue_plans.py](../tools/component_issue_plans.py)、[component_issue_payload.py](../tools/component_issue_payload.py)。

下一步：分模式补齐来源/批次/库存/替代关系及历史核对。

### G05 退料、替换与分配物料

Swagger分组：`Shopfloor/ComponentRemove`、`Shopfloor/ComponentReplace`、`Shopfloor/ComponentDistribute`。

代码依据：[tool_catalog.py](../core/tool_catalog.py)、[component_issue.py](../tools/component_issue.py)。

下一步：核对原投料追溯、退料目的地、替换原因及数量余额。

### G06 BOM维护

Swagger分组：`Modeling/BOMs`、`Modeling/ResourceBOMs`。

代码依据：[boms.py](../tools/boms.py)、[bom_modeling.py](../tools/bom_modeling.py)、[tool_catalog.py](../core/tool_catalog.py)、[现场验收脚本](../scripts/bom_acceptance.py)。

2026-11-09完成标准BOM维护现场验收，见[第2部分说明](bom-maintenance.md)。集合PATCH只创建空版本，工具显式复制源明细和支持配置；源存在未支持复制的非空字段则阻断。unknown不重放。

### G07 设备主数据与资源生产事务

Swagger分组：`Modeling/Resources`、`Modeling/ResourceGroups`、`Shopfloor/ResourceActivation`、`Shopfloor/ResourceSetup`、`Shopfloor/ResourceSetupTransition`、`Shopfloor/ResourceThruput`、`Shopfloor/CollectResourceData`。

代码依据：[资源操作](../tools/resource_operations.py)、[资源计划与核实](../tools/resource_execution.py)、[验收脚本](../scripts/resource_acceptance.py)。

2026-11-09核心五项已完成独立现场验收，详见[第3部分说明](resource-maintenance.md)。分组资源采集执行门禁关闭；unknown不重放。

### G08 设备保养及维修闭环

Swagger分组：`Modeling/MaintenanceReqs`、`Shopfloor/CompleteMaintenance`、`Query/GetMaintenanceStatuses`。

代码依据：[resources.py](../tools/resources.py)、[tool_catalog.py](../core/tool_catalog.py)。

下一步：核实保养要求、状态与完成后历史。

### G09 容器数量损失的复杂场景

Swagger分组：`Shopfloor/ChangeQty`、`Shopfloor/PartScrap`。

代码依据：[quality_quantity_loss.py](../tools/quality_quantity_loss.py)、[production_basics.py](../tools/production_basics.py)。

2026-11-09六笔独立原生事务及完整范围核实已完成，工厂载具扩展通过原生WCF维护接口配置。详见[第4部分当前说明](quantity-loss-complex.md)。Batch保持原生拒绝，不能循环扣量替代。

### G10 多成员抽样批报废

Swagger分组：`Shopfloor/ExecuteSamplingLot`、`Shopfloor/SamplingLotTxn`、`Modeling/ScrapReasons`、`Modeling/LossReasons`。

代码依据：[quality_lot_rework.py](../tools/quality_lot_rework.py)、[quality_quantity_loss.py](../tools/quality_quantity_loss.py)、[quality_lot_execution.py](../tools/quality_lot_execution.py)。

2026-11-09独立正负验收完成，正常报废使用原生事务400000000001041b；冻结成员拒绝未观察到部分扣量/清理/历史变更，未据此宣称所有故障可回滚。详见[第5部分完成记录](lot-scrap-completion.md)。

### G11 高级抽样检验组合

第6部分已完成5笔隔离计数扣量及累计的原生父子历史验收，独立关联事件入口和精确原生拒绝取证已接入。最后1个Event因当前账号无Create Production Event权限而未创建，等待管理员开通后继续；不能宣称全部现场完成。

详见[第6部分完成与待验收记录](inspection-combinations-completion.md)。全检转换、测量组合、批自动处置、检验内自动事件保持原范围。

### G12 现场SPC引擎及自动处置

Swagger分组：`Shopfloor/InlineSPCTxn`、`Shopfloor/SPCTxn`、`Shopfloor/RecordSPCViolation`、`Shopfloor/AddSPCAnnotation`、`Modeling/SPCRules`、`Modeling/SPCControls`。

代码依据：[quality_spc.py](../tools/quality_spc.py)、[quality_spc_violations.py](../tools/quality_spc_violations.py)、[quality_spc_annotations.py](../tools/quality_spc_annotations.py)。

最新范围见[C6非空采集与计数图](c6-spc-nonempty-counts.md)。下一步：补齐原生签名要求返回契约，验收正式登记；再核实引擎规则、控制限与通知/处置配置。

### G13 日期委托与连续转委托

Swagger分组：`Shopfloor/DelegateTask`、`Shopfloor/DelegateTasks`、`Query/DelegateDateInquiry`、`Query/DelegateTaskInquiry`。

代码依据：[quality_approval_delegation.py](../tools/quality_approval_delegation.py)、[quality_approval_decisions.py](../tools/quality_approval_decisions.py)。

下一步：区分任务转派与日期授权，核验委托链、周期及实际签署人。

### G14 通用多签与协签

Swagger分组：`Shopfloor/SignatureApproval`、`Shopfloor/SignApproval`、`Modeling/ESigRequirements`、`Modeling/ESigCosignReasons`、`Shopfloor/NCRUpdate`。

代码依据：[quality_native_signatures.py](../tools/quality_native_signatures.py)、[quality_signatures.py](../tools/quality_signatures.py)、[quality_approval_decisions.py](../tools/quality_approval_decisions.py)。

下一步：取得现场具体签名捕获及主签署/协签映射契约，再验收真实安全页面链路。

### G15 质量事件完整维护与通用生命周期

Swagger分组：`Shopfloor/UpdateEvent`、`Shopfloor/UpdateEventData`、`Shopfloor/UpdateEventChecklist`、`Shopfloor/UpdateEventDetails`、`Shopfloor/OpenQualityObject`、`Shopfloor/CloseQualityObject`。

代码依据：[quality_event_drafts.py](../tools/quality_event_drafts.py)、[quality_event_data.py](../tools/quality_event_data.py)、[quality_event_update.py](../tools/quality_event_update.py)、[quality_event_closure.py](../tools/quality_event_closure.py)。

下一步：分类字段须核实独立原生写入；复杂类型逐个建适配与状态验收。

### G16 文档集维护与现场附件

Swagger分组：`Modeling/Documents`、`Modeling/DocumentSets`、`Shopfloor/AttachDocument`、`Shopfloor/DetachDocument`。

代码依据：[spec_documents.py](../tools/spec_documents.py)、[document_files.py](../tools/document_files.py)。

下一步：核实文件存储、访问权限、附件历史及文档版本。

### G17 标签打印与补打

Swagger分组：`Shopfloor/PrintContainerLabel`、`Shopfloor/ReprintContainerLabel`、`Modeling/PrinterLabelDefinitions`。

代码依据：[tool_catalog.py](../core/tool_catalog.py)。

下一步：核实打印机、模板版本、补打原因和实际打印反馈。

### G18 生产计时器

Swagger分组：`Shopfloor/PauseTaskTimer`、`Shopfloor/StopTimer`、`Modeling/ProcessTimers`、`Query/ProcessTimerInquiry`。

代码依据：[tool_catalog.py](../core/tool_catalog.py)。

下一步：核实计时对象、状态和时间区间，不将页面耗时当作生产工时。

### G19 生产发运

Swagger分组：`Shopfloor/Ship`、`Modeling/ShipmentDestinations`。

代码依据：[tool_catalog.py](../core/tool_catalog.py)。

下一步：明确收发业务、目的地、数量、状态和发运历史。

### G20 单位及全局基础资料的扩展维护

Swagger分组：`Modeling/UOMs`、`Modeling/HoldReasons`、`Modeling/LossReasons`、`Modeling/OrderStatuses`。

代码依据：[uoms.py](../tools/uoms.py)、[quality.py](../tools/quality.py)、[production_basics.py](../tools/production_basics.py)。

下一步：按真实业务需求逐项补齐资料维护；换算能力另查具体契约，不能从单位名称推导。

### G21 事务结果自动核对与现场验收

Swagger分组：`Shopfloor/CollectData`、`Shopfloor/ComponentIssue`、`Shopfloor/ExecuteMfgOrdertask`。

代码依据：[collection_reconciliation.py](../tools/collection_reconciliation.py)、[component_issue_receipts.py](../tools/component_issue_receipts.py)、[mfgorder_task_plans.py](../tools/mfgorder_task_plans.py)。

下一步：为每类请求建立可靠事务关联与最终证据，再开放自动核对。

### G22 复杂容器拆合与层级关系

Swagger分组：`Shopfloor/Split`、`Shopfloor/Combine`、`Shopfloor/Associate`、`Shopfloor/Disassociate`。

代码依据：[container_transfers.py](../tools/container_transfers.py)、[container_transfer_plans.py](../tools/container_transfer_plans.py)、[container_split_plan.py](../tools/container_split_plan.py)。

下一步：按层级、主/第二数量和参与方范围分别验收，不扩大已确认计划。

## 对原能力介绍的修正

- 生产容器报废不能统称“未提供”：基础单容器已有受限数量损失/全量模式；复杂容器及抽样批报废仍受限。PartScrap是资源零件相关事务。
- 质量对象开启/关闭不能统称“未提供”：基础Event开启及条件关闭、CAPA关闭、NCR关闭已有入口；通用对象及复杂组合并未完整开放。
- 电子签名不是全部未支持：已有单人质量签名与条件审批；通用NCR多签/协签门禁仍关闭。
- UOM列表、详情、新建和修改已接入；维护单位名称不代表换算关系可用。
- “所有写入均需确认”已不准确：确认遵循当前对话的标准/自动模式和执行层策略；所需选择、缺失参数及用户明确要求先确认仍需等待。
- Swagger存在、工具已接入、仅预览、执行开放和现场已验收分别陈述，不将回读同值直接当作未知请求成功。

## 与历史资料的关系

[旧覆盖审查](mcp-tool-coverage-review.md)、[旧生产API盘点](production-api-capability-audit.md)保留为历史证据；其中未接入结论不能直接当作当前状态。当前缺口以本文及运行时注册目录共同核对；本表也不是未来版本能力承诺。
