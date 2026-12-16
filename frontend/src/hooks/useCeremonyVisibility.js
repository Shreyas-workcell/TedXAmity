import { useEffect, useState } from 'react';
import { BACKEND_URL } from '@/lib/api';

export const CEREMONY_SECTIONS = [
  ['about', 'About'], ['gallery', 'Gallery'], ['events', 'Past events'],
  ['speakers', 'Speakers'], ['registration', 'Registration'], ['team', 'Team'],
  ['sponsors', 'Sponsors'], ['recruitment', 'Recruitment'],
];

export function useCeremonyVisibility() {
  const [visibility, setVisibility] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    let timer;
    async function refresh() {
      try {
        const response = await fetch(`${BACKEND_URL}/api/ceremony`, {
          cache: 'no-store', signal: controller.signal,
        });
        if (response.ok && !controller.signal.aborted) {
          const next = await response.json();
          if (!controller.signal.aborted) setVisibility(next);
        }
      } catch {
        // Keep the last known display state during a connection interruption.
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(refresh, 4000);
      }
    }
    refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, []);

  return visibility;
}
