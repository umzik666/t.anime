function dialogBackdropAt(event) {
  const dialog = event.target;
  if (!(dialog instanceof HTMLDialogElement && dialog.matches(":modal"))) return null;
  const { top, right, bottom, left } = dialog.getBoundingClientRect();
  const outside = event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom;
  return outside ? dialog : null;
}

let pressedBackdrop = null;
document.addEventListener("pointerdown", (event) => {
  pressedBackdrop = event.isPrimary && event.button === 0 ? dialogBackdropAt(event) : null;
});

document.addEventListener("pointercancel", () => { pressedBackdrop = null; });

document.addEventListener("click", (event) => {
  if (event.target.closest("[data-close-dialog]")) event.target.closest("dialog")?.close();

  const opener = event.target.closest("[data-open-dialog]");
  if (opener && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
    const dialog = document.getElementById(opener.dataset.openDialog);
    if (dialog instanceof HTMLDialogElement && !dialog.open) {
      event.preventDefault();
      dialog.showModal();
    }
  }

  const backdrop = pressedBackdrop;
  pressedBackdrop = null;
  if (backdrop && backdrop === dialogBackdropAt(event)) backdrop.close();

  document.querySelectorAll("details.dropdown[open]").forEach((dropdown) => {
    if (!dropdown.contains(event.target)) dropdown.open = false;
  });
});

async function fetchDialog(url) {
  try {
    const response = await fetch(url);
    if (!response.ok || response.redirected) return null;
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    return page.querySelector("dialog[data-active-dialog]");
  } catch {
    return null;
  }
}

let dialogLoading = false;
document.addEventListener("click", async (event) => {
  const link = event.target.closest("a[data-load-dialog]");
  if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  if (dialogLoading) return;
  dialogLoading = true;
  const loaded = await fetchDialog(link.href);
  dialogLoading = false;
  if (!loaded) {
    window.location.assign(link.href);
    return;
  }
  const dialog = document.importNode(loaded, true);
  dialog.removeAttribute("open");
  dialog.querySelectorAll("form:not([action])").forEach((form) => { form.action = link.href; });
  dialog.querySelectorAll(`a[href="${dialog.dataset.closeUrl}"]`).forEach((cancel) => {
    cancel.addEventListener("click", (click) => {
      click.preventDefault();
      dialog.close();
    });
  });
  dialog.addEventListener("close", () => dialog.remove());
  (document.querySelector(".account-main") || document.querySelector("main")).append(dialog);
  dialog.showModal();
});

document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || event.defaultPrevented) return;
  const dropdown = event.target.closest("details.dropdown[open]");
  if (dropdown) {
    const select = event.target.closest("select");
    if (select && CSS.supports("selector(:open)") && select.matches(":open")) return;
    dropdown.open = false;
    dropdown.querySelector("summary")?.focus();
  }
});

document.querySelectorAll("[data-disclosure]").forEach((button) => {
  button.hidden = false;
  button.addEventListener("click", () => {
    button.setAttribute("aria-expanded", String(button.getAttribute("aria-expanded") !== "true"));
  });
});

document.querySelectorAll("[data-submit-on-change]").forEach((field) => {
  field.addEventListener("change", () => field.form?.requestSubmit());
});

const catalogFilters = document.querySelector("#catalog-filters");
if (catalogFilters) {
  const form = catalogFilters.querySelector("form");
  const search = document.querySelector(".catalog-toolbar input[type=search]");
  const more = form.querySelector(".more-genres");
  catalogFilters.addEventListener("close", () => {
    form.reset();
    more?.setAttribute("aria-expanded", "false");
  });
  form.addEventListener("submit", () => { form.elements.q.value = search.value; });
  more?.addEventListener("click", () => {
    if (more.getAttribute("aria-expanded") === "false") catalogFilters.scrollTop = 0;
  });
}

document.querySelectorAll("[data-clear-group]").forEach((all) => {
  const fields = [...all.form.elements].filter((field) => field.name === all.dataset.clearGroup);
  all.addEventListener("change", () => {
    if (all.checked) fields.forEach((field) => { field.checked = false; });
    else all.checked = !fields.some((field) => field.checked);
  });
  fields.forEach((field) => {
    field.addEventListener("change", () => {
      all.checked = !fields.some((choice) => choice.checked);
    });
  });
});
