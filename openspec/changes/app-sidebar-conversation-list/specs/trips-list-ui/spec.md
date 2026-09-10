# trips-list-ui Specification Deltas

## REMOVED Requirements

### Requirement: 列表页在统一应用外壳内呈现

**Reason**: 「我的行程」列表页（`/trips`）与 Ardot 画布第 1 页（帧 `3:90`）已移除，行程资产改由来源会话经「查看行程」访问，本 requirement 失去所指。

**Migration**: 应用外壳布局由 `app-sidebar-ui` 统一约束；不再有独立的「我的行程」列表页。

### Requirement: 标题区呈现

**Reason**: 「我的行程」列表页已移除，无标题区载体。

**Migration**: 无（该页面整体退役）。

### Requirement: 状态筛选标签呈现

**Reason**: 「我的行程」列表页已移除，无筛选标签载体。

**Migration**: 会话列表（见 `app-sidebar-ui`「常驻会话列表」）不按状态筛选，全部会话常驻展示。

### Requirement: 行程卡片网格呈现

**Reason**: 「我的行程」列表页已移除，无卡片网格载体。

**Migration**: 行程的网格呈现不再作为独立列表页维护。

### Requirement: 行程卡片视觉呈现

**Reason**: 「我的行程」列表页已移除，无卡片载体。

**Migration**: 行程视觉改由会话详情视图内的行程内容区块承担。

### Requirement: 列表状态按数据分发

**Reason**: 「我的行程」列表页已移除，无状态分发载体。

**Migration**: 列表加载/空/错误态改由会话列表（侧边栏与对话页）承担。

### Requirement: 筛选状态与地址栏同步

**Reason**: 「我的行程」列表页已移除，无地址栏筛选载体。

**Migration**: 无（该页面整体退役）。

### Requirement: 行程卡片提供删除入口

**Reason**: 「我的行程」列表页已移除，无卡片删除入口载体。

**Migration**: 行程删除改由会话详情视图或领域层操作承担（不在本变更范围内细化）。

### Requirement: 列表空态不呈现规划入口按钮

**Reason**: 「我的行程」列表页已移除，无空态载体。

**Migration**: 会话列表空态（见 `app-sidebar-ui`「常驻会话列表」）不呈现通往规划对话的中间按钮，开始规划统一经「＋ 新建会话」。
