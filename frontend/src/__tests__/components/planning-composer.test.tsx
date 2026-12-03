import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ThreadRuntime } from '@assistant-ui/react';
import { PlanningComposer } from '@/components/trips/planning-composer';

const append = vi.fn();
const runtime = { getState: () => ({ isRunning: false }), subscribe: () => () => {}, append } as unknown as ThreadRuntime;

describe('planning composer durable queue', () => {
  beforeEach(() => { localStorage.clear(); vi.resetAllMocks(); });
  afterEach(() => { Reflect.deleteProperty(navigator, 'locks'); });

  it('inserts a newline on touch keyboards and sends only via the button', async () => {
    const mediaResult = window.matchMedia.bind(window);
    const media = vi.spyOn(window, 'matchMedia').mockImplementation((query) => ({
      ...mediaResult(query),
      matches: query.includes('pointer: coarse'),
    }));
    const user = userEvent.setup();
    try {
      render(<PlanningComposer runtime={runtime} conversationId={null} busy={false} placeholder="draft" onStop={vi.fn()} />);
      const input = screen.getByRole('textbox', { name: 'Message input' });
      await user.type(input, '厦门{Enter}两天');
      expect(input).toHaveValue('厦门\n两天');
      expect(append).not.toHaveBeenCalled();
      await user.click(screen.getByRole('button', { name: '发送' }));
      expect(append).toHaveBeenCalledExactlyOnceWith({ role: 'user', content: [{ type: 'text', text: '厦门\n两天' }] });
    } finally {
      media.mockRestore();
    }
  });

  it('keeps Enter available for queueing on touch during generation', async () => {
    const mediaResult = window.matchMedia.bind(window);
    const media = vi.spyOn(window, 'matchMedia').mockImplementation((query) => ({
      ...mediaResult(query),
      matches: query.includes('pointer: coarse'),
    }));
    try {
      const user = userEvent.setup();
      render(<PlanningComposer runtime={runtime} conversationId={null} busy placeholder="draft" onStop={vi.fn()} />);
      await user.type(screen.getByRole('textbox', { name: 'Message input' }), '再安排一个室内景点{Enter}');
      expect(screen.getByRole('textbox', { name: '待发送消息' })).toHaveValue('再安排一个室内景点');
      expect(screen.getByRole('button', { name: 'Stop generating' })).toBeVisible();
      expect(append).not.toHaveBeenCalled();
    } finally {
      media.mockRestore();
    }
  });

  it('shows only stop during generation and restores send after completion', () => {
    const props = { runtime, conversationId: 'c', placeholder: 'draft', onStop: vi.fn() };
    const view = render(<PlanningComposer {...props} busy />);
    expect(screen.getByRole('button', { name: 'Stop generating' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '发送' })).not.toBeInTheDocument();
    view.rerender(<PlanningComposer {...props} busy={false} />);
    expect(screen.queryByRole('button', { name: 'Stop generating' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: '发送' })).toBeInTheDocument();
  });

  it('stops an optimistic queued message before its storage-lock write commits', async () => {
    const writes: Array<() => void> = [];
    Object.defineProperty(navigator, 'locks', { configurable: true, value: { request: vi.fn((_name, callback) => {
      writes.push(callback);
      return Promise.resolve();
    }) } });
    const user = userEvent.setup();
    const onStop = vi.fn();
    render(<PlanningComposer runtime={runtime} conversationId="c" busy placeholder="draft" onStop={onStop} />);
    await user.type(screen.getByLabelText('Message input'), 'queued text');
    await user.keyboard('{Enter}');
    expect(screen.getByLabelText('待发送消息')).toHaveValue('queued text');
    await user.type(screen.getByLabelText('Message input'), 'draft to preserve');
    await user.click(screen.getByRole('button', { name: 'Stop generating' }));
    await act(async () => { writes.forEach((write) => write()); });
    const stored = JSON.parse(localStorage.getItem('tripilot:composer:c')!);
    expect(stored.pending).toEqual([]);
    expect(stored.saved).toEqual([expect.objectContaining({ text: 'queued text' })]);
    expect(stored.draft).toBe('draft to preserve');
    expect(append).not.toHaveBeenCalled();
    expect(onStop).toHaveBeenCalledOnce();
  });

  it('keeps cancelled texts saved when another tab edits a stale draft', async () => {
    localStorage.setItem('tripilot:composer:c', JSON.stringify({ pending: [{ id: 'old', text: 'old request' }], saved: [], draft: '' }));
    const user = userEvent.setup();
    render(<PlanningComposer runtime={runtime} conversationId="c" busy placeholder="draft" onStop={vi.fn()} />);
    localStorage.setItem('tripilot:composer:c', JSON.stringify({ pending: [], saved: [{ id: 'old', text: 'old request' }], draft: '' }));
    localStorage.setItem('tripilot:cancelled-queue:c', JSON.stringify(['old']));
    await user.type(screen.getByLabelText('Message input'), 'new draft');
    const stored = JSON.parse(localStorage.getItem('tripilot:composer:c')!);
    expect(stored.pending).toEqual([]);
    expect(stored.saved).toEqual([{ id: 'old', text: 'old request' }]);
    expect(stored.draft).toBe('new draft');
  });

  it('restores queued text when a route remount precedes its durable write', async () => {
    const writes: Array<() => void> = [];
    Object.defineProperty(navigator, 'locks', { configurable: true, value: { request: vi.fn((_name, callback) => {
      writes.push(callback);
      return Promise.resolve();
    }) } });
    const user = userEvent.setup();
    const first = render(<PlanningComposer runtime={runtime} conversationId="c" busy placeholder="draft" onStop={vi.fn()} />);
    await user.type(screen.getByLabelText('Message input'), 'next message');
    await user.keyboard('{Enter}');
    first.unmount();
    render(<PlanningComposer runtime={runtime} conversationId="c" busy placeholder="draft" onStop={vi.fn()} />);
    await act(async () => { writes.forEach((write) => write()); });
    expect(screen.getByLabelText('待发送消息')).toHaveValue('next message');
    expect(append).not.toHaveBeenCalled();
  });

});
