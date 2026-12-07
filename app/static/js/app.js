(function () {
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  var tog = $('#nav-toggle'), side = $('.side');
  if (tog && side) {
    tog.addEventListener('click', function () {
      side.classList.toggle('open');
      tog.setAttribute('aria-expanded', side.classList.contains('open'));
    });
  }

  document.addEventListener('submit', function (e) {
    var m = e.target.getAttribute('data-confirm');
    if (m && !window.confirm(m)) e.preventDefault();
  });

  // Subtle KPI count-up while guaranteeing exact final rendered text.
  if (!reducedMotion && window.requestAnimationFrame) {
    $$('.strip b').forEach(function (el) {
      var raw = (el.textContent || '').trim();
      var match = raw.match(/^([\d,]+)(%?)$/);
      if (!match) return;
      var target = parseInt(match[1].replace(/,/g, ''), 10);
      if (!isFinite(target) || target <= 0) return;
      var suffix = match[2] || '';
      var useCommas = match[1].indexOf(',') !== -1;
      var start = performance.now();
      var duration = 520;
      function tick(now) {
        var t = Math.min(1, (now - start) / duration);
        var eased = 1 - Math.pow(1 - t, 3);
        var val = Math.round(target * eased);
        el.textContent = (useCommas ? val.toLocaleString() : String(val)) + suffix;
        if (t < 1) {
          requestAnimationFrame(tick);
        } else {
          el.textContent = raw;
        }
      }
      requestAnimationFrame(tick);
    });
  }

  // Gentle scroll-triggered reveal for below-the-fold sections.
  if (!reducedMotion && 'IntersectionObserver' in window) {
    var sections = $$('.main > .panel, .main > .tw, .main > .grid2');
    var vh = window.innerHeight || 800;
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
          io.unobserve(entry.target);
        }
      });
    }, { threshold: 0.05 });
    sections.forEach(function (el) {
      var rect = el.getBoundingClientRect();
      if (rect.top > vh * 0.95) {
        el.classList.add('reveal-ready');
        io.observe(el);
      }
    });
  }

  var csrf = (document.querySelector('meta[name=csrf]') || {}).content || '';
  var fab = $('#chat-fab'), panel = $('#chat-panel'), log = $('#chat-log'), form = $('#chat-form'), input = $('#chat-input');
  if (!fab) return;
  var history = [];
  function add(text, cls) {
    var d = document.createElement('div');
    d.className = 'msg ' + cls;
    d.textContent = text;
    log.appendChild(d);
    log.scrollTop = log.scrollHeight;
    return d;
  }
  fab.addEventListener('click', function () {
    var open = panel.classList.toggle('open');
    fab.setAttribute('aria-expanded', open);
    if (open && !log.children.length) add('Hello! I can help with registering, courses, learning-path recommendations and what support, confidence and lift mean. What would you like to know?', 'bot');
    if (open) input.focus();
  });
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var text = input.value.trim();
    if (!text) return;
    add(text, 'me');
    input.value = '';
    var wait = add('Thinking...', 'bot typing');
    fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify({ message: text, history: history })
    })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (x) {
        wait.remove();
        if (!x.ok) { add(x.j.error || 'Something went wrong. Please try again.', 'bot'); return; }
        add(x.j.reply, 'bot');
        if (x.j.notice) add(x.j.notice, 'bot');
        history.push({ role: 'user', text: text }, { role: 'model', text: x.j.reply });
        $('#chat-mode').textContent = x.j.mode === 'live' ? 'Live Gemini assistant' : 'Built-in help (FAQ mode)';
      })
      .catch(function () { wait.remove(); add('I could not reach the server. Check your connection and try again.', 'bot'); });
  });
})();
