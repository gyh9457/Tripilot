# RAG 自动化评测与内部页面

内部入口：`/internal/knowledge-evals`。在设置菜单中，只有获授权的登录用户显示入口；API独立校验权限。
页面展示已发布的报告、逐例证据和结果、失败筛选、基线比较及人工复核，不启动模型调用。

## 本地配置

在backend `.env`中配置：

```dotenv
KNOWLEDGE_EVAL_REPORT_DIR=var/knowledge-evals
KNOWLEDGE_EVAL_ADMIN_USER_IDS=现有登录用户的UUID
```

多个UUID以逗号分隔。ID取自登录后的`GET /api/v1/auth/me`响应。默认空值拒绝所有用户，任何无效UUID也拒绝。
CLI与API必须使用相同的绝对报告目录，或都从backend目录启动；修改配置后重启API。该目录不进入Git。
没有报告时页面正常显示空状态。

## 执行与归档

在backend目录执行，无付费服务的开发集规划契约：

```sh
uv run python -m evals.travel_knowledge.run --mode contract --split dev \
  --knowledge compare --require-complete --publish
```

命令输出 `run_id`，刷新内部页面查看。`--require-complete` 检查每例是否执行完成，并核对预检案例的澄清结果。
行程校验拒绝也是执行结果，事实正确率需另行复核。CI 使用同一命令输出 JSON artifact。

配置并导入真实资料后，可显式运行真实三策略检索（会消耗embedding额度）：

```sh
uv run python -m evals.travel_knowledge.run \
  --env-file /path/to/Tripilot/backend/.env \
  --mode retrieval --split dev --strategy compare --publish \
  --min-hit-at-5 0.8 --min-recall-at-5 0.8
```

0.8是命令示例，不表示已经达到该阈值。环境变量优先于`--env-file`，文件只加载到当前进程，
密钥/完整配置不会进入报告。`--output /tmp/result.json`仍兼容，可与发布一起使用。
选用真实`--mode model`会执行聊天模型/地图调用，不适用检索阈值参数。

使用先前发布的报告作基线：

```sh
uv run python -m evals.travel_knowledge.run \
  --env-file /path/to/Tripilot/backend/.env --mode retrieval --split dev \
  --strategy compare --publish --baseline 已发布报告UUID --max-recall-drop 0.02
```

门禁失败退出码为2，报告仍会保存。参数不兼容或基线不存在会在执行外部请求前报错。
未运行/执行错误、缺失分数、索引评测期间改变或不可比基线不能通过质量门禁。
三策略分别检查阈值，若只要求混合检索请使用`--strategy hybrid`。
通过 `--min-hit-at-1` 可要求首条结果命中预期来源。景点候选少于五份时，用 Hit@1 和 MRR 观察排序。
报告同时记录无答案题中取回候选的例数。遇到证据不足时系统是否会明确说明，依据实际回复复核。

## 比较与人工复核

比较检查模型、维度、索引版本、参数、本地资料摘要、实际DB有效来源版本、案例身份/执行状态及有效指标覆盖。
不同条件仅展示差异，不声称哪次更好。历史缺少这些元数据的报告也不视为可靠回退基线。

每例人工填写引用支持、旅行规则满足、未知事项展示和修改范围外保留，可写备注；未判断保留null。
系统记录服务器认证的审核人和时间。每行保留最近一次复核，并发更新其他行不会丢失。
这是初步评测工作台，不提供逐事实自动语义验收或不可篡改的审核历史；不要把行级人工勾选当作完整质量验收。

## 单机部署

运行镜像包含评测代码和冻结资料，生产api挂载`knowledge_eval_reports`持久卷至`/app/var/knowledge-evals`。
从api容器执行`python -m evals.travel_knowledge.run ... --publish`，不要使用临时无挂载的容器保存报告。
该卷不会由数据库备份自动覆盖，应单独备份；不要删除需要保留的报告卷。本轮没有执行生产部署。
