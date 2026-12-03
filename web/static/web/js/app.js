(function () {
  var sidebar = document.getElementById('sidebar');
  var scrim = document.getElementById('scrim');
  var menuBtn = document.getElementById('menuBtn');
  var themeBtn = document.getElementById('themeBtn');

  function setOpen(open) {
    if (!sidebar || !scrim) { return; }
    sidebar.classList.toggle('open', open);
    scrim.classList.toggle('show', open);
  }

  if (menuBtn) {
    menuBtn.addEventListener('click', function () {
      setOpen(!sidebar.classList.contains('open'));
    });
  }
  if (scrim) {
    scrim.addEventListener('click', function () { setOpen(false); });
  }

  if (themeBtn) {
    themeBtn.addEventListener('click', function () {
      var root = document.documentElement;
      var next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      root.setAttribute('data-theme', next);
      try { localStorage.setItem('theme', next); } catch (e) {}
    });
  }

  document.querySelectorAll('[data-dismiss]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var alertBox = btn.closest('.alert');
      if (alertBox) { alertBox.remove(); }
    });
  });
})();