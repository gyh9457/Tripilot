// 轻量跨组件通知：新建会话后让侧边栏列表刷新。
// 不引入全局 store / context：仅在「创建会话」这一明确动作后触发一次重拉，
// 避免 ConversationList 在挂载时只拉一次、之后永远陈旧（详见 conversation-list.tsx）。
type Listener = () => void;

const listeners = new Set<Listener>();

/** 订阅「会话列表需刷新」事件，返回取消订阅函数。 */
export function subscribeConversationsChanged(cb: Listener): () => void {
  listeners.add(cb);
  return () => {
    listeners.delete(cb);
  };
}

/** 通知所有订阅者：会话列表已变更（通常是新建了一条会话）。 */
export function notifyConversationsChanged(): void {
  for (const cb of listeners) cb();
}
