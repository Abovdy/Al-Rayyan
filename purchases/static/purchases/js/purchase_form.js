(function () {
  var dataEl = document.getElementById('purchase-data');
  if (!dataEl) { return; }

  var data = JSON.parse(dataEl.textContent);
  var products = data.products || {};
  var currentRate = parseFloat(data.rate) || 0;

  var body = document.getElementById('items-body');
  var totalForms = document.getElementById('id_items-TOTAL_FORMS');
  var rowTemplate = document.getElementById('row-template');
  var currency = document.getElementById('id_currency');
  var rateInput = document.getElementById('id_exchange_rate');

  function money(n, places) {
    places = places === undefined ? 2 : places;
    return n.toLocaleString('en-US', {
      minimumFractionDigits: places, maximumFractionDigits: places
    });
  }

  function usedRate() {
    var typed = parseFloat(rateInput.value);
    return typed > 0 ? typed : currentRate;
  }

  function toUsd(value) {
    if (currency.value === 'USD') { return value; }
    var rate = usedRate();
    return rate ? value / rate : 0;
  }

  function updateRow(row) {
    var select = row.querySelector('.product-select');
    var qty = parseFloat(row.querySelector('.qty').value) || 0;
    var price = parseFloat(row.querySelector('.price').value) || 0;
    var hint = row.querySelector('.cost-hint');
    var product = products[select.value];

    var unitUsd = toUsd(price);
    row.querySelector('.cost-usd').textContent = price ? money(unitUsd, 4) : '-';
    var line = qty * price;
    row.querySelector('.line-total').textContent = money(line);
    row.dataset.line = line;

    if (product) {
      var current = parseFloat(product.cost) || 0;
      var text = 'التكلفة الحالية: ' + money(current) + ' $';
      if (current > 0 && price > 0) {
        var pct = (unitUsd - current) / current * 100;
        var cls = pct > 0 ? 'up' : (pct < 0 ? 'down' : '');
        text += ' <span class="' + cls + '">(' + (pct > 0 ? '+' : '') +
                pct.toFixed(1) + '%)</span>';
      }
      hint.innerHTML = text;
    } else {
      hint.innerHTML = '';
    }
  }

  function recalc() {
    var isUsd = currency.value === 'USD';
    var label = isUsd ? 'دولار' : 'جنيه';
    document.getElementById('cur-label').textContent = label;
    document.querySelectorAll('.cur-label2').forEach(function (el) {
      el.textContent = label;
    });

    var total = 0;
    body.querySelectorAll('.item-row').forEach(function (row) {
      if (row.classList.contains('is-removed')) { return; }
      updateRow(row);
      total += parseFloat(row.dataset.line) || 0;
    });

    document.getElementById('t-total').textContent = money(total);
    document.getElementById('t-usd').textContent = money(toUsd(total));
    var rateEl = document.getElementById('t-rate');
    if (isUsd && !(parseFloat(rateInput.value) > 0)) {
      rateEl.textContent = 'يتثبت عند الاعتماد';
    } else {
      var rate = usedRate();
      rateEl.textContent = rate ? money(rate) : '-';
    }
  }

  body.addEventListener('input', recalc);
  body.addEventListener('change', recalc);
  currency.addEventListener('change', recalc);
  rateInput.addEventListener('input', recalc);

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