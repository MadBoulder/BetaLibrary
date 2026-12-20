/*
 * Areas list (/bouldering-areas-list): search by name, filters by country and rock type, and sort.
 * The cards are rendered on the server (templates/templates/areas_list_page_template.html); this
 * script only hides, shows and reorders them. The filters live in the URL (?q=&country=&rock=&sort=)
 * and are carried over to the map through the List / Map switcher.
 */
(function () {
	'use strict';

	var form = document.getElementById('areas-filters');
	var grid = document.getElementById('zones-list');
	if (!form || !grid) return;

	var search = document.getElementById('areas-search');
	var country = document.getElementById('areas-country');
	var rock = document.getElementById('areas-rock');
	var sort = document.getElementById('areas-sort');
	var count = document.getElementById('areas-count');
	var empty = document.getElementById('areas-empty');
	var reset = document.getElementById('areas-reset');
	var tiles = Array.prototype.slice.call(grid.querySelectorAll('.mb-area-tile'));
	var i18n = {};
	try { i18n = JSON.parse(document.getElementById('areas-i18n').textContent); } catch (e) { /* keep the server count */ }

	function fold(text) {
		return (text || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
	}

	tiles.forEach(function (tile) {
		tile._name = fold(tile.getAttribute('data-name'));
		tile._problems = parseInt(tile.getAttribute('data-problems'), 10) || 0;
	});
	var byName = tiles.slice();
	var currentSort = 'name';

	// Country names come in the page language; sort them in that language too
	var countryOptions = Array.prototype.slice.call(country.options, 1);
	countryOptions.sort(function (a, b) { return a.text.localeCompare(b.text); });
	countryOptions.forEach(function (option) { country.appendChild(option); });

	function setFromUrl() {
		var params = new URLSearchParams(window.location.search);
		search.value = params.get('q') || '';
		[[country, 'country'], [rock, 'rock'], [sort, 'sort']].forEach(function (pair) {
			var value = params.get(pair[1]);
			if (value && pair[0].querySelector('option[value="' + CSS.escape(value) + '"]')) pair[0].value = value;
		});
	}

	function countText(n) {
		var template = n === 1 ? i18n.one : i18n.other;
		return template ? template.replace('{n}', n) : String(n);
	}

	function syncUrl() {
		var params = new URLSearchParams();
		if (search.value.trim()) params.set('q', search.value.trim());
		if (country.value) params.set('country', country.value);
		if (rock.value) params.set('rock', rock.value);
		if (sort.value && sort.value !== 'name') params.set('sort', sort.value);
		var query = params.toString();
		history.replaceState(null, '', window.location.pathname + (query ? '?' + query : ''));

		// The map shares the country and rock filters
		var shared = new URLSearchParams();
		if (country.value) shared.set('country', country.value);
		if (rock.value) shared.set('rock', rock.value);
		var mapLink = document.querySelector('.mb-view-switch [data-areas-view="map"]');
		// Keep the path the page gives the link; only the query changes
		if (mapLink) mapLink.href = mapLink.getAttribute('href').split('?')[0] + (shared.toString() ? '?' + shared.toString() : '');
	}

	function apply() {
		var q = fold(search.value);
		var c = country.value;
		var r = rock.value;
		var shown = 0;

		if (sort.value !== currentSort) {
			currentSort = sort.value;
			var ordered = currentSort === 'problems'
				? byName.slice().sort(function (a, b) { return b._problems - a._problems; })
				: byName;
			var fragment = document.createDocumentFragment();
			ordered.forEach(function (tile) { fragment.appendChild(tile); });
			grid.appendChild(fragment);
		}
		tiles.forEach(function (tile) {
			var match = (!q || tile._name.indexOf(q) !== -1) &&
				(!c || tile.getAttribute('data-country') === c) &&
				(!r || tile.getAttribute('data-rock') === r);
			tile.hidden = !match;
			if (match) shown++;
		});

		count.textContent = countText(shown);
		empty.hidden = shown !== 0;
		reset.hidden = !(q || c || r);
		syncUrl();
	}

	form.addEventListener('submit', function (event) { event.preventDefault(); apply(); });
	search.addEventListener('input', apply);
	[country, rock, sort].forEach(function (select) { select.addEventListener('change', apply); });
	reset.addEventListener('click', function () {
		search.value = '';
		country.value = '';
		rock.value = '';
		apply();
		search.focus();
	});

	setFromUrl();
	apply();
})();
