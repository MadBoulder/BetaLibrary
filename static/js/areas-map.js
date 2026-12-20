/*
 * Areas map (/bouldering-areas-map): Leaflet + Leaflet.markercluster over the static GeoJSON
 * static/data/areas.geojson that generate_pages.py writes every day.
 * Filters by country, rock type and number of problems (kept in the URL: ?country=&rock=&min=),
 * and "Near me", which asks for the location only when it is pressed.
 */
(function () {
	'use strict';

	var config = JSON.parse(document.getElementById('map-config').textContent);
	var text = config.text;
	var mapEl = document.getElementById('areas-map');
	var countrySelect = document.getElementById('map-country');
	var rockSelect = document.getElementById('map-rock');
	var minSelect = document.getElementById('map-min');
	var countEl = document.getElementById('map-count');
	var resetBtn = document.getElementById('map-reset');
	var nearBtn = document.getElementById('map-near-me');
	var nearLabel = nearBtn.querySelector('span');
	var nearBox = document.getElementById('map-near');
	var nearList = document.getElementById('map-near-list');
	var statusEl = document.getElementById('map-status');
	var sheet = document.getElementById('map-sheet');
	var sheetToggle = document.getElementById('map-filters-toggle');
	var filterCount = document.getElementById('map-filter-count');
	var NEAREST = 5;
	var narrow = window.matchMedia('(max-width: 991px)');

	var year = document.querySelector('.mb-map-footer .footer-year');
	if (year) year.textContent = new Date().getFullYear();

	function plural(n, one, other) {
		return (n === 1 ? one : other).replace('{n}', n.toLocaleString(config.lang));
	}

	function setStatus(message) {
		statusEl.textContent = message || '';
	}

	// ---------- Map ----------

	var map = L.map(mapEl, {
		zoomControl: false,
		worldCopyJump: true,
		minZoom: 2
	}).setView([30, 5], narrow.matches ? 2 : 3);

	L.control.zoom({ position: 'bottomright' }).addTo(map);

	var streets = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
		maxZoom: 19,
		attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
	}).addTo(map);
	var satellite = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
		maxZoom: 18,
		attribution: 'Tiles &copy; Esri &mdash; Source: Esri, i-cubed, USDA, USGS, AEX, GeoEye, Getmapping, Aerogrid, IGN, IGP, UPR-EGP, and the GIS User Community'
	});
	var layers = {};
	layers[text.mapLayer] = streets;
	layers[text.satellite] = satellite;
	L.control.layers(layers, null, { position: 'topright' }).addTo(map);

	var clusters = L.markerClusterGroup({
		showCoverageOnHover: false,
		maxClusterRadius: 50,
		spiderfyDistanceMultiplier: 1.6,
		iconCreateFunction: function (cluster) {
			var n = cluster.getChildCount();
			var size = n < 10 ? 36 : n < 50 ? 44 : 54;
			return L.divIcon({
				className: 'mb-cluster',
				html: '<span>' + n + '</span>',
				iconSize: [size, size]
			});
		}
	});
	map.addLayer(clusters);
	// The nearest areas after "Near me" stay out of the clusters, so their numbers are always visible
	var nearLayer = L.layerGroup().addTo(map);
	// Americas to Japan, with the Atlantic (and most of the areas) in the middle
	var WORLD = L.latLngBounds([[-40, -125], [62, 140]]);

	// ---------- Areas ----------

	var areas = [];
	var countries = {};
	var userLatLng = null;
	var userMarker = null;
	var nearest = [];

	function pinSize(problems) {
		return Math.round(Math.min(30, 12 + 1.8 * Math.sqrt(problems)));
	}

	function pinIcon(area, rank) {
		var size = rank ? 28 : pinSize(area.problems);
		return L.divIcon({
			className: 'mb-pin' + (rank ? ' mb-pin-near' : ''),
			html: '<span>' + (rank || '') + '</span>',
			iconSize: [size, size]
		});
	}

	// The GeoJSON has the URL of the area page in each language; '/es' pages link to the Spanish one
	function areaUrl(area) {
		return config.linkPrefix === '/es' || config.lang === 'es' ? area.url_es : area.url_en;
	}

	function countryName(code) {
		var names = countries[code];
		return names ? (names[config.langIndex] || names[0]) : '';
	}

	function popupContent(area) {
		var root = document.createElement('div');
		if (area.thumb) {
			var img = document.createElement('img');
			img.src = area.thumb;
			img.alt = '';
			img.width = 320;
			img.height = 180;
			img.loading = 'lazy';
			root.appendChild(img);
		}
		var body = document.createElement('div');
		body.className = 'mb-map-popup-body';
		var name = document.createElement('p');
		name.className = 'mb-map-popup-name';
		name.textContent = area.name;
		var meta = document.createElement('p');
		meta.className = 'mb-map-popup-meta';
		meta.textContent = [countryName(area.country), config.rocks[area.rock] || '',
			plural(area.problems, text.problemsOne, text.problemsOther)].filter(Boolean).join(', ');
		var link = document.createElement('a');
		link.className = 'mb-map-popup-link';
		link.href = areaUrl(area);
		link.textContent = text.viewArea;
		body.appendChild(name);
		body.appendChild(meta);
		body.appendChild(link);
		root.appendChild(body);
		return root;
	}

	function buildAreas(geojson) {
		countries = geojson.countries || {};
		geojson.features.forEach(function (feature) {
			var p = feature.properties;
			var area = {
				code: p.code,
				name: p.name,
				url_en: p.url_en,
				url_es: p.url_es,
				country: p.country,
				rock: p.rock,
				problems: p.problems || 0,
				thumb: p.thumb,
				latlng: L.latLng(feature.geometry.coordinates[1], feature.geometry.coordinates[0])
			};
			area.marker = L.marker(area.latlng, {
				icon: pinIcon(area),
				title: area.name,
				alt: area.name,
				riseOnHover: true
			});
			// A text node: Leaflet would read a string as HTML
			area.marker.bindTooltip(document.createTextNode(area.name), { direction: 'top', offset: [0, -pinSize(area.problems) / 2] });
			area.marker.bindPopup(function () { return popupContent(area); }, {
				className: 'mb-map-popup',
				maxWidth: 240,
				minWidth: 240,
				autoPanPaddingTopLeft: narrow.matches ? [10, 70] : [10, 10]
			});
			areas.push(area);
		});
	}

	function fillSelects() {
		var usedCountries = {};
		var usedRocks = {};
		areas.forEach(function (area) {
			if (area.country) usedCountries[area.country] = true;
			if (area.rock && config.rocks[area.rock]) usedRocks[area.rock] = true;
		});
		Object.keys(usedCountries)
			.map(function (code) { return [code, countryName(code) || code]; })
			.sort(function (a, b) { return a[1].localeCompare(b[1], config.lang); })
			.forEach(function (pair) { countrySelect.add(new Option(pair[1], pair[0])); });
		Object.keys(config.rocks)
			.filter(function (code) { return usedRocks[code]; })
			.map(function (code) { return [code, config.rocks[code]]; })
			.sort(function (a, b) { return a[1].localeCompare(b[1], config.lang); })
			.forEach(function (pair) { rockSelect.add(new Option(pair[1], pair[0])); });
	}

	// ---------- Filters ----------

	function filters() {
		return {
			country: countrySelect.value,
			rock: rockSelect.value,
			min: parseInt(minSelect.value, 10) || 0
		};
	}

	function visibleAreas() {
		var f = filters();
		return areas.filter(function (area) {
			return (!f.country || area.country === f.country) &&
				(!f.rock || area.rock === f.rock) &&
				area.problems >= f.min;
		});
	}

	function setFromUrl() {
		var params = new URLSearchParams(window.location.search);
		[[countrySelect, 'country'], [rockSelect, 'rock'], [minSelect, 'min']].forEach(function (pair) {
			var value = params.get(pair[1]);
			if (value && pair[0].querySelector('option[value="' + CSS.escape(value) + '"]')) pair[0].value = value;
		});
	}

	function syncUrl() {
		var f = filters();
		var params = new URLSearchParams();
		if (f.country) params.set('country', f.country);
		if (f.rock) params.set('rock', f.rock);
		var shared = params.toString();
		if (f.min) params.set('min', f.min);
		var query = params.toString();
		history.replaceState(null, '', window.location.pathname + (query ? '?' + query : ''));
		var listLink = document.querySelector('.mb-view-switch [data-areas-view="list"]');
		// Keep the path the page gives the link; only the query changes
		if (listLink) listLink.href = listLink.getAttribute('href').split('?')[0] + (shared ? '?' + shared : '');
	}

	function fitAll() {
		map.fitBounds(WORLD);
	}

	function apply(options) {
		var shown = visibleAreas();
		clearNearest();
		if (userLatLng) nearest = nearestAreas(shown);
		clusters.clearLayers();
		clusters.addLayers(shown.filter(function (area) { return nearest.indexOf(area) === -1; })
			.map(function (area) { return area.marker; }));

		var f = filters();
		var active = (f.country ? 1 : 0) + (f.rock ? 1 : 0) + (f.min ? 1 : 0);
		countEl.textContent = shown.length ? plural(shown.length, text.areasOne, text.areasOther) : text.noAreas;
		resetBtn.hidden = active === 0;
		filterCount.hidden = active === 0;
		filterCount.textContent = active;
		syncUrl();

		if (userLatLng) {
			showNearest(options && options.fit);
		} else if (options && options.fit && shown.length && f.country) {
			// Only a country is compact enough to zoom to; other filters keep the world view
			map.fitBounds(L.latLngBounds(shown.map(function (area) { return area.latlng; })), {
				padding: [30, 30],
				maxZoom: 9
			});
		}
	}

	// ---------- Near me ----------

	function distanceKm(a, b) {
		return a.distanceTo(b) / 1000;
	}

	function formatKm(km) {
		return (km < 10 ? km.toFixed(1) : Math.round(km)).toLocaleString(config.lang) + ' km';
	}

	function clearNearest() {
		nearLayer.clearLayers();
		nearest.forEach(function (area) { area.marker.setIcon(pinIcon(area)); });
		nearest = [];
	}

	function nearestAreas(shown) {
		return shown
			.map(function (area) { area.distance = distanceKm(userLatLng, area.latlng); return area; })
			.sort(function (a, b) { return a.distance - b.distance; })
			.slice(0, NEAREST);
	}

	function showNearest(fit) {
		nearList.textContent = '';
		nearest.forEach(function (area, i) {
			area.marker.setIcon(pinIcon(area, i + 1));
			nearLayer.addLayer(area.marker);
			var li = document.createElement('li');
			var button = document.createElement('button');
			button.type = 'button';
			button.className = 'mb-map-near-item';
			var rank = document.createElement('span');
			rank.className = 'mb-map-near-rank';
			rank.textContent = i + 1;
			var name = document.createElement('span');
			name.className = 'mb-map-near-name';
			name.textContent = area.name;
			var meta = document.createElement('span');
			meta.className = 'mb-map-near-meta';
			meta.textContent = formatKm(area.distance);
			button.appendChild(rank);
			button.appendChild(name);
			button.appendChild(meta);
			button.addEventListener('click', function () {
				map.setView(area.latlng, Math.max(map.getZoom(), 11));
				area.marker.openPopup();
			});
			li.appendChild(button);
			nearList.appendChild(li);
		});
		nearBox.hidden = nearest.length === 0;

		if (fit && nearest.length) {
			var bounds = L.latLngBounds([userLatLng]);
			nearest.forEach(function (area) { bounds.extend(area.latlng); });
			map.fitBounds(bounds, { padding: narrow.matches ? [40, 40] : [60, 60], maxZoom: 11 });
		}
	}

	function locate() {
		if (!('geolocation' in navigator)) {
			setStatus(text.unsupported);
			return;
		}
		setStatus('');
		nearBtn.setAttribute('aria-busy', 'true');
		nearLabel.textContent = text.locating;
		navigator.geolocation.getCurrentPosition(function (position) {
			nearBtn.removeAttribute('aria-busy');
			nearLabel.textContent = text.nearMe;
			userLatLng = L.latLng(position.coords.latitude, position.coords.longitude);
			if (userMarker) {
				userMarker.setLatLng(userLatLng);
			} else {
				userMarker = L.marker(userLatLng, {
					icon: L.divIcon({ className: 'mb-user-dot', html: '<span></span>', iconSize: [20, 20] }),
					keyboard: false,
					interactive: true,
					zIndexOffset: 1000
				}).bindTooltip(document.createTextNode(text.you), { direction: 'top', offset: [0, -10] }).addTo(map);
			}
			if (narrow.matches) closeSheet();
			apply({ fit: true });
			if (window.gtag) window.gtag('event', 'map_near_me');
		}, function (error) {
			nearBtn.removeAttribute('aria-busy');
			nearLabel.textContent = text.nearMe;
			setStatus(error.code === 1 ? text.denied : text.unavailable);
		}, { enableHighAccuracy: false, timeout: 10000, maximumAge: 600000 });
	}

	// ---------- Filters panel below 992 px ----------

	function sheetOpen() {
		return !sheet.classList.contains('is-closed');
	}

	function openSheet() {
		sheet.classList.remove('is-closed');
		sheetToggle.setAttribute('aria-expanded', 'true');
	}

	function closeSheet() {
		sheet.classList.add('is-closed');
		sheetToggle.setAttribute('aria-expanded', 'false');
	}

	sheetToggle.addEventListener('click', function () {
		if (sheetOpen()) closeSheet(); else openSheet();
	});
	document.addEventListener('keydown', function (event) {
		if (event.key === 'Escape' && narrow.matches && sheetOpen()) {
			closeSheet();
			sheetToggle.focus();
		}
	});
	map.on('click', function () { if (narrow.matches) closeSheet(); });

	// ---------- Start ----------

	document.getElementById('map-filters').addEventListener('submit', function (event) { event.preventDefault(); });
	[countrySelect, rockSelect, minSelect].forEach(function (select) {
		select.addEventListener('change', function () { apply({ fit: true }); });
	});
	resetBtn.addEventListener('click', function () {
		countrySelect.value = '';
		rockSelect.value = '';
		minSelect.value = '0';
		apply();
		if (!userLatLng) fitAll();
	});
	nearBtn.addEventListener('click', locate);

	fetch(config.geojson)
		.then(function (response) {
			if (!response.ok) throw new Error('HTTP ' + response.status);
			return response.json();
		})
		.then(function (geojson) {
			buildAreas(geojson);
			fillSelects();
			setFromUrl();
			if (!countrySelect.value) fitAll();
			apply({ fit: true });
		})
		.catch(function (error) {
			countEl.textContent = '';
			setStatus(text.unavailableAreas);
			console.warn('Areas map: could not load the areas', error);
		});
})();
