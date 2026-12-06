# 核心能力缺口与支持边界

核查时间：2026-11-01T11:38:39.466069+08:00（Asia/Shanghai）。

本次仅 GET 现场 Swagger 目录和契约，没有执行业务事务或 execute=false 预览。以当前 MCP 注册清单和代码限制人工对照；Swagger HTTP 200 仅说明接口定义可读，不证明业务许可或现场效果。

2026-11-09补充：父子层级与跟踪载具数量损失已完成六笔独立现场验收。双单位叶容器扩展的写入待验收，真实 Batch 受 MES 原生限制。见[当前实现及验收](quantity-loss-complex.md)。

2026-12-05 按当前 MCP 注册和实现复核全表。模式1–5投料的新增范围、文件上传与指定过程计时器停止已接入，新增写入仍待现场验收。

## 范围与证据

核心生产/质量/建模能力的人工审阅清单；不是所有Swagger端点的全量覆盖率。

Modeling 586 个分组、Shopfloor 249 个分组、Query 61 个分组；针对核心缺口核对 76 份契约，76 份可读。目录分组数含基类、维护服务和重复路由，不是业务功能数，不能据此计算覆盖率。

- [机器可读盘点及契约证据](core-capability-gaps.json)：保留目录分组、HTTP状态、相对地址、方法、请求schema字段/只读字段和响应摘要哈希。
- `python scripts/audit_core_capability_gaps.py`：重新读取现场Swagger并更新本文及JSON；支持状态和优先级仍须随实现人工复核。
- P1：生产/质量闭环优先候选；P2：扩展能力候选。优先级为本次建议，未自动排期。

## 最近复核

2026-12-06 更新用户跟进的13项能力。已通过限定现场验收的范围和仅完成开发、离线验证的扩展均见缺口总表。

验证实例注册了 395 个 MCP 工具。现场验收状态见缺口总表。

- **G04 完整物料投料模式**。模式1全量退料后可补投。模式1–4支持来源与替代料组合，模式5支持替代料与部分量或首次完整双单位组合。
- **G05 退料、替换与分配物料**。按原凭证准备模式1–5单单位退料与替换，支持追踪来源及已投替代料。ComponentDistribute 支持首次完整需求的一源2–8目标计划、单次提交和逐目标历史核实。
- **G13 日期委托与连续转委托**。支持按员工查询原生日期委托、单条转派、受限连续转委托及签批、同组织多对象批量转派和委托原因配置维护。
- **G15 质量事件完整维护与通用生命周期**。支持受限创建、Pending资料补齐/正式提交、逻辑删除、开启、分派和条件关闭。新增指定模板版本的检查表首次挂接、已保存检查表的关闭核验，以及标准EventData召回编号和RMA编号维护。
- **G16 文档集维护与现场附件**。支持上传回执丢失后的身份和文件哈希核验。固定版本容器附件已完成非空离线挂接和移除验证。
- **G18 生产计时器**。可按计时器 ID 停止 Spec 或明确任务启动的过程计时器，并查询任务冻结、签名、培训和并行暂停限制。
- **G20 单位及全局基础资料的扩展维护**。UOM 支持核查 16 类直接引用，已有引用或查询不完整时拦截删除。换算查询区分无记录和多条记录。

## Modeling 配置能力清单

本表按 24 个场景列出 152 类配置。
新建、更新和删除使用目录工具。写入前可通过 `get_catalog_contract` 核对现场契约。
详情默认使用 `get_catalog_item`，表中标明已有专用查询入口的场景。现场验收以最后一列及对应业务记录为准。

| 场景 | 目录实体 | 已接入能力 | 现场验证与边界 |
|---|---|---|---|
| 现场及合规配置 | `PhysicalPositions`、`Sites`、`Teams`、`Terminals`、`NotificationTargets`、`EMailNotifications`、`RegulatoryAgencies`、`RegulatoryReportTypes`、`MasterDataCatalogs` | 目录工具维护现场位置、站点、班组、终端界面配置、通知目标与邮件配置、监管报告映射与时限，以及主数据目录的变更流程控制标志。 | 9 类均通过现场列表、计数和建模契约检查。监管机构、法规报告类型有详情样本，其余 7 类现场为空。站点口令使用服务端别名。配置写入、通知发送及监管报告提交的实际效果需分别验收。 |
| 查询、追溯与报表配置 | `UserQueries`、`UserQueryGroups`、`OnlineQuerySetups`、`WhereUsedConfigs`、`HistoryViews`、`ReportTemplates`、`ReportMappingConfigs` | 目录工具查询和维护查询参数、查询组、反查明细、历史视图主线与显示字段、报表模板及映射。报表模板支持升版和设为当前版本。 | 7 类均通过现场列表和计数检查，用户查询、在线查询、历史视图和报表映射有详情样本。配置写入待现场验收。写入查询文本使用单条只读 SELECT，运行已保存查询使用 execute_user_query。报表模板维护文件元数据，文件上传待验证。 |
| 培训与状态字典 | `TrainingRecordStatuses`、`OrderStatuses`、`MfgOrderTaskStatuses` | 目录工具查询、新建、修改和删除状态定义，支持培训状态权限和工单任务完成、失败标志。 | 字典写入待现场验收。TrainingRecordMaint 和 DelegationTaskMaint 可核对维护契约。培训记录写入及日期委托创建、改期、撤销仍需核实原生事件和业务校验。 |
| 设备与称重状态配置 | `ResStatusCodeGroups`、`ResStatusReasonGroups`、`ScaleStatusCodes`、`ScaleStatusReasons`、`ReturnedEquipmentActions` | 目录工具维护状态码和原因组、称重状态码及原因、退回设备动作定义。可展开组成员、子组及继承成员，并按明确的状态子类型核对引用。 | 配置写入待现场验收。单设备直接保养关联沿用 ResourceActivation。AssignedMaintReqMaint、ResourceMaintReqMaint 和 MaintClassMaintReqMaint 可核对契约，维护类及设备组级联语义待验证。 |
| 容器组与现场策略 | `ContainerGroups`、`DynamicNumberingRules`、`SmartScanRules` | 目录工具维护容器组、动态编号和扫描规则，可展开组成员、子组、排除项和扫描模式。 | 配置写入待现场验收。修改已有动态编号保留运行计数。 |
| 自动冻结要求与质量原因 | `ContainerAutoHoldReqs`、`HoldReasons`、`LossReasons`、`LossReasonGroups` | 通过现有质量参考工具查询，通过目录工具维护自动冻结匹配条件及冻结、损失原因和损失原因组。配置写入待现场验收。 详情入口为 `get_quality_reference_details`。 | 验收状态见对应业务记录。 |
| 普通编号规则 | `NumberingRules` | 现有编号工具查询，目录工具维护。新建显式指定初值，修改已有规则保留运行计数。 详情入口为 `get_numbering_rule`。 | 配置写入待现场验收。 |
| 生产与物料原因及分组 | `IssueConditions`、`IssueReasons`、`IssueDifferenceReasons`、`RemovalReasons`、`ReplaceReasons`、`ScrapReasons`、`QtyAdjustReasons`、`PauseReasons`、`ReprintReasons`、`ShippingReasons`、`QtyAdjustReasonGroups`、`PauseReasonGroups`、`ShippingReasonGroups` | 目录工具维护生产原因及数量调整、暂停、发运原因组。生产原因列表沿用 list_production_reasons，配置写入待现场验收。 | 验收状态见对应业务记录。 |
| 原生 SPC 图定义 | `SPCChartDefs` | 图定义使用现有质量参考工具查询，目录工具维护图及四类参数明细。隔离测试图仍使用专用入口。 详情入口为 `get_quality_reference_details`。 | 正式配置写入待现场验收，控制限实际采用情况由原生引擎结果核实。 |
| 原生 SPC 图类型、规则、查询与连接 | `SPCChartTypes`、`SPCRules`、`SPCQueries`、`SPCConnections` | 目录工具查询和维护图类型参数、规则违例成员、查询参数和计算连接。连接口令使用服务端别名。 | 连接目录现场为空，正式写入及引擎运行待验收。SPCControls 列表和计数返回 MES 2424886，写入契约未核实图绑定或控制限生效语义。 |
| 变更管理与变更包配置 | `ChangeMgtApplications`、`ChangeMgtSpecs`、`ChangeMgtWorkflows`、`CollaboratorTemplates`、`PackageCreationTemplates`、`PackageTypes`、`ChangePackagePriorities`、`ChangePackageReasons`、`ChangeStatusReasons` | 目录工具支持 9 类配置的列表、详情、创建、修改和删除。应用可展开通知及提醒，规范可展开角色和规则映射，工作流可展开步骤和路径，模板可展开协作者及目标系统。变更规范和工作流支持升版和设置当前版本。 | 配置写入待现场验收。实际变更包审批仍需核实独立事务契约。 |
| 质量字典 | `Classifications`、`SubClassifications`、`PriorityLevels`、`Dispositions`、`QualityResolutionCodes`、`NCRFailureCodes`、`NCRCauseCodes`、`NCRResolutionCodes`、`NCRFailureTypes`、`FailureModes`、`FailureSeverities`、`FailureActionTypes` | 质量参考工具提供列表及详情，目录工具提供字段契约、新建、修改和删除。配置写入待现场验收。 详情入口为 `get_quality_reference_details`。 | 验收状态见对应业务记录。 |
| 质量代码分组与流程模板 | `NCRFailureCodeGroups`、`NCRCauseCodeGroups`、`NCRResolutionCodeGroups`、`FailureModeGroups`、`FailureActionTypeGroups`、`PlanTemplates`、`PhaseTemplates`、`ActivityTemplateInvestigations`、`PlanTemplateDispositions`、`PhaseTemplateDispositions` | 目录工具独立查询和维护分组、计划、阶段、调查及处置模板。支持继承分组、流程明细、审批定义、检查表、规则和调查失效映射中对应实体的字段。 | 配置写入待现场验收。ProcessObjectTemplates 基类型列表及计数受 MES 2424886 阻塞，维护使用具体模板实体。 |
| 审批模板与决策清单 | `ApprovalSheetTemplates`、`ApprovalDecisionLists` | 通过目录工具维护审批模板、审批条目、决策清单及决策项。查询可展开定义明细，已有明细支持按行增删改。 | 现场 Swagger、列表和计数可读，当前两个目录均为空，写入及非空明细待现场验收。审批分派和签批使用现有审批事务及其校验。 |
| 业务流程与规则 | `BusinessProcessSpecs`、`BusinessProcessWorkflows`、`ActivitySpecs`、`ActivityWorkflows`、`BusinessRules`、`BusinessRuleHandlers`、`ScheduledBusinessRules`、`Actions`、`ActionRules`、`ActionCategories`、`SwitchingRules` | 通过目录工具独立查询、创建、修改和删除 11 类定义，展开流程步骤、规则数据、动作和切换明细。业务流程、活动和切换规则中的版本化对象可升版或设为当前版本。 | 现场已核对 Swagger 和只读列表。业务流程规格和工作流的原生维护需 MES 授权，配置写入待现场验收。规则运行和调度状态由 MES 管理。 |
| 工艺与作业指导 | `ElectronicProcedures`、`TaskLists`、`MfgOrderProcedures`、`MfgOrderTaskLists` | 维护作业指导、任务清单、前置任务和固定版本引用，支持明细增量及升版。 | 验收状态见对应业务记录。 |
| 排程路线与工序配置 | `SchedulingRoutes`、`ERPRoutes`、`BillOfProcesses`、`ProductionProcesses` | 维护排程和 ERP 路线、路线步骤、工序覆盖项及生产过程定义。 | ProductionProcesses 列表和计数受 MES 错误 2424886 阻塞，按 ID 读取也受权限限制。 |
| 换型与设备保养 | `Setups`、`SetupAccesses`、`MaintenanceClasses`、`MaintenanceReasons`、`DateReqs`、`RecurringDateReqs`、`ThruputReqs` | 维护换型、保养类别与原因、日期／周期／吞吐保养要求及检查表。 | 验收状态见对应业务记录。 |
| 载具、工装与称重 | `Carriers`、`CarrierFamilies`、`CarrierGroups`、`CarrierStatusCodes`、`CarrierStatusReasons`、`Tools`、`ToolPlans`、`ToolGroups`、`ToolFamilies`、`Scales`、`ScaleGroups`、`ScaleFamilies` | 维护资源族、组成员、载具状态原因、工装计划及称重单位与范围。 | 验收状态见对应业务记录。 |
| 质量模板 | `ChecklistTemplates`、`ResponseSets`、`ProcessModelTemplates`、`ActivityTemplates`、`TriageSpecs` | 维护检查表、响应选项、流程和活动规则，以及分流配置。 | 分流自动路由、CAR 要求、流程指派和嵌套审批表写入尚未接入。 |
| 人员、权限与电子签名 | `Employees`、`EmployeeGroups`、`Roles`、`RolePermissionses`、`ESigRequirements`、`ESigRoleGroups`、`ESigMeanings` | 维护员工角色、组成员、权限、签名要求、协签角色及签名含义。 | RolePermissionses 按 ID 读取受 MES 权限错误 13369354 阻塞，更新和删除待有权限的账号验收。 |
| 订单、发运与标签 | `SalesOrders`、`Customers`、`Vendors`、`OrderTypes`、`Owners`、`ShipmentDestinations`、`ShipmentDestinationGrps`、`PrinterLabelDefinitions`、`PrintQueues` | 维护销售订单、客户联系人、供应商物料、发运目的地及标签与打印队列配置。 | 验收状态见对应业务记录。 |
| 培训与现场基础配置 | `TrainingReqGroups`、`ShopFloorSettingses`、`StartReasons`、`ReleaseReasons` | 维护培训要求组与继承成员、现场默认路线与层级、开工及释放原因。 | 员工培训记录可查询，写入尚未接入。 |
| 维修工单建模 | `JobOrders`、`JobModels`、`JobStages`、`JobControls`、`JobCauseCodes`、`JobSymptomCodes` | 维护维修工单、模型阶段与转换、设备和技术员清单、原因码及现象码。 | JobControls 列表和计数返回 2424886，按 ID 读取返回 13369354。现场开单、派工、计时和完工事务尚未接入。 |

## 本次 Swagger 扩展

以下 Modeling 对象可使用 `list_catalog_items`、`get_catalog_item`、`create_catalog_item`、`update_catalog_item` 和 `delete_catalog_item`，按现场契约维护。版本化对象也可使用 `revise_catalog_item`。新增写入待现场验收。

| 领域 | 目录实体 |
|---|---|
| 过程计时建模 | `ProcessTimers`、`ProcessTimerTypes` |
| 配方 | `MasterRecipes`、`Recipes`、`RecipeLists` |
| 派工和维修字典 | `DispatchRules`、`JobRepairCodes` |
| 培训 | `TrainingRequirements`、`TrainingPlans` |

站点创建和口令轮换通过 `password_secret` 传入别名。服务端以 `CAMSTAR_SITE_PASSWORD_<别名>` 读取口令，并通过验证证书的 Modeling HTTPS 提交。使用内部签发证书的部署可通过 `CAMSTAR_SITE_CA_FILE` 指定信任链。

`Terminals` 可展开 `UIPortalProfile`，终端工作站与门户首页引用由 MES 原生校验。`RegulatoryAgencies` 通过 `RegulatoryReportMap` 维护报告类型、报表映射和提交天数。`MasterDataCatalogs` 通过 `MasterDataCatalogDtl` 维护目录明细及变更流程控制标志。通知目标与邮件通知按持久化类型分别定位，通过目录工具保存通知定义。

先用 `get_catalog_contract` 查看当前部署的字段和明细。查询定义按实际持久化类型定位，写入查询文本时使用单条只读 SELECT。运行已保存的 User Query 使用 `execute_user_query`。查询组可维护成员和子组，`include_details` 可查看继承后的 `ResolvedEntries`。

历史视图可维护主线和多条明细，`uiFields` 按显示顺序提交完整数组。报表模板可升版或设为当前版本，文件数据上传需单独验证。报表映射的 `reportTemplate` 和 `reportMappingConfigFile` 使用原生字符串。

`get_employee_training_records` 按员工和固定培训要求版本查询记录。状态字典 `TrainingRecordStatuses`、`OrderStatuses`、`MfgOrderTaskStatuses` 通过目录工具独立维护。培训状态权限现场选择值为 Allow=1、Disallow=2、AllowWithESig=3。

`TrainingRecordMaint` 可用 `get_catalog_contract` 核对。集合 `PerformEvent` 只声明 `event`，按键版本另接收 `data`，`AdvancedPerformEvent` 声明前后数据与两步事件。现场契约列出培训人、员工角色、签名要求及到期日处理事件。当前持久培训记录无样本，实际保存次序、签名与状态权限仍待验收。

`RemoteReceive` 仍缺发送端容器快照及接收对账证据。`EmptyMaterialContainer` 的服务明细在部署 Swagger 中同时标为必填和只读，需核实原生明细生成。`PLMApprovePackage` 仍缺 PLM 包、审批决定和签名的现场关联证据。

## 当前缺口总表

共 22 项核心能力。每行标明已验收或已接入的场景，后续扩展和待验收项列在最后一栏。

| 编号 | 核心能力 | 状态 | 优先级 | 已有能力 | 尚缺范围 |
|---|---|---|---|---|---|
| G01 | 独立工单下发 | 业务契约待确认 | P1 | 已有工单建模维护、开工和过程任务。 | 尚未确认带业务校验的独立下发事务；orderStatus/releaseDate字段维护不能当作下发。 |
| G02 | 吞吐量及整单报工 | 已实现并限定验收 | P1 | 第1部分六项已实现并完成独立现场闭环验收：部分吞吐、明确分步进出站、原生工单进度、两种不良处置及声明良品关联、MES人工分钟落账与自动历时分别统计、原生过站触发整单生产完成。19个独立测试对象保留证据。 | 原生复合MoveOut仍有服务端Transaction Details错误；当前采用明确分步MoveIn/Thruput/MoveStd。复杂父子容器、返工、签名及必填采集路线不属于本次验收范围。TaskTime不是本方案人工分钟的存储字段。 |
| G03 | 容器关闭与非标准移站 | 已接入，现场写入待验收 | P1 | 支持原生关闭和指定固定目标的非标准移站。已接入完整层级、跟踪载具，以及保留当前活动的独立容器的受限预检、计划和历史核对。 | 扩展写入待现场验收。关闭载具跟踪根前须先解除装载与跟踪。活动推进及层级与活动的组合场景尚未开放。 |
| G04 | 完整物料投料模式 | 模式2基础场景已现场验收 | P1 | 模式2单来源首次完整投料已现场验收，已核对来源扣减、目标发料和原生历史。模式1支持完整单件序列及全退后补投。模式2–4支持批量容器、批号、库存点及部分量补投。模式1–4可追溯来源并使用允许的替代料，模式5支持替代料部分量或首次完整双单位投料。 | 扩展写入待现场验收。来源模式的双单位投料及双单位部分量仍未开放。外部库存须由现场系统核对。 |
| G05 | 退料、替换与分配物料 | 已接入，现场写入待验收 | P1 | 支持按原凭证准备模式1–5单单位退料与替换，关联原料、来源或已投替代料。模式2支持一源向2–8个目标分配，可单次提交及逐目标核对历史。 | 扩展写入待隔离样本验收。指定退回库位、双数量退换，以及已投料或部分需求的多目标分配仍未开放。 |
| G06 | BOM维护 | 已实现并限定验收 | P1 | 标准BOM基础维护、明细维护、复制升版、产品关联和版本比较已完成2026-11-09限定验收。目录工具已接入资源BOM，标准BOM可配置固定版本幻影引用并准备整份删除，产品可维护替代料表。 | 资源BOM、幻影BOM、整份删除和替代料表的扩展写入仍待现场验收。既有工单及容器物料清单批量迁移未接入。 |
| G07 | 设备主数据与资源生产事务 | 已实现并限定验收 | P1 | 第3部分五项核心能力已于2026-11-09完成独立现场验收：设备主数据创建/修改，日期维护要求启停，设置与模型Down-Up-Down转换，明确主副数量/单位吞吐，普通设备采集实际落账；提供状态、事务及吞吐/采集明细查询。 | 分组资源采集在本环境返回成功但未保存样本，执行门禁关闭；父子设备级联、零件/HV、删除、已有设备状态模型迁移及维修任务执行不在本轮范围。周期日期/吞吐维护触发规则未验收。 |
| G08 | 设备保养及维修闭环 | 已接入，现场写入待验收 | P2 | 支持维修工单和模型等资料维护。独立设备的维修开单、派工、接单、启停计时及完工已接入原生计划。简单保养完成可预检并核对历史。 | 维修及保养完成待现场写入验收。保养请求、带附加要求的保养和多阶段或多技术员维修仍未接入。维修控制目录查询受权限及服务端错误限制。 |
| G09 | 容器数量损失的复杂场景 | 父子层级与跟踪载具场景已现场验收 | P1 | 子容器部分/全量损失、父子树全量级联、最后子容器和跟踪载具脱离已完成六笔限定现场验收。已接入无载具层级叶容器的双单位部分扣量及逐层核对。 | 当前无符合条件的双单位子容器样本，新路径待现场验收。真实 Batch 受原生限制，完整范围最多8个。父级部分分摊及双单位载具、全量和生产量调整仍未开放。 |
| G10 | 多成员抽样批报废 | 已实现并限定验收 | P1 | 第5部分于2026-11-09完成独立正负现场验收：两成员原生整批报废、2/3 EACH归零关闭、原批成员归属及批级任务保留、成员采样任务清理、唯一原生父子历史和最终效果结案；冻结第二成员时旧计划提交前阻断，原生报废拒绝前后完整证据未变，测试冻结已释放。 | 限完整1..20个Active、无冻结/返工/层级/载具/第二单位的基础成员及MES拒收超阈值证据；不覆盖复杂签名、全检组合或所有故障原子性。HTTP错误/超时仍unknown，不凭错误码或无历史自动解锁。 |
| G11 | 高级抽样检验组合 | 计数扣量及累计已现场验收 | P1 | 计数扣量、跨次累计和多原因组合已有5笔现场验收。已接入失败转全检、测量扣量核对、按明确结果准备整批处置，以及独立关联事件计划和防重。 | 全检转换、测量组合和整批处置新流程待现场验收。关联事件创建的正向验收曾被 MES 权限拒绝。检验内自动创建事件及无需确认的整批处置未开放。 |
| G12 | 现场SPC引擎及自动处置 | 趋势与本地 I-MR 已验证，原生引擎待接通 | P1 | 原始 MES 参数趋势和本地 I-MR 已通过问答到页面的端到端验证。已实现本地 Xbar-R、p/np/c/u 分析，提供原生图、规则、查询及连接配置维护，并可诊断参数、控制限候选和注释签名回显。 | 现场连接表为空，原生引擎、编译规则和实际生效控制限待验证。注释缺签名要求回显，正式登记受阻。自动处置、派生及区内结果未开放。 |
| G13 | 日期委托与连续转委托 | 委托查询与条目转派已接入 | P2 | 支持按员工查询原生日期委托、当前审批条目转派和受限连续转委托、同组织2–5个独立对象批量转派、受委托人签批及委托原因维护。 | 日期委托创建、改期和撤销仍缺已核实的维护事件及适用范围。即时转派扩展和原因维护待现场写入验收。 |
| G14 | 通用多签与协签 | 执行门禁关闭 | P1 | 已有单人质量签名页面及严格条件审批；NCR通用多签有条件接入代码。 | 保存的标准REST契约尚缺已验证的ESigPasswordCapture/原生认证映射，通用NCR多签执行门禁关闭。 |
| G15 | 质量事件完整维护与通用生命周期 | 已接入创建、提交、分派和条件关闭 | P1 | 支持受限创建、Pending 补齐、正式提交和逻辑删除，以及开启、分派和条件关闭。可首次挂接指定版本检查表、核对已保存检查表后关闭，并维护标准扩展资料及召回/RMA编号。 | 草稿分类缺已核实的写入路径，自定义 EventData 缺现场类型和映射。现有检查表响应、复杂事件明细和通用生命周期仍受原生契约限制。新增写入待现场验收。 |
| G16 | 文档集维护与现场附件 | 文档维护已接入，现场上传受阻 | P2 | 支持 Spec 文档关联、文档与文档集维护、上传、下载及回执丢失后的文档身份和 SHA256 核验。固定版本容器附件的挂接与移除已通过非空离线往返测试。 | 当前 MES 上传返回 HTTP 400 通用错误，未取得上传成功证据。旧环境曾报告上传目录缺失，当前根因待查。附件挂接和移除仍待非空现场验收。 |
| G17 | 标签打印与补打 | 已接入，现场写入待验收 | P2 | 可按固定版本标签与指定队列准备打印，按原打印历史准备补打，并核对MES原生记录。 | 现场写入与打印机实际出纸待验收。 |
| G18 | 生产计时器 | 建模与指定计时器停止已接入 | P2 | 支持过程计时建模、当前计时和任务要求诊断。可按 ID 停止 Spec 或任务启动的过程计时器，也可准备暂停唯一运行的任务计时器。 | 当前 MES 未查到运行计时器或暂停历史，写入待验收。并行暂停和涉及签名/培训要求的暂停仍受限。 |
| G19 | 生产发运 | 已接入，现场写入待验收 | P2 | 已接入生产完成的独立活动容器全量发运、单次提交和原生历史核对。 | 全量发运待现场写入验收。部分发运及复杂容器场景未开放。 |
| G20 | 计量单位维护与换算 | 单位维护已接入，换算写入待核实 | P2 | UOM已有列表、详情、新建、修改、按身份删除及方向换算查询。扩展检查覆盖16类直接引用，现场已验证被引用单位在删除前会被拦截。 | 当前换算表为空，因子算法、舍入及配置写入仍待核实。未覆盖的引用由 MES 最终校验，无引用单位的实际删除待现场验收。 |
| G21 | 事务结果自动核对与现场验收 | 已接入，现场验收待补 | P1 | 可用 reconcile_transaction_batch 批量核对生产、物料、采集、资源、BOM 和采集定义的原计划，每份计划沿用各自的原生证据规则。 | 其他事务仍沿用各自的对账或人工终结入口。多类写入尚待非空现场验收。证据不足的 unknown 计划继续保留占用。 |
| G22 | 复杂容器拆合与层级关系 | 拆合与装拆箱已接入，多层扩展待验收 | P2 | 支持受限拆分、合批和装拆箱。整棵已有子树可装箱，限同工艺步骤、同单位、最多8个活动容器，可逐项核对各层关系和双数量。 | 多层装箱及双数量汇总待现场验收。原生合批要求同产品、同工序和同层级。跨单位合批及其他复杂双数量事务仍未开放。 |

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

适用边界和核对流程见[生产现场验收说明](production-acceptance.md#独立关闭与非标准移站)。扩展场景仍须用隔离样本验证写入及关联对象回读。

### G04 完整物料投料模式

Swagger分组：`Shopfloor/ComponentIssue`、`Modeling/BOMs`。

代码依据：[component_issue.py](../tools/component_issue.py)、[component_issue_plans.py](../tools/component_issue_plans.py)、[component_issue_payload.py](../tools/component_issue_payload.py)。

模式1–5 的适用范围与参数见[共用单次投料计划](component-issue-shared-plans.md)。新增追踪模式及部分量、补投、双单位扩展仍待现场写入验收。

### G05 退料、替换与分配物料

Swagger分组：`Shopfloor/ComponentRemove`、`Shopfloor/ComponentReplace`、`Shopfloor/ComponentDistribute`。

代码依据：[tool_catalog.py](../core/tool_catalog.py)、[component_issue.py](../tools/component_issue.py)。

使用隔离样本验收追踪替换和分配，核对原投料追溯、新来源、退回去向及每个目标的原生事务归因。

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

代码依据：[resources.py](../tools/resources.py)、[resource_operations.py](../tools/resource_operations.py)。

适用范围及待验收项见[设备资源维护说明](resource-maintenance.md#保养完成与维修事务)。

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

详见[第6部分完成与待验收记录](inspection-combinations-completion.md)，其中保留了现场验收、关联事件权限和新组合的适用边界。

### G12 现场SPC引擎及自动处置

Swagger分组：`Shopfloor/InlineSPCTxn`、`Shopfloor/SPCTxn`、`Shopfloor/RecordSPCViolation`、`Shopfloor/AddSPCAnnotation`、`Modeling/SPCRules`、`Modeling/SPCControls`。

代码依据：[quality_spc.py](../tools/quality_spc.py)、[quality_spc_violations.py](../tools/quality_spc_violations.py)、[quality_spc_annotations.py](../tools/quality_spc_annotations.py)。

最新范围见[C6非空采集与计数图](c6-spc-nonempty-counts.md)。下一步：补齐原生签名要求返回契约，验收正式登记；再核实引擎规则、控制限与通知/处置配置。

### G13 日期委托与连续转委托

Swagger 分组包括 `Shopfloor/DelegateTask`、`Shopfloor/DelegateTasks`、`Query/DelegateDateInquiry`、`Query/DelegateTaskInquiry`、`Modeling/DelegationTaskMaint`、`Modeling/DelegationReasonCodes`。

核实 DelegationTaskMaint 的保存与未来任务删除事件、ChangeManagement 应用范围，以及实际审批分配效果。逐目标验收 DelegateTasks 原生历史。 见[审批转派与日期委托](quality-approval-delegation.md)。

### G14 通用多签与协签

Swagger分组：`Shopfloor/SignatureApproval`、`Shopfloor/SignApproval`、`Modeling/ESigRequirements`、`Modeling/ESigCosignReasons`、`Shopfloor/NCRUpdate`。

代码依据：[quality_native_signatures.py](../tools/quality_native_signatures.py)、[quality_signatures.py](../tools/quality_signatures.py)、[quality_approval_decisions.py](../tools/quality_approval_decisions.py)。

下一步：取得现场具体签名捕获及主签署/协签映射契约，再验收真实安全页面链路。

### G15 质量事件完整维护与通用生命周期

Swagger分组：`Shopfloor/UpdateEvent`、`Shopfloor/UpdateEventData`、`Shopfloor/UpdateEventChecklist`、`Shopfloor/UpdateEventDetails`、`Shopfloor/OpenQualityObject`、`Shopfloor/CloseQualityObject`、`Shopfloor/AssignChecklistToEvent`、`Shopfloor/DeleteQualityObject`。

代码依据：[quality_event_actions.py](../tools/quality_event_actions.py)、[quality_event_drafts.py](../tools/quality_event_drafts.py)、[quality_event_data.py](../tools/quality_event_data.py)、[quality_event_update.py](../tools/quality_event_update.py)、[quality_event_closure.py](../tools/quality_event_closure.py)。

验证现场新挂接、已保存检查表关闭及Pending逻辑删除的原生历史。核实分类持久映射、检查表执行字段及实际自定义类型。

### G16 文档集维护与现场附件

Swagger分组：`Modeling/Documents`、`Modeling/DocumentSets`、`Shopfloor/AttachDocument`、`Shopfloor/DetachDocument`。

代码依据：[spec_documents.py](../tools/spec_documents.py)、[document_files.py](../tools/document_files.py)、[catalog_modeling.py](../tools/catalog_modeling.py)。

`get_container_auxiliary_history(kind="current_attachments")` 读取原生有效附件。使用 `prepare_container_auxiliary_action` 的 `attach_document` 或 `detach_document` 动作准备固定版本文档事务，提交后同时核对原生事务和当前附件清单。

`verify_document_upload` 从原上传日志读取预期文件哈希，并按固定版本读取 MES 文档和实际下载内容。现场结果及当前实施边界见[作业指导书与文档关联开发记录](spec-documents-development.md)。

### G17 标签打印与补打

Swagger分组：`Shopfloor/PrintContainerLabel`、`Shopfloor/ReprintContainerLabel`、`Modeling/PrinterLabelDefinitions`。

代码依据：[container_auxiliary.py](../tools/container_auxiliary.py)。

现场 `$metadata` 将两个容器标签服务各自的 `LabelCount` 标记为必填，Swagger 同时标为只读。兼容处理仅匹配这两个原生字段的服务、类型和字段标识。实际打印、补打和出纸待现场验收。

### G18 生产计时器

Swagger分组：`Shopfloor/PauseTaskTimer`、`Shopfloor/StopTimer`、`Modeling/ProcessTimers`、`Query/ProcessTimerInquiry`。

代码依据：[container_auxiliary.py](../tools/container_auxiliary.py)。

`get_container_auxiliary_history(kind="timers", include_active_timers=true, include_timer_readiness=true)` 可读取容器当前计时器及任务配置，列出已知的冻结、签名、培训和并行暂停限制。

`stop_timer` 按原生计时器 ID 停止。若由任务启动，须同时提供对应任务 ID，并通过任务和计时阈值的配置校验。原生请求仅发送停止计时所需的字段。

`pause_task_timer` 继续支持唯一运行中的任务计时器，须明确计时器、任务和暂停原因。当前部署的接口公开任务引用，未公开计时器 ID。2026-12-06 现场只读查询未返回运行计时器或暂停历史，所有写入结论仍待现场样本。

### G19 生产发运

Swagger分组：`Shopfloor/Ship`、`Modeling/ShipmentDestinations`。

代码依据：[container_auxiliary.py](../tools/container_auxiliary.py)、[production_verification.py](../tools/production_verification.py)。

现场验收范围为独立活动容器全量发运，按原生主历史、发运目的地和数量核对。

### G20 单位及全局基础资料的扩展维护

Swagger分组：`Modeling/UOMs`、`Modeling/HoldReasons`、`Modeling/LossReasons`、`Modeling/OrderStatuses`。

代码依据：[uoms.py](../tools/uoms.py)、[quality.py](../tools/quality.py)、[production_basics.py](../tools/production_basics.py)。

`get_uom(include_usage=true, usage_scope="extended")` 可核查容器、工单、换算表、产品、BOM／物料清单、配方、采集及抽样数据点、设备与保养要求等 16 类直接引用。删除会检查扩展范围。找到引用、部分来源读取失败或单位版本变化都会阻止提交，MES 仍负责最终引用校验。

2026-12-06 现场只读核对 16 类来源均可查询，样本单位在采集点存在引用。原生换算表为零记录，Modeling 元数据未公开独立换算实体集。方向查询区分无记录、单条和多条记录，因子与舍入只返回原值。

### G21 事务结果自动核对与现场验收

Swagger分组：`Shopfloor/CollectData`、`Shopfloor/ComponentIssue`、`Shopfloor/ExecuteMfgOrdertask`。

代码依据：[collection_reconciliation.py](../tools/collection_reconciliation.py)、[component_issue_receipts.py](../tools/component_issue_receipts.py)、[mfgorder_task_plans.py](../tools/mfgorder_task_plans.py)。

下一步：为每类请求建立可靠事务关联与最终证据，再开放自动核对。

### G22 复杂容器拆合与层级关系

Swagger分组：`Shopfloor/Split`、`Shopfloor/Combine`、`Shopfloor/Associate`、`Shopfloor/Disassociate`。

代码依据：[container_transfers.py](../tools/container_transfers.py)、[container_transfer_plans.py](../tools/container_transfer_plans.py)、[container_split_plan.py](../tools/container_split_plan.py)。

`prepare_container_association(allow_nested_children=true)` 准备整棵活动子树的装箱计划。计划记录所有参与容器、当前关系和主/第二数量，执行前重新读取固定范围。MES 请求只包含需要挂到新父容器的明确子树根。使用 `reconcile_container_transfer_plan` 核对原有子关系、直属子数量和双数量，事务归因仍须查原生历史。

合批原生校验要求同产品、同工序及同层级。明确请求空后关闭时，主数量归零后仍剩第二数量会被拦截。2026-12-06 的当前环境未查询到活动多层样本，新增范围待隔离样本现场写入验收。

## 对原能力介绍的修正

- 生产容器报废不能统称“未提供”：基础单容器已有受限数量损失/全量模式；复杂容器及抽样批报废仍受限。PartScrap是资源零件相关事务。
- 质量对象开启/关闭不能统称“未提供”：基础Event开启及条件关闭、CAPA关闭、NCR关闭已有入口；通用对象及复杂组合并未完整开放。
- 电子签名不是全部未支持：已有单人质量签名与条件审批；通用NCR多签/协签门禁仍关闭。
- UOM列表、详情、新建和修改已接入；维护单位名称不代表换算关系可用。
- “所有写入均需确认”已不准确：确认遵循当前对话的标准/自动模式和执行层策略；所需选择、缺失参数及用户明确要求先确认仍需等待。
- Swagger存在、工具已接入、仅预览、执行开放和现场已验收分别陈述，不将回读同值直接当作未知请求成功。

## 与历史资料的关系

[旧覆盖审查](mcp-tool-coverage-review.md)、[旧生产API盘点](production-api-capability-audit.md)保留为历史证据；其中未接入结论不能直接当作当前状态。当前缺口以本文及运行时注册目录共同核对；本表也不是未来版本能力承诺。
