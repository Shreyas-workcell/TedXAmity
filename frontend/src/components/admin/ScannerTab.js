import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import axios from 'axios';
import { Html5Qrcode } from 'html5-qrcode';
import { Download } from 'lucide-react';
import { BACKEND_URL } from '@/lib/api';
import {
  getCheckIn,
  getPendingCheckIns,
  getRoster,
  markCheckInRejected,
  markCheckInSynced,
  saveCheckIn,
  saveRoster,
} from '@/lib/scannerStore';

const EVENT_CACHE_KEY = 'scanner_events';

const readCachedEvents = () => {
  try {
    const stored = localStorage.getItem(EVENT_CACHE_KEY);
    return stored ? JSON.parse(stored) : [];
  } catch (error) {
    console.error('Could not read cached scanner events:', error);
    return [];
  }
};

const extractUid = (rawValue) => {
  const value = rawValue.trim();
  try {
    const parsedUrl = new URL(value);
    const checkInPath = parsedUrl.pathname.match(/\/checkin\/([^/]+)\/?$/i);
    if (checkInPath) return decodeURIComponent(checkInPath[1]);
  } catch {
    // QR contents may be a UID or JSON rather than a URL.
  }

  try {
    const parsed = JSON.parse(value);
    if (typeof parsed.uid === 'string') return parsed.uid.trim();
  } catch {
    // Treat non-JSON content as a raw UID.
  }

  return value;
};

const formatTimestamp = (value) => {
  if (!value) return 'Time unavailable';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Time unavailable' : date.toLocaleString();
};

const ScannerTab = ({ token, user }) => {
  const [events, setEvents] = useState(readCachedEvents);
  const [eventId, setEventId] = useState(() => localStorage.getItem('scanner_event_id') || '');
  const [attendees, setAttendees] = useState([]);
  const [rosterCachedAt, setRosterCachedAt] = useState('');
  const [online, setOnline] = useState(navigator.onLine);
  const [cameraActive, setCameraActive] = useState(false);
  const [pendingCount, setPendingCount] = useState(0);
  const [busy, setBusy] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const scannerRef = useRef(null);
  const scanInProgressRef = useRef(false);
  const syncingRef = useRef(false);
  const scanHandlerRef = useRef(null);
  const requestConfig = useMemo(
    () => ({ headers: { Authorization: `Bearer ${token}` } }),
    [token],
  );

  const refreshPendingCount = useCallback(async (selectedEventId = eventId) => {
    if (!selectedEventId) {
      setPendingCount(0);
      return;
    }
    const pending = await getPendingCheckIns(selectedEventId);
    setPendingCount(pending.length);
  }, [eventId]);

  const loadEvents = useCallback(async () => {
    const cachedEvents = readCachedEvents();
    if (cachedEvents.length) setEvents(cachedEvents);
    if (!navigator.onLine) {
      if (!cachedEvents.length) setError('Connect while online once to load events for offline scanning.');
      return;
    }

    try {
      const response = await axios.get(`${BACKEND_URL}/api/scanner/events`, requestConfig);
      setEvents(response.data);
      localStorage.setItem(EVENT_CACHE_KEY, JSON.stringify(response.data));
      setError('');
    } catch (loadError) {
      console.error('Could not load scanner events:', loadError);
      if (!cachedEvents.length) {
        setError(loadError.response?.data?.detail || 'Could not load events. Try again when online.');
      }
    }
  }, [requestConfig]);

  const mergePendingScans = useCallback(async (selectedEventId, roster) => {
    const pending = await getPendingCheckIns(selectedEventId);
    const pendingByRegistration = new Map(pending.map((record) => [record.registrationId, record]));
    return roster.map((attendee) => {
      const localCheckIn = pendingByRegistration.get(attendee.id);
      return localCheckIn
        ? {
          ...attendee,
          checked_in: true,
          checked_in_at: localCheckIn.scannedAt,
          check_in: {
            actor_name: localCheckIn.volunteerName,
            volunteer_id: localCheckIn.volunteerId,
            scanned_at: localCheckIn.scannedAt,
            pending_sync: true,
          },
        }
        : attendee;
    });
  }, []);

  const loadRoster = useCallback(async (selectedEventId) => {
    if (!selectedEventId) {
      setAttendees([]);
      setRosterCachedAt('');
      return;
    }

    setBusy(true);
    setError('');
    let cached;
    try {
      cached = await getRoster(selectedEventId);
      if (cached) {
        setAttendees(await mergePendingScans(selectedEventId, cached.attendees));
        setRosterCachedAt(cached.cachedAt);
      }

      if (!navigator.onLine) {
        if (!cached) setError('No saved roster for this event. Connect and load it before going offline.');
        return;
      }

      const response = await axios.get(
        `${BACKEND_URL}/api/scanner/events/${encodeURIComponent(selectedEventId)}/roster`,
        requestConfig,
      );
      await saveRoster(selectedEventId, response.data);
      const localMerged = await mergePendingScans(selectedEventId, response.data);
      setAttendees(localMerged);
      const saved = await getRoster(selectedEventId);
      setRosterCachedAt(saved?.cachedAt || '');
      await refreshPendingCount(selectedEventId);
      setError('');
    } catch (loadError) {
      console.error('Could not refresh attendee roster:', loadError);
      if (!cached) {
        setError(loadError.response?.data?.detail || loadError.message || 'Could not load the attendee roster.');
      } else {
        setError('Using the saved roster because the latest refresh failed.');
      }
    } finally {
      setBusy(false);
    }
  }, [mergePendingScans, refreshPendingCount, requestConfig]);

  const syncPending = useCallback(async () => {
    if (!eventId || !navigator.onLine || syncingRef.current) return;
    syncingRef.current = true;
    setSyncing(true);
    try {
      const pending = await getPendingCheckIns(eventId);
      if (!pending.length) {
        setPendingCount(0);
        return;
      }

      const response = await axios.post(
        `${BACKEND_URL}/api/scanner/check-ins/sync`,
        {
          event_id: eventId,
          scans: pending.map((record) => ({
            registration_id: record.registrationId,
            uid: record.uid,
            scanned_at: record.scannedAt,
          })),
        },
        { ...requestConfig, timeout: 60000 },
      );
      const resultByRegistration = new Map(
        response.data.results.map((result) => [result.registration_id, result]),
      );

      for (const record of pending) {
        const result = resultByRegistration.get(record.registrationId);
        if (!result) continue;
        if (result.status === 'checked_in' || result.status === 'already_checked_in') {
          await markCheckInSynced(eventId, record.registrationId, result);
        } else {
          await markCheckInRejected(eventId, record.registrationId, result.status);
        }
      }

      await refreshPendingCount(eventId);
      await loadRoster(eventId);
      setError('');
      setMessage('Pending check-ins synchronized.');
    } catch (syncError) {
      console.error('Could not synchronize check-ins:', syncError);
      setError('Sync failed. Check your connection and retry; scans remain saved on this device.');
    } finally {
      syncingRef.current = false;
      setSyncing(false);
    }
  }, [eventId, loadRoster, refreshPendingCount, requestConfig]);

  const handleScan = useCallback(async (rawValue) => {
    if (scanInProgressRef.current || !eventId) return;
    scanInProgressRef.current = true;
    setMessage('');
    setError('');
    try {
      const uid = extractUid(rawValue);
      const attendee = attendees.find((entry) => entry.uid?.toLowerCase() === uid.toLowerCase());
      if (!attendee) {
        const decodedUid = /^[A-Za-z0-9_-]{1,48}$/.test(uid)
          ? ` Scanner read "${uid}".`
          : ' The QR does not contain a recognizable attendee ID.';
        setError(`Ticket not found in the selected event roster.${decodedUid}`);
        return;
      }

      const existing = await getCheckIn(eventId, attendee.id);
      if (attendee.checked_in || existing) {
        const scannedBy = attendee.check_in?.actor_name || existing?.volunteerName;
        setMessage(scannedBy
          ? `Already checked in by ${scannedBy}.`
          : 'This attendee is already checked in.');
        return;
      }

      const scannedAt = new Date().toISOString();
      await saveCheckIn({
        eventId,
        registrationId: attendee.id,
        uid: attendee.uid,
        volunteerId: user.volunteer_id || null,
        volunteerName: user.name || user.user,
        scannedAt,
      });

      setAttendees((current) => current.map((entry) => (
        entry.id === attendee.id
          ? {
            ...entry,
            checked_in: true,
            checked_in_at: scannedAt,
            check_in: {
              actor_name: user.name || user.user,
              volunteer_id: user.volunteer_id || null,
              scanned_at: scannedAt,
              pending_sync: true,
            },
          }
          : entry
      )));
      setMessage(`${attendee.name} checked in${navigator.onLine ? '; syncing…' : ' offline; saved on this device'}.`);
      await refreshPendingCount(eventId);
      if (navigator.onLine) await syncPending();
    } catch (scanError) {
      console.error('Could not save scanned ticket:', scanError);
      setError(scanError.message || 'Could not save this check-in on the device.');
    } finally {
      window.setTimeout(() => {
        scanInProgressRef.current = false;
      }, 1200);
    }
  }, [attendees, eventId, refreshPendingCount, syncPending, user]);

  scanHandlerRef.current = handleScan;

  useEffect(() => {
    loadEvents();
  }, [loadEvents]);

  useEffect(() => {
    if (eventId) localStorage.setItem('scanner_event_id', eventId);
    loadRoster(eventId);
  }, [eventId, loadRoster]);

  useEffect(() => {
    if (eventId && navigator.onLine) {
      refreshPendingCount(eventId);
      syncPending();
    }
  }, [eventId, refreshPendingCount, syncPending]);

  useEffect(() => {
    const onOnline = () => {
      setOnline(true);
      setError('');
      loadEvents();
      if (eventId) {
        loadRoster(eventId).then(() => syncPending());
      }
    };
    const onOffline = () => setOnline(false);
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, [eventId, loadEvents, loadRoster, syncPending]);

  useEffect(() => () => {
    const scanner = scannerRef.current;
    if (scanner?.isScanning) {
      scanner.stop().catch((stopError) => console.error('Could not stop camera scanner:', stopError));
    }
  }, []);

  const startCamera = async () => {
    if (!eventId) {
      setError('Choose an event before scanning.');
      return;
    }
    setError('');
    try {
      const scanner = new Html5Qrcode('ticket-scanner-reader', { verbose: false });
      scannerRef.current = scanner;
      await scanner.start(
        { facingMode: 'environment' },
        { fps: 10, qrbox: { width: 240, height: 240 } },
        (decodedText) => scanHandlerRef.current?.(decodedText),
        () => {},
      );
      setCameraActive(true);
    } catch (cameraError) {
      console.error('Could not start ticket scanner:', cameraError);
      setError('Camera could not start. Allow camera access and use HTTPS or localhost.');
      scannerRef.current = null;
    }
  };

  const stopCamera = async () => {
    if (scannerRef.current?.isScanning) {
      try {
        await scannerRef.current.stop();
        await scannerRef.current.clear();
      } catch (cameraError) {
        console.error('Could not stop ticket scanner:', cameraError);
      }
    }
    scannerRef.current = null;
    setCameraActive(false);
  };

  const selectedEvent = events.find((event) => event.id === eventId);
  const checkedInCount = attendees.filter((attendee) => attendee.checked_in).length;

  const downloadAttendance = async () => {
    if (!eventId || exporting) return;
    setExporting(true);
    setError('');
    setMessage('');
    try {
      const response = await axios.get(`${BACKEND_URL}/api/admin/check-ins/export`, {
        ...requestConfig,
        params: { event_id: eventId },
        responseType: 'blob',
        timeout: 60000,
      });
      const downloadUrl = URL.createObjectURL(response.data);
      const link = document.createElement('a');
      const disposition = response.headers['content-disposition'];
      const filename = disposition?.match(/filename="?([^";]+)"?/i)?.[1];
      link.href = downloadUrl;
      link.download = filename || `attendance-${eventId}.xlsx`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000);
      setMessage('Attendance Excel downloaded.');
    } catch (exportError) {
      console.error('Could not download attendance sheet:', exportError);
      setError('Could not download attendance. Check your connection and try again.');
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold">Offline Ticket Scanner</h2>
          <p className="text-white/50 text-sm mt-1">
            Signed in as {user.name || user.user} · {user.role}
          </p>
        </div>
        <div className={`text-sm font-semibold ${online ? 'text-green-400' : 'text-amber-400'}`}>
          {online ? 'Online' : 'Offline'}
          {pendingCount > 0 && ` · ${pendingCount} pending`}
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(320px,0.9fr)]">
        <section className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5 space-y-4">
          <div className="flex flex-wrap gap-3 items-end">
            <label className="flex-1 min-w-[220px] text-sm text-white/70">
              Event
              <select
                value={eventId}
                onChange={(event) => setEventId(event.target.value)}
                className="mt-2 w-full bg-black border border-white/20 rounded-lg px-3 py-3 text-white"
              >
                <option value="">Select an event</option>
                {events.map((event) => (
                  <option value={event.id} key={event.id}>
                    {event.title} · {event.event_date}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              onClick={() => loadRoster(eventId)}
              disabled={!eventId || busy}
              className="px-4 py-3 rounded-lg bg-white/10 hover:bg-white/20 disabled:opacity-40"
            >
              {busy ? 'Loading…' : 'Refresh roster'}
            </button>
            {user.role === 'admin' && (
              <button
                type="button"
                onClick={downloadAttendance}
                disabled={!eventId || !online || exporting}
                className="px-4 py-3 rounded-lg bg-white/10 hover:bg-white/20 disabled:opacity-40"
              >
                <span className="inline-flex items-center gap-2">
                  <Download className="w-4 h-4" />
                  {exporting ? 'Preparing Excel…' : 'Download attendance'}
                </span>
              </button>
            )}
          </div>

          {selectedEvent && (
            <p className="text-xs text-white/50">
              {selectedEvent.venue || 'Venue not set'} · {attendees.length} confirmed attendees · {checkedInCount} checked in
            </p>
          )}
          {rosterCachedAt && (
            <p className="text-xs text-white/40">Roster last cached: {formatTimestamp(rosterCachedAt)}</p>
          )}

          <div id="ticket-scanner-reader" className="max-w-lg mx-auto overflow-hidden rounded-lg" />
          <div className="flex flex-wrap gap-3">
            {!cameraActive ? (
              <button
                type="button"
                onClick={startCamera}
                disabled={!eventId}
                className="px-5 py-3 rounded-lg bg-brand-red hover:bg-brand-ember disabled:opacity-40 font-semibold"
              >
                Start camera
              </button>
            ) : (
              <button type="button" onClick={stopCamera} className="px-5 py-3 rounded-lg bg-white/10 hover:bg-white/20">
                Stop camera
              </button>
            )}
            <button
              type="button"
              onClick={syncPending}
              disabled={!online || syncing || pendingCount === 0}
              className="px-5 py-3 rounded-lg bg-white/10 hover:bg-white/20 disabled:opacity-40"
            >
              {syncing ? 'Syncing…' : `Sync pending (${pendingCount})`}
            </button>
          </div>
          {message && <p role="status" className="text-green-400 text-sm">{message}</p>}
          {error && <p role="alert" className="text-red-400 text-sm">{error}</p>}
        </section>

        <section className="bg-[#0A0A0A] border border-white/10 rounded-xl p-5">
          <h3 className="font-bold text-lg mb-4">Confirmed attendee roster</h3>
          {!eventId ? (
            <p className="text-white/45 text-sm">Select an event to load its roster.</p>
          ) : attendees.length === 0 ? (
            <p className="text-white/45 text-sm">{busy ? 'Loading roster…' : 'No confirmed attendees in the saved roster.'}</p>
          ) : (
            <div className="max-h-[560px] overflow-auto divide-y divide-white/10">
              {attendees.map((attendee) => (
                <div key={attendee.id} className="py-3 flex justify-between gap-3">
                  <div className="min-w-0">
                    <p className="font-medium truncate">{attendee.name}</p>
                    <p className="text-white/45 text-xs mt-1">
                      {attendee.uid} · {attendee.enrollment_number || 'No enrollment number'}
                    </p>
                    {attendee.check_in?.actor_name && (
                      <p className="text-white/40 text-xs mt-1">
                        Checked in by {attendee.check_in.actor_name}
                        {attendee.check_in.scanned_at && ` · ${formatTimestamp(attendee.check_in.scanned_at)}`}
                        {attendee.check_in.pending_sync ? ' · pending sync' : ''}
                      </p>
                    )}
                  </div>
                  <span className={`text-xs font-semibold whitespace-nowrap ${attendee.checked_in ? 'text-green-400' : 'text-white/40'}`}>
                    {attendee.checked_in ? 'CHECKED IN' : 'NOT CHECKED IN'}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
};

export default ScannerTab;
