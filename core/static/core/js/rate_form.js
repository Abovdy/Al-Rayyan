(function () {
  var dataEl = document.getElementById('rate-data');
  if (!dataEl) { return; }

  var current = parseFloat(JSON.parse(dataEl.textContent).current) || 0;
  var input = document.getElementById('id_rate');
  var out = document.getElementById('change-preview');

  function update() {
    var value = parseFloat(input.value);
    if (!value || !current) {
      out.textContent = '';
      out.className = 'change-preview';
      return;
    }
    var pct = (value - current) / current * 100;
    var sign = pct > 0 ? '+' : '';
    var text = 'الفرق عن السعر الحالي: ' + sign + pct.toFixed(1) + '%';
    if (Math.abs(pct) > 25) { text += ' (تغيير كبير، سيُطلب تأكيد)'; }
    out.textContent = text;
    out.className = 'change-preview ' + (pct > 0 ? 'up' : (pct < 0 ? 'down' : ''));
  }

  input.addEventListener('input', update);
  update();
})();