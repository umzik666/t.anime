class VideoPlayer {
  constructor(element) {
    this.element = element;
    this.video = element.querySelector("video");
    this.seek = element.querySelector("[data-seek]");
    this.volume = element.querySelector("[data-volume]");
    this.elapsed = element.querySelector("[data-current-time]");
    this.duration = element.querySelector("[data-duration]");
    this.speed = element.querySelector("[data-speed-select]");
    this.status = element.querySelector("[data-video-status]");
    this.workspace = element.closest("[data-player-workspace]");
    this.autoNext = this.workspace?.querySelector("[data-auto-next]");
    this.skipIntro = this.workspace?.querySelector("[data-skip-intro]");
    this.episodeProgress = this.workspace?.querySelector("[data-episode-progress]");
    this.lastSave = Date.now();
    this.savedPosition = Number(element.dataset.position) || 0;
    const seekTime = Number(new URLSearchParams(location.hash.slice(1)).get("t"));
    if (this.workspace && seekTime > 0) {
      this.savedPosition = seekTime;
      history.replaceState(null, "", location.pathname + location.search);
    }
    this.saving = null;
    this.saveQueued = false;
    this.positionInFlight = null;
    this.progressUrl = element.dataset.progressUrl;
    this.preferencesUrl = this.workspace?.dataset.playbackPreferencesUrl;
    this.csrf = element.querySelector("[name=csrfmiddlewaretoken]")?.value;
    this.isSeeking = false;

    this.attach();
    this.video.controls = false;
    element.classList.add("is-ready");
  }

  attach() {
    const { video, seek, volume, speed, element } = this;
    const mute = element.querySelector("[data-mute]");
    const fullscreen = element.querySelector("[data-fullscreen]");
    const pip = element.querySelector("[data-pip]");
    const selectSeason = this.workspace?.querySelector("[data-go-on-change]");
    const playlist = this.workspace?.querySelector(".playlist-episodes");
    const selected = playlist?.querySelector(".selected");
    if (selected) {
      const offset = selected.getBoundingClientRect().top - playlist.getBoundingClientRect().top;
      if (offset + selected.offsetHeight > playlist.clientHeight) {
        playlist.scrollTop = offset - (playlist.clientHeight - selected.offsetHeight) / 2;
      }
    }
    const initialRate = Number(element.dataset.speed);
    if (Number.isFinite(initialRate) && initialRate > 0) {
      video.playbackRate = initialRate;
      speed.value = String(initialRate);
    }

    video.addEventListener("loadedmetadata", () => this.restore());
    if (video.readyState >= 1) this.restore();
    video.addEventListener("durationchange", () => this.paint());
    video.addEventListener("timeupdate", () => {
      if (!this.isSeeking) this.paint();
      this.skipSegments();
      if (!video.paused && Date.now() - this.lastSave > 5000) this.save();
    });
    video.addEventListener("play", () => {
      window.clearTimeout(this.advanceTimer);
      this.playing(true);
    });
    video.addEventListener("pause", () => {
      this.playing(false);
      this.save();
    });
    video.addEventListener("ended", () => {
      this.save(true);
      if (this.autoNext?.checked && element.dataset.nextUrl) {
        this.advanceTimer = window.setTimeout(() => {
          if (this.autoNext.checked && video.ended) this.navigate(element.dataset.nextUrl, true);
        }, 5000);
      }
    });
    video.addEventListener("error", () => this.notice("Видео не удалось загрузить."));
    video.addEventListener("click", () => this.togglePlay());
    element.querySelectorAll("[data-play]").forEach((button) => {
      button.addEventListener("click", () => this.togglePlay());
    });
    element.querySelector("[data-previous]")?.addEventListener("click", () => this.navigate(element.dataset.previousUrl));
    element.querySelector("[data-next]")?.addEventListener("click", () => this.navigate(element.dataset.nextUrl));
    selectSeason?.addEventListener("change", () => this.navigate(selectSeason.value));

    this.workspace?.querySelectorAll("[data-playback-option]").forEach((link) => {
      link.addEventListener("click", (event) => {
        if (event.button || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
        event.preventDefault();
        if (link.getAttribute("aria-current") !== "true") this.changeSource(link.href);
      });
    });
    const qualityForm = this.workspace?.querySelector("[data-quality-form]");
    qualityForm?.addEventListener("change", () => qualityForm.requestSubmit());
    qualityForm?.addEventListener("submit", (event) => {
      event.preventDefault();
      const url = new URL(qualityForm.action, window.location.href);
      url.search = new URLSearchParams(new FormData(qualityForm)).toString();
      this.changeSource(url);
    });

    seek.addEventListener("input", () => {
      this.isSeeking = true;
      const position = Number(seek.value);
      if (Number.isFinite(video.duration)) video.currentTime = position;
      this.paint(position);
    });
    seek.addEventListener("change", () => {
      this.isSeeking = false;
      this.paint();
      this.save();
    });
    volume.addEventListener("input", () => {
      video.volume = Number(volume.value);
      video.muted = video.volume === 0;
    });
    video.addEventListener("volumechange", () => {
      const level = video.muted ? 0 : video.volume;
      volume.value = String(level);
      volume.style.setProperty("--played", `${level * 100}%`);
      mute.setAttribute("aria-pressed", String(video.muted));
      const label = video.muted ? "Включить звук" : "Отключить звук";
      mute.setAttribute("aria-label", label);
      mute.title = label;
    });
    mute.addEventListener("click", () => {
      if (video.volume === 0) video.volume = 0.5;
      video.muted = !video.muted;
    });
    speed.addEventListener("change", () => { video.playbackRate = Number(speed.value); });
    fullscreen.disabled = !document.fullscreenEnabled;
    fullscreen.addEventListener("click", async () => {
      try {
        if (document.fullscreenElement) await document.exitFullscreen();
        else await element.requestFullscreen();
      } catch {
        this.notice("Полноэкранный режим недоступен.");
      }
    });
    pip.disabled = !document.pictureInPictureEnabled || !video.requestPictureInPicture;
    pip.addEventListener("click", async () => {
      try {
        if (document.pictureInPictureElement) await document.exitPictureInPicture();
        else await video.requestPictureInPicture();
      } catch {
        this.notice("Режим «Картинка в картинке» недоступен.");
      }
    });

    this.loadToggle(this.autoNext, "tanime-auto-next", "autoplay");
    this.loadToggle(this.skipIntro, "tanime-skip-intro", "skip_segments");
    window.addEventListener("pagehide", () => this.save(true));
    if (this.workspace?.dataset.startPlaying === "true") video.play().catch(() => {});
  }

  loadToggle(toggle, key, setting) {
    if (!toggle || toggle.disabled) return;
    if (this.preferencesUrl) {
      toggle.addEventListener("change", async () => {
        const checked = toggle.checked;
        toggle.disabled = true;
        try {
          const response = await fetch(this.preferencesUrl, {
            method: "POST",
            credentials: "same-origin",
            headers: { "Content-Type": "application/json", "X-CSRFToken": this.csrf },
            body: JSON.stringify({ [setting]: checked }),
            keepalive: true,
          });
          if (!response.ok) throw new Error("Preference update failed");
        } catch {
          toggle.checked = !checked;
          this.notice("Не удалось сохранить настройки воспроизведения.");
        } finally {
          toggle.disabled = false;
        }
      });
      return;
    }
    try {
      const stored = localStorage.getItem(key);
      if (stored !== null) toggle.checked = stored === "true";
      toggle.addEventListener("change", () => localStorage.setItem(key, String(toggle.checked)));
    } catch {
      // Плеер работает и при отключённом localStorage.
    }
  }

  restore() {
    const { video } = this;
    if (this.savedPosition > 0 && Number.isFinite(video.duration) && this.savedPosition < video.duration) {
      video.currentTime = this.savedPosition;
    }
    this.paint();
  }

  formatTime(time) {
    const whole = Math.max(0, Math.floor(time) || 0);
    const hours = Math.floor(whole / 3600);
    const minutes = Math.floor(whole / 60) % 60;
    const seconds = whole % 60;
    const display = [minutes, seconds].map((part) => String(part).padStart(2, "0")).join(":");
    return hours ? `${hours}:${display}` : display;
  }

  paint(position = this.video.currentTime) {
    const duration = Number.isFinite(this.video.duration) ? this.video.duration : 0;
    const percentage = duration ? (position / duration) * 100 : 0;
    this.seek.max = String(duration);
    this.seek.value = String(position);
    this.seek.disabled = duration === 0;
    this.seek.style.setProperty("--played", `${percentage}%`);
    this.episodeProgress?.style.setProperty("--played", `${percentage}%`);
    this.elapsed.textContent = this.formatTime(position);
    this.duration.textContent = this.formatTime(duration);
  }

  notice(message) {
    this.status.textContent = message;
    this.status.hidden = false;
  }

  playing(playing) {
    const moveFocus = playing && this.element.querySelector(".video-big-play:focus-visible");
    this.element.classList.toggle("is-playing", playing);
    const label = playing ? "Пауза" : "Воспроизвести";
    this.element.querySelectorAll("[data-play]").forEach((button) => {
      button.setAttribute("aria-label", label);
      button.title = label;
      const playIcon = button.querySelector("[data-play-icon]");
      const pauseIcon = button.querySelector("[data-pause-icon]");
      if (playIcon) playIcon.hidden = playing;
      if (pauseIcon) pauseIcon.hidden = !playing;
    });
    if (moveFocus) this.element.querySelector(".video-toolbar [data-play]")?.focus({ preventScroll: true });
  }

  async togglePlay() {
    if (!this.video.paused) {
      this.video.pause();
      return;
    }
    try {
      await this.video.play();
      this.status.hidden = true;
    } catch {
      this.notice("Не удалось начать воспроизведение.");
    }
  }

  skipSegments() {
    if (!this.skipIntro?.checked || this.video.paused) return;
    const intro = Number(this.element.dataset.introEnd);
    const outro = Number(this.element.dataset.outroStart);
    const { currentTime, duration } = this.video;
    if (intro > currentTime && intro < duration) this.video.currentTime = intro;
    if (outro > 0 && currentTime >= outro && currentTime < duration) this.video.currentTime = duration;
  }

  save(keepalive = false) {
    const { duration, currentTime } = this.video;
    if (!this.progressUrl || !this.csrf || !Number.isFinite(duration) || duration < 1) return;
    const position = Math.min(currentTime, duration);
    if (Math.abs(this.savedPosition - position) < 0.25 && position !== duration) return;
    if (this.saving && !keepalive) {
      this.saveQueued = true;
      return this.saving;
    }
    if (position === this.positionInFlight) return;

    this.lastSave = Date.now();
    const request = fetch(this.progressUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": this.csrf },
      body: JSON.stringify({ position, duration }),
      keepalive,
    }).then((response) => {
      if (response.ok) this.savedPosition = position;
      if (!response.ok && !keepalive) this.notice("Не удалось сохранить прогресс просмотра.");
    }).catch(() => {
      if (!keepalive) this.notice("Не удалось сохранить прогресс просмотра.");
    });
    if (keepalive) return;

    this.positionInFlight = position;
    this.saving = request.finally(() => {
      this.saving = null;
      this.positionInFlight = null;
      if (this.saveQueued) {
        this.saveQueued = false;
        this.save();
      }
    });
    return this.saving;
  }

  async changeSource(path) {
    window.clearTimeout(this.advanceTimer);
    const url = new URL(path, window.location.href);
    if (!this.video.paused) url.searchParams.set("autoplay", "1");
    if (this.video.currentTime > 0) url.hash = "t=" + this.video.currentTime.toFixed(2);
    this.video.pause();
    await this.saving;
    await this.save();
    window.location.assign(url);
  }

  navigate(path, autoStart = false) {
    if (!path) return;
    window.clearTimeout(this.advanceTimer);
    this.save(true);
    const url = new URL(path, window.location.href);
    const current = new URLSearchParams(window.location.search);
    for (const name of ["variant", "quality"]) {
      if (current.has(name) && !url.searchParams.has(name)) {
        url.searchParams.set(name, current.get(name));
      }
    }
    if (autoStart) url.searchParams.set("autoplay", "1");
    window.location.assign(url);
  }
}

document.querySelectorAll("[data-player]").forEach((element) => new VideoPlayer(element));

document.querySelectorAll("[data-player-workspace]:not(:has([data-player])) [data-go-on-change]").forEach((season) => {
  season.addEventListener("change", () => location.assign(season.value));
});
