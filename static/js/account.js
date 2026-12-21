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

document.querySelectorAll("[data-card-form]").forEach((form) => {
  const number = form.querySelector("[data-card-number]");
  const expiry = form.querySelector("[data-card-expiry]");
  const holder = form.querySelector("[data-card-holder]");
  const cvc = form.querySelector('input[name="cvc"]');
  const renew = form.querySelector('input[name="renew"]');
  const hint = form.querySelector("[data-renew-hint]");
  const submit = form.querySelector("[data-card-submit]");
  const preview = form.closest(".billing-card-body").querySelector(".billing-preview");
  const show = (name, text) => { preview.querySelector(`[data-card-preview-${name}]`).textContent = text; };
  const digits = (value, max) => value.replace(/\D/g, "").slice(0, max);
  const brandOf = (value) => {
    if (value.startsWith("4")) return "visa";
    if (/^(5[1-5]|2[2-7])/.test(value)) return "mastercard";
    if (value.startsWith("9")) return "elcart";
    return "visa";
  };

  number.addEventListener("input", () => {
    const value = digits(number.value, 16);
    number.value = value.replace(/(\d{4})(?=\d)/g, "$1 ");
    show("number", `•••• •••• •••• ${value.length > 12 ? value.slice(12).padEnd(4, "•") : "••••"}`);
    const brand = brandOf(value);
    preview.querySelectorAll("[data-brand]").forEach((chip) => chip.classList.toggle("is-active", chip.dataset.brand === brand));
  });
  expiry.addEventListener("input", (event) => {
    const value = digits(expiry.value, 4);
    const deleting = event.inputType && event.inputType.startsWith("delete");
    expiry.value = value.length > 2 || (value.length === 2 && !deleting) ? `${value.slice(0, 2)} / ${value.slice(2)}` : value;
    show("expiry", value ? `${value.slice(0, 2).padEnd(2, "М")} / ${value.slice(2).padEnd(2, "Г")}` : "ММ / ГГ");
  });
  cvc.addEventListener("input", () => { cvc.value = digits(cvc.value, 3); });
  holder.addEventListener("input", () => { show("holder", holder.value.trim().toUpperCase() || "ИМЯ НА КАРТЕ"); });
  if (holder.value) show("holder", holder.value.trim().toUpperCase());
  if (expiry.value) expiry.dispatchEvent(new Event("input"));

  form.querySelectorAll(".billing-field").forEach((field) => {
    field.addEventListener("input", () => {
      if (!field.classList.contains("has-error")) return;
      field.classList.remove("has-error");
      const fieldHint = field.querySelector("[data-hint]");
      if (fieldHint) fieldHint.textContent = fieldHint.dataset.hint;
    });
  });

  if (renew && hint) {
    const sync = () => {
      hint.textContent = renew.checked ? hint.dataset.on : hint.dataset.off;
      if (!submit.dataset.touched) return;
      submit.textContent = renew.checked ? submit.dataset.primary : submit.dataset.default;
    };
    renew.addEventListener("change", () => { submit.dataset.touched = "1"; sync(); });
    sync();
  }
});
