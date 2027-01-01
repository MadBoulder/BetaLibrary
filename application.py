import hashlib
import json
import os
import uuid
import random
import io
import threading
import time
from flask import Flask, render_template, send_from_directory, request, abort, session, redirect, url_for, send_file, jsonify, has_request_context, Response, g
from flask_caching import Cache
from flask_babel import Babel, _
from babel import Locale
from urllib.parse import urlparse, quote
from datetime import datetime, timedelta
from utils.emailProvider import EmailProvider
import utils.helpers
import utils.js_helpers
import utils.languages
import utils.sectors
import utils.database
import utils.zone_helpers
import utils.MadBoulderDatabase
import utils.page_reads
import utils.page_templates
import utils.channel
import utils.climber_stats
import utils.zone_stats
import utils.pdf_guides
from utils.grades import FONT_SCALE, format_grade
import utils.drive
import re
from urllib.parse import unquote
from slugify import slugify
from functools import wraps, lru_cache
from dotenv import load_dotenv
import traceback
import requests
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_talisman import Talisman
import utils.search_misses
import utils.site_search
from types import SimpleNamespace
from bs4 import BeautifulSoup

import mailerlite as MailerLite


from firebase_admin import credentials
from google.oauth2 import service_account

from markupsafe import escape
from werkzeug.exceptions import HTTPException
from werkzeug.utils import safe_join, secure_filename
from itsdangerous import URLSafeTimedSerializer, BadSignature
from pathlib import Path
import utils.channel_uploader as channel_uploader

EXTENSION = '.html'
EMAIL_SUBJECT_FIELDS = ['name', 'zone', 'climber']
REMOVE_FIRST = slice(1, None, 1)

# In-memory upload progress tracking (single-user local tool)
upload_tasks = {}

load_dotenv()  # Take environment variables from .env.  

# Seconds Firebase may take to start answering, instead of the library's 120: see utils/page_reads.py
utils.database.HTTP_TIMEOUT = 10

# create and configure the application object
app = Flask(__name__, static_folder='static')
app.config.from_pyfile('config.py')
app.config['UPLOAD_FOLDER'] = '/tmp'  # or another appropriate temporary directory
app.config['LOCAL_VIDEOS_FOLDER'] = os.getenv('LOCAL_VIDEOS_FOLDER')
app.config['UPLOADED_VIDEOS_FOLDER'] = os.getenv('UPLOADED_VIDEOS_FOLDER')
if os.environ.get('FLASK_ENV') == 'production':
    app.config.update(
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax',
    )
app.secret_key = bytes.fromhex(os.environ.get('SECRET_KEY'))
# Compiled templates kept in memory (Jinja's default is 400). There are about 22,000 generated pages
# and crawlers open them one after another, so most of a large cache is pages nobody asks for again.
# The shared ones (menu, footer, page head...) are in every page and never leave it.
app.jinja_loader = utils.page_templates.PageLoader(os.path.join(app.root_path, app.template_folder))
app.jinja_env.cache = utils.page_templates.TemplateCache(100)
app.jinja_env.filters['format_views'] = utils.helpers.format_views
app.jinja_env.filters['format_date'] = utils.helpers.format_date
app.jinja_env.filters['format_grade'] = format_grade
# for the medals of the contributors' pages (elements/climber-stats.html)
app.jinja_env.globals['climber_medals'] = utils.climber_stats.MEDALS
app.jinja_env.globals['grade_scales'] = utils.climber_stats.HARDEST_SCALES
# for the pages of the medals of the areas (elements/zone-medal-ranking.html)
app.jinja_env.globals['zone_medal_levels'] = utils.zone_stats.MEDALS
app.jinja_env.globals['font_scale'] = FONT_SCALE
app.jinja_env.filters['medal_slug'] = utils.climber_stats.medal_slug
app.jinja_env.filters['time_parts'] = utils.climber_stats.time_parts
babel = Babel(app)
cache = Cache(app, config={'CACHE_TYPE': 'simple'})

# Rate limiter. get_remote_address returns request.remote_addr, which behind
# Cloudflare + Render is the proxy, not the visitor: every visitor would share a
# single bucket and real users would hit 429. Read the forwarded client IP instead.
def get_client_ip():
    cf_ip = request.headers.get('CF-Connecting-IP')
    if cf_ip:
        return cf_ip
    forwarded_for = request.headers.get('X-Forwarded-For')
    if forwarded_for:
        return forwarded_for.split(',')[0].strip()
    return get_remote_address()

limiter = Limiter(
    get_client_ip,
    app=app,
    default_limits=[],  # no global limit, only on specific routes
    storage_uri="memory://",
)

# Security headers (Talisman)
Talisman(
    app,
    force_https=os.environ.get('FLASK_ENV') == 'production',
    content_security_policy=None,  # don't break existing inline scripts/ads
    session_cookie_secure=os.environ.get('FLASK_ENV') == 'production',
)

# CSS and JS urls carry a hash of the file (?v=...), so a changed file gets a new url. Without it
# Cloudflare kept serving weeks-old copies after a deploy: it caches them far longer than our max-age.
@lru_cache(maxsize=None)
def _static_file_hash(path, mtime):
    with open(path, 'rb') as static_file:
        return hashlib.md5(static_file.read()).hexdigest()[:10]


def static_version(filename):
    """Version of a file in static/, or None if there is no such file."""
    path = safe_join(app.static_folder, filename)
    if not path or not os.path.isfile(path):
        return None
    return _static_file_hash(path, os.path.getmtime(path))


@app.url_defaults
def add_static_version(endpoint, values):
    filename = values.get('filename') or ''
    if endpoint == 'static' and filename.endswith(('.css', '.js')):
        version = static_version(filename)
        if version:
            values['v'] = version


# Cache headers for static assets — lets Cloudflare/browsers cache them instead
# of every request consuming Render outbound bandwidth. Flask defaults to no-cache.
@app.after_request
def add_static_cache_headers(response):
    if response.status_code != 200:
        return response
    if request.path.startswith('/static/'):
        response.cache_control.no_cache = None
        response.cache_control.public = True
        if request.path.startswith(('/static/images/', '/static/webfonts/')):
            response.cache_control.max_age = 31536000  # 1 year: filenames are stable
        elif request.args.get('v') and request.args['v'] == static_version(request.path[len('/static/'):]):
            response.cache_control.max_age = 31536000  # 1 year: the url changes with the file
        else:
            response.cache_control.max_age = 86400  # 1 day: url without the version of the file
    elif utils.languages.without_prefix(request.path).startswith('/maps/'):
        # Folium maps are static HTML regenerated once a day (world.html is ~6 MB).
        # Cacheable so the CDN serves them instead of the origin.
        response.cache_control.public = True
        response.cache_control.max_age = 43200  # 12 hours
    elif request.path.startswith('/download/') or PDF_GUIDE_FILE_RE.match(request.path):
        # PDF guidebooks (~12 MB each) — let the CDN serve them
        response.cache_control.no_cache = None
        response.cache_control.public = True
        response.cache_control.max_age = 604800  # 7 days
    elif language_paths(request.path):
        add_page_cache_headers(response)
    return response


# the PDF of a guide's page: /guides/<zone>/<file>.pdf
PDF_GUIDE_FILE_RE = re.compile(r'^/guides/[^/]+/[^/]+\.pdf$')

# Pages with one URL per language (home, zones, problems, sectors, countries, regions, weather
# comparator) are the same for every visitor without a session, so Cloudflare can keep them.
# Pages with a single URL are left out: their language depends on the browser.
# The Cloudflare rule must bypass the cache for requests with the session cookie, and leave the
# browser TTL to these headers: browsers always ask again, so logging in shows at once.
PAGE_CDN_SECONDS = 3600
# a page served without the data Firebase did not answer (its comments, the countries of the footer)
INCOMPLETE_PAGE_CDN_SECONDS = 60


def add_page_cache_headers(response):
    has_session = app.config['SESSION_COOKIE_NAME'] in request.cookies or bool(session)
    if request.method not in ('GET', 'HEAD') or has_session:
        response.cache_control.private = True
        response.cache_control.no_cache = True
    else:
        response.cache_control.public = True
        response.cache_control.max_age = 0
        response.cache_control.s_maxage = INCOMPLETE_PAGE_CDN_SECONDS if g.get('incomplete_page') else PAGE_CDN_SECONDS

mailerlite = MailerLite.Client({
    'api_key': os.environ['MAILERLITE_API_KEY'],
    'timeout': 15,  # seconds, instead of 120
})

SERVICE_ACCOUNT_FILE = 'madboulder-f1887f0310ec.env'


# Only the support form uses it: the library is imported (about 10 MB) when the form is sent
@lru_cache(maxsize=1)
def get_recaptcha_client():
    from google.cloud import recaptchaenterprise_v1
    credentials = service_account.Credentials.from_service_account_file(SERVICE_ACCOUNT_FILE)
    return recaptchaenterprise_v1.RecaptchaEnterpriseServiceClient(credentials=credentials)


current_progress = 0

mail = EmailProvider(app)


def _get_seconds_to_next_time(hour, minute, second):
    """Get seconds until next occurrence of the specified time"""
    now = datetime.now()
    next_time = now.replace(hour=hour, minute=minute, second=second)
    
    if next_time <= now:
        next_time += timedelta(days=1)
        
    return (next_time - now).total_seconds()


# The same object for every request (do not change it): it used to go through flask_caching, which
# makes a new 2.5 MB copy each time, and every page needs it for its footer. utils.site_search reads
# it again every day, and saving an area does it too.
def get_zone_data():
    return utils.page_reads.site_data(utils.MadBoulderDatabase.getAreasData)


def get_country_data():
    return utils.page_reads.site_data(utils.MadBoulderDatabase.getCountriesData)


def get_climber_names():
    """From the search index, which has just read the problems: utils.MadBoulderDatabase.getContributorNames
    reads the contributors with all their videos, about 50 MB in memory for a list of names."""
    try:
        return utils.site_search.get_index().climber_names
    except utils.site_search.SearchUnavailable as error:
        raise utils.page_reads.Unavailable(str(error)) from error


def get_playlist_data():
    return utils.page_reads.site_data(utils.MadBoulderDatabase.getPlaylistsData)


@app.errorhandler(utils.page_reads.Unavailable)
def firebase_unavailable(error):
    """A page that is nothing without the data that Firebase did not answer."""
    return 'Service temporarily unavailable. Please try again in a minute.', 503, {'Retry-After': '60'}

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        print(f"login_required: Checking login for access to {f.__name__}")
        if 'uid' not in session:
            print("login_required: No user ID in session, redirecting to login")
            session['nextUrl'] = request.url
            return redirect(url_for('login'))
        
        print(f"login_required: User ID found in session")
        return f(*args, **kwargs)
    return decorated_function


# The admin role is read again from Firebase (at most once per ADMIN_CHECK_SECONDS and user), so
# revoking it takes effect on sessions that are already open.
ADMIN_CHECK_SECONDS = 60
_admin_checks = {}  # uid -> (is admin, time of the check)


def is_current_admin(uid):
    checked = _admin_checks.get(uid)
    if checked and time.monotonic() - checked[1] < ADMIN_CHECK_SECONDS:
        return checked[0]
    is_admin = bool(utils.MadBoulderDatabase.checkAdminPrivileges(uid))
    _admin_checks[uid] = (is_admin, time.monotonic())
    return is_admin


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        @login_required
        def inner(*args, **kwargs):
            print(f"admin_required: Checking admin privileges")
            is_admin = False
            # only sessions that logged in as admin are checked again
            if session.get('is_admin', False):
                try:
                    is_admin = is_current_admin(session['uid'])
                except Exception as e:
                    print(f"admin_required: could not check admin privileges: {e}")
                    return jsonify({'error': 'Could not check admin privileges. Try again.'}), 503
                if not is_admin:
                    session['is_admin'] = False
            if not is_admin:
                return jsonify({'error': 'Access denied. Admin privileges required.'}), 403
                # For web pages maybe use a redirect:
                # return redirect(url_for('some_route_name'))
            return f(*args, **kwargs)
        return inner(*args, **kwargs)
    return decorated_function


# ---- Language ----
# The languages are listed in utils/languages.py. The language of a page comes from its URL:
# /es/... is always Spanish and the same page without the prefix is always English, whatever the
# browser asks for. Pages that only have one URL (account, upload, legal pages...) keep the
# language the user picked with the switcher (LANGUAGE_COOKIE) or, failing that, the browser's
# Accept-Language.
# The choice has a cookie of its own, written by the switcher (elements/main-menu.html), and not the
# session: Cloudflare does not cache pages for visitors with a session cookie.
LANGUAGE_COOKIE = 'language'
LANGUAGE_COOKIE_SECONDS = 31536000  # 1 year
app.config['LANGUAGES'] = list(utils.languages.LANGUAGES)
WEATHER_PATHS = {code: language.weather_path for code, language in utils.languages.LANGUAGES.items()}
# English pages whose other versions are /<language> + the same path (zones are checked against
# their files). Problems and sectors only exist in the languages with detail_pages.
REGION_PATH_RE = re.compile(r'^/(?:countries|states)/[^/]+$')
DETAIL_PATH_RE = re.compile(r'^/(?:problems|sectors)/[^/]+/[^/]+$')
GUIDE_PATH_RE = re.compile(r'^/guides/([^/]+)$')
ZONE_PATH_RE = re.compile(r'^/([^/.]+)$')


def _is_zone_page(path):
    match = ZONE_PATH_RE.match(path)
    return bool(match) and _zone_page_exists(slugify(match.group(1)))


# Zone pages only change when the site is regenerated and deployed (the process restarts), so
# the lookup is kept in memory. Bounded, so requests for random paths cannot make it grow.
@lru_cache(maxsize=4096)
def _zone_page_exists(slug):
    return os.path.isfile(os.path.join(app.root_path, 'templates', 'zones', slug + EXTENSION))


def language_paths(path):
    """
    {language: path} of a page that exists in several languages, English first,
    or None for a page with a single URL.
    """
    language = utils.languages.from_path(path)
    if path == WEATHER_PATHS[language]:
        return dict(WEATHER_PATHS)
    en_path = utils.languages.without_prefix(path)
    guide = GUIDE_PATH_RE.match(en_path)
    if guide:
        return utils.pdf_guides.page_paths(guide.group(1))
    if DETAIL_PATH_RE.match(en_path):
        return utils.languages.page_paths(en_path, detail=True)
    if en_path == '/' or REGION_PATH_RE.match(en_path) or _is_zone_page(en_path):
        paths = utils.languages.page_paths(en_path)
        # the home page of a language is /es, not /es/
        return {code: p if p == '/' else p.rstrip('/') for code, p in paths.items()}
    return None


def safe_local_path(path, default='/'):
    """Return path only if it is a same-site absolute path (not //host or /\\host)."""
    if not path or not path.startswith('/') or path.startswith('//') or path.startswith('/\\'):
        return default
    return path


# Old links of the language switcher, which now links to the pages themselves: goes to the same page
# in the chosen language when the page has both URLs; otherwise back to the same page, now in that
# language. The page comes from ?next= (a path of this site) or from the referrer.
@app.route('/language/<language>')
def set_language(language=None):
    if language not in app.config['LANGUAGES']:
        return redirect('/')
    target = request.args.get('next', '')
    if not target and request.referrer:
        referrer = urlparse(request.referrer)
        # Only follow referrers from this site, never an external URL
        if referrer.netloc in ('', request.host):
            target = referrer.path + ('?' + referrer.query if referrer.query else '')
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc:
        # a next= naming another host is never followed
        return redirect('/')
    path = safe_local_path(parsed.path)
    paths = language_paths(path)
    if paths:
        # a page that does not exist in that language stays in English
        path = paths.get(language, paths[utils.languages.DEFAULT])
    response = redirect(safe_local_path(path) + ('?' + parsed.query if parsed.query else ''))
    response.set_cookie(LANGUAGE_COOKIE, language, max_age=LANGUAGE_COOKIE_SECONDS,
                        secure=request.is_secure, samesite='Lax')
    return response


#@babel.localeselector
def get_locale():
    if has_request_context():
        # the requests of the menu's search box say the language of the page they are in
        if request.path.startswith('/search-api') and request.args.get('lang') in utils.languages.LANGUAGES:
            return request.args['lang']
        language = utils.languages.from_path(request.path)
        if language != utils.languages.DEFAULT:
            return language
        if language_paths(request.path):
            return utils.languages.DEFAULT
        # A page with a single URL: the language picked with the switcher, else the browser's
        # (session: where the choice was kept until January 2027, for sessions that are still open)
        for language in (request.cookies.get(LANGUAGE_COOKIE), session.get('language')):
            if language in app.config['LANGUAGES']:
                return language
        return request.accept_languages.best_match(app.config['LANGUAGES']) or utils.languages.DEFAULT
    return utils.languages.DEFAULT
babel.init_app(app, locale_selector=get_locale)


def page_url(path):
    """An English path (/albarracin, /problems/<slug>) in the page's language, if it exists in it."""
    if path.startswith('/contributors/'):
        return path  # one address for every language
    language = utils.languages.get(get_locale())
    return (language.detail_prefix if DETAIL_PATH_RE.match(path) else language.prefix) + path


def localized(names, lang=None):
    """names has one text per language (country and region names): the one in the page's language."""
    return utils.languages.stored_value(names, lang or get_locale())


@app.context_processor
def inject_language():
    code = get_locale()
    language = utils.languages.get(code)
    return dict(
        current_lang=code,
        language=language,
        languages=utils.languages.LANGUAGES,
        # position of the language in lists with one text per language (countries of the areas map)
        language_index=list(utils.languages.LANGUAGES).index(code),
        # prefix of the links to pages that exist in every language: '/es' or ''
        lang_prefix=language.prefix,
        # the same for the links to problems and sectors, which not every language has
        detail_prefix=language.detail_prefix,
        # this page in each language (None: the page has a single URL); switcher and hreflang
        language_paths=language_paths(request.path) if has_request_context() else None,
        page_alternates=utils.languages.alternates,
        og_alternates=utils.languages.og_alternates,
        localized=localized,
        page_url=page_url,
    )

# {language: (areas, countries, sitemap)}: every page has the footer, and its data only changes when
# the areas or the countries are read again
_footer_sitemaps = {}


@app.context_processor
def inject_footer_sitemap():
    code = get_locale()
    kept = _footer_sitemaps.get(code)
    try:
        areas_data = get_zone_data()
        countries_data = get_country_data()
        if kept and kept[0] is areas_data and kept[1] is countries_data:
            return dict(footer_sitemap=kept[2])
        sitemap = {}
        for area_code, area in areas_data.items():
            country_code = area.get('country', '')
            if not country_code:
                continue
            country_info = countries_data.get(country_code, {})
            country_name = localized(country_info.get('name')) or country_code.replace('-', ' ').title()
            state_code = area.get('state', '')
            states_info = country_info.get('states', {})
            state_name = ''
            if state_code and state_code in states_info:
                state_name = localized(states_info[state_code].get('name'))
            if country_code not in sitemap:
                sitemap[country_code] = {
                    'name': country_name,
                    'states': {},
                    'areas_no_state': [],
                }
            area_entry = {'code': area_code, 'name': area.get('name', '')}
            if state_name:
                if state_code not in sitemap[country_code]['states']:
                    sitemap[country_code]['states'][state_code] = {
                        'name': state_name,
                        'areas': [],
                    }
                sitemap[country_code]['states'][state_code]['areas'].append(area_entry)
            else:
                sitemap[country_code]['areas_no_state'].append(area_entry)
        # Sort
        for c in sitemap.values():
            c['areas_no_state'].sort(key=lambda a: a['name'])
            for s in c['states'].values():
                s['areas'].sort(key=lambda a: a['name'])
        sorted_sitemap = dict(sorted(sitemap.items(), key=lambda x: x[1]['name']))
        _footer_sitemaps[code] = (areas_data, countries_data, sorted_sitemap)
        return dict(footer_sitemap=sorted_sitemap)
    except Exception as error:
        print(f"footer: could not read the areas: {error!r}")
        if kept:
            return dict(footer_sitemap=kept[2])
        g.incomplete_page = True
        return dict(footer_sitemap={})


# Legacy / alias URLs that duplicate a canonical page (or no longer exist) are
# redirected with a 301 so search engines consolidate on the canonical URL.
# Each entry: (regex on the request path, target path; {n} = n-th regex group).
LEGACY_REDIRECTS = [
    # home aliases
    (r'^/home(?:\.html)?$', '/'),
    # weather comparator aliases (the old Spanish canonical had a typo: "prevision")
    (r'^/es/comparador-prevision-tiempo$', '/es/comparador-pronostico-tiempo'),
    (r'^/comparador-pronostico-tiempo$', '/es/comparador-pronostico-tiempo'),
    (r'^/(?:bouldercast|weather-comparator)$', '/weather-forecast-comparator'),
    # Moe's Valley was duplicated because some videos had a curly apostrophe in the zone name.
    # The old problem URLs are resolved by url_mappings.
    (r'^/(?:templates/zones/)?moes-valley(?:\.html)?$', '/moe-s-valley'),
    (r'^/(?:templates/zones/es|es)/moes-valley(?:\.html)?$', '/es/moe-s-valley'),
    (r'^/sectors/moes-valley/([^/]+)$', '/sectors/moe-s-valley/{0}'),
    (r'^/es/sectors/moes-valley/([^/]+)$', '/es/sectors/moe-s-valley/{0}'),
    # Nykiö was a sector of Helsinki before Hyvinkää had its own area
    (r'^/sectors/helsinki/nykio$', '/sectors/hyvinkaa/nykio'),
    (r'^/es/sectors/helsinki/nykio$', '/es/sectors/hyvinkaa/nykio'),
    # old sector URL
    (r'^/([^/]+)/sector/([^/]+)$', '/sectors/{0}/{1}'),
    # internal template paths and .html variants of canonical URLs
    (r'^/templates/zones/([^/]+)\.html$', '/{0}'),
    (r'^/templates/(sectors|boulders)/([^/]+)/([^/]+)\.html$', '/{0}/{1}/{2}'),
    (r'^/(sectors|boulders|problems)/([^/]+)/([^/]+)\.html$', '/{0}/{1}/{2}'),
    (r'^/templates/(countries|states|contributors)/([^/]+)\.html$', '/{0}/{1}'),
    (r'^/([^/]+)\.html$', '/{0}'),
]


def language_redirects(prefix):
    """The aliases every language has, '/es' for Spanish."""
    code = prefix[1:]
    return [
        (rf'^{prefix}/home(?:\.html)?$', prefix),
        # every URL of a language starts with its prefix (Spanish ones were /countries/es/<x>)
        (rf'^/(countries|states)/{code}/([^/]+)$', prefix + '/{0}/{1}'),
        (rf'^/templates/zones/{code}/([^/]+)\.html$', prefix + '/{0}'),
        (rf'^{prefix}/(sectors|problems)/([^/]+)/([^/]+)\.html$', prefix + '/{0}/{1}/{2}'),
        (rf'^/templates/(countries|states)/{code}/([^/]+)\.html$', prefix + '/{0}/{1}'),
        (rf'^{prefix}/([^/]+)\.html$', prefix + '/{0}'),
    ]


def merged_sector_redirects(prefix):
    return [(rf'^{prefix}/sectors/{zone}/{old}$', f'{prefix}/sectors/{zone}/{sector}')
            for zone, sectors in utils.sectors.MERGED_SECTORS.items() for old, sector in sectors.items()]


for language in utils.languages.translated():
    LEGACY_REDIRECTS = language_redirects(language.prefix) + LEGACY_REDIRECTS
for language in utils.languages.LANGUAGES.values():
    if language.detail_pages:
        LEGACY_REDIRECTS = merged_sector_redirects(language.prefix) + LEGACY_REDIRECTS
LEGACY_REDIRECTS = [(re.compile(pattern), target) for pattern, target in LEGACY_REDIRECTS]


def permanent_redirect(path):
    """301 to a same-site path, keeping the query string."""
    query = request.query_string.decode('utf-8', 'ignore')
    response = redirect(path + ('?' + query if query else ''), code=301)
    # Browsers keep a 301 with no expiry forever: one hour lets a redirect be changed later
    response.cache_control.max_age = 3600
    return response


@app.before_request
def redirect_legacy_urls():
    if request.method not in ('GET', 'HEAD'):
        return None
    for pattern, target in LEGACY_REDIRECTS:
        match = pattern.match(request.path)
        if match:
            # quote the captured segments so they can never form //host or \\host
            return permanent_redirect(target.format(*[quote(g, safe='') for g in match.groups()]))
    return None


# Load favicon
@app.route('/favicon.ico')
def favicon():
    return send_from_directory(os.path.join(app.root_path, 'static/images/logo'),
                               'favicon.ico', mimetype='image/vnd.microsoft.icon')

# robots
@app.route('/robots.txt')
def static_from_root():
    return send_from_directory(app.static_folder, request.path[1:])


@app.route('/ads.txt')
def ads():
    return send_file('ads.txt')

# cache keys for zones
def zone_cache_key():
    return request.url


@app.route('/home.html')
@app.route('/home')
@app.route('/')
def home():
    return render_template(utils.languages.get(get_locale()).folder + 'home' + EXTENSION)


@app.route('/bouldering-areas-list', methods=['GET'])
def zones():
    return render_template('bouldering-areas-list.html')


@app.before_request
def warm_up_search_index():
    # the first request of the process starts building the search index in the background
    utils.site_search.warm_up()


@app.route('/area-problem-finder', methods=['GET', 'POST'])
def search():
    if request.method == 'POST':
        # the menu's search form posts; results always live at a GET URL that can be shared
        query = (request.form.get('searchterm') or request.form.get('searchterm-small') or '').strip()
        return redirect(url_for('search', search_query=query) if query else url_for('search'), code=303)

    try:
        params = utils.site_search.parse_params(request.args)
        index = utils.site_search.get_index()
    except utils.site_search.SearchUnavailable:
        abort(503)
    results = index.search(
        params['search_query'], params['country'] or None, utils.site_search.grade_range(params))
    totals = {kind: len(items) for kind, items in results.items()}
    total = sum(totals.values())
    has_filters = bool(params['country'] or params['grade_min'] or params['grade_max'])
    searched = bool(params['search_query'] or has_filters)

    # the "all" view shows the first results of each type; the view of one type, a page of it
    kind, page = params['type'], params['page']
    if kind:
        pages = max(1, -(-totals[kind] // utils.site_search.PAGE_SIZE))
        page = min(page, pages)
        start = (page - 1) * utils.site_search.PAGE_SIZE
        shown = {kind: results[kind][start:start + utils.site_search.PAGE_SIZE]}
    else:
        pages = 1
        shown = {k: results[k][:utils.site_search.PREVIEW_SIZE[k]] for k in utils.site_search.TYPES}
    suggestions = index.suggestions(params['search_query']) if (params['search_query'] and not total) else []
    # not from a developer's computer: it writes to the database of the site
    if params['search_query'] and not total and not has_filters and os.environ.get('FLASK_ENV') == 'production':
        utils.search_misses.record(params['search_query'], request.user_agent.string)

    def search_url(**changes):
        """URL of this search with some parameters changed (None or '' removes one)."""
        args = {k: v for k, v in params.items() if k != 'page'}
        args.update(changes)
        return url_for('search', **{k: v for k, v in args.items() if v and not (k == 'page' and v == 1)})

    return render_template(
        'area-problem-finder.html',
        search_term=params['search_query'],
        params=params,
        results=shown,
        kinds=results.order,
        similar=results.similar,
        totals=totals,
        total=total,
        searched=searched,
        has_filters=has_filters,
        view_type=kind,
        page=page,
        pages=pages,
        suggestions=[(item, search_item_detail(kind, item)) for kind, item in suggestions],
        place_name=lambda place: localized(place['names']),
        grade_options=utils.site_search.grade_options(),
        country_options=utils.site_search.country_options(localized),
        country_name=lambda code: utils.site_search.country_name(code, localized),
        search_url=search_url,
    )


def search_item_detail(kind, item):
    """The text that tells a result from others with the same name: where it is, or what it is."""
    country = utils.site_search.country_name(item['country'], localized) if item['country'] else ''
    if kind == 'places':
        return _('Region') + ' · ' + country if item['is_region'] else _('Country')
    if kind == 'climbers':
        return _('MadBoulder contributor')
    return country if kind in ('areas', 'mentions') else item['zone']


def search_api_item(kind, item):
    """A result as the menu shows it. Its address is in the language of the page."""
    result = {'name': localized(item['names']) if kind == 'places' else item['name'],
              'detail': search_item_detail(kind, item), 'url': page_url(item['url'])}
    if kind == 'problems' and item['grade'] and item['grade'].lower() != 'unknown':
        result['grade'] = item['grade']
    return result


@app.route('/search-api/popular', methods=['GET'])
@limiter.limit("60 per minute")
def search_api_popular():
    """The most watched areas: what the menu's search box offers before anything is written."""
    try:
        areas = utils.site_search.get_index().popular_areas
    except utils.site_search.SearchUnavailable:
        return jsonify({'items': []}), 503
    response = jsonify({'items': [search_api_item('areas', area) for area in areas]})
    if request.args.get('lang') in utils.languages.LANGUAGES:
        # the same for everybody: the language is in the address
        response.cache_control.public = True
        response.cache_control.max_age = 3600
    return response


@app.route('/search-api', methods=['GET'])
@limiter.limit("120 per minute")
def search_api():
    """
    Live results of the menu's search box: in groups, the first API_LIMIT items of each type, the type
    with the best match first; in totals, how many there are of each type; and, if there are none, the
    closest names in suggestions. ?lang= is the language of the page.

    areas, sectors and problems, as [[id, item]] lists, are for the pages that Cloudflare or a browser
    still keep with the previous menu. They can be removed from February 2027.
    """
    query = (request.args.get('query') or '').strip()[:utils.site_search.MAX_QUERY_LENGTH]
    empty = {'areas': [], 'sectors': [], 'problems': [], 'totals': {'areas': 0, 'sectors': 0, 'problems': 0}}
    if not query:
        return jsonify(empty)
    try:
        results = utils.site_search.get_index().search(query)
    except utils.site_search.SearchUnavailable:
        return jsonify(empty), 503
    limit = utils.site_search.API_LIMIT
    found = any(results.values())
    suggestions = [] if found else utils.site_search.get_index().suggestions(query)
    return jsonify({
        'groups': [{'kind': kind, 'items': [search_api_item(kind, item) for item in results[kind][:limit]]}
                   for kind in results.order],
        'similar': results.similar,
        'suggestions': [search_api_item(kind, item) for kind, item in suggestions],
        'areas': [[a['code'], {'name': a['name'], 'country': utils.site_search.country_name(a['country'], localized)}]
                  for a in results['areas'][:limit]],
        'sectors': [['%s/%s' % (s['zone_code'], s['code']), {'name': s['name'], 'zone': s['zone'], 'url': s['url']}]
                    for s in results['sectors'][:limit]],
        'problems': [[p['secure_slug'], {'name': p['name'], 'grade': p['grade'], 'zone': p['zone'], 'secure_slug': p['secure_slug']}]
                     for p in results['problems'][:limit]],
        'totals': {kind: len(items) for kind, items in results.items()},
    })


@app.route('/video-uploader-not-working', methods=['GET', 'POST'])
def video_uploader_not_working():
    return render_template('video-uploader-not-working.html')


@app.route('/upload', methods=['GET', 'POST'])
def upload_alias():
    if request.method == 'POST':
        # 308 keeps the method and body of the POST
        return redirect('/video-uploader', code=308)
    return permanent_redirect('/video-uploader')


@app.route('/video-uploader', methods=['GET', 'POST'])
def video_uploader():
    user_uid = session.get('uid')
    user_data = utils.MadBoulderDatabase.getUserData(user_uid)
    try:
        climbers = get_climber_names()
    except utils.page_reads.Unavailable:
        climbers = []  # they are only suggestions for the form
    playlists = get_playlist_data()
    areas = {}
    for playlist in playlists.values():
        # This will fail if zone_code is missing
        zone_code = playlist.get("zone_code")
        if not zone_code:
            print(f"WARNING: Playlist '{playlist.get('title')}' is missing zone_code!")
            continue
        areas[zone_code] = {
            "name": playlist["title"],
            "sectors": [
                {"name": sector["name"], "sector_code": sector_code}
                for sector_code, sector in playlist.get("sectors", {}).items()
            ],
        }
    return render_template('video-uploader.html', user_data=user_data, climbers=sorted(climbers), areas=areas)


# Limits of the public upload forms, per visitor IP
MAX_VIDEO_BYTES = 2 * 1024 * 1024 * 1024  # 2 GB, the limit video-uploader.html announces
VIDEO_EXTENSIONS = {'mp4', 'mov', 'm4v', 'avi', 'mkv', 'webm', '3gp', '3g2', 'mpg', 'mpeg', 'wmv', 'mts', 'm2ts', 'hevc'}
UPLOADS_PER_HOUR = "30 per hour"
UPLOAD_MB_PER_DAY = "6000 per day"


def file_extension(filename):
    return filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''


def requested_upload_mb():
    """Size in MB an /upload-init request announces: what it costs of UPLOAD_MB_PER_DAY."""
    try:
        size = int(request.form.get('size', 0))
    except ValueError:
        return 1
    # sizes over the maximum are rejected later, they must not use up the allowance
    return max(1, size // (1024 * 1024)) if size <= MAX_VIDEO_BYTES else 1


def get_upload_form_properties():
    return {
        'name': request.form.get('name', ''),
        'email': request.form.get('email', ''),
        'grade': request.form.get('grade', ''),
        'zone': request.form.get('area', ''),
        'climber': request.form.get('climber', ''),
        'sector': request.form.get('sector', ''),
        'notes': request.form.get('notes', '')
    }


# Chunked video upload. Cloudflare rejects request bodies over 100 MB, so the
# browser sends the video in small chunks that we forward to a Drive resumable
# upload session. The session URL and form data travel in a signed token, so the
# server keeps no state and an upload survives a restart.
upload_serializer = URLSafeTimedSerializer(app.secret_key, salt='video-upload')
UPLOAD_TOKEN_MAX_AGE = 7 * 24 * 3600  # Drive keeps resumable sessions for a week
MAX_CHUNK_BYTES = 32 * 1024 * 1024
notified_uploads = set()
notified_uploads_lock = threading.Lock()


def load_upload_token():
    try:
        return upload_serializer.loads(request.headers.get('X-Upload-Token', ''), max_age=UPLOAD_TOKEN_MAX_AGE)
    except BadSignature:
        return None


@app.route('/upload-init', methods=['POST'])
@limiter.limit(UPLOADS_PER_HOUR)
@limiter.limit(UPLOAD_MB_PER_DAY, cost=requested_upload_mb)
def upload_init():
    filename = request.form.get('filename', '')
    try:
        size = int(request.form.get('size', 0))
    except ValueError:
        size = 0
    if size <= 0 or file_extension(filename) not in VIDEO_EXTENSIONS:
        return jsonify({"error": "File upload failed. Please check your request."}), 400
    if size > MAX_VIDEO_BYTES:
        return jsonify({"error": "File too large"}), 413

    properties_dict = get_upload_form_properties()
    renamed_file = rename_file(filename, properties_dict['name'], properties_dict['grade'], properties_dict['zone'])
    try:
        session_url = utils.drive.create_upload_session(renamed_file, properties_dict, size)
    except Exception as e:
        print(f"Upload init failed: {str(e)}")
        return jsonify({"error": "Internal server error occurred"}), 500

    token = upload_serializer.dumps({
        'url': session_url,
        'size': size,
        'filename': renamed_file,
        'properties': properties_dict,
        'newsletter': bool(request.form.get('permission-newsletter')),
    })
    return jsonify({"token": token})


@app.route('/upload-chunk', methods=['POST'])
@limiter.limit("300 per minute")
def upload_chunk():
    """Forwards one chunk to Drive. An empty body only asks how many bytes Drive
    already has, which the browser uses to resume after a failed chunk."""
    upload = load_upload_token()
    if not upload:
        return jsonify({"error": "Invalid upload token"}), 403
    if (request.content_length or 0) > MAX_CHUNK_BYTES:
        return jsonify({"error": "Chunk too large"}), 413
    try:
        start = int(request.headers.get('X-Chunk-Start', 0))
    except ValueError:
        return jsonify({"error": "Invalid chunk start"}), 400
    # bounded read: a request without Content-Length passes the check above
    data = request.stream.read(MAX_CHUNK_BYTES + 1)
    if len(data) > MAX_CHUNK_BYTES:
        return jsonify({"error": "Chunk too large"}), 413
    if start < 0 or start + len(data) > upload['size']:
        return jsonify({"error": "Invalid chunk range"}), 400

    try:
        received, file_id = utils.drive.upload_chunk(upload['url'], data, start, upload['size'])
    except utils.drive.UploadSessionExpired:
        return jsonify({"error": "Upload session expired"}), 410
    except utils.drive.UploadRejected as e:
        print(f"Upload chunk rejected: {str(e)}")
        return jsonify({"error": "Upload rejected by storage"}), 422
    except Exception as e:
        print(f"Upload chunk failed: {str(e)}")
        return jsonify({"error": "Upload to storage failed"}), 502
    return jsonify({"received": received, "complete": file_id is not None})


@app.route('/upload-complete', methods=['POST'])
@limiter.limit("120 per hour")
def upload_complete():
    """Sends the notification once Drive confirms the whole video is stored.
    Safe to retry: a video is only notified once."""
    upload = load_upload_token()
    if not upload:
        return jsonify({"error": "Invalid upload token"}), 403
    try:
        _, file_id = utils.drive.upload_chunk(upload['url'], b'', 0, upload['size'])
    except utils.drive.UploadSessionExpired:
        return jsonify({"error": "Upload session expired"}), 410
    except Exception as e:
        print(f"Upload complete check failed: {str(e)}")
        return jsonify({"error": "Upload to storage failed"}), 502
    if not file_id:
        return jsonify({"error": "Upload not complete"}), 409

    with notified_uploads_lock:
        if file_id not in notified_uploads:
            properties = SimpleNamespace(**upload['properties'])
            try:
                mail.sendNewVideoBeta(properties, upload['filename'], file_id)
            except Exception as e:
                print(f"Upload notification failed: {str(e)}")
                return jsonify({"error": "Internal server error occurred"}), 500
            notified_uploads.add(file_id)
            if upload['newsletter'] and properties.email:
                try:
                    register_new_subscriber(properties.email)
                except Exception as e:
                    print(f"Newsletter registration failed: {str(e)}")
    return jsonify({"message": "File uploaded, renamed, and notification sent successfully"}), 200


def rename_file(original_filename, name, grade, zone):
    # name format: "Name, Grade. Zone.mp4"
    extension = file_extension(original_filename)
    renamed_filename = f"{name}, {grade}. {zone}.{extension}"
    print(f"Renamed file to: {renamed_filename}")
    return renamed_filename


@app.route('/progress', methods=['GET'])
def get_progress():
    return jsonify({'progress': current_progress})


@app.route('/upload-completed', methods=['GET'])
def upload_completed():
    return render_template('thanks-for-uploading.html')


@app.route('/upload-hub')
@admin_required
def upload_hub():
    try:
        file_id = request.args.get('file_id')
        if file_id:
            session['file_id'] = file_id  # Save file_id in session for redirection
        else:
            file_id = session.get('file_id')  # Use stored file_id if available

        if not file_id:
            return "Error: No file ID provided.", 400

        isAuthenticated = utils.channel.is_authenticated()
        if not isAuthenticated:
            return render_template('upload-hub.html', authenticated=False, file_id=file_id)

        metadata = utils.drive.getFileMetadata(file_id)
        if not metadata:
            return "Error fetching metadata from Google Drive.", 500
        
        filename = metadata.get('name', 'Unknown File')
        title = os.path.splitext(filename)[0]

        thumbnail = metadata.get('thumbnailLink')

        properties = metadata.get('properties', {})
        climber = properties.get('climber', 'Unknown Climber')
        name = properties.get('name', 'Unknown Problem')
        grade = properties.get('grade', '')
        zone = properties.get('zone', 'Unknown Zone')
        zone_code = utils.helpers.zoneSlug(zone)
        sector = properties.get('sector', '')
        sector_code = slugify(sector)

        is_short = utils.helpers.isVideoShort(file_id)
        schedule_info = utils.helpers.suggestUploadTime(is_short, climber, grade, zone)
        description = utils.helpers.generateDescription(name, climber, grade, zone, properties.get('sector'))
        tags = utils.helpers.generateTags(name, zone, grade)

        context = {
            "authenticated": isAuthenticated,
            "file_id": file_id,
            "title": title,
            "description": description,
            "tags": ", ".join(tags),
            "thumbnail": thumbnail,
            "zone_code": zone_code,
            "sector_code": sector_code,
            "schedule_info": schedule_info,
            "is_short": is_short,
            "climber": climber,
            "grade": grade,
            "zone": zone
        }
        return render_template('upload-hub.html', **context)

    except Exception as e:
        print(f"Error in upload_hub: {e}")
        return str(e), 500
    

@app.route('/local-upload-hub')
@admin_required
def local_upload_hub():
    isAuthenticated = utils.channel.is_authenticated()
    if not isAuthenticated:
        return render_template('local-upload-hub.html', authenticated=False)
    
    try:
        climbers = get_climber_names()
    except Exception as e:
        print(f"Error fetching contributor names: {e}")
        climbers = []  # Fallback to empty list if an error occurs
    
    return render_template("local-upload-hub.html", 
        authenticated=True,
        climbers=sorted(climbers)
    )


@app.route('/compute-upload-metadata', methods=['POST'])
@admin_required
def compute_upload_metadata():
    try:
        data = request.get_json()
        problemName = data.get('problem', 'Unknown Problem')
        grade = data.get('grade', '')
        climber = data.get('climber', 'Unknown Climber')
        zone = data.get('zone', 'Unknown Zone')
        sector = data.get('sector', '')
        boulder = data.get('boulder', '')
        is_short = data.get('is_short', False)
        
        # No AI call when the user already picked the slot
        schedule_info = None if data.get('has_slot') else utils.helpers.suggestUploadTime(is_short, climber, grade, zone)
        description = utils.helpers.generateDescription(problemName, climber, grade, zone, sector, boulder, is_short)
        tags = utils.helpers.generateTags(problemName, zone, grade, sector)

        valid_tags = utils.helpers.sanitizeTags(tags)
        tags_truncated = len(valid_tags) < len({tag.lower() for tag in tags})
        tags_joined = ", ".join(valid_tags)

        return jsonify({
             'description': description,
             'tags': tags_joined,
             'tags_truncated': tags_truncated,
             'schedule_info': schedule_info
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/test-schedule', methods=['GET'])
@admin_required
def test_schedule():
    """Test endpoint to check scheduling recommendation without uploading"""
    try:
        # Get parameters from the request
        is_short = request.args.get('is_short', 'false').lower() == 'true'
        climber = request.args.get('climber', 'Unknown Climber')
        grade = request.args.get('grade', '')
        zone = request.args.get('zone', 'Unknown Zone')

        # Get AI recommendation
        schedule_info = utils.helpers.suggestUploadTime(is_short, climber, grade, zone)
        if schedule_info and schedule_info.get('success'):
            publish_time = datetime.strptime(schedule_info['scheduled_time'], "%Y-%m-%d %H:%M:%S")
            return jsonify({
                'success': True,
                'scheduled_time': schedule_info['scheduled_time'],
                'hour': publish_time.hour,
                'reasoning': schedule_info.get('reasoning', '')
            })
        else:
            return jsonify({
                'success': False,
                'message': 'Could not determine scheduling time'
            })

    except Exception as e:
        print(f"Error testing schedule: {e}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500



@app.route('/authenticate')
@admin_required
def authenticate():
    local=request.host.startswith('localhost') or request.host.startswith('127.0.0.1')
    return utils.channel.authenticate(local)    


@app.route('/oauth2callback')
@admin_required
def oauth2callback():
    authorization_response=request.url
    utils.channel.oauth2callback(authorization_response)

    return redirect(url_for('upload_hub'))


@app.route('/process-upload-youtube-from-local', methods=['POST'])
@admin_required
def process_upload_youtube_from_local():
    try:
        # Get form data
        video_filename = request.form['video']
        description = request.form['description']
        tags = request.form['tags']
        scheduled_time = request.form.get('scheduled_time', '')

        # Get the full path from local videos folder
        video_path = Path(app.config['LOCAL_VIDEOS_FOLDER']) / video_filename

        if not video_path.exists():
            raise Exception(f"Video file not found: {video_filename}")

        title = os.path.splitext(video_filename)[0]

        # Extract zone and sector from description
        zone_match = re.search(r'Zone:\s*([^,\n]+)', description)
        sector_match = re.search(r'Sector:\s*([^,\n]+)', description)

        zone = zone_match.group(1).strip() if zone_match else "Unknown Zone"
        sector = sector_match.group(1).strip() if sector_match else ""

        # Generate slugified codes
        zone_code = utils.helpers.zoneSlug(zone)
        sector_code = slugify(sector)

        # Create upload task for progress tracking
        upload_id = str(uuid.uuid4())
        upload_tasks[upload_id] = {
            'progress': 0,
            'phase': 'uploading',
            'status': 'in_progress'
        }

        def run_upload():
            with app.app_context():
                try:
                    def on_progress(percent):
                        upload_tasks[upload_id]['progress'] = percent

                    with open(video_path, 'rb') as video_file:
                        response, publish_time, error, warnings = channel_uploader.process_channel_upload(
                            title=title,
                            description=description,
                            tags=tags,
                            scheduled_time=scheduled_time,
                            zone_code=zone_code,
                            sector_code=sector_code,
                            video_stream=video_file,
                            progress_callback=on_progress
                        )

                        if error:
                            upload_tasks[upload_id]['status'] = 'error'
                            upload_tasks[upload_id]['error'] = error
                            return

                    upload_tasks[upload_id]['phase'] = 'playlists_done'

                    # Move the file to uploaded videos folder on success
                    uploaded_path = Path(app.config['UPLOADED_VIDEOS_FOLDER']) / video_filename
                    try:
                        uploaded_path.parent.mkdir(parents=True, exist_ok=True)
                        video_path.rename(uploaded_path)
                    except Exception as move_error:
                        print(f"Warning: Could not move file to done folder: {move_error}")

                    # Build result data
                    publish_time_utc = None
                    publish_time_utc_iso = None
                    if publish_time:
                        publish_time_utc = publish_time.strftime('%Y-%m-%d %H:%M:%S')
                        publish_time_utc_iso = publish_time.strftime('%Y-%m-%dT%H:%M:%S')

                    upload_tasks[upload_id]['status'] = 'complete'
                    upload_tasks[upload_id]['result'] = {
                        'video_id': response['id'],
                        'title': title,
                        'publish_time_utc': publish_time_utc,
                        'publish_time_utc_iso': publish_time_utc_iso,
                        'warnings': warnings
                    }

                except Exception as e:
                    print(f"Error in background upload: {e}")
                    upload_tasks[upload_id]['status'] = 'error'
                    upload_tasks[upload_id]['error'] = str(e)

        thread = threading.Thread(target=run_upload)
        thread.start()

        return jsonify({'upload_id': upload_id})

    except Exception as e:
        print(f"Error in process_upload_youtube_from_local: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/upload-progress/<upload_id>')
@admin_required
def upload_progress(upload_id):
    task = upload_tasks.get(upload_id)
    if not task:
        return jsonify({'error': 'Unknown upload ID'}), 404

    response = {
        'progress': task['progress'],
        'phase': task.get('phase', 'uploading'),
        'status': task['status']
    }

    if task['status'] == 'complete':
        response['result'] = task['result']
        # Clean up after delivering result
        del upload_tasks[upload_id]
    elif task['status'] == 'error':
        response['error'] = task.get('error', 'Unknown error')
        del upload_tasks[upload_id]

    return jsonify(response)

@app.route('/process-upload-youtube-from-drive', methods=['POST'])
@admin_required
def process_upload_youtube_from_drive():
    try:
        if not utils.channel.is_authenticated():
            return redirect(url_for('authenticate'))
        
        file_id = session.get('file_id')
        if not file_id:
            return "Error: No file ID available.", 400
        
        title = request.form['title']
        description = request.form['description']
        tags = request.form.getlist('tags')
        zone_code = request.form['zone_code']
        sector_code = request.form['sector_code']
        scheduled_time = request.form.get('scheduled_time')
        
        video_stream = utils.drive.getVideoStream(file_id)
        print("video stream from Drive ready")
        
        response, publish_time, error, _warnings = channel_uploader.process_channel_upload(
            title=title,
            description=description,
            tags=tags,
            scheduled_time=scheduled_time,
            zone_code=zone_code,
            sector_code=sector_code,
            video_stream=video_stream
        )
        
        if error:
            return jsonify({'success': False, 'error': error}), 500

        return channel_uploader.generate_success_page(response['id'], title, publish_time)

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/login', methods=['GET'])
@limiter.limit("10 per minute")
def login():
    caller_url = request.args.get('caller_url', None)
    if caller_url:
        parsed_caller = urlparse(caller_url)
        if parsed_caller.netloc in ('', request.host):
            local_path = parsed_caller.path + ('?' + parsed_caller.query if parsed_caller.query else '')
            session['nextUrl'] = safe_local_path(local_path, '/settings/profile')
    return render_template('login.html')


@app.route('/signup', methods=['GET'])
@limiter.limit("10 per minute")
def signup():
    return render_template('signup.html')


@app.route('/logout', methods=['POST'])
@limiter.limit("10 per minute")
def logout():
    session.clear()
    return jsonify({"message": "Session cleared on server."}), 200


@app.route('/verify-token', methods=['POST'])
@limiter.limit("10 per minute")
def verify_token():
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        return jsonify({'error': 'Authorization token is missing or invalid.'}), 401
    id_token = auth_header.split(' ')[1]

    try:
        uid = utils.MadBoulderDatabase.getUserUid(id_token)
        session['uid'] = uid
        session['is_admin'] = utils.MadBoulderDatabase.checkAdminPrivileges(uid)

        return jsonify({"message": "Token verified", "uid": uid}), 200
    except Exception as e:
        print(f"Error verifying token: {e}")
        return jsonify({"error": str(e)}), 401
    
    
# Newsletter switch of the account page: always the email of the signed-in user, never one
# sent by the browser.
@app.route('/register-subscriber', methods=['POST'])
@limiter.limit("10 per hour")
@login_required
def register_subscriber():
    try:
        register_new_subscriber(utils.MadBoulderDatabase.getUserEmail(session['uid']))
        return jsonify({"message": "New Subscriber registered successfully"}), 200
    except Exception as e:
        print(f"Registration failed: {str(e)}")
        return jsonify({"error": "Internal server error occurred"}), 500


def register_new_subscriber(email):
    print("register_new_subscriber")
    subscriber_exists = False
    try:
        existing_subscriber = mailerlite.subscribers.get(email)
        if existing_subscriber.get('data') or ('message' not in existing_subscriber):
            subscriber_exists = True
    except Exception as e:
        print(f"Error checking for existing subscriber: {str(e)}")

    if not subscriber_exists:
        mailerlite.subscribers.create(email=email)


@app.route('/reset-next-url')
def reset_next_url():
    session.pop('nextUrl', None)
    return ('', 204)


@app.route('/check-profile-completion', methods=['POST'])
@login_required
def check_profile_completion():
    try:
        user_uid = session.get('uid')
        userEmail = utils.MadBoulderDatabase.getUserEmail(user_uid)

        try:
            existing_subscriber = mailerlite.subscribers.get(userEmail)
            is_in_database = bool(existing_subscriber and existing_subscriber.get('data'))
        except Exception as e:
            print(f"Error fetching subscriber information: {str(e)}")
            is_in_database = False

        user_details = utils.MadBoulderDatabase.getUserData(user_uid)

        required_fields = ['contributor_status'] 
        is_complete = user_details and all(field in user_details for field in required_fields) and is_in_database
        return jsonify({'isComplete': is_complete}), 200
    except Exception as e:
        print(f"Error checking profile completion: {str(e)}")
        return jsonify({'error': 'Could not check profile completion'}), 500


@app.route('/complete-profile', methods=['GET'])
@login_required
def complete_profile():
    return render_template('complete-profile.html')


@app.route('/settings/profile', methods=['GET', 'POST'])
@login_required
def settings_profile():
    user_uid = session.get('uid')
    user_data = utils.MadBoulderDatabase.getUserData(user_uid)

    return render_template('settings/settings-profile.html', user_data=user_data)


@app.route('/settings/account', methods=['GET', 'POST'])
@login_required
def settings_account():
    user_uid = session.get('uid')
    user_data = utils.MadBoulderDatabase.getUserBasicData(user_uid)

    return render_template('settings/settings-account.html', user_data=user_data)


@app.route('/settings/my-videos', methods=['GET'])
@login_required
def settings_my_videos():
    user_uid = session.get('uid')
    user_data = utils.MadBoulderDatabase.getUserData(user_uid)

    climber_id = user_data.get('climber_id')
    if(climber_id):
        url = "/contributors/" + slugify(climber_id)
        return redirect(url)
    else:
        print("Error loading my videos: No climber_id found")
        return redirect("/settings/profile")
    
    
@app.route('/settings/stats', methods=['GET'])
@login_required
def settings_stats():
    user_uid = session.get('uid')
    user_data = utils.MadBoulderDatabase.getUserData(user_uid)
    # without a contributor name there are no stats: the page says how to get them
    user_stats = utils.MadBoulderDatabase.getUserStats(user_uid) if user_data.get('climber_id') else {}
    return render_template("settings/settings-stats.html", user_data=user_stats)


@app.route('/settings/projects', methods=['GET'])
@login_required
def settings_projects():
    projects = utils.MadBoulderDatabase.getProjects(session.get('uid'))
    return render_template("settings/settings-projects.html", projects=projects)


@app.route('/settings/comments', methods=['GET'])
@login_required
def settings_comments():
    comments = utils.MadBoulderDatabase.getUserComments(session.get('uid'))
    return render_template("settings/settings-comments.html", comments=comments)


@app.route('/settings/ratings', methods=['GET'])
@login_required
def settings_ratings():
    ratings = utils.MadBoulderDatabase.getUserRatings(session.get('uid'))
    return render_template("settings/settings-ratings.html", ratings=ratings)


@app.route('/settings/admin/users', methods=['GET'])
@admin_required
def settings_admin_users():
    users_list, admins_list = utils.MadBoulderDatabase.getAllUsers()
    contributors = get_climber_names()
    return render_template('settings/settings-admin-users.html', users_list=users_list, contributors=contributors)


@app.route('/settings/admin/admins', methods=['GET'])
@admin_required
def settings_admin_admins():
    users_list, admins_list = utils.MadBoulderDatabase.getAllUsers()
    return render_template('settings/settings-admin-admins.html', users_list=users_list, admins_list=admins_list)


@app.route('/settings/admin/urls', methods=['GET'])
@admin_required
def settings_admin_urls():
    print("settings_admin_urls")
    urlMappings = utils.MadBoulderDatabase.getUrlMappings()
    return render_template('settings/settings-admin-urls.html', urlMappings=urlMappings)


@app.route('/settings/admin/missing-areas', methods=['GET'])
@admin_required
def settings_admin_missing_areas():
    print("settings_admin_missing_areas")
    sortedMissingAreasCount = utils.helpers.getMissingAreasCount()
    return render_template('settings/settings-admin-missing-areas.html', sortedMissingAreasCount=sortedMissingAreasCount)


@app.route('/settings/admin/missing-searches', methods=['GET'])
@admin_required
def settings_admin_missing_searches():
    return render_template('settings/settings-admin-missing-searches.html',
                           searches=utils.search_misses.get_all())


@app.route('/settings/admin/comments', methods=['GET'])
@admin_required
def settings_admin_comments():
    print("settings_admin_comments")
    comments = utils.MadBoulderDatabase.getAllComments()
    return render_template('settings/settings-admin-comments.html', comments=comments)


@app.route('/settings/admin/ratings', methods=['GET'])
@admin_required
def settings_admin_ratings():
    print("settings_admin_ratings")
    ratings = utils.MadBoulderDatabase.getAllRatingsStats()
    return render_template('settings/settings-admin-ratings.html', ratings=ratings)


@app.route('/update-slug', methods=['POST'])
@admin_required
def update_slug():
    print(request)
    data = request.get_json()
    print(data)
    oldSlug = data.get('oldSlug')
    newSlug = data.get('newSlug')
    
    try:
        utils.MadBoulderDatabase.addSlug(oldSlug, newSlug)
        return jsonify({'status': 'success', 'message': 'Slug updated successfully.'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/delete-slug', methods=['POST'])
@admin_required
def delete_slug():
    data = request.get_json()
    oldSlug = data.get('oldSlug')
    
    utils.MadBoulderDatabase.deleteSlug(oldSlug)
    return jsonify({'status': 'success', 'message': 'Slug deleted successfully'})


@app.route('/set-admin-claim/<userid>', methods=['POST'])
@admin_required
def add_admin_privileges(userid):
    try:
        utils.MadBoulderDatabase.updateUserAdminRole(userid, True)
        _admin_checks.pop(userid, None)
        return jsonify({'status': 'success', 'message': 'Admin privileges added successfully.'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/revoke-admin-claim/<userid>', methods=['POST'])
@admin_required
def revoke_admin_privileges(userid):
    try:
        utils.MadBoulderDatabase.updateUserAdminRole(userid, False)
        _admin_checks.pop(userid, None)
        return jsonify({'status': 'success', 'message': 'Admin privileges revoked successfully.'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/update_user', methods=['POST'])
@login_required
def update_user():
    if request.is_json:
        data = request.get_json()
    else:
        data = request.form

    user_uid = session.get('uid')
    try:
        if 'displayName' in data:
            utils.MadBoulderDatabase.updateUserDisplayName(user_uid, data['displayName'])

    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

    if request.is_json:
        return jsonify({'status': 'success', 'message': 'User updated successfully'})


@app.route('/update_user_details', methods=['POST'])
@login_required
def update_user_details():
    if request.is_json:
        data = request.get_json()
    else:
        data = request.form

    if 'contributor_status' in data and data['contributor_status'] != 'approved':        
        user_uid = session.get('uid')
        utils.MadBoulderDatabase.updateUserContributorStatus(user_uid, data['contributor_status'])
        if data['contributor_status'] == 'pending':
            userEmail = utils.MadBoulderDatabase.getUserEmail(user_uid)
            mail.sendPendingContributor(userEmail)

    if request.is_json:
        return jsonify({'status': 'success', 'message': 'User updated successfully'})


@app.route('/update_user_details_protected', methods=['POST'])
@admin_required
def update_user_details_protected():
    if request.is_json:
        data = request.get_json()
    else:
        data = request.form

    uid = data.get('uid')

    if 'contributor_status' in data:
        utils.MadBoulderDatabase.updateUserContributorStatus(uid, data['contributor_status'])

    if 'climber_id' in data:
        utils.MadBoulderDatabase.updateUserClimberId(uid, data['climber_id'])

    if data['contributor_status'] == 'approved':
        if 'climber_id' in data:
            climber_id = data['climber_id']
            userEmail = utils.MadBoulderDatabase.getUserEmail(uid)
            mail.sendContributorApproved(userEmail, climber_id)

    if request.is_json:
        return jsonify({'status': 'success', 'message': 'User updated successfully'})
    

@app.route('/complete-profile-info', methods=['POST'])
@login_required
def complete_profile_info():
    if request.is_json:
        data = request.get_json()
    else:
        data = request.form
        
    user_uid = session.get('uid')
    data = request.get_json()
    name = data.get('name', '')
    isContributor = data.get('isContributor', False)
    wantsNewsletter = data.get('wantsNewsletter', False)

    try:
        utils.MadBoulderDatabase.updateUserDisplayName(user_uid, name)

        if isContributor:
            utils.MadBoulderDatabase.updateUserContributorStatus(user_uid, "pending")

            userEmail = utils.MadBoulderDatabase.getUserEmail(user_uid)
            mail.sendPendingContributor(userEmail)
        else:
            utils.MadBoulderDatabase.updateUserContributorStatus(user_uid, "non contributor")

        if wantsNewsletter:
            userEmail = utils.MadBoulderDatabase.getUserEmail(user_uid)
            register_new_subscriber(userEmail)

        return jsonify({'message': 'Profile updated successfully'}), 200
    except Exception as e:
        print(e)
        return jsonify({'error': 'Failed to update profile'}), 500
    
    
@app.route('/submit-rating', methods=['POST'])
@login_required
def submit_rating():
    print("submit_rating")
    try:
        user_uid = session.get('uid')  # Get user ID from session

        data = request.get_json()
        problem_id = data.get('problem_id')
        rating = data.get('rating')

        if not problem_id or rating is None:
            return jsonify({'status': 'error', 'message': 'Missing problem ID or rating'}), 400
        
        if not (0 <= rating <= 5):
            return jsonify({'status': 'error', 'message': 'Rating must be a number between 0 and 5'}), 400

        utils.MadBoulderDatabase.submitRating(problem_id, user_uid, rating)

        return jsonify({"status": "success", "message": "Rating submitted"}), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route('/delete-rating', methods=['POST'])
@login_required
def delete_rating():
    user_uid = session.get('uid')
    data = request.get_json()
    problem_id = data.get('problem_id')

    if not problem_id or not user_uid:
        return jsonify({'status': 'error', 'message': 'Missing problem ID or user ID'}), 400

    utils.MadBoulderDatabase.deleteRating(problem_id, user_uid)
    return jsonify({'status': 'success', 'message': 'Rating deleted successfully'}), 200


@app.route('/delete-rating-admin', methods=['POST'])
@admin_required
def delete_rating_admin():
    data = request.get_json()
    problem_id = data.get('problem_id')
    user_id = data.get('user_id')

    if not problem_id or not user_id:
        return jsonify({'status': 'error', 'message': 'Missing problem ID or user ID'}), 400

    utils.MadBoulderDatabase.deleteRating(problem_id, user_id)
    return jsonify({'status': 'success', 'message': 'Rating deleted successfully'}), 200
    
    
MAX_COMMENT_LENGTH = 6000  # maxlength of the comment box in problem_template.html


@app.route('/submit-comment', methods=['POST'])
@limiter.limit("20 per hour")
@login_required
def submit_comment():
    try:
        user_uid = session.get('uid')  # Get user ID from session

        data = request.get_json()
        problem_id = data.get('problem_id')
        comment = data.get('comment')

        if not problem_id or not comment:
            return jsonify({'status': 'error', 'message': 'Missing problem ID or comment text'}), 400
        if not isinstance(comment, str) or len(comment) > MAX_COMMENT_LENGTH:
            return jsonify({'status': 'error', 'message': 'Comment too long'}), 400
        if not utils.MadBoulderDatabase.problemExists(problem_id):
            return jsonify({'status': 'error', 'message': 'Problem not found'}), 404

        new_comment_id = utils.MadBoulderDatabase.submitComment(problem_id, user_uid, comment)
        if not new_comment_id:
            return jsonify({"status": "error", "message": "Comment could not be saved"}), 500
        return jsonify({"status": "success", 'comment_id': new_comment_id, "message": "Comment submitted"}), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    

@app.route('/delete-comment', methods=['POST'])
@login_required
def delete_comment():
    data = request.get_json()
    user_uid = session.get('uid')
    problem_id = data.get('problem_id')
    comment_id = data.get('comment_id')

    if not user_uid or not problem_id or not comment_id:
        return jsonify({'status': 'error', 'message': 'Missing data'}), 400

    utils.MadBoulderDatabase.deleteComment(problem_id, user_uid, comment_id)
    return jsonify({'status': 'success', 'message': 'Comment deleted successfully'}), 200
    

@app.route('/delete-comment-admin', methods=['POST'])
@admin_required
def delete_comment_admin():
    data = request.get_json()
    problem_id = data.get('problem_id')
    comment_id = data.get('comment_id')
    user_id = data.get('user_id')

    if not user_id or not problem_id or not comment_id:
        return jsonify({'status': 'error', 'message': 'Missing data'}), 400

    utils.MadBoulderDatabase.deleteComment(problem_id, user_id, comment_id)
    return jsonify({'status': 'success', 'message': 'Comment deleted successfully'}), 200
    
    
@app.route('/check-subscription-status', methods=['POST'])
@login_required
def check_subscription_status():
    user_uid = session.get('uid')

    try:
        userEmail = utils.MadBoulderDatabase.getUserEmail(user_uid)
        subscriber = mailerlite.subscribers.get(userEmail)
        subscriber_data = subscriber.get('data', {})
        if subscriber_data.get('status') == 'active':
            return jsonify({"subscribed": True}), 200
        else:
            return jsonify({"subscribed": False}), 200
    except Exception as e:
        print(f"Error checking subscription status: {str(e)}")
        return jsonify({"error": "Internal server error occurred"}), 500


@app.route('/unsubscribe', methods=['POST'])
@login_required
def unsubscribe():
    print("unsubscribe")
    try:
        # the signed-in user's email, never one sent by the browser
        unsubscribed = remove_subscriber(utils.MadBoulderDatabase.getUserEmail(session['uid']))
        if unsubscribed:
            return jsonify({"message": "Successfully unsubscribed from newsletter"}), 200
        else:
            return jsonify({"message": "Email not found in subscription list"}), 200
    except Exception as e:
        print(f"Unsubscribe failed: {str(e)}")
        return jsonify({"error": "Internal server error occurred"}), 500


def remove_subscriber(email):
    subscriber = mailerlite.subscribers.get(email)
    if subscriber:
        subscriber_data = subscriber.get('data', {})
        if subscriber_data:
            mailerlite.subscribers.delete(int(subscriber_data.get('id')))
        return True
    return False


@app.route('/delete_account', methods=['POST'])
@login_required
def delete_account():
    user_uid = session.get('uid')
    try:
        data = request.get_json()
        unsubscribe_newsletter = data.get('unsubscribeNewsletter', True)
        if unsubscribe_newsletter:
            userEmail = utils.MadBoulderDatabase.getUserEmail(user_uid)
            remove_subscriber(userEmail)

        utils.MadBoulderDatabase.removeUser(user_uid)
        session.clear()

        return jsonify({'status': 'success', 'message': 'Your account has been successfully deleted.'})
    except Exception as e:
        print(e)
        return jsonify({'status': 'error', 'message': 'Failed to delete account.'}), 500


@app.route('/remove_user/<userId>', methods=['POST'])
@admin_required
def remove_user(userId):
    try:
        userEmail = utils.MadBoulderDatabase.getUserEmail(userId)
        remove_subscriber(userEmail)
        utils.MadBoulderDatabase.removeUser(userId)

        return jsonify({"success": True}), 200
    except Exception as e:
        print(f"Error removing user: {e}")
        return jsonify({"error": "Failed to remove user"}), 500
    

@app.route('/add-problem-to-projects', methods=['POST'])
@login_required
def add_problem_to_projects():
    user_uid = session.get('uid')
    data = request.get_json()
    try:
        problem_id = request.json.get('problem_id')
        if not problem_id:
            raise ValueError('No problem ID provided')
        
        utils.MadBoulderDatabase.addProject(user_uid, problem_id)
        return jsonify({'status': 'success', 'message': 'Problem added to Projects'}), 200
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/remove-problem-from-projects', methods=['POST'])
@login_required
def remove_problem_from_projects():
    user_uid = session.get('uid')
    data = request.get_json()
    problem_id = data.get('problem_id')

    try:
        if not problem_id:
            raise ValueError('No problem ID provided')
        
        utils.MadBoulderDatabase.deleteProject(user_uid, problem_id)
        return jsonify({'status': 'success', 'message': 'Problem removed from Projects'}), 200
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/add-area')
@app.route('/edit-area/<string:areaCode>')
@app.route('/area-editor', methods=['GET'])
@admin_required
def area_editor(areaCode=None):
    rockTypeMapping = utils.zone_helpers.getRockTypeList()
    countries = utils.MadBoulderDatabase.getCountriesData()
    if areaCode:
        area = utils.MadBoulderDatabase.getAreaData(areaCode)
        print(area)
        action = "Edit"
    else:
        area = {}
        action = "Create"
    return render_template('area-editor.html', rockTypes=rockTypeMapping, countries=countries, area=area, action=action,
                           text_languages=[(code, Locale(code).english_name) for code in utils.languages.STORED_LANGUAGES],
                           outdated=utils.languages.outdated_overviews(area))


@app.route('/submit-area', methods=['POST'])
@admin_required
def submit_area():
    print("submit_area")
    try:
        data = request.get_json()
        print(data)
        areaName = utils.helpers.normalizeZoneName(data['name'])
        areaCode = slugify(areaName)
        overview = [data['overview'].get(code, '') for code in utils.languages.STORED_LANGUAGES]
        areaData = {
            "name": areaName,
            "zone_code": areaCode,
            "country": data['countryCode'],
            "state": data.get('stateCode', ''),
            "latitude": data['latitude'],
            "longitude": data['longitude'],
            "altitude": data['altitude'],
            "zoom": data['zoom'],
            "rock_type": data['rock_type'],
            "overview": overview,
            "overview_sources": utils.languages.overview_sources(
                utils.database.getValue(f'area_data/{areaCode}'), overview, data.get('reviewed', [])),
            "parkings": json.loads(data['parkings']),
            "links": json.loads(data['links']),
            "guides": json.loads(data['guides'])
        }
        print(areaData)
        utils.MadBoulderDatabase.addArea(areaCode, areaData)
        return jsonify({"status": "success", "message": "Area added successfully!"}), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 400


@app.route('/fetch-altitude')
@admin_required
def fetch_altitude():
    latitude = request.args.get('latitude')
    longitude = request.args.get('longitude')

    # Primary: Open-Meteo (free, no API key, global coverage)
    try:
        url = f"https://api.open-meteo.com/v1/elevation?latitude={latitude}&longitude={longitude}"
        response = requests.get(url, timeout=5)
        if response.status_code == 200:
            data = response.json()
            if 'elevation' in data and len(data['elevation']) > 0:
                return jsonify({'results': [{'elevation': data['elevation'][0]}]})
    except requests.RequestException:
        pass

    # Fallback: Open Elevation (free, global coverage)
    try:
        url = f"https://api.open-elevation.com/api/v1/lookup?locations={latitude},{longitude}"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if 'results' in data and len(data['results']) > 0:
                return jsonify({'results': [{'elevation': data['results'][0]['elevation']}]})
    except requests.RequestException:
        pass

    return jsonify({'error': 'Failed to fetch elevation data'}), 502
    
    
@app.route('/guidebooks')
def guidebooks():
    areas_data = get_zone_data()
    countries_data = get_country_data()
    language = get_locale()
    guides_map = {}  # key: (name, link) -> guide dict with areas list
    for area_code, area in areas_data.items():
        for guide in area.get('guides', []):
            if guide.get('link'):
                link = guide['link']
                link = utils.languages.stored_value(link, language)
                if link:
                    key = (guide.get('name', ''), link)
                    # Resolve country name
                    country_code = area.get('country', '')
                    country_info = countries_data.get(country_code, {})
                    country_name = localized(country_info.get('name')) or country_code.replace('-', ' ').title()
                    area_entry = {
                        'area_name': area.get('name', ''),
                        'area_code': area_code,
                        'country_code': country_code,
                        'country_name': country_name,
                    }
                    if key in guides_map:
                        guides_map[key]['areas'].append(area_entry)
                    else:
                        # Extract provider from link
                        provider = 'Other'
                        if 'amazon' in link or 'amzn' in link:
                            provider = 'Amazon'
                        elif 'desnivel' in link:
                            provider = 'Desnivel'
                        elif 'barrabes' in link:
                            provider = 'Barrabés'
                        elif 'rockfax' in link:
                            provider = 'Rockfax'
                        elif 'vertical-life' in link or 'verticallife' in link:
                            provider = 'Vertical Life'
                        elif '27crags' in link:
                            provider = '27 Crags'
                        guides_map[key] = {
                            'name': guide.get('name', ''),
                            'link': link,
                            'thumbnail': guide.get('thumbnail', ''),
                            'provider': provider,
                            'affiliate': utils.helpers.is_affiliate_link(link),
                            'areas': [area_entry],
                        }
    all_guides = list(guides_map.values())
    # Sort by first area name
    all_guides.sort(key=lambda g: g['areas'][0]['area_name'])
    # Collect unique providers for filter
    providers = sorted(set(g['provider'] for g in all_guides))
    return render_template('guidebooks.html', guides=all_guides, providers=providers)


@app.route('/get-countries')
def get_countries():
    countries = utils.MadBoulderDatabase.getCountriesData()
    return jsonify(countries=countries)


@app.route('/add-country', methods=['POST'])
@admin_required
def add_country():
    try:
        data = request.get_json()
        countryReducedCode = data['reduced_code'].lower()
        countryCode = slugify(data['name'][0])

        # A country that already exists keeps the rest of its data: its regions are inside
        existingCountryData = utils.database.getValue(f'country_data/{countryCode}') or {}
        countryData = {
            **existingCountryData,
            'name': data['name'],
            'overview': data['overview'],
            'overview_sources': utils.languages.overview_sources(existingCountryData, data['overview']),
            'reduced_code': countryReducedCode
        }

        utils.MadBoulderDatabase.updateCountry(countryCode, countryData)
        return jsonify({'status': 'success', 'message': 'Country added successfully'}), 200
    except Exception as e:
        print(f"An error occurred: {str(e)}")
        return jsonify({'status': 'error', 'message': 'Failed to add country'}), 500
    


@app.route('/add-state', methods=['POST'])
@admin_required
def add_state():
    try:
        data = request.get_json()
        countryCode = data['country']
        stateCode = data.get('state_code') or slugify(data['name'][0])

        existingStateData = utils.MadBoulderDatabase.getStateData(countryCode, stateCode) or {}

        stateData = dict(existingStateData)
        if 'name' in data and data['name']:
            stateData['name'] = data['name']
        # The form sends empty texts when they are not filled in: they do not erase the ones of a region
        if any(data.get('overview') or []):
            stateData['overview'] = data['overview']
            stateData['overview_sources'] = utils.languages.overview_sources(existingStateData, data['overview'])

        utils.MadBoulderDatabase.updateState(countryCode, stateCode, stateData)
        return jsonify({'status': 'success', 'message': 'State added/updated successfully'}), 200
    except Exception as e:
        print(f"An error occurred: {str(e)}")
        return jsonify({'status': 'error', 'message': 'Failed to add/update state'}), 500
    
@app.route("/proxy/metadata")
@admin_required
def proxy_metadata():
    raw_url = request.args.get("url")
    if not raw_url:
        return jsonify({"error": "Missing URL"}), 400

    url = unquote(raw_url)

    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
        }
        res = requests.get(url, headers=headers, timeout=5)
        res.raise_for_status()

        soup = BeautifulSoup(res.text, 'html.parser')

        # Extract title
        title = soup.title.string.strip() if soup.title and soup.title.string else ""

        # Extract image from og:image
        image = ""
        og_image = soup.find("meta", property="og:image")
        if og_image and og_image.get("content"):
            image = og_image["content"]

        return jsonify({
            "title": title,
            "image": image
        })

    except Exception as e:
        return jsonify({"error": f"Failed to fetch metadata: {str(e)}"}), 500


@app.route('/<string:sitemap_name>.xml')
def sitemap_file(sitemap_name):
    sitemap_filename = os.path.join(app.root_path, f'{sitemap_name}.xml')
    if not re.fullmatch(r'sitemap(-\w+)*', sitemap_name) or not os.path.isfile(sitemap_filename):
        abort(404)
    return send_file(sitemap_filename, mimetype='application/xml')


@app.route('/countries.json')
def countries_json():
    file_path = os.path.join(app.root_path, 'data') + '/' + 'countries.json'
    return send_file(file_path)
    

@app.route('/random', methods=['GET', 'POST'])
def random_zone():
    if request.method == 'GET':
        zones = next(os.walk('data/zones/'))[1]
        all_zones = ['zones/' + area for area in zones]
        return render_template(random.choice(all_zones) + EXTENSION)


# Only the channel's videos are cached (one YouTube API call an hour), not the page: the page is
# drawn per request, in the visitor's language and with their session (menu, account).
@cache.cached(timeout=3600, key_prefix='latest_channel_videos')
def get_latest_channel_videos():
    return utils.helpers.getLastVideosFromChannel()


@app.route('/latest-news-and-videos')
@limiter.limit("30 per minute")
def render_latest():
    return render_template('latest-news-and-videos.html', video_urls=get_latest_channel_videos())


@app.route('/weather-forecast-comparator')
@app.route('/bouldercast')#deprecated
@app.route('/weather-comparator')
@app.route('/weather-forecast-comparison-tool')
def show_weather_forecast_comparator():
    zones=get_zone_data()
    default_zones_param = request.args.get('defaultZones', '')
    if default_zones_param == '':
        default_zones_param = request.args.get('default', '')

    default_zones = default_zones_param.split(',') if default_zones_param else []
    
    language = utils.languages.get(get_locale())
    return render_template(language.folder + language.weather_slug + EXTENSION, zones=zones, default_zones=default_zones)


@app.route('/element/weather-widget.html', methods=['GET'])
def weather_widget_html():
    lat = request.args.get('lat', default='', type=str)
    lng = request.args.get('lng', default='', type=str)
    zone = request.args.get('zone', default='', type=str)
    zone_code = request.args.get('zone_code', default='', type=str)
    uniqueId = request.args.get('uniqueId', default='', type=str)
    current_lang = request.args.get('current_lang', default='', type=str)

    return render_template('elements/weather-widget.html', lat=lat, lng=lng, zone=zone, zone_code=zone_code, uniqueId=uniqueId, current_lang=current_lang)


@app.route('/element/weather-widget')
def weather_widget():
    file_path = os.path.join(app.root_path, 'templates/elements/weather-widget.html')
    return send_file(file_path)


@app.route('/bouldering-areas-map')
@app.route('/map')
def render_map():
    return render_template('bouldering-areas-map.html')


@app.route('/submit-support-form', methods=['POST'])
def submit_form():
    print("submit_form")
    recaptcha_token = request.form['g-recaptcha-response']
    project_id = 'madboulder'
    recaptcha_site_key = '6LcVBLIpAAAAAJZUryjl1eqk9x_QhBmOGoIpVSGa'
    recaptcha_action = 'submit_support_form'
    
    assessment = create_assessment(project_id, recaptcha_site_key, recaptcha_token, recaptcha_action)
    if assessment:
        try:
            mail.sendFeedback(request.form['name'], request.form['email'], request.form['feedback'])
            return render_template('thanks-for-joining.html')
        except Exception as e:
            print(str(e)) 
            abort(500, 'Internal Server Error') 

     
def create_assessment(
    project_id: str, recaptcha_key: str, token: str, recaptcha_action: str
):
    """Create an assessment to analyze the risk of a UI action.
    Args:
        project_id: Your Google Cloud Project ID.
        recaptcha_key: The reCAPTCHA key associated with the site/app
        token: The generated token obtained from the client.
        recaptcha_action: Action name corresponding to the token.
    """

    from google.cloud import recaptchaenterprise_v1

    # Set the properties of the event to be tracked.
    event = recaptchaenterprise_v1.Event()
    event.site_key = recaptcha_key
    event.token = token

    assessment = recaptchaenterprise_v1.Assessment()
    assessment.event = event

    project_name = f"projects/{project_id}"

    # Build the assessment request.
    request = recaptchaenterprise_v1.CreateAssessmentRequest()
    request.assessment = assessment
    request.parent = project_name

    response = get_recaptcha_client().create_assessment(request)

    if not response.token_properties.valid:
        print(
            "The CreateAssessment call failed because the token was "
            + "invalid for the following reasons: "
            + str(response.token_properties.invalid_reason)
        )
        abort(400, 'The reCAPTCHA token was invalid.')

    if recaptcha_action and response.token_properties.action != recaptcha_action:
        print("The action attribute did not match the expected action.")
        abort(400, 'The reCAPTCHA action did not match the expected action.')

    score = response.risk_analysis.score
    print(f"The reCAPTCHA score for this token is: {score}")

    threshold_score = 0.5
    if score < threshold_score:
        print("The reCAPTCHA score was below the threshold for trustworthiness.")
        abort(400, 'The reCAPTCHA score indicated the submission was not trustworthy.')

    return response


def get_site_counts():
    """(areas, contributors, videos), kept for an hour, or None if they cannot be read now."""
    counts = cache.get('site_counts')
    if counts is None:
        reads = [utils.page_reads.start(read) for read in (
            utils.MadBoulderDatabase.getAreasCount,
            utils.MadBoulderDatabase.getContributorsCount,
            utils.MadBoulderDatabase.getVideoCount)]
        until = utils.page_reads.deadline()
        try:
            counts = tuple(utils.page_reads.result(read, until) for read in reads)
        except utils.page_reads.Unavailable:
            return None
        cache.set('site_counts', counts, timeout=3600)
    return counts


@app.route('/about-us', methods=['GET'])
def render_about_us():
    counts = get_site_counts() or ('–', '–', '–')
    stats_list = [{'text': text, 'data': count} for text, count in
                  zip((_('Zones'), _('Contributors'), _('Videos')), counts)]
    return render_template('about-us.html', stats_list=stats_list)
    
    
@app.route('/collaborate', methods=['GET'])
def render_collaborate():
    stats = {
        'areas': utils.MadBoulderDatabase.getAreasCount(),
        'videos': utils.MadBoulderDatabase.getVideoCount(),
    }
    return render_template('collaborate.html', stats=stats)


@app.route('/collaborate', methods=['POST'])
@limiter.limit("5 per hour")
def send_collaboration():
    form = request.form
    # 'website' is hidden: only bots fill it. They get the same answer, but nothing is sent.
    if not form.get('website'):
        name, email = form.get('name', '').strip(), form.get('email', '').strip()
        organization, message = form.get('organization', '').strip(), form.get('message', '').strip()
        if not (name and email and organization and message):
            abort(400)
        try:
            mail.sendFeedback(name[:100], email[:200], f'[Collaboration: {organization[:100]}] {message[:3000]}')
        except Exception as e:
            print("An error occurred:", e)
            abort(500)
    return render_template('thanks-for-joining.html')


RESUME_EXTENSIONS = {'pdf', 'doc', 'docx'}  # the ones the form of /about-us accepts
MAX_RESUME_BYTES = 10 * 1024 * 1024


@app.route('/join-us', methods=['GET', 'POST'])
@app.route('/join_us', methods=['GET', 'POST'])
@limiter.limit("5 per hour", methods=['POST'])
def join_us():
    # The form now lives in /about-us#join-us: GET is a permanent redirect,
    # POST (form submission) is still handled here.
    if request.method == 'GET':
        return redirect('/about-us#join-us', code=301)
    if request.method == 'POST':
        resume = request.files.get('resume')
        if not resume or file_extension(resume.filename) not in RESUME_EXTENSIONS:
            abort(400)
        if (request.content_length or 0) > MAX_RESUME_BYTES:
            abort(413)
        try:
            mail.sendjoinUs(request.form['name'],
                            request.form['email'],
                            request.form['message'],
                            resume)
            return render_template('thanks-for-joining.html')
        except Exception as e:
            print("An error occurred:", e)
            abort(404)


@app.route('/madboulder-terms-of-use-and-conditions')
def terms_conditions():
    return render_template('policy/madboulder-terms-of-use-and-conditions.html')
    
@app.route('/madboulder-privacy-policy')
def privacy_policy():
    return render_template('policy/madboulder-privacy-policy.html')
    
@app.route('/madboulder-cookie-policy')
def cookies():
    return render_template('policy/madboulder-cookie-policy.html')


@app.route('/subscribe')
def subscribe():
    return render_template('subscribe.html')


@app.route('/subscription-confirmed')
def subscription_confirmed():
    return render_template('subscription-confirmed.html')
    

@app.route('/statistics')
def statistics_legacy():
    return redirect('/about-us', code=301)


@cache.cached(
    timeout=_get_seconds_to_next_time(hour=11, minute=10, second=00),
    key_prefix='mad_statistics'
)
def statistics_charts():
    # imported here: bokeh, pandas and numpy take about 60 MB and no other page uses them
    from bokeh.embed import components
    import dashboard
    return components(dashboard.get_dashboard())


# Internal channel statistics dashboard (admins only), not indexed.
@app.route('/admin/statistics')
@admin_required
def statistics():
    from bokeh.resources import INLINE
    # only the charts are cached: the page around them depends on the language
    script, div = statistics_charts()
    # grab the static resources
    js_resources = INLINE.render_js()
    css_resources = INLINE.render_css()
    # render template
    return render_template(
        'dashboard.html',
        plot_script=script,
        plot_div=div,
        js_resources=js_resources,
        css_resources=css_resources,
        last_update=utils.MadBoulderDatabase.getVideoDataDate()
    )


@app.route('/<string:page>')
@app.route('/templates/zones/<string:page>.html')
@app.route('/<string:page>.html')
def render_page(page):
    # The URL without a language is always the English page (the Spanish one is /es/<zone>)
    try:
        return render_template('zones/' + utils.languages.get(get_locale()).folder + slugify(page) + EXTENSION)
    except Exception as e:
        print("An error occurred:", e)
        abort(404)


def problem_page_exists(area, problem_name):
    """Every problem has a generated page, so its file tells whether the slug is a current one."""
    path = safe_join(app.root_path, 'templates', 'problems', area, problem_name + EXTENSION)
    return bool(path) and os.path.isfile(path)


# One generated file per problem serves every language: the language comes from the URL
# (get_locale) and the page picks its texts, links and metadata when it is served.
@app.route('/problems/<string:area>/<string:problem_name>')
@app.route('/problems/<string:area>/<string:problem_name>.html')
def load_problem(area, problem_name):
    print("load problem", area, problem_name)
    reads = utils.page_reads
    try:
        user_uid = session.get('uid')
        # Every read is a round trip to Firebase (~0.2 s) and all of them share one time limit
        until = reads.deadline()
        problemSlug = utils.MadBoulderDatabase.createSlug(area, problem_name)
        if not problem_page_exists(area, problem_name):
            # an old slug, or a problem that does not exist
            problemSlug = reads.result(
                reads.start(utils.MadBoulderDatabase.getProblemSlug, area, problem_name), until)
            if not problemSlug:
                print("Problem not found:", area + '/' + problem_name)
                abort(404)

        activity_read = reads.start(utils.MadBoulderDatabase.getProblemActivity, problemSlug)
        project_read = reads.start(is_problem_in_projects, user_uid, problemSlug) if user_uid else None
        activity, comments, problem_in_projects = {}, [], False
        try:
            activity = reads.result(activity_read, until)
            problem_in_projects = reads.result(project_read, until) if user_uid else False
            comments = with_user_names(activity.get('comments'), until)
        except reads.Unavailable:
            # the video and the rest of the page do not need Firebase
            g.incomplete_page = True
        ratings = summarize_ratings(activity.get('ratings'), user_uid)

        url = "problems/" + problemSlug + ".html"
        return render_template(url, problem_in_projects=problem_in_projects, ratings=ratings, comments=comments)

    except (HTTPException, reads.Unavailable):
        raise
    except Exception as e:
        print("An error occurred loading problem:", e)
        abort(404)


def is_problem_in_projects(user_id, problem_id):
    print("is_problem_in_projects")
    project = utils.MadBoulderDatabase.getProject(user_id, problem_id)
    print(project is not None)
    return project is not None


def summarize_ratings(ratings, user_uid=None):
    if not ratings:
        return {'average_rating': 0, 'total_votes': 0, 'user_rating': None, 'has_rated': False}

    total_rating = sum(float(rating) for rating in ratings.values())
    total_votes = len(ratings)
    average_rating = total_rating / total_votes if total_votes else 0

    user_rating = ratings.get(user_uid) if user_uid in ratings else None
    has_rated = user_uid in ratings

    return {
        'average_rating': average_rating,
        'total_votes': total_votes,
        'user_rating': user_rating,
        'has_rated': has_rated
    }


def with_user_names(comments, until):
    """The comments with the name of their authors, read at the same time (see utils.page_reads)."""
    if not comments:
        return []
    author_reads = {uid: utils.page_reads.start(utils.MadBoulderDatabase.getUserDisplayName, uid)
                    for uid in {comment['user_uid'] for comment in comments.values()}}
    names = {}
    for uid, read in author_reads.items():
        try:
            names[uid] = utils.page_reads.result(read, until)
        except utils.page_reads.Unavailable:
            g.incomplete_page = True
        except Exception as e:
            # a deleted account must not take the problem page down
            print(f"Could not read the author of a comment: {e}")
    return [{'id': key, **comment, 'user_name': names.get(comment['user_uid']) or _('MadBoulder user')}
            for key, comment in comments.items()]


@app.route('/sectors/<string:page>/<string:sector_name>')
@app.route('/templates/sectors/<string:page>/<string:sector_name>.html')
@app.route('/sectors/<string:page>/<string:sector_name>.html')
def load_sector(page, sector_name):
    # one generated file per sector for every language, as the problem pages
    try:
        return render_template(f'sectors/{slugify(page)}/{slugify(sector_name)}.html')
    except Exception as e:
        print("An error occurred:", e)
        abort(404)


@app.route('/boulders/<string:page>/<string:boulder_code>')
@app.route('/templates/boulders/<string:page>/<string:boulder_code>.html')
@app.route('/boulders/<string:page>/<string:boulder_code>.html')
def load_boulder(page, boulder_code):
    try:
        return render_template(f'boulders/{slugify(page)}/{slugify(boulder_code)}.html')
    except Exception as e:
        print("An error occurred:", e)
        abort(404)


# Country and region pages: one file per language (generated from one template).
# English at /countries/<x>, Spanish at /es/countries/<x> (/countries/es/<x> redirects there).
@app.route('/countries/<string:country_name>')
def load_country(country_name):
    try:
        return render_template(f'countries/{utils.languages.get(get_locale()).folder}{slugify(country_name)}.html')
    except Exception as e:
        print("An error occurred:", e)
        abort(404)


@app.route('/states/<string:state_name>')
def load_state(state_name):
    try:
        return render_template(f'states/{utils.languages.get(get_locale()).folder}{slugify(state_name)}.html')
    except Exception as e:
        print("An error occurred:", e)
        abort(404)


@app.route('/contributors/<string:contributor_name>')
@app.route('/templates/contributors/<string:contributor_name>.html')
def load_contributor(contributor_name):
    try:
        name = f'contributors/{slugify(contributor_name)}.html'
        language = utils.languages.get(get_locale())
        # the table of videos is put in afterwards (see utils/page_templates.py)
        return Response(utils.page_templates.with_rows(
            render_template(name), os.path.join(app.root_path, app.template_folder, name),
            language.detail_prefix, language.prefix), mimetype='text/html')
    except Exception as e:
        print("An error occurred:", e)
        abort(404)


# Medals of the contributors: the list, and one page per medal with its ranking
@app.route('/medals')
def load_medals():
    return render_template('medals/index.html')


@app.route('/medals/<string:medal_name>')
def load_medal(medal_name):
    if medal_name not in map(utils.climber_stats.medal_slug, utils.climber_stats.MEDALS):
        abort(404)
    return render_template(f'medals/{medal_name}.html')


# Medals of the areas, the same
@app.route('/area-medals')
def load_area_medals():
    return render_template('area-medals/index.html')


@app.route('/area-medals/<string:medal>')
def load_area_medal(medal):
    if medal not in utils.zone_stats.MEDALS:
        abort(404)
    return render_template(f'area-medals/{medal}.html')


# the only expression in the maps, written by utils/js_helpers.py
MAP_OPEN_IN = b'{{ _("Open in") }}'


# this route is used for rendering maps inside an iframe
@app.route('/maps/<string:area>')
@app.route('/maps/<string:area>.html')
@app.route('/templates/maps/<string:area>.html')
@limiter.limit("30 per minute")
def render_area(area):
    # The maps are static HTML of up to 6 MB with one text to translate. They are not rendered with
    # Jinja: compiling the largest one takes about 90 MB, and it keeps the result in memory.
    path = safe_join(app.root_path, 'templates', 'maps', area + EXTENSION)
    if path is None or not os.path.isfile(path):
        abort(404)
    with open(path, 'rb') as file:
        html = file.read()
    html = html.replace(MAP_OPEN_IN, str(escape(_("Open in"))).encode('utf-8'))
    return Response(html, mimetype='text/html')


@app.route('/download/<string:path>/<string:filename>')
def download_file(path=None, filename=None):
    guide = utils.pdf_guides.PDF_GUIDES.get(path)
    if guide and guide['file'] == filename:
        # the guide has its own page now
        return permanent_redirect(utils.pdf_guides.page_path(path, guide['default_lang']))
    try:
        download_path = os.path.join(app.root_path, 'data/zones/' + path) + '/' + filename
        return send_file(download_path, as_attachment=False)
    except Exception as e:
        print("An error occurred:", e)
        abort(404)


# Page to read or download one of the free PDF guides (utils/pdf_guides.py), and its file
@app.route('/guides/<string:zone_code>')
def pdf_guide(zone_code):
    guide = utils.pdf_guides.PDF_GUIDES.get(zone_code)
    areas = get_zone_data() if guide else {}
    area = areas.get(zone_code)
    language = get_locale()
    if not area or language not in guide['summary']:
        abort(404)
    country = get_country_data().get(area.get('country', ''), {})
    free, paid = utils.pdf_guides.related_guides(zone_code, areas, language, utils.helpers.is_affiliate_link)
    file_path = os.path.join(app.root_path, utils.pdf_guides.pdf_path(zone_code))
    return render_template(
        'guides/pdf-guide.html',
        zone_code=zone_code,
        guide=guide,
        area=area,
        zone=zone_map_data().get(zone_code, {}),
        country_name=localized(country.get('name', '')),
        pdf_url=url_for('pdf_guide_file', zone_code=zone_code, filename=guide['file']),
        size_mb=max(1, round(os.path.getsize(file_path) / 1e6)),
        free=free,
        paid=paid,
    )


@app.route('/guides/<string:zone_code>/<string:filename>')
def pdf_guide_file(zone_code, filename):
    guide = utils.pdf_guides.PDF_GUIDES.get(zone_code)
    if not guide or guide['file'] != filename:
        abort(404)
    response = send_file(os.path.join(app.root_path, utils.pdf_guides.pdf_path(zone_code)), as_attachment=False)
    # search engines show the guide's page, not the file
    response.headers['X-Robots-Tag'] = 'noindex'
    return response


# Number of problems and thumbnail of each zone, from the file of the areas map. It only changes
# when the site is regenerated and deployed (the process restarts), so it is read once.
@lru_cache(maxsize=1)
def zone_map_data():
    try:
        with open(os.path.join(app.static_folder, 'data', 'areas.geojson'), encoding='utf-8') as f:
            return {feature['properties']['code']: feature['properties'] for feature in json.load(f)['features']}
    except (OSError, ValueError, KeyError):
        return {}


def add_language_routes():
    """
    The URLs of the other languages (/es/...). Each one is served by the function of the English
    page, which takes the language from the URL (get_locale).
    """
    for language in utils.languages.translated():
        routes = [
            ('', home),
            ('/' + language.weather_slug, show_weather_forecast_comparator),
            ('/<string:page>', render_page),
            ('/countries/<string:country_name>', load_country),
            ('/states/<string:state_name>', load_state),
            ('/maps/<string:area>', render_area),
            ('/maps/<string:area>.html', render_area),
            ('/templates/maps/<string:area>.html', render_area),
            ('/guides/<string:zone_code>', pdf_guide),
        ]
        if language.detail_pages:
            routes += [
                ('/problems/<string:area>/<string:problem_name>', load_problem),
                ('/sectors/<string:page>/<string:sector_name>', load_sector),
            ]
        for path, view in routes:
            app.add_url_rule(language.prefix + path, f'{view.__name__}_{language.code}', view)


add_language_routes()


@app.errorhandler(404)
def page_not_found(error):
    app.logger.error('Page not found: %s', (request.path))
    return render_template('errors/404-page-not-found.html'), 404


@app.route('/preview-video/<filename>')
@admin_required
def preview_video(filename):
    response = send_from_directory(app.config['LOCAL_VIDEOS_FOLDER'], filename)
    # Chrome refuses the video when this header has a comma and non-ASCII letters
    response.headers.pop('Content-Disposition', None)
    return response


@app.route('/list-local-videos')
@admin_required
def list_local_videos():
    try:
        videos_dir = Path(app.config['LOCAL_VIDEOS_FOLDER'])
        
        # List all video files (add more extensions if needed)
        videos = []
        for ext in ['.mp4', '.mov']:
            videos.extend([f.name for f in videos_dir.glob(f'*[{ext.lower()}{ext.upper()}]')])
        # Remove any duplicates that might still occur
        videos = list(dict.fromkeys(videos))
        return jsonify(videos=videos)
    except Exception as e:
        print(f"Error listing videos: {str(e)}")
        traceback.print_exc()  # This will print the full error stack
        return jsonify({'error': str(e)}), 500


@app.route('/validate-zone', methods=['GET'])
def validate_zone():
    """Check if a zone exists in the database."""
    zone = request.args.get('zone')
    if not zone:
        return jsonify({'error': 'Zone is required'}), 400

    try:
        zone_code = utils.helpers.zoneSlug(zone)
        area_data = utils.MadBoulderDatabase.getAreaData(zone_code)
        exists = area_data is not None
        return jsonify({'exists': exists, 'zone_code': zone_code}), 200
    except Exception as e:
        print(f"Error validating zone: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/get-sectors', methods=['GET'])
def get_sectors():
    """Endpoint to get sectors from a given zone code."""
    zone = request.args.get('zone')
    if not zone:
        return jsonify({'error': 'Zone code is required'}), 400

    try:
        zone_code = utils.helpers.zoneSlug(zone)
        sectors = utils.zone_helpers.get_sectors_from_zone(zone_code)
        return jsonify({'sectors': sectors}), 200
    except Exception as e:
        print(f"Error fetching sectors: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/get-boulders', methods=['GET'])
def get_boulders():
    """Endpoint to get boulders from a given zone code."""
    zone = request.args.get('zone')
    if not zone:
        return jsonify({'error': 'Zone code is required'}), 400
    
    try:
        zone_code = utils.helpers.zoneSlug(zone)
        boulders = utils.zone_helpers.get_boulders_from_zone(zone_code)
        return jsonify({'boulders': boulders}), 200
    except Exception as e:
        print(f"Error fetching boulders: {e}")
        return jsonify({'error': str(e)}), 500


# start the server
if __name__ == '__main__':
    # Start the Flask application
    app.run(debug=False)
