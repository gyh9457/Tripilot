import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { FileIconDisplay } from '@/components/assistant-ui/elements/file';
import { ImageZoom } from '@/components/assistant-ui/elements/image';
import {
  ReasoningRoot,
  ReasoningTrigger,
  ReasoningContent,
} from '@/components/assistant-ui/elements/reasoning';

describe('assistant element rendering', () => {
  it('updates the file icon when the MIME type changes', () => {
    const { container, rerender } = render(<FileIconDisplay mimeType="image/png" />);
    expect(container.querySelector('.lucide-image')).not.toBeNull();
    rerender(<FileIconDisplay mimeType="application/pdf" />);
    expect(container.querySelector('.lucide-file-text')).not.toBeNull();
    rerender(<FileIconDisplay />);
    expect(container.querySelector('.lucide-file')).not.toBeNull();
  });

  it('opens image zoom and restores focus and scrolling on Escape', async () => {
    const user = userEvent.setup();
    render(<ImageZoom src="data:image/png;base64,test">Preview</ImageZoom>);
    const trigger = screen.getByRole('button', { name: 'Click to zoom image' });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    await user.click(trigger);
    expect(screen.getByRole('dialog', { name: 'Zoomed image' })).toBeInTheDocument();
    expect(document.body.style.overflow).toBe('hidden');
    expect(screen.getByRole('button', { name: 'Close zoomed image' })).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(document.body.style.overflow).toBe('');
    expect(trigger).toHaveFocus();
  });

  it('opens during streaming and keeps a manual toggle after streaming ends', async () => {
    const view = (streaming: boolean) => (
      <ReasoningRoot streaming={streaming}>
        <ReasoningTrigger />
        <ReasoningContent>Reasoning text</ReasoningContent>
      </ReasoningRoot>
    );
    const { rerender } = render(view(false));
    expect(screen.getByRole('button', { name: 'Reasoning' })).toHaveAttribute(
      'aria-expanded',
      'false',
    );
    rerender(view(true));
    expect(screen.getByRole('button', { name: 'Reasoning' })).toHaveAttribute(
      'aria-expanded',
      'true',
    );
    await userEvent.setup().click(screen.getByRole('button', { name: 'Reasoning' }));
    rerender(view(false));
    expect(screen.getByRole('button', { name: 'Reasoning' })).toHaveAttribute(
      'aria-expanded',
      'false',
    );
  });

  it('captures defaultOpen only on the first render', () => {
    const view = (defaultOpen: boolean) => (
      <ReasoningRoot defaultOpen={defaultOpen}>
        <ReasoningTrigger />
        <ReasoningContent>Reasoning text</ReasoningContent>
      </ReasoningRoot>
    );
    const { rerender } = render(view(true));
    rerender(view(false));
    expect(screen.getByRole('button', { name: 'Reasoning' })).toHaveAttribute(
      'aria-expanded',
      'true',
    );
  });
});
