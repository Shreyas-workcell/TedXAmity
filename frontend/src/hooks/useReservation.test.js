import { act } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';
import { useReservation } from './useReservation';

jest.mock('axios', () => ({ get: jest.fn(), post: jest.fn(), isCancel: () => false }));

let root;
let container;
let current;
const credentials = { token: 'a'.repeat(64), key: 'request-key', id: 'reservation-1' };
const allocation = { id: 'reservation-1', state: 'ALLOCATED', expires_at: '2026-12-16T12:00:00Z' };
const missing = { response: { status: 404 } };
function Harness() {
  current = useReservation('event-1');
  return null;
}
async function mount() {
  await act(async () => {
    root.render(<Harness />);
    await Promise.resolve();
  });
}

beforeEach(() => {
  global.IS_REACT_ACT_ENVIRONMENT = true;
  jest.useFakeTimers();
  jest.clearAllMocks();
  localStorage.clear();
  Object.defineProperty(window, 'crypto', { configurable: true, value: { randomUUID: () => 'new-key', getRandomValues: (bytes) => bytes.fill(1) } });
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  axios.get.mockRejectedValue(missing);
});
afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
  jest.useRealTimers();
});

test('persists credentials before submission and shows allocation without claiming payment success', async () => {
  axios.post.mockImplementation(async () => {
    const saved = JSON.parse(localStorage.getItem('tedx-reservation:event-1'));
    expect(saved.token).toHaveLength(64);
    expect(saved.key).toBe('new-key');
    return { data: allocation };
  });
  await mount();
  await act(async () => current.submit({ name: 'Participant', event_id: 'event-1' }));
  expect(current.reservation.state).toBe('ALLOCATED');
  expect(current.reservation.registration).toBeUndefined();
  const saved = JSON.parse(localStorage.getItem('tedx-reservation:event-1'));
  expect(saved.id).toBe('reservation-1');
  expect(saved.name).toBeUndefined();
  expect(axios.post).toHaveBeenCalledTimes(1);
});

test('refresh recovers an existing reservation using its token and never creates another purchase', async () => {
  localStorage.setItem('tedx-reservation:event-1', JSON.stringify(credentials));
  axios.get.mockResolvedValue({ data: allocation });
  await mount();
  expect(current.reservation.state).toBe('ALLOCATED');
  expect(axios.get.mock.calls[0][0]).toContain('/api/reservations/reservation-1');
  expect(axios.get.mock.calls[0][1].headers['X-Reservation-Token']).toBe(credentials.token);
  expect(axios.post).not.toHaveBeenCalled();
});

test('a lost POST response is recovered by key after refresh without storing form data', async () => {
  const { id, ...pendingCredentials } = credentials;
  localStorage.setItem('tedx-reservation:event-1', JSON.stringify(pendingCredentials));
  axios.get.mockResolvedValue({ data: allocation });
  await mount();
  expect(axios.get.mock.calls[0][0]).toContain('/api/reservations/recover');
  expect(axios.get.mock.calls[0][1].params).toEqual({ event_id: 'event-1' });
  expect(current.reservation.id).toBe(id);
  expect(axios.post).not.toHaveBeenCalled();
});

test('a browser payment redirect cannot confirm payment', async () => {
  window.history.replaceState({}, '', '/register/event-1?payment=returned');
  localStorage.setItem('tedx-reservation:event-1', JSON.stringify(credentials));
  axios.get.mockResolvedValue({ data: { ...allocation, state: 'PAYMENT_PENDING' } });
  await mount();
  expect(current.reservation.state).toBe('PAYMENT_PENDING');
  expect(current.reservation.registration).toBeUndefined();
  window.history.replaceState({}, '', '/');
});

test('polling advances waiting participant and stops after verified confirmation', async () => {
  localStorage.setItem('tedx-reservation:event-1', JSON.stringify(credentials));
  axios.get.mockResolvedValue({ data: { ...allocation, state: 'WAITING', queue_position: 1 } });
  await mount();
  expect(current.reservation.state).toBe('WAITING');
  axios.get.mockResolvedValue({ data: { ...allocation, state: 'CONFIRMED', registration: { uid: 'ticket-1' } } });
  await act(async () => jest.advanceTimersByTime(3000));
  expect(current.reservation.registration.uid).toBe('ticket-1');
  const requests = axios.get.mock.calls.length;
  await act(async () => jest.advanceTimersByTime(30000));
  expect(axios.get).toHaveBeenCalledTimes(requests);
});

test('duplicate clicks during an in-flight submission send only one request', async () => {
  let resolve;
  axios.post.mockImplementation(() => new Promise((done) => { resolve = done; }));
  await mount();
  let first;
  await act(async () => {
    first = current.submit({ event_id: 'event-1' });
    await current.submit({ event_id: 'event-1' });
  });
  expect(axios.post).toHaveBeenCalledTimes(1);
  await act(async () => { resolve({ data: allocation }); await first; });
});

test('network interruption retains credentials and retries polling', async () => {
  localStorage.setItem('tedx-reservation:event-1', JSON.stringify(credentials));
  axios.get.mockRejectedValueOnce(new Error('Disconnected')).mockResolvedValue({ data: allocation });
  await mount();
  expect(current.error).toContain('Connection interrupted');
  expect(JSON.parse(localStorage.getItem('tedx-reservation:event-1')).token).toBe(credentials.token);
  await act(async () => jest.advanceTimersByTime(6000));
  expect(current.reservation.state).toBe('ALLOCATED');
});
