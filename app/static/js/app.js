(function () {
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var tog = $('#nav-toggle'), side = $('.side');
  if (tog && side) tog.addEventListener('click', function () { side.classList.toggle('open'); tog.setAttribute('aria-expanded', side.classList.contains('open')); });
  document.addEventListener('submit', function (e) {
    var m = e.target.getAttribute('data-confirm');
    if (m && !window.confirm(m)) e.preventDefault();
  });
  var csrf = (document.querySelector('meta[name=csrf]') || {}).content || '';
  var fab = $('#chat-fab'), panel = $('#chat-panel'), log = $('#chat-log'), form = $('#chat-form'), input = $('#chat-input');
  if (!fab) return;
  var history = [];
  function add(text, cls) { var d = document.createElement('div'); d.className = 'msg ' + cls; d.textContent = text; log.appendChild(d); log.scrollTop = log.scrollHeight; return d; }
  fab.addEventListener('click', function () {
    var open = panel.classList.toggle('open'); fab.setAttribute('aria-expanded', open);
    if (open && !log.children.length) add('Hello! I can help with registering, courses, learning-path recommendations and what support, confidence and lift mean. What would you like to know?', 'bot');
    if (open) input.focus();
  });
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var text = input.value.trim(); if (!text) return;
    add(text, 'me'); input.value = '';
    var wait = add('Thinking...', 'bot typing');
    fetch('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify({ message: text, history: history }) })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (x) {
        wait.remove();
        if (!x.ok) { add(x.j.error || 'Something went wrong. Please try again.', 'bot'); return; }
        add(x.j.reply, 'bot'); if (x.j.notice) add(x.j.notice, 'bot');
        history.push({ role: 'user', text: text }, { role: 'model', text: x.j.reply });
        $('#chat-mode').textContent = x.j.mode === 'live' ? 'Live Gemini assistant' : 'Built-in help (FAQ mode)';
      })
      .catch(function () { wait.remove(); add('I could not reach the server. Check your connection and try again.', 'bot'); });
  });
})();
