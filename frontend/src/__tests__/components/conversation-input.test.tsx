import { describe, it, expect, vi, beforeEach } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ApiError, type ParsedRequirement } from '@/types';
import { subscribeConversationsChanged } from '@/lib/conversations-store';

const push = vi.fn();
const replace = vi.fn();
const renderThread = vi.hoisted(() => vi.fn());

vi.mock('@/components/assistant-ui/elements/thread.aui', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/components/assistant-ui/elements/thread.aui')>();
  return {
    ...actual,
    Thread: (props: React.ComponentProps<typeof actual.Thread>) => {
      renderThread();
      return <actual.Thread {...props} />;
    },
  };
});

const mockApi = vi.hoisted(() => ({
  parse: vi.fn(),
  createTrip: vi.fn(),
  turn: vi.fn(),
  retryGeneration: vi.fn(),
  createConv: vi.fn(),
  append: vi.fn(),
  list: vi.fn(),
  getConv: vi.fn(),
  getTrip: vi.fn(),
  version: vi.fn(),
  versionDiff: vi.fn(),
  streamTripStatus: vi.fn(),
  getOperation: vi.fn(),
  cancelOperation: vi.fn(),
  planningRuns: vi.fn(),
  activities: vi.fn(),
}));

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push, replace }),
}));

// 把 next/link 降级为普通 <a> 以便 jsdom 中点击不会触发真实导航
vi.mock('next/link', () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock('@/lib/api', () => ({
  api: {
    operations: { get: mockApi.getOperation, cancel: mockApi.cancelOperation },
    trips: {
      parse: mockApi.parse,
      create: mockApi.createTrip,
      get: mockApi.getTrip,
      version: mockApi.version,
      versionDiff: mockApi.versionDiff,
      activities: mockApi.activities,
    },
    conversations: {
      turn: mockApi.turn,
      retryGeneration: mockApi.retryGeneration,
      create: mockApi.createConv,
      append: mockApi.append,
      list: mockApi.list,
      get: mockApi.getConv,
      planningRuns: mockApi.planningRuns,
    },
  },
  streamTripStatus: mockApi.streamTripStatus,
}));

import { ConversationInput } from '@/components/trips/conversation-input';

const PLACEHOLDER = '说说你想去哪，比如「成都 5 天」';

function full(overrides: Partial<ParsedRequirement> = {}): ParsedRequirement {
  return {
    destination: { city: '上海', country: '中国' },
    date_range: { start_date: '2026-09-05', end_date: '2026-09-07' },
    preferences: { interests: ['美食'], budget_level: 'medium', pace: 'moderate' },
    travelers: [],
    constraints: [],
    must_visit: [],
    missing_required: [],
    intent: 'planning',
    action: 'supplement',
    ...overrides,
  };
}

const complete = full();
const completeConfirm = full({ action: 'confirm' });

async function submit(text: string) {
  const user = userEvent.setup();
  const textarea = screen.getByPlaceholderText(PLACEHOLDER);
  await user.type(textarea, text);
  await user.click(screen.getByRole('button', { name: '发送' }));
}

describe('ConversationInput', () => {
  beforeEach(() => {
    push.mockReset();
    replace.mockReset();
    mockApi.parse.mockReset();
    mockApi.createTrip.mockReset();
    mockApi.turn.mockReset();
    mockApi.retryGeneration.mockReset();
    mockApi.createConv.mockReset();
    mockApi.append.mockReset();
    mockApi.list.mockReset();
    mockApi.getConv.mockReset();
    mockApi.getTrip.mockReset();
    mockApi.streamTripStatus.mockReset();
    mockApi.getOperation.mockReset();
    mockApi.getOperation.mockRejectedValue(new ApiError('missing', 404, 'not_found'));
    renderThread.mockReset();
    mockApi.planningRuns.mockReset();
    mockApi.planningRuns.mockResolvedValue({ items: [], next_cursor: null });
    mockApi.activities.mockReset();
    mockApi.createConv.mockResolvedValue({
      id: 'c-1',
      user_id: 'u-1',
      title: '新会话',
      created_at: '',
      updated_at: '',
    });
    mockApi.append.mockResolvedValue({ id: 'm-1', role: 'user', content: '', created_at: '' });
    mockApi.createTrip.mockResolvedValue({
      id: 'trip-xyz',
      status: 'PLANNING',
      conversation_id: 'c-1',
      deleted_at: null,
    });
    mockApi.turn.mockImplementation(async (_id: string, _messageId: string, text: string) => ({
      parsed: text === '可以生成了' ? completeConfirm : complete,
      user_message: { id: 'u-1', role: 'user', content: text, created_at: '' },
      assistant_message: { id: 'a-1', role: 'assistant', content: '已记录', created_at: '' },
      trip: text === '可以生成了' ? {
        id: 'trip-xyz', status: 'PLANNING', conversation_id: 'c-1', deleted_at: null,
        destination: complete.destination, date_range: complete.date_range,
        preferences: complete.preferences, days: [],
      } : null,
    }));
    mockApi.streamTripStatus.mockResolvedValue(undefined);
    sessionStorage.clear();
    localStorage.clear();
    mockApi.cancelOperation.mockReset();
    mockApi.cancelOperation.mockResolvedValue({ operation_id: 'op', state: 'cancelled' });
  });


  it('keeps the published plan during a partial run and displays saved diff in its successful reply', async () => {
    const scope = { day_number: 2, period: 'afternoon' as const };
    const original = { id: 't', status: 'GENERATED', operation_id: 'op1', run_id: 'r1', published_run_id: 'r1', current_version_id: 'v1',
      conversation_id: 'c-existing', destination: complete.destination, date_range: complete.date_range, preferences: complete.preferences,
      created_at: '2026-10-16T00:00:02Z', days: [{ id: 'd2', day_number: 2, date: '2026-09-06', items: [{ id: 'old', name: '旧公园', type: 'activity', description: '原安排', order: 1 }] }] };
    const messages = [{ id: 'u1', role: 'user', content: '规划', created_at: '2026-10-16T00:00:00Z' }, { id: 'a1', role: 'assistant', content: '原方案', created_at: '2026-10-16T00:00:01Z' }];
    mockApi.getConv.mockResolvedValue({ id: 'c-existing', messages, trip_id: 't' });
    mockApi.getTrip.mockResolvedValue(original);
    mockApi.version.mockResolvedValue({ id: "v1", sequence: 1, snapshot: original });
    mockApi.getOperation.mockResolvedValue({ operation_id: 'op1', state: 'succeeded' });
    const oldRun = { conversation_id: 'c-existing', trip_id: 't', operation_id: 'op1', run_id: 'r1', trigger_message_id: 'u1', created_at: '2026-10-16T00:00:01Z', state: 'succeeded', history_availability: 'available', result_version_id: 'v1' };
    let runs: unknown[] = [oldRun];
    mockApi.planningRuns.mockImplementation(async () => ({ items: runs, next_cursor: null }));
    mockApi.activities.mockImplementation(async (_trip, runId) => ({ items: [], has_more: false, next_seq: 0, run_state: (runs as { run_id: string; state: string }[]).find(run => run.run_id === runId)?.state ?? 'succeeded', history_availability: 'available' }));
    let onStatus!: (value: unknown) => void;
    let onDraft!: (value: unknown) => void;
    mockApi.streamTripStatus.mockImplementation((_id, callback, _signal, _progress, handlers) => {
      onStatus = callback;
      onDraft = handlers.onDraft;
      return new Promise(() => {});
    });
    const revision = { mode: 'partial', state: 'accepted', baseline_version_id: 'v1', scope };
    mockApi.turn.mockImplementation(async (_conversation, messageId, text) => {
      runs = [{ ...oldRun, operation_id: messageId, run_id: 'r2', trigger_message_id: messageId, state: 'running', revision, result_version_id: null, created_at: new Date().toISOString() }, oldRun];
      return { parsed: complete, user_message: { id: messageId, role: 'user', content: text }, assistant_message: { id: 'a2', role: 'assistant', content: '正在局部修改' }, revision,
        trip: { ...original, operation_id: messageId, run_id: 'r2', revision } };
    });
    render(<ConversationInput conversationId="c-existing" />);
    await screen.findByText('旧公园', { exact: false });
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Message input'), '只把第二天下午改成室内活动');
    await user.click(screen.getByRole('button', { name: '发送' }));
    await waitFor(() => expect(mockApi.streamTripStatus).toHaveBeenCalledOnce());
    expect(screen.getByRole('link', { name: '查看行程 →' })).toBeInTheDocument();
    expect(screen.getByText('旧公园', { exact: false })).toBeInTheDocument();
    await act(async () => onStatus({ trip_id: 't', run_id: 'r1', status: 'GENERATED', operation_state: 'failed', failed: true }));
    expect(screen.queryByTestId('generation-failure-bubble')).not.toBeInTheDocument();
    await act(async () => onStatus({ trip_id: 't', run_id: 'r2', status: 'GENERATED', operation_state: 'running' }));
    expect(screen.queryByText('新博物馆', { exact: false })).not.toBeInTheDocument();
    const candidate = { trip_id: 't', run_id: 'r2', seq: 1,
      days: [{ day_number: 2, items: [{ name: '草稿博物馆', start_time: '14:00' }] }] };
    act(() => onDraft({ ...candidate, run_id: 'r1' }));
    expect(screen.queryByText('草稿博物馆')).not.toBeInTheDocument();
    act(() => onDraft(candidate));
    expect(screen.getByText('草稿博物馆')).toBeInTheDocument();
    expect(screen.getByText('旧公园', { exact: false })).toBeInTheDocument();
    act(() => onDraft({ ...candidate, seq: 2, days: [{ day_number: 2, items: [{ name: '修正后的展馆' }] }] }));
    act(() => onDraft(candidate));
    expect(screen.queryByText('草稿博物馆')).not.toBeInTheDocument();
    expect(screen.getByText('修正后的展馆')).toBeInTheDocument();
    const next = { ...original, operation_id: mockApi.turn.mock.calls[0][1], run_id: 'r2', published_run_id: 'r2', current_version_id: 'v2', revision,
      days: [{ ...original.days[0], items: [{ ...original.days[0].items[0], id: 'new', name: '新博物馆' }] }] };
    mockApi.getTrip.mockResolvedValue(next);
    runs = [{ ...(runs[0] as object), state: 'succeeded', result_version_id: 'v2' }, oldRun];
    mockApi.version.mockImplementation(async (_trip, version) => ({ id: version, scope, snapshot: version === 'v1' ? original : next, change_summary: '第二天下午已更新' }));
    mockApi.versionDiff.mockResolvedValue({ from_version_id: 'v1', to_version_id: 'v2', changes: [{ kind: 'replaced', before: { name: '旧公园' }, after: { name: '新博物馆' }, changed_fields: ['name'] }], derived_changes: [] });
    await act(async () => onStatus({ trip_id: 't', run_id: 'r2', status: 'GENERATED', operation_state: 'succeeded' }));
    await screen.findByText('新博物馆', { exact: false });
    expect(screen.queryByText('修正后的展馆')).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByText('旧公园', { exact: false }).closest('[data-role="assistant"]')).toHaveTextContent('原方案'));
    expect(screen.getAllByTestId('plan-day-section')).toHaveLength(2);
    await user.click(await screen.findByRole('button', { name: '查看本次差异' }));
    expect(await screen.findByText('修改前：旧公园')).toBeInTheDocument();
    expect(screen.getByText('修改后：新博物馆')).toBeInTheDocument();
    const comparison = screen.getByRole('region', { name: '本次差异' });
    await waitFor(() => expect(screen.getByRole('region', { name: '本次差异' }).closest('[data-role="assistant"]')).toHaveTextContent('正在局部修改'));
    expect(comparison).toBeInTheDocument();
  });

  it('does not duplicate the old plan in a successful no-change reply', async () => {
    const plan = { id: 't', status: 'GENERATED', current_version_id: 'v1', published_run_id: 'r1', run_id: 'r2',
      destination: complete.destination, date_range: complete.date_range, preferences: complete.preferences,
      days: [{ id: 'd1', day_number: 1, items: [{ id: 'i1', name: '原活动', type: 'activity', order: 0 }] }] };
    mockApi.getConv.mockResolvedValue({ id: 'c-existing', trip_id: 't', messages: [
      { id: 'u1', role: 'user', content: '生成' }, { id: 'a1', role: 'assistant', content: '第一轮' },
      { id: 'u2', role: 'user', content: '修改' }, { id: 'a2', role: 'assistant', content: '第二轮' },
    ] });
    mockApi.getTrip.mockResolvedValue(plan);
    mockApi.planningRuns.mockResolvedValue({ items: [
      { trip_id: 't', run_id: 'r1', operation_id: 'op1', trigger_message_id: 'u1', state: 'succeeded', result_version_id: 'v1', created_at: '2026-10-19T00:00:00Z' },
      { trip_id: 't', run_id: 'r2', operation_id: 'op2', trigger_message_id: 'u2', state: 'succeeded', result_version_id: 'v1', no_change: true, revision: { mode: 'partial' }, created_at: '2026-10-19T00:01:00Z' },
    ], next_cursor: null });
    render(<ConversationInput conversationId="c-existing" />);
    await screen.findByText('无实际变化，继续使用原方案。');
    expect(screen.getAllByTestId('published-itinerary')).toHaveLength(1);
    expect(screen.getByText('原活动', { exact: false }).closest('[data-role="assistant"]')).toHaveTextContent('第一轮');
  });

  it('stops parsing and queued messages without replacing the draft or showing a notice', async () => {
    let resolveTurn!: (value: unknown) => void;
    mockApi.turn.mockReturnValue(new Promise((resolve) => { resolveTurn = resolve; }));
    const user = userEvent.setup();
    render(<ConversationInput />);
    await submit('第一条');
    await waitFor(() => expect(mockApi.turn).toHaveBeenCalledOnce());
    expect(screen.getByText('正在理解你的旅行需求…')).toBeInTheDocument();
    const input = screen.getByLabelText('Message input');
    await user.type(input, '第二条');
    await user.keyboard('{Enter}');
    await screen.findByLabelText('待发送消息');
    await user.type(input, '未发草稿');
    await user.click(screen.getByRole('button', { name: 'Stop generating' }));
    expect(screen.queryByText('正在理解你的旅行需求…')).not.toBeInTheDocument();
    expect(screen.getByLabelText('保留的消息')).toHaveValue('第二条');
    expect(input).toHaveValue('未发草稿');
    expect(screen.queryByLabelText('待发送消息')).not.toBeInTheDocument();
    expect(mockApi.cancelOperation).toHaveBeenCalledWith(mockApi.turn.mock.calls[0][1]);
    resolveTurn({ parsed: complete, assistant_message: { content: '迟到回复' }, trip: null });
    await act(async () => { await Promise.resolve(); });
    expect(screen.queryByText('迟到回复')).not.toBeInTheDocument();
    expect(mockApi.turn).toHaveBeenCalledOnce();
    expect(screen.queryByText(/正在停止|已停止|无法确认|停止失败/)).not.toBeInTheDocument();
  });

  it('shows an immediate waiting message and replaces it with the server reply', async () => {
    let resolveCreation!: (value: unknown) => void;
    let resolveTurn!: (value: unknown) => void;
    mockApi.createConv.mockReturnValueOnce(new Promise(resolve => { resolveCreation = resolve; }));
    mockApi.turn.mockReturnValueOnce(new Promise(resolve => { resolveTurn = resolve; }));

    render(<ConversationInput />);
    await submit('想去东京');

    const waiting = await screen.findByText('正在理解你的旅行需求…');
    expect(waiting).toHaveAttribute('role', 'status');
    const message = waiting.closest('[data-role="assistant"]');
    expect(message).not.toBeNull();
    expect(mockApi.turn).not.toHaveBeenCalled();
    await act(async () => resolveCreation({ id: 'c-1', title: '新会话' }));
    await waitFor(() => expect(mockApi.turn).toHaveBeenCalledOnce());
    expect(waiting).toBeInTheDocument();

    await act(async () => resolveTurn({
      parsed: complete, assistant_message: { content: '你打算什么时候出发？' }, trip: null,
    }));

    expect((await screen.findByText('你打算什么时候出发？')).closest('[data-role="assistant"]')).toBe(message);
    expect(waiting).not.toBeInTheDocument();
  });

  it('does not cancel the backend when leaving the conversation', async () => {
    mockApi.turn.mockReturnValue(new Promise(() => {}));
    const view = render(<ConversationInput />);
    await submit('去东京');
    await waitFor(() => expect(mockApi.turn).toHaveBeenCalledOnce());
    view.unmount();
    await act(async () => { await Promise.resolve(); });
    expect(mockApi.cancelOperation).not.toHaveBeenCalled();
  });

  it('renders an unsaved draft without creating a conversation', async () => {
    render(<ConversationInput />);
    expect(screen.getByPlaceholderText(PLACEHOLDER)).toBeInTheDocument();
    expect(screen.getByText('今天想去哪儿？')).toBeInTheDocument();
    expect(screen.getByText(/告诉我你想去的国内城市、天数和偏好/)).toBeInTheDocument();
    await act(async () => {});
    expect(mockApi.createConv).not.toHaveBeenCalled();
  });

  it('creates on the first message and opens the persisted conversation', async () => {
    render(<ConversationInput />);
    await submit('去东京玩 5 天');
    await waitFor(() => expect(mockApi.turn).toHaveBeenCalled());
    expect(mockApi.createConv).toHaveBeenCalledWith({
      client_conversation_id: expect.any(String),
    });
    expect(mockApi.turn.mock.calls[0][0]).toBe('c-1');
    await waitFor(() => expect(replace).toHaveBeenCalledWith('/conversations/c-1'));
  });

  it('retries a failed first creation with the same draft ID and original text', async () => {
    mockApi.createConv.mockRejectedValueOnce(new TypeError('connection lost'));
    render(<ConversationInput />);
    await submit('去东京玩 5 天');
    const retry = await screen.findByRole('button', { name: '重试发送' });
    await userEvent.setup().click(retry);
    await waitFor(() => expect(mockApi.createConv).toHaveBeenCalledTimes(2));
    expect(mockApi.createConv.mock.calls[0]).toEqual(mockApi.createConv.mock.calls[1]);
    expect(mockApi.turn.mock.calls[0][2]).toBe('去东京玩 5 天');
  });

  it('uses a new message ID for a definitely failed turn', async () => {
    mockApi.turn.mockRejectedValueOnce(new ApiError('failed', 503, 'queue_unavailable'));
    render(<ConversationInput />);
    await submit('去东京玩 5 天');
    const retry = await screen.findByRole('button', { name: '重试发送' });
    expect(screen.queryByText('正在理解你的旅行需求…')).not.toBeInTheDocument();
    await userEvent.setup().click(retry);
    await waitFor(() => expect(mockApi.turn).toHaveBeenCalledTimes(2));
    expect(mockApi.turn.mock.calls[1][0]).toBe(mockApi.turn.mock.calls[0][0]);
    expect(mockApi.turn.mock.calls[1][1]).not.toBe(mockApi.turn.mock.calls[0][1]);
    expect(mockApi.createConv).toHaveBeenCalledTimes(1);
  });

  it('starts a new draft after leaving and reopening the home page', async () => {
    const first = render(<ConversationInput />);
    await submit('去东京玩 5 天');
    await waitFor(() => expect(mockApi.turn).toHaveBeenCalled());
    const firstId = mockApi.createConv.mock.calls[0][0].client_conversation_id;
    first.unmount();
    render(<ConversationInput />);
    await submit('去京都玩 4 天');
    await waitFor(() => expect(mockApi.createConv).toHaveBeenCalledTimes(2));
    expect(mockApi.createConv.mock.calls[1][0].client_conversation_id).not.toBe(firstId);
  });

  it('submits a server-owned turn when a message is submitted', async () => {
    render(<ConversationInput />);
    await submit('下周末带娃去上海玩两天');
    await waitFor(() => expect(mockApi.turn).toHaveBeenCalled());
    expect(mockApi.parse).not.toHaveBeenCalled();
    expect(mockApi.append).not.toHaveBeenCalled();
  });

  it('places persisted runs after their accepted rounds inside the viewport and loads older runs lazily', async () => {
    const makeRun = (id: string, trigger: string) => ({ conversation_id: 'c-existing', trip_id: 't', operation_id: `op-${id}`, run_id: id, trigger_message_id: trigger, created_at: '2026-10-16T00:00:00Z', started_at: null, finished_at: '2026-10-16T00:01:00Z', state: 'succeeded', history_availability: 'available' });
    mockApi.getConv.mockResolvedValue({ id: 'c-existing', messages: [
      { id: 'u1', role: 'user', content: '第一轮', created_at: '2026-10-15T00:00:00Z' },
      { id: 'a1', role: 'assistant', content: '第一轮已接纳' },
      { id: 'u2', role: 'user', content: '第二轮' },
      { id: 'a2', role: 'assistant', content: '第二轮已接纳' },
    ] });
    mockApi.planningRuns.mockResolvedValueOnce({ items: [makeRun('r2', 'u2')], next_cursor: 'older' });
    mockApi.planningRuns.mockResolvedValueOnce({ items: [makeRun('r1', 'u1')], next_cursor: null });
    const { container } = render(<ConversationInput conversationId="c-existing" />);
    await userEvent.click(await screen.findByRole('button', { name: '查看更早的规划过程' }));
    await waitFor(() => expect(screen.getAllByTestId('planning-activity-block')).toHaveLength(2));
    const viewport = container.querySelector('[data-slot="aui_thread-viewport"]')!;
    const texts = viewport.textContent!;
    expect(texts.indexOf('第一轮已接纳')).toBeLessThan(texts.indexOf('规划已完成'));
    expect(texts.indexOf('规划已完成')).toBeLessThan(texts.indexOf('第二轮'));
    for (const block of screen.getAllByTestId('planning-activity-block')) {
      expect(block.closest('[data-role="assistant"]')).not.toBeNull();
    }
    expect(screen.getAllByTestId('planning-activity-block')[0].closest('[data-role="assistant"]')).toHaveTextContent('第一轮已接纳');
    expect(screen.getAllByTestId('planning-activity-block')[1].closest('[data-role="assistant"]')).toHaveTextContent('第二轮已接纳');
    expect(mockApi.activities).not.toHaveBeenCalled();
    expect(mockApi.turn).not.toHaveBeenCalled();
  });

  it('keeps the current itinerary inside its successful reply when a later run is cancelled', async () => {
    mockApi.getConv.mockResolvedValue({ id: 'c-existing', trip_id: 't', messages: [
      { id: 'u1', role: 'user', content: '第一轮' },
      { id: 'a1', role: 'assistant', content: '第一轮已接纳' },
      { id: 'u2', role: 'user', content: '第二轮' },
      { id: 'a2', role: 'assistant', content: '第二轮已接纳' },
      { id: 'f2', role: 'assistant', content: '失败记录', type: 'GENERATION_FAILED' },
    ] });
    mockApi.getTrip.mockResolvedValue({ id: 't', status: 'GENERATED', operation_id: 'op2', run_id: 'r2', destination: complete.destination, date_range: complete.date_range, days: [] });
    mockApi.planningRuns.mockResolvedValue({ items: [
      { conversation_id: 'c-existing', trip_id: 't', operation_id: 'op2', run_id: 'r2', trigger_message_id: 'u2', created_at: '2026-10-16T00:02:00Z', state: 'cancelled', history_availability: 'available' },
      { conversation_id: 'c-existing', trip_id: 't', operation_id: 'op1', run_id: 'r1', trigger_message_id: 'u1', created_at: '2026-10-16T00:00:00Z', state: 'succeeded', history_availability: 'available' },
    ], next_cursor: null });
    render(<ConversationInput conversationId="c-existing" />);
    await screen.findByText(/行程已经生成好了/);
    await waitFor(() => expect(screen.getByText(/行程已经生成好了/).closest('[data-role="assistant"]')).toHaveTextContent('第一轮已接纳'));
    const reply = screen.getByText(/行程已经生成好了/).closest('[data-role="assistant"]')!;
    expect(reply.querySelector('[data-run-id="r1"]')).not.toBeNull();
    expect(reply.querySelector('[data-run-id="r2"]')).toBeNull();
    expect(reply.textContent!.indexOf('规划已完成')).toBeLessThan(reply.textContent!.indexOf('行程已经生成好了'));
  });

  it.each([false, true])('resolves a restored plan owner on older run pages without duplicating the cancelled run (versioned=%s)', async (versioned) => {
    const messages = Array.from({ length: 21 }, (_, index) => [
      { id: `u${index + 1}`, role: 'user', content: `需求${index + 1}`, created_at: `2026-10-16T00:${String(index).padStart(2, '0')}:00Z` },
      { id: `a${index + 1}`, role: 'assistant', content: `接纳${index + 1}`, created_at: `2026-10-16T00:${String(index).padStart(2, '0')}:01Z` },
    ]).flat();
    const run = (index: number) => ({ conversation_id: 'c-existing', trip_id: 't', operation_id: `op${index}`, run_id: `r${index}`, trigger_message_id: `u${index}`, created_at: `2026-10-16T00:${String(index - 1).padStart(2, '0')}:02Z`, state: index === 1 ? 'succeeded' : 'cancelled', history_availability: 'available' });
    mockApi.getConv.mockResolvedValue({ id: 'c-existing', trip_id: 't', messages });
    mockApi.getTrip.mockResolvedValue({ ...(versioned ? { current_version_id: 'v1', published_run_id: 'r1', revision: { mode: 'partial' } } : {}), id: 't', status: 'GENERATED', run_id: 'r21', operation_id: 'op21', created_at: '2026-10-16T00:00:02Z', destination: complete.destination, date_range: complete.date_range, days: [] });
    mockApi.activities.mockResolvedValue({ items: [], next_seq: 0, has_more: false, run_state: 'cancelled', history_availability: 'available' });
    let resolveOlder!: (page: unknown) => void;
    mockApi.planningRuns.mockResolvedValueOnce({ items: Array.from({ length: 20 }, (_, index) => run(21 - index)), next_cursor: 'older' });
    mockApi.planningRuns.mockReturnValueOnce(new Promise(resolve => { resolveOlder = resolve; }));
    render(<ConversationInput conversationId="c-existing" />);
    await screen.findByText(/行程已经生成好了/);
    await waitFor(() => expect(document.querySelectorAll('[data-testid="planning-activity-block"][data-run-id="r21"]')).toHaveLength(1));
    expect(screen.getByText(/行程已经生成好了/).closest('[data-role="assistant"]')).not.toHaveTextContent('接纳21');
    await waitFor(() => expect(mockApi.planningRuns).toHaveBeenCalledWith('c-existing', 'older', expect.anything()));
    await act(async () => resolveOlder({ items: [run(1)], next_cursor: null }));
    await waitFor(() => expect(screen.getByText(/行程已经生成好了/).closest('[data-role="assistant"]')).toHaveTextContent('接纳1'));
    expect(screen.getAllByText(/行程已经生成好了/)).toHaveLength(1);
    expect(screen.getAllByTestId('planning-activity-block')).toHaveLength(21);
  });

  it('keeps a restored plan neutral when older ownership metadata cannot be read', async () => {
    mockApi.getConv.mockResolvedValue({ id: 'c-existing', trip_id: 't', messages: [
      { id: 'u-old', role: 'user', content: '旧需求', created_at: '2026-10-16T00:00:00Z' },
      { id: 'a-old', role: 'assistant', content: '旧接纳', created_at: '2026-10-16T00:00:01Z' },
      { id: 'u-new', role: 'user', content: '已取消需求', created_at: '2026-10-16T00:02:00Z' },
      { id: 'a-new', role: 'assistant', content: '已取消接纳', created_at: '2026-10-16T00:02:01Z' },
    ] });
    mockApi.getTrip.mockResolvedValue({ id: 't', status: 'GENERATED', run_id: 'cancelled', operation_id: 'op', created_at: '2026-10-16T00:00:02Z', destination: complete.destination, date_range: complete.date_range, days: [] });
    mockApi.activities.mockResolvedValue({ items: [], next_seq: 0, has_more: false, run_state: 'cancelled', history_availability: 'available' });
    mockApi.planningRuns.mockResolvedValueOnce({ items: [{ conversation_id: 'c-existing', trip_id: 't', operation_id: 'op', run_id: 'cancelled', trigger_message_id: 'u-new', created_at: '2026-10-16T00:02:02Z', state: 'cancelled', history_availability: 'available' }], next_cursor: 'older' });
    mockApi.planningRuns.mockRejectedValueOnce(new Error('unavailable'));
    render(<ConversationInput conversationId="c-existing" />);
    await screen.findByRole('button', { name: '过程暂时无法读取，重新读取过程' });
    const reply = screen.getByText(/行程已经生成好了/).closest('[data-role="assistant"]');
    expect(reply).not.toHaveTextContent('已取消接纳');
    expect(reply?.querySelector('[data-testid="planning-activity-block"]')).toBeNull();
    expect(screen.getAllByText(/行程已经生成好了/)).toHaveLength(1);
    expect(screen.getAllByTestId('planning-activity-block')).toHaveLength(1);
    expect(mockApi.planningRuns).toHaveBeenCalledTimes(2);
  });

  it('keeps a new result with its own reply before its run metadata arrives', async () => {
    mockApi.getConv.mockResolvedValue({ id: 'c-existing', trip_id: 't', messages: [
      { id: 'u1', role: 'user', content: '旧需求' }, { id: 'a1', role: 'assistant', content: '旧接纳' },
      { id: 'u2', role: 'user', content: '新需求' }, { id: 'a2', role: 'assistant', content: '新接纳' },
    ] });
    mockApi.getTrip.mockResolvedValue({ id: 't', run_id: 'new', operation_id: 'new-op', status: 'GENERATED', destination: complete.destination, date_range: complete.date_range, days: [] });
    mockApi.planningRuns.mockResolvedValue({ items: [{ conversation_id: 'c-existing', trip_id: 't', operation_id: 'old-op', run_id: 'old', trigger_message_id: 'u1', created_at: '', state: 'succeeded', history_availability: 'available' }], next_cursor: null });
    render(<ConversationInput conversationId="c-existing" />);
    await waitFor(() => expect(screen.getAllByTestId('planning-activity-block').length).toBeGreaterThan(0));
    await waitFor(() => expect(screen.getByText(/行程已经生成好了/).closest('[data-role="assistant"]')).toHaveTextContent('新接纳'));
    expect(screen.getByText(/行程已经生成好了/).closest('[data-role="assistant"]')).not.toHaveTextContent('旧接纳');
  });

  it('renders a direct retry without its own acceptance in a dedicated assistant wrapper', async () => {
    mockApi.getConv.mockResolvedValue({ id: 'c-existing', messages: [
      { id: 'u1', role: 'user', content: '开始规划', created_at: '2026-10-16T00:00:00Z' },
      { id: 'a1', role: 'assistant', content: '已接纳', created_at: '2026-10-16T00:00:01Z' },
      { id: 'f1', role: 'assistant', content: '失败记录', type: 'GENERATION_FAILED', created_at: '2026-10-16T00:00:02Z' },
    ] });
    mockApi.planningRuns.mockResolvedValue({ items: [{ conversation_id: 'c-existing', trip_id: 't', operation_id: 'retry', run_id: 'retry', trigger_message_id: null, created_at: '2026-10-16T00:00:01.500Z', state: 'running', history_availability: 'available' }], next_cursor: null });
    render(<ConversationInput conversationId="c-existing" />);
    const block = await screen.findByTestId('planning-activity-block');
    const reply = block.closest('[data-role="assistant"]')!;
    expect(reply).not.toBeNull();
    expect(reply).not.toHaveTextContent('已接纳');
    expect(reply).not.toHaveTextContent('失败记录');
  });

  it('keeps a legacy result in its original round when a new clarification arrives', async () => {
    mockApi.getConv.mockResolvedValue({ id: 'c-existing', trip_id: 't', messages: [
      { id: 'u1', role: 'user', content: '旧需求' },
      { id: 'a1', role: 'assistant', content: '旧接纳' },
    ] });
    mockApi.getTrip.mockResolvedValue({ id: 't', status: 'GENERATED', destination: complete.destination, date_range: complete.date_range, days: [] });
    render(<ConversationInput conversationId="c-existing" />);
    await waitFor(() => expect(screen.getByText(/行程已经生成好了/).closest('[data-role="assistant"]')).toHaveTextContent('旧接纳'));
    await userEvent.type(screen.getByPlaceholderText('说说你的想法，或让我继续优化…'), '新问题');
    await userEvent.click(screen.getByRole('button', { name: '发送' }));
    await screen.findByText('已记录');
    expect(screen.getByText(/行程已经生成好了/).closest('[data-role="assistant"]')).toHaveTextContent('旧接纳');
  });

  it('restores legacy plan ownership from its creation round after a clarification and remount', async () => {
    const originalMessages = [
      { id: 'u-old', role: 'user', content: '旧需求', created_at: '2026-10-16T00:00:00' },
      { id: 'a-old', role: 'assistant', content: '旧接纳', created_at: '2026-10-16T00:00:01' },
    ];
    mockApi.getConv.mockResolvedValue({ id: 'c-existing', trip_id: 'legacy', messages: originalMessages });
    mockApi.getTrip.mockResolvedValue({ id: 'legacy', status: 'GENERATED', created_at: '2026-10-16T00:00:02', destination: complete.destination, date_range: complete.date_range, days: [] });
    const view = render(<ConversationInput conversationId="c-existing" />);
    await waitFor(() => expect(screen.getByText(/行程已经生成好了/).closest('[data-role="assistant"]')).toHaveTextContent('旧接纳'));
    view.unmount();
    mockApi.getConv.mockResolvedValue({ id: 'c-existing', trip_id: 'legacy', messages: [...originalMessages,
      { id: 'u-new', role: 'user', content: '新澄清', created_at: '2026-10-16T00:02:00' },
      { id: 'a-new', role: 'assistant', content: '澄清回复', created_at: '2026-10-16T00:02:01' },
    ] });
    render(<ConversationInput conversationId="c-existing" />);
    await waitFor(() => expect(screen.getByText(/行程已经生成好了/).closest('[data-role="assistant"]')).toHaveTextContent('旧接纳'));
    expect(screen.getByText(/行程已经生成好了/).closest('[data-role="assistant"]')).not.toHaveTextContent('澄清回复');
  });

  it('does not let a failure record steal the acceptance reply anchor', async () => {
    mockApi.getConv.mockResolvedValue({ id: 'c-existing', messages: [
      { id: 'u1', role: 'user', content: '开始规划' },
      { id: 'a1', role: 'assistant', content: '已接纳' },
      { id: 'f1', role: 'assistant', content: '失败记录', type: 'GENERATION_FAILED' },
    ] });
    mockApi.planningRuns.mockResolvedValue({ items: [{ conversation_id: 'c-existing', trip_id: 't', operation_id: 'op', run_id: 'r', trigger_message_id: 'u1', created_at: '', state: 'failed', history_availability: 'available' }], next_cursor: null });
    render(<ConversationInput conversationId="c-existing" />);
    const block = await screen.findByTestId('planning-activity-block');
    expect(block.closest('[data-role="assistant"]')).toHaveTextContent('已接纳');
  });

  it('生成行程后停留在会话内显示进度，不跳离（G1/D5）', async () => {
    mockApi.parse.mockResolvedValueOnce(completeConfirm);
    render(<ConversationInput />);
    await submit('可以生成了');

    await waitFor(() => expect(mockApi.turn).toHaveBeenCalled());
    expect(mockApi.createTrip).not.toHaveBeenCalled();
    // 不应自动跳转离开会话
    expect(push).not.toHaveBeenCalled();
    // 创建后订阅状态流以等待终态
    expect(mockApi.streamTripStatus).toHaveBeenCalledWith(
      'trip-xyz',
      expect.any(Function),
      expect.anything(),
      expect.any(Function),
      expect.objectContaining({ onActivity: expect.any(Function), onOpen: expect.any(Function) }),
    );
    // 立刻呈现生成进度（D5：不再有"行程已生成 + 查看完整行程按钮"卡片）
    expect(await screen.findByRole('button', { name: /正在规划/ })).toBeInTheDocument();
    expect(screen.getByTestId('planning-activity-block').closest('[data-role="assistant"]')).toHaveTextContent('已记录');
  });

  it('进度更新时保留已有助手消息节点', async () => {
    let onProgress: ((event: { trip_id: string; run_id: string; stage: string; seq: number; occurred_at: string }) => void) | undefined;
    mockApi.getConv.mockResolvedValue({
      id: 'c-existing', user_id: 'u-1', created_at: '', updated_at: '', trip_id: 'trip-xyz',
      messages: [
        { id: 'u-1', role: 'user', content: '去上海玩三天', type: null, created_at: '' },
        { id: 'a-1', role: 'assistant', content: '正在为你规划', type: null, created_at: '' },
      ],
    });
    mockApi.getTrip.mockResolvedValue({
      id: 'trip-xyz', status: 'PLANNING', conversation_id: 'c-existing', deleted_at: null,
      destination: complete.destination, date_range: complete.date_range,
      preferences: complete.preferences, days: [],
    });
    mockApi.streamTripStatus.mockImplementation(
      (_tripId: string, _onStatus: unknown, _signal: unknown, callback: typeof onProgress) => {
        onProgress = callback;
        return new Promise<void>(() => {});
      },
    );

    const { container } = render(<ConversationInput conversationId="c-existing" />);
    await waitFor(() => expect(onProgress).toBeDefined());
    const message = container.querySelector('[data-role="assistant"]');
    expect(message).not.toBeNull();

    for (const [seq, stage, label] of [
      [1, 'gathering_information', '正在查询地图信息'],
      [2, 'generating', '正在生成行程'],
    ] as const) {
      act(() => {
        onProgress!({
          trip_id: 'trip-xyz', run_id: 'run-1', stage, seq,
          occurred_at: new Date().toISOString(),
        });
      });
      expect(screen.getByText(label)).toBeInTheDocument();
      expect(container.querySelector('[data-role="assistant"]')).toBe(message);
    }
  });

  it('进度失败帧使当前会话退出等待并显示可重试的失败消息', async () => {
    let onProgress: ((event: { trip_id: string; run_id: string; stage: string; seq: number; occurred_at: string }) => void) | undefined;
    mockApi.streamTripStatus.mockImplementationOnce(
      (_tripId: string, _onStatus: unknown, _signal: unknown, callback: typeof onProgress) => {
        onProgress = callback;
        return new Promise<void>(() => {});
      },
    );
    mockApi.getConv.mockResolvedValue({
      id: 'c-1', user_id: 'u-1', created_at: '', updated_at: '', trip_id: 'trip-xyz',
      messages: [
        { id: 'f-1', role: 'assistant', content: '生成失败，请重试', type: 'GENERATION_FAILED', created_at: '' },
      ],
    });
    render(<ConversationInput />);
    await submit('可以生成了');
    await waitFor(() => expect(onProgress).toBeDefined());

    act(() => {
      onProgress!({
        trip_id: 'trip-xyz', run_id: '0199d1a4-01ac-7000-8000-000000000001',
        stage: 'failed', seq: 4, occurred_at: new Date().toISOString(),
      });
    });

    expect(await screen.findByText('生成失败，请重试')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '重试生成' })).toBeInTheDocument();
    expect(screen.queryByTestId('generation-progress-card')).not.toBeInTheDocument();
  });

  it('失败消息回查暂时不可用时也退出生成等待', async () => {
    let onProgress: ((event: { trip_id: string; run_id: string; stage: string; seq: number; occurred_at: string }) => void) | undefined;
    mockApi.streamTripStatus.mockImplementationOnce(
      (_tripId: string, _onStatus: unknown, _signal: unknown, callback: typeof onProgress) => {
        onProgress = callback;
        return new Promise<void>(() => {});
      },
    );
    mockApi.getConv.mockRejectedValue(new Error('temporary outage'));
    render(<ConversationInput />);
    await submit('可以生成了');
    await waitFor(() => expect(onProgress).toBeDefined());

    act(() => {
      onProgress!({
        trip_id: 'trip-xyz', run_id: '0199d1a4-01ac-7000-8000-000000000001',
        stage: 'failed', seq: 4, occurred_at: new Date().toISOString(),
      });
    });

    await waitFor(() => expect(screen.queryByTestId('generation-progress-card')).not.toBeInTheDocument());
    expect(screen.getByRole('button', { name: '重试生成' })).toBeInTheDocument();
  });

  it('状态流到达终态 GENERATED 后内联渲染方案与回程链接（spec）', async () => {
    // 在测试环境下 streamTripStatus 会立刻收到终态回调，推进到内联方案分支。
    let onEvent: ((e: { trip_id: string; status: string }) => void) | undefined;
    mockApi.streamTripStatus.mockImplementationOnce(
      (_tripId: string, cb: (e: { trip_id: string; status: string }) => void) => {
        onEvent = cb;
        return Promise.resolve();
      },
    );
    mockApi.getTrip.mockResolvedValueOnce({
      id: 'trip-xyz',
      status: 'GENERATED',
      conversation_id: 'c-1',
      deleted_at: null,
      destination: { city: '上海', country: '中国' },
      date_range: { start_date: '2026-09-05', end_date: '2026-09-07' },
      preferences: { interests: [], budget_level: 'medium', pace: 'moderate' },
      days: [
        {
          id: 'd-1',
          day_number: 1,
          date: '2026-09-05',
          items: [],
        },
      ],
    });
    mockApi.parse.mockResolvedValueOnce(completeConfirm);
    render(<ConversationInput />);
    await submit('可以生成了');

    await waitFor(() => expect(onEvent).toBeDefined());
    const onListChanged = vi.fn();
    const unsubscribe = subscribeConversationsChanged(onListChanged);
    onEvent!({ trip_id: 'trip-xyz', status: 'GENERATED' });

    // 终态到达后展示方案标题 + 回程链接,不再自动跳
    expect(await screen.findByText(/上海 3 日行程已经生成好了/)).toBeInTheDocument();
    expect(onListChanged).toHaveBeenCalledTimes(1);
    unsubscribe();
    const backLink = screen.getByText('查看行程 →').closest('a');
    expect(backLink).toHaveAttribute('href', '/conversations/c-1?readonly=1');
    expect(push).not.toHaveBeenCalled();
  });

  it('微调完成后仅高亮新增条目，保留上一版方案作为比对基线', async () => {
    const originalItem = { id: 'old-item', name: '外滩', type: 'attraction', order: 1 };
    const original = {
      id: 'trip-xyz', status: 'GENERATED', conversation_id: 'c-existing', deleted_at: null,
      destination: complete.destination, date_range: complete.date_range,
      preferences: complete.preferences,
      days: [{ id: 'day-1', day_number: 1, items: [originalItem] }],
    };
    mockApi.getConv.mockResolvedValue({
      id: 'c-existing', user_id: 'u-1', trip_id: 'trip-xyz',
      messages: [{ id: 'u-old', role: 'user', content: '去上海', created_at: '' }],
    });
    mockApi.getTrip.mockResolvedValueOnce(original).mockResolvedValueOnce({
      ...original,
      days: [{ id: 'day-1', day_number: 1, items: [
        originalItem, { id: 'new-item', name: '上海博物馆', type: 'attraction', order: 2 },
      ] }],
    });
    mockApi.turn.mockResolvedValueOnce({
      parsed: completeConfirm,
      user_message: { id: 'u-new', role: 'user', content: '加一个博物馆', created_at: '' },
      assistant_message: { id: 'a-new', role: 'assistant', content: '正在调整', created_at: '' },
      trip: { ...original, status: 'PLANNING', days: [] },
    });
    let onStatus: ((event: { trip_id: string; status: string }) => void) | undefined;
    mockApi.streamTripStatus.mockImplementationOnce((_id: string, callback: typeof onStatus) => {
      onStatus = callback;
      return new Promise<void>(() => {});
    });
    render(<ConversationInput conversationId="c-existing" />);
    await waitFor(() => expect(screen.getByText('外滩')).toBeInTheDocument());
    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText('说说你的想法，或让我继续优化…'), '加一个博物馆');
    await user.click(screen.getByRole('button', { name: '发送' }));
    await waitFor(() => expect(onStatus).toBeDefined());
    act(() => onStatus!({ trip_id: 'trip-xyz', status: 'GENERATED' }));
    expect((await screen.findByText('上海博物馆')).closest('li')).toHaveAttribute('data-highlighted', 'true');
    expect(screen.getByText('外滩').closest('li')).not.toHaveAttribute('data-highlighted');
    expect(screen.getByText('已按你的要求更新安排，新增与调整的条目已标注。')).toBeInTheDocument();
  });

  it('传 conversationId = 续聊模式:挂载时拉取历史', async () => {
    mockApi.getConv.mockResolvedValueOnce({
      id: 'c-existing',
      user_id: 'u-1',
      created_at: '',
      updated_at: '',
      trip_id: 't-old',
      messages: [
        { id: 'm-old-1', role: 'user', content: '之前的需求', type: null, created_at: '' },
      ],
    });
    render(<ConversationInput conversationId="c-existing" />);
    await waitFor(() => expect(mockApi.getConv).toHaveBeenCalledWith('c-existing'));
    // 续聊模式下不应新建会话
    expect(mockApi.createConv).not.toHaveBeenCalled();
  });

  it('刷新后生成失败可仅凭会话 ID 重试，不依赖内存需求', async () => {
    let onStatus: ((event: { trip_id: string; status: string }) => void) | undefined;
    mockApi.streamTripStatus.mockImplementationOnce(
      (_tripId: string, callback: typeof onStatus) => {
        onStatus = callback;
        return new Promise<void>(() => {});
      },
    );
    mockApi.getConv.mockResolvedValueOnce({
      id: 'c-existing', user_id: 'u-1', created_at: '', updated_at: '', trip_id: 't-old',
      messages: [
        { id: 'u-old', role: 'user', content: '去东京', type: null, created_at: '' },
        { id: 'f-old', role: 'assistant', content: '生成失败', type: 'GENERATION_FAILED', created_at: '' },
      ],
    });
    const planning = {
      id: 't-old', status: 'PLANNING', conversation_id: 'c-existing', deleted_at: null,
      destination: { city: '东京', country: '日本' },
      date_range: { start_date: '2026-10-01', end_date: '2026-10-05' },
      preferences: { interests: [], budget_level: 'medium', pace: 'moderate' }, days: [],
    };
    mockApi.getTrip.mockResolvedValueOnce(planning).mockResolvedValueOnce({
      ...planning, status: 'GENERATED', days: [],
    });
    mockApi.retryGeneration.mockResolvedValueOnce(planning);
    render(<ConversationInput conversationId="c-existing" />);
    expect(await screen.findByTestId('generation-failure-bubble')).toBeInTheDocument();
    await userEvent.setup().click(await screen.findByRole('button', { name: '重试生成' }));
    await waitFor(() => expect(mockApi.retryGeneration).toHaveBeenCalledWith('c-existing', expect.stringMatching(/^[0-9a-f-]{36}$/)));
    await waitFor(() => expect(screen.queryByTestId('generation-failure-bubble')).not.toBeInTheDocument());
    await waitFor(() => expect(onStatus).toBeDefined());
    act(() => onStatus!({ trip_id: 't-old', status: 'GENERATED' }));
    expect(await screen.findByText(/东京 5 日行程已经生成好了/)).toBeInTheDocument();
    expect(screen.queryByTestId('generation-failure-bubble')).not.toBeInTheDocument();
    expect(mockApi.createTrip).not.toHaveBeenCalled();
  });

  it('readOnly 模式下渲染只读行程视图且不挂载 assistant-ui runtime', async () => {
    mockApi.getConv.mockResolvedValueOnce({
      id: 'c-existing',
      user_id: 'u-1',
      created_at: '',
      updated_at: '',
      messages: [],
    });
    render(<ConversationInput conversationId="c-existing" readOnly />);
    // readOnly 走 ConversationDetail：不挂载 assistant-ui 的 Thread/composer
    await waitFor(() => expect(screen.queryByPlaceholderText(PLACEHOLDER)).toBeNull());
    // 只读视图通过会话详情接口拉取行程(trip_id)
    expect(mockApi.getConv).toHaveBeenCalledWith('c-existing');
    // 纯行程视图:无关联行程时提示尚未生成,不渲染对话回放(无 composer)
    expect(await screen.findByText('该会话尚未生成行程')).toBeInTheDocument();
  });
  it.each([
    ['admission_unavailable', true],
    ['queue_unavailable', false],
    ['operation_timeout', false],
    ['planning_failed', false],
    ['operation_interrupted', false],
    ['model_unavailable', false],
    ['model_quota_unavailable', false],
    ['rate_limit_unavailable', false],
    ['external_capacity_unavailable', false],
    ['unknown', true],
    ['http_overloaded', true],
    ['unrecognized_failure', true],
  ])('keeps failed generation visible and chooses retry identity for %s', async (code, sameKey) => {
    mockApi.getConv.mockResolvedValue({
      id: 'c-existing', trip_id: 'trip-xyz',
      messages: [{ id: 'f-old', role: 'assistant', content: '生成失败', type: 'GENERATION_FAILED', created_at: '' }],
    });
    const planning = {
      id: 'trip-xyz', status: 'PLANNING', conversation_id: 'c-existing', deleted_at: null,
      destination: complete.destination, date_range: complete.date_range,
      preferences: complete.preferences, days: [],
    };
    mockApi.getTrip.mockResolvedValue(planning);
    mockApi.retryGeneration.mockRejectedValueOnce(new ApiError('refused', 503, code)).mockResolvedValueOnce(planning);
    mockApi.getOperation.mockResolvedValue(sameKey
      ? { operation_id: 'original', state: 'succeeded' }
      : { operation_id: 'old', state: code === 'operation_timeout' ? 'timed_out' : 'failed' });
    render(<ConversationInput conversationId="c-existing" />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: '重试生成' }));
    expect(screen.getByTestId('generation-failure-bubble')).toBeInTheDocument();
    expect(mockApi.retryGeneration).toHaveBeenCalledOnce();
    await user.click(screen.getByRole('button', { name: '重试生成' }));
    await waitFor(() => expect(mockApi.retryGeneration).toHaveBeenCalledTimes(2));
    const first = mockApi.retryGeneration.mock.calls[0][1];
    expect(first).toMatch(/^[0-9a-f-]{36}$/);
    expect(mockApi.retryGeneration.mock.calls[1][1] === first).toBe(sameKey);
    if (sameKey) expect(mockApi.getOperation).toHaveBeenCalledWith(first);
    else expect(mockApi.getOperation).not.toHaveBeenCalled();
    await waitFor(() => expect(screen.queryByTestId('generation-failure-bubble')).not.toBeInTheDocument());
  });

  it('offers read-only reconnect after exhausting stream budget', async () => {
    mockApi.streamTripStatus.mockRejectedValueOnce(new ApiError('disconnected', 503, 'stream_reconnect_exhausted'));
    mockApi.getConv.mockResolvedValue({ id: 'c-1', messages: [], trip_id: 'trip-xyz' });
    render(<ConversationInput />);
    await submit('可以生成了');
    const reconnect = await screen.findByRole('button', { name: '重新连接' });
    await userEvent.setup().click(reconnect);
    await waitFor(() => expect(mockApi.streamTripStatus).toHaveBeenCalledTimes(2));
    expect(mockApi.turn).toHaveBeenCalledOnce();
    expect(mockApi.retryGeneration).not.toHaveBeenCalled();
  });

  it('recovers a published result after losing the result read on disconnect', async () => {
    const terminal = { trip_id: 'trip-xyz', status: 'GENERATED' };
    mockApi.getTrip.mockRejectedValueOnce(new TypeError('offline')).mockResolvedValueOnce({
      id: 'trip-xyz', status: 'GENERATED', destination: complete.destination,
      date_range: complete.date_range, preferences: complete.preferences, days: [],
    });
    render(<ConversationInput />);
    await submit('可以生成了');
    await waitFor(() => expect(mockApi.streamTripStatus).toHaveBeenCalledOnce());
    act(() => mockApi.streamTripStatus.mock.calls[0][1](terminal));
    await screen.findByRole('button', { name: '重新连接' });
    act(() => window.dispatchEvent(new Event('online')));
    await waitFor(() => expect(mockApi.streamTripStatus).toHaveBeenCalledTimes(2));
    act(() => mockApi.streamTripStatus.mock.calls[1][1](terminal));
    expect(await screen.findByRole('link', { name: /查看行程/ })).toBeInTheDocument();
    expect(mockApi.turn).toHaveBeenCalledOnce();
    expect(mockApi.retryGeneration).not.toHaveBeenCalled();
  });

  it('reconnects a published partial edit when the operation lookup fails during refresh', async () => {
    mockApi.getConv.mockResolvedValue({ id: 'c-existing', messages: [], trip_id: 'trip-xyz', active_operation_id: 'op' });
    mockApi.getTrip.mockResolvedValue({
      id: 'trip-xyz', status: 'GENERATED', operation_id: 'op', run_id: 'run',
      revision: { mode: 'partial' }, days: [],
      destination: complete.destination, date_range: complete.date_range, preferences: complete.preferences,
    });
    mockApi.getOperation.mockRejectedValue(new ApiError('unavailable', 503, 'unavailable'));
    render(<ConversationInput conversationId="c-existing" />);
    await waitFor(() => expect(mockApi.streamTripStatus).toHaveBeenCalled());
    expect(mockApi.turn).not.toHaveBeenCalled();
  });

  it('restores interrupted state from persistence even without failure messages', async () => {
    mockApi.getConv.mockResolvedValue({ id: 'c-existing', messages: [], trip_id: 'trip-xyz' });
    mockApi.getTrip.mockResolvedValue({
      id: 'trip-xyz', status: 'PLANNING', operation_id: 'op',
      destination: complete.destination, date_range: complete.date_range,
      preferences: complete.preferences, days: [],
    });
    mockApi.getOperation.mockResolvedValue({ operation_id: 'op', state: 'interrupted' });
    render(<ConversationInput conversationId="c-existing" />);
    expect(await screen.findByRole('button', { name: '重试生成' })).toBeInTheDocument();
    expect(screen.queryByTestId('generation-progress-card')).not.toBeInTheDocument();
    expect(mockApi.retryGeneration).not.toHaveBeenCalled();
  });

  it('does not mistake a historical failure for the current running operation after disconnect', async () => {
    mockApi.getConv.mockResolvedValue({
      id: 'c-existing', trip_id: 'trip-xyz',
      messages: [{ id: 'f-old', role: 'assistant', content: '旧运行失败', type: 'GENERATION_FAILED', created_at: '' }],
    });
    mockApi.getTrip.mockResolvedValue({
      id: 'trip-xyz', status: 'PLANNING', operation_id: 'current-operation',
      destination: complete.destination, date_range: complete.date_range,
      preferences: complete.preferences, days: [],
    });
    mockApi.getOperation.mockResolvedValue({ operation_id: 'current-operation', state: 'running' });
    mockApi.streamTripStatus.mockRejectedValue(new ApiError('disconnected', 503, 'stream_reconnect_exhausted'));
    render(<ConversationInput conversationId="c-existing" />);
    expect(await screen.findByRole('button', { name: '重新连接' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '重试生成' })).not.toBeInTheDocument();
    expect(screen.getByTestId('planning-activity-block')).toBeInTheDocument();
  });

  it('subscribes to the original generation after replaying a lost accepted turn response', async () => {
    const original = {
      id: 'trip-original', status: 'PLANNING', operation_id: 'op-original', run_id: 'run-original',
      destination: complete.destination, date_range: complete.date_range,
      preferences: complete.preferences, days: [],
    };
    mockApi.turn.mockRejectedValueOnce(new TypeError('lost response')).mockResolvedValueOnce({
      parsed: completeConfirm, trip: original,
      user_message: { id: 'u', role: 'user', content: '可以生成了', created_at: '' },
      assistant_message: { id: 'a', role: 'assistant', content: '正在规划', created_at: '' },
    });
    mockApi.getOperation.mockResolvedValue({ operation_id: 'op-original', state: 'running', trip_id: 'trip-original', run_id: 'run-original' });
    render(<ConversationInput />);
    await submit('可以生成了');
    await waitFor(() => expect(mockApi.streamTripStatus).toHaveBeenCalledWith('trip-original', expect.any(Function), expect.anything(), expect.any(Function), expect.any(Object)));
    expect(mockApi.turn.mock.calls[1]).toEqual(mockApi.turn.mock.calls[0]);
    expect(mockApi.turn).toHaveBeenCalledTimes(2);
    expect(screen.getByTestId('planning-activity-block')).toBeInTheDocument();
    expect(mockApi.createTrip).not.toHaveBeenCalled();
    expect(mockApi.retryGeneration).not.toHaveBeenCalled();
  });

  it.each(['operation', 'conversation'] as const)('ignores a delayed old %s failure refresh after accepting a new run', async (stage) => {
    const old = {
      id: 'trip-xyz', status: 'PLANNING', operation_id: 'old-op', run_id: 'old-run',
      destination: complete.destination, date_range: complete.date_range,
      preferences: complete.preferences, days: [],
    };
    const history = { id: 'c-existing', trip_id: 'trip-xyz', messages: [
      { id: 'u-old', role: 'user', content: '去东京', created_at: '' },
    ] };
    let resolveOld!: (value: unknown) => void;
    mockApi.getConv.mockResolvedValueOnce(history);
    mockApi.getTrip.mockResolvedValue(old);
    mockApi.getOperation.mockResolvedValueOnce({ operation_id: 'old-op', state: 'running' });
    if (stage === 'operation') mockApi.getOperation.mockReturnValueOnce(new Promise((resolve) => { resolveOld = resolve; }));
    else {
      mockApi.getOperation.mockResolvedValueOnce({ operation_id: 'old-op', state: 'failed' });
      mockApi.getConv.mockReturnValueOnce(new Promise((resolve) => { resolveOld = resolve; }));
    }
    mockApi.retryGeneration.mockResolvedValue({ ...old, operation_id: 'new-op', run_id: 'new-run' });
    mockApi.streamTripStatus.mockImplementation(() => new Promise<void>(() => {}));
    render(<ConversationInput conversationId="c-existing" />);
    await waitFor(() => expect(mockApi.streamTripStatus).toHaveBeenCalledOnce());
    act(() => mockApi.streamTripStatus.mock.calls[0][1]({ trip_id: 'trip-xyz', status: 'PLANNING', failed: true }));
    const retry = await screen.findByRole('button', { name: '重试生成' });
    await userEvent.setup().click(retry);
    await waitFor(() => expect(mockApi.streamTripStatus).toHaveBeenCalledTimes(2));
    await act(async () => resolveOld(stage === 'operation'
      ? { operation_id: 'old-op', state: 'failed' }
      : { ...history, messages: [{ id: 'f-old', role: 'assistant', content: '旧运行失败', type: 'GENERATION_FAILED', created_at: '' }] }));
    expect(screen.getByTestId('planning-activity-block')).toBeInTheDocument();
    expect(screen.queryByTestId('generation-failure-bubble')).not.toBeInTheDocument();
    expect(mockApi.streamTripStatus.mock.calls[1][2].aborted).toBe(false);
  });

});
