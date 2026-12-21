document.addEventListener("click", (event) => {
  if (event.target.closest("[data-close-dialog]")) event.target.closest("dialog")?.close();

  const opener = event.target.closest("[data-open-dialog]");
  if (opener) {
    const dialog = document.getElementById(opener.dataset.openDialog);
    if (dialog instanceof HTMLDialogElement && !dialog.open) dialog.showModal();
  }

  if (event.target instanceof HTMLDialogElement && event.target.open) {
    const { top, right, bottom, left } = event.target.getBoundingClientRect();
    if (event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom) {
      event.target.close();
    }
  }

  document.querySelectorAll("details.dropdown[open]").forEach((dropdown) => {
    if (!dropdown.contains(event.target)) dropdown.open = false;
  });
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
