import { useEffect, useState } from 'react';
import { Loader2, Clock3, ShieldCheck, AlertCircle, Hourglass } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { TERMINAL_STATES } from '@/hooks/useReservation';
import { getEventConfig } from '@/lib/eventConfig';

const labels = {
  WAITING: [
    'You’re in the queue',
    'Your details are saved. Available seats are offered in exact arrival order. A seat is not confirmed yet.',
  ],
  ALLOCATED: [
    'Your seat is reserved',
    'Continue to secure checkout before the reservation timer expires. Your ticket is issued only after verified payment.',
  ],
  PAYMENT_PENDING: [
    'Payment pending verification',
    'We are checking with the payment provider. Your ticket appears here only after payment is verified.',
  ],
  PAYMENT_FAILED: [
    'Payment was not completed',
    'Your seat has been released. You can join the queue again if seats remain.',
  ],
  CANCELLED: [
    'Reservation cancelled',
    'Your place has been released. You can register again if seats are available.',
  ],
  EXPIRED: [
    'Reservation expired',
    'The time to complete your reservation has ended. Join again to request an available seat.',
  ],
  RELEASED: [
    'Seat released',
    'You can join the queue again to request an available seat.',
  ],
};

const THEME_GLOW = {
  'tedx-dark': 'bg-[radial-gradient(ellipse_at_top,_rgba(230,43,30,0.16),_transparent_60%)]',
  'crimson-pulse': 'bg-[radial-gradient(ellipse_at_center,_rgba(230,43,30,0.28),_transparent_65%)]',
  'minimal-black': '',
};

export const ReservationStatus = ({ flow, event, onBack }) => {
  const { reservation, busy, error, timeOffset } = flow;
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const interval = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(interval);
  }, []);

  const waitConfig = getEventConfig(event).waiting_screen;
  const state = reservation?.state;
  const terminal = TERMINAL_STATES.has(state);
  const remaining = reservation?.expires_at
    ? Math.max(0, Math.ceil((Date.parse(reservation.expires_at) - now - timeOffset.current) / 1000))
    : null;
  const [title, description] = labels[state] || [
    waitConfig.message || 'Securing your TEDx seat...',
    'Your request is being checked. This page can recover your reservation if the connection is interrupted.',
  ];
  const isAllocated = state === 'ALLOCATED';
  const isPending = state === 'PAYMENT_PENDING';
  const Icon = isAllocated
    ? ShieldCheck
    : isPending
      ? Hourglass
      : terminal
        ? AlertCircle
        : state === 'WAITING'
          ? Clock3
          : Loader2;
  const returned = new URLSearchParams(window.location.search).has('payment');
  const fee =
    reservation?.amount_minor != null
      ? new Intl.NumberFormat('en-IN', {
          style: 'currency',
          currency: (reservation.currency || 'INR').toUpperCase(),
        }).format(reservation.amount_minor / 100)
      : null;

  const badgeText = isAllocated
    ? 'Reserved — Awaiting Payment'
    : isPending
      ? 'Payment Pending — Not Confirmed Yet'
      : state === 'WAITING'
        ? 'In Queue — Not Confirmed Yet'
        : terminal
          ? 'Action Required'
          : 'Processing Request';

  return (
    <div className="min-h-screen bg-black py-16 px-4 sm:px-6 relative overflow-hidden">
      {THEME_GLOW[waitConfig.theme] && (
        <div className={`pointer-events-none absolute inset-0 ${THEME_GLOW[waitConfig.theme]}`} />
      )}
      <div className="relative z-10 max-w-2xl mx-auto bg-[#0A0A0A] border border-white/15 rounded-2xl p-6 sm:p-10 space-y-6 shadow-2xl">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-brand-red font-bold uppercase tracking-widest text-xs sm:text-sm">
            {event.title}
          </p>
          <span
            className={`rounded-full px-3 py-1 text-[11px] font-sans font-semibold uppercase tracking-wider border ${
              isAllocated
                ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                : isPending
                  ? 'border-amber-500/40 bg-amber-500/10 text-amber-300'
                  : 'border-white/15 bg-white/5 text-white/70'
            }`}
          >
            {badgeText}
          </span>
        </div>

        <div className="w-16 h-16 rounded-full bg-brand-red/15 border border-brand-red/30 flex items-center justify-center">
          <Icon
            aria-hidden="true"
            className={`w-8 h-8 text-brand-red ${Icon === Loader2 ? 'animate-spin' : ''}`}
          />
        </div>

        <div role="status" aria-live="polite" className="space-y-3">
          <h1 className="font-display font-bold text-3xl sm:text-4xl text-white">
            {busy === 'payment' ? 'Opening secure checkout…' : title}
          </h1>
          <p className="text-white/75 text-base leading-relaxed">{description}</p>
          {state === 'WAITING' && (
            <div className="bg-black border border-white/15 p-5 rounded-xl space-y-2">
              <p className="text-white font-semibold text-xl">
                Queue position: {reservation.queue_position || 'Updating…'}
              </p>
              <p className="text-white/65 text-sm">
                {reservation.waiting_stage ||
                  'Waiting for a reserved seat to be confirmed or released. The exact wait cannot yet be estimated.'}
              </p>
              <p className="text-white/65 text-sm">
                This page updates automatically. No payment is needed while you wait.
              </p>
            </div>
          )}
          {isAllocated && remaining != null && (
            <div className="bg-brand-red/10 border border-brand-red/40 p-5 rounded-xl">
              <p className="text-white/75 text-sm">Time remaining to begin checkout</p>
              <p className="text-white font-mono text-3xl mt-1" aria-live="off">
                {Math.floor(remaining / 60)}:{String(remaining % 60).padStart(2, '0')}
              </p>
              {remaining === 0 && (
                <p className="text-white/75 mt-2">Checking reservation expiry with the server…</p>
              )}
            </div>
          )}
          {isPending && (
            <p className="text-white/70 text-sm">
              {returned ? 'You have returned from checkout. ' : ''}
              Keep this page to follow your status, or return later using this browser. Closing
              checkout does not by itself cancel a payment.
            </p>
          )}
          {fee && ['ALLOCATED', 'PAYMENT_PENDING'].includes(state) && (
            <p className="text-white font-semibold text-xl">Amount: {fee}</p>
          )}
        </div>

        {error && (
          <p
            role="alert"
            className="border border-red-500/40 bg-red-500/10 text-red-300 rounded-xl p-4"
          >
            {error}
          </p>
        )}

        <div className="flex flex-col sm:flex-row gap-3">
          {['ALLOCATED', 'PAYMENT_PENDING'].includes(state) && (
            <Button
              disabled={!!busy || (isAllocated && remaining === 0)}
              onClick={flow.startPayment}
              className="bg-brand-red hover:bg-brand-ember text-white py-6"
            >
              {busy === 'payment'
                ? 'Opening checkout…'
                : isPending
                  ? 'Resume checkout'
                  : 'Continue to payment'}
            </Button>
          )}
          {['WAITING', 'ALLOCATED', 'PAYMENT_PENDING'].includes(state) && (
            <Button
              disabled={!!busy}
              onClick={flow.cancel}
              variant="outline"
              className="border-white/20 text-white bg-black hover:bg-white/10 py-6"
            >
              {busy === 'cancel' ? 'Checking cancellation…' : 'Cancel reservation'}
            </Button>
          )}
          {terminal && state !== 'CONFIRMED' && (
            <Button
              onClick={flow.retry}
              className="bg-brand-red hover:bg-brand-ember text-white py-6"
            >
              Join again
            </Button>
          )}
          <Button
            onClick={onBack}
            variant="outline"
            className="border-white/20 text-white bg-black hover:bg-white/10 py-6"
          >
            Back to events
          </Button>
        </div>
        <p className="text-white/55 text-sm">
          Reservation recovery is saved in this browser. Use your own device and do not share its
          stored reservation credentials.
        </p>
      </div>
    </div>
  );
};
