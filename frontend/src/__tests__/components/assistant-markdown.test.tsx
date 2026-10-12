import { createContext, useContext, useState, type ComponentProps } from 'react';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import {
  AssistantRuntimeProvider,
  MessagePrimitive,
  ThreadPrimitive,
  useLocalRuntime,
} from '@assistant-ui/react';
import { MarkdownText } from '@/components/assistant-ui/elements/markdown-text';

type Overrides = ComponentProps<typeof MarkdownText>['components'];
const OverridesContext = createContext<Overrides>(undefined);

function TextPart() {
  return <MarkdownText components={useContext(OverridesContext)} />;
}

function AssistantMessage() {
  return (
    <MessagePrimitive.Root>
      <MessagePrimitive.Parts components={{ Text: TextPart }} />
    </MessagePrimitive.Root>
  );
}

function Harness({ components }: { components: Overrides }) {
  const runtime = useLocalRuntime(
    { async *run() {} },
    {
      initialMessages: [{ role: 'assistant', content: [{ type: 'text', text: 'Hello' }] }],
    },
  );
  return (
    <OverridesContext.Provider value={components}>
      <AssistantRuntimeProvider runtime={runtime}>
        <ThreadPrimitive.Root>
          <ThreadPrimitive.Messages components={{ Message: AssistantMessage }} />
        </ThreadPrimitive.Root>
      </AssistantRuntimeProvider>
    </OverridesContext.Provider>
  );
}

function Paragraph({ children }: ComponentProps<'p'>) {
  const [count, setCount] = useState(0);
  return (
    <p>
      {children}
      <button onClick={() => setCount(count + 1)}>Count {count}</button>
    </p>
  );
}

function ReplacementParagraph({ children }: ComponentProps<'p'>) {
  return <p>Replacement {children}</p>;
}

describe('markdown overrides', () => {
  it('preserves custom component state for equivalent overrides and applies changed overrides', async () => {
    const { rerender } = render(<Harness components={{ p: Paragraph }} />);
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Count 0' }));
    const button = screen.getByRole('button', { name: 'Count 1' });
    rerender(<Harness components={{ p: Paragraph }} />);
    expect(screen.getByRole('button', { name: 'Count 1' })).toBe(button);
    rerender(<Harness components={{ p: ReplacementParagraph }} />);
    expect(await screen.findByText('Replacement Hello')).toBeInTheDocument();
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });
});
