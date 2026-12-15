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
