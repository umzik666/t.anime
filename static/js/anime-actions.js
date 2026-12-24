const saveStatus = document.querySelector("p[data-save-status]");

function submitInPlace(form, onSuccess) {
  const buttons = form.querySelectorAll("button");
  const status = form.querySelector("[data-save-status]") || saveStatus;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (form.hasAttribute("aria-busy")) return;
    form.setAttribute("aria-busy", "true");
    buttons.forEach((button) => button.setAttribute("aria-disabled", "true"));
    status.textContent = "";
    try {
      // The hidden field named "action" shadows form.action.
      const response = await fetch(form.getAttribute("action"), {
        method: "POST",
        headers: { Accept: "application/json" },
        body: new FormData(form, event.submitter),
        redirect: "manual",
        signal: AbortSignal.timeout?.(15000),
      });
      if (response.type === "opaqueredirect" || [401, 403].includes(response.status)) {
        status.textContent = "Сессия истекла. Войдите снова и повторите попытку.";
        return;
      }
      const data = await response.json();
      if (!response.ok) {
        status.textContent = data.error || "Не удалось сохранить. Попробуйте ещё раз.";
        return;
      }
      onSuccess(data, status);
    } catch {
      status.textContent = "Не удалось сохранить. Попробуйте ещё раз.";
    } finally {
      form.removeAttribute("aria-busy");
      buttons.forEach((button) => button.removeAttribute("aria-disabled"));
    }
  });
}

document.querySelectorAll("[data-favorite-form]").forEach((form) => {
  const button = form.querySelector("button");
  const label = button.querySelector("span");
  submitInPlace(form, ({ is_favorite: active }) => {
    if (typeof active !== "boolean") throw new Error("Invalid favorite state");
    form.elements.namedItem("action").value = active ? "remove" : "add";
    button.setAttribute("aria-pressed", String(active));
    button.title = active ? "Убрать из избранного" : "В избранное";
    button.querySelector("img").src = active ? form.dataset.activeIcon : form.dataset.inactiveIcon;
    if (label) label.textContent = active ? "В избранном" : "В избранное";
  });
});

document.querySelectorAll("[data-collection-form]").forEach((form) => {
  submitInPlace(form, ({ created }) => {
    if (typeof created !== "boolean") throw new Error("Invalid collection state");
    form.closest("dialog").close();
    saveStatus.textContent = created ? "Аниме добавлено в список." : "Аниме уже в этом списке.";
  });
});

document.querySelectorAll("[data-vote-form]").forEach((form) => {
  submitInPlace(form, ({ counts, vote }) => {
    form.querySelectorAll("[name=vote]").forEach((button) => {
      button.querySelector("span").textContent = counts[button.value];
      button.setAttribute("aria-pressed", String(vote === (button.value === "like" ? 1 : -1)));
    });
  });
});

document.querySelectorAll("[data-comment-form]").forEach((form) => {
  submitInPlace(form, ({ username, text }, status) => {
    const entry = document.createElement("div");
    const author = document.createElement("strong");
    const body = document.createElement("div");
    author.textContent = username;
    body.className = "comment-body";
    body.textContent = text.replace(/\r\n?/g, "\n");
    entry.append(author, body);
    form.parentElement.querySelector("[data-empty-comments]")?.remove();
    form.before(entry);
    if (form.elements.text.value.trim() === body.textContent) form.reset();
    status.textContent = "Комментарий опубликован.";
  });
});

document.querySelector("[data-save-login]")?.addEventListener("click", (event) => {
  const video = document.querySelector("[data-player] video");
  if (!video) return;
  const login = new URL(event.currentTarget.href);
  const time = video.currentTime > 0 && !video.ended ? "#t=" + video.currentTime : "";
  login.searchParams.set("next", location.pathname + location.search + time);
  event.currentTarget.href = login.href;
});
