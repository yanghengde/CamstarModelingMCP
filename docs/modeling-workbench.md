# 建模工具台

入口：重启应用后从左侧“建模工具台”进入 `/modeling`。沿用现有工作台配色，提供桌面和窄屏布局。新增 Web 接口只读取业务数据或保存本地预览计划，不直接执行 Camstar 写入。

## 六项功能

| 功能 | 本轮提供 | 范围 |
|---|---|---|
| 路线可视化 | 名称/版本查 Workflow 或 Product；显示步骤、普通路径、可解析的返工目标、展开的子流程；点击节点查看 Spec、Operation 及高级配置 | 条件表达式不求值；不能解析的高级目标保留在节点证据中，不伪造连接 |
| 完整性检查 | 引用解析、普通路径目标检查、普通路径下不可达步骤、入口和循环提示、Spec/Operation 引用一致性 | 未返回数据记为未知；合法返工环不直接认定为错误 |
| 版本比较与路线模板 | Product 返回字段比较；Workflow 具名步骤/Gates 差异；线性路线模板复制到新名称/版本；预览中新增、删除、重排、修改步骤并重新校验 | 不支持完整 Product 克隆；模板不复制所有对象属性，复杂分支/返工/子流程/调度配置会阻止复制。不同版本比较为非事务读取 |
| Excel/CSV 映射向导 | 工作表、表头行选择；字段映射建议和手动调整；前八行样本；全部行校验和逐行错误；展示原步骤与替换范围；恢复最近计划 | 最多 10 MB、200 行；字段自动匹配仅按名称，必须核对；编辑后来源行按新表格编号 |
| 工单现场 | 产品、计划数量、容器位置、工序分布、挂起/返工字段和最近历史；前后翻页 | 分布为当前页；完成数量、完成率、未返回状态保持未知 |
| 容器追溯 | 可点击关系图、关系证据、深度选择、关联容器继续展开、直接历史时间线及翻页 | 明确显示遍历上限和失败；未知交叉引用不递归；真实非空拆分/合并/返工验收仍待补充 |

## 预览与确认执行

路线复制与导入统一生成已有的不可变计划（环境绑定、摘要校验、一小时有效期、一次领取、预检与本地锁）。界面链接仅把计划 ID/摘要带入对话草稿，不自动发送，也不自动写入。用户发送草稿后使用现有 Agent 确认流程执行同一计划。

预览中修改步骤后旧执行链接失效，重新校验才生成新的计划。旧计划仍保持不可变，不由前端重写。执行记录新增动作关联的路线、步骤名称和动作类型，按表格行展示状态；新增请求成功不等同整条路线核对成功。超时继续标为未知，不自动重试。旧日志缺少行关联证据时明确显示“尚无该行写入证据”。

## MCP 能力

- `check_modeling_integrity`：读取 Workflow 或 Product 的完整性证据。
- `compare_modeling_versions`：比较返回范围内的版本差异。
- `preview_workflow_copy`：生成线性路线模板计划。

三者均为只读/预览能力，已加入显式工具目录和按需路由。原 `preview_workflow_import` 增加 CSV 与可选 `header_row`（零起始）支持。

## 验证

`tests/test_modeling_workbench.py` 覆盖缺失引用、不完整读取、具名步骤差异、复杂配置拒绝、目标已存在、不可变计划、Web 操作白名单、上传路径约束、CSV 表头/源行号和逐行不确定状态。

`scripts/verify_workbench_ui.cjs` 使用 Playwright 在独立预览服务上运行真实只读浏览器验收；依赖可通过 NODE_PATH 指定，浏览器默认 Edge。报告：`docs/workbench-ui-validation.json`。截图保存在忽略的 `data/workbench-preview/`。

2026-10-22 现场验证：WF-WM-900A/A 六步骤路线读取完整、当前检查未发现问题；同版本比较无差异；复制模板、步骤编辑后重新生成计划、CSV 映射预览成功；MO-100076435 首屏十个容器并成功翻至 offset=10；BOX-0001 返回一个关系节点和六条直接历史。没有执行任何业务写入。真实导入、非空多层关系、复杂路线配置以及跨系统并发冲突不在此次现场验收通过范围内。

相关回归：155 项测试、2 项子测试通过；JavaScript 语法检查和 Git diff 空白检查通过。浏览器桌面与窄屏截图已检查，现场浏览器流程无脚本异常。独立预览服务用于验证，未重启用户正在运行的主服务。

## Workflow 原生维护和复杂路线

- `get_catalog_contract(entity="Workflows", maintenance=true)` 查看 WorkflowMaint 现场请求契约。选择值、原生维护和事件分别复用 `request_catalog_selection_values`、`update_catalog_maintenance` 和 `perform_catalog_maintenance_event`。普通 Workflows 的选择值沿用 `request_workflow_selection_values`。
- `revise_catalog_item(entity="Workflows")` 从明确的源 ROR 创建后续版本，或者将既有版本设为当前记录版本。创建时显式提交新版配置，可提供完整的 `steps` 和 `gates`。线性路线模板复制仍使用 `preview_workflow_copy`。
- `prepare_workflow_route_change` 预览子流程步骤、普通或返工路径、选择器、Gates 和调度的增量变更。使用当前版本和实际 InstanceID，集合项按名称或 ID 定位。使用既有 `execute_workflow_import_plan` 确认后单次提交，再通过 `reconcile_workflow_import_plan` 核对结构。接入的写入契约和实际业务生效结果分别验收。
