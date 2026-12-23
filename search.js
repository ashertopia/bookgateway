/* BookGateway homepage search.
   Reads the same reviews.json and covers.json that every published review is
   added to, so new reviews become searchable with no extra step.
   Nothing is downloaded until a reader taps the search box (or opens a ?q= link). */
(function () {
  'use strict';

  var PAGE = 24;               /* results shown before "Show more" */
  var form = document.getElementById('site-search');
  var main = document.querySelector('.main');
  if (!form || !main) return;
  var input = form.querySelector('input[type="search"]');

  var STOP = { a: 1, an: 1, and: 1, by: 1, in: 1, of: 1, on: 1, the: 1, to: 1 };
  /* Names readers use for a genre -> the words in our genre names */
  var ALIAS = { scifi: 'science fiction', 'sci fi': 'science fiction', 'sf': 'science fiction',
    ya: 'young adult', kids: 'children', 'kids books': 'children', nonfiction: 'non fiction' };

  /* ---------- text helpers ---------- */
  function norm(s) {
    return String(s || '')
      .normalize('NFD').replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .replace(/['\u2018\u2019.\\]/g, '')      /* King's -> kings, J.K. -> jk */
      .replace(/&/g, ' and ')
      .replace(/[^a-z0-9]+/g, ' ')
      .replace(/\b([a-z]) (?=[a-z]\b)/g, '$1') /* j k rowling -> jk rowling */
      .trim();
  }
  function words(s) { return s ? s.split(' ') : []; }
  function hit(list, token) {                  /* 2 = whole word, 1 = start of a word */
    var best = 0;
    for (var i = 0; i < list.length; i++) {
      if (list[i] === token) return 2;
      if (list[i].indexOf(token) === 0) best = 1;
    }
    return best;
  }

  /* ---------- data ---------- */
  var loading = null, index = [], covers = {};

  function getJSON(url) {
    return fetch(url, { cache: 'no-cache' }).then(function (r) {
      if (!r.ok) throw new Error(url + ' ' + r.status);
      return r.json();
    });
  }
  function load() {
    if (!loading) {
      loading = Promise.all([
        getJSON('/reviews.json'),
        getJSON('/covers.json').catch(function () { return {}; })  /* covers are optional */
      ]).then(function (d) {
        covers = d[1];
        index = d[0].map(prepare);
      });
      loading.catch(function () { loading = null; });              /* allow a retry */
    }
    return loading;
  }
  function prepare(r) {
    var title = r.title.replace(/\\/g, '');
    var at = title.toLowerCase().lastIndexOf(' by ');
    var name = at > 0 ? title.slice(0, at).trim() : title;
    var author = at > 0 ? title.slice(at + 4).trim() : '';
    var reviewer = (r.reviewer || '').replace(/^Reviewed by\s*/i, '');
    var n = norm(name), c = norm(r.categories.join(' '));
    return {
      r: r, name: name, author: author, reviewer: reviewer,
      nTitle: n, compact: n.replace(/ /g, '') + '|' + norm(author).replace(/ /g, '') + '|' + c.replace(/ /g, ''),
      wTitle: words(n), wAuthor: words(norm(author)), wCats: words(c),
      wReviewer: words(norm(reviewer)), wText: words(norm(r.excerpt))
    };
  }

  /* ---------- matching ---------- */
  function search(raw) {
    var q = norm(raw);
    if (!q) return [];
    q = ALIAS[q] || q;
    var all = words(q);
    var tokens = all.filter(function (t) { return !STOP[t]; });
    if (!tokens.length) tokens = all;
    var squashed = q.replace(/ /g, '');

    var out = [];
    index.forEach(function (e) {
      var score = 0, strong = false, ok = true;
      for (var i = 0; i < tokens.length && ok; i++) {
        var t = tokens[i], s = 0, h;
        if ((h = hit(e.wTitle, t))) s = Math.max(s, 30 + h * 10);
        if ((h = hit(e.wAuthor, t))) s = Math.max(s, 25 + h * 10);
        if ((h = hit(e.wCats, t))) s = Math.max(s, 10 + h * 5);
        if (s) strong = true;
        if (!s && (h = hit(e.wReviewer, t))) s = 4 + h;
        if (!s && t.length > 2 && (h = hit(e.wText, t))) s = h;
        ok = s > 0;
        score += s;
      }
      if (!ok) {                               /* "lit rpg" -> LitRPG, "spiderman" -> Spider-Man */
        if (squashed.length < 4 || e.compact.indexOf(squashed) < 0) return;
        score = 30; strong = true;
      }
      if (e.nTitle === q) score += 500;
      else if (e.nTitle.indexOf(q) === 0) score += 200;
      else if ((' ' + e.nTitle).indexOf(' ' + q) >= 0) score += 100;
      out.push({ e: e, score: score, viaReviewer: !strong && tokens.some(function (t) { return hit(e.wReviewer, t); }) });
    });
    return out.sort(function (a, b) {
      return b.score - a.score || (a.e.r.date < b.e.r.date ? 1 : a.e.r.date > b.e.r.date ? -1 : 0);
    });
  }

  /* ---------- drawing (same card classes as the rest of the site) ---------- */
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }
  function logoTile(box) {
    box.textContent = '';
    box.classList.add('no-cover');
    box.appendChild(el('span', 'hero-book', 'Book'));
    box.appendChild(el('span', 'hero-gateway', 'Gateway'));
  }
  function card(m) {
    var e = m.e, r = e.r, href = 'posts/' + r.slug + '.html';
    var src = covers[r.slug] && covers[r.slug].cover;
    var c = el('div', 'review-card'), box = el('div', 'card-cover'), body = el('div', 'card-body');
    if (src) {
      var img = el('img', 'card-cover-img');
      img.alt = ''; img.loading = 'lazy';
      img.onerror = function () { logoTile(box); };
      img.src = src;
      box.appendChild(img);
    } else logoTile(box);

    var title = el('div', 'card-title'), a = el('a', '', e.name);
    a.href = href; title.appendChild(a); body.appendChild(title);
    if (e.author) body.appendChild(el('div', 'card-author', 'by ' + e.author));
    if (m.viaReviewer) body.appendChild(el('div', 'card-type', 'Reviewed by ' + e.reviewer));

    var cats = el('div', 'card-cats');
    r.categories.slice(0, 2).forEach(function (name, i) {
      if (i) cats.appendChild(document.createTextNode(' \u2022 '));
      var l = el('a', '', name);
      l.href = 'category/' + name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') + '.html';
      cats.appendChild(l);
    });
    body.appendChild(cats);
    body.appendChild(el('div', 'excerpt', r.excerpt));
    var foot = el('div', 'card-footer'), more = el('a', 'read-more', 'Read \u2192');
    more.href = href; foot.appendChild(more); body.appendChild(foot);
    c.appendChild(box); c.appendChild(body);
    return c;
  }

  var panel = el('section', 'search-panel');
  var label = el('div', 'section-label'), status = el('span');
  var clear = el('button', 'search-clear', 'Clear search');
  var grid = el('div', 'cards-grid search-results');
  var note = el('p', 'search-note');
  var moreBtn = el('button', 'search-more', 'Show more');
  panel.hidden = true;
  panel.setAttribute('aria-label', 'Search results');
  status.setAttribute('role', 'status');
  clear.type = moreBtn.type = 'button';
  label.appendChild(status);
  [label, clear, note, grid, moreBtn].forEach(function (n) { panel.appendChild(n); });
  main.insertBefore(panel, main.firstChild);

  var matches = [], shown = 0, timer, latest = 0;

  function addPage() {
    var next = matches.slice(shown, shown + PAGE), first = null;
    next.forEach(function (m) { var c = card(m); first = first || c; grid.appendChild(c); });
    shown += next.length;
    moreBtn.hidden = shown >= matches.length;
    return first;
  }
  function remember(q) {                       /* keeps results when coming Back from a review */
    var u = new URL(location.href);
    if (q) u.searchParams.set('q', q); else u.searchParams.delete('q');
    try { history.replaceState(history.state, '', u.pathname + u.search + u.hash); } catch (err) { /* ignore */ }
  }
  function show(text, message) {
    status.textContent = text;
    note.textContent = message || '';
    note.hidden = !message;
    grid.textContent = ''; shown = 0; matches = []; moreBtn.hidden = true;
    panel.hidden = false;
    main.classList.add('is-searching');
  }
  function reset() {
    latest++;
    panel.hidden = true;
    main.classList.remove('is-searching');
    remember('');
  }
  function run() {
    clearTimeout(timer);
    var q = input.value.trim(), mine = ++latest;
    if (norm(q).length < 2) { reset(); return Promise.resolve(); }
    if (!index.length) show('Searching\u2026');
    return load().then(function () {
      if (mine !== latest) return;             /* a newer search has started */
      var found = search(q);
      remember(q);
      show(found.length ? found.length + (found.length === 1 ? ' result for \u201c' : ' results for \u201c') + q + '\u201d'
                        : 'No results for \u201c' + q + '\u201d',
           found.length ? '' : 'Try fewer words, just the author\u2019s last name, or a genre such as fantasy.');
      matches = found;
      addPage();
    }).catch(function () {
      if (mine === latest) show('Search is unavailable', 'The review list didn\u2019t load. Check your connection and try again.');
    });
  }

  input.addEventListener('focus', function () { load().catch(function () {}); });
  input.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(run, 200); });
  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    input.blur();                              /* puts the phone keyboard away */
    run();
  });
  clear.addEventListener('click', function () { input.value = ''; reset(); input.focus(); });
  moreBtn.addEventListener('click', function () {
    var first = addPage();
    if (first) first.querySelector('a').focus({ preventScroll: true });
  });

  var start = new URLSearchParams(location.search).get('q');
  if (start) { input.value = start; run(); }
})();
