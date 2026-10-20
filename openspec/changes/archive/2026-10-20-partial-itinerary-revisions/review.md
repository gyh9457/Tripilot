# 行程局部修改与版本差异 v1：评审入口

设计已获用户确认并进入实现。代码、迁移、自动化、Eval 与浏览器主路径已落地；具体已运行结果及限制见 [verification.md](verification.md)，使用和部署见[使用文档](../../../docs/partial-itinerary-revisions.md)。未 commit，等待用户审阅，主规格尚未归档更新。

建议依次阅读：

1. [proposal.md](proposal.md)：产品目标、能力范围和影响。
2. [design.md](design.md)：最新实现依据、范围与合并、原子版本发布、恢复、差异、前端及迁移取舍。
3. [局部修改行为契约](specs/partial-itinerary-revision/spec.md)与[版本和差异契约](specs/itinerary-versions/spec.md)。
4. 现有能力的增量修订：[会话](specs/conversation-session/spec.md)、[生成与状态流](specs/trip-generation/spec.md)、[对话布局](specs/conversation-flow-ui/spec.md)、[Eval](specs/planning-evaluation/spec.md)。
5. [tasks.md](tasks.md)：按依赖排列、先失败测试再实现的任务与验收方式。

已确认的三项决策：酒店默认保留但允许明确单日替换；室内要求严格验证；允许重算目标日order，保留未涉及项目的相对顺序和业务内容。其余v1边界也列于下表：

| 选择 | 原因与用户可见影响 |
| --- | --- |
| 单日或单日命名时段 | 上午06–12、下午12–18、晚上18–24；跨界/缺时间先澄清，不自动扩范围 |
| 酒店默认保留，明确时可替换 | 明确且可定位至单日的酒店复用受限替换；其他酒店、活动不动，对象不明或与保留冲突时澄清 |
| 严格室内要求需要地点证据 | 工具不可用或分类未知时本次不发布，原方案保留 |
| 允许重算目标日order | 保留未涉及项目相对顺序和业务内容；编号变化单列派生差异，其他日期order不变 |
| 修改日封面清空 | 旧封面缺少来源关联，改动后不保证仍对应活动；其他天封面保留 |
| 局部任务保持原方案可读 | 修改期间保留查看行程；按用户后续要求，全量和局部生成的历史完整方案均保留在原回复 |
| 无实质变化不创建版本 | 不以新ID、更新时间或单独清空封面制造版本 |
| 直接PATCH要求基线版本 | 补齐所有写入口的并发保护；旧调用缺失字段将收到422 |

实现验收对应关系：

| 用户要求 | 规范与任务 |
| --- | --- |
| 日期/时段修改，范围外不变 | partial-itinerary-revision；1.1–1.3、6.4 |
| 保留酒店由程序校验 | partial-itinerary-revision；1.2、1.3、3.4 |
| 非法/保存失败/重复/过期保护 | partial-itinerary-revision、itinerary-versions；2.2–2.5、3.2、4.1–4.4 |
| 用户与版本隔离 | itinerary-versions；5.1、5.2 |
| 差异对应实际保存 | itinerary-versions、conversation-flow-ui；1.4、5.1、6.3、7.1 |
| 浏览器完整主路径 | conversation-flow-ui；6.4、7.2 |

文档校验：普通 `openspec validate partial-itinerary-revisions --json` 返回 valid=true；严格模式仅产生31条中文应当/不得未包含英文SHALL/MUST的WARNING，因strict将警告视为失败而退出1，没有ERROR。遵循项目config.yaml的中文规范，不为消除英文lint警告加入无意义英文。最终复核命令及结果在交付回复中说明；业务验证结果独立记录于 verification.md。
