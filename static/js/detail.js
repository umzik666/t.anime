const reviewText = document.querySelector("[data-review-text]");
const reviewCount = document.querySelector("[data-review-count]");

if (reviewText && reviewCount) {
  const updateReviewCount = () => { reviewCount.value = String(reviewText.value.length); };
  reviewText.addEventListener("input", updateReviewCount);
  updateReviewCount();
}
