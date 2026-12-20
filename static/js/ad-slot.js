/*
 * One AdSense unit per placement, sized for the screen it is shown on.
 *
 * Markup: <div class="mb-ad" data-mobile-slot="123" data-desktop-slot="456"></div>
 * Optional: data-mobile-size="320x100" (default) and data-desktop-size="728x90" (default).
 * Up to 768 px wide (as the CSS) the mobile slot is used, otherwise the desktop one. A placement with
 * no slot for the current width stays empty, and so does one that is hidden (display: none)
 * when the page loads. Needs adsbygoogle.js loaded once on the page.
 */
(function () {
	var CLIENT = 'ca-pub-2946344276077058';
	var BREAKPOINT = 768;

	function fill(el) {
		if (el.getAttribute('data-ad-filled')) return;
		// Hidden placement (e.g. the side rail below 992 px): AdSense would throw "No slot size for availableWidth=0"
		if (!el.getClientRects().length) return;
		// same breakpoint as the CSS (.mobile-only / .desktop-only use max-width: 768px)
		var mobile = window.matchMedia('(max-width: ' + BREAKPOINT + 'px)').matches;
		var slot = el.getAttribute(mobile ? 'data-mobile-slot' : 'data-desktop-slot');
		if (!slot) return;
		var size = (el.getAttribute(mobile ? 'data-mobile-size' : 'data-desktop-size') || (mobile ? '320x100' : '728x90')).split('x');
		var ins = document.createElement('ins');
		ins.className = 'adsbygoogle';
		ins.style.display = 'inline-block';
		ins.style.width = size[0] + 'px';
		ins.style.height = size[1] + 'px';
		ins.setAttribute('data-ad-client', CLIENT);
		ins.setAttribute('data-ad-slot', slot);
		el.appendChild(ins);
		el.setAttribute('data-ad-filled', '1');
		try { (window.adsbygoogle = window.adsbygoogle || []).push({}); } catch (e) {}
	}

	function run() {
		var els = document.querySelectorAll('.mb-ad');
		for (var i = 0; i < els.length; i++) fill(els[i]);
	}

	if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', run);
	else run();
})();
