# 第1部分现场验收

2026-11-08。参考D:/Deepseek/camstar/2510手册：Modeling PDF第267页的前后置规则、第605页的任务计时；Mendix Operator-Based Modules PDF第70/72页的计时与暂停、第81/82页的生产与后置过程。具体接口、持久化和时间精度以REST契约及非空原生历史核实。

## 测试数据与结果

创建19个独立对象，均为CDX-P1-20261108前缀：层级、原因/原因组、2工序、2 Spec、工作流、产品、3工单、4容器、分钟UOM和人工工时采集定义。未修改现有生产对象、原工艺或全局规则；未自动删除测试证据。

Start逐次核对真实工单/产品1版、独立层级、Owner=PRODUCTION、StartReason=NORMAL及名称无冲突。C01～C03数量6、1、1；原生MoveOut失败的C02停止，另建明确一件工单END2/C04验证整单完成，没有在C02换事务。

Container Start结果：创建4、已存在/跳过0、失败0、结果不明0。名称为CDX-P1-20261108-C01～C04，数量6、1、1、1；产品CDX-P1-20261108-P/1，层级CDX-P1-20261108-LEVEL，显式编号。C01属于REPORT工单，C02/C03属于COMPLETE，C04属于END2。C02的后续移动在MoveOut失败后未执行。

| 场景 | 已核实结果 | 原生事务 |
|---|---|---|
| 进站 | MoveIn和MoveInHistory | 4000000000010283 |
| 报工 | 加工1，吞吐数量/单位/工序一致 | 4000000000010284 |
| 完工移站 | 沿Next进入IsLastStep；close=false | 4000000000010285 |
| 人工工时 | 员工/工单/起止时间/业务编号/实际分钟1，七点落账 | 400000000001028a |
| 部分报工 | C01分别加工3、3，共6 | 400000000001028d、400000000001028f |
| 不良登记 | 不良1、检查3、缺陷2；数量保留6 | 400000000001028e |
| 报废 | LossDetails扣1，明确调整吞吐，余额5 | 4000000000010290 |
| 良品/不良 | 声明良品4、不良2，其中登记1、报废1；分别绑定原生计划 | 上述原计划与不可变台账 |
| 自动历时 | C04原生进出站3.54秒；包含1、排除0 | 4000000000010283 → 4000000000010285 |
| 整单完成 | END2原生完工1，数量比例100%，Active未完工0，应用收尾成功 | 工单00065480000000b3 |
| 防重放 | 原已用吞吐计划发送前拒绝；相同业务记录返回原记录 | 本机持久计划与台账 |

END2的ProductionCompleteDateGMT为2026-11-08T09:40:26.000，由原生过站触发，未直接写日期或状态。C04 Container ID为0004108000000118。

人工1分钟与自动3.54秒属于不同测试工单，各自验证相应口径，不相加或冒充同一生产活动。原始计划、逐次提交前日志和回读保存在本机docs/production-acceptance/，该目录不入Git。

## 修复和限制

- 新容器空计数改为读取原生QtyRemaining，不本地归零。
- ContainerInfoInquiry缺CurrentSpec时，用同一Container ID的ViewContainerStatus核实。
- TxnMap缺计算标签TxnName时，CollectData按已核实TxnToUse=2200识别。
- Query数值字符串采用严格解析，覆盖采集TxnType/DataType。
- 自动历时改为MoveHistory与唯一真实MoveInHistory配对，含相应原生组合子事务；按实际毫秒事务时间计算，避免MoveInDateGMT截秒误差。
- 新增唯一评论标记、完整原生历史归因与不可重放的history_committed终态。

原生MoveOut在C02返回13500597：Transaction Details requires input。没有重试、造零损失行、关校验、改部署或在失败容器上替换事务。已验收可用流程是明确的MoveIn → 独立Thruput/处置 → MoveStd，各步独立提交。

父子/载具、返工、签名/培训/必填采集/计时复杂路线未纳入本次现场验收。人工分钟使用CollectData，不声称TaskTime写入。整单生产完成已验证，独立工单业务关闭不是本入口的语义。

## 自动回归

主回归575项通过，随后包含新增自然语言路由检查的93项追加检查通过；两轮HTTPX真实网络尝试均为0。覆盖数量/单位、原生历史因果键、并发/重复提交、未知请求恢复、工时重复统计、移动失败限制、采集、质量扣量、工单任务、审批摘要、能力目录与Streamable HTTP。

本地服务已刷新。实际Streamable HTTP检查：307个工具，新入口均可见；未授权返回401；原有WorkBuddy配置的endpoint、streamableHttp类型及Bearer匹配。通过实际MCP入口读回原生完工比例100%、自动历时3.54秒和人工分钟已落账。连通检查未发送生产写入。
## 独立关闭与非标准移站

`prepare_production_station_transition(action="close")` 使用原生 Close。 `action="nonstandard_move"` 使用原生 MoveNonStd，须明确目标 Workflow 名称、固定版本及真实 Spec 步骤。两者共享既有执行及 `verify_production_transaction` 核实入口，执行一次后按交易标记和持久状态核对。非标准移站另核对 MoveHistory 的实际来源步骤、目标、数量和关闭标志。

本入口覆盖活动、持久进站标志为否且无父子、载具、冻结及返工状态的独立容器。容器视图用于确认身份和当前步骤，进站状态以持久 CurrentStatus.InProcess 为准。目标完成节点使用已有生产完成动作。现场写入与原生拒绝案例仍待验收。
