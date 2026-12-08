document.addEventListener("DOMContentLoaded", () => {
  const updatedText = document.body.dataset.updated || "";
  const buttons = document.querySelectorAll(".filter-btn");
  const rows = document.querySelectorAll("#bnmTable tbody tr");
  const metaEl = document.getElementById("metaInfo");

  window.filterByMonth = function (selectedMonth, clickedBtn) {
    let visibleCount = 0;

    rows.forEach((row) => {
      const rowMonth = row.getAttribute("data-month") || "";
      const show = selectedMonth === "ALL" || rowMonth === selectedMonth;
      row.style.display = show ? "" : "none";
      if (show) {
        visibleCount += 1;
      }
    });

    buttons.forEach((btn) => btn.classList.remove("active"));
    if (clickedBtn) {
      clickedBtn.classList.add("active");
    }

    if (metaEl) {
      metaEl.textContent = `Rows shown: ${visibleCount} | Updated: ${updatedText}`;
    }
  };
});
