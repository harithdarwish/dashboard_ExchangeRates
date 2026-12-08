document.addEventListener("DOMContentLoaded", () => {
  const updatedText = document.body.dataset.updated || "";
  const monthSelect = document.getElementById("dateMonthFilter");
  const rows = document.querySelectorAll("#bnmTable tbody tr");
  const metaEl = document.getElementById("metaInfo");

  function applyMonthFilter(selectedMonth) {
    let visibleCount = 0;

    rows.forEach((row) => {
      const rowMonth = row.getAttribute("data-month") || "";
      const show = selectedMonth === "ALL" || rowMonth === selectedMonth;
      row.style.display = show ? "" : "none";
      if (show) {
        visibleCount += 1;
      }
    });

    if (metaEl) {
      metaEl.textContent = `Rows shown: ${visibleCount} | Updated: ${updatedText}`;
    }
  }

  if (monthSelect) {
    monthSelect.addEventListener("change", (event) => {
      applyMonthFilter(event.target.value);
    });
  }
});
