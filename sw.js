const CACHE = 'arabic-trade-cards-v90';
const CORE = [
  './index.html',
  './lexicon.json',
  './manifest.webmanifest',
  './icon-192.png',
  './icon-512.png'
];
const AUDIO_PREFIX = './audio/';

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE)
      .then((cache) => cache.addAll(CORE))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // 词库和页面都优先网络，保证检查更新、重新打开能拿到新版本；离线时回退缓存。
  if (url.pathname.endsWith('/lexicon.json') || url.pathname.endsWith('/index.html') || url.pathname.endsWith('/')) {
    event.respondWith(
      fetch(req, { cache: 'no-store' })
        .then((res) => {
          if (res && res.ok) {
            const copy = res.clone();
            caches.open(CACHE).then((cache) => cache.put(req, copy)).catch(() => {});
          }
          return res;
        })
        .catch(() => caches.match(req).then((cached) => cached || caches.match('./index.html')))
    );
    return;
  }

  // 加密词典分片（dict/）不入 Cache Storage：全量约 76MB，且解密后才可读，缓存无意义
  if (url.pathname.includes('/dict/')) {
    event.respondWith(fetch(req, { cache: 'no-store' }));
    return;
  }

  // 音频不写入 Cache Storage：全量音频约 128MB，持续缓存容易触发 iPhone 配额限制。
  // 在线时直接播放；本机已下载的词库/进度不受影响。
  if (url.pathname.includes('/audio/') && /\.(mp3|m4a|aac|wav|ogg)$/i.test(url.pathname)) {
    event.respondWith(fetch(req, { cache: 'no-store' }).catch(() => caches.match(req)));
    return;
  }

  // 静态资源：网络优先，失败回退缓存；更新后的图标和 manifest 也能及时生效。
  event.respondWith(
    fetch(req, { cache: 'no-store' })
      .then((res) => {
        if (res && res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then((cache) => cache.put(req, copy)).catch(() => {});
        }
        return res;
      })
      .catch(() => caches.match(req))
  );
});
