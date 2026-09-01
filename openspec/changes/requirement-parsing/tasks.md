# Tasks

## 1. 领域模型与契约定义

- [ ] 1.1 在 domain 层定义 `ParsedRequirement` 值对象：承载目的地 / 日期区间 / 偏好，并扩展 `travelers`(同行构成)、`constraints`(约束)、`must_visit`(必去点) 与 `missing_required`(缺失必填项标记)。**子字段须与现有 `CreateTripRequest` 同形**：`destination{city,country,region?}`、`date_range{start_date,end_date}`、`preferences{interests[],budget_level,pace,accommodation_type?}`，使后续映射机械无损。presentation 层用响应 schema 包装/映射该值对象，不在响应层重定义领域结构
- [ ] 1.2 在 `TravelPreferences` 中确认 `interests` 可承载 `trip_type`/`theme`(如亲子/商务)并入，不另立独立意图字段
- [ ] 1.3 定义 `missing_required` 的结构与必填项集合：必填集源自现有契约——`destination`(city+country) 与 `date_range`(start+end) 为必填，`preferences` 有默认值非必填；缺失项以明确标识列出

## 2. LLM 抽取能力

- [ ] 2.1 实现自然语言文本到 `ParsedRequirement` 的抽取：**复用现有 `llm_complete`(返回字符串，不改动客户端、不新增依赖)**，由提示词约束模型输出 JSON，并在解析层将字符串映射为 `ParsedRequirement`
- [ ] 2.2 实现缺失必填项判定：信息不足以确定必填参数时输出 `missing_required`，不得由模型臆测默认值填充
- [ ] 2.3 定义解析失败/字段缺失的兜底策略：当 LLM 返回非 JSON、缺字段或违反契约时，不臆测填充，统一归入 `missing_required` 或明确报错；不得静默丢弃后以默认值补齐

## 3. 应用层用例

- [ ] 3.1 实现 `ParseRequirementUseCase`：单轮无状态，仅基于当前提交文本返回 `ParsedRequirement`，不接收也不依赖会话上下文
- [ ] 3.2 实现 `ParsedRequirement` 到 `CreateTripRequest` 的映射/兼容方法(子字段已同形，机械映射)，使解析结果可直接喂给现有生成链路，生成侧无需改动

## 4. 接口层

- [ ] 4.1 在 presentation schemas(`trips.py`)中定义 `POST /api/v1/trips/parse` 的请求(自然语言文本)与响应模型(包装 `ParsedRequirement`)
- [ ] 4.2 新增 `POST /api/v1/trips/parse` 端点(异步 `await` LLM 调用)，返回 `ParsedRequirement`(只读解析，不触发行程生成)，**复用现有鉴权依赖(与其他 trip 端点一致)**

## 5. 测试

- [ ] 5.1 单元测试：有效需求解析为参数对象；`travelers`/`constraints`/`must_visit` 被正确抽取；`trip_type`/`theme` 并入 `preferences.interests`
- [ ] 5.2 单元测试：模糊需求返回 `missing_required` 且缺失字段无臆测值；充分信息下 `missing_required` 为空；LLM 返回非法结构时按 2.3 兜底策略处理而非臆测
- [ ] 5.3 端到端测试：解析结果可映射为现有 `CreateTripRequest`(子字段同形，尤其 `date_range.start_date/end_date` 与 `preferences` 子对象)，生成侧无需修改即可消费
