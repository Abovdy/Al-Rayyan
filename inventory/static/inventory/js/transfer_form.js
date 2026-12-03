(function () {
  var dataEl = document.getElementById('transfer-data');
  if (!dataEl) { return; }

  var data = JSON.parse(dataEl.textContent);
  var stock = data.stock || {};

  var body = document.getElementById('items-body');
  var totalForms = document.getElementById('id_items-TOTAL_FORMS');
  var rowTemplate = document.getElementById('row-template');
  var fromSelect = document.getElementById('id_from_warehouse');

  function num(n) {
    return n.toLocaleString('en-US', {
      minimumFractionDigits: 2, maximumFractionDigits: 2
    });
  }

  function updateRow(row) {
    var select = row.querySelector('.product-select');
    var qty = parseFloat(row.querySelector('.qty').value) || 0;
    var hint = row.querySelector('.stock-hint');

    if (!select.value) {
      hint.textContent = '';
      hint.classList.remove('low');
      return 0;
    }
    var wid = fromSelect ? fromSelect.value : '';
    var available = parseFloat((stock[wid] || {})[select.value] || 0);
    hint.textContent = 'المتاح في المخزن المرسِل: ' + available;
    hint.classList.toggle('low', qty > available);
    return qty;
  }

  function recalc() {
    var count = 0;
    var total = 0;
    body.querySelectorAll('.item-row').forEach(function (row) {
      if (row.classList.contains('is-removed')) { return; }
      var qty = updateRow(row);
      if (row.querySelector('.product-select').value) {
        count += 1;
        total += qty;
      }
    });
    document.getElementById('t-items').textContent = count;
    document.getElementById('t-qty').textContent = num(total);
  }

  body.addEventListener('input', recalc);
  body.addEventListener('change', recalc);
  if (fromSelect) { fromSelect.addEventListener('change', recalc); }

  body.addEventListener('click', function (e) {
    var btn = e.target.closest('.remove-row');
    if (!btn) { return; }
    var row = btn.closest('.item-row');
    var del = row.querySelector('input[type="checkbox"][name$="-DELETE"]');
    if (del) { del.checked = true; }
    row.classList.add('is-removed');
    recalc();
  });

  document.getElementById('add-row').addEventListener('click', function () {
    var index = parseInt(totalForms.value, 10);
    body.insertAdjacentHTML(
      'beforeend', rowTemplate.innerHTML.replace(/__prefix__/g, index)
    );
    totalForms.value = index + 1;
    recalc();
    var added = body.lastElementChild;
    if (added) {
      var select = added.querySelector('.product-select');
      if (select) { select.focus(); }
    }
  });

  recalc();
})();