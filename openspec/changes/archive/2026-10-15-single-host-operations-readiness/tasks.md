## 1. Review 后固定实施边界与隔离框架

2026-10-15用户已确认开始实施：JWT按条件式规则人工处置，其余按建议执行。复选框只按实际实现与验证证据勾选。设计与取舍见 [design.md](design.md)，行为验收见 [spec.md](specs/single-host-operations-readiness/spec.md)。下文文件与命令的实现、实测状态以逐项证据为准。

- [x] 1.1 记录用户对备份频率/保留、RPO/RTO、Redis任务丢弃、JWT/旧quota处理及本地验收口径的review决定，同步design与相关spec/tasks；验证：这些取舍有明确结论且没有隐藏实现假设，确认前不动代码或配置。
- [x] 1.2 在 `scripts/verify-operations.py` 与 `backend/tests/operations_support/` 建立本轮source/restore项目、独立网络/卷、动态loopback端口、700临时目录、合成配置和资源账本，复用 `scripts/verify-deployment.py`/`backend/tests/deployment_support/` 的TLS与出站防护；验证：配置静态检查无external卷/开发端口/真实密钥，真实创建资源ID与labels吻合，未知出站即使被业务捕获仍使验证失败。
- [x] 1.3 先给本轮命令、取消/超时和cleanup编排增加定向回归，再实现单步预算、suite预算、finally解除故障及只清理账本资源；验证：失败/取消返回非零，目录外文件与其他project哨兵保留，清理失败列明资源ID，SIGKILL后可按账本人工处理，不扫宿主全部资源。

阶段完成标准：隔离、脱敏和失败传播能独立验证；尚未运行任何恢复/故障场景也不会误报通过。

## 2. PostgreSQL 备份与空目标恢复（依赖 1）

- [x] 2.1 在 `scripts/tests/test_operations.py` 先覆盖源目标同一、未知卷、目标非空、路径跳转、symlink、版本不符及危险root拒绝，再在 `scripts/operations.py` 实现明确project/runtime/release/root输入、实际资源身份核对和与deploy共享project锁；验证：负向输入在写入前失败且源库/哨兵不变，备份与迁移不能并行持锁。
- [x] 2.2 实现 `operations.py backup`：完整单应用库custom归档、版本/heads/角色重建元信息、唯一partial、0600/0700、结构/大小/hash检查和原子created标记；验证：用专用PG16.13生成可列TOC的归档；注入dump非零/截断/超时/磁盘写入失败均不生成成功标记、不改旧备份、不打印凭据，超时后的本轮dump进程已退出。
- [x] 2.3 实现 `operations.py prune` 的默认dry-run与显式apply，按7日/4周/3月并集、最新成功/verified和pin策略选择本方案文件；验证：单元回归覆盖跨日/ISO周/月、pin解除条件、最后有效保护点、新备份失败、陌生manifest、symlink及目录外哨兵，apply结果与预览一致。
- [x] 2.4 实现 `operations.py restore`：只在新建并验证归属的空PG目标建库，用同版pg_restore事务恢复且不调用upgrade/clean，恢复前后核对工具/服务端/编码/locale/扩展及原release heads；验证：空目标恢复成功，损坏文件/非空目标/不兼容版本非零，失败目标保持不可开放且源数据不变。
- [x] 2.5 为 `verify-backup`/R1通过真实账号CLI、API及假服务创建owner与越权用户、会话/消息、两日行程/项目、quota及操作记录，固定UUID/关键值/关系预期，生成备份后再写源标记；验证：恢复前置数据来自真实业务路径，备份前后标记及FK关系可核对，不预置假成功结果。
- [x] 2.6 完成R1：恢复后先校验原始关系与head，再按退出证据收尾未完成操作，运行匹配release的真实应用登录、会话/行程读取、刷新和越权拒绝，生成restore_verified收据；验证：备份后标记仅源存在，完成结果/quota不变，单条中断失败消息明确列为恢复后变化，读取阶段零LLM/MCP调用，≤600秒且保留各阶段耗时/清理结果。

阶段完成标准：完整备份→隔离空库→关系和原版本应用读取闭环通过；created与restore_verified区分，错误备份及危险目标确实被拒绝。

## 3. 其他状态恢复与受控诊断（依赖 2）

- [x] 3.1 实现R2专用新Redis初始化步骤并复用 `jobs.reconcile`，覆盖queued/dispatch_pending与异常owner；验证：先确认全部API/Worker退出，all收尾后interrupted和一次失败消息、active/suspect/model/mcp回零、quota及完成行程保留，新ID假任务成功，旧job不再执行，≤180秒；不执行真实Redis FLUSHALL或删旧卷。
- [x] 3.2 在 `docs/operations/single-host-operations.md` 编写Redis用途/丢失影响、静止代理卷导出/维护恢复、私有配置保管重建、JWT轮换及历史安全状态/quota复核步骤；验证：本轮合成证书卷可恢复并先呈现维护503，合成JWT轮换后旧access/refresh失效、新登录可用；没有真实秘密或私钥进入报告，无法核对的旧quota不会被当作已恢复最新计数。
- [x] 3.3 新增 `backend/src/infrastructure/cli/diagnose.py` 及 `operations.py diagnose` 封装：逐项PG/Redis/heads、当前Worker实例、容量/指定操作安全状态和未验证外部/消费标记；先写超时、某依赖失败仍报告另一依赖、unknown不填零和脱敏回归，再实现；验证：总命令≤30秒、故障非零，无连接串/用户正文/拓扑/堆栈，默认零外部业务调用。
- [x] 3.4 在实际Uvicorn/ARQ容器入口核对现有operation/run/owner/终态日志可见性；仅在实测缺口处补安全logger配置，复用已有metrics/trace；验证：OTLP关闭仍能通过CLI及有限日志定位，开启时沿现有字段关联；合成敏感值不进入输出，常规健康探测调用计数不增长，Worker心跳不被标记为消费验证。

阶段完成标准：明确放弃的任务可解释、可收尾、可再次提交；诊断能区分API、两个数据依赖、Worker实例和消费证据，无新增公共端点或平台。

## 4. 日志、磁盘与非破坏性操作（依赖 3）

- [x] 4.1 在 `deploy/compose.production.yml` 为所有长期和一次性服务配置local日志轮转10m×3；验证：无秘密的Compose结构检查覆盖全部服务，本轮recreate后有限inspect确认实际driver/options，`compose logs --tail`可读，不把旧容器默认设置误报为已生效。
- [x] 4.2 实现 `operations.py disk` 的限定目录用量/可用字节/inode及Docker空间摘要、80%/90%阈值和备份空间前置检查；验证：不足空间和ENOSPC路径非零、保留旧备份，不输出私有文件内容，不递归或删除root外数据。
- [x] 4.3 在运维runbook列明PG/Redis/Caddy卷及备份/private/releases目录，给出stop/restart/recreate、版本核对、任务收尾和精确镜像清理命令；验证：独立项目中停止并重建容器后登录读取同一行程与quota，卷ID不变，删除容器/镜像/卷区别清楚，日常清理不含删卷命令。

阶段完成标准：日志上限实际生效、空间不足明确失败、正常停止和容器重建保留数据，自动清理只管理本方案目录。

## 5. 故障定位演练（依赖 3、4）

- [x] 5.1 实现D1：停止本轮PG，观察health200/ready503、规划准入admission_unavailable、诊断PG失败/Redis可用，恢复原卷并读取基线；验证：每项状态有断言，未知owner先确认退出后收尾，新ID任务成功、quota未重置，≤180秒且finally恢复本轮DB。
- [x] 5.2 实现D2：在指定生成阶段停止本轮Redis，观察ready/Worker失败、限流设施503、SSE与原操作实际状态，原AOF卷恢复；验证：PG结果未删除、quota保留、旧任务逐项有结论、新ID完成，≤180秒，不承诺全部旧任务成功，不隐式初始化Redis。
- [x] 5.3 实现D3：无执行任务时停Worker，API和ready保持200，接纳queued并等本轮30秒期限后timed_out，再启动Worker；验证：单次失败消息与活动容量释放、旧job无新增模型调用、新任务消费成功，≤180秒，Worker已恢复。
- [x] 5.4 实现D4两个子例：Worker模型调用超时与确定失败；验证：持久化timeout/failed、PLANNING/一次失败消息、占用回落及已扣quota不退，复位后新ID成功，旧ID不重复请求，每子例≤180秒。
- [x] 5.5 实现D5：假MCP初始化/list超时或失败，观察既有降级与实际MCP信号，恢复后新任务实际调用工具；验证：立即失败的纯模型降级成功、超时分支按实际成功/失败/超时终态记录且不承诺必定降级成功；业务降级不能报告MCP可用，permit与服务端连接有界回落，网络/协议违规不被降级掩盖，≤180秒，不改既有生成降级策略。

阶段完成标准：D1–D5均含注入、用户/系统行为、定位链、解除、旧任务结论、新请求验证、期限和清理证据，可单独复跑。

## 6. 更新失败与明确版本恢复（依赖 2、4、5）

- [x] 6.1 增加更新前检查记录与runbook：当前/候选release、实际镜像/heads、配置编号、空间、旧制品可用、已通过空目标恢复和应用读取验证的备份及pin、恢复操作者；验证：缺保护点、仅created、过期或校验失败不会被标为可用，`--data-protection-confirmed`不被解释为备份成功，检查不展开运行秘密。
- [x] 6.2 在 `backend/tests/operations_support/` 实现仅对本轮project追加TLS/网络overlay的真实Docker调用适配器，先测试精确转发和越界拒绝；验证：真实Docker退出码和输出传播、实际执行原 `scripts/deploy.py` 的维护/迁移/版本/HTTPS检查，未mock容器健康或数据库结果，无生产fake开关。
- [x] 6.3 实现U1：有数据的干净release A及保护点，候选配置B固定让Worker启动非零，真实执行update；验证：更新非零且无complete、代理503、新业务未开放、数据/quota/head仍保留，故障服务停止且退出可确认。
- [x] 6.4 去掉本轮故障配置，核对schema精确兼容后用原部署入口恢复配置A/release A；验证：真实HTTPS登录/同一行程读取及新假任务通过，实际镜像/heads和清单一致，U1全流程≤900秒、恢复只尝试一次，报告明确这是候选启动失败演练，不冒充旧生产制品跨版本升级。
- [x] 6.5 补齐迁移失败/不兼容/状态不明的人工决策表与隔离恢复再切换步骤，复用定向 `scripts/tests/test_deploy.py` 门槛回归；验证：失败不开放、新版本失败保留数据、旧heads不一致不能强行放行、不建议downgrade/自动回滚，恢复保护点后的数据/账号/quota损失需明确人工决定。

阶段完成标准：至少一次真实受控更新失败→维护→数据保留→恢复明确版本闭环，通过制品与迁移记录核对；迁移破坏不能被镜像回退掩盖。

## 7. 分层检查、文档与本地证据（依赖 1–6）

- [x] 7.1 将脚本/CLI的风险回归、微型PG归档恢复和日志契约检查接入 `.github/workflows/verify.yml` 已有相关job，不新增完整全栈演练job；验证：新增小检查≤5分钟、故意失败/超时非零、沿既有verification汇总传播，仅脱敏报告保留7天，不上传dump/runtime/私钥/认证状态。
- [x] 7.2 完成 `docs/operations/single-host-operations.md`、衔接 `single-host-deployment.md` 与README，列出所有命令的前置条件、精确project、超时、预期、停止条件及恢复/清理；验证：按runbook在空本地环境完成R1/R2、D1–D5、U1，明确合成配置与本轮CA，不触碰开发服务或申请公共证书。
- [x] 7.3 运行与实际修改相关的定向测试和本地三类suite，核对外部零真实调用、源数据不变、资源账本清理；在本change增加实施verification记录；验证：记录真实平台/制品/迁移、每项断言/耗时/失败处理、RPO/RTO实际结果及偏差，未执行的既有回归和托管CI明确列出，不机械重跑全套前后端/E2E/容量探索。
- [x] 7.4 运行OpenSpec校验、文档链接检查及 `git diff --check`，逐条核对spec场景和证据，输出已完成本地能力与服务器待验证表；验证：无错误或断链，中文规范lint按项目规则说明，未将待验证实机项记为通过；用户已明确授权提交、归档和本地合并，推送仍需另行授权。

阶段完成标准：本地工程三类演练均有实测证据，文档可复跑，CI小检查失败传播可验证，平台与灾难恢复边界表述准确。

本change按已完成的本地工程范围归档；以下四项保留待办，不因归档勾选。

## 8. 真实服务器后续验证（不属于无服务器时的本地完成门槛）

本阶段始终独立列示。无服务器时保持未完成，不以本地同机成功代替；服务器与异机资源就绪且获得执行授权后开展。

- [ ] 8.1 核对真实Linux/架构/Docker/Compose、磁盘与inode、卷/目录映射、权限/加密/运维Docker权限、原镜像与私有恢复材料可用；验证：记录非敏感配置编号与目录权限结果、真实数据库规模和日志轮转，未复制秘密进报告。
- [ ] 8.2 安装明确时区、project锁和失败接收方式的定时备份，验证一次成功及一次受控失败，核对7日/4周/3月保留和pin；验证：过期或失败可被指定责任人发现，失败不清最后保护点。
- [ ] 8.3 使用已有异机设备/介质保存加密备份并核对hash、权限和独立密钥保管，实际取回解密；验证：至少一次从异机副本在空环境恢复并经应用读取，记录复制频率和异机RPO，未授权不购买或接入云服务。
- [ ] 8.4 在批准维护窗口用实际数据规模测恢复点/执行恢复时间及事故总耗时、账号/JWT/quota处理和证书恢复边界；验证：目标达成或偏差如实记录，旧生产release跨版本升级若仍缺制品证据继续列缺失，不宣称高可用或自动灾难恢复。

阶段完成标准：实际存放、权限、定时、失败反馈、异机取回和应用恢复均有真实证据后，才能单独声明服务器运维项目完成。
