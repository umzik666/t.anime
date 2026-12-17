const reviewText = document.querySelector("[data-review-text]");
const reviewCount = document.querySelector("[data-review-count]");

if (reviewText && reviewCount) {
  const form = reviewText.form;
  const draftKey = "review:" + location.pathname;
  if (form.dataset.guestReview) {
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      try {
        sessionStorage.setItem(draftKey, JSON.stringify({
          text: reviewText.value,
          rating: form.elements.rating.value,
          spoiler: form.elements.spoiler.checked,
        }));
      } catch {
        // Браузер может запрешать хранение черновика
      }
      location.assign(form.dataset.guestReview);
    });
  } else if (location.hash === "#write-review") {
    try {
      const draft = JSON.parse(sessionStorage.getItem(draftKey));
      if (draft && !reviewText.value) {
        reviewText.value = draft.text;
        form.elements.rating.value = draft.rating;
        form.elements.spoiler.checked = draft.spoiler;
      }
      sessionStorage.removeItem(draftKey);
    } catch {
      // При отключённом хранилище форма остаётся доступной
    }
  }

  const updateReviewCount = () => { reviewCount.value = String(reviewText.value.length); };
  reviewText.addEventListener("input", updateReviewCount);
  updateReviewCount();
}
