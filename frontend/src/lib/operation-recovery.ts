import { ApiError, type OperationStatus } from '@/types';

export function operationFailed(operation: OperationStatus): boolean {
  return ['failed', 'timed_out', 'interrupted'].includes(operation.state);
}

/** Only a confirmed rejection/terminal failure allows a fresh operation identity. */
export function preserveOperationId(error: unknown): boolean {
  if (!(error instanceof ApiError)) return true;
  if (['operation_in_progress', 'generation_in_progress', 'admission_unavailable'].includes(error.code)) return true;
  if (['queue_unavailable', 'model_unavailable', 'model_quota_unavailable', 'rate_limit_unavailable',
    'external_capacity_unavailable', 'planning_failed', 'operation_timeout',
    'operation_failed', 'operation_timed_out', 'operation_interrupted', 'operation_cancelled'].includes(error.code)) return false;
  return error.status >= 500;
}

/** Read an unknown outcome before any same-ID replay. */
export async function recoverOperation<T>(
  operationId: string,
  submit: () => Promise<T>,
  lookup: (id: string) => Promise<OperationStatus>,
  recoverTrip?: (id: string) => Promise<T>,
): Promise<T> {
  let operation: OperationStatus;
  try {
    operation = await lookup(operationId);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return submit();
    throw new ApiError('暂时无法确认原操作结果', 503, 'admission_unavailable', undefined, undefined, operationId);
  }
  if (operationFailed(operation) || ['cancel_requested', 'cancelled'].includes(operation.state)) {
    throw new ApiError('原操作已结束', 409, `operation_${operation.state}`, undefined, undefined, operationId, operation.run_id ?? undefined);
  }
  if (recoverTrip && operation.trip_id) return recoverTrip(operation.trip_id);
  // Generation turns cache their complete response before dispatch, so an
  // accepted trip can be replayed without waiting for generation to finish.
  if (operation.state === 'succeeded' || (operation.trip_id && ['dispatch_pending', 'queued', 'running', 'suspect'].includes(operation.state))) return submit();
  throw new ApiError('原操作仍在处理中', 409, 'operation_in_progress', undefined, undefined, operationId, operation.run_id ?? undefined);
}

/** A lost response permits at most one automatic same-ID replay. */
export async function submitOperation<T>(
  operationId: string,
  submit: () => Promise<T>,
  lookup: (id: string) => Promise<OperationStatus>,
  recoverTrip?: (id: string) => Promise<T>,
): Promise<T> {
  try {
    return await submit();
  } catch (error) {
    if (!(error instanceof TypeError)) throw error;
    return recoverOperation(operationId, submit, lookup, recoverTrip);
  }
}
