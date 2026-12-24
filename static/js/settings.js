/* Shared by the account and admin pages (templates/settings). */

/* One line above the content: what was saved, or what failed. */
function showSettingsNotice(text, isError) {
	var notice = document.getElementById('settingsNotice');
	notice.textContent = text;
	notice.classList.toggle('mb-notice--error', !!isError);
	notice.hidden = false;
	notice.scrollIntoView({ block: 'nearest' });
}

/* POST as JSON. Rejects when the server answers with an error or {status: 'error'}. */
function postSettings(url, data) {
	return fetch(url, {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify(data || {})
	}).then(function (response) {
		return response.json().catch(function () { return {}; }).then(function (body) {
			if (!response.ok || body.status === 'error') throw new Error(body.message || body.error || response.status);
			return body;
		});
	});
}

function settingsFailed(error) {
	console.error(error);
	showSettingsNotice(window.settingsText.error, true);
}

/* POST and load the page again with the new data. */
function postAndReload(url, data) {
	return postSettings(url, data).then(function () { window.location.reload(); }).catch(settingsFailed);
}

/* DataTable with the site's look. With options.search it is filtered by the #tableSearch field;
   it is split in pages only when it has more than 50 rows. */
function initSettingsTable(options) {
	var element = $('#settings-table');
	if (!element.length) return null;
	var text = window.settingsText;
	var paging = element.find('tbody tr').length > 50;
	var table = element.DataTable({
		paging: paging,
		pagingType: 'simple',
		pageLength: 50,
		dom: paging ? 't<"mb-table-footer"ip>' : 't',
		autoWidth: false,
		order: options.order,
		columnDefs: options.columnDefs || [],
		language: {
			info: text.info,
			infoEmpty: '',
			infoFiltered: '',
			zeroRecords: text.noMatches,
			paginate: { previous: text.previous, next: text.next }
		}
	});
	$('#tableSearch').on('input', function () { table.search(this.value).draw(); });
	table.on('page.dt', function () { element[0].scrollIntoView({ block: 'start' }); });
	return table;
}

/* <dialog class="mb-dialog">: a click on the backdrop or on [data-close] closes it. */
document.addEventListener('click', function (event) {
	var dialog = event.target.closest('dialog.mb-dialog');
	if (dialog && (event.target === dialog || event.target.closest('[data-close]'))) dialog.close();
});
