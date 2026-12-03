(function () {
  var dataEl = document.getElementById('invoice-data');
  if (!dataEl) { return; }

  var data = JSON.parse(dataEl.textContent);
  var products = data.products || {};
  var stock = data.stock || {};
  var rate = data.rate ? parseFloat(data.rate) : null;

  var body = document.getElementById('items-body');
  var totalForms = document.getElementById('id_items-TOTAL_FORMS');
  var rowTemplate = document.getElementById('row-template');
  var warehouse = document.getElementById('id_warehouse');

  function money(n) {
    return n.toLocaleString('en-US', {
      minimumFractionDigits: 2, maximumFractionDigits: 2
    });
  }

  function updateRow(row) {
    var select = row.querySelector('.product-select');
    var qty = parseFloat(row.querySelector('.qty').value) || 0;
    var priceInput = row.querySelector('.price');
    var hint = row.querySelector('.stock-hint');
    var product = products[select.value];

    var unit = 0;
    if (product) {
      unit = parseFloat(product.usd);
      if (priceInput) {
        priceInput.placeholder = product.usd;
        if (priceInput.value !== '') { unit = parseFloat(priceInput.value) || 0; }
      }
    }

    row.querySelector('.unit-usd').textContent = product ? money(unit) : '-';
    row.querySelector('.unit-sdg').textContent =
      (product && rate) ? money(unit * rate) : '-';
    var line = qty * unit;
    row.querySelector('.line-usd').textContent = money(line);
    row.dataset.line = line;

    var wid = warehouse ? warehouse.value : '';
    if (product && stock[wid] !== undefined) {
      var available = parseFloat(stock[wid][select.value] || 0);
      hint.textContent = 'المتاح: ' + available;
      hint.classList.toggle('low', qty > available);
    } else if (product) {
      hint.textContent = 'المتاح: 0';
      hint.classList.toggle('low', qty > 0);
    } else {
      hint.textContent = '';
      hint.classList.remove('low');
    }
  }

  function recalc() {
    var usd = 0;
    body.querySelectorAll('.item-row').forEach(function (row) {
      if (row.classList.contains('is-removed')) { return; }
      updateRow(row);
      usd += parseFloat(row.dataset.line) || 0;
    });
    document.getElementById('t-usd').textContent = money(usd);
    document.getElementById('t-sdg').textContent = rate ? money(usd * rate) : '-';
  }

  body.addEventListener('input', recalc);
  body.addEventListener('change', recalc);
  if (warehouse) { warehouse.addEventListener('change', recalc); }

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