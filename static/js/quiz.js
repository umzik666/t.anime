const timer = document.querySelector("[data-quiz-timer]");
if (timer) {
  const endAt = Date.now() + Number(timer.dataset.quizTimer) * 1000;
  const submit = document.querySelector("[data-quiz-submit]");
  const updateTimer = () => {
    const remaining = Math.max(0, Math.ceil((endAt - Date.now()) / 1000));
    timer.textContent = remaining;
    if (remaining > 0) window.setTimeout(updateTimer, 250);
    else if (submit) submit.disabled = true;
  };
  updateTimer();
}

const quizVideo = document.querySelector("[data-quiz-video]");
if (quizVideo) {
  const seek = document.querySelector("[data-quiz-seek]");
  const volume = document.querySelector("[data-quiz-volume]");
  const play = document.querySelector("[data-quiz-play]");
  const time = document.querySelector("[data-quiz-time]");
  const playIcon = play.querySelector("[data-play-icon]");
  const pauseIcon = play.querySelector("[data-pause-icon]");

  function formatTime(seconds) {
    const value = Number.isFinite(seconds) ? Math.floor(seconds) : 0;
    return [Math.floor(value / 60), value % 60].map((part) => String(part).padStart(2, "0")).join(":");
  }

  function updateQuizProgress() {
    const fraction = quizVideo.duration ? quizVideo.currentTime / quizVideo.duration : 0;
    seek.value = Math.round(fraction * 1000);
    seek.style.setProperty("--played", `${fraction * 100}%`);
    time.textContent = `${formatTime(quizVideo.currentTime)} / ${formatTime(quizVideo.duration)}`;
  }

  function updateQuizControls() {
    playIcon.hidden = !quizVideo.paused;
    pauseIcon.hidden = quizVideo.paused;
    play.setAttribute("aria-label", quizVideo.paused ? "Воспроизвести" : "Пауза");
  }

  seek.addEventListener("input", () => {
    if (Number.isFinite(quizVideo.duration)) quizVideo.currentTime = quizVideo.duration * Number(seek.value) / 1000;
  });
  volume.addEventListener("input", () => { quizVideo.volume = Number(volume.value); });
  play.addEventListener("click", async () => {
    if (!quizVideo.paused) quizVideo.pause();
    else {
      try {
        await quizVideo.play();
      } catch {
        time.textContent = "Не удалось воспроизвести фрагмент";
      }
    }
  });
  quizVideo.addEventListener("timeupdate", updateQuizProgress);
  quizVideo.addEventListener("loadedmetadata", updateQuizProgress);
  if (quizVideo.readyState >= 1) updateQuizProgress();
  quizVideo.addEventListener("play", updateQuizControls);
  quizVideo.addEventListener("pause", updateQuizControls);
}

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
      // Если связь пропала, проверим ещё раз по таймеру.
    }
    window.setTimeout(pollDuel, interval);
  }

  window.setTimeout(pollDuel, interval);
}
