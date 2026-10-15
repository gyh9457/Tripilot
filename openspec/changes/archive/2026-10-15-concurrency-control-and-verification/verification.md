# 并发工程验证记录

日期：2026-10-15（Asia/Shanghai）。以下证据为获准实施后、归档前的工作区工程验收记录；验证时未提交或部署真实服务器，后续已获用户授权归档、分类提交并合并本地 main，未授权推送。基线 Git SHA `0fef8fa7b98279aa7919edb0319105569b2974d0`，未提交源码快照。真实内地 Linux 服务器与真实供应商容量尚未取得证据。

## 实现与配置

PostgreSQL 的保护行锁串行化短事务接纳，并原子持久化操作身份、运行与状态；活动数量从记录计算，不维护易漂移的独立计数。操作回复持久化且重放先于解析，不同ID表示新意图；固定run_id作为ARQ job_id，Worker用数据库原子声明执行，当前run及owner条件写阻止旧任务覆盖。共享外部permit覆盖实际模型请求和MCP会话至关闭，等待名额先于每日配额消费。运行结束、失败消息和释放由同一事务收尾。

复用现有Python/HTTPX/pytest、PG/Redis、ARQ、假协议服务与出站防护，没有增加负载工具链。CI配置A3/U1/W1/L2/M1；独立MCP profile W2/M1。生产公开模板初值A4/U1/W1/L2/M1、每API H32，期限及池预算见运行文档，均不是已测定生产容量。每日1000/5000、Cookie JWT、模型输入/输出与金额边界保持既有契约。

## 已执行证据

| 验证 | 实际命令/结果 | 证据 |
|---|---|---|
| 冻结后端回归 | `cd backend && .venv/bin/python -m pytest -q`，615 passed、122既有弃用警告，91.11秒 | `/private/tmp/tripilot-concurrency-backend-frozen.log`；专用PG55461/Redis56391/15 |
| PG暂停与旧运行防护定向 | 24 passed；暂停PG时应用数据库预算1秒下3.019秒返回503，随后quota保留/checked-out=0；suspect迟到结果转超时、回收旧运行后无法覆盖同Trip新运行 | `backend/tests/integration/test_paused_database.py`、`test_planning_operations.py`；最终615项回归显式选择专用暂停容器，无跳过；必需runner另有自己的暂停场景 |
| 前端回归 | 27文件243tests passed；tsc exit0；ESLint exit0/9既有warnings | `/private/tmp/tripilot-frontend-final-{full,types,lint}.log` |
| 假服务及原协议兼容 | 73 passed；真实SDK期限0.1秒、服务watchdog300秒回归包含fallback早于服务端end观测 | `backend/tests/concurrency_support/` 及浏览器协议/隔离回归 |
| 部署入口边界 | `python3 -m unittest scripts.tests.test_deploy`，24 passed | `/private/tmp/tripilot-concurrency-deploy-final.log`；可执行Docker边界替身与本地TLS，未真实部署 |
| 默认真实进程并发 | `backend/.venv/bin/python scripts/verify-concurrency.py`，15场景通过，125.76秒，清理完成 | `test-results/concurrency/e7a5956210a6/{summary.json,scenarios.json,requests.csv,*.log}` |
| 独立MCP边界 | 同入口 `--profile mcp`，通过，5.43秒，清理完成 | `test-results/concurrency/f8c0aa4b707e/summary.json` |
| 固定参数本地探索 | 同入口 `--explore --levels 3,6 --repeat 2`，四档次通过，16.16秒，清理完成 | `test-results/concurrency/1ef8fe01f4ae/{summary.json,scenarios.json,requests.csv}` |
| 默认生产镜像构建 | `python3 scripts/build-release.py --platform linux/arm64 --output /private/tmp/tripilot-concurrency-release-frozen-20261015 --allow-dirty`，冻结两端默认构建通过 | `/private/tmp/tripilot-concurrency-linux-build-frozen.log`、该目录 `release.json` |
| 隔离HTTPS浏览器/部署工程检查 | `python3 scripts/verify-deployment.py --manifest /private/tmp/tripilot-concurrency-release-frozen-20261015/release.json`，passed；本轮资源清理完成 | `test-results/deployment/3a4cfb06b7e8/summary.json` 及浏览器/清理日志 |


后端/假服务采用锁定Python3.14.3、ARQ0.28.0、Uvicorn0.52.4、SQLAlchemy2.0.52、Redis客户端5.3.1、LiteLLM1.97.0、MCP2.2.0、HTTPX0.28.1。PG16/Redis7为隔离Docker服务；两API、一个正常Worker，重复投递场景短暂增加第二Worker。macOS14.6.1 arm64，8逻辑核/24GiB内存，为辅助开发环境。报告记录实际版本、随机端口及临时资源；不读取个人.env，真实供应商key不进入测试；未允许出站或假协议违规会导致非零，业务降级不能掩盖违规。

## 默认场景与规格映射

| 可观察契约 | 真实证据/定向补充 |
|---|---|
| 多用户/U/A恰好及超过、双API共享最后名额 | `multi-user-A-U-L-boundary-and-recovery`、PG `test_concurrent_last_slot_and_user_precedes_global`；A峰值3，单用户超限429、全局503 |
| 整个轮次幂等、ID冲突、结果重放与越权 | `dual-API-turn-idempotency`：一次实际解析、配额消费1、两条消息；真实PG身份/归属回归及API身份校验测试 |
| API与Worker共享L，等待不扣每日额度 | `shared-API-Worker-L2`：同时阻塞两种调用，实际current/peak2，第三拒绝且quota不增；非生成轮次完成释放预约 |
| W、队列Q、M独立边界 | 默认 `W-Q-M-boundary-SSE-release-and-recovery`保持W1/Q2；瞬时排队峰值Q3仍≤A3；MCP profile实际W2、会话M1，第二任务拒绝且没有第二initialize |
| 入队前失败/确认丢失、迟到和重复投递 | DB提交/Redis暂停后失败并释放、迟到job无外部请求；test-only故障在真实enqueue及真实Worker claim后抛丢失确认，仍接纳同operation/run且无失败消息；不同Redis job_id的相同run只执行一次 |
| 成功/失败/模型和MCP初始化超时后释放 | 默认三类终态及初始化期限场景，DB permit/假服务在途回落，重新提交成功；重复asyncio取消释放回归 |
| 队列期限、SIGTERM、SIGKILL/未知owner | 无Worker时排队超时且无任何外部调用；在途SIGTERM收尾；STOP超过期限仍保留A/M，确认KILL/操作系统退出后exact-owner回收，再次正常提交；真实PG证明suspect迟到成功转超时及旧run不能覆盖新run。未将PG状态测试描述为真实SIGCONT演练 |
| 存储故障关闭、恢复不重置额度 | 自有PG/Redis暂停；503后恢复继续提交。PG驱动命令超时不足以限制cancelack等待，最终以完整操作及close/invalidate期限修复；定向quota保留断言 |
| SSE断开释放但后台继续、持久化状态恢复 | 三次真实SSE断开后pubsub0/PG无闲置事务，后台占用继续且没有额外调用；前端有界重连、abort探测、原ID恢复与旧回调竞态tests；过期Redis事件不覆盖当前持久化run |
| 拒绝反馈、最小诊断、CI必需性 | 后端/前端错误契约、脱敏/指标回归；共享快照取max不相加；CI汇总3125种结果组合仅全部success通过，失败上传保留七天；托管CI尚未运行 |

默认场景41个HTTP提交记录故意包含业务拒绝和失败：成功56.10%、拒绝26.83%、接纳后失败/超时/中断17.07%、未结束0。统计分母包含原ID重放/冲突请求，不能当作独立用户意图数或服务可用性。API P50约50ms/P95约2.44s/P99约6.28s，含故障与阻塞注入。峰值active3/running1/model2/mcp1；20次进程/容器资源快照及DB/Redis状态序列可复查，短维护事务的瞬时idle样本不代表持续泄漏；SSE断开和PG恢复用专项断言证明清理。

## 本地容量探索

A3/U1/W1/L2/M1保持不变，两API/一Worker；同一阶梯同时到达，工具调用延迟固定0.15秒：

| 同时提交 | 复跑 | 成功/拒绝 | API P95 | API P99 |
|---:|---:|---|---:|---:|
| 3 | 1 | 3/0 | 82ms | 82ms |
| 6 | 1 | 3/3（global capacity） | 104ms | 105ms |
| 3 | 2 | 3/0 | 43ms | 43ms |
| 6 | 2 | 3/3（global capacity） | 69ms | 70ms |

全体已接纳任务完成，排队时间P50/P95/P99约1.39/2.56/2.68秒，执行约0.93/1.07/1.20秒。
报告含采样时CPU/RSS、PG连接/闲置事务、Redis连接/used_memory及容器CPU/RAM；短场景采样不能证明长期资源稳定或真实容量。假模型未接入供应商网络，且CPU/RAM是开发机条件，不能据此提高生产参数或承诺吞吐。

新增13个核心文件Ruff通过，最终清理后的定向单元56 passed；全局src Ruff仍有138项未清理结果（含既有风格规则），未修改无关代码或声称全局lint通过。root runner/假服务支持文件Ruff通过；diff检查通过。

## 冻结生产构建与浏览器结果

使用实验快照 `926f31def35de0f048056dd7f158644060b2672cd5e3ba8518cbdae82563e9a4`；dirty=true仅用于本地开发验证，正常生产部署入口仍拒绝dirty清单。两端不可变image ID和迁移head `b0c1d2e3f4a5`均在release/summary中。镜像内121个后端运行/迁移Python源文件与当前工作区摘要逐一一致（`runtime-source-proof.json`）。随后修改仅为测试夹具与断言；production Docker白名单不包含tests，隔离测试镜像显式复制假服务控制模块。

构建保留默认`npm ci`、`npm run build`与Turbopack，Node24.12.0/Next16.3.1，完成编译、TypeScript和静态页面生成。下载曾缓慢并发生ECONNRESET，同锁文件独立诊断最终13分钟安装成功；未改依赖源、锁文件或用旧构建代替新结果。另两轮因冻结前后快照/测试文件变化而主动取消的实验构建均保留非零记录，不计作成功。

浏览器使用真实HTTPS/Secure HttpOnly Cookie、API/Worker/PG/Redis和受防护的本地TLS假服务：

- 完整澄清、确认、SSE、两天行程、刷新读取；第二账号生成失败及一次GENERATION_FAILED消息；成功用量5/1000与实际模型调用一致。
- 第二同用户标签页活动请求429 `user_concurrency_exceeded`，正确中文横幅；用户点击“重试发送”后原文保留、新消息ID，仍429且未新增供应商请求（`capacity-browser.json`）。失败需求保存在可手动重发状态，不要求输入框自动填回。
- SSE35秒空闲无错误、三次真实断开重连、无额外生成；PG/Redis/Worker停止重启与保留卷后会话、Trip和quota保持，浏览器重新进入不重新生成（`success-browser.json`、`persistence-browser.json`）。
- 12种生产配置拒绝、出站违规即使被业务捕获也使验证失败、非可信CA拒绝、代理身份、端口边界、旧schema→新head保留账号和失败迁移不开放应用均通过。原独立浏览器CI入口继续保留；本轮实际执行的是既有隔离生产浏览器入口，不声称已运行托管CI或全部独立Playwright用例。
- `owned-resource-cleanup.log`显示仅清理本轮Compose项目与测试卷/网络；没有触碰其他项目。全部外部调用为假服务，未调用付费模型或真实高德。

OpenSpec标准校验valid=true、0ERROR；中文规范的15条英文SHALL/MUST lint警告依据`openspec/config.yaml`忽略。并发核心及补充测试定向复核APPROVED，无未关闭的本scope P1/P2；工程完成标准与剩余实机阶段在tasks中分开。

## 尚待完成的证据

- Linux/arm64容器默认构建与隔离TLS浏览器工程验收已通过；macOS原生Turbopack绑定端口EPERM未被当作构建通过，采用的是项目原有Linux Docker默认构建，未更换builder。
- 这仍是macOS宿主上的Linux/arm64辅助工程证据，未执行旧生产发布制品整包升级、干净提交的发布部署或真实Linux/amd64服务器验收；旧schema迁移证据不能替代旧制品升级。
- 托管GitHub CI：未获准push，未运行。配置及汇总逻辑已本地校验，不能声称托管结果通过。
- 真实内地Linux服务器、公共证书/端口、真实供应商及实际容量：待取得服务器和另行授权后执行，tasks第8阶段保持未完成。假服务/本地Linux容器只提供工程证据。

日额度、模型整体输入/单次输出及金额政策、生成质量专项均沿既有边界。没有增加自动补发/自动重生成、取消平台或多机调度；未知owner保留名额，需要维护窗口确认退出后有限收尾。

## 归档与整合前复核

2026-10-15获用户明确授权归档、分类提交并合并本地main。OpenSpec归档同步了14项新增需求和1项修改需求；20份正式specs校验全部有效，归档文档相对链接已修正。第8阶段两项保留未完成，没有以归档代表真实服务器容量已验证。

归档后同一应用源码重新执行完整后端615 passed（122项既有弃用警告，80.22秒）、前端27文件243 passed（6.44秒）及diff检查。第一轮后端中暂停测试的目标名称安全校验拦截了新临时容器名，尚未执行暂停；将本轮专用容器改为其明确允许的名称后，全量重跑通过。日志为`/private/tmp/tripilot-merge-backend-confirmed.log`和`/private/tmp/tripilot-merge-frontend.log`，正式spec校验记录为`/private/tmp/tripilot-archive-spec-validation.json`。未推送远端或声称托管CI通过。
