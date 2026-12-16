import { useCallback, useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { BACKEND_URL } from '@/lib/api';

export const TERMINAL_STATES = new Set(['CONFIRMED', 'PAYMENT_FAILED', 'CANCELLED', 'EXPIRED', 'RELEASED']);
export const reservationHeaders = (session) => ({
  'X-Reservation-Token': session.token,
  'Idempotency-Key': session.key,
});

export function newReservationSession() {
  const bytes = window.crypto.getRandomValues(new Uint8Array(32));
  return { token: Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join(''), key: window.crypto.randomUUID() };
}

const errorMessage = (error, fallback) =>
  typeof error.response?.data?.detail === 'string' ? error.response.data.detail : fallback;

// Only opaque access credentials are persisted. Participant and payment data stay server-side.
export function useReservation(eventId) {
  const storageKey = `tedx-reservation:${eventId}`;
  const [session, setSession] = useState(null);
  const [reservation, setReservation] = useState(null);
  const [recovering, setRecovering] = useState(true);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const busyRef = useRef(false);
  const version = useRef(0);
  const timeOffset = useRef(0);

  const save = useCallback((next) => {
    // Do not submit if recovery credentials cannot be saved before the network request.
    window.localStorage.setItem(storageKey, JSON.stringify(next));
    setSession(next);
    return next;
  }, [storageKey]);

  const accept = useCallback((data, credentials) => {
    if (!data?.id || !data?.state) throw new Error('Invalid reservation response');
    if (credentials.id !== data.id) save({ ...credentials, id: data.id });
    if (data.server_time) timeOffset.current = Date.parse(data.server_time) - Date.now();
    setReservation(data);
    setError('');
    return data;
  }, [save]);

  useEffect(() => {
    version.current += 1;
    setReservation(null);
    setError('');
    try {
      const stored = JSON.parse(window.localStorage.getItem(storageKey) || 'null');
      setSession(stored?.token && stored?.key ? stored : null);
    } catch {
      setError('Browser storage is unavailable. Enable storage to safely save and recover your reservation.');
      setSession(null);
    }
    setRecovering(false);
  }, [storageKey]);

  const read = useCallback((credentials, signal) => axios.get(
    credentials.id ? `${BACKEND_URL}/api/reservations/${credentials.id}` : `${BACKEND_URL}/api/reservations/recover`,
    { headers: reservationHeaders(credentials), params: credentials.id ? undefined : { event_id: eventId }, signal, timeout: 20000 }
  ), [eventId]);

  useEffect(() => {
    if (!session || TERMINAL_STATES.has(reservation?.state)) return undefined;
    let disposed = false;
    let timer;
    let failures = 0;
    const controller = new AbortController();
    const poll = async () => {
      if (disposed) return;
      if (!navigator.onLine || busyRef.current) {
        if (!navigator.onLine) setError('You are offline. Your place is saved; updates will resume when you reconnect.');
        timer = setTimeout(poll, 3000);
        return;
      }
      const revision = version.current;
      try {
        const response = await read(session, controller.signal);
        if (disposed) return;
        if (revision !== version.current) { timer = setTimeout(poll, 3000); return; }
        accept(response.data, session);
        failures = 0;
        if (TERMINAL_STATES.has(response.data.state)) return;
      } catch (err) {
        if (disposed || axios.isCancel(err)) return;
        // No committed request yet: preserve the same key for a safe form retry.
        if (!session.id && err.response?.status === 404) return;
        failures += 1;
        setError(errorMessage(err, 'Connection interrupted. Your reservation is saved. Retrying automatically…'));
      }
      if (!disposed) timer = setTimeout(poll, Math.min(3000 * (2 ** failures), 30000));
    };
    poll();
    return () => { disposed = true; clearTimeout(timer); controller.abort(); };
  }, [session, reservation?.state, read, accept]);

  const submit = async (payload) => {
    if (busyRef.current) return;
    busyRef.current = true;
    version.current += 1;
    setBusy('submitting');
    setError('');
    try {
      const credentials = session || save(newReservationSession());
      // Recover first after an ambiguous POST response, without submitting a new purchase.
      if (session) {
        try {
          const existing = await read(credentials);
          return accept(existing.data, credentials);
        } catch (err) {
          if (err.response?.status !== 404 || credentials.id) throw err;
        }
      }
      const response = await axios.post(`${BACKEND_URL}/api/register`, payload, {
        headers: reservationHeaders(credentials), timeout: 20000,
      });
      return accept(response.data, credentials);
    } catch (err) {
      setError(errorMessage(err, 'We could not complete the request. Your saved request can be retried safely.'));
    } finally {
      busyRef.current = false;
      setBusy('');
    }
  };

  const act = async (action) => {
    if (busyRef.current || !session?.id) return;
    busyRef.current = true;
    version.current += 1;
    setBusy(action);
    setError('');
    try {
      const response = await axios.post(`${BACKEND_URL}/api/reservations/${session.id}/${action}`, {}, {
        headers: reservationHeaders(session), timeout: 25000,
      });
      if (action === 'payment' && response.data.checkout_url) {
        const target = new URL(response.data.checkout_url);
        if (target.protocol !== 'https:') throw new Error('Invalid checkout URL');
        window.location.assign(target.href);
      } else {
        accept(response.data, session);
      }
    } catch (err) {
      setError(errorMessage(err, 'The request was interrupted. Refresh the status before trying again; your reservation is saved.'));
    } finally {
      busyRef.current = false;
      setBusy('');
      // Fetch authoritative state even when a payment initiation response was lost.
      try { const response = await read(session); accept(response.data, session); } catch { /* polling retries */ }
    }
  };

  const retry = () => {
    if (!TERMINAL_STATES.has(reservation?.state) || reservation.state === 'CONFIRMED') return;
    version.current += 1;
    window.localStorage.removeItem(storageKey);
    setSession(null);
    setReservation(null);
    setError('');
  };

  return { reservation, session, recovering, busy, error, submit, startPayment: () => act('payment'), cancel: () => act('cancel'), retry, timeOffset };
}
