# Modeling MCP 开发计划

按依赖顺序接入现场 Modeling Swagger 中已确认的业务对象。普通主数据沿用现有目录工具。需要独立权限、签名或持久化语义的动作单独核对原生契约。

| 顺序 | 开发范围 | 验收重点 |
|---|---|---|
| 1 | `ElectronicProcedures`、`TaskLists`、`MfgOrderProcedures`、`MfgOrderTaskLists` | 固定版本和明细维护，确认 Spec 与工单任务能识别对应配置 |
| 2 | 换型及保养配置 `Setups`、`SetupAccesses`、维护类别、原因及日期/周期/吞吐维护要求 | 版本、触发规则、设备引用和依赖回读 |
| 3 | 载具、工装及称重主数据 | 对象与组、状态原因、计划和量具配置的引用关系 |
| 4 | 发运目的地、打印队列和标签定义 | 目的地和队列引用、标签版本及配置回读 |
| 5 | 排程路线、ERP 路线、工序清单和生产过程 | 路线版本、步骤关联及发布边界 |
| 6 | 质量模板、人员角色、电子签名、培训和现场基础配置 | 权限、签名配置、现有引用保护及明细回读 |
| 7 | 订单、客户、供应商及其参考资料 | 主数据关系与现有工单、发运入口的兼容性 |

每阶段先核对现场 Swagger，再验证 MCP 注册、参数、写入请求和结果回读。真实 MES 写入另用明确的现场样本验收。

## 七阶段 MCP 接入范围

七个阶段共覆盖 52 类 Modeling 实体，复用目录的查询、创建、更新和删除入口。可升版的对象使用版本入口。管理目录列表提供名称和实例 ID，详情可按字段查阅配置。`ReleaseReasons` 保留现有生产原因列表，目录工具提供详情及维护。

| 阶段 | 已接入的范围 |
|---|---|
| 1 | `ElectronicProcedures`、`TaskLists`、`MfgOrderProcedures`、`MfgOrderTaskLists`。支持读取基本及变体明细，按固定版本校验作业指导与任务清单的引用。`update_spec` 支持绑定作业指导，`update_mfgorder` 支持绑定工单生产前和生产后作业指导。 |
| 2 | `Setups`、`SetupAccesses`、`MaintenanceClasses`、`MaintenanceReasons`、`DateReqs`、`RecurringDateReqs`、`ThruputReqs` 独立维护。保养要求支持检查表和通知对象增量、字段校验、关联解析与回读。 |
| 3 | `Carriers`、`CarrierFamilies`、`CarrierGroups`、`CarrierStatusCodes`、`CarrierStatusReasons`、`Tools`、`ToolPlans`、`ToolGroups`、`ToolFamilies`、`Scales`、`ScaleGroups`、`ScaleFamilies` 独立维护，支持组成员、层级、载具状态原因、工装计划及称重范围的核对与回读。 |
| 4 | `ShipmentDestinations`、`ShipmentDestinationGrps`、`PrinterLabelDefinitions`、`PrintQueues` 独立维护，支持工厂位置校验、组成员和标签字段增量，以及打印输出配置。 |
| 5 | `SchedulingRoutes`、`ERPRoutes`、`BillOfProcesses`、`ProductionProcesses` 共用独立目录维护和升版入口。已接入明细增量、引用校验和实例回读。生产过程仍受现场查询错误及原生维护权限限制。 |
| 6 | `ChecklistTemplates`、`ResponseSets`、`ProcessModelTemplates`、`ActivityTemplates`、`TriageSpecs`、`TrainingReqGroups`、`StartReasons`、`ReleaseReasons` 的目录维护。质量模板支持检查表、响应、流程规则与分流明细的引用校验、增量提交和回读。`Employees`、`EmployeeGroups`、`Roles`、`RolePermissionses`、`ESigRequirements`、`ESigRoleGroups`、`ESigMeanings` 和 `ShopFloorSettingses` 可独立建档、查询、修改和删除。 |
| 7 | `SalesOrders`、`Customers`、`Vendors`、`OrderTypes`、`Owners` 独立维护。支持销售订单容器关联、客户联系人、供应商物料和发料条件的明细读取与增量提交。 |

现场 52 份契约已核对。各阶段复用现有目录工具。提交已开放的集合变更后，工具尝试展开实际实例上的对应集合，并标明分页是否完整。现场接口返回空列表的对象仍需非空样本验证，真实 MES 写入、复杂引用和事务联动均需现场验收。

管理类对象按实际实例 ID、当前名称和冻结/锁定状态定位，单次写入后回读字段。集合写入回读标明分页完整性，逐项变更及生效结果仍待现场验收。口令、令牌、外部连接和身份提供方配置不经过目录表单。

当前 MES 账号对 `RolePermissionses` 的按 ID 详情请求返回权限错误 13369354。目录表单继续使用调用方的 MES 权限，权限配置写入需在有该原生服务权限的环境验收。两类电子签名集合当前查询无可见样本。

### 作业指导和任务清单的独立建模

| 目录实体 | 基本明细 | 固定版本引用 |
|---|---|---|
| `ElectronicProcedures` | `eProcedureDetails` | `TaskLists` |
| `MfgOrderProcedures` | `eProcedureDetails` | `MfgOrderTaskLists` |
| `TaskLists` | `tasks` | 同类 `prerequisiteTaskList` |
| `MfgOrderTaskLists` | `tasks` | 同类 `prerequisiteTaskList` |

四类实体使用 `list_catalog_items`、`get_catalog_item`、`count_catalog_items` 和 `request_catalog_selection_values` 查询，使用 `create_catalog_item`、`update_catalog_item`、`revise_catalog_item` 和 `delete_catalog_item` 维护。按名称查询明细时传入版本，或直接传实例 ID。修改、升版和删除先核对原 ID、名称和版本。

创建时传 `name`、`revision`、`executionMode` 和基本明细集合。单条作业指导明细填写 `sequence` 和固定版本 `taskList`。新增任务填写 `name`、`sequence`、`taskType` 和 `minIterations`，字段含义通过 `get_catalog_contract` 查阅。局部修改使用 `tasks-Expanded` 或 `eProcedureDetails-Expanded`，修改或删除已有行须提供行键或索引。用 `detail_fields` 可读取 `EProcedureVariantDetails` 或 `VariantTasks`。现有原生变体引用可按现场契约维护，变体定义创建仍待确认独立契约。

现场 Swagger 已核对四类实体的目录、详情、计数、选择值、创建、更新、升版和删除路由。只读查询接受明细展开，但当前账号看不到可用于写入验收的现有样本。

### 排程路线、ERP 路线、工序清单与生产过程

| 目录实体 | 写入明细 | 读取明细 |
|---|---|---|
| `SchedulingRoutes`、`ERPRoutes` | `routeSteps` 或 `routeSteps-Expanded`。新增步骤须有唯一名称，`sequence` 保留字符串格式。可关联已解析的 Product。 | `RouteSteps` |
| `BillOfProcesses` | `billOfProcessOverrides` 或 `billOfProcessOverrides-Expanded`。新增覆盖项须提供名称与 Spec 引用。作业指导、换型、文档和资源组引用按各自目录查询。 | `BillOfProcessOverrides` |
| `ProductionProcesses` | `eProcedureDetails` 或 `eProcedureDetails-Expanded`。每条明细提供序号和任务清单引用，也可维护原生变体引用。 | `EProcedureDetails` |

每类对象都通过 `get_catalog_contract` 查现场路径与写入契约，用 `list_catalog_items`、`get_catalog_item` 和 `count_catalog_items` 读取。使用 `create_catalog_item`、`update_catalog_item`、`revise_catalog_item` 和 `delete_catalog_item` 维护。版本化关联可传固定版本或明确使用 `useROR=true`，工具会按相应语义查询引用。更新或升版后回读原实例或目标版本。确认回执与核对业务字段分别记录。

当前账号能查询排程路线、ERP 路线与工序清单，三者均未返回可见实例。生产过程列表和计数返回 2424886，MES 对 `ProductionProcessBase.Name` 拒绝查询。按 ID 的原生维护读取另返回 13369354。没有找到可用的同实体读取路由，名称查重失败时不会继续提交创建或升版。写入尚未在现场 MES 验收。

### 设备保养与换型配置

| 目录实体 | 配置范围 |
|---|---|
| `Setups` | 标准换型时间、人工工时、资源组和文档集。 |
| `SetupAccesses`、`MaintenanceClasses`、`MaintenanceReasons` | 各自独立的命名定义，可创建、查询、修改和删除。换型访问定义可按名称通过现有产品类型或产线维护入口关联。 |
| `DateReqs` | 维护原因、计划时间、提醒期与容差期。计划时间使用带时区的 ISO 8601 日期时间。 |
| `RecurringDateReqs` | 周期模式、频率、起止日期和时区。更新一个端点时，用现有值检查日期顺序。 |
| `ThruputReqs` | 主次吞吐数量与单位、预警数量及容差数量。单位按原生 UOM 目录解析。 |

用 `get_catalog_contract` 查现场字段，通过现有目录工具创建、查询、更新或删除。`Setups` 和三类保养要求支持 `revise_catalog_item`。日期、周期与吞吐要求可通过 `checklist-Expanded` 增删改检查表，并可维护到期、预警与逾期通知对象。资源 BOM、采集定义、维护原因、员工组和通知引用均按对应目录解析。检查表完工人、完工时间和完工备注由设备保养完工事务记录。

当前账号已读到换型定义、维护原因及日期保养实例，并回读了日期保养检查表及通知集合。其余类型本次只读探测无可见样本。设备激活、实际换型、提醒触发和保养完成仍须用设备事务取证，本轮没有提交现场写入。

### 载具、工装与称重建模

| 目录实体 | 维护范围 |
|---|---|
| `Carriers`、`Tools`、`Scales` | 资源族、工厂、维护类别、工装计划等配置及父子资源关系。称重设备同时校验单位、工作范围及小数位配置。 |
| `CarrierFamilies`、`ToolFamilies`、`ScaleFamilies` | 分类定义和原生状态模型、通知组、界面偏好引用。 |
| `CarrierGroups`、`ToolGroups`、`ScaleGroups` | 直接成员、子组和默认对象类型配置，支持集合增量。新增子组前检查是否会把原组纳入自身的层级。 |
| `CarrierStatusCodes`、`CarrierStatusReasons` | 状态定义和允许的原因关联。载具专用原因引用可明确传入 `cdoTypeName: CarrierStatusReason`，通用原因按 `ResourceStatusReasons` 解析。 |
| `ToolPlans` | 文档集、计划项、工装或工装族及工装组引用，校验最少和最多需求。 |

查询用 `list_catalog_items`、`get_catalog_item`、`count_catalog_items`。维护用 `create_catalog_item`、`update_catalog_item` 和 `delete_catalog_item`。这十二类对象在现场契约中按名称管理。组成员、父子资源及状态原因是原生结构集合，查询用 `detail_fields`，写入局部调整可使用对应的 `-Expanded` 字段。工装计划用 `Details` 读取，用 `details-Expanded` 提交明细变更。

现场可读取载具及载具状态码实例，其余对象本轮只读查询无可见样本。真实配置写入、载具现场流转及称重应用效果仍待现场验收。

### 质量模板与分流配置

| 目录实体 | 独立维护范围 |
|---|---|
| `ChecklistTemplates` | 条目文字、必填设置、响应控制及响应集引用。使用 `checklistEntries-Expanded` 提交条目增量。 |
| `ResponseSets` | 响应标签与响应值。支持 `responses-Expanded`。 |
| `ProcessModelTemplates` | 流程明细、组织、负责人角色及开始和完成规则。支持现场 EDM 声明的活动、阶段、计划和流程明细类型及其规则。 |
| `ActivityTemplates` | 活动配置、内嵌检查表、数据采集定义和执行规则。 |
| `TriageSpecs` | 分流目标类别、责任人、角色、检查表模板和业务规则。同一提交的目标类别不能重复。 |

使用现有目录工具查询、新建、更新和删除，`ChecklistTemplates` 和 `ProcessModelTemplates` 另支持升版和切换当前版本。用 `get_catalog_contract(schema_name="ProcessObjectChanges")` 查看可用明细类型。规则字段使用原生名称 `onStartRules`、`onCompleteRules`、`onExecuteRules`。组织和分流业务规则使用普通集合读取，活动内的 `Checklist` 可展开其条目。

现场写入契约未开放分流明细的 `AutoRoute`、`CARRequired` 和 `ProcessModel`，流程嵌套审批表的写入也未接入。五类目录查询成功但当前账号未查到可见实例。本轮验证了请求体与只读接口，逐项保存和事件执行效果仍需现场样本验收。

### 人员、权限与电子签名配置

| 目录实体 | 独立维护范围 |
|---|---|
| `Employees` | 基本信息、登录与建模开关、主组织、培训计划、签名角色组、员工角色明细。 |
| `EmployeeGroups` | 员工成员、同类子组和默认对象类型。 |
| `Roles` | 角色类型、员工成员、组织范围及权限明细。 |
| `RolePermissionses` | 独立权限定义及权限方式、对象标识和模式集合。 |
| `ESigRequirements` | 签名含义、签名角色、协签角色、签名数量和验证方式。 |
| `ESigRoleGroups` | 角色成员、同类子组和默认对象类型。 |
| `ESigMeanings` | 独立维护签名含义定义。 |

继续使用现有目录的创建、读取、修改和删除工具。已有行增量可使用行键或索引，工具先读取完整的原集合并核对目标，再提交一次。响应中的 `field_checks` 和 `collection_checks` 分别记录字段和集合最终状态。权限明细内嵌模式增量可提交，但读回验证依赖现场返回的结构。口令和令牌不通过目录表单传输。

当前账号可以读取员工角色、角色成员、角色权限和员工组成员。`RolePermissionses` 的按 ID 读取返回 MES 权限错误 13369354，修改和删除仍待有权限的账号验证。三类电子签名定义当前未查到可见样本。本轮只做契约和只读验收，未提交真实权限变更或签名事务。

### 订单、发运与标签主数据

| 目录实体 | 独立维护范围 |
|---|---|
| `SalesOrders` | 产品版本、主次数量及单位、容器引用。容器使用持久实例 ID 核对，关联明细使用 `containers-Expanded`。 |
| `Customers` | 客户资料与联系人。新增或切换主要联系人时核对原集合。 |
| `Vendors` | 供应商物料、采购提前期、最低采购量及成本。 |
| `OrderTypes`、`Owners` | 订单类型、发料条件及所有者定义。 |
| `ShipmentDestinations`、`ShipmentDestinationGrps` | 客户、工厂位置、远程站点、发运状态配置与目的地组成员。位置从指定工厂的 `Locations` 匹配，子组变更检查循环。 |
| `PrinterLabelDefinitions`、`PrintQueues` | 标签模板路径、分隔符、标签表达式、打印队列编码和文件输出设置。 |

九类对象通过现有目录工具查询、新建、更新、删除。标签定义另通过 `revise_catalog_item` 升版或切换当前版本。实际发运、打印与补打沿用既有事务。

现场目录查询可读取订单类型及所有者实例，另外七类本次未查到可见样本。请求体按现场 Swagger 校验，真实配置写入、发运和打印效果仍待现场验收。

### 培训与现场基础配置

| 目录实体 | 独立维护范围 |
|---|---|
| `TrainingReqGroups` | 培训要求、子组和默认对象类型。培训要求按指定版本或显式 `useROR=true` 解析，增加子组时检查循环。 |
| `ShopFloorSettingses` | 默认工艺路线、容器层级、所有者、产品类型、开工原因、发料差异原因、默认日志类型组和日志名称表达式。 |
| `StartReasons`、`ReleaseReasons` | 独立维护命名原因、描述和备注。 |

查询和维护复用目录工具。培训要求组可用 `detail_fields` 查看直接成员 `Entries`、子组 `Groups`、默认对象类型 `DefaultForObjectTypes` 及继承后的 `ResolvedEntries`。现场设置详情只返回已开放的配置字段，写入前解析各关联对象。释放原因列表沿用 `list_production_reasons(kind="release")`，目录工具提供详情、计数和写入。

现场已读取现场设置、开工原因和释放原因实例，当前账号未查到培训组样本。本轮按现场 Swagger 校验请求体，只读确认现有默认引用，未提交任何 MES 写入。培训记录、实际开工和释放通过各自的业务入口办理。

### 维修工单建模

| 目录实体 | 独立维护范围 |
|---|---|
| `JobOrders` | 维修模型、设备清单、技术员名单及顺序。增量可用 `details-Expanded` 和 `technicians-Expanded`。 |
| `JobModels` | 阶段、阶段转换及其表达式、检查表、采集定义、文档集，以及阶段完工和原因码要求。 |
| `JobStages`、`JobCauseCodes`、`JobSymptomCodes` | 独立维护命名定义、描述与备注。 |
| `JobControls` | 目录入口已接入。列表和计数返回 MES 错误 2424886，按 ID 查询返回权限错误 13369354。 |

六类按名称管理，共用目录查询、创建、更新、删除和现场契约入口。`JobModels` 的 `Details` 展开阶段检查表和转换项，`JobOrders` 可同时展开 `Details` 和 `Technicians`。设备、员工、阶段和采集定义按各自目录核对。

现场 `JobCreate`、`JobAssign`、`JobProgress`、计时及完工属于 Shopfloor 事务，本节覆盖 Modeling 资料维护。当前账号无可见的维修工单、模型、阶段、原因码和现象码样本。
