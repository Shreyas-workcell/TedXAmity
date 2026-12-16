import { useEffect, useState } from 'react';
import axios from 'axios';
import { Button } from '@/components/ui/button';
import { BACKEND_URL } from '@/lib/api';
import { CEREMONY_SECTIONS } from '@/hooks/useCeremonyVisibility';

const endpoint = `${BACKEND_URL}/api/admin/ceremony`;
const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;

export default function CeremonyTab({ token }) {
  const [settings, setSettings] = useState(null);
  const [times, setTimes] = useState({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    async function refresh() {
      try {
        const { data } = await axios.get(endpoint, {
          headers: { Authorization: `Bearer ${token}` }, signal: controller.signal,
        });
        if (!controller.signal.aborted) setSettings(data);
      } catch {
        if (!controller.signal.aborted) setError('Could not load ceremony settings.');
      }
    }
    refresh();
    const interval = setInterval(refresh, 5000);
    return () => {
      controller.abort();
      clearInterval(interval);
    };
  }, [token]);

  async function save(section, mode) {
    const time = mode === 'scheduled' ? new Date(times[section]) : null;
    if (time && !(time > new Date())) {
      setError('Choose a reveal time in the future.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      const { data } = await axios.put(`${endpoint}/${section}`, {
        mode, reveal_at: time?.toISOString() ?? null,
      }, { headers: { Authorization: `Bearer ${token}` } });
      setSettings(data);
    } catch (err) {
      const detail = err.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : 'Could not save ceremony settings.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="font-display text-2xl">Section Control</h2>
          <p className="mt-2 text-sm text-white/65">
            Home stays visible. Turn on ceremony mode to use the reveal plan below.
            Turning it off shows all sections and keeps your plan for later.
          </p>
        </div>
        {settings && (
          <Button disabled={saving} onClick={() => save('ceremony', settings.enabled ? 'hidden' : 'visible')}>
            {settings.enabled ? 'End ceremony mode' : 'Enable ceremony mode'}
          </Button>
        )}
      </div>
      {error && <p role="alert" className="text-red-400">{error}</p>}
      {!settings && !error && <p role="status">Loading ceremony settings…</p>}
      {settings && (
        <>
          <p className="text-sm text-white/70">
            {settings.enabled ? 'Ceremony mode is on.' : 'Ceremony mode is off. All sections are visible.'}
            {' '}Schedule times use {timezone}.
          </p>
          <ul className="space-y-3">
            {CEREMONY_SECTIONS.map(([key, label]) => {
              const section = settings.sections[key];
              return (
                <li key={key} className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-white/10 bg-white/5 p-4">
                  <div>
                    <h3 className="font-semibold">{label}</h3>
                    <p className="text-sm text-white/65">
                      {section.visible ? 'Visible now' : 'Hidden now'}
                      {section.mode === 'scheduled'
                        ? ` · Reveal set for ${new Date(section.reveal_at).toLocaleString()}`
                        : ` · Ceremony plan: ${section.mode}`}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button variant="secondary" disabled={saving} onClick={() => save(key, 'visible')}>Reveal</Button>
                    <Button variant="secondary" disabled={saving} onClick={() => save(key, 'hidden')}>Hide</Button>
                    <input
                      aria-label={`Reveal time for ${label}`}
                      type="datetime-local"
                      className="rounded border border-white/20 bg-black px-2 py-2 text-sm text-white [color-scheme:dark]"
                      value={times[key] || ''}
                      onChange={(event) => setTimes({ ...times, [key]: event.target.value })}
                    />
                    <Button variant="secondary" disabled={saving || !times[key]} onClick={() => save(key, 'scheduled')}>Schedule</Button>
                  </div>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}
