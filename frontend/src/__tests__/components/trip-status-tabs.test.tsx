// frontend/src/__tests__/components/trip-status-tabs.test.tsx
import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { TripStatusTabs } from '@/components/trips/trip-status-tabs';

describe('TripStatusTabs', () => {
  it('renders the three status tabs', () => {
    render(<TripStatusTabs value="ALL" onChange={vi.fn()} />);
    expect(screen.getByText('全部')).toBeDefined();
    expect(screen.getByText('规划中')).toBeDefined();
    expect(screen.getByText('已生成')).toBeDefined();
  });

  it('marks the active tab with selected styling', () => {
    render(<TripStatusTabs value="ALL" onChange={vi.fn()} />);
    const active = screen.getByText('全部');
    expect(active.className).toContain('bg-primary-soft');
    expect(active.className).toContain('text-primary');
    expect(active.getAttribute('aria-pressed')).toBe('true');
  });

  it('marks inactive tabs with muted styling', () => {
    render(<TripStatusTabs value="ALL" onChange={vi.fn()} />);
    const inactive = screen.getByText('规划中');
    expect(inactive.className).toContain('bg-muted');
    expect(inactive.className).toContain('text-muted-foreground');
    expect(inactive.getAttribute('aria-pressed')).toBe('false');
  });

  it('reports the clicked tab', () => {
    const onChange = vi.fn();
    render(<TripStatusTabs value="ALL" onChange={onChange} />);
    screen.getByText('已生成').click();
    expect(onChange).toHaveBeenCalledWith('GENERATED');
  });
});
