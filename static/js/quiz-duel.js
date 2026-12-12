const duelPage = document.querySelector("[data-duel-status]");

if (duelPage) {
  const phase = duelPage.dataset.duelPhase;
  const interval = phase === "playing" ? 3000 : 1500;

  async function pollDuel() {
    try {
      const response = await fetch(duelPage.dataset.duelStatus, {
        headers: { Accept: "application/json" },
        cache: "no-store",
      });
      if (response.ok) {
        const status = await response.json();
        if (status.phase !== phase) {
          window.location.reload();
          return;
        }
      }
    } catch {
      // Keep the status page open while the connection recovers.
    }
    window.setTimeout(pollDuel, interval);
  }

  window.setTimeout(pollDuel, interval);
}
