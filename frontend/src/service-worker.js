/* eslint-disable no-restricted-globals */
// Offline support for the admin / scanner pages only (scope is set to /admin
// when this file is registered in src/index.js).
import { clientsClaim } from 'workbox-core';
import { precacheAndRoute, createHandlerBoundToURL } from 'workbox-precaching';
import { registerRoute } from 'workbox-routing';

// Take over right after installing, so a new version is used at once.
self.addEventListener('install', () => self.skipWaiting());
clientsClaim();

// Save the app files (JS, CSS, index.html) on the phone.
precacheAndRoute(self.__WB_MANIFEST);

// Any /admin page loads the saved index.html (the app is a single-page app).
const fileExtensionRegexp = new RegExp('/[^/?]+\\.[^/]+$');
registerRoute(
  ({ request, url }) => {
    if (request.mode !== 'navigate') return false;
    if (!url.pathname.startsWith('/admin')) return false;
    if (url.pathname.match(fileExtensionRegexp)) return false;
    return true;
  },
  createHandlerBoundToURL(process.env.PUBLIC_URL + '/index.html')
);

// Note: API calls are NOT cached here. The scanner keeps its own data on the phone.
