import { useCallback, useEffect, useState } from 'react';
import axios from 'axios';
import {
  Save,
  Plus,
  Trash2,
  ArrowUp,
  ArrowDown,
  Loader2,
  CheckCircle2,
  AlertCircle,
  Lock,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { TicketCard } from '@/components/TicketCard';
import { BACKEND_URL } from '@/lib/api';
import {
  BENEFIT_ICON_OPTIONS,
  WAITING_THEME_OPTIONS,
  getEventConfig,
} from '@/lib/eventConfig';

const SECTION_CLASS = 'bg-[#0A0A0A] border border-white/10 rounded-2xl p-6 space-y-5';
const INPUT_CLASS = 'bg-black border-white/20 text-white placeholder:text-white/30';

const EventConfigTab = ({ token }) => {
  const [events, setEvents] = useState([]);
  const [selectedEventId, setSelectedEventId] = useState('');
  const [eventMeta, setEventMeta] = useState(null);
  const [config, setConfig] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState({ type: '', text: '' });

  const loadEvents = useCallback(async () => {
    setLoading(true);
    try {
      const res = await axios.get(`${BACKEND_URL}/api/admin/active-events`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const list = Array.isArray(res.data) ? res.data : [];
      setEvents(list);
      if (list.length > 0 && !selectedEventId) {
        const first = list[0];
        setSelectedEventId(first.id);
        setEventMeta(first);
        setConfig(getEventConfig(first));
      } else if (selectedEventId) {
        const match = list.find((ev) => ev.id === selectedEventId);
        if (match) {
          setEventMeta(match);
          setConfig(getEventConfig(match));
        }
      }
    } catch (err) {
      setStatusMessage({
        type: 'error',
        text: err.response?.data?.detail || 'Failed to load events for configuration.',
      });
    } finally {
      setLoading(false);
    }
  }, [token, selectedEventId]);

  useEffect(() => {
    loadEvents();
  }, [loadEvents]);

  const handleSelectEvent = (eventId) => {
    const match = events.find((ev) => ev.id === eventId);
    setSelectedEventId(eventId);
    setStatusMessage({ type: '', text: '' });
    if (match) {
      setEventMeta(match);
      setConfig(getEventConfig(match));
    }
  };

  const updateMeta = (field, value) => {
    setEventMeta((prev) => ({ ...prev, [field]: value }));
    setStatusMessage({ type: '', text: '' });
  };

  const updateBenefit = (index, field, value) => {
    setConfig((prev) => {
      const next = [...prev.benefits];
      next[index] = { ...next[index], [field]: value };
      return { ...prev, benefits: next };
    });
  };

  const addBenefit = () => {
    setConfig((prev) => ({
      ...prev,
      benefits: [...prev.benefits, { title: '', description: '', icon: 'gift' }],
    }));
  };

  const removeBenefit = (index) => {
    setConfig((prev) => ({
      ...prev,
      benefits: prev.benefits.filter((_, i) => i !== index),
    }));
  };

  const moveBenefit = (index, direction) => {
    setConfig((prev) => {
      const next = [...prev.benefits];
      const target = index + direction;
      if (target < 0 || target >= next.length) return prev;
      [next[index], next[target]] = [next[target], next[index]];
      return { ...prev, benefits: next };
    });
  };

  const updateTicket = (field, value) => {
    setConfig((prev) => ({
      ...prev,
      ticket: { ...prev.ticket, [field]: value },
    }));
  };

  const updateWaiting = (field, value) => {
    setConfig((prev) => ({
      ...prev,
      waiting_screen: { ...prev.waiting_screen, [field]: value },
    }));
  };

  const updateFormField = (key, field, value) => {
    setConfig((prev) => ({
      ...prev,
      form: {
        ...prev.form,
        fields: {
          ...prev.form.fields,
          [key]: { ...prev.form.fields[key], [field]: value },
        },
      },
    }));
  };

  const handleSave = async (e) => {
    e.preventDefault();
    if (!eventMeta || !config || saving) return;

    const confirmedCount = eventMeta.confirmed_seats ?? eventMeta.seats_filled ?? 0;
    const totalSeatsNum = parseInt(eventMeta.total_seats, 10);
    if (!Number.isFinite(totalSeatsNum) || totalSeatsNum < 1) {
      setStatusMessage({ type: 'error', text: 'Total capacity must be at least 1.' });
      return;
    }
    if (totalSeatsNum < confirmedCount) {
      setStatusMessage({
        type: 'error',
        text: `Total capacity cannot be reduced below existing confirmed registrations (${confirmedCount}).`,
      });
      return;
    }
    if (
      config.registration_open &&
      !config.categories.amity.enabled &&
      !config.categories.external.enabled
    ) {
      setStatusMessage({
        type: 'error',
        text: 'Enable at least one participant category while registration is open.',
      });
      return;
    }

    setSaving(true);
    setStatusMessage({ type: '', text: '' });
    try {
      const headers = { Authorization: `Bearer ${token}` };
      const eventPayload = {
        title: eventMeta.title,
        theme: eventMeta.theme,
        event_date: eventMeta.event_date,
        venue: eventMeta.venue,
        description: eventMeta.description,
        is_paid: Boolean(eventMeta.is_paid),
        fee_amount: eventMeta.fee_amount || eventMeta.amity_fee_amount || '499',
        amity_fee_amount: eventMeta.amity_fee_amount || '499',
        external_fee_amount: eventMeta.external_fee_amount || '499',
        payment_qr_url: eventMeta.payment_qr_url || null,
        payment_link: eventMeta.payment_link || null,
        upi_id: eventMeta.upi_id || null,
        total_seats: totalSeatsNum,
        seats_filled: eventMeta.seats_filled || 0,
        is_active: Boolean(eventMeta.is_active),
        registration_closes: config.registration_closes || eventMeta.registration_closes || null,
      };

      await axios.put(
        `${BACKEND_URL}/api/admin/active-events/${eventMeta.id}`,
        eventPayload,
        { headers }
      );
      await axios.put(
        `${BACKEND_URL}/api/admin/active-events/${eventMeta.id}/config`,
        { event_config: config },
        { headers }
      );

      setStatusMessage({
        type: 'success',
        text: 'Event settings and configuration saved successfully.',
      });
      await loadEvents();
    } catch (err) {
      setStatusMessage({
        type: 'error',
        text: err.response?.data?.detail || 'Failed to save event configuration.',
      });
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center py-16 text-white/60 gap-2">
        <Loader2 className="w-5 h-5 animate-spin text-brand-red" />
        <span>Loading event configuration...</span>
      </div>
    );
  }

  if (events.length === 0) {
    return (
      <div className="bg-[#0A0A0A] border border-white/10 rounded-2xl p-12 text-center text-white/60">
        No events found. Create an event in the Active Events tab first.
      </div>
    );
  }

  const confirmedCount = eventMeta?.confirmed_seats ?? eventMeta?.seats_filled ?? 0;

  return (
    <form onSubmit={handleSave} className="space-y-6">
      {/* Event Picker */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 bg-[#0A0A0A] border border-white/10 rounded-2xl p-5">
        <div className="flex-1">
          <label
            htmlFor="config-event-select"
            className="text-xs font-sans uppercase tracking-wider text-white/50 block mb-1.5"
          >
            Select Event to Configure
          </label>
          <select
            id="config-event-select"
            value={selectedEventId}
            onChange={(e) => handleSelectEvent(e.target.value)}
            className="w-full sm:max-w-md rounded-lg border border-white/20 bg-black px-3 py-2.5 text-sm text-white"
          >
            {events.map((ev) => (
              <option key={ev.id} value={ev.id}>
                {ev.title} — {ev.theme} ({ev.is_active ? 'Active' : 'Inactive'})
              </option>
            ))}
          </select>
        </div>

        <Button
          type="submit"
          disabled={saving}
          className="bg-brand-red hover:bg-brand-ember text-white font-bold px-6 py-5"
        >
          {saving ? (
            <>
              <Loader2 className="w-4 h-4 mr-2 animate-spin" />
              Saving...
            </>
          ) : (
            <>
              <Save className="w-4 h-4 mr-2" />
              Save Configuration
            </>
          )}
        </Button>
      </div>

      {statusMessage.text && (
        <div
          role={statusMessage.type === 'error' ? 'alert' : 'status'}
          className={`rounded-xl border p-4 flex items-center gap-3 text-sm font-sans ${
            statusMessage.type === 'error'
              ? 'border-red-500/40 bg-red-500/10 text-red-300'
              : 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
          }`}
        >
          {statusMessage.type === 'error' ? (
            <AlertCircle className="w-5 h-5 shrink-0" />
          ) : (
            <CheckCircle2 className="w-5 h-5 shrink-0" />
          )}
          <span>{statusMessage.text}</span>
        </div>
      )}

      {eventMeta && config && (
        <>
          {/* 1. Event Settings */}
          <section className={SECTION_CLASS}>
            <h2 className="font-display text-2xl font-bold text-white">Event Settings</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="text-xs text-white/60 mb-1 block">Event Title</label>
                <Input
                  value={eventMeta.title || ''}
                  onChange={(e) => updateMeta('title', e.target.value)}
                  required
                  className={INPUT_CLASS}
                />
              </div>
              <div>
                <label className="text-xs text-white/60 mb-1 block">Theme</label>
                <Input
                  value={eventMeta.theme || ''}
                  onChange={(e) => updateMeta('theme', e.target.value)}
                  required
                  className={INPUT_CLASS}
                />
              </div>
              <div>
                <label className="text-xs text-white/60 mb-1 block">Date</label>
                <Input
                  value={eventMeta.event_date || ''}
                  onChange={(e) => updateMeta('event_date', e.target.value)}
                  required
                  className={INPUT_CLASS}
                />
              </div>
              <div>
                <label className="text-xs text-white/60 mb-1 block">Venue</label>
                <Input
                  value={eventMeta.venue || ''}
                  onChange={(e) => updateMeta('venue', e.target.value)}
                  required
                  className={INPUT_CLASS}
                />
              </div>
              <div className="md:col-span-2">
                <label className="text-xs text-white/60 mb-1 block">Description</label>
                <Textarea
                  value={eventMeta.description || ''}
                  onChange={(e) => updateMeta('description', e.target.value)}
                  rows={3}
                  required
                  className={INPUT_CLASS}
                />
              </div>
              <label className="flex items-center gap-3 text-sm text-white/85">
                <input
                  type="checkbox"
                  checked={Boolean(eventMeta.is_active)}
                  onChange={(e) => updateMeta('is_active', e.target.checked)}
                  className="w-4 h-4 accent-red-600"
                />
                Active (event enabled on backend)
              </label>
              <label className="flex items-center gap-3 text-sm text-white/85">
                <input
                  type="checkbox"
                  checked={Boolean(config.public_visible)}
                  onChange={(e) =>
                    setConfig((prev) => ({ ...prev, public_visible: e.target.checked }))
                  }
                  className="w-4 h-4 accent-red-600"
                />
                Public Visibility (show on /register)
              </label>
            </div>
          </section>

          {/* 2. Registration & Pricing */}
          <section className={SECTION_CLASS}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-display text-2xl font-bold text-white">
                Registration &amp; Pricing
              </h2>
              <span className="text-xs font-sans text-white/50">
                Confirmed registrations: <strong className="text-white">{confirmedCount}</strong>
              </span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <label className="flex items-center gap-3 text-sm text-white/85">
                <input
                  type="checkbox"
                  checked={Boolean(config.registration_open)}
                  onChange={(e) =>
                    setConfig((prev) => ({ ...prev, registration_open: e.target.checked }))
                  }
                  className="w-4 h-4 accent-red-600"
                />
                Registration Open
              </label>
              <label className="flex items-center gap-3 text-sm text-white/85">
                <input
                  type="checkbox"
                  checked={Boolean(eventMeta.is_paid)}
                  onChange={(e) => updateMeta('is_paid', e.target.checked)}
                  className="w-4 h-4 accent-red-600"
                />
                Paid Event
              </label>
              <div>
                <label className="text-xs text-white/60 mb-1 block">
                  Total Capacity (min {Math.max(1, confirmedCount)})
                </label>
                <Input
                  type="number"
                  min={Math.max(1, confirmedCount)}
                  value={eventMeta.total_seats ?? ''}
                  onChange={(e) => updateMeta('total_seats', e.target.value)}
                  className={INPUT_CLASS}
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs text-white/60 mb-1 block">Amity Fee (₹)</label>
                  <Input
                    value={eventMeta.amity_fee_amount || ''}
                    onChange={(e) => updateMeta('amity_fee_amount', e.target.value)}
                    disabled={!eventMeta.is_paid}
                    placeholder="499"
                    className={INPUT_CLASS}
                  />
                </div>
                <div>
                  <label className="text-xs text-white/60 mb-1 block">Non-Amity Fee (₹)</label>
                  <Input
                    value={eventMeta.external_fee_amount || ''}
                    onChange={(e) => updateMeta('external_fee_amount', e.target.value)}
                    disabled={!eventMeta.is_paid}
                    placeholder="499"
                    className={INPUT_CLASS}
                  />
                </div>
              </div>
              <div>
                <label className="text-xs text-white/60 mb-1 block">
                  Registration Opens (ISO optional)
                </label>
                <Input
                  value={config.registration_opens || ''}
                  onChange={(e) =>
                    setConfig((prev) => ({ ...prev, registration_opens: e.target.value }))
                  }
                  placeholder="2026-12-20T09:00:00Z"
                  className={INPUT_CLASS}
                />
              </div>
              <div>
                <label className="text-xs text-white/60 mb-1 block">
                  Registration Closes (ISO optional)
                </label>
                <Input
                  value={config.registration_closes || ''}
                  onChange={(e) =>
                    setConfig((prev) => ({ ...prev, registration_closes: e.target.value }))
                  }
                  placeholder="2027-01-20T23:59:59Z"
                  className={INPUT_CLASS}
                />
              </div>
              <label className="flex items-center gap-3 text-sm text-white/85">
                <input
                  type="checkbox"
                  checked={Boolean(config.categories.amity.enabled)}
                  onChange={(e) =>
                    setConfig((prev) => ({
                      ...prev,
                      categories: {
                        ...prev.categories,
                        amity: { enabled: e.target.checked },
                      },
                    }))
                  }
                  className="w-4 h-4 accent-red-600"
                />
                Enable Amity Student Registration
              </label>
              <label className="flex items-center gap-3 text-sm text-white/85">
                <input
                  type="checkbox"
                  checked={Boolean(config.categories.external.enabled)}
                  onChange={(e) =>
                    setConfig((prev) => ({
                      ...prev,
                      categories: {
                        ...prev.categories,
                        external: { enabled: e.target.checked },
                      },
                    }))
                  }
                  className="w-4 h-4 accent-red-600"
                />
                Enable Non-Amity Student Registration
              </label>
            </div>
          </section>

          {/* 3. Benefits */}
          <section className={SECTION_CLASS}>
            <div className="flex items-center justify-between gap-3">
              <h2 className="font-display text-2xl font-bold text-white">Pass Benefits</h2>
              <Button
                type="button"
                variant="outline"
                onClick={addBenefit}
                className="border-white/20 text-white hover:bg-white/10"
              >
                <Plus className="w-4 h-4 mr-1.5" />
                Add Benefit
              </Button>
            </div>
            <div className="space-y-3">
              {config.benefits.map((benefit, idx) => (
                <div
                  key={idx}
                  className="grid grid-cols-1 md:grid-cols-12 gap-3 items-center bg-black/60 border border-white/10 rounded-xl p-4"
                >
                  <Input
                    value={benefit.title}
                    onChange={(e) => updateBenefit(idx, 'title', e.target.value)}
                    placeholder="Benefit title"
                    className={`md:col-span-3 ${INPUT_CLASS}`}
                  />
                  <Input
                    value={benefit.description}
                    onChange={(e) => updateBenefit(idx, 'description', e.target.value)}
                    placeholder="Short description"
                    className={`md:col-span-4 ${INPUT_CLASS}`}
                  />
                  <select
                    value={benefit.icon}
                    onChange={(e) => updateBenefit(idx, 'icon', e.target.value)}
                    className="md:col-span-3 rounded-md border border-white/20 bg-black px-3 py-2 text-sm text-white"
                  >
                    {BENEFIT_ICON_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                  <div className="md:col-span-2 flex items-center justify-end gap-1.5">
                    <Button
                      type="button"
                      size="icon"
                      variant="outline"
                      aria-label="Move benefit up"
                      onClick={() => moveBenefit(idx, -1)}
                      disabled={idx === 0}
                      className="border-white/20 h-9 w-9"
                    >
                      <ArrowUp className="w-4 h-4" />
                    </Button>
                    <Button
                      type="button"
                      size="icon"
                      variant="outline"
                      aria-label="Move benefit down"
                      onClick={() => moveBenefit(idx, 1)}
                      disabled={idx === config.benefits.length - 1}
                      className="border-white/20 h-9 w-9"
                    >
                      <ArrowDown className="w-4 h-4" />
                    </Button>
                    <Button
                      type="button"
                      size="icon"
                      variant="outline"
                      aria-label="Delete benefit"
                      onClick={() => removeBenefit(idx)}
                      className="border-red-500/50 text-red-400 hover:bg-red-500 hover:text-white h-9 w-9"
                    >
                      <Trash2 className="w-4 h-4" />
                    </Button>
                  </div>
                </div>
              ))}
              {config.benefits.length === 0 && (
                <p className="text-sm text-white/45">No benefits configured.</p>
              )}
            </div>
          </section>

          {/* 4. Ticket Theme + Live Preview */}
          <section className={SECTION_CLASS}>
            <h2 className="font-display text-2xl font-bold text-white">Ticket Customization</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="text-xs text-white/60 mb-1 block">Ticket Heading</label>
                <Input
                  value={config.ticket.heading}
                  onChange={(e) => updateTicket('heading', e.target.value)}
                  className={INPUT_CLASS}
                />
              </div>
              <div>
                <label className="text-xs text-white/60 mb-1 block">Ticket Subtitle (optional)</label>
                <Input
                  value={config.ticket.subtitle}
                  onChange={(e) => updateTicket('subtitle', e.target.value)}
                  placeholder="Amity University Bengaluru"
                  className={INPUT_CLASS}
                />
              </div>
              <div>
                <label className="text-xs text-white/60 mb-1 block">Logo URL (optional https)</label>
                <Input
                  value={config.ticket.logo_url}
                  onChange={(e) => updateTicket('logo_url', e.target.value)}
                  placeholder="https://..."
                  className={INPUT_CLASS}
                />
              </div>
              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="text-xs text-white/60 mb-1 block">Primary</label>
                  <Input
                    type="color"
                    value={config.ticket.primary_color}
                    onChange={(e) => updateTicket('primary_color', e.target.value)}
                    className="h-10 bg-black border-white/20 p-1 cursor-pointer"
                  />
                </div>
                <div>
                  <label className="text-xs text-white/60 mb-1 block">Secondary</label>
                  <Input
                    type="color"
                    value={config.ticket.secondary_color}
                    onChange={(e) => updateTicket('secondary_color', e.target.value)}
                    className="h-10 bg-black border-white/20 p-1 cursor-pointer"
                  />
                </div>
                <div>
                  <label className="text-xs text-white/60 mb-1 block">QR Panel</label>
                  <Input
                    type="color"
                    value={config.ticket.background_color}
                    onChange={(e) => updateTicket('background_color', e.target.value)}
                    className="h-10 bg-black border-white/20 p-1 cursor-pointer"
                  />
                </div>
              </div>
              <div className="md:col-span-2">
                <label className="text-xs text-white/60 mb-1 block">Admission Note</label>
                <Input
                  value={config.ticket.admission_note}
                  onChange={(e) => updateTicket('admission_note', e.target.value)}
                  className={INPUT_CLASS}
                />
              </div>
            </div>

            <div className="pt-4">
              <p className="text-xs uppercase tracking-wider text-white/45 mb-3">
                Live Ticket Preview
              </p>
              <TicketCard
                preview
                event={eventMeta}
                themeOverride={config.ticket}
                registration={{
                  name: 'Sample Participant',
                  uid: 'TEDX-PREVIEW-000001',
                  participant_category: 'amity',
                  qr_ticket_url: '',
                }}
              />
            </div>
          </section>

          {/* 5. Waiting Screen */}
          <section className={SECTION_CLASS}>
            <h2 className="font-display text-2xl font-bold text-white">Waiting Screen</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="text-xs text-white/60 mb-1 block">Waiting Message</label>
                <Input
                  value={config.waiting_screen.message}
                  onChange={(e) => updateWaiting('message', e.target.value)}
                  className={INPUT_CLASS}
                />
              </div>
              <div>
                <label className="text-xs text-white/60 mb-1 block">Theme</label>
                <select
                  value={config.waiting_screen.theme}
                  onChange={(e) => updateWaiting('theme', e.target.value)}
                  className="w-full rounded-md border border-white/20 bg-black px-3 py-2 text-sm text-white h-10"
                >
                  {WAITING_THEME_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="md:col-span-2">
                <label className="text-xs text-white/60 mb-1 block">
                  Custom Success Message
                </label>
                <Input
                  value={config.waiting_screen.success_message}
                  onChange={(e) => updateWaiting('success_message', e.target.value)}
                  className={INPUT_CLASS}
                />
              </div>
            </div>
          </section>

          {/* 6. Registration Form Fields */}
          <section className={SECTION_CLASS}>
            <div>
              <h2 className="font-display text-2xl font-bold text-white">
                Registration Form Fields
              </h2>
              <p className="text-xs text-white/55 mt-1">
                Mandatory security and identity fields (including Aadhaar) cannot be disabled.
              </p>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {Object.entries(config.form.fields).map(([key, meta]) => (
                <div
                  key={key}
                  className="bg-black/60 border border-white/10 rounded-xl p-4 space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs text-white/60">{key}</span>
                    {meta.mandatory ? (
                      <span className="inline-flex items-center gap-1 text-[11px] text-white/50">
                        <Lock className="w-3 h-3" /> Mandatory
                      </span>
                    ) : (
                      <label className="inline-flex items-center gap-1.5 text-xs text-white/80">
                        <input
                          type="checkbox"
                          checked={Boolean(meta.enabled)}
                          onChange={(e) => updateFormField(key, 'enabled', e.target.checked)}
                          className="w-3.5 h-3.5 accent-red-600"
                        />
                        Enabled
                      </label>
                    )}
                  </div>
                  <Input
                    value={meta.label}
                    onChange={(e) => updateFormField(key, 'label', e.target.value)}
                    placeholder="Field label"
                    className={INPUT_CLASS}
                  />
                </div>
              ))}
            </div>
          </section>
        </>
      )}
    </form>
  );
};

export default EventConfigTab;
