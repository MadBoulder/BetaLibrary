/* Weather forecast comparator (/weather-forecast-comparator and /es/comparador-pronostico-tiempo).
 *
 * Areas shown, in this order of preference:
 *   1. ?zones=a,b (links from other pages; the old ?defaultZones= and ?default= still work),
 *   2. the areas this visitor chose last time (localStorage),
 *   3. nothing: 3-4 popular areas near the visitor (guessed from the time zone and the
 *      browser language, no geolocation prompt) are offered as "Add <area>" buttons, and
 *      an area is only loaded (one OpenWeather call from the browser) when it is clicked,
 *      so empty visits and bots cost no API calls.
 * Adding or removing an area saves the list and updates ?zones= in the address bar.
 * Above the widgets, a weekend summary picks the best day and area from the same
 * OpenWeather responses the widgets get (openWeather.js sends them as 'openweather:data').
 *
 * The page sets window.MB_WEATHER = { lang, text: {...} } before loading this file.
 */
(function () {
	'use strict';

	var cfg = window.MB_WEATHER || {};
	var lang = cfg.lang || document.documentElement.lang || 'en';
	var text = cfg.text || {};
	var STORAGE_KEY = 'mb_weather_zones';
	var MAX_ZONES = 8;

	// Popular areas by region (codes of area_data). Codes that no longer exist are skipped.
	var PRESETS = {
		es: ['albarracin', 'la-pedriza', 'cavallers', 'targasonne'],
		pt: ['sintra', 'la-pedriza', 'albarracin'],
		fr: ['fontainebleau', 'targasonne', 'ailefroide', 'magic-wood'],
		ch: ['magic-wood', 'chironico', 'brione', 'cresciano'],
		it: ['val-masino', 'val-daone', 'brione', 'magic-wood'],
		de: ['magic-wood', 'avalonia', 'fontainebleau', 'chironico'],
		at: ['silvretta', 'zillertal', 'magic-wood', 'avalonia'],
		gb: ['peak-district', 'fontainebleau', 'cromlech-boulders'],
		cz: ['modrin', 'petrohrad', 'sneznik', 'magic-wood'],
		se: ['hono', 'vastervik', 'kjugekull', 'aland'],
		za: ['rocklands', 'cape-town'],
		us: ['joe-s-valley', 'red-rocks', 'joshua-tree', 'leavenworth'],
		ca: ['squamish', 'leavenworth', 'niagara-glen'],
		br: ['cocalzinho-de-goias', 'ubatuba'],
		ar: ['sierra-de-los-padres', 'el-chalten'],
		mx: ['mineral-del-chico', 'salazar'],
		jp: ['rui-qiang-mizugaki', 'yu-yue-mitake', 'xiao-chuan-shan-ogawayama'],
		au: ['grampians', 'sydney'],
		nz: ['castle-hill'],
		world: ['fontainebleau', 'albarracin', 'magic-wood', 'rocklands']
	};
	var TIMEZONES = {
		'Europe/Madrid': 'es', 'Atlantic/Canary': 'es', 'Africa/Ceuta': 'es', 'Europe/Andorra': 'es',
		'Europe/Lisbon': 'pt', 'Atlantic/Madeira': 'pt', 'Atlantic/Azores': 'pt',
		'Europe/Paris': 'fr', 'Europe/Brussels': 'fr', 'Europe/Luxembourg': 'fr', 'Europe/Monaco': 'fr', 'Europe/Amsterdam': 'fr',
		'Europe/Zurich': 'ch', 'Europe/Vaduz': 'ch', 'Europe/Rome': 'it', 'Europe/Berlin': 'de', 'Europe/Vienna': 'at',
		'Europe/London': 'gb', 'Europe/Dublin': 'gb',
		'Europe/Prague': 'cz', 'Europe/Bratislava': 'cz', 'Europe/Warsaw': 'cz', 'Europe/Ljubljana': 'at',
		'Europe/Stockholm': 'se', 'Europe/Oslo': 'se', 'Europe/Copenhagen': 'se', 'Europe/Helsinki': 'se', 'Europe/Mariehamn': 'se',
		'Africa/Johannesburg': 'za', 'America/Sao_Paulo': 'br', 'America/Mexico_City': 'mx', 'America/Monterrey': 'mx',
		'Asia/Tokyo': 'jp', 'Pacific/Auckland': 'nz'
	};
	var CANADA = /^America\/(Toronto|Vancouver|Edmonton|Winnipeg|Halifax|St_Johns|Regina|Montreal|Moncton|Whitehorse|Yellowknife)$/;
	var LANGUAGES = { es: 'es', ca: 'es', eu: 'es', gl: 'es', pt: 'pt', fr: 'fr', it: 'it', de: 'de', ja: 'jp',
		cs: 'cz', sk: 'cz', pl: 'cz', sv: 'se', nb: 'se', nn: 'se', no: 'se', da: 'se', fi: 'se' };

	var zones = {};          // code -> { code, name, lat, lng }
	var order = [];          // codes shown, in order
	var widgetZone = {};     // widget id -> zone code
	var forecasts = {};      // zone code -> { days: { 'YYYY-MM-DD': day } } | { error: true }
	var templatePromise = null;
	var suggestions = [];   // suggested codes, offered as buttons when the visit starts empty

	/* ---------- helpers ---------- */

	function escapeHtml(value) {
		return String(value).replace(/[&<>"']/g, function (c) {
			return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
		});
	}

	function fill(template, values) {
		return template.replace(/\{(\w+)\}/g, function (m, key) {
			return key in values ? values[key] : m;
		});
	}

	function codesFrom(value) {
		return (value || '').split(',').map(function (c) { return c.trim().toLowerCase(); })
			.filter(function (c, i, all) { return c && zones[c] && all.indexOf(c) === i; })
			.slice(0, MAX_ZONES);
	}

	function readSaved() {
		try {
			var saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]');
			return Array.isArray(saved) ? codesFrom(saved.join(',')) : [];
		} catch (e) {
			return [];
		}
	}

	function save() {
		try {
			localStorage.setItem(STORAGE_KEY, JSON.stringify(order));
		} catch (e) { /* private mode or storage full: the list just is not remembered */ }
	}

	function updateUrl() {
		var params = new URLSearchParams(location.search);
		params.delete('defaultZones');
		params.delete('default');
		if (order.length) params.set('zones', order.join(','));
		else params.delete('zones');
		var query = params.toString().replace(/%2C/gi, ',');
		history.replaceState(history.state, '', location.pathname + (query ? '?' + query : '') + location.hash);
	}

	function region() {
		var tz = '';
		try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch (e) { /* old browser */ }
		if (TIMEZONES[tz]) return TIMEZONES[tz];
		if (/^Australia\//.test(tz)) return 'au';
		if (/^America\/Argentina\//.test(tz)) return 'ar';
		if (CANADA.test(tz)) return 'ca';
		if (/^(America\/(New_York|Chicago|Denver|Los_Angeles|Phoenix|Anchorage|Boise|Detroit|Indiana|Kentucky)|Pacific\/Honolulu)/.test(tz)) return 'us';

		var languages = navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language || lang];
		for (var i = 0; i < languages.length; i++) {
			var parts = String(languages[i]).toLowerCase().split('-');
			// en-US is the default of many browsers anywhere: only the time zone can say "us"
			if (parts[1] && parts[1] !== 'us' && PRESETS[parts[1]]) return parts[1];
			if (parts[0] === 'pt' && parts[1] === 'br') return 'br';
			if (parts[0] === 'en') continue; // English says nothing about where the visitor is
			if (LANGUAGES[parts[0]]) return LANGUAGES[parts[0]];
		}
		return lang === 'es' ? 'es' : 'world';
	}

	function suggestedZones() {
		var picked = codesFrom((PRESETS[region()] || []).join(','));
		if (picked.length < 3) {
			picked = codesFrom(picked.concat(PRESETS.world).join(',')).slice(0, Math.max(3, picked.length));
		}
		return picked;
	}

	/* ---------- widgets ---------- */

	function widgetTemplate() {
		if (!templatePromise) {
			templatePromise = fetch('/element/weather-widget').then(function (r) {
				if (!r.ok) throw new Error('HTTP ' + r.status);
				return r.text();
			});
		}
		return templatePromise;
	}

	function addWidget(code) {
		var zone = zones[code];
		var container = document.getElementById('weather-widget-container');
		var slot = document.createElement('div');
		slot.className = 'weather-widget-slot';
		slot.setAttribute('data-slot', code);
		container.appendChild(slot);

		var uniqueId = 'weather-widget-' + code + '-' + Date.now() + '-' + Math.floor(Math.random() * 1000);
		widgetZone[uniqueId] = code;
		widgetTemplate().then(function (template) {
			if (!slot.parentNode) return; // removed meanwhile
			var html = template
				.replace(/{{ uniqueId }}/g, uniqueId)
				.replace(/{{ zone }}/g, escapeHtml(zone.name))
				.replace(/{{ zone_code }}/g, code)
				.replace(/{{ lat }}/g, zone.lat)
				.replace(/{{ lng }}/g, zone.lng)
				.replace(/{{ current_lang }}/g, lang);
			// jQuery runs the widget's inline script (openWeather call)
			$(slot).replaceWith(html);
			var widget = document.getElementById(uniqueId);
			if (widget) {
				var remove = document.createElement('button');
				remove.type = 'button';
				remove.className = 'remove-weather-widget-btn';
				remove.setAttribute('aria-label', fill(text.remove || 'Remove {area}', { area: zone.name }));
				remove.innerHTML = '<i class="fas fa-times" aria-hidden="true"></i>';
				widget.appendChild(remove);
			}
		}).catch(function (error) {
			console.error('Failed to load weather widget template:', error);
			forecasts[code] = { error: true };
			renderSummary();
		});
	}

	function addZone(code, fromUser) {
		if (!zones[code]) return;
		if (order.indexOf(code) !== -1) {
			var existing = document.querySelector('#weather-widget-container [data-zone-code="' + code + '"]');
			if (existing) existing.scrollIntoView({ behavior: 'smooth', block: 'center' });
			return;
		}
		if (order.length >= MAX_ZONES) {
			var dropped = order.shift();
			delete forecasts[dropped];
			removeWidgetOf(dropped);
		}
		order.push(code);
		addWidget(code);
		if (fromUser) {
			if (typeof gtag === 'function') {
				gtag('event', 'weather_compare_add_zone', {
					zone_code: code,
					zones_in_comparison: order.length
				});
			}
			save();
			updateUrl();
		}
		renderSummary();
	}

	function removeWidgetOf(code) {
		var el = document.querySelector('#weather-widget-container [data-zone-code="' + code + '"]') ||
			document.querySelector('#weather-widget-container [data-slot="' + code + '"]');
		if (el) el.remove();
	}

	function removeZone(code) {
		var i = order.indexOf(code);
		if (i === -1) return;
		order.splice(i, 1);
		delete forecasts[code];
		removeWidgetOf(code);
		save();
		updateUrl();
		renderSummary();
	}

	/* ---------- weekend summary ---------- */

	// Same rule as weekend_dates() in generate_home_stats.py: this weekend from Monday
	// to Saturday, the next one on Sunday.
	function weekendDates() {
		var today = new Date();
		var saturday = new Date(today.getFullYear(), today.getMonth(), today.getDate() + (6 - today.getDay() + 7) % 7);
		var sunday = new Date(saturday.getFullYear(), saturday.getMonth(), saturday.getDate() + 1);
		return [saturday, sunday];
	}

	function isoDate(d) {
		return d.getFullYear() + '-' + ('0' + (d.getMonth() + 1)).slice(-2) + '-' + ('0' + d.getDate()).slice(-2);
	}

	function weekday(d) {
		try { return new Intl.DateTimeFormat(lang, { weekday: 'long' }).format(d); } catch (e) { return ''; }
	}

	function capitalize(s) {
		return s.charAt(0).toUpperCase() + s.slice(1);
	}

	// Same formula as condition_score() in generate_home_stats.py (lower is better).
	function scoreDay(rainChance, precipMm, windKmh, tmax) {
		var score = rainChance * 0.6 + Math.min(precipMm, 15) * 2 + Math.max(0, windKmh - 20) * 0.8;
		if (tmax < 8) score += (8 - tmax) * 4;
		else if (tmax > 22) score += (tmax - 22) * 3;
		return Math.round(score * 10) / 10;
	}

	function rating(score) {
		return score < 15 ? 'good' : score < 35 ? 'fair' : 'poor';
	}

	function sky(id) {
		if (id >= 200 && id < 300) return 'bolt';
		if ((id >= 300 && id < 500) || id === 500 || id === 501 || id === 520) return 'cloud-rain';
		if (id >= 500 && id < 600) return 'cloud-showers-heavy';
		if (id >= 600 && id < 700) return 'snowflake';
		if (id >= 700 && id < 800) return 'smog';
		if (id === 800) return 'sun';
		if (id === 801 || id === 802) return 'cloud-sun';
		return 'cloud';
	}

	// The widget asks OpenWeather for standard units: Kelvin and m/s.
	function readForecast(data) {
		var offset = data.timezone_offset || 0;
		var days = {};
		(data.daily || []).forEach(function (day) {
			var local = new Date((day.dt + offset) * 1000);
			var key = local.getUTCFullYear() + '-' + ('0' + (local.getUTCMonth() + 1)).slice(-2) + '-' + ('0' + local.getUTCDate()).slice(-2);
			var rainChance = Math.round((day.pop || 0) * 100);
			var precip = Math.round(((day.rain || 0) + (day.snow || 0)) * 10) / 10;
			var wind = Math.round((day.wind_speed || 0) * 3.6);
			var tmax = Math.round(day.temp.max - 273.15);
			var score = scoreDay(rainChance, precip, wind, tmax);
			days[key] = {
				tmax: tmax,
				tmin: Math.round(day.temp.min - 273.15),
				rainChance: rainChance,
				wind: wind,
				sky: sky(day.weather && day.weather[0] ? day.weather[0].id : 804),
				score: score,
				rating: rating(score)
			};
		});
		return { days: days };
	}

	function renderSummary() {
		var box = document.getElementById('weekend-summary');
		if (!box) return;
		var dates = weekendDates();
		var keys = dates.map(isoDate);
		var title = fill(text.title || 'Weekend: {sat} and {sun}', {
			sat: capitalize(weekday(dates[0])) + ' ' + dates[0].getDate(),
			sun: weekday(dates[1]) + ' ' + dates[1].getDate()
		});

		var html = '<h2 class="wc-summary-title">' + escapeHtml(title) + '</h2>';
		if (!order.length) {
			box.innerHTML = html + '<p class="wc-summary-empty">' + escapeHtml(text.empty || '') + '</p>' + suggestionButtons();
			return;
		}

		var best = null;
		var rows = order.map(function (code) {
			var zone = zones[code];
			var forecast = forecasts[code];
			var cells = keys.map(function (key, i) {
				if (!forecast) return '<td class="mb-wk-day mb-wk-pending">' + escapeHtml(text.loading || '…') + '</td>';
				var day = forecast.days && forecast.days[key];
				if (!day) return '<td class="mb-wk-day mb-wk-pending">' + escapeHtml(text.noForecast || '–') + '</td>';
				if (!best || day.score < best.day.score) best = { code: code, date: dates[i], key: key, day: day };
				return '<td class="mb-wk-day mb-wk--' + day.rating + '" data-cell="' + code + '|' + key + '">' +
					'<i class="fas fa-' + day.sky + ' mb-wk-sky" aria-hidden="true"></i>' +
					'<span class="mb-wk-temp">' + day.tmax + '°<span class="mb-wk-min">/' + day.tmin + '°</span></span>' +
					'<span class="mb-wk-rain" title="' + escapeHtml(text.rainChance || '') + '"><i class="fas fa-droplet" aria-hidden="true"></i> ' + day.rainChance + '%</span>' +
					'<span class="mb-wk-rain"><i class="fas fa-wind" aria-hidden="true"></i> ' + day.wind + ' km/h</span>' +
					'<span class="mb-wk-rating">' + escapeHtml(text[day.rating] || day.rating) + '</span>' +
					'</td>';
			}).join('');
			return '<tr><th scope="row">' + escapeHtml(zone.name) + '</th>' + cells + '</tr>';
		}).join('');

		if (best) {
			html += '<p class="mb-wk-best"><i class="fas fa-star" aria-hidden="true"></i> <span>' +
				escapeHtml(fill(text.best || 'Best bet: {area} on {day}', { area: zones[best.code].name, day: weekday(best.date) })) +
				'</span></p>';
		}
		html += '<table class="mb-wk"><thead><tr><th scope="col"><span class="visually-hidden">' + escapeHtml(text.area || 'Area') + '</span></th>' +
			dates.map(function (d) { return '<th scope="col">' + escapeHtml(capitalize(weekday(d)) + ' ' + d.getDate()) + '</th>'; }).join('') +
			'</tr></thead><tbody>' + rows + '</tbody></table>' +
			'<p class="mb-wk-legend">' + escapeHtml(text.legend || '') + '</p>';
		html += suggestionButtons();
		box.innerHTML = html;
		if (best) {
			var cell = box.querySelector('[data-cell="' + best.code + '|' + best.key + '"]');
			if (cell) cell.classList.add('mb-wk--best');
		}
	}

	function suggestionButtons() {
		var left = suggestions.filter(function (code) { return order.indexOf(code) === -1; });
		if (!left.length) return '';
		return '<div class="wc-suggest"><span class="wc-suggest-label">' + escapeHtml(text.suggested || '') + '</span> ' +
			left.map(function (code) {
				var name = zones[code].name;
				return '<button type="button" class="wc-chip" data-add="' + code + '" aria-label="' +
					escapeHtml(fill(text.add || 'Add {area}', { area: name })) + '">' +
					'<i class="fas fa-plus" aria-hidden="true"></i> ' + escapeHtml(name) + '</button>';
			}).join(' ') + '</div>';
	}

	/* ---------- zone picker ---------- */

	function openPicker() {
		var popup = document.getElementById('zone-selector-popup');
		var overlay = document.getElementById('overlay');
		var searchBox = document.getElementById('search-box');
		searchBox.value = '';
		filterList('');
		popup.style.display = 'block';
		overlay.style.display = 'block';
		popup.scrollTop = 0;
		searchBox.focus();
	}

	function closePicker() {
		document.getElementById('zone-selector-popup').style.display = 'none';
		document.getElementById('overlay').style.display = 'none';
	}

	function filterList(query) {
		var filter = query.toUpperCase();
		var items = document.querySelectorAll('#zone-list > li');
		for (var i = 0; i < items.length; i++) {
			var label = items[i].textContent || '';
			items[i].style.display = label.toUpperCase().indexOf(filter) > -1 ? '' : 'none';
		}
	}

	/* ---------- start ---------- */

	function init() {
		var items = document.querySelectorAll('#zone-list > li');
		for (var i = 0; i < items.length; i++) {
			var parts = items[i].getAttribute('data-value').split(',');
			var code = parts[parts.length - 1];
			zones[code] = { code: code, lat: parts[0], lng: parts[1], name: parts.slice(2, -1).join(',') };
			items[i].setAttribute('data-code', code);
			items[i].setAttribute('tabindex', '0');
			items[i].setAttribute('role', 'button');
		}

		var params = new URLSearchParams(location.search);
		var initial = codesFrom(params.get('zones') || params.get('defaultZones') || params.get('default'));
		var fromUrl = initial.length > 0;
		if (!fromUrl) {
			initial = readSaved();
			if (!initial.length) suggestions = suggestedZones();
		}

		document.addEventListener('openweather:data', function (e) {
			var code = widgetZone[e.detail.widgetId];
			if (!code || order.indexOf(code) === -1) return;
			try {
				forecasts[code] = readForecast(e.detail.data);
			} catch (err) {
				forecasts[code] = { error: true };
			}
			renderSummary();
		});
		document.addEventListener('openweather:error', function (e) {
			var code = widgetZone[e.detail.widgetId];
			if (!code || order.indexOf(code) === -1) return;
			forecasts[code] = { error: true };
			renderSummary();
		});

		initial.forEach(function (code) { addZone(code, false); });
		if (fromUrl) updateUrl();
		renderSummary();

		document.getElementById('weekend-summary').addEventListener('click', function (e) {
			var chip = e.target.closest('[data-add]');
			if (chip) addZone(chip.getAttribute('data-add'), true);
		});

		document.getElementById('zone-selector-btn').addEventListener('click', openPicker);
		document.getElementById('overlay').addEventListener('click', closePicker);
		document.getElementById('search-box').addEventListener('input', function () { filterList(this.value); });
		var list = document.getElementById('zone-list');
		list.addEventListener('click', function (e) {
			var li = e.target.closest('li[data-code]');
			if (!li) return;
			closePicker();
			addZone(li.getAttribute('data-code'), true);
		});
		list.addEventListener('keydown', function (e) {
			if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('li[data-code]')) {
				e.preventDefault();
				e.target.click();
			}
		});
		document.addEventListener('keydown', function (e) {
			if (e.key === 'Escape' && document.getElementById('zone-selector-popup').style.display === 'block') closePicker();
		});
		document.getElementById('weather-widget-container').addEventListener('click', function (e) {
			var button = e.target.closest('.remove-weather-widget-btn');
			if (!button) return;
			var widget = button.closest('.weather-widget');
			if (widget) removeZone(widget.getAttribute('data-zone-code'));
		});
	}

	if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
	else init();
})();
