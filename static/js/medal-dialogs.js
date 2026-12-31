// Medals of a contributor or an area: each one opens a panel with its ranking.
// /contributors/<name>#medal-first opens that panel directly.
(function () {
	function open(id) {
		var dialog = id && document.getElementById(id);
		if (!dialog || !dialog.matches('dialog.mb-medal-dialog') || dialog.open) return;
		// in a tab that is not open the panel would not be seen, but it would block the page
		if (dialog.closest('.tab-pane:not(.active)')) return;
		dialog.showModal();
		// the browser scrolls down when it focuses the close button of the sticky header
		dialog.scrollTop = 0;
	}

	function openFromAddress() {
		if (location.hash.indexOf('#medal-') === 0) open(location.hash.slice(1));
	}

	document.querySelectorAll('.mb-medal-open').forEach(function (link) {
		link.addEventListener('click', function (event) {
			if (event.ctrlKey || event.metaKey || event.shiftKey) return;
			event.preventDefault();
			open(link.hash.slice(1));
		});
	});

	document.querySelectorAll('dialog.mb-medal-dialog').forEach(function (dialog) {
		dialog.addEventListener('click', function (event) {
			// the body fills the dialog, so a click on the dialog itself is a click outside
			if (event.target === dialog || event.target.closest('.mb-medal-to-videos')) dialog.close();
		});
		dialog.addEventListener('close', function () {
			if (location.hash === '#' + dialog.id) history.replaceState(null, '', location.pathname + location.search);
		});
	});

	window.addEventListener('hashchange', openFromAddress);
	openFromAddress();
})();
