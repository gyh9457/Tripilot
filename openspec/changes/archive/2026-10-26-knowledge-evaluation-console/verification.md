> 提交证据范围见[提交整理与归档说明](../../../../docs/operations/acceptance/xiamen-rag/README.md)。下文历史轮次中未精选的报告、临时脚本和日志仅在本地保留，不是新checkout的运行依赖。

# 本地执行验证（2026-10-20）

## 验证结果

- 后端全量：956 passed、1 skipped、144 warnings。使用任务专属PostgreSQL 16/pgvector 0.8.2与Redis，无开发数据改动。
- 前端全量：316 passed（36 files）；TypeScript、Webpack生产构建通过；lint 0 errors、7条既有warnings。
- 部署脚本：60 tests通过。初次沙箱禁止loopback TLS端口绑定，允许本地端口后复跑通过。
- 新增评测CLI、仓库、应用比较、路由/schema及实际索引清单代码Ruff/Basedpyright无错误；没有宣称全部既有代码类型检查通过。
- OpenSpec校验、git diff --check通过。
- 追加聊天模型/embedding协议元数据后，相关27项评测与比较测试再次通过。
- 实际执行开发集contract enabled/disabled比较，20次运行完成、完整性门禁通过；报告已发布到backend/var/knowledge-evals（忽略入Git）。
  run_id: `3061cd33-1b4d-4d0c-9896-e4a0209cfba4`。这是执行完整性验证，不是语义准确率。

## 关键回归

默认拒绝/登录UUID白名单、普通用户不可读取或复核、UUID路径越界、审核人由服务端确定、严格布尔输入、并发多行复核保留、原始报告不可变。
CLI在执行前拒绝不兼容质量参数/缺失基线；门禁失败仍归档并退出2；未运行/null不补造分数。
比较检查双方案例身份、重复项、执行状态、有效指标覆盖及固定元数据；实际数据库索引版本在运行前后采集，不稳定/缺失清单不可用于回退判断。
前端用户切换隐藏旧报告；未授权不请求报告列表；筛选覆盖真实runner的execution_error/hit_at_k/recall_at_k字段。

## 交付边界

本轮没有运行新的付费评测、没有修改main工作区.env、没有提交或部署。页面读取已有报告和保存人工复核，不能直接启动服务调用。
运行镜像的Dockerfile、构建上下文和报告持久卷已接入；完整镜像检查在下载运行依赖时耗时过长，已中止，未声称镜像构建或容器内端到端验证通过。前端生产构建通过不受此影响。
真实语义质量阈值、保留集及人工逐事实验收仍需单独进行。报告仓储适用于单机持久卷；每行保留最近复核，不等于多节点任务系统或不可篡改审核历史。

运行与授权配置见 `docs/operations/knowledge-evaluation-console.md`。

## 2026-10-21 容器验收

真实执行 `docker build -t tripilot-console-acceptance:20261021 backend` 成功，使用仓库现有Dockerfile，没有替换基础镜像或跳过依赖安装。
验收镜像标识为 `sha256:cda58f592132237455275f5e59f18925ef8305ba99675d7140a94055676fd0ca`。
该记录补完此前中止的镜像检查，不改变2026-10-20记录的历史事实。

- 使用新建的Docker internal网络、独立PostgreSQL/pgvector、Redis及命名报告卷，全部使用临时验收配置；未读取或修改main `.env`、开发数据库或开发报告。
- 在实际运行镜像中执行完整空库迁移并创建两个临时用户，使用真实密码登录API获取cookie；没有替换认证依赖。
- 镜像内执行 `python -m evals.travel_knowledge.run --mode contract --split dev --knowledge compare --require-complete --publish`，20例执行完成，完整性门禁通过，报告UUID为 `05114b12-8c9c-400b-b42a-79b49a5daf30`。
- 通过容器内真实HTTP验证：无登录读取报告401、普通用户读取/写复核403、白名单用户读取列表/20例详情及保存复核200，审核人为实际登录用户。
- 删除并重建API容器，继续挂载相同报告卷；再次读取的原始报告与复核记录完全一致。
- 卷目录属主为 `10001:10001`，运行镜像中的非root用户能够发布报告和保存复核。
- 无真实模型/embedding/地图调用；验收运行阶段internal网络隔离外网。首轮宿主发布端口就绪未通过，最终使用容器内真实HTTP完成同一API验收；宿主浏览器访问由页面验收单独覆盖。
- 本次创建的容器、网络、报告卷和专用镜像标签已清理。脱敏结果为 `output/playwright/console-container-acceptance.json`，构建日志为 `output/playwright/console-container-build.log`。

结论：任务2.4所需的镜像构建、容器内契约评测、认证API读写及容器重建持久化验证通过。该结果不代表真实RAG语义质量达标。

## 2026-10-21 页面验收

使用隔离的PostgreSQL/Redis、临时账号与独立生产Webpack前端，Playwright CLI驱动真实Chromium浏览器；没有使用认证替身或修改main `.env`。原有开发前端与开发数据库保持运行且未修改。

- 白名单管理员通过真实登录进入控制台，报告列表、逐例问题、证据原文、未知分数展示正常，设置菜单显示评测入口。
- 三行验收数据包含成功、not_run和execution_error；失败筛选准确显示后两行，不把未运行当作通过。
- 选择不同配置/不完整基线后，页面显示不可直接判断优劣及详细原因。
- 保存引用支持=true、规则满足=false及备注，刷新并重新打开报告后判断和备注保持不变，审核人为真实登录用户UUID。
- 从设置菜单退出，旧报告清除；同一浏览器随后登录普通用户，再访问控制台显示无权限，未显示旧报告内容或ID。
- 该普通用户通过共享浏览器cookie请求真实报告读取/复核写入API，均返回403。
- 验收数据明确标为synthetic_acceptance_fixture，仅验证工具功能，未调用真实模型、embedding或地图服务。

初始临时开发前端发生热更新干扰，最终改用独立目录的生产Webpack构建后完成上述验收；没有为此修改产品代码。截图已目视检查。
脱敏证据位于 `output/playwright/console-acceptance-20261021/browser-acceptance.json`，截图为同目录 `admin-report.png`、`ordinary-user-denied.png`。本地运行证据与浏览器会话目录不进入Git。

结论：任务2.3与2.4均通过，knowledge-evaluation-console全部任务完成，可以进入归档流程；本次没有执行归档、Git提交或生产部署。厦门RAG真实质量基线与人工语义验收继续由关联change负责。


## 2026-10-26 归档收尾

用户明确授权“归档 change，分类提交”。本change已通过OpenSpec archive合并至正式spec并移入本目录；历史未归档/未提交文字保留当时状态。归档保持小规模试运行及既有证据边界，不新增质量声明。过程产物仍本地保留，不纳入提交。


## 本轮归档及分类提交核验

用户授权归档及分类提交后：

- 两个change均通过archive命令更新正式规范并移入2026-10-26归档目录，任务全部完成。
- RAG产品提交的独立暂存快照执行226项针对性测试通过，确认不依赖后续控制台模块。
- 评测工具提交执行223项后端测试、20项前端测试通过；未重复全量回归、未付费调用。
- 正式规范常规校验27/27通过；两份新规范严格校验通过。全量严格模式仍拒绝25份旧规范的既有SHALL/MUST警告；与归档前比无新增WARNING/ERROR，当前ERROR为0。另有长段文本INFO提示，不影响归档。
- 原始精选报告及归档哈希继续保留；本地过程压缩包不进入Git。当前分支保留，不推送、不合并、不删除worktree。
