(() => {
  'use strict';
  const section = document.getElementById('nexus-trailers');
  if (!section) return;
  const players = Array.from(section.querySelectorAll('video'));
  for (const player of players) {
    player.addEventListener('play', () => {
      for (const other of players) if (other !== player && !other.paused) other.pause();
    });
  }
})();
