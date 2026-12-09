import { useState, useEffect, useCallback } from 'react';
import axios from 'axios';
import { Download, RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { BACKEND_URL } from '@/lib/api';

const formatTime = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleString();
};

// One CSV cell. Quotes are doubled, and cells that start with = + - @ get a leading
// apostrophe so Excel never treats a student's text as a formula.
const csvCell = (value) => {
  let text = String(value ?? '');
  if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
};

const AttendanceTab = ({ token }) => {
  const [events, setEvents] = useState([]);
  const [eventId, setEventId] = useState('');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const loadEvents = async () => {
      try {
        const res = await axios.get(`${BACKEND_URL}/api/scanner/events`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        setEvents(res.data);
      } catch (err) {
        console.error('Could not load events:', err);
        setError('Could not load the events list.');
      }
    };
    loadEvents();
  }, [token]);

  const loadAttendance = useCallback(
    async (id) => {
      if (!id) {
        setData(null);
        return;
      }
      setLoading(true);
      setError('');
      try {
        const res = await axios.get(`${BACKEND_URL}/api/admin/attendance`, {
          headers: { Authorization: `Bearer ${token}` },
          params: { event_id: id },
        });
        setData(res.data);
      } catch (err) {
        console.error('Could not load attendance:', err);
        setData(null);
        setError(err?.response?.data?.detail || 'Could not load attendance. Please try again.');
      } finally {
        setLoading(false);
      }
    },
    [token]
  );

  useEffect(() => {
    loadAttendance(eventId);
  }, [eventId, loadAttendance]);

  const downloadCsv = () => {
    if (!data) return;
    const header = ['S.No', 'Name', 'Enrollment Number', 'Course', 'School', 'Check-in Time'];
    const rows = data.attendees.map((a, i) => [
      i + 1,
      a.name,
      a.enrollment_number,
      a.course,
      a.school,
      formatTime(a.scanned_at),
    ]);
    // The leading \uFEFF makes Excel read names in any language correctly.
    const csv = '\uFEFF' + [header, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n');
    const eventTitle = events.find((e) => e.id === eventId)?.title || 'event';
    const safeTitle = eventTitle.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
    const today = new Date().toISOString().slice(0, 10);

    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `attendance-${safeTitle || 'event'}-${today}.csv`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const card = 'bg-[#0A0A0A] border border-white/10 rounded-xl p-5';

  return (
    <div className="space-y-6 max-w-5xl">
      <h2 className="font-display text-2xl font-bold text-white">Attendance</h2>

      {error && (
        <div className="bg-red-500/10 border border-red-500/40 text-red-200 text-sm rounded-xl p-4">{error}</div>
      )}

      <div className={card}>
        <p className="text-white/60 text-sm mb-2">Choose the event</p>
        <div className="flex flex-wrap items-center gap-3">
          <select
            value={eventId}
            onChange={(e) => setEventId(e.target.value)}
            className="bg-black border border-white/20 text-white rounded-md px-3 py-2 text-sm min-w-[16rem]"
          >
            <option value="">Select an event...</option>
            {events.map((ev) => (
              <option key={ev.id} value={ev.id}>
                {ev.title || ev.theme}
                {ev.event_date ? ` - ${ev.event_date}` : ''}
              </option>
            ))}
          </select>
          <Button
            onClick={() => loadAttendance(eventId)}
            disabled={!eventId || loading}
            variant="outline"
            size="sm"
            className="border-white/20 text-white"
          >
            <RefreshCw className={`w-4 h-4 mr-2 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
          <Button
            onClick={downloadCsv}
            disabled={!data || data.attendees.length === 0}
            className="bg-brand-red hover:bg-brand-ember text-white"
          >
            <Download className="w-4 h-4 mr-2" />
            Download for Excel
          </Button>
        </div>
      </div>

      {data && (
        <>
          <div className="grid grid-cols-3 gap-4">
            {[
              ['Registered', data.total_registered],
              ['Confirmed', data.total_confirmed],
              ['Checked in', data.total_checked_in],
            ].map(([label, value]) => (
              <div key={label} className={card}>
                <p className="text-white/40 text-xs mb-1">{label}</p>
                <p className="text-brand-red font-bold text-3xl">{value}</p>
              </div>
            ))}
          </div>

          <div className={`${card} overflow-x-auto`}>
            {data.attendees.length === 0 ? (
              <p className="text-white/40 text-center py-6">Nobody has been checked in for this event yet.</p>
            ) : (
              <table className="w-full text-sm text-left">
                <thead>
                  <tr className="text-white/40 text-xs border-b border-white/10">
                    <th className="py-2 pr-4">#</th>
                    <th className="py-2 pr-4">Name</th>
                    <th className="py-2 pr-4">Enrollment</th>
                    <th className="py-2 pr-4">Course</th>
                    <th className="py-2 pr-4">School</th>
                    <th className="py-2">Check-in time</th>
                  </tr>
                </thead>
                <tbody>
                  {data.attendees.map((a, i) => (
                    <tr key={a.registration_id} className="border-b border-white/5 text-white/80">
                      <td className="py-2 pr-4 text-white/40">{i + 1}</td>
                      <td className="py-2 pr-4 font-bold text-white">{a.name}</td>
                      <td className="py-2 pr-4">{a.enrollment_number}</td>
                      <td className="py-2 pr-4">{a.course}</td>
                      <td className="py-2 pr-4">{a.school}</td>
                      <td className="py-2">{formatTime(a.scanned_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}
    </div>
  );
};

export default AttendanceTab;
