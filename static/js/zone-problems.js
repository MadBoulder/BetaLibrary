/*
 * Problem list of the zone and sector pages (templates/templates/area_page_template.html
 * and sector_page_template.html).
 *
 * The page carries the first page of the list (most viewed first). The whole list of the zone
 * is in /static/data/zone-problems/<zone>.json (written by utils/problem_list.py) and is loaded
 * the first time it is needed: when the list is filtered, sorted, searched or extended, or when
 * the problems tab is opened. A sector page sets data-sector and only shows that sector.
 *
 * Also handles the sectors of the zone page (search, grade filter and order) and sends the GA4 event
 * zone_filter_use once per filter_type and page: problem_search, grade_filter, sector_filter,
 * problem_sort, sector_search, sector_grade, sector_sort.
 */
(function () {
	'use strict';

	var sent = {};
	function track(type, zoneCode) {
		if (sent[type] || typeof window.gtag !== 'function') return;
		sent[type] = true;
		window.gtag('event', 'zone_filter_use', { filter_type: type, zone_code: zoneCode });
	}

	function fold(text) {
		return String(text || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
	}

	// Same output as utils.helpers.format_views
	function formatViews(n) {
		function fmt(v, suffix) {
			if (v < 10) return v.toFixed(2).replace(/0+$/, '').replace(/\.$/, '') + suffix;
			if (v < 100) return v.toFixed(1).replace(/0+$/, '').replace(/\.$/, '') + suffix;
			return Math.floor(v) + suffix;
		}
		if (n >= 1e6) return fmt(n / 1e6, 'M');
		if (n >= 1e3) return fmt(n / 1e3, 'k');
		return String(n);
	}

	function el(tag, cls, text) {
		var e = document.createElement(tag);
		if (cls) e.className = cls;
		if (text != null) e.textContent = text;
		return e;
	}

	function ProblemList(root) {
		this.root = root;
		this.zone = root.getAttribute('data-zone') || '';
		this.fixedSector = root.getAttribute('data-sector') || '';
		// '/es' on the Spanish pages: the problem links stay in the page's language
		this.linkPrefix = root.getAttribute('data-link-prefix') || '';
		this.pageSize = parseInt(root.getAttribute('data-page-size'), 10) || 30;
		this.total = parseInt(root.getAttribute('data-total'), 10) || 0;
		this.src = root.getAttribute('data-src');
		this.t = {
			showing: root.getAttribute('data-t-showing') || '{shown} / {total}',
			views: root.getAttribute('data-t-views') || 'views',
			noGrade: root.getAttribute('data-t-nograde') || '?',
			loading: root.getAttribute('data-t-loading') || '…',
			error: root.getAttribute('data-t-error') || ''
		};
		this.list = root.querySelector('.zp-list');
		this.count = root.querySelector('.zp-count');
		this.empty = root.querySelector('.zp-empty');
		this.more = root.querySelector('.zp-more');
		this.search = root.querySelector('[data-zp-search]');
		this.grade = root.querySelector('[data-zp-grade]');
		this.sector = root.querySelector('[data-zp-sector]');
		this.sort = root.querySelector('[data-zp-sort]');
		this.shown = this.list ? this.list.children.length : 0;
		this.data = null;
		this.loading = null;
		this.filtered = null;
		this.bind();
	}

	ProblemList.prototype.bind = function () {
		var self = this;
		var timer, trackTimer;
		if (this.search) {
			this.search.addEventListener('input', function () {
				clearTimeout(timer);
				clearTimeout(trackTimer);
				// same rule as before: a search of 2+ characters kept for a second
				if (self.search.value.trim().length >= 2) {
					trackTimer = setTimeout(function () { track('problem_search', self.zone); }, 1000);
				}
				timer = setTimeout(function () { self.update(true); }, 150);
			});
		}
		[[this.grade, 'grade_filter'], [this.sector, 'sector_filter'], [this.sort, 'problem_sort']].forEach(function (pair) {
			if (!pair[0]) return;
			pair[0].addEventListener('change', function () {
				track(pair[1], self.zone);
				self.update(true);
			});
		});
		if (this.more) {
			this.more.addEventListener('click', function () {
				// on failure load() shows the error text; the button stays, so it can be pressed again
				self.load().then(function () {
					self.shown += self.pageSize;
					self.render(false);
				}).catch(function () {});
			});
		}
		// Controls are usable before the data arrives: fetch it as soon as somebody reaches for them.
		['focusin', 'pointerdown'].forEach(function (type) {
			self.root.addEventListener(type, function () { self.load(); }, { once: true, passive: true });
		});
	};

	ProblemList.prototype.load = function () {
		var self = this;
		if (this.data) return Promise.resolve(this.data);
		if (this.loading) return this.loading;
		if (!this.src || !window.fetch) return Promise.reject(new Error('no data'));
		this.root.classList.add('zp-is-loading');
		this.loading = fetch(this.src, { credentials: 'same-origin' })
			.then(function (r) {
				if (!r.ok) throw new Error('HTTP ' + r.status);
				return r.json();
			})
			.then(function (json) {
				var sectors = json.sectors || [];
				var bands = json.bands || [];
				self.data = (json.p || []).map(function (p, i) {
					var sector = sectors[p[5]] || ['', ''];
					return {
						name: p[0], slug: p[1], grade: p[2], key: p[3], band: bands[p[4]] || 'none',
						sector: sector[0], sectorCode: sector[1], views: p[6], id: p[7], order: i, folded: fold(p[0])
					};
				});
				if (self.fixedSector) {
					self.data = self.data.filter(function (p) { return p.sectorCode === self.fixedSector; });
				}
				self.root.classList.remove('zp-is-loading');
				return self.data;
			})
			.catch(function (err) {
				self.root.classList.remove('zp-is-loading');
				self.loading = null;
				if (self.count && self.t.error) self.count.textContent = self.t.error;
				if (window.console) console.warn('Problem list could not be loaded:', err);
				throw err;
			});
		return this.loading;
	};

	ProblemList.prototype.update = function (reset) {
		var self = this;
		this.load().then(function () {
			if (reset) self.shown = self.pageSize;
			self.render(true);
		}, function () {});
	};

	ProblemList.prototype.apply = function () {
		var q = this.search ? fold(this.search.value.trim()) : '';
		var band = this.grade ? this.grade.value : '';
		var sector = this.sector ? this.sector.value : '';
		var sort = this.sort ? this.sort.value : 'views';
		var rows = this.data.filter(function (p) {
			return (!q || p.folded.indexOf(q) !== -1) && (!band || p.band === band) && (!sector || p.sectorCode === sector);
		});
		var byName = function (a, b) { return a.folded < b.folded ? -1 : a.folded > b.folded ? 1 : 0; };
		if (sort === 'name') rows.sort(byName);
		else if (sort === 'grade-desc' || sort === 'grade-asc') {
			var dir = sort === 'grade-desc' ? -1 : 1;
			rows.sort(function (a, b) {
				// ungraded problems always go last
				if ((a.key < 0) !== (b.key < 0)) return a.key < 0 ? 1 : -1;
				return (a.key - b.key) * dir || b.views - a.views || byName(a, b);
			});
		} else rows.sort(function (a, b) { return a.order - b.order; });
		this.filtered = rows;
	};

	ProblemList.prototype.row = function (p) {
		var href = this.linkPrefix + '/problems/' + p.slug;
		var li = el('li', 'zp-row');
		var thumb = el('a', 'zp-thumb');
		thumb.href = href;
		thumb.tabIndex = -1;
		thumb.setAttribute('aria-hidden', 'true');
		var img = el('img');
		img.loading = 'lazy';
		img.decoding = 'async';
		img.alt = '';
		img.width = 112;
		img.height = 63;
		img.src = 'https://i.ytimg.com/vi/' + encodeURIComponent(p.id) + '/mqdefault.jpg';
		thumb.appendChild(img);
		var main = el('div', 'zp-main');
		var name = el('a', 'zp-name', p.name);
		name.href = href;
		var meta = el('span', 'zp-meta', (this.fixedSector ? '' : (p.sector ? p.sector + ' · ' : '')) + formatViews(p.views) + ' ' + this.t.views);
		main.appendChild(name);
		main.appendChild(meta);
		var grade = el('span', 'mb-badge mb-badge-grade zp-grade', p.grade || this.t.noGrade);
		li.appendChild(thumb);
		li.appendChild(main);
		li.appendChild(grade);
		return li;
	};

	ProblemList.prototype.render = function (refilter) {
		if (refilter || !this.filtered) this.apply();
		var rows = this.filtered;
		var n = Math.min(this.shown, rows.length);
		var frag = document.createDocumentFragment();
		var start = refilter ? 0 : this.list.children.length;
		for (var i = start; i < n; i++) frag.appendChild(this.row(rows[i]));
		if (refilter) this.list.textContent = '';
		this.list.appendChild(frag);
		this.shown = n;
		if (this.count) this.count.textContent = this.t.showing.replace('{shown}', n).replace('{total}', rows.length);
		if (this.empty) this.empty.hidden = rows.length !== 0;
		if (this.more) this.more.hidden = n >= rows.length;
	};

	// ---- Sectors of the zone page: search by name, filter by grade and order ----
	function SectorCards(root) {
		var list = root.querySelector('.zs-list');
		var search = root.querySelector('[data-zs-search]');
		var grade = root.querySelector('[data-zs-grade]');
		var sort = root.querySelector('[data-zs-sort]');
		var empty = root.querySelector('.zs-empty');
		var zone = root.getAttribute('data-zone') || '';
		var cards = Array.prototype.map.call(list.children, function (node, index) {
			var bands = {};
			(node.getAttribute('data-bands') || '').split(' ').forEach(function (pair) {
				var parts = pair.split(':');
				bands[parts[0]] = parseInt(parts[1], 10) || 0;
			});
			var count = node.querySelector('.zs-count');
			return {
				node: node, index: index, bands: bands, count: count, countText: count.textContent,
				problems: parseInt(node.getAttribute('data-problems'), 10) || 0,
				hardest: parseFloat(node.getAttribute('data-hardest')),
				name: fold(node.querySelector('.zs-name').textContent), unnamed: node.hasAttribute('data-unnamed')
			};
		});

		function update() {
			var q = fold(search.value.trim());
			var band = grade.value;
			var shown = 0;
			cards.forEach(function (card) {
				card.matching = band ? card.bands[band] || 0 : card.problems;
				card.node.hidden = !card.matching || (!!q && card.name.indexOf(q) === -1);
				if (!card.node.hidden) shown++;
				card.count.textContent = band
					? root.getAttribute('data-t-matching').replace('{n}', card.matching).replace('{total}', card.problems)
					: card.countText;
			});
			cards.slice().sort(function (a, b) {
				var order = a.unnamed - b.unnamed;
				if (order) return order;
				if (sort.value === 'name') order = a.name.localeCompare(b.name);
				else if (sort.value === 'grade-desc') order = b.hardest - a.hardest;
				else order = b.matching - a.matching;
				return order || a.index - b.index;
			}).forEach(function (card) { list.appendChild(card.node); });
			empty.hidden = shown !== 0;
		}

		var timer;
		search.addEventListener('input', function () {
			update();
			clearTimeout(timer);
			if (search.value.trim().length >= 2) timer = setTimeout(function () { track('sector_search', zone); }, 1000);
		});
		grade.addEventListener('change', function () { track('sector_grade', zone); update(); });
		sort.addEventListener('change', function () { track('sector_sort', zone); update(); });
		// the Info tab shows the first sectors without the filters: there, none is applied
		document.addEventListener('show.bs.tab', function (e) {
			if (!e.target || e.target.getAttribute('href') !== '#info') return;
			search.value = '';
			grade.value = '';
			sort.selectedIndex = 0;
			update();
		});
	}

	function init() {
		var lists = document.querySelectorAll('[data-zp]');
		for (var i = 0; i < lists.length; i++) {
			var pl = new ProblemList(lists[i]);
			lists[i]._zp = pl;
			// Opening the problems tab prefetches the data, so the first filter feels instant.
			(function (pl) {
				var pane = pl.root.closest('.tab-pane');
				if (!pane || !pane.id) return;
				var prefetch = function () { setTimeout(function () { pl.load().catch(function () {}); }, 300); };
				if (pane.classList.contains('active')) prefetch();
				document.addEventListener('shown.bs.tab', function (e) {
					if (e.target && e.target.getAttribute('href') === '#' + pane.id) prefetch();
				});
			})(pl);
		}
		var sectors = document.querySelector('[data-zs]');
		if (sectors && sectors.querySelector('[data-zs-search]')) SectorCards(sectors);
	}

	if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
	else init();
})();
