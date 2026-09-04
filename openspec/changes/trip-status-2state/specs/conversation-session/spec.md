# conversation-session Specification

## ADDED Requirements

### Requirement: 会话消息类型字段

系统 SHALL 为会话消息提供 `type` 字段,用于区分普通对话消息与带特殊语义的消息。普通对话消息(`role=user` / `role=assistant` 的常规内容)可不携带 `type` 或使其为空;本变更登记的 `type` 枚举值为 `GENERATION_FAILED`,用于承载生成失败消息,由 `trip-generation` 能力在生成失败时写入(详见其「生成失败写入会话消息」需求)。新增其他语义类型须在本需求中登记枚举值。

#### Scenario: 普通对话消息默认无 type

- **WHEN** 追加一条常规 `role=user` 或 `role=assistant` 的对话消息
- **THEN** 消息的 `type` 为空或默认值,消费侧按普通对话消息处理,不触发特殊逻辑

#### Scenario: 生成失败消息登记 type

- **WHEN** `trip-generation` 在生成失败时于会话写入消息
- **THEN** 该消息 `type` 设为 `GENERATION_FAILED`,消费侧据 `type` 区分失败消息与常规消息

#### Scenario: 新增语义类型须登记

- **WHEN** 需引入 `GENERATION_FAILED` 之外的消息语义类型
- **THEN** 须在本需求中登记新的 `type` 枚举值,不得写入未登记的值
