/*
 * Problem page (templates/problems/*.html, generated from templates/templates/problem_template.html).
 *
 * - Video: the page shows the YouTube thumbnail; the youtube-nocookie player is only loaded when the
 *   visitor presses play. GTM / GA4 do not measure a player created after the page
 *   loads, so static/js/yt-ga4.js (loaded before this file) reports it: video_start,
 *   video_progress and video_complete, as before.
 * - Ratings (0 to 5 stars), comments and "Add to Projects" for signed-in visitors.
 */
(function () {
	'use strict';

	var page = document.getElementById('problem-page');
	if (!page) return;
	var problemId = page.getAttribute('data-problem-id');

	/* ---------- Guidebooks: the covers are on other sites, some of them no longer exist ---------- */

	page.querySelectorAll('.pp-guide img').forEach(function (cover) {
		function drop() { cover.remove(); }
		cover.addEventListener('error', drop);
		if (cover.complete && !cover.naturalWidth) drop(); // it failed before this script ran
	});

	/* ---------- Video ---------- */

	var preconnected = false;
	function preconnect() {
		if (preconnected) return;
		preconnected = true;
		// the nocookie player loads its scripts from www.youtube.com
		['https://www.youtube-nocookie.com', 'https://www.youtube.com'].forEach(function (href) {
			var link = document.createElement('link');
			link.rel = 'preconnect';
			link.href = href;
			document.head.appendChild(link);
		});
	}

	function playVideo(container) {
		if (container.querySelector('iframe')) return;
		var id = container.getAttribute('data-video-id');
		var params = 'autoplay=1&playsinline=1&rel=0&enablejsapi=1&origin=' + encodeURIComponent(location.origin);
		var iframe = document.createElement('iframe');
		iframe.src = 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(id) + '?' + params;
		iframe.title = container.getAttribute('data-video-title') || 'YouTube video';
		iframe.allow = 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share';
		iframe.allowFullscreen = true;
		iframe.referrerPolicy = 'strict-origin-when-cross-origin';
		container.innerHTML = '';
		container.appendChild(iframe);
		container.classList.add('pp-video-playing');
		iframe.focus();
		// static/js/yt-ga4.js reports the player to GTM / GA4 (video_start, video_progress, video_complete)
		if (window.ytGa4) window.ytGa4.track(iframe, iframe.title);
	}

	var videos = page.querySelectorAll('.pp-video');
	for (var v = 0; v < videos.length; v++) {
		(function (container) {
			var button = container.querySelector('.pp-video-play');
			if (!button) return;
			button.addEventListener('pointerover', preconnect, { once: true });
			button.addEventListener('touchstart', preconnect, { once: true, passive: true });
			button.addEventListener('click', function (e) {
				// Ctrl/Cmd-click still opens YouTube in a new tab
				if (e.ctrlKey || e.metaKey || e.shiftKey) return;
				e.preventDefault();
				playVideo(container);
			});
		})(videos[v]);
	}

	/* ---------- Helpers ---------- */

	var i18n = {};
	var i18nEl = document.getElementById('pp-i18n');
	if (i18nEl) {
		try { i18n = JSON.parse(i18nEl.textContent); } catch (e) { i18n = {}; }
	}

	function postJson(url, body) {
		return fetch(url, {
			method: 'POST',
			body: JSON.stringify(body),
			headers: { 'Content-Type': 'application/json' }
		}).then(function (response) { return response.json(); });
	}

	function reloadOnSuccess(what) {
		return function (data) {
			if (data.status === 'success') window.location.reload();
			else console.error('Error ' + what + ':', data.message);
		};
	}

	function logError(what) {
		return function (error) { console.error('Error ' + what + ':', error); };
	}

	/* ---------- Comments ---------- */

	document.querySelectorAll('[data-iso-date]').forEach(function (el) {
		var date = new Date(el.getAttribute('data-iso-date'));
		el.textContent = date.toLocaleDateString(undefined, { year: 'numeric', month: 'long', day: 'numeric', timeZone: 'UTC' });
	});

	var commentForm = document.getElementById('comment-form');
	var commentInput = document.getElementById('comment-input');
	if (commentForm && commentInput) {
		var submitButton = document.getElementById('comment-submit');
		var charCount = document.getElementById('char-count');
		commentForm.addEventListener('submit', function (e) {
			e.preventDefault();
			var text = commentInput.value.trim();
			if (!text) {
				alert(i18n.emptyComment || 'Your comment cannot be empty.');
				return;
			}
			postJson('/submit-comment', { problem_id: problemId, comment: text })
				.then(reloadOnSuccess('adding comment'))
				.catch(logError('adding comment'));
		});
		commentInput.addEventListener('focus', function () {
			submitButton.style.display = 'inline-flex';
			charCount.style.display = 'block';
		});
		commentInput.addEventListener('blur', function () {
			if (commentInput.value.length === 0) {
				submitButton.style.display = 'none';
				charCount.style.display = 'none';
			}
		});
	}

	document.querySelectorAll('[data-delete-comment]').forEach(function (button) {
		button.addEventListener('click', function () {
			postJson('/delete-comment', { comment_id: button.getAttribute('data-delete-comment'), problem_id: problemId })
				.then(reloadOnSuccess('deleting comment'))
				.catch(logError('deleting comment'));
		});
	});

	/* ---------- Ratings (signed-in visitors) ---------- */

	function submitRating(rating) {
		postJson('/submit-rating', { problem_id: problemId, rating: rating })
			.then(reloadOnSuccess('adding rating'))
			.catch(logError('adding rating'));
	}

	function ratingText(rating) {
		var texts = i18n.ratings || ['Crap', 'Meh', 'Average', 'Good', 'Great', 'Excellent'];
		return texts[rating] || texts[0];
	}

	var userRating = document.getElementById('userRating');
	if (userRating && window.jQuery && jQuery.fn && jQuery.fn.rateYo) {
		var hasRated = userRating.getAttribute('data-has-rated') === '1';
		var ratingTextEl = jQuery('#rating-text');
		var trash = document.getElementById('trashRating');
		var del = document.getElementById('deleteRating');

		// Stored ratings are whole numbers from 0 (trash) to 5, so they map straight onto 5 stars.
		jQuery(userRating).rateYo({
			starWidth: '24px',
			rating: parseFloat(userRating.getAttribute('data-user-rating')) || 0,
			numStars: 5,
			maxValue: 5,
			fullStar: true,
			readOnly: hasRated,
			onSet: function (rating) { submitRating(rating); },
			onChange: function (rating) {
				if (rating) ratingTextEl.text(ratingText(Math.floor(rating))).show();
				else ratingTextEl.hide();
			}
		});
		jQuery(userRating).on('mouseleave', function () { ratingTextEl.hide(); });

		jQuery(trash).hover(
			function () { ratingTextEl.text(ratingText(0)).show(); },
			function () { ratingTextEl.hide(); }
		);
		trash.addEventListener('click', function () { submitRating(0); });
		del.addEventListener('click', function () {
			postJson('/delete-rating', { problem_id: problemId })
				.then(reloadOnSuccess('deleting rating'))
				.catch(logError('deleting rating'));
		});
		trash.style.display = hasRated ? 'none' : '';
		del.style.display = hasRated ? 'inline' : 'none';
	}

	/* ---------- Projects ---------- */

	var projectButton = document.getElementById('addToProjectsButton');
	if (projectButton) {
		projectButton.addEventListener('click', function () {
			var data;
			try { data = JSON.parse(projectButton.getAttribute('data-project')); } catch (e) { return; }
			postJson('/add-problem-to-projects', data)
				.then(function (response) {
					if (response.status === 'success') {
						projectButton.innerHTML = '<i class="fas fa-bookmark"></i> ';
						projectButton.appendChild(document.createTextNode(i18n.added || 'Added to Projects'));
						projectButton.setAttribute('disabled', true);
					}
				})
				.catch(logError('adding problem to projects'));
		});
	}
})();
