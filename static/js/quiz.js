(() => {
  const page = document.querySelector("[data-quiz]");
  if (!page) return;

  const dialog = page.querySelector("[data-quiz-dialog]");
  if (dialog) {
    dialog.removeAttribute("open");
    dialog.showModal();
    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      dialog.querySelector(".quiz-close").click();
    });
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) event.stopPropagation();
    });
    if (dialog.matches(".quiz-entry") && !matchMedia("(pointer: coarse)").matches) {
      dialog.querySelector("input[name=code]").focus({ preventScroll: true });
    }
  }

  const clearOnBackspace = (event) => {
    if (event.key === "Backspace" && !event.isComposing) {
      event.preventDefault();
      event.target.value = "";
      event.target.dispatchEvent(new Event("input"));
    }
  };

  const join = page.querySelector("[data-join]");
  if (join) {
    const code = join.elements.code;
    const help = join.querySelector("#code-help");
    code.addEventListener("input", () => {
      code.value = code.value.replace(/\D/g, "").slice(0, 6);
      code.removeAttribute("aria-invalid");
      help.classList.remove("quiz-error");
      help.textContent = code.value
        ? "Enter — войти в комнату   ·   Backspace — очистить код"
        : "Введите код ведущего или создайте свою комнату.";
    });
    code.addEventListener("keydown", clearOnBackspace);
    join.addEventListener("submit", (event) => {
      if (code.value.length === 6) return;
      event.preventDefault();
      code.setAttribute("aria-invalid", "true");
      help.classList.add("quiz-error");
      help.textContent = "Введите 6 цифр кода комнаты.";
      code.focus();
    });
  }

  const copy = page.querySelector("[data-copy-code]");
  if (copy) {
    const hint = page.querySelector("[data-invite]");
    const original = hint.textContent;
    let restore;
    copy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(copy.textContent.replace(/\s/g, ""));
        hint.textContent = "Код скопирован";
      } catch {
        window.getSelection().selectAllChildren(copy);
        hint.textContent = "Код выделен. Скопируйте его и отправьте друзьям.";
      }
      clearTimeout(restore);
      restore = setTimeout(() => { hint.textContent = original; }, 2000);
    });
  }

  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const pulse = (element) => {
    if (!reduced.matches) element.animate(
      [{ transform: "scale(1.15)", color: "#dcc36c" }, { transform: "scale(1)" }],
      { duration: 380, easing: "ease-out" }
    );
  };

  const formatScore = (score) => String(score).replace(/\B(?=(\d{3})+(?!\d))/g, "\u00a0");
  const playerName = (player) => player.me ? `Вы (${player.name})` : player.name;

  function updateSeats(players) {
    const seats = page.querySelectorAll(".quiz-seats li");
    seats.forEach((seat, index) => {
      const player = players[index];
      const name = player ? playerName(player) : "Свободное место";
      if (seat.querySelector("span")?.textContent === name || (!player && seat.classList.contains("empty"))) return;
      const label = document.createElement("span");
      label.textContent = name;
      seat.replaceChildren(seat.querySelector(".icon"), label);
      seat.classList.toggle("empty", !player);
      seat.classList.toggle("is-me", Boolean(player?.me));
      if (player?.host) {
        const role = document.createElement("small");
        role.textContent = "Ведущий";
        seat.append(role);
      }
    });
  }

  function updateBoard(state) {
    const board = page.querySelector("[data-standings]");
    const rows = [...board.children];
    const positions = rows.map((row) => row.offsetTop);
    const existing = new Map(rows.map((row) => [row.children[1].textContent, row]));
    page.querySelectorAll("[data-player-count]").forEach((count) => {
      count.textContent = state.players.length;
    });
    if (state.phase === "lobby" || state.phase === "countdown") updateSeats(state.players);
    state.players.forEach((player, index) => {
      const name = playerName(player);
      const row = existing.get(name) || rows[0].cloneNode(true);
      existing.delete(name);
      const from = rows.indexOf(row);
      if (from < 0) {
        row.children[1].textContent = name;
        row.classList.toggle("is-me", player.me);
      }
      const score = formatScore(player.score);
      if (row.lastElementChild.textContent !== score) {
        row.lastElementChild.textContent = score;
        pulse(row.lastElementChild);
      }
      if (row !== board.children[index]) board.insertBefore(row, board.children[index] || null);
      if (from !== index) {
        row.firstElementChild.textContent = index + 1;
        if (!reduced.matches && from >= 0 && index < positions.length) row.animate(
          [{ transform: `translateY(${positions[from] - positions[index]}px)` }, { transform: "none" }],
          { duration: 320, easing: "ease-out" }
        );
      }
      if (player.me) page.querySelector("[data-score]").textContent = score;
    });
    existing.forEach((row) => row.remove());
    if (["playing", "reveal"].includes(state.phase)) {
      page.querySelector("[data-place]").textContent = `${state.place}-е место`;
    }
  }

  async function poll() {
    let delay = page.dataset.phase === "countdown" ? 350 : 1200;
    try {
      const response = await fetch(page.dataset.status, { cache: "no-store" });
      if (!response.ok) throw new Error();
      const state = await response.json();
      if (state.phase !== page.dataset.phase || (state.players &&
          (String(state.round) !== page.dataset.round ||
           (state.phase === "lobby" && state.host !== (page.dataset.host === "yes"))))) {
        window.location.reload();
        return;
      }
      if (state.players) {
        updateBoard(state);
        const counter = page.querySelector("[data-countdown]");
        if (counter && Number(counter.textContent) !== state.countdown) {
          counter.textContent = state.countdown;
          pulse(counter);
        }
        const next = page.querySelector("[data-next]");
        if (next) {
          next.disabled = !state.host || !state.ready;
          delay = 500;
        }
      }
    } catch {
      delay = 2500;
    }
    setTimeout(poll, delay);
  }
  if (page.dataset.status) setTimeout(poll, page.dataset.phase === "countdown" ? 200 : 900);

  const timer = page.querySelector("[data-remaining]");
  if (!timer) return;
  const deadline = performance.now() + Number(timer.dataset.remaining);
  const form = page.querySelector("[data-quiz-answer]");
  const answer = form.elements.manual_answer;
  const help = form.querySelector("label");
  const media = page.querySelector("[data-fragment]");
  const screen = page.querySelector(".quiz-screen");
  const play = page.querySelector("[data-play]");
  const status = page.querySelector("[data-audio-message]");
  const timeline = page.querySelector("[data-timeline]");
  const elapsed = page.querySelector("[data-time]");
  const volume = page.querySelector("[data-volume]");
  const mute = page.querySelector("[data-mute]");
  const repeat = page.querySelector("[data-repeat]");
  let submitted = false;
  let language = "";

  function tick() {
    const left = Math.max(0, Math.ceil((deadline - performance.now()) / 1000));
    timer.textContent = left;
    timer.parentElement.parentElement.classList.toggle("urgent", left <= 5);
    if (left > 0) {
      setTimeout(tick, 150);
    } else if (!submitted) {
      media.pause();
      form.requestSubmit();
    }
  }

  form.addEventListener("submit", (event) => {
    if (submitted) return event.preventDefault();
    if (performance.now() < deadline && !answer.value.trim() && event.submitter?.name !== "skip") {
      event.preventDefault();
      help.textContent = "Сначала введите название аниме. Попытка сохранена.";
      help.classList.add("quiz-error");
      answer.setAttribute("aria-invalid", "true");
      answer.focus();
      return;
    }
    submitted = true;
    media.pause();
  });

  answer.addEventListener("input", () => {
    help.classList.remove("quiz-error");
    answer.removeAttribute("aria-invalid");
    const label = language || (/[a-z]/i.test(answer.value) ? "English" : "Русский");
    help.textContent = answer.value || language
      ? `${label}   ·   Tab — сменить язык   ·   Backspace — очистить   ·   Enter — ответить`
      : "Введите название аниме и нажмите Enter";
  });
  answer.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.altKey || event.metaKey || event.isComposing) return;
    if (event.key === "Tab" && !event.shiftKey && answer.value) {
      event.preventDefault();
      const english = "qwertyuiop[]asdfghjkl;'zxcvbnm,.";
      const russian = "йцукенгшщзхъфывапролджэячсмитьбю";
      const toEnglish = /[а-яё]/i.test(answer.value);
      language = toEnglish ? "English" : "Русский";
      const [from, to] = toEnglish ? [russian, english] : [english, russian];
      answer.value = [...answer.value].map((char) => {
        const index = from.indexOf(char.toLowerCase());
        if (index < 0) return char;
        return char === char.toUpperCase() ? to[index].toUpperCase() : to[index];
      }).join("");
      answer.dispatchEvent(new Event("input"));
    } else if (event.key === "Backspace") {
      language = "";
      clearOnBackspace(event);
    }
  });

  const format = (value) => "00:" + String(Math.floor(value)).padStart(2, "0");
  function progress() {
    timeline.value = media.currentTime;
    timeline.style.setProperty("--played", `${timeline.position * 100}%`);
    elapsed.textContent = `${format(timeline.value)} / ${format(timeline.max)}`;
    if (media.currentTime >= timeline.max) media.pause();
  }

  function adjustVolume(value) {
    volume.value = value;
    media.volume = Number(volume.value);
    volume.style.setProperty("--volume", `${media.volume * 100}%`);
    mute.setAttribute("aria-label", media.volume ? "Выключить звук" : "Включить звук");
    mute.querySelector("img").src = mute.querySelector("img").src.replace(/volume-(high|mute)/, media.volume ? "volume-high" : "volume-mute");
    try { sessionStorage.setItem("quiz-volume", volume.value); } catch {}
  }
  try { volume.value = sessionStorage.getItem("quiz-volume") ?? volume.value; } catch {}
  adjustVolume(volume.value);
  volume.addEventListener("input", () => adjustVolume(volume.value));
  let lastVolume = .75;
  mute.addEventListener("click", () => {
    if (media.volume) lastVolume = media.volume;
    adjustVolume(media.volume ? 0 : lastVolume);
  });

  async function listen() {
    try {
      await media.play();
      status.textContent = "";
    } catch (error) {
      status.textContent = error.name === "NotAllowedError"
        ? "Нажмите на карточку, чтобы включить звук"
        : "Не удалось загрузить фрагмент";
    }
  }
  play.addEventListener("click", () => {
    if (media.ended || media.currentTime >= timeline.max) repeat.requestSubmit();
    else if (media.paused) listen();
    else media.pause();
  });
  repeat.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = repeat.querySelector("button");
    if (button.disabled || submitted) return;
    button.disabled = true;
    try {
      const response = await fetch(repeat.action, {
        method: "POST", body: new FormData(repeat), headers: { Accept: "application/json" }
      });
      if (response.redirected) return window.location.reload();
      if (!response.ok) throw new Error();
      const data = await response.json();
      page.querySelector("[data-score]").textContent = formatScore(data.score);
      media.currentTime = 0;
      await listen();
      answer.focus({ preventScroll: true });
    } catch {
      status.textContent = "Не удалось повторить фрагмент. Проверьте соединение.";
    } finally {
      button.disabled = false;
    }
  });
  media.addEventListener("play", () => {
    screen.classList.add("is-playing");
    play.setAttribute("aria-label", "Пауза");
  });
  media.addEventListener("pause", () => {
    screen.classList.remove("is-playing");
    play.setAttribute("aria-label", "Воспроизвести фрагмент");
    status.textContent = (media.ended || media.currentTime >= timeline.max)
      ? "Фрагмент закончился" : "Нажмите на карточку, чтобы продолжить";
  });
  media.addEventListener("timeupdate", progress);
  if (!matchMedia("(pointer: coarse)").matches) answer.focus({ preventScroll: true });
  tick();
  listen();
})();
