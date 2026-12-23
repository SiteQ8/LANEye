// The doorstep follows the text: as each moment comes up, the pairs that were there stand on their tiles. Pressing a pair says whose it is.
(function () {
  'use strict';
  var stage = document.querySelector('.stage'), who = document.querySelector('.who'), pairs = [].slice.call(document.querySelectorAll('.pair')), chosen = null;
  function show(k) {
    if (stage.getAttribute('data-now') === k && stage.classList.contains('live')) return;
    stage.setAttribute('data-now', k); stage.classList.add('live');
    pairs.forEach(function (p) {
      var on = (' ' + p.getAttribute('data-on') + ' ').indexOf(' ' + k + ' ') >= 0;
      p.classList.toggle('away', !on); p.disabled = !on;
      if (!on && p === chosen) choose(null);
    });
  }
  function choose(p) {
    if (chosen) chosen.removeAttribute('aria-pressed');
    chosen = p; if (p) p.setAttribute('aria-pressed', 'true');
    who.textContent = p ? p.getAttribute('data-say') : who.getAttribute('data-hint');
    who.dir = p ? 'ltr' : ''; who.classList.toggle('on', !!p);
  }
  pairs.forEach(function (p) { p.addEventListener('click', function () { choose(p === chosen ? null : p); }); });
  var parts = [].slice.call(document.querySelectorAll('.moments article'));
  if (!('IntersectionObserver' in window)) return;
  function look() {
    var line = stage.getBoundingClientRect().bottom + (innerHeight - stage.getBoundingClientRect().bottom) * .55, now = parts[0];
    parts.forEach(function (a) { if (a.getBoundingClientRect().top <= line) now = a; });
    show(now.getAttribute('data-k'));
  }
  var due = false;
  addEventListener('scroll', function () { if (!due) { due = true; requestAnimationFrame(function () { due = false; look(); }); } }, { passive: true });
  addEventListener('resize', look); look();
})();
