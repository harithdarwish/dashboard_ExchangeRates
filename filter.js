function filterByMonth(month, btn) {
  const rows = document.querySelectorAll("#bnmTable tbody tr");
  const metaEl = document.getElementById("metaInfo");
  const updatedText = document.body.dataset.updated || "";
  let visibleCount = 0;

  rows.forEach((row) => {
    const rowMonth = row.getAttribute("data-month") || "";
    const show = month === "ALL" || rowMonth === month;
    row.style.display = show ? "" : "none";
    if (show) visibleCount += 1;
  });

  document.querySelectorAll(".filter-btn").forEach((b) => b.classList.remove("active"));
  if (btn) btn.classList.add("active");

  if (metaEl) {
    metaEl.textContent = `Rows shown: ${visibleCount} | Updated: ${updatedText}`;
  }
}

window.filterByMonth = filterByMonth;
