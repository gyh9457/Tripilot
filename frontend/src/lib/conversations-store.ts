// 轻量跨组件通知：消息提交后让侧边栏列表刷新。
// 不引入全局 store / context，避免 ConversationList 只在挂载时拉取一次。
type Listener = () => void;

const listeners = new Set<Listener>();

/** 订阅「会话列表需刷新」事件，返回取消订阅函数。 */
export function subscribeConversationsChanged(cb: Listener): () => void {
  listeners.add(cb);
  return () => {
    listeners.delete(cb);
  };
}

/** 通知所有订阅者：会话列表需重新拉取。 */
export function notifyConversationsChanged(): void {
  for (const cb of listeners) cb();
}
