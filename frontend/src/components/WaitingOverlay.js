import { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { Loader2, ShieldCheck, AlertCircle, RotateCcw, Clock3 } from 'lucide-react';
import { Button } from '@/components/ui/button';

const THEME_STYLES = {
  'tedx-dark': {
    backdrop: 'bg-black/90',
    glow: 'bg-[radial-gradient(ellipse_at_top,_rgba(230,43,30,0.22),_transparent_60%)]',
    card: 'bg-[#0A0A0A] border-white/15',
    bar: 'bg-brand-red',
  },
  'crimson-pulse': {
    backdrop: 'bg-[#120403]/92',
    glow: 'bg-[radial-gradient(ellipse_at_center,_rgba(230,43,30,0.34),_transparent_65%)]',
    card: 'bg-[#120707] border-brand-red/40',
    bar: 'bg-brand-ember',
  },
  'minimal-black': {
    backdrop: 'bg-black/95',
    glow: '',
    card: 'bg-[#080808] border-white/10',
    bar: 'bg-white',
  },
};

const PROCESSING_STEPS = [
  'Validating your registration details',
  'Securing your place in the queue',
  'Confirming server status safely',
];

export const WaitingOverlay = ({
  show,
  message = 'Securing your TEDx seat...',
  theme = 'tedx-dark',
  error = '',
  onRetry,
  onDismiss,
}) => {
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  useEffect(() => {
    if (!show || error) {
      setElapsedSeconds(0);
      return undefined;
    }
    const timer = setInterval(() => {
      setElapsedSeconds((prev) => prev + 1);
    }, 1000);
    return () => clearInterval(timer);
  }, [show, error]);

  if (!show) return null;

  const styles = THEME_STYLES[theme] || THEME_STYLES['tedx-dark'];
  const activeStep = Math.min(PROCESSING_STEPS.length - 1, Math.floor(elapsedSeconds / 3));
  const isSlow = !error && elapsedSeconds >= 6;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="waiting-overlay-title"
      className={`fixed inset-0 z-50 flex items-center justify-center px-4 backdrop-blur-md ${styles.backdrop}`}
    >
      {styles.glow && <div className={`pointer-events-none absolute inset-0 ${styles.glow}`} />}

      <motion.div
        initial={{ opacity: 0, scale: 0.96, y: 12 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        transition={{ duration: 0.25 }}
        className={`relative z-10 w-full max-w-md rounded-2xl border p-7 sm:p-8 text-center shadow-2xl space-y-6 ${styles.card}`}
      >
        {/* Icon */}
        <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-full border border-brand-red/35 bg-brand-red/12">
          {error ? (
            <AlertCircle className="h-8 w-8 text-red-400" aria-hidden="true" />
          ) : (
            <Loader2 className="h-8 w-8 text-brand-red animate-spin" aria-hidden="true" />
          )}
        </div>

        {/* Heading & Description */}
        <div role="status" aria-live="polite" className="space-y-2.5">
          <p className="text-[11px] font-sans font-bold uppercase tracking-[0.25em] text-brand-red">
            TEDx Amity Bengaluru
          </p>
          <h2
            id="waiting-overlay-title"
            className="font-display text-2xl sm:text-3xl font-bold text-white tracking-tight"
          >
            {error ? 'Could Not Complete Request' : message}
          </h2>
          <p className="font-sans text-sm text-white/70 leading-relaxed">
            {error
              ? error
              : 'Your registration is being processed in exact arrival order. Please keep this tab open and do not refresh or click submit again.'}
          </p>
        </div>

        {/* Animated Progress Indicator */}
        {!error && (
          <div className="space-y-4">
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/10">
              <motion.div
                className={`h-full w-2/5 rounded-full ${styles.bar}`}
                initial={{ x: '-100%' }}
                animate={{ x: '280%' }}
                transition={{ repeat: Infinity, duration: 1.5, ease: 'easeInOut' }}
              />
            </div>

            <div className="space-y-2 text-left rounded-xl border border-white/10 bg-black/60 p-4">
              {PROCESSING_STEPS.map((label, idx) => (
                <div
                  key={label}
                  className={`flex items-center gap-2.5 text-xs font-sans transition-colors ${
                    idx <= activeStep ? 'text-white/90' : 'text-white/35'
                  }`}
                >
                  <span
                    className={`h-2 w-2 rounded-full shrink-0 ${
                      idx < activeStep
                        ? 'bg-emerald-400'
                        : idx === activeStep
                          ? 'bg-brand-red animate-pulse'
                          : 'bg-white/20'
                    }`}
                  />
                  <span>{label}</span>
                </div>
              ))}
            </div>

            {isSlow && (
              <p className="inline-flex items-center justify-center gap-2 text-xs font-sans text-amber-300/90">
                <Clock3 className="h-3.5 w-3.5 shrink-0" />
                Taking longer than usual — your idempotency key keeps this request safe from duplicates.
              </p>
            )}

            <p className="inline-flex items-center justify-center gap-1.5 text-[11px] font-sans text-white/45">
              <ShieldCheck className="h-3.5 w-3.5 text-brand-red" />
              A seat is only confirmed after server verification.
            </p>
          </div>
        )}

        {/* Failure / Retry Actions */}
        {error && (
          <div className="flex flex-col sm:flex-row gap-3 pt-1">
            {onRetry && (
              <Button
                type="button"
                onClick={onRetry}
                className="flex-1 bg-brand-red hover:bg-brand-ember text-white font-bold py-5"
              >
                <RotateCcw className="w-4 h-4 mr-2" />
                Try Again Safely
              </Button>
            )}
            {onDismiss && (
              <Button
                type="button"
                onClick={onDismiss}
                variant="outline"
                className="flex-1 border-white/20 bg-black text-white hover:bg-white/10 py-5"
              >
                Review Details
              </Button>
            )}
          </div>
        )}
      </motion.div>
    </div>
  );
};
