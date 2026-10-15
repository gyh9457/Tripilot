import { ApiError } from '@/types';

export function localRecoveryTime(resetAt: string): string {
  const date = new Date(resetAt);
  return Number.isNaN(date.getTime()) ? '稍后' : date.toLocaleString();
}

export function accessErrorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return '请求失败，请稍后手动重试。';
  switch (error.code) {
    case 'operation_in_progress':
      return '原操作仍在处理中，请稍后查询或重试读取结果。';
    case 'generation_in_progress':
      return '此会话已有行程正在生成，请等待完成后再提交。';
    case 'idempotency_conflict':
      return '操作标识与这次提交冲突，请刷新会话后重新发送。';
    case 'user_concurrency_exceeded':
      return '你已有其他操作正在处理中，请等待完成后手动重试。';
    case 'system_capacity_exceeded':
    case 'external_capacity_unavailable':
      return `服务当前繁忙，请${error.retryAfter ? `等待 ${error.retryAfter} 秒后` : '稍后'}手动重试，需求已保留。`;
    case 'admission_unavailable':
      return '暂时无法确认原操作结果，请稍后用原操作查询或重试，需求已保留。';
    case 'queue_unavailable':
      return '行程任务派发失败，请稍后手动重试生成。';
    case 'operation_failed':
    case 'operation_timed_out':
    case 'operation_interrupted':
      return '原操作已失败或中断，可以手动重新尝试。';
    case 'stream_reconnect_exhausted':
      return '进度连接已断开，后台生成仍会继续。请重新连接或刷新会话查看结果。';
    case 'auth_coordination_unavailable':
      return error.message;
    case 'model_quota_exceeded':
      return `今日模型调用额度已用尽。${error.resetAt ? `可于 ${localRecoveryTime(error.resetAt)} 后手动重试。` : '请等待额度恢复后手动重试。'}额度可能在生成过程中用尽。`;
    case 'rate_limit_exceeded':
      return `请求过于频繁，请${error.retryAfter ? `等待 ${error.retryAfter} 秒后` : '稍后'}手动重试。`;
    case 'untrusted_origin':
      return '当前访问来源未获允许，请使用管理员提供的应用地址，或联系管理员。';
    case 'registration_closed':
      return '注册暂未开放，请联系管理员开通账号。';
    case 'model_account_inactive':
      return '账号已停用，请联系管理员恢复账号。';
    case 'model_actor_required':
      return '登录已失效，请重新登录。';
    // Older persisted failures may still carry this code; new calls have no input byte cap.
    case 'model_input_too_large':
      return '需求与历史内容过长，请缩短需求或新建会话后重试。';
    case 'model_unavailable':
    case 'model_quota_unavailable':
    case 'rate_limit_unavailable':
      return '服务暂不可用，请稍后手动重试；持续失败请联系管理员。';
    default:
      if (error.status === 401) return '登录已失效，请重新登录。';
      if (error.status === 403) return '当前操作未获允许，请联系管理员。';
      if (error.status === 404) return '内容不存在或无法访问，请返回会话列表。';
      if (error.status === 429) return '请求过于频繁，请稍后手动重试。';
      if (error.status === 503) return '服务暂不可用，请稍后手动重试。';
      return error.message;
  }
}

// Worker persists admission failures as a stable code prefix and safe message.
export function generationFailureMessage(content: string): { text: string; resetAt?: string } {
  const separator = content.indexOf(': ');
  if (separator < 0) return { text: content };
  const code = content.slice(0, separator);
  if (!code.startsWith('model_')) return { text: content };
  const message = content.slice(separator + 2);
  const resetAt =
    code === 'model_quota_exceeded' ? message.split('请于 ')[1]?.split(' 后重试')[0] : undefined;
  return {
    text: accessErrorMessage(
      new ApiError(message, code === 'model_quota_exceeded' ? 429 : 503, code, resetAt),
    ),
    resetAt,
  };
}
