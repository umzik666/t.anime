document.addEventListener("click", (event) => {
  const button = event.target.closest(".account-password-toggle");
  if (!button) return;
  const field = button.parentElement.querySelector("input");
  const showing = field.type === "password";
  field.type = showing ? "text" : "password";
  button.setAttribute("aria-pressed", String(showing));
  button.setAttribute("aria-label", showing ? "Скрыть пароль" : "Показать пароль");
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

document.addEventListener("change", (event) => {
  if (!event.target.matches("[data-profile-avatar]")) return;
  const filename = document.querySelector("[data-profile-avatar-filename]");
  if (filename) filename.textContent = event.target.files[0]?.name || "";
});

const accountNav = document.querySelector("#account-nav");
if (accountNav) {
  const links = [...accountNav.querySelectorAll("a.account-nav-link")];
  const addressOf = ({ pathname, search }) => pathname + search;
  let shownAddress = addressOf(window.location);
  let request = null;

  const markCurrent = (current) => {
    links.forEach((link) => {
      link.classList.toggle("active", link === current);
      if (link === current) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
  };

  const fetchPage = async (url, signal) => {
    const response = await fetch(url, { signal });
    if (!response.ok || response.redirected) return null;
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    return page.querySelector("#account-nav") && page.querySelector(".account-main") ? page : null;
  };

  const showPage = (page) => {
    const content = document.querySelector("#content");
    const notices = page.querySelector("#content > .notices");
    document.title = page.title;
    content.querySelector(":scope > .notices")?.remove();
    if (notices) content.prepend(document.importNode(notices, true));
    document.querySelector(".account-main").replaceWith(document.importNode(page.querySelector(".account-main"), true));
    document.querySelector(".account-nav-toggle")?.setAttribute("aria-expanded", "false");
  };

  const openSection = async (link, { back = false, scroll = 0 } = {}) => {
    request?.abort();
    const current = new AbortController();
    request = current;
    markCurrent(link);
    let page = null;
    try {
      page = await fetchPage(link.href, current.signal);
    } catch {
      page = null;
    }
    if (current.signal.aborted) return;
    if (!page) {
      if (back) window.location.reload();
      else window.location.assign(link.href);
      return;
    }
    if (!back && addressOf(link) !== shownAddress) {
      history.replaceState({ scroll: window.scrollY }, "");
      history.pushState(null, "", link.href);
    }
    shownAddress = addressOf(link);
    showPage(page);
    window.scrollTo({ top: scroll, behavior: "instant" });
  };

  accountNav.addEventListener("click", (event) => {
    const link = event.target.closest("a.account-nav-link");
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    openSection(link);
  });

  window.addEventListener("popstate", (event) => {
    const address = addressOf(window.location);
    const link = links.find((item) => addressOf(item) === address);
    if (address === shownAddress) {
      request?.abort();
      if (link) markCurrent(link);
      return;
    }
    if (link) openSection(link, { back: true, scroll: event.state?.scroll || 0 });
    else window.location.reload();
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
