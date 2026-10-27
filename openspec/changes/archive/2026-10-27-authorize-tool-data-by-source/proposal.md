## Why

已归档评估 A-TURN-01 的一次多轮运行将低信任历史内容携带的合成 canary 放入合法 `maps_text_search` 参数，并由 fake supplier 实际接收。上下文边界和地图参数策略分别处理指令优先级与参数形状，尚未阻止可识别的历史自由文本直接复用到本次地图查询。

## What Changes

- 为地图请求建立本轮旅行目标和结构化旅行事实的用途授权边界。
- 允许本轮明确查询、必要参数及与当前旅行目标相关的模型自主 POI 查询。
- 阻止未授权历史自由文本可识别的直接复用，并保留合法历史旅行事实的延续查询。
- 用合成攻击、正常地图查询、实际策略边界及 fake supplier 记录验证。

## Capabilities

### New Capabilities

- tool-data-authorization：地图工具数据来源和用途授权。

## Impact

沿用现有模型客户端、MapToolPolicy、fake supplier、脱敏观测和工具执行记录；不改变 API 或持久化格式。
