# 厦门RAG与评测控制台：提交范围和证据入口

本次只整理提交内容，不删除原始文件、不暂存、不commit/push、不归档OpenSpec，也不执行付费调用。

## 提交范围

| 工作包 | 提交内容 |
|---|---|
| 厦门官方旅行知识 | 官方来源与8份资料快照、数据库迁移、embedding与混合检索、规划/修改/解释接入、证据持久化和前端展示、相关测试、案例集、运行说明及OpenSpec |
| 评测控制台 | 评测CLI、门禁和比较、报告仓储/应用/API、内部页面和权限、报告持久卷、相关测试、运行说明及OpenSpec |
| 共用改动 | 配置、依赖、Docker/Compose、CI及部分评测程序由两者共同使用；暂存时需要按依赖或代码块拆分，不能只按目录机械分配 |
| 精选验收证据 | 下列9份冻结原始报告、API/Worker脱敏摘要、10题人工确认、证据原文和去重后的最终/失败候选说明 |

正式实现、测试和资料应提交；运行报告是验收证据，不是运行时依赖。CLI/API运行后的报告仍保存至被忽略的`backend/var/knowledge-evals/`。

## 冻结证据

路径均相对于仓库根目录，完整SHA256与大小见[文件清单](artifact-manifest.json)。

| 证据 | 保留文件（`backend/evals/travel_knowledge/runs/`下） |
|---|---|
| 最终模型有/无RAG对照 | `2026-10-24-deepseek-doubao-model-holdout-final.json` |
| 最终三策略检索 | `2026-10-24-doubao-retrieval-holdout-final.json` |
| 最终执行摘要 | `2026-10-24-final-holdout-execution-summary.json` |
| 最小真实地图前三次尝试 | `2026-10-26-live-amap-rag-pilot.json`、`2026-10-26-live-amap-rag-pilot-ordinary.json`、`2026-10-26-live-amap-rag-pilot-normal.json` |
| 三次尝试汇总 | `2026-10-26-pilot-acceptance-summary.json` |
| 无障碍修复真实补验及离线坐标字段复核 | `2026-10-26-live-amap-rag-accessibility-fixed.json`、`2026-10-26-live-amap-rag-accessibility-fixed-verification.json` |

[API/Worker摘要](api-worker-summary.json)保留九项结果、固定地图不可用边界、历史真实发布复用说明及原报告哈希，不提交账号/业务对象转储和供应商日志。

[10题人工确认](../../reviews/xiamen-rag-2026-10-26/review-10.md)及同目录review-10.json是按题认可，不是逐事实95%认证。机器预审仍与人工结论区分。完整试运行结论见[最新验收记录](../../xiamen-rag-pilot-acceptance-2026-10-26.md)。

## 本地过程归档

原412个未跟踪文件中，300个过程文件被排除出默认提交范围：291个非精选运行文件，以及历史计划、旧验收记录、大体积逐事实待审JSON和embedding探针。所有原路径及内容均保留，同时复制到被Git忽略的：

`.local-artifacts/xiamen-rag-2026-10-26/submission-process-artifacts.tar.gz`

压缩包已逐文件核对SHA256；[清单](artifact-manifest.json)记录归档的全部路径、大小、哈希及压缩包哈希。它是本地副本，不是远程备份；删除worktree或清理本地文件前必须另行复制保存。

历史verification、README中的轮次记录、output/playwright路径和旧报告名称是执行留痕，部分产物仅在本地归档中，不承诺新checkout含有所有历史文件。查阅旧证据时先按清单定位并核对哈希。无需重新运行付费评测来生成被排除的历史证据。

恢复时先用`tar -tzf`查看归档，再将所需单个文件解到临时目录并核对SHA256；不要覆盖当前实现或正式报告。

## 提交前检查

- 查看`git diff`与未跟踪文件清单，按上述归属审查；现有工作区其他修改不会因本清单自动获得提交授权。
- 保留环境变量示例，排除.env、凭据、业务日志、临时执行脚本和运行目录。
- `.gitignore`对runs使用显式白名单；新增正式验收证据需有意加入白名单并记录来源，不直接`git add -f`整个运行目录。
- 本次文件整理只需验证归档完整性、精选报告引用、敏感信息和OpenSpec，无需重复产品全量回归。
- commit仍需用户明确同意；两个change的归档和合并尚未执行。


## 本次整理核验结果

- 新增文件默认可提交范围：412 → 115；其中运行报告300 → 9。新范围约2.7MB（会随清单文字微调）。已有被跟踪文件的修改另列，不计入115。
- [文件清单](artifact-manifest.json)的submission_candidates列出每个新增/已修改路径及归属提示；共用文件需按代码块审查，清单不代表可以直接全量暂存。
- 300份原文件与压缩包内副本逐项SHA256一致；9份精选报告保持原始哈希；忽略规则符合清单。
- 精选证据入口本地链接可解析且不指向被忽略文件；已移除审核入口的机器专属绝对文件链接。
- 对当前可见新增文件和已有修改执行本地已配置API密钥/secret/token/password精确匹配及私钥头检查，未发现命中；此检查不等同于所有潜在敏感数据的完整审计。
- 两个OpenSpec严格校验通过。未重复全量测试、未调用付费服务、未修改产品逻辑；未暂存、commit、push或归档change。


## 2026-10-26 用户授权归档和分类提交

本轮用户明确要求“归档 change，分类提交”，取代此前仅整理范围。两个change已通过OpenSpec archive合并正式spec并归档至`openspec/changes/archive/2026-10-26-*`；计划按RAG产品能力、评测工具、正式规范与验收文档分三类提交。当前分支为`codex/xiamen-rag-and-evaluation-console`，不推送、不合并、不删除worktree。历史清单保留整理时快照，归档后的路径按artifact-manifest.json的archive_relocations定位；运行报告内容不变。


## 本轮归档及分类提交核验

用户授权归档及分类提交后：

- 两个change均通过archive命令更新正式规范并移入2026-10-26归档目录，任务全部完成。
- RAG产品提交的独立暂存快照执行226项针对性测试通过，确认不依赖后续控制台模块。
- 评测工具提交执行223项后端测试、20项前端测试通过；未重复全量回归、未付费调用。
- 正式规范常规校验27/27通过；两份新规范严格校验通过。全量严格模式仍拒绝25份旧规范的既有SHALL/MUST警告；与归档前比无新增WARNING/ERROR，当前ERROR为0。另有长段文本INFO提示，不影响归档。
- 原始精选报告及归档哈希继续保留；本地过程压缩包不进入Git。当前分支保留，不推送、不合并、不删除worktree。
