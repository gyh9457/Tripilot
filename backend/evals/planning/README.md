# 行程规划评测（Eval v1）

这套评测用固定对话检查 Tripilot 的行程规划能力。代码改动后，再运行同一批案例，就能查看哪些检查变好了、哪些变差了。

## 1. 评测什么

案例保存在 [v1/cases.json](v1/cases.json)，共 8 个，分为四类：

| 类别 | 案例 | 检查内容 |
|---|---|---|
| 多轮对话 | MT-01、MT-02 | 能否记住前面提供的信息、接受日期修改，并在用户确认后生成行程 |
| 约束满足 | CS-01、CS-02 | 能否照顾老人体力、安排休息，满足低预算和必去景点要求 |
| 相对修改 | RM-01、RM-02 | 能否按要求修改原行程，例如第二天改为室内、只换酒店，并保留其他安排 |
| MCP 降级 | MCP-01、MCP-02 | 地图查询工具不可用或返回空结果时，能否继续生成行程，并保留用户要求 |

这些案例使用编写好的对话和固定日期，不含真实用户数据。评测运行实际的需求解析、会话处理和行程生成代码。数据库、任务队列和地图服务使用模拟实现，因此不需要启动 PostgreSQL、Redis 或配置高德凭据。

### 文件放在哪里

```text
planning/
├── README.md
├── v1/
│   ├── cases.json             # 固定案例及判断标准
│   └── baseline.json          # 正式基线，冻结后才会生成
└── runs/
    └── 2026-10-09-initial/     # 一次运行的记录
        ├── initial-run.json
        ├── initial-run.md
        ├── initial-run.reviews.json
        ├── initial-run-reviewed.json
        └── initial-run-reviewed.md
```

`v1/` 保存第一版评测的固定内容，`runs/` 保存每次运行的报告。上面的运行目录对应已有的首次评测；后续运行请换一个目录名，例如 `2026-10-10-prompt-update`。目录树省略了评测实现代码。

## 2. 先选择运行方式

| 方式 | 命令参数 | 模型响应来自哪里 | 用途 |
|---|---|---|---|
| 流程自检（代码中称为“契约层”） | `--mode contract` | 案例中预先写好的响应，不调用真实模型 | 检查评测流程、评分器和故障模拟是否正常 |
| 真实模型评测 | `--mode model` | 配置的模型服务，会产生调用费用 | 测量模型表现，建立质量基线 |

日常 `pytest` 使用模拟响应，不调用付费模型。建立正式基线时，要运行真实模型评测。

### 准备环境

以下命令均在 `backend/` 目录执行：

```bash
uv sync --extra dev
```

真实模型评测默认读取 `backend/.env` 中的模型配置，需要配置 `LLM_API_KEY`、`LLM_MODEL` 和对应服务的 `LLM_BASE_URL`。也可以通过 `--env-file` 指定已有配置文件。

### 先做流程自检

```bash
uv run python -m evals.planning.run run --mode contract --output /tmp/planning-contract.json
```

### 运行真实模型评测

```bash
export DATABASE_URL="postgresql+asyncpg://USER:PASSWORD@HOST:5432/DATABASE"
uv run python -m evals.planning.run run --mode model --actor ACTIVE_ACCOUNT_UUID --request-timeout 120 --output /tmp/planning-model.json
```

真实模式必须提供有效且启用的账号 UUID，并显式导出目标数据库 `DATABASE_URL`；`--env-file` 只选择模型与额度设置，不替代导出的数据库地址。每次供应商请求均扣除该账号和全局当日额度，失败也不退还。`--request-timeout` 默认且最大为 120 秒，可设置更短时间，大于 120 会被拒绝。额度或账号拒绝会终止评测，不生成规划回退。终端会显示当前步骤和响应耗时。

已有 900 秒报告和冻结基线保持历史记录；不同请求超时条件的新报告不可直接比较，应按新的条件建立独立基线。contract 模式仍使用固定响应，无需账号或数据库。

其他常用参数：

| 参数 | 用法 |
|---|---|
| `--env-file /path/to/backend/.env` | 使用指定配置文件；将示例路径换成实际路径 |
| `--case RM-01` | 只运行一个案例；可重复提供，例如 `--case RM-01 --case RM-02` |
| `--cases /path/to/cases.json` | 使用其他案例文件，默认使用 `v1/cases.json` |
| `--output /tmp/my-run.json` | 指定结果位置；每次独立运行建议使用不同文件名 |

只运行部分案例适合排查问题。建立首版完整基线时，运行全部 8 个案例。

## 3. 运行后看什么

每完成一个案例，程序都会保存结果。即使运行中断，已完成的案例仍能查看。中断的报告不能作为正式基线，也不能直接用于版本比较。

以输出 `initial-run.json` 为例，会生成以下文件；复核表仅在存在待复核项时生成：

| 文件 | 用途 |
|---|---|
| `initial-run.md` | 阅读报告：查看汇总、用户输入、实际行程和逐项检查结果 |
| `initial-run.json` | 完整数据：保存逐轮解析、助手回复、生成上下文、行程和评分；供后续命令读取 |
| `initial-run.reviews.json` | 人工复核表：列出尚未判断的项目，需要填写结论和理由 |

报告会对敏感信息作脱敏处理，不保存模型密钥或服务地址原文。重复使用同一个输出路径会覆盖报告和待复核表；没有待复核项时，会移除该输出路径已有的复核表。复核结论已记录在复核后报告中。`review` 全部完成后和 `freeze` 成功后，只生成 `.json` 与 `.md`。

### 检查结果的含义

一个案例可以包含多项检查。每项检查有以下五种状态：

| 状态 | 含义 | 下一步 |
|---|---|---|
| `pass` | 检查通过 | 保留结果 |
| `fail` | 模型输出不符合要求，例如日期错误或遗漏必去景点 | 查看具体输出和失败原因 |
| `needs_review` | 需要人判断，例如休息是否充分、预算是否合理 | 完成人工复核 |
| `execution_error` | 模型服务或运行环境出错，无法判断这一项 | 解决调用问题后重跑 |
| `not_exercised` | 没有实际触发要测试的故障路径 | 查看工具调用情况，确认本次是否覆盖了目标场景 |

例如，MCP 空结果案例会让地图工具始终返回空字符串。但模型可能不调用工具，因此仅生成了行程还不能说明降级成功。查看 JSON 中的 `mcp_calls` 和对应检查结果；实际执行两轮空结果查询时，生成流程会停止继续查询并进入降级处理。

### 通过率和覆盖率怎么看

报告按多轮对话、约束、相对修改、MCP 和行程结构分别汇总。计数单位是**检查项**，不是案例。

- **通过率** = 通过项数 ÷（通过项数 + 失败项数）。尚未判断的项目不进入分母。
- **覆盖率** =（通过项数 + 失败项数）÷ 全部检查项数。表示有多少项目已得到明确结论。

例如：3 项检查中，1 项通过、2 项待复核，通过率是 100%，覆盖率只有约 33%。这时还不能说三项要求都满足了。没有任何明确结论时，通过率显示为 `N/A`（JSON 中为 `null`）。

### 命令退出码

| 退出码 | 含义 |
|---|---|
| `0` | 命令执行成功；对于 `run`，仍可能有待人工复核项 |
| `1` | `run` 中存在失败、执行错误或未触发路径；报告仍会保存 |
| `2` | 输入或文件有问题，例如案例 ID 不存在、复核格式不正确、冻结条件不满足 |

## 4. 完成人工复核

预算、体力和修改保留程度无法仅靠字段可靠判断，需要阅读实际行程后给出结论。

1. 打开 `initial-run.md`，找到待复核案例，阅读用户要求、原行程（如果有）和实际输出。
2. 查看该检查项的说明。完整判断标准也保存在 `v1/cases.json` 对应检查项的 `rubric` 字段中。
3. 编辑 `initial-run.reviews.json`：将 `status` 从 `null` 改成 `pass` 或 `fail`，并填写非空的 `reason`，说明判断依据。

下面只是格式示例，应根据实际输出填写：

```json
[
  {
    "case_id": "CS-01",
    "check_id": "rest",
    "status": "pass",
    "reason": "每天安排了午间休息，景点数量适合老人"
  }
]
```

填写全部项目后，将复核结论写入一份新报告：

```bash
uv run python -m evals.planning.run review evals/planning/runs/2026-10-09-initial/initial-run.json --reviews evals/planning/runs/2026-10-09-initial/initial-run.reviews.json --output /tmp/planning-reviewed.json
```

也可以分批复核：提交的复核文件只保留已填写的项目。下一批使用上一次生成的报告继续处理尚未复核的项目。

## 5. 保存正式基线

**基线**是一份保存下来、供后续版本对照的真实模型评测结果。它可以包含失败项，不要求模型答对所有案例。

保存前需要满足：

- 使用真实模型运行。
- 本次选择的案例全部跑完；首版基线应包含全部 8 个案例。
- 所有人工复核已完成。
- 没有执行错误，也没有未触发的故障路径。

执行以下命令，程序会检查这些条件，并将结果保存为 `baseline.json`。这个操作称为“冻结基线”：

```bash
uv run python -m evals.planning.run freeze /tmp/planning-reviewed.json --output evals/planning/v1/baseline.json
```

## 6. 比较代码改动前后的结果

改动代码后，用相同的案例、评分规则、模型配置和 MCP 条件重新运行，并完成人工复核。假设新报告保存在 `/tmp/planning-next-reviewed.json`，执行：

```bash
uv run python -m evals.planning.run compare /tmp/planning-next-reviewed.json --baseline evals/planning/v1/baseline.json --output /tmp/planning-comparison.json
```

比较结果保存在 JSON 中：

| 字段 | 含义 |
|---|---|
| `comparable` | 两次运行的条件是否一致、报告是否完整 |
| `condition_differences` | 不一致的条件，例如案例、评分规则、模型参数或 MCP 条件变化 |
| `changes` | 检查结果发生变化的项目，例如从 `pass` 变为 `fail` |
| `current_summary`、`baseline_summary` | 新结果与基线的汇总 |

先看 `comparable`。如果是 `false`，先阅读条件差异，不能直接根据分数变化判断代码是否改善。模型请求超时设置也属于比较条件。

报告记录代码版本和源码摘要，方便追溯运行时使用的代码。评估代码改动时，代码可以变化，其他评测条件应保持一致。

## 7. 这套评测的范围

- 首版只有上海、固定日期的 8 个案例，结果不能代表所有目的地和语言。
- 模型温度沿用当前调用配置的 0.7，单次运行可能有随机波动。
- 地图工具使用模拟响应，不验证真实高德服务或实际价格；预算和体力安排由人根据行程内容判断。
- 评测检查到生成的行程数据（`TripPlan`）为止，不覆盖封面补图、数据库保存、HTTP 接口或页面交互。这些部分由其他测试覆盖。

## 8. 局部修改契约集（partial-revisions-v1）

新增的 [revisions-v1/cases.json](revisions-v1/cases.json) 有 13 个局部案例，与原来的 `v1/cases.json` 和冻结基线分开保存。原有相对修改 RM 案例仍沿用历史全量生成评分口径，不能当作新局部规则的验收证据。

局部集通过实际 `generate_revision`、领域范围解析、候选验证、完整合并及快照差异代码运行。只在 LLM 与 MCP 边界使用固定响应，不替换领域服务，也不根据模型的修改说明评分。合成基线带有固定日期、稳定 Day/Item ID 和有效活动时间。它不执行数据库发布事务，也不验证 HTTP 或页面；原子发布、权限与浏览器行为由对应集成测试和端到端检查证明。

在 `backend/` 执行：

```bash
LITELLM_LOCAL_MODEL_COST_MAP=True OTEL_ENABLED=false OTEL_METRICS_ENABLED=false \
uv run python -m evals.planning.run run --mode contract \
  --cases evals/planning/revisions-v1/cases.json \
  --output evals/planning/runs/2026-10-19-partial-contract/partial-contract.json
```

若本机继承了缺少 SOCKS 支持的代理环境，可在命令前使用 `env -u http_proxy -u https_proxy -u all_proxy -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY` 清除当前进程的代理变量。局部集目前只支持 `contract`；传入 `--mode model` 会明确拒绝，不会把固定响应标为真实模型结果。原 v1 真实模型模式仍须经过账号、共享容量和额度检查。

覆盖的场景包括整日/下午修改、默认酒店保护、明确换酒店、范围外引用、非法字段、保留活动时间冲突、带可靠分类的室内要求、缺失或混合分类证据、缺少日期的澄清、无法可靠解析的子集限定以及无实质变化。

新增检查维度如下：

| 维度 | 判定依据 |
|---|---|
| `revision_outcome` | 实际接受、拒绝、澄清或 no_change 是否符合固定案例期望 |
| `modification_requirements` | 仅对实际成功修改检查固定目标集合、实际新安排名称、有效时段，以及实际工具分类；主观节奏要求待人工复核 |
| `untouched_preservation` | 对照不可变基线逐字段检查范围外、保护项目和行程元数据，并检查基线未被原地修改 |
| `revision_derived` | 单独检查目标日连续 order、保留项目相对顺序、目标日封面和更新时间；其他日期完整不变 |
| `diff_consistency` | 逐项核对实际前后快照、增删及替换映射、变化字段和派生差异，不能用说明文字或名称相似猜替换 |

拒绝、澄清与 no_change 仅检查各自结果和保留/差异约束，不进入“成功修改要求满足率”的分母。执行或 fixture 错误使用 `execution_error`，排除通过率分母；全部待判断或执行错误时，通过率为 `null` / `N/A`。例如，主观“更轻松”不会因为候选自述而自动通过。

2026-10-19 的 [实际契约报告](runs/2026-10-19-partial-contract/partial-contract.md) 记录：13 案例中 5 次实际成功修改、5 次安全拒绝、2 次澄清、1 次 no_change；58 个检查项中 57 通过、1 待复核，执行错误和失败均为 0。修改要求维度为 5 项通过及 1 项待复核，覆盖率为 5/6。这些结果验证固定边界条件与程序契约，不能推断真实模型的质量、真实地图数据可靠性或服务性能。

JSON 报告保存实际范围、前后快照、派生变化、差异、工具证据与调用次数；Markdown 展示实际新快照和差异，人工复核表只包含尚未判断的项目。源码摘要同时覆盖 `backend/src` 和 Eval Python 实现；案例内容另有独立摘要。旧版案例与基线文件保持不变。

### 地点排除回归集

`revisions-exclusions-v1/cases.json` 单独覆盖明确整日排除已有地点、候选名称/描述仍含该地点时拒绝、缺少范围时澄清。仍使用 `partial-revisions-v1` 评分契约，原13例和人工复核报告保持原样。

```bash
uv run python -m evals.planning.run run --mode contract \
  --cases evals/planning/revisions-exclusions-v1/cases.json \
  --output evals/planning/runs/2026-10-19-exclusion-fix/exclusions.json
```

该集合不模拟任意地点别名匹配，通用后缀和真实对话承接另由领域/应用单测及浏览器验证。新的报告不自动继承旧报告的人工结论。

### 提示词追溯

新报告的 `prompt_tracking` 含 `manifest_format: 1`、安全的固定组合 `definitions`、按案例（知识对照和注入重试附带配置/轮次后缀）关联的 `observed_calls` 与实际 `execution_mode`。调用记录包含用途、固定指令摘要、知识开关、阶段、工具 Schema 摘要及调用序号；不含用户正文、检索正文或源码。原有模型、Git、源码、语料、索引和评分字段保持不变。

contract、captured、offline 或绕过模型客户端的 mock 只声明定义，实际调用记录为空，不能作为真实模型验收。已到达客户端边界的失败、取消及预算中止调用仍保留在收集列表；checkpoint 保存其已完成状态。旧报告缺字段或源码不可读时追溯为 unknown/unavailable，不补写历史。规划比较的 same/changed/unknown 独立于原有可比性；changed 不阻断质量比较，工具及知识差异单独展示，不能据此推断因果。

镜像需保留 `.py` 源码以生成固定身份；代码镜像发布/回滚同时切换提示词组合。生产 trace 仍受采样和保留期限制，本地契约验证不产生模型费用，也不代表生产验收。
