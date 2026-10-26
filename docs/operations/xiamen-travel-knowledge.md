> 当前试运行验收及提交证据入口见[验收记录](xiamen-rag-pilot-acceptance-2026-10-26.md)和[提交整理说明](acceptance/xiamen-rag/README.md)；下文带日期的早期记录保留历史状态。

# 厦门官方旅行知识：资料和评测

范围是厦门园林植物园、厦门市博物馆体育路主馆、菽庄花园、胡里山炮台。
`backend/knowledge/xiamen/sources.yaml` 是来源清单（JSON 语法兼容 YAML）；导入使用
`sources/*.json`，每份包括官方 URL、发布机构、抓取/核验时间、未知可为空的发布日期、
版本哈希、原文摘录、事实条件和 agent 核验标识。

当前保存的是官方原站解析正文与官方域名检索索引中核对过的选段，未声称取得完整网页 HTML。每份摘录
在 `snapshots/` 保留可审阅文本，失败访问、权威来源核对方法、冲突和知识空缺见
`backend/knowledge/xiamen/audit.md`。导入前查看该审计，核对最新运营公告。新增资料时
仅收录官方或政府信息，不以采购服务班次推导开放时间，不补造发布日期或预约规则。

配置数据库和 embedding 后，在 backend 目录通过离线导入命令处理审阅过的 JSON：

```sh
uv run python -m src.infrastructure.knowledge.importer knowledge/xiamen/sources/*.json
```

`reviewed:true` 和 `reviewed_by:agent` 表示本次代理执行来源核验，不代表人工语义验收。
2026-10-21已补核植物园中文官网的季节开闭园、入园规则、雨林雾森时段及购票/优惠依据；该页官方发布日期仍未知。当前胡里山仍只有历史官方研学线路依据，当前开园/票务规则尚不能确认。
菽庄夏季指南和未写终止日期的调整公告冲突，不能把任一时间当作未来开放保证。
主馆周一、除夕闭馆与节假日延时需一并保留，不从分馆推导主馆例外。

评测资料位于 `backend/evals/travel_knowledge/`：60 条中文可读标注，40 dev、20 holdout，
其中20条行程约束案例。标注和参考行为由 agent 编写，待人工语义复核。README 提供
指标测试和捕获结果评分命令。Recall/MRR 是来源身份命中指标；有效引用 ID 不等于
语义支持。groundedness/unsupported-claim-rate 必须有人工逐事实判断，未审阅保持
null。未运行真实模型或检索器时，不应发布质量达标结论。


评测代码现支持 `--mode retrieval --strategy compare` 顺序比较 keyword/vector/hybrid，
记录 Hit@5、Recall@5、MRR、延迟、实际降级模式和供应商用量可用状态；
`--mode contract --knowledge compare` 用同一输入/脚本候选比较接入与未接入知识的流程。
本地已执行禁用检索的120条策略尝试，全部明确 not_run；没有真实质量分数。
`--mode model --knowledge compare` 将调用真实服务，按用户安排留待服务配置后执行。
人工逐事实检查模板在 `backend/evals/travel_knowledge/human-review-template.json`；
未审阅项保持 null，tasks5.1/5.2 的真实测量和人工验收仍未完成。


### 2026-10-21真实验收复现

已使用本地开发数据库写入真实1024维向量，来源8份；历史元数据版本不删除。当前真实结果及冻结记录保存在 `backend/evals/travel_knowledge/runs/2026-10-21-*.json`，详细状态以change的verification.md为准。

从backend运行，环境中设置 `KNOWLEDGE_ENABLED=true`，并通过 `--env-file /本地配置路径/.env`显式加载配置（不将配置归档）。本机若设置了不支持的SOCKS代理，应在此命令进程中取消代理变量。

```sh
.venv/bin/python -m evals.travel_knowledge.run --env-file /本地配置路径/.env --cases-file evals/travel_knowledge/cases-v2.json --mode retrieval --split dev --strategy compare --publish --output evals/travel_knowledge/runs/retrieval-dev.json
.venv/bin/python -m evals.travel_knowledge.run --env-file /本地配置路径/.env --cases-file evals/travel_knowledge/cases-v2.json --mode model --split dev --knowledge compare --map-mode fixed_unavailable --publish --output evals/travel_knowledge/runs/model-dev.json
```

真实调用需要active用户上下文：可显式提供 `--actor-user-id UUID`，否则使用配置中唯一的评测管理员；多个管理员时必须指定。调用沿用额度及并发限制，不因离线评测绕过。`--cases-file`在外部执行前验证案例格式，报告保留文件摘要与标注状态。

开发集评估及代码冻结后，将split改为holdout运行一次，不根据保留集反复修改算法。地图对照统一fixed_unavailable；`--map-mode live`必须显式指定，实时地图影响会降低重复运行可比性。普通地图路线不构成全程无障碍证据。

`cases-v2.json`仅修订019及025的开发标签，保留v1和来源变化说明；原20道holdout内容不变。来源级Hit/Recall不等于回答正确性，代理复核也不能填写为人工验收通过。
