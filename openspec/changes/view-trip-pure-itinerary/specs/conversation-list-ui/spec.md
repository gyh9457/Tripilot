# conversation-list-ui Specification Deltas

## Purpose

将「会话」作为贯穿全站的一等交互主轴：以常驻会话列表（侧边栏）提供会话入口与导航，在新建对话流程中创建会话记录并关联行程，将每轮对话消息持久化到会话；会话关联行程时提供「查看行程」入口，跳转至该会话的只读行程视图（仅呈现行程内容）。

侧边栏常驻会话列表的呈现与交互由本 capability 定义（结构容器由 `app-sidebar-ui` 约束）；会话关联行程时提供「查看行程」入口，点击跳转至该行程。

## REMOVED Requirements

### Requirement: 会话只读回放呈现消息与行程

**Reason**: 续聊态（`conversation-input.tsx` 内联方案 + 可微调输入区）已完整覆盖对话历史与微调；「查看行程」只读落点收敛为纯行程视图，不再渲染消息历史。原 requirement 的「消息与行程」双职能中消息部分已无入口，按 YAGNI 移除。

**Migration**: 消息持久化由「对话消息持久化到会话」覆盖；对话历史的回看与微调由 `conversation-session`「前端会话视图可续聊」与 `conversation-input.tsx` 续聊态承接；只读视图的行程呈现由本 capability 新增的「会话只读视图呈现关联行程」承接，其行程渲染语义引用 `conversation-session`「只读会话视图渲染行程时间线」。

## ADDED Requirements

### Requirement: 会话只读视图呈现关联行程

应用应当提供会话的只读行程视图（由「查看行程」入口进入），仅渲染该会话关联行程的结构化内容（语义见 `conversation-session` 的「只读会话视图渲染行程时间线」），不渲染对话消息历史、不提供输入区。该视图由 `ConversationDetail` 承载。

#### Scenario: 关联行程时呈现行程内容

- **WHEN** 用户以只读模式打开已关联行程的会话
- **THEN** 视图呈现该行程的结构化内容（按天的行程项），不渲染对话消息历史

#### Scenario: 未关联行程时提示尚未生成行程

- **WHEN** 用户以只读模式打开未关联行程的会话
- **THEN** 视图呈现「该会话尚未生成行程」提示，不渲染消息历史、不呈现行程区块
