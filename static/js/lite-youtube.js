/*
 * <lite-youtube>: a YouTube thumbnail that turns into the player only when it is clicked.
 * The player comes from youtube-nocookie.com, so nothing from YouTube loads before play.
 *
 * Markup (works as a plain link to YouTube without JavaScript):
 *   <lite-youtube videoid="VIDEO_ID" title="Name of the video">           (one video)
 *   <lite-youtube playlistid="PLAYLIST_ID" title="Name of the playlist">  (a playlist)
 *     <img src="thumbnail.jpg" alt="" loading="lazy">
 *     <a class="lty-playbtn" href="https://www.youtube.com/watch?v=VIDEO_ID"><span class="lty-label">Play: Name</span></a>
 *   </lite-youtube>
 * Optional: params="start=10" for extra player parameters. Styles: static/css/lite-youtube.css.
 * GA4: the player is created with enablejsapi=1 and handed to ytGa4.track() (static/js/yt-ga4.js,
 * load it before this file), so video_start / video_progress / video_complete are measured as
 * they were with the plain YouTube iframes.
 */
(function () {
	if (!window.customElements || customElements.get('lite-youtube')) return;

	var preconnected = false;
	function preconnect() {
		if (preconnected) return;
		preconnected = true;
		['https://www.youtube-nocookie.com', 'https://www.google.com', 'https://i.ytimg.com'].forEach(function (url) {
			var link = document.createElement('link');
			link.rel = 'preconnect';
			link.href = url;
			document.head.appendChild(link);
		});
	}

	class LiteYouTube extends HTMLElement {
		connectedCallback() {
			if (this._ready) return;
			this._ready = true;
			this.addEventListener('pointerover', preconnect, { once: true });
			this.addEventListener('focusin', preconnect, { once: true });
			this.addEventListener('click', (e) => {
				if (e.ctrlKey || e.metaKey || e.shiftKey || e.button === 1) return; // let "open in new tab" work
				e.preventDefault();
				this.activate();
			});
		}

		activate() {
			if (this.classList.contains('lty-activated')) return;
			var videoId = this.getAttribute('videoid');
			var playlistId = this.getAttribute('playlistid');
			if (!videoId && !playlistId) return;
			var params = new URLSearchParams(this.getAttribute('params') || '');
			params.set('autoplay', '1');
			params.set('playsinline', '1');
			params.set('enablejsapi', '1');
			params.set('origin', location.origin);
			var src;
			if (videoId) {
				if (playlistId) params.set('list', playlistId);
				src = 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(videoId) + '?' + params.toString();
			} else {
				params.set('list', playlistId);
				src = 'https://www.youtube-nocookie.com/embed/videoseries?' + params.toString();
			}
			var iframe = document.createElement('iframe');
			iframe.title = this.getAttribute('title') || 'YouTube video';
			iframe.allow = 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share';
			iframe.allowFullscreen = true;
			iframe.referrerPolicy = 'strict-origin-when-cross-origin';
			iframe.src = src;
			this.appendChild(iframe);
			this.classList.add('lty-activated');
			if (window.ytGa4) window.ytGa4.track(iframe, iframe.title);
			iframe.focus();
		}
	}

	customElements.define('lite-youtube', LiteYouTube);
})();
