const DATABASE_NAME = 'tedx-offline-scanner';
const DATABASE_VERSION = 1;
const ROSTERS_STORE = 'rosters';
const CHECK_INS_STORE = 'checkIns';

let databasePromise;

const openDatabase = () => {
  if (!('indexedDB' in window)) {
    return Promise.reject(new Error('This browser does not support offline scanner storage.'));
  }

  if (!databasePromise) {
    databasePromise = new Promise((resolve, reject) => {
      const request = window.indexedDB.open(DATABASE_NAME, DATABASE_VERSION);

      request.onupgradeneeded = () => {
        const database = request.result;
        if (!database.objectStoreNames.contains(ROSTERS_STORE)) {
          database.createObjectStore(ROSTERS_STORE, { keyPath: 'eventId' });
        }
        if (!database.objectStoreNames.contains(CHECK_INS_STORE)) {
          const store = database.createObjectStore(CHECK_INS_STORE, { keyPath: 'id' });
          store.createIndex('byEvent', 'eventId');
          store.createIndex('byStatus', 'status');
        }
      };

      request.onsuccess = () => {
        const database = request.result;
        database.onversionchange = () => database.close();
        resolve(database);
      };
      request.onerror = () => reject(request.error || new Error('Could not open offline scanner storage.'));
      request.onblocked = () => reject(new Error('Close other TEDx scanner tabs to upgrade offline storage.'));
    });
  }

  return databasePromise;
};

const runTransaction = async (storeName, mode, action) => {
  const database = await openDatabase();
  return new Promise((resolve, reject) => {
    const transaction = database.transaction(storeName, mode);
    const store = transaction.objectStore(storeName);
    let result;

    transaction.oncomplete = () => resolve(result);
    transaction.onerror = () => reject(transaction.error || new Error('Offline scanner storage failed.'));
    transaction.onabort = () => reject(transaction.error || new Error('Offline scanner storage was interrupted.'));

    try {
      action(store, (value) => {
        result = value;
      });
    } catch (error) {
      transaction.abort();
      reject(error);
    }
  });
};

const requestResult = (request, setResult) => {
  request.onsuccess = () => setResult(request.result);
};

export const saveRoster = (eventId, attendees) => runTransaction(ROSTERS_STORE, 'readwrite', (store) => {
  store.put({ eventId, attendees, cachedAt: new Date().toISOString() });
});

export const getRoster = (eventId) => runTransaction(ROSTERS_STORE, 'readonly', (store, setResult) => {
  requestResult(store.get(eventId), setResult);
});

export const saveCheckIn = (checkIn) => runTransaction(CHECK_INS_STORE, 'readwrite', (store, setResult) => {
  const id = `${checkIn.eventId}:${checkIn.registrationId}`;
  const record = { ...checkIn, id, status: 'pending' };
  requestResult(store.put(record), () => setResult(record));
});

export const getCheckIn = (eventId, registrationId) => runTransaction(CHECK_INS_STORE, 'readonly', (store, setResult) => {
  requestResult(store.get(`${eventId}:${registrationId}`), setResult);
});

export const getPendingCheckIns = (eventId) => runTransaction(CHECK_INS_STORE, 'readonly', (store, setResult) => {
  requestResult(store.index('byEvent').getAll(eventId), (records) => {
    setResult(records.filter((record) => record.status === 'pending'));
  });
});

export const markCheckInSynced = (eventId, registrationId, result) => runTransaction(
  CHECK_INS_STORE,
  'readwrite',
  (store) => {
    const request = store.get(`${eventId}:${registrationId}`);
    request.onsuccess = () => {
      if (!request.result) return;
      store.put({
        ...request.result,
        status: 'synced',
        checkedInAt: result.checked_in_at,
        volunteerId: result.volunteer_id,
        volunteerName: result.volunteer_name,
        syncResult: result.status,
      });
    };
  },
);

export const markCheckInRejected = (eventId, registrationId, reason) => runTransaction(
  CHECK_INS_STORE,
  'readwrite',
  (store) => {
    const request = store.get(`${eventId}:${registrationId}`);
    request.onsuccess = () => {
      if (!request.result) return;
      store.put({ ...request.result, status: 'rejected', syncError: reason });
    };
  },
);
