import { UtensilsCrossed, Gift } from 'lucide-react';

const PASS_BENEFITS = [
  {
    icon: UtensilsCrossed,
    title: 'Free Lunch',
    description: 'Complimentary meal provided during the event',
  },
  {
    icon: Gift,
    title: 'Complimentary Goodies',
    description: 'Exclusive event merchandise & takeaways',
  },
];

export const PassIncludes = ({ compact = false }) => {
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

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 sm:gap-4">
        {PASS_BENEFITS.map(({ icon: Icon, title, description }) => (
          <div
            key={title}
            className="group flex items-start gap-3.5 rounded-xl border border-white/10 bg-black/70 p-4 transition-all duration-200 hover:border-brand-red/50 hover:bg-black"
          >
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-brand-red/25 bg-brand-red/10 text-brand-red transition-colors duration-200 group-hover:bg-brand-red group-hover:text-white">
              <Icon className="h-5 w-5" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <h3 className="font-sans text-sm font-bold text-white leading-snug">
                {title}
              </h3>
              <p className="font-sans text-xs text-white/55 mt-1 leading-relaxed">
                {description}
              </p>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
};
