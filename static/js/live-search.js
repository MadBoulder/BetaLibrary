/* Live results under the search boxes of the menu and of the home page.
   The texts come in window.mbSearch (elements/main-menu.html), in the language of the page. */
(function () {
	const settings = window.mbSearch;
	if (!settings) return;
	const texts = settings.texts;

	const MIN_LENGTH = 2;
	const TYPING_PAUSE = 150;
	const RECENT_KEY = 'mb_recent_searches';
	const RECENT_MAX = 5;

	const answers = new Map(); // search -> answer of the site, while the page is open
	let popular = null;

	/* ---------- What this browser opened from the search ---------- */
	function recentItems() {
		try {
			const saved = JSON.parse(localStorage.getItem(RECENT_KEY));
			// only addresses of this site: what is saved ends up in a link
			return Array.isArray(saved) ? saved.filter(item => item && item.name && /^\/(?![/\\])/.test(item.url)) : [];
		} catch (error) {
			return [];
		}
	}

	function remember(item) {
		try {
			const others = recentItems().filter(other => other.url !== item.url);
			localStorage.setItem(RECENT_KEY, JSON.stringify([item, ...others].slice(0, RECENT_MAX)));
		} catch (error) { /* private window: nothing is remembered */ }
	}

	function forget() {
		try { localStorage.removeItem(RECENT_KEY); } catch (error) { /* nothing was saved */ }
	}

	/* ---------- Texts ---------- */
	// same length as the text, so that a position in one is a position in the other
	function plain(text) {
		return Array.from(text, letter => {
			const base = letter.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
			return base.length === letter.length ? base : letter;
		}).join('');
	}

	/* The name with the words of the search in bold, ignoring accents */
	function highlighted(name, query) {
		const fragment = document.createDocumentFragment();
		const words = plain(query).split(/[^\p{L}\p{N}]+/u).filter(Boolean)
			.sort((a, b) => b.length - a.length);
		const searched = plain(name);
		let done = 0;
		for (let i = 0; i < searched.length;) {
			const starts = i === 0 || !/[\p{L}\p{N}]/u.test(searched[i - 1]);
			const word = starts && words.find(w => searched.startsWith(w, i));
			if (!word) { i++; continue; }
			fragment.append(name.slice(done, i));
			const bold = document.createElement('strong');
			bold.textContent = name.slice(i, i + word.length);
			fragment.append(bold);
			i += word.length;
			done = i;
		}
		fragment.append(name.slice(done));
		return fragment;
	}

	function element(tag, className, text) {
		const created = document.createElement(tag);
		if (className) created.className = className;
		if (text) created.textContent = text;
		return created;
	}

	/* ---------- One search box ---------- */
	function start(input, container, onToggle) {
		let timer;
		let controller;
		let shown = null; // the search whose results are in the box

		function box() {
			let results = container.querySelector('.search-results');
			if (!results) {
				results = element('div', 'search-results');
				container.append(results);
			}
			return results;
		}

		function close() {
			clearTimeout(timer);
			if (controller) controller.abort();
			container.replaceChildren();
			shown = null;
			onToggle(false);
		}

		function resultLink(item, query, kind) {
			const link = element('a', 'search-result');
			link.href = item.url;
			const name = element('span', 'search-result-name');
			name.append(highlighted(item.name, query));
			if (item.grade) name.append(element('span', 'grade', item.grade));
			link.append(name, element('span', 'description', item.detail));
			link.addEventListener('click', () => {
				remember({ name: item.name, detail: item.detail, url: item.url, grade: item.grade });
				if (typeof gtag === 'function') gtag('event', 'search_result_click', { search_term: query, result_type: kind });
			});
			return link;
		}

		function section(title, items, query, kind) {
			return [element('div', 'search-section', title), ...items.map(item => resultLink(item, query, kind))];
		}

		function allResultsLink(query, text) {
			const link = element('a', 'show-more btn btn-primary-madboulder text-bold', text);
			link.href = '/area-problem-finder?search_query=' + encodeURIComponent(query);
			return link;
		}

		function status(text) {
			const message = element('p', 'search-status', text);
			message.setAttribute('role', 'status');
			return message;
		}

		function showAnswer(query, answer) {
			shown = query;
			const total = Object.values(answer.totals).reduce((sum, count) => sum + count, 0);
			const parts = [];
			if (total) {
				if (answer.similar) parts.push(status(texts.similar));
				answer.groups.forEach(group => parts.push(...section(texts.kinds[group.kind], group.items, query, group.kind)));
				const listed = answer.groups.reduce((sum, group) => sum + group.items.length, 0);
				if (total > listed) parts.push(allResultsLink(query, texts.showAll.replace('__COUNT__', total).replace('__QUERY__', () => query)));
			} else {
				parts.push(status(texts.noResults));
				if (answer.suggestions.length) {
					parts.push(...section(texts.didYouMean, answer.suggestions, query, 'suggestion'));
				}
			}
			box().replaceChildren(...parts);
		}

		/* Before anything is written: what was opened last and the most watched areas */
		function showStart() {
			const recent = recentItems();
			const parts = [];
			if (recent.length) {
				const [title, ...links] = section(texts.recent, recent, '', 'recent');
				const clear = element('button', 'search-clear', texts.clear);
				clear.type = 'button';
				clear.addEventListener('click', () => { forget(); input.focus(); showStart(); });
				title.append(clear);
				parts.push(title, ...links);
			}
			if (popular && popular.length) parts.push(...section(texts.popular, popular, '', 'popular'));
			if (parts.length) box().replaceChildren(...parts);
			else container.replaceChildren();
			shown = '';
			if (!popular) {
				popular = [];
				fetch('/search-api/popular?lang=' + settings.lang)
					.then(response => response.ok ? response.json() : Promise.reject(response.status))
					.then(answer => {
						popular = answer.items;
						if (shown === '' && popular.length) showStart();
					})
					.catch(() => { popular = null; });
			}
		}

		function search(query) {
			if (controller) controller.abort();
			if (answers.has(query)) {
				showAnswer(query, answers.get(query));
				return;
			}
			// the results of the previous letters stay until the new ones come
			if (!container.querySelector('.search-result')) {
				const loading = element('div', 'loading');
				const spinner = element('div', 'spinner-border text-primary');
				spinner.setAttribute('role', 'status');
				spinner.append(element('span', 'visually-hidden', texts.searching));
				loading.append(spinner);
				box().replaceChildren(loading);
			}
			controller = new AbortController();
			fetch('/search-api?lang=' + settings.lang + '&query=' + encodeURIComponent(query), { signal: controller.signal })
				.then(response => response.ok ? response.json() : Promise.reject(response.status))
				.then(answer => {
					answers.set(query, answer);
					showAnswer(query, answer);
				})
				.catch(error => {
					if (error && error.name === 'AbortError') return;
					// no answer: the search can still be sent to the results page
					shown = null;
					box().replaceChildren(allResultsLink(query, texts.search));
				});
		}

		function update() {
			clearTimeout(timer);
			const query = input.value.trim().replace(/\s+/g, ' ');
			if (query === shown) return;
			// one Japanese character is already a word
			if (query.length < MIN_LENGTH && !/[^\u0000-\u024f]/.test(query)) {
				if (controller) controller.abort();
				if (query) { container.replaceChildren(); shown = null; } else showStart();
				return;
			}
			timer = setTimeout(() => search(query), TYPING_PAUSE);
		}

		input.addEventListener('focus', () => { onToggle(true); update(); });
		input.addEventListener('input', update);

		/* Up and down go through the results, which are links; Escape closes them */
		function onKey(event) {
			// the keys of a Japanese or Chinese keyboard that is still choosing characters
			if (event.isComposing || event.keyCode === 229) return;
			if (event.key === 'Escape' && container.firstChild) {
				event.preventDefault();
				input.focus();
				close();
			} else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
				const stops = [input, ...container.querySelectorAll('a')];
				const next = stops.indexOf(document.activeElement) + (event.key === 'ArrowDown' ? 1 : -1);
				if (stops.length < 2 || next < 0) return;
				event.preventDefault();
				stops[Math.min(next, stops.length - 1)].focus();
			}
		}
		input.addEventListener('keydown', onKey);
		container.addEventListener('keydown', onKey);

		input.form.addEventListener('submit', () => {
			clearTimeout(timer);
			if (controller) controller.abort();
		});

		function closeIfOutside(target) {
			if (container.firstChild || document.activeElement !== input) {
				if (!input.form.contains(target) && !container.contains(target)) close();
			} else if (!input.form.contains(target)) {
				onToggle(false);
			}
		}
		document.addEventListener('click', event => {
			// a button that has just been replaced (Clear) is no longer inside anything
			if (event.target.isConnected) closeIfOutside(event.target);
		});
		document.addEventListener('focusin', event => {
			if (container.firstChild) closeIfOutside(event.target);
		});

		// the search box of the home page may have been focused before this file loaded
		if (document.activeElement === input) { onToggle(true); update(); }
	}

	const menuInput = document.getElementById('menuSearchInput');
	if (menuInput) {
		const menuSearch = document.getElementById('searchElement');
		start(menuInput, document.getElementById('searchResultsContainer'), open => {
			if (menuSearch.classList.contains('above-faded-background') === open) return;
			menuSearch.classList.toggle('above-faded-background', open);
			document.getElementById('faded-background').style.display = open ? 'block' : 'none';
		});
	}

	const homeInput = document.getElementById('homeSearchInput');
	if (homeInput) {
		const container = element('div', 'search-container');
		homeInput.form.append(container);
		start(homeInput, container, () => {});
	}
})();
