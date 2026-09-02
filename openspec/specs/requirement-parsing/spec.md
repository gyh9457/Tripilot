# requirement-parsing Specification

## Purpose
将用户用自然语言描述的差旅需求抽取为结构化行程参数,作为对话式输入与现有行程生成链路之间的契约桥梁。

## Requirements

### Requirement: 自然语言需求解析为结构化参数

系统应当接收自然语言描述的旅行需求文本，并返回结构化的行程需求参数对象（`ParsedRequirement`）；该对象承载的是槽位填充结果（目的地、日期、偏好等参数），而非意图/领域分类标签。解析应当基于历史累积需求与最新消息的合并结果进行：最新消息可新增字段或覆盖历史需求中的对应字段，未提及的字段保留历史值。

#### Scenario: 有效需求解析为参数

- **WHEN** 客户端提交一段描述旅行需求的自然语言文本（如"下周末带娃去上海玩两天"）
- **THEN** 系统返回结构化的 `ParsedRequirement`，其中包含可映射到行程创建的参数（如目的地、日期区间、同行构成）

#### Scenario: 新消息合并进历史需求

- **WHEN** 客户端在已有历史需求的基础上提交一条补充或修改消息（如"预算改到一万"）
- **THEN** 系统返回合并后的完整 `ParsedRequirement`，其中被修改字段覆盖历史值，未提及字段保留历史值

### Requirement: 解析结果兼容现有生成契约

`ParsedRequirement` 应当与现有 `trip-generation` 的生成契约保持兼容/可映射(至少覆盖目的地、日期区间、偏好),使解析结果能够直接喂给已有的行程生成链路,无需改动生成侧。

#### Scenario: 解析结果可驱动现有生成

- **WHEN** 系统产出一份完整的 `ParsedRequirement`
- **THEN** 其结果能映射为现有 `CreateTripRequest` 所要求的结构,生成侧无需修改即可消费

### Requirement: 抽取高频自然语言信号

在现有契约(目的地 / 日期区间 / 偏好)之外,`ParsedRequirement` 应当额外抽取并承载以下高频自然语言信号:`travelers`(同行构成,如"带娃")、`constraints`(约束,如"不要太商业化")、`must_visit`(必去点);`trip_type`/`theme`(如放松/商务/亲子)应当并入偏好中的 `interests`,不另立独立意图字段。

#### Scenario: 同行与约束被抽取

- **WHEN** 用户需求包含同行构成或约束(如"带老人""不要太累")
- **THEN** 系统将这些信号分别填入 `travelers` 与 `constraints`,而非丢弃或臆测为默认值

#### Scenario: 行程类型并入兴趣

- **WHEN** 用户需求表达行程类型/主题(如"亲子""蜜月")
- **THEN** 系统将其并入 `preferences.interests`

### Requirement: 歧义时返回缺失标记而非臆测

当自然语言信息不足以确定必填参数时,系统应当返回结构化的 `ParsedRequirement` 并附 `missing_required` 标记指明缺失项,由调用方在交互层引导补全;系统不得由模型臆测默认值填充缺失项。

#### Scenario: 信息不足返回缺失标记

- **WHEN** 用户仅提供模糊需求(如"想去海边")
- **THEN** 系统返回结构化对象,其中 `missing_required` 标出尚未确定的必填参数,且缺失字段不填入臆测值

#### Scenario: 充分信息无需缺失标记

- **WHEN** 用户提供的需求已覆盖必要参数
- **THEN** 系统返回完整 `ParsedRequirement`,且 `missing_required` 为空或省略

### Requirement: 解析结果附带当前轮动作信号

解析结果应当附带「当前轮动作」信号，用于区分用户在对话中的不同意图：补充缺失（补充）、修改已给（修改）、确认生成（确认）。

#### Scenario: 补充动作

- **WHEN** 用户消息用于补充缺失字段（如回答 AI 的追问）
- **THEN** 解析结果的动作信号为「补充」

#### Scenario: 修改动作

- **WHEN** 用户消息用于修改已给出的字段（如"改 9 月 20 日出发"）
- **THEN** 解析结果的动作信号为「修改」

#### Scenario: 确认动作

- **WHEN** 用户消息表达确认生成（如"没问题""就这样"）
- **THEN** 解析结果的动作信号为「确认」
