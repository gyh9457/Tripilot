// frontend/src/__tests__/components/status-badge.test.tsx
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { StatusBadge } from '@/components/trips/status-badge';

// conversation-native-ui D3：状态收敛为 PLANNING / GENERATED 两态。
describe('StatusBadge', () => {
  it('renders PLANNING status in Chinese', () => {
    render(<StatusBadge status="PLANNING" />);
    expect(screen.getByText('规划中')).toBeDefined();
  });

  it('renders GENERATED status in Chinese', () => {
    render(<StatusBadge status="GENERATED" />);
    expect(screen.getByText('已生成')).toBeDefined();
  });
});
