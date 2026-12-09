import { useState, useEffect, useRef, useCallback } from 'react';
import axios from 'axios';
import { openDB } from 'idb';
import { Html5Qrcode } from 'html5-qrcode';
import { Camera, CameraOff, RefreshCw, Download, Wifi, WifiOff } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { BACKEND_URL } from '@/lib/api';

// ---------------------------------------------------------------------------
// Phone-side storage (IndexedDB). Everything here survives going offline.
//   attendees : the list downloaded for the chosen event
//   queue     : check-ins waiting to be sent to the server
//   meta      : small settings (events list, chosen event, download time)
// ---------------------------------------------------------------------------
let dbPromise = null;
const getDb = () => {
  if (!dbPromise) {
    dbPromise = openDB('tedx-scanner', 1, {
      upgrade(db) {
        db.createObjectStore('attendees', { keyPath: 'id' });
        db.createObjectStore('queue', { keyPath: 'registration_id' });
        db.createObjectStore('meta');
      },
    });
  }
  return dbPromise;
};

// ---------------------------------------------------------------------------
// FAKE TEST DATA - only used when the "Use fake test data" box is ticked.
// Make QR codes whose text is exactly: test-1, test-2, test-3, test-4, test-5
// ---------------------------------------------------------------------------
const FAKE_EVENT = { id: 'test-event', title: 'TEST EVENT (fake data)', event_date: '' };
const FAKE_ATTENDEES = [
  { id: 'test-1', name: 'Asha Rao', enrollment_number: 'A001', allowed: true, checked_in_at: null },
  { id: 'test-2', name: 'Ravi Kumar', enrollment_number: 'A002', allowed: true, checked_in_at: null },
  { id: 'test-3', name: 'Meena Iyer', enrollment_number: 'A003', allowed: true, checked_in_at: null },
  { id: 'test-4', name: 'Karan Shah (not confirmed)', enrollment_number: 'A004', allowed: false, checked_in_at: null },
  { id: 'test-5', name: 'Divya Nair', enrollment_number: 'A005', allowed: true, checked_in_at: null },
];

const formatTime = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleString();
};

const ScannerTab = ({ token }) => {
  const [useFake, setUseFake] = useState(false);
  const [events, setEvents] = useState([]);
  const [eventId, setEventId] = useState('');
  const [attendeeCount, setAttendeeCount] = useState(0);
  const [downloadedAt, setDownloadedAt] = useState('');
  const [queueItems, setQueueItems] = useState([]);
  const [online, setOnline] = useState(typeof navigator === 'undefined' ? true : navigator.onLine);
  const [scanning, setScanning] = useState(false);
  const [result, setResult] = useState(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [pretendOffline, setPretendOffline] = useState(false);
  const [syncing, setSyncing] = useState(false);

  const scannerRef = useRef(null);
  const lastScanRef = useRef({ text: '', time: 0 });
  const syncingRef = useRef(false);
  const tokenRef = useRef(token);
  const useFakeRef = useRef(useFake);
  const pretendOfflineRef = useRef(false);
  const eventIdRef = useRef(eventId);
  const handleScanRef = useRef(() => {});

  tokenRef.current = token;
  useFakeRef.current = useFake;
  pretendOfflineRef.current = pretendOffline;
  eventIdRef.current = eventId;

  const authConfig = () => ({ headers: { Authorization: `Bearer ${tokenRef.current}` } });

  // ---- queue + info helpers ------------------------------------------------
  const refreshQueue = useCallback(async () => {
    try {
      const db = await getDb();
      setQueueItems(await db.getAll('queue'));
    } catch (err) {
      console.error('Could not read the queue:', err);
    }
  }, []);

  const refreshInfo = useCallback(async (id) => {
    if (!id) {
      setAttendeeCount(0);
      setDownloadedAt('');
      return;
    }
    try {
      const db = await getDb();
      const all = await db.getAll('attendees');
      setAttendeeCount(all.filter((a) => a.event_id === id).length);
      setDownloadedAt((await db.get('meta', `downloaded:${id}`)) || '');
    } catch (err) {
      console.error('Could not read saved attendees:', err);
    }
  }, []);

  // ---- sync ----------------------------------------------------------------
  const syncNow = useCallback(async () => {
    if (syncingRef.current) return;
    const fake = useFakeRef.current;
    try {
      const db = await getDb();
      const all = await db.getAll('queue');
      const items = all.filter(
        (i) => i.state === 'pending' && (fake ? i.event_id === FAKE_EVENT.id : i.event_id !== FAKE_EVENT.id)
      );
      if (items.length === 0) return;
      if (!navigator.onLine || pretendOfflineRef.current) return;

      syncingRef.current = true;
      setSyncing(true);
      try {
        for (let i = 0; i < items.length; i += 200) {
          const chunk = items.slice(i, i + 200);
          let results;
          if (fake) {
            results = chunk.map((c) => ({ registration_id: c.registration_id, result: 'recorded' }));
          } else {
            const res = await axios.post(
              `${BACKEND_URL}/api/scanner/checkins`,
              { items: chunk.map((c) => ({ registration_id: c.registration_id, scanned_at: c.scanned_at })) },
              authConfig()
            );
            results = res.data.results || [];
          }
          for (const r of results) {
            const queued = chunk.find((c) => c.registration_id === r.registration_id);
            if (!queued) continue;
            if (r.result === 'recorded' || r.result === 'duplicate') {
              await db.delete('queue', queued.registration_id); // safely on the server
            } else if (r.result === 'not_found' || r.result === 'not_allowed') {
              await db.put('queue', { ...queued, state: 'flagged', reason: r.result }); // organisers must check
            }
            // 'error' -> stays pending and is retried next time
          }
        }
        setMessage('');
      } catch (err) {
        const status = err?.response?.status;
        if (status === 401 || status === 403) {
          setMessage('Your login has expired. Log out and log in again, then press Sync now. Nothing is lost.');
        } else {
          setMessage('Could not reach the server. Check-ins are saved on this phone and will be sent later.');
        }
      } finally {
        syncingRef.current = false;
        setSyncing(false);
      }
    } finally {
      refreshQueue();
    }
  }, [refreshQueue]);

  // ---- scanning ------------------------------------------------------------
  const showResult = (type, attendee, extra = {}) => {
    setResult({ type, name: attendee?.name || '', ...extra });
    if (navigator.vibrate) navigator.vibrate(type === 'valid' ? 80 : [60, 40, 60]);
  };

  const handleScan = async (rawText) => {
    const text = (rawText || '').trim();
    if (!text) return;
    const now = Date.now();
    // The camera reads the same code many times a second - ignore repeats for 3 seconds.
    if (lastScanRef.current.text === text && now - lastScanRef.current.time < 3000) return;
    lastScanRef.current = { text, time: now };

    try {
      const db = await getDb();
      const attendee = await db.get('attendees', text);
      if (!attendee || attendee.event_id !== eventIdRef.current) {
        showResult('notfound', null);
        return;
      }
      if (!attendee.allowed) {
        showResult('blocked', attendee);
        return;
      }
      if (attendee.checked_in_at) {
        showResult('already', attendee, { at: attendee.checked_in_at });
        return;
      }
      const scannedAt = new Date().toISOString();
      await db.put('queue', {
        registration_id: attendee.id,
        event_id: attendee.event_id,
        name: attendee.name,
        enrollment_number: attendee.enrollment_number,
        scanned_at: scannedAt,
        state: 'pending',
      });
      await db.put('attendees', { ...attendee, checked_in_at: scannedAt });
      showResult('valid', attendee);
      await refreshQueue();
      syncNow();
    } catch (err) {
      console.error('Scan failed:', err);
      setMessage('Something went wrong while saving this scan. Please scan again.');
    }
  };
  handleScanRef.current = handleScan;

  const startScanner = async () => {
    setResult(null);
    setMessage('');
    try {
      const scanner = new Html5Qrcode('qr-reader');
      scannerRef.current = scanner;
      await scanner.start(
        { facingMode: 'environment' },
        { fps: 10, qrbox: { width: 240, height: 240 } },
        (decodedText) => handleScanRef.current(decodedText),
        () => {}
      );
      setScanning(true);
    } catch (err) {
      console.error('Camera error:', err);
      scannerRef.current = null;
      setMessage('Could not start the camera. Allow camera access in the browser. (It only works on https or localhost.)');
    }
  };

  const stopScanner = async () => {
    const scanner = scannerRef.current;
    scannerRef.current = null;
    if (scanner) {
      try {
        await scanner.stop();
        scanner.clear();
      } catch (err) {
        console.error('Could not stop the camera:', err);
      }
    }
    setScanning(false);
  };

  // ---- loading events + downloading the list --------------------------------
  const loadEvents = useCallback(async () => {
    try {
      const db = await getDb();
      let list;
      if (useFake) {
        list = [FAKE_EVENT];
      } else {
        try {
          const res = await axios.get(`${BACKEND_URL}/api/scanner/events`, {
            headers: { Authorization: `Bearer ${tokenRef.current}` },
          });
          list = res.data;
          await db.put('meta', list, 'events');
        } catch (err) {
          list = (await db.get('meta', 'events')) || [];
          setMessage(
            list.length === 0
              ? 'Could not load events. Connect to the internet once to load them.'
              : 'You are offline - showing the events saved on this phone.'
          );
        }
      }
      // stale answer: the user switched test mode while we were loading
      if (useFakeRef.current !== useFake) return;
      setEvents(list);
      const saved = useFake ? FAKE_EVENT.id : await db.get('meta', 'eventId');
      if (useFakeRef.current !== useFake) return;
      setEventId(list.some((e) => e.id === saved) ? saved : '');
    } catch (err) {
      console.error('Could not load events:', err);
    }
  }, [useFake]);

  const chooseEvent = async (id) => {
    if (scanning) await stopScanner();
    setEventId(id);
    setResult(null);
    if (!useFake && id) {
      try {
        const db = await getDb();
        await db.put('meta', id, 'eventId');
      } catch (err) {
        console.error(err);
      }
    }
  };

  const downloadAttendees = async () => {
    if (!eventId) return;
    setBusy(true);
    setMessage('');
    try {
      let list;
      if (useFake) {
        list = FAKE_ATTENDEES;
      } else {
        const res = await axios.get(`${BACKEND_URL}/api/scanner/attendees`, {
          ...authConfig(),
          params: { event_id: eventId },
        });
        list = res.data;
      }
      const db = await getDb();
      const tx = db.transaction(['attendees', 'queue', 'meta'], 'readwrite');
      const attendeeStore = tx.objectStore('attendees');
      // Scans that are saved on this phone but not yet on the server must stay "checked in".
      const localScans = {};
      for (const q of await tx.objectStore('queue').getAll()) {
        localScans[q.registration_id] = q.scanned_at;
      }
      for (const old of await attendeeStore.getAll()) {
        if (old.event_id === eventId) await attendeeStore.delete(old.id);
      }
      for (const a of list) {
        await attendeeStore.put({
          ...a,
          event_id: eventId,
          checked_in_at: a.checked_in_at || localScans[a.id] || null,
        });
      }
      await tx.objectStore('meta').put(new Date().toISOString(), `downloaded:${eventId}`);
      await tx.done;
      await refreshInfo(eventId);
    } catch (err) {
      console.error('Download failed:', err);
      const status = err?.response?.status;
      setMessage(
        status === 401 || status === 403
          ? 'Your login has expired. Log out and log in again.'
          : 'Could not download the attendee list. Check your internet connection and try again.'
      );
    } finally {
      setBusy(false);
    }
  };

  // ---- effects -------------------------------------------------------------
  useEffect(() => {
    loadEvents();
  }, [loadEvents, token]);

  useEffect(() => {
    refreshInfo(eventId);
  }, [eventId, refreshInfo]);

  useEffect(() => {
    refreshQueue();
    syncNow();
    const goOnline = () => {
      setOnline(true);
      syncNow();
    };
    const goOffline = () => setOnline(false);
    window.addEventListener('online', goOnline);
    window.addEventListener('offline', goOffline);
    const timer = setInterval(syncNow, 20000); // retry every 20 seconds
    return () => {
      window.removeEventListener('online', goOnline);
      window.removeEventListener('offline', goOffline);
      clearInterval(timer);
    };
  }, [refreshQueue, syncNow]);

  useEffect(() => {
    return () => {
      // eslint-disable-next-line react-hooks/exhaustive-deps
      const scanner = scannerRef.current;
      if (scanner) {
        scanner.stop().then(() => scanner.clear()).catch(() => {});
      }
    };
  }, []);

  // ---- screen --------------------------------------------------------------
  const pending = queueItems.filter((i) => i.state === 'pending');
  const flagged = queueItems.filter((i) => i.state === 'flagged');
  const card = 'bg-[#0A0A0A] border border-white/10 rounded-xl p-5';
  const showOnline = online && !pretendOffline;

  const resultStyles = {
    valid: 'bg-green-500/15 border-green-500/50 text-green-300',
    already: 'bg-yellow-500/15 border-yellow-500/50 text-yellow-300',
    notfound: 'bg-red-500/15 border-red-500/50 text-red-300',
    blocked: 'bg-red-500/15 border-red-500/50 text-red-300',
  };
  const resultTitles = {
    valid: 'Valid - checked in',
    already: 'Already checked in',
    notfound: 'Not found - this QR is not on the list',
    blocked: 'Not confirmed - registration is not confirmed',
  };

  return (
    <div className="space-y-6 max-w-2xl">
      <div className="flex items-center justify-between">
        <h2 className="font-display text-2xl font-bold text-white">QR Scanner</h2>
        <span
          className={`inline-flex items-center gap-2 text-xs px-3 py-1 rounded-full ${
            showOnline ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'
          }`}
        >
          {showOnline ? <Wifi className="w-3 h-3" /> : <WifiOff className="w-3 h-3" />}
          {showOnline ? 'Online' : 'Offline - scans are saved on this phone'}
        </span>
      </div>

      {message && (
        <div className="bg-yellow-500/10 border border-yellow-500/40 text-yellow-200 text-sm rounded-xl p-4">
          {message}
        </div>
      )}

      <div className={card}>
        <label className="flex items-center gap-3 text-sm text-white/70 mb-4 cursor-pointer">
          <input
            type="checkbox"
            checked={useFake}
            onChange={(e) => {
              stopScanner();
              setResult(null);
              setUseFake(e.target.checked);
              setPretendOffline(false);
            }}
            className="w-4 h-4"
          />
          Use fake test data (no server needed - for testing only)
        </label>
        {useFake && (
          <label className="flex items-center gap-3 text-sm text-white/70 mb-4 cursor-pointer">
            <input
              type="checkbox"
              checked={pretendOffline}
              onChange={(e) => {
                setPretendOffline(e.target.checked);
                if (!e.target.checked) setTimeout(syncNow, 100);
              }}
              className="w-4 h-4"
            />
            Pretend the internet is off (for testing only)
          </label>
        )}

        <p className="text-white/60 text-sm mb-2">1. Choose the event</p>
        <select
          value={eventId}
          onChange={(e) => chooseEvent(e.target.value)}
          className="w-full bg-black border border-white/20 text-white rounded-md px-3 py-2 text-sm"
        >
          <option value="">Select an event...</option>
          {events.map((ev) => (
            <option key={ev.id} value={ev.id}>
              {ev.title || ev.theme}
              {ev.event_date ? ` - ${ev.event_date}` : ''}
            </option>
          ))}
        </select>

        <p className="text-white/60 text-sm mt-5 mb-2">2. Download the attendee list (do this while online)</p>
        <Button
          onClick={downloadAttendees}
          disabled={!eventId || busy}
          variant="outline"
          className="border-white/20 text-white"
        >
          <Download className="w-4 h-4 mr-2" />
          {busy ? 'Downloading...' : 'Download attendee list'}
        </Button>
        <p className="text-white/50 text-xs mt-3">
          {attendeeCount > 0
            ? `${attendeeCount} attendees saved on this phone. Downloaded ${formatTime(downloadedAt)}.`
            : eventId
            ? 'Nothing saved yet. Download the list before the event starts.'
            : 'Choose an event first.'}
        </p>
      </div>

      <div className={card}>
        <p className="text-white/60 text-sm mb-3">3. Scan</p>
        {!scanning ? (
          <Button
            onClick={startScanner}
            disabled={!eventId || attendeeCount === 0}
            className="bg-brand-red hover:bg-brand-ember text-white"
          >
            <Camera className="w-4 h-4 mr-2" /> Start camera
          </Button>
        ) : (
          <Button onClick={stopScanner} variant="outline" className="border-white/20 text-white">
            <CameraOff className="w-4 h-4 mr-2" /> Stop camera
          </Button>
        )}

        <div id="qr-reader" className="w-full max-w-sm mx-auto mt-4 overflow-hidden rounded-xl" />

        {result && (
          <div className={`mt-4 border rounded-xl p-4 ${resultStyles[result.type]}`}>
            <p className="font-bold">{resultTitles[result.type]}</p>
            {result.name && <p className="text-lg mt-1">{result.name}</p>}
            {result.type === 'already' && result.at && (
              <p className="text-xs mt-1 opacity-80">First scanned: {formatTime(result.at)}</p>
            )}
          </div>
        )}
      </div>

      <div className={card}>
        <div className="flex items-center justify-between">
          <p className="text-white/80 text-sm">
            Waiting to send: <span className="font-bold text-white">{pending.length}</span>
          </p>
          <Button
            onClick={syncNow}
            disabled={syncing || pending.length === 0}
            variant="outline"
            size="sm"
            className="border-white/20 text-white"
          >
            <RefreshCw className={`w-4 h-4 mr-2 ${syncing ? 'animate-spin' : ''}`} />
            {syncing ? 'Sending...' : 'Sync now'}
          </Button>
        </div>
        <p className="text-white/40 text-xs mt-2">
          Check-ins are sent automatically when the internet is back. Keep this page open until it says 0.
        </p>

        {flagged.length > 0 && (
          <div className="mt-4 border border-red-500/40 bg-red-500/10 rounded-lg p-3">
            <p className="text-red-300 text-sm font-bold mb-2">Please tell the organisers about these:</p>
            {flagged.map((f) => (
              <p key={f.registration_id} className="text-red-200 text-xs">
                {f.name || f.registration_id} -{' '}
                {f.reason === 'not_allowed' ? 'registration is not confirmed' : 'not found on the server'}
              </p>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};

export default ScannerTab;
