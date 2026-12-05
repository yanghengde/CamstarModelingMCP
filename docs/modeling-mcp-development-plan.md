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

## 阶段 1–7 开发进度

七个阶段共覆盖 52 类 Modeling 实体。43 类复用现有查询、选择值和写入入口，可升版的对象使用版本入口。其余 9 类新增描述和备注维护，列表提供名称及实例 ID，详情可展开描述和备注。`ReleaseReasons` 保留现有生产原因列表，目录工具提供详情及维护。

| 阶段 | 已接入的范围 |
|---|---|
| 1 | `ElectronicProcedures`、`TaskLists`、`MfgOrderProcedures`、`MfgOrderTaskLists`。可展开明细，按固定版本校验作业指导与任务清单的引用。 |
| 2 | `Setups`、`MaintenanceClasses`、`MaintenanceReasons`、`DateReqs`、`RecurringDateReqs`、`ThruputReqs`。`SetupAccesses` 支持创建未绑定定义及维护描述与备注。 |
| 3 | `Carriers`、`CarrierFamilies`、`CarrierGroups`、`CarrierStatusCodes`、`CarrierStatusReasons`、`Tools`、`ToolPlans`、`ToolGroups`、`ToolFamilies`、`Scales`、`ScaleGroups`、`ScaleFamilies`。 |
| 4 | `ShipmentDestinations`、`ShipmentDestinationGrps`、`PrinterLabelDefinitions`、`PrintQueues`。 |
| 5 | `SchedulingRoutes`、`ERPRoutes`、`BillOfProcesses`、`ProductionProcesses`。 |
| 6 | `ChecklistTemplates`、`ResponseSets`、`ProcessModelTemplates`、`ActivityTemplates`、`TriageSpecs`、`TrainingReqGroups`、`StartReasons`、`ReleaseReasons` 的目录维护。`Employees`、`EmployeeGroups`、`Roles`、`RolePermissionses`、`ESigRequirements`、`ESigRoleGroups`、`ESigMeanings` 和 `ShopFloorSettingses` 支持描述与备注维护。`ESigMeanings` 也支持创建未绑定定义。 |
| 7 | `SalesOrders`、`Customers`、`Vendors`、`OrderTypes`、`Owners`。 |

现场 52 份契约已核对。建模请求通过契约校验，真实写入、复杂引用和明细增量、权限改动、现场事务联动仍待验收或单独封装。现有载具、工单、质量和发运事务继续使用各自的业务入口。

管理类对象按实际实例 ID、当前名称和冻结/锁定状态定位，单次写入后回读原字段。成员与权限授予、登录配置、签名规则、系统连接参数及管理对象删除仍待专用事务和现场验收。
