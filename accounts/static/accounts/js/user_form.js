(function () {
  var role = document.getElementById('id_role');
  var branch = document.getElementById('id_branch');
  var scope = document.getElementById('scope-block');
  var hint = document.getElementById('wh-hint');
  var items = document.querySelectorAll('.wh-item');
  if (!role || !branch || !scope) { return; }

  function update() {
    // المدير يشوف كل شيء، فما محتاج فرع ومخازن
    scope.hidden = role.value === 'manager';

    var any = false;
    items.forEach(function (item) {
      var show = !!branch.value && item.dataset.branch === branch.value;
      item.hidden = !show;
      if (!show) {
        var box = item.querySelector('input');
        if (box) { box.checked = false; }
      } else {
        any = true;
      }
    });
    if (hint) { hint.hidden = !!branch.value && any; }
  }

  role.addEventListener('change', update);
  branch.addEventListener('change', update);
  update();
})();