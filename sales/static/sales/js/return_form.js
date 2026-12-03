(function () {
  var dataEl = document.getElementById('return-data');
  if (!dataEl) { return; }

  var rate = parseFloat(JSON.parse(dataEl.textContent).rate) || 0;
  var rows = document.querySelectorAll('.return-row');

  function money(n) {
    return n.toLocaleString('en-US', {
      minimumFractionDigits: 2, maximumFractionDigits: 2
    });
  }

  function recalc() {
    var usd = 0;
    rows.forEach(function (row) {
      var input = row.querySelector('.ret-qty');
      var price = parseFloat(row.dataset.price) || 0;
      var remaining = parseFloat(row.dataset.remaining) || 0;
      var qty = input ? (parseFloat(input.value) || 0) : 0;
      var line = qty * price;

      row.querySelector('.line-usd').textContent = money(line);
      row.querySelector('.line-sdg').textContent = money(line * rate);
      if (input) { input.classList.toggle('over', qty > remaining); }
      usd += line;
    });
    document.getElementById('t-usd').textContent = money(usd);
    document.getElementById('t-sdg').textContent = money(usd * rate);
  }

  document.getElementById('return-form').addEventListener('input', recalc);

  document.querySelectorAll('.fill-btn').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var row = btn.closest('.return-row');
      var input = row.querySelector('.ret-qty');
      input.value = row.dataset.remaining;
      recalc();
    });
  });

  recalc();
})();