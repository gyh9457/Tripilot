# trip-generation Specification

## ADDED Requirements

### Requirement: 生成的行程应携带每日封面图

系统 SHALL 在生成行程时为每个包含 POI 的日程尽力抽取地图服务的 POI 图片地址，作为该日封面图随行程一同持久化；抽取失败时该日封面图置为 null，不阻塞行程生成（见「图片抽取须控制调用量与耗时」的兜底）。每日行程数据 SHALL 包含封面图地址字段（命名为 `cover_image`），存储地图服务 POI 图片的可访问 URL（可为空）。行程详情 API SHALL 在每日行程对象中返回该字段。

#### Scenario: 含 POI 且可取图时获得封面图

- **WHEN** 生成结果中某日包含至少一个 POI 条目且可取得可用图片地址
- **THEN** 系统为该日抽取一个地图服务 POI 图片地址并持久化为 `cover_image`

#### Scenario: 抽取失败当日封面图为空

- **WHEN** 某日含 POI 但无可用图片地址（地图工具未返回图片字段，或被截断导致不可用）
- **THEN** 该日 `cover_image` 为 null，行程仍正常生成，不翻为失败

#### Scenario: 行程详情返回每日封面图

- **WHEN** 客户端请求一个已生成行程的详情
- **THEN** 响应中每日行程对象包含其 `cover_image` 字段（有图则为 URL，无图则为 null）

### Requirement: 生成结构化计划应包含每日图片地址字段

系统 SHALL 在生成的结构化计划中将每日封面图地址作为可选字段携带，作为进入持久化的来源；字段为空表示当日无封面图。图片地址可由 planner 直接写入计划，或由生成后处理步骤从工具结果注入计划，实现路径由 design 定稿，但计划对象 SHALL 在持久化前已携带该字段。

#### Scenario: 计划对象含可选图片字段

- **WHEN** LLM 产出（或后处理组装）每日行程计划
- **THEN** 每日行程计划对象包含可选的 `cover_image` 字段

#### Scenario: 无图时字段为空

- **WHEN** 当日无可取用的图片地址
- **THEN** 该日计划对象的 `cover_image` 为空，不报错、不阻断生成

### Requirement: 前端应稳定渲染每日封面图

系统 SHALL 以不泄露来源 Referer 的方式加载外链封面图，并对 `http` 协议的图片地址做 `https` 归一；仅当图片 URL 通过基础校验（协议为 http/https 且域名落在地图服务白名单）时才加载。（具体白名单域名与地址存储形式由 design 阶段定稿；前端 `img` 元素应提供替代文本。）

#### Scenario: 加载外链图不泄露 Referer

- **WHEN** 前端渲染一个 `cover_image` 为地图服务外链地址的日封面图
- **THEN** 发出的图片请求不携带来源页面 Referer，规避防盗链 403

#### Scenario: http 地址归一为 https

- **WHEN** `cover_image` 为 `http://` 开头的地址
- **THEN** 前端以 `https://` 变体加载，避免混合内容拦截

#### Scenario: 非法 URL 不加载

- **WHEN** `cover_image` 的协议非 http/https 或域名不在地图服务白名单
- **THEN** 前端不加载该地址

### Requirement: 缺图或加载失败应回退占位

系统 SHALL 在每日行程无封面图（`cover_image` 为空）或封面图加载失败时，回退到现有占位样式，不破坏版面。

#### Scenario: 无封面图显示占位

- **WHEN** 某日 `cover_image` 为 null
- **THEN** 前端渲染该日占位样式，不显示裂图或空白块异常

#### Scenario: 图片加载失败显示占位

- **WHEN** `cover_image` 地址返回 403/404/超时等加载失败
- **THEN** 前端切换到占位样式，不长期停留在加载态或显示裂图

### Requirement: 图片抽取须控制调用量与耗时

系统 SHALL 以「不额外发起高成本调用」为优先目标抽取封面图：优先复用生成过程中地图工具已返回的搜索结果图片字段；仅当已返回结果中无可用图片地址、且当日尚无封面图时，SHALL 允许按天做有限次定向补取（每自然日至多 1 次）作为兜底，总调用量保持可预期。本需求约束调用预算；「复用已返回结果」优先路径是否成立，以 design 阶段对地图 MCP 工具结果是否含可用图片 URL 的实测为准——实测不成立时，主路径改为生成后按关键 POI 定向补取，调用预算不变。

#### Scenario: 复用搜索结果图片不额外调用

- **WHEN** 生成过程中地图工具已返回某日 POI 的图片地址
- **THEN** 系统直接采用该地址作为 `cover_image`，不为此额外发起地图调用

#### Scenario: 已返回结果无可用图片时按日有限补取

- **WHEN** 已返回结果中无某日可用图片地址且当日尚未补取
- **THEN** 系统至多对该日发起 1 次定向补取，仍失败则该日 `cover_image` 为 null（不无限重试）
