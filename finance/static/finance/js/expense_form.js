(function () {
  var dataEl = document.getElementById('expense-data');
  if (!dataEl) { return; }

  var rate = parseFloat(JSON.parse(dataEl.textContent).rate) || 0;
  var amount = document.getElementById('id_amount');
  var currency = document.getElementById('id_currency');
  var usdEl = document.getElementById('p-usd');
  var sdgEl = document.getElementById('p-sdg');

  function money(n) {
    return n.toLocaleString('en-US', {
      minimumFractionDigits: 2, maximumFractionDigits: 2
    });
  }

  function update() {
    var value = parseFloat(amount.value) || 0;
    var usd, sdg;
    if (currency.value === 'USD') {
      usd = value;
      sdg = value * rate;
    } else {
      sdg = value;
      usd = rate ? value / rate : 0;
    }
    usdEl.textContent = money(usd);
    sdgEl.textContent = money(sdg);
  }

  amount.addEventListener('input', update);
  currency.addEventListener('change', update);
  update();
})();