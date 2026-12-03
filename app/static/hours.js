(function () {
  document.querySelectorAll(".hours-row").forEach(row => {
    const closed = row.querySelector('input[type="checkbox"]');
    const fields = row.querySelectorAll('input[type="time"]');
    function update() {
      fields.forEach(field => {
        field.disabled = closed.checked;
        field.required = !closed.checked;
      });
    }
    closed.addEventListener("change", update);
    update();
  });
})();
