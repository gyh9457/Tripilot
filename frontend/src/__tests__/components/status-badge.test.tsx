// frontend/src/__tests__/components/status-badge.test.tsx
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { StatusBadge } from '@/components/trips/status-badge';

describe('StatusBadge', () => {
  it('renders draft status in Chinese', () => {
    render(<StatusBadge status="draft" />);
    expect(screen.getByText('草稿')).toBeDefined();
  });

  it('renders confirmed status in Chinese', () => {
    render(<StatusBadge status="confirmed" />);
    expect(screen.getByText('已确认')).toBeDefined();
  });

  it('renders generating status in Chinese', () => {
    render(<StatusBadge status="generating" />);
    expect(screen.getByText('生成中')).toBeDefined();
  });

  it('renders unknown status as-is', () => {
    render(<StatusBadge status="unknown" />);
    expect(screen.getByText('unknown')).toBeDefined();
  });
});
