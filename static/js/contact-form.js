/* Contact form of the home page. reCAPTCHA is loaded when the visitor starts using the form and
   not with the page: it weighs hundreds of KB and most visitors never write to us. */
(function () {
	var form = document.getElementById('stayConnectedForm');
	if (!form) return;
	var siteKey = form.dataset.sitekey;
	var button = form.querySelector('button[type="submit"]');
	var error = document.getElementById('contact-error');
	var loading = null;

	function loadRecaptcha() {
		if (!loading) {
			loading = new Promise(function (resolve, reject) {
				var script = document.createElement('script');
				script.src = 'https://www.google.com/recaptcha/enterprise.js?render=' + encodeURIComponent(siteKey);
				script.async = true;
				script.onload = function () { window.grecaptcha.enterprise.ready(resolve); };
				script.onerror = function () {
					loading = null; // the next attempt loads it again
					script.remove();
					reject(new Error('reCAPTCHA could not be loaded'));
				};
				document.head.appendChild(script);
			});
		}
		return loading;
	}

	form.addEventListener('focusin', function () {
		loadRecaptcha().catch(function () { /* tried again on submit */ });
	}, { once: true });

	form.addEventListener('submit', function (event) {
		event.preventDefault();
		button.disabled = true;
		error.hidden = true;
		loadRecaptcha()
			.then(function () {
				return window.grecaptcha.enterprise.execute(siteKey, { action: form.dataset.action });
			})
			.then(function (token) {
				form.elements['g-recaptcha-response'].value = token;
				form.submit(); // does not fire the submit event again
			})
			.catch(function (reason) {
				console.error(reason);
				button.disabled = false;
				error.hidden = false;
			});
	});

	// Coming back with the browser's Back button can restore the page with the button disabled
	window.addEventListener('pageshow', function () { button.disabled = false; });
})();
