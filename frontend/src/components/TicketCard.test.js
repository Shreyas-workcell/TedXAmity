import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { TicketCard } from './TicketCard';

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

test('renders dynamic event ticket theme and never exposes Aadhaar', async () => {
  const event = {
    title: 'TEDx Amity Test',
    theme: 'Future Forward',
    event_date: 'Jan 21, 2027',
    venue: 'Auditorium',
    event_config: {
      ticket: {
        heading: 'VIP Access Pass',
        subtitle: 'Bengaluru Edition',
        primary_color: '#112233',
        secondary_color: '#000000',
        background_color: '#F5F5F5',
        logo_url: '',
        admission_note: 'Carry original unmasked Aadhaar.',
      },
    },
  };
  const registration = {
    name: 'Test Attendee',
    uid: 'TEDX-TEST-UID-001',
    participant_category: 'external',
    aadhaar_number: '123456789012',
    aadhaar_hash: 'secret-hash-should-never-render',
    qr_ticket_url: 'data:image/png;base64,AAAA',
  };

  await act(async () => {
    root.render(<TicketCard event={event} registration={registration} />);
  });

  expect(container.textContent).toContain('VIP Access Pass');
  expect(container.textContent).toContain('Bengaluru Edition');
  expect(container.textContent).toContain('Non-Amity Student');
  expect(container.textContent).toContain('TEDX-TEST-UID-001');
  expect(container.textContent).toContain('Carry original unmasked Aadhaar.');
  expect(container.textContent).not.toContain('123456789012');
  expect(container.textContent).not.toContain('secret-hash-should-never-render');
  expect(container.textContent).toContain('Download QR Ticket (PNG)');
  expect(container.textContent).toContain('Download Ticket (PDF)');
});

test('hides download buttons in preview mode', async () => {
  await act(async () => {
    root.render(
      <TicketCard
        preview
        event={{ title: 'Preview Event', theme: 'Demo' }}
        registration={{ name: 'Preview User', uid: 'TEDX-PREVIEW', participant_category: 'amity' }}
      />
    );
  });
  expect(container.querySelectorAll('button').length).toBe(0);
});
