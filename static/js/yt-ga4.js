/*
 * YouTube players added after the page loads -> GTM / GA4 video events.
 *
 * How the site measures videos: GTM's YouTube trigger (the "YT Video" tag) and GA4 enhanced
 * measurement (video_start, video_progress 10/25/50/75 %, video_complete) watch YouTube iframes
 * through the YouTube IFrame API. They only load that API when the page has a YouTube iframe at
 * load time, so a player created later (the problem page thumbnail that becomes the player on
 * play, lite-youtube on the zone and sector pages) is not measured.
 *
 * ytGa4.track() loads the IFrame API so those listeners pick the player up, exactly as with an
 * iframe present from the start (checked on the problem page: the same "YT Video", video_start,
 * video_progress and video_complete hits as before, with no duplicates).
 * If GTM has not reported the player 3 s after it starts playing (for example an iframe inside a
 * shadow root, which GTM cannot see, or a future container change), the page sends the GA4 events
 * itself with gtag(), using the enhanced measurement names and parameters.
 *
 * Usage (load this file before the code that calls it):
 *   ytGa4.track(target, title)
 *     target: the YouTube <iframe>, or an element that contains it or will contain it (for example
 *             a <lite-youtube> element before it is pressed; its shadow root is searched too).
 *     title:  optional; used when the player does not report the video title.
 *   The iframe should be created with enablejsapi=1 (and origin=<page origin>); if it is missing it
 *   is added, which reloads the iframe. Each iframe is tracked once.
 */
(function () {
	'use strict';

	var THRESHOLDS = [10, 25, 50, 75];
	var GTM_GRACE_MS = 3000;
	var apiCallbacks = null;

	function loadApi(callback) {
		if (window.YT && window.YT.Player) return callback();
		if (apiCallbacks) return apiCallbacks.push(callback);
		apiCallbacks = [callback];
		var previous = window.onYouTubeIframeAPIReady;
		window.onYouTubeIframeAPIReady = function () {
			if (typeof previous === 'function') previous();
			var callbacks = apiCallbacks;
			apiCallbacks = [];
			callbacks.forEach(function (cb) { cb(); });
		};
		var script = document.createElement('script');
		script.src = 'https://www.youtube.com/iframe_api';
		script.async = true;
		document.head.appendChild(script);
	}

	/* Has GTM pushed a video event for this iframe (its YouTube trigger or enhanced measurement)? */
	function gtmMeasures(iframe) {
		var dl = window.dataLayer || [];
		for (var i = 0; i < dl.length; i++) {
			var e = dl[i];
			if (e && e.event === 'gtm.video' && e['gtm.element'] === iframe) return true;
		}
		return false;
	}

	/* Fallback: GA4 events sent by the page, one set per video of the player (playlists). */
	function fallbackReporter(player, fallbackTitle) {
		var videos = {};
		var timer = null;

		function current() {
			var data = (player.getVideoData && player.getVideoData()) || {};
			var id = data.video_id || '';
			if (!videos[id]) videos[id] = { started: false, completed: false, thresholds: THRESHOLDS.slice() };
			return { state: videos[id], id: id, title: data.title || fallbackTitle || '' };
		}

		function send(name, percent) {
			if (typeof window.gtag !== 'function') return;
			var video = current();
			var duration = Math.round(player.getDuration() || 0);
			var time = Math.round(player.getCurrentTime() || 0);
			window.gtag('event', name, {
				'video_provider': 'youtube',
				'video_url': video.id ? 'https://www.youtube.com/watch?v=' + video.id : '',
				'video_title': video.title,
				'video_duration': duration,
				'video_current_time': time,
				'video_percent': percent,
				'visible': true
			});
		}

		function watchProgress() {
			clearInterval(timer);
			timer = setInterval(function () {
				var duration = player.getDuration();
				if (!duration) return;
				var state = current().state;
				var percent = player.getCurrentTime() / duration * 100;
				while (state.thresholds.length && percent >= state.thresholds[0]) send('video_progress', state.thresholds.shift());
			}, 1000);
		}

		return function onState(playerState) {
			var S = window.YT.PlayerState;
			var video = current().state;
			if (playerState === S.PLAYING) {
				if (!video.started) { video.started = true; send('video_start', 0); }
				watchProgress();
				return;
			}
			clearInterval(timer);
			if (playerState === S.ENDED && !video.completed) { video.completed = true; send('video_complete', 100); }
		};
	}

	function trackIframe(iframe, title) {
		if (iframe.__ytGa4) return;
		iframe.__ytGa4 = true;
		if (!/[?&]enablejsapi=1/.test(iframe.src)) {
			iframe.src += (iframe.src.indexOf('?') < 0 ? '?' : '&') + 'enablejsapi=1&origin=' + encodeURIComponent(location.origin);
		}
		loadApi(function () {
			var mode = 'waiting'; // waiting -> gtm | page
			var reporter = null;
			var player = null;

			function onState(playerState) {
				if (mode === 'page') return reporter(playerState);
				if (mode === 'waiting' && playerState === window.YT.PlayerState.PLAYING) {
					mode = 'checking';
					setTimeout(function () {
						if (gtmMeasures(iframe)) { mode = 'gtm'; return; }
						mode = 'page';
						reporter = fallbackReporter(player, title);
						reporter(player.getPlayerState());
					}, GTM_GRACE_MS);
				}
			}

			player = new window.YT.Player(iframe, {
				events: {
					// autoplay may have started before the API attached
					onReady: function (e) { onState(e.target.getPlayerState()); },
					onStateChange: function (e) { onState(e.data); }
				}
			});
		});
	}

	function findIframe(el) {
		var sel = 'iframe[src*="youtube.com/embed"], iframe[src*="youtube-nocookie.com/embed"]';
		return el.querySelector(sel) || (el.shadowRoot && el.shadowRoot.querySelector(sel)) || null;
	}

	function track(target, title) {
		if (!target) return;
		if (target.tagName === 'IFRAME') return trackIframe(target, title);

		// A container: track its iframe now, or as soon as it is added
		var iframe = findIframe(target);
		if (iframe) return trackIframe(iframe, title);
		var observer = new MutationObserver(function () {
			var found = findIframe(target);
			if (found) {
				observer.disconnect();
				trackIframe(found, title);
			}
		});
		observer.observe(target, { childList: true, subtree: true });
		if (target.shadowRoot) observer.observe(target.shadowRoot, { childList: true, subtree: true });
	}

	window.ytGa4 = { track: track };
})();
