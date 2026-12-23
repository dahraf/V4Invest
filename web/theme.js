'use strict';
// Runs before the first paint, so a stored theme never flashes the other one.
try {
  const theme = localStorage.getItem('v4i-theme');
  if (theme === 'dark' || theme === 'light') document.documentElement.dataset.theme = theme;
} catch { /* storage blocked: follow the system */ }
