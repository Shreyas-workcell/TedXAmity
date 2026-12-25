import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { WaitingOverlay } from './WaitingOverlay';

let root;
let container;

beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true;
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
});

test('renders nothing when show is false', async () => {
  await act(async () => {
    root.render(<WaitingOverlay show={false} />);
  });
  expect(container.textContent).toBe('');
});

test('renders waiting message and never claims seat is confirmed', async () => {
  await act(async () => {
    root.render(<WaitingOverlay show message="Securing your TEDx seat..." theme="tedx-dark" />);
  });
  expect(container.textContent).toContain('Securing your TEDx seat...');
  expect(container.textContent).toContain('A seat is only confirmed after server verification.');
});

test('renders error state with retry and dismiss actions', async () => {
  const onRetry = jest.fn();
  const onDismiss = jest.fn();
  await act(async () => {
    root.render(
      <WaitingOverlay
        show
        error="Network timeout"
        onRetry={onRetry}
        onDismiss={onDismiss}
      />
    );
  });
  expect(container.textContent).toContain('Could Not Complete Request');
  expect(container.textContent).toContain('Network timeout');
  const buttons = container.querySelectorAll('button');
  expect(buttons.length).toBe(2);
  await act(async () => {
    buttons[0].click();
    buttons[1].click();
  });
  expect(onRetry).toHaveBeenCalledTimes(1);
  expect(onDismiss).toHaveBeenCalledTimes(1);
});
