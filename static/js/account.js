document.querySelectorAll(".account-password-toggle").forEach((button) => {
  button.addEventListener("click", () => {
    const field = button.parentElement.querySelector("input");
    const showing = field.type === "password";
    field.type = showing ? "text" : "password";
    button.setAttribute("aria-pressed", String(showing));
    button.setAttribute("aria-label", showing ? "Скрыть пароль" : "Показать пароль");
  });
});

const profileAvatar = document.querySelector("[data-profile-avatar]");
const profileAvatarFilename = document.querySelector("[data-profile-avatar-filename]");
if (profileAvatar && profileAvatarFilename) {
  profileAvatar.addEventListener("change", () => {
    profileAvatarFilename.textContent = profileAvatar.files[0]?.name || "";
  });
}

document.querySelectorAll("dialog[data-active-dialog]").forEach((dialog) => {
  dialog.removeAttribute("open");
  dialog.showModal();
  dialog.addEventListener("close", () => {
    window.location.assign(dialog.dataset.closeUrl);
  });
});

const timer = document.querySelector("[data-quiz-timer]");
if (timer) {
  const endAt = Date.now() + Number(timer.dataset.quizTimer) * 1000;
  const submit = document.querySelector("[data-quiz-submit]");
  const updateTimer = () => {
    const remaining = Math.max(0, Math.ceil((endAt - Date.now()) / 1000));
    timer.textContent = remaining;
    if (remaining === 0 && submit) submit.disabled = true;
  };
  updateTimer();
  window.setInterval(updateTimer, 250);
}

const quizVideo = document.querySelector("[data-quiz-video]");
if (quizVideo) {
  const seek = document.querySelector("[data-quiz-seek]");
  const volume = document.querySelector("[data-quiz-volume]");
  const play = document.querySelector("[data-quiz-play]");
  const time = document.querySelector("[data-quiz-time]");
  const playIcon = play.querySelector("img");
  const playPath = playIcon.src;
  const pausePath = playPath.replace("/play.svg", "/pause.svg");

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
    playIcon.src = quizVideo.paused ? playPath : pausePath;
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
  quizVideo.addEventListener("play", updateQuizControls);
  quizVideo.addEventListener("pause", updateQuizControls);
}
