document.querySelectorAll(".account-password-toggle").forEach((button) => {
  button.addEventListener("click", () => {
    const field = button.parentElement.querySelector("input");
    const showing = field.type === "password";
    field.type = showing ? "text" : "password";
    button.setAttribute("aria-pressed", String(showing));
    button.setAttribute("aria-label", showing ? "Скрыть пароль" : "Показать пароль");
  });
});

document.querySelectorAll("[data-code-input]").forEach((wrapper) => {
  const source = wrapper.querySelector("input");
  if (!source) return;
  const length = 6;
  const boxes = document.createElement("div");
  boxes.className = "auth-code-boxes";
  const cells = Array.from({ length }, (_, index) => {
    const cell = document.createElement("input");
    cell.type = "text";
    cell.inputMode = "numeric";
    cell.placeholder = "•";
    cell.autocomplete = index === 0 ? "one-time-code" : "off";
    cell.setAttribute("aria-label", `Цифра ${index + 1} из ${length}`);
    cell.value = source.value[index] || "";
    boxes.append(cell);
    return cell;
  });
  const sync = () => { source.value = cells.map((cell) => cell.value).join(""); };
  const fill = (start, digits) => {
    digits.slice(0, length - start).split("").forEach((digit, offset) => { cells[start + offset].value = digit; });
    sync();
    cells[Math.min(start + digits.length, length - 1)].focus();
  };
  cells.forEach((cell, index) => {
    cell.addEventListener("input", () => {
      const digits = cell.value.replace(/\D/g, "");
      cell.value = "";
      if (digits) fill(index, digits); else sync();
    });
    cell.addEventListener("keydown", (event) => {
      if (event.key === "Backspace" && !cell.value && index > 0) {
        cells[index - 1].value = "";
        cells[index - 1].focus();
        sync();
        event.preventDefault();
      } else if (event.key === "ArrowLeft" && index > 0) {
        cells[index - 1].focus();
      } else if (event.key === "ArrowRight" && index < length - 1) {
        cells[index + 1].focus();
      }
    });
    cell.addEventListener("paste", (event) => {
      const digits = (event.clipboardData?.getData("text") || "").replace(/\D/g, "");
      if (!digits) return;
      event.preventDefault();
      fill(index, digits);
    });
  });
  source.tabIndex = -1;
  source.setAttribute("aria-hidden", "true");
  wrapper.classList.add("is-enhanced");
  wrapper.append(boxes);
  const label = document.querySelector(`label[for="${source.id}"]`);
  if (label) label.htmlFor = "";
  if (!source.value && !document.querySelector(".errorlist")) cells[0].focus();
  else cells[Math.min(source.value.length, length - 1)].focus();
});

document.querySelectorAll("[data-resend]").forEach((form) => {
  const left = form.querySelector("[data-resend-left]");
  const timer = form.querySelector("[data-resend-timer]");
  const button = form.querySelector("[data-resend-button]");
  let seconds = Number(left?.dataset.seconds || 0);
  if (!left || !button || seconds <= 0) return;
  const tick = () => {
    seconds -= 1;
    if (seconds <= 0) {
      timer.hidden = true;
      button.disabled = false;
      clearInterval(interval);
      return;
    }
    left.textContent = `00:${String(seconds).padStart(2, "0")}`;
  };
  const interval = setInterval(tick, 1000);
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
