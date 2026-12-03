(function () {
  var dataEl = document.getElementById('product-data');
  if (!dataEl) { return; }

  var rate = parseFloat(JSON.parse(dataEl.textContent).rate) || 0;

  var cost = document.getElementById('id_cost_usd');
  var mode = document.getElementById('id_pricing_mode');
  var margin = document.getElementById('id_margin_percent');
  var fixed = document.getElementById('id_fixed_price_usd');
  var marginWrap = document.getElementById('wrap-margin');
  var fixedWrap = document.getElementById('wrap-fixed');

  function money(n) {
    return n.toLocaleString('en-US', {
      minimumFractionDigits: 2, maximumFractionDigits: 2
    });
  }

  function toggle() {
    var isFixed = mode.value === 'fixed';
    marginWrap.hidden = isFixed;
    fixedWrap.hidden = !isFixed;
  }

  function update() {
    var c = parseFloat(cost.value) || 0;
    var price;
    if (mode.value === 'fixed') {
      price = parseFloat(fixed.value) || 0;
    } else {
      price = c * (1 + (parseFloat(margin.value) || 0) / 100);
    }
    price = Math.round(price * 100) / 100;
    document.getElementById('p-usd').textContent = money(price);
    document.getElementById('p-sdg').textContent = money(price * rate);
    document.getElementById('p-profit').textContent = money(price - c);
  }

  mode.addEventListener('change', function () { toggle(); update(); });
  [cost, margin, fixed].forEach(function (el) {
    el.addEventListener('input', update);
  });

  toggle();
  update();
})();