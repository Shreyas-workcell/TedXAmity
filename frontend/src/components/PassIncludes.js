import {
  UtensilsCrossed,
  Gift,
  Ticket,
  Sparkles,
  Star,
  CheckCircle2,
  Music2,
  Coffee,
  Award,
  Heart,
} from 'lucide-react';
import { DEFAULT_EVENT_CONFIG } from '@/lib/eventConfig';

const ICON_MAP = {
  utensils: UtensilsCrossed,
  gift: Gift,
  ticket: Ticket,
  sparkles: Sparkles,
  star: Star,
  check: CheckCircle2,
  music: Music2,
  coffee: Coffee,
  award: Award,
  heart: Heart,
};

export const PassIncludes = ({ compact = false, benefits }) => {
  const items = Array.isArray(benefits) ? benefits : DEFAULT_EVENT_CONFIG.benefits;

  if (items.length === 0) {
    return null;
  }

  return (
    <section
      aria-labelledby="pass-includes-heading"
      className={`rounded-2xl border border-white/10 bg-[#0A0A0A] ${
        compact ? 'p-5 sm:p-6' : 'p-6 sm:p-8'
      }`}
    >
      <div className="mb-6">
        <h2
          id="pass-includes-heading"
          className="font-display text-2xl sm:text-3xl font-bold text-white tracking-tight"
        >
          WHAT YOUR PASS INCLUDES
        </h2>
      </div>

      <div
        className={`grid grid-cols-1 ${
          items.length === 1
            ? 'sm:grid-cols-1'
            : items.length === 2 || compact
              ? 'sm:grid-cols-2'
              : 'sm:grid-cols-2 lg:grid-cols-3'
        } gap-3 sm:gap-4`}
      >
        {items.map((item, idx) => {
          const Icon = ICON_MAP[item.icon] || Gift;
          return (
            <div
              key={`${item.title}-${idx}`}
              className="group flex items-start gap-3.5 rounded-xl border border-white/10 bg-black/70 p-4 transition-all duration-200 hover:border-brand-red/50 hover:bg-black"
            >
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-brand-red/25 bg-brand-red/10 text-brand-red transition-colors duration-200 group-hover:bg-brand-red group-hover:text-white">
                <Icon className="h-5 w-5" aria-hidden="true" />
              </div>
              <div className="min-w-0">
                <h3 className="font-sans text-sm font-bold text-white leading-snug">
                  {item.title}
                </h3>
                {item.description && (
                  <p className="font-sans text-xs text-white/55 mt-1 leading-relaxed">
                    {item.description}
                  </p>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
};
