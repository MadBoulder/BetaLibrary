/*
 * Page of a free PDF guide (templates/guides/pdf-guide.html).
 *
 * - The PDF is embedded only on wide screens, where the viewer is visible (same width as
 *   static/css/pdf-guide.css). Phones open it with the button, so they do not download it twice.
 * - GA4 event pdf_guide_click: guide (zone code) and action (open, download, zone, other_free).
 */
(function () {
	'use strict';

	var viewer = document.querySelector('.gp-viewer');
	if (viewer && window.matchMedia('(min-width: 992px)').matches) {
		var frame = document.createElement('iframe');
		frame.src = viewer.getAttribute('data-pdf-src') + '#navpanes=0&view=FitH';
		frame.title = viewer.getAttribute('data-pdf-title');
		viewer.appendChild(frame);
	}

	var page = document.querySelector('[data-pdf-guide]');
	if (!page) return;
	page.addEventListener('click', function (e) {
		var link = e.target.closest('[data-pdf-action]');
		if (!link || typeof window.gtag !== 'function') return;
		window.gtag('event', 'pdf_guide_click', {
			guide: page.getAttribute('data-pdf-guide'),
			action: link.getAttribute('data-pdf-action')
		});
	});
})();
