(() => {
  'use strict';

  const artwork = {
    day: ['journalism-day', 'a daylit newsroom'],
    sunset: ['journalism-sunset-v2', 'a sunset-lit newsroom'],
    night: ['journalism-night-v2', 'a newsroom at night'],
  };
  const sizes = '(max-width: 600px) 100vw, 62vw';
  const preload = document.createElement('link');
  preload.rel = 'preload';
  preload.as = 'image';
  preload.fetchPriority = 'high';
  let period;
  let image;
  let timer;

  function sources(name) {
    const base = `upload/hero/${artwork[name][0]}`;
    return {
      src: `${base}.webp`,
      srcset: `${base}-640.webp 640w, ${base}-960.webp 960w, ${base}.webp 1200w`,
      alt: `Vorro, the VonCMS owl mascot, writing a news story in ${artwork[name][1]} with a laptop, camera, and reporting notes`,
    };
  }

  function updateImage() {
    const source = sources(period);
    // Fade the artwork in once decoded, so it arrives with the hero text instead of popping in.
    image.onload = () => { image.dataset.heroLoaded = ''; };
    image.onerror = () => {
      // A missing new variant must not hide the original artwork or retry forever.
      image.onerror = null;
      image.removeAttribute('srcset');
      image.src = 'upload/hero/journalism.webp';
      image.alt = 'Vorro, the VonCMS owl mascot, writing a news story at a laptop in a newsroom at night';
      image.dataset.heroPeriod = 'fallback';
    };
    image.alt = source.alt;
    image.dataset.heroPeriod = period;
    image.sizes = sizes;
    image.srcset = source.srcset;
    image.src = source.src;
  }

  function refresh() {
    clearTimeout(timer);
    const now = new Date();
    const hour = now.getHours();
    const nextPeriod = hour >= 7 && hour < 17 ? 'day' : hour >= 17 && hour < 19 ? 'sunset' : 'night';
    if (nextPeriod !== period) {
      period = nextPeriod;
      const source = sources(period);
      preload.imageSizes = sizes;
      preload.imageSrcset = source.srcset;
      preload.href = source.src;
      if (image) updateImage();
    }
    if (!document.hidden) {
      const boundary = new Date(now);
      boundary.setHours(hour < 7 ? 7 : hour < 17 ? 17 : hour < 19 ? 19 : 31, 0, 0, 0);
      // Recheck clock/timezone changes without fetching again when the period is unchanged.
      timer = setTimeout(refresh, Math.min(60000, Math.max(1000, boundary - now)));
    }
  }

  window.VonCMSHero = {
    mount(container) {
      if (image || !container) return;
      image = document.createElement('img');
      image.width = 1200;
      image.height = 675;
      image.fetchPriority = 'high';
      image.decoding = 'async';
      updateImage();
      container.appendChild(image);
    },
  };
  refresh();
  document.head.appendChild(preload);
  document.addEventListener('visibilitychange', refresh);
  window.addEventListener('pageshow', refresh);
  window.addEventListener('pagehide', () => clearTimeout(timer));
})();
