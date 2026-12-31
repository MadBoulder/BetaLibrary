import os
import subprocess
from urllib.parse import urlparse
from xml.sax.saxutils import escape
from bs4 import BeautifulSoup

import utils.languages
from utils.pdf_guides import page_paths, zone_of_download

SITE_URL = "https://www.madboulder.org"
ROOT_DIR = os.path.dirname(os.path.abspath(__file__))

# Pages that exist but must not be offered to search engines (utility/auth pages
# and URLs that now redirect to another page).
EXCLUDED_PATHS = {"/login", "/signup", "/join-us", "/join_us", "/statistics"}

# Sitemaps that older runs generated and that no longer have any URL to list.
OBSOLETE_SITEMAPS = ["sitemap-boulders.xml"]


def get_files(folders_to_parse, include_subfolders, file_extension):
    html_files = []
    for folder in folders_to_parse:
        for item in os.listdir(folder):
            item_path = os.path.join(folder, item)
            if item.endswith(file_extension) and os.path.isfile(item_path):
                html_files.append(item_path)
            elif include_subfolders and os.path.isdir(item_path):
                subfolder_files = get_files([item_path], include_subfolders, file_extension)
                html_files.extend(subfolder_files)
    return html_files


def parse_page(html_content):
    """Return (canonical_url, is_noindex) for a page."""
    # canonical and robots live in <head>: parsing only that keeps this fast
    head_end = html_content.lower().find('</head>')
    if head_end != -1:
        html_content = html_content[:head_end]
    soup = BeautifulSoup(html_content, 'html.parser')
    canonical_url = None
    canonical_link = soup.find("link", {"rel": "canonical"})
    if canonical_link and 'href' in canonical_link.attrs:
        canonical_url = canonical_link['href']
    is_noindex = False
    for meta in soup.find_all("meta", attrs={"name": lambda n: n and n.lower() == "robots"}):
        if "noindex" in meta.get("content", "").lower():
            is_noindex = True
    return canonical_url, is_noindex


def get_canonical_url(html_content):
    return parse_page(html_content)[0]


def construct_pdf_urls(pdf_file):
    """The PDF's URL, or the ones of its page (one per language) if it has one."""
    parts = pdf_file.replace('\\', '/').split('/')
    if len(parts) > 2:
        folder_name = parts[-2]  # zone folder, e.g. data/zones/<zone>/<file>.pdf -> /download/<zone>/<file>.pdf
        pdf_name = parts[-1]  # PDF file name is the last part
        path = f"/download/{folder_name}/{pdf_name}"
        if zone_of_download(path):
            return [SITE_URL + path for path in page_paths(folder_name).values()]
        return [SITE_URL + path]
    return []


def _git(*args):
    return subprocess.Popen(
        ["git", "-c", "core.quotepath=off", "-C", ROOT_DIR, *args],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
    )


def build_lastmod_index(files):
    """
    Map each file to the date of the last git commit that changed it.

    The page generators rewrite every file on each run, so the file mtime is
    always "today" and says nothing about when the content changed. Files with
    uncommitted changes get today's date; if there is no usable git history
    (no git, shallow clone) no dates are returned and lastmod is omitted.
    """
    wanted = {os.path.relpath(f, ROOT_DIR).replace('\\', '/') for f in files}
    dates = {}
    try:
        shallow = _git("rev-parse", "--is-shallow-repository")
        if shallow.communicate()[0].strip() != "false":
            return dates

        # Files modified (or new) in the working tree: they change today.
        status = _git("status", "--porcelain", "--untracked-files=all")
        today = None
        for line in status.communicate()[0].splitlines():
            path = line[3:].strip().strip('"').replace('\\', '/')
            if path in wanted:
                if today is None:
                    from datetime import date
                    today = date.today().isoformat()
                dates[path] = today

        pending = wanted - set(dates)
        if not pending:
            return dates
        log = _git("log", "--no-renames", "--format=%x00%cs", "--name-only")
        current_date = None
        for line in log.stdout:
            line = line.rstrip("\n")
            if line.startswith("\x00"):
                current_date = line[1:]
            elif line and line in pending:
                dates[line] = current_date
                pending.discard(line)
                if not pending:
                    break
        log.kill()
        log.wait()
    except (OSError, ValueError):
        return {}
    return dates


def page_url_from_path(html_file, prefix=""):
    """
    URL of a page generated once for every language (problems and sectors): its canonical is
    written when the page is served, so it comes from the file's path:
    templates/problems/<zone>/<slug>.html -> <SITE_URL><prefix>/problems/<zone>/<slug>
    """
    rel = os.path.relpath(html_file, os.path.join(ROOT_DIR, "templates")).replace('\\', '/')
    return f"{SITE_URL}{prefix}/{rel[:-len('.html')]}"


def create_sitemap(xml_filename, html_files, pdf_files=[], lastmods=None, url_from_path=None):
    """
    Write a sitemap and return the latest lastmod it contains (or None).
    url_from_path(html_file): the page's URL, for pages whose canonical is not in the file.
    """
    if lastmods is None:
        lastmods = build_lastmod_index(html_files)
    latest = None
    with open(xml_filename, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        f.write('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')

        for html_file in html_files:
            if url_from_path:
                canonical_url, is_noindex = url_from_path(html_file), False
            else:
                with open(html_file, "r", encoding="utf-8") as html:
                    canonical_url, is_noindex = parse_page(html.read())
            if not canonical_url or is_noindex:
                continue
            if urlparse(canonical_url).path.rstrip('/') in EXCLUDED_PATHS:
                continue
            print(canonical_url)
            f.write('  <url>\n')
            f.write(f'    <loc>{escape(canonical_url)}</loc>\n')
            lastmod = lastmods.get(os.path.relpath(html_file, ROOT_DIR).replace('\\', '/'))
            if lastmod:
                f.write(f'    <lastmod>{lastmod}</lastmod>\n')
                if latest is None or lastmod > latest:
                    latest = lastmod
            f.write('  </url>\n')

        # PDFs are not tracked in git and their mtime is not reliable: no lastmod.
        for pdf_file in pdf_files:
            for pdf_url in construct_pdf_urls(pdf_file):
                print(pdf_url)
                f.write('  <url>\n')
                f.write(f'    <loc>{escape(pdf_url)}</loc>\n')
                f.write('  </url>\n')

        f.write('</urlset>\n')
    return latest


def create_sitemap_index(sitemaps, index_filename="sitemap.xml"):
    """sitemaps: dict {sitemap filename: latest lastmod or None}."""
    with open(index_filename, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        f.write('<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')

        for sitemap, lastmod in sitemaps.items():
            f.write('  <sitemap>\n')
            f.write(f'    <loc>{SITE_URL}/{sitemap}</loc>\n')
            if lastmod:
                f.write(f'    <lastmod>{lastmod}</lastmod>\n')
            f.write('  </sitemap>\n')

        f.write('</sitemapindex>\n')


def generate_sitemaps():
    sitemapFolders = ["templates", "templates/errors", "templates/policy"]
    sitemapFolders += [f"templates/{language.code}" for language in utils.languages.translated()]
    page_sitemaps = {
        "sitemap-main.xml": get_files(sitemapFolders, False, ".html"),
        "sitemap-zones.xml": get_files(["templates/zones"], True, ".html"),
        "sitemap-sectors.xml": get_files(["templates/sectors"], True, ".html"),
        "sitemap-problems.xml": get_files(["templates/problems"], True, ".html"),
        "sitemap-countries.xml": get_files(["templates/countries"], True, ".html"),
        "sitemap-states.xml": get_files(["templates/states"], True, ".html"),
        # Contributors with fewer than 3 videos carry noindex and are skipped automatically.
        "sitemap-contributors.xml": get_files(["templates/contributors", "templates/medals", "templates/area-medals"], True, ".html"),
    }
    # The git history is read once for all the sitemaps.
    lastmods = build_lastmod_index([f for files in page_sitemaps.values() for f in files])
    # Problems and sectors: one file per page serves the URL of every language that has these pages.
    # A new language with them also needs its two sitemaps in static/robots.txt.
    multilingual = {}
    for language in utils.languages.LANGUAGES.values():
        if language.detail_pages:
            for xml_filename in ("sitemap-problems.xml", "sitemap-sectors.xml"):
                own_filename = xml_filename if not language.prefix else xml_filename.replace(".xml", f"-{language.code}.xml")
                multilingual[own_filename] = (xml_filename, language.prefix)
    sitemaps = {}
    for xml_filename, html_files in page_sitemaps.items():
        if xml_filename in multilingual:
            continue
        sitemaps[xml_filename] = create_sitemap(xml_filename, html_files, lastmods=lastmods)
    for xml_filename, (source, prefix) in multilingual.items():
        sitemaps[xml_filename] = create_sitemap(
            xml_filename, page_sitemaps[source], lastmods=lastmods,
            url_from_path=lambda html_file, prefix=prefix: page_url_from_path(html_file, prefix))
    # Boulder pages are all noindex: no sitemap for them.
    sitemaps["sitemap-pdfs.xml"] = create_sitemap("sitemap-pdfs.xml", [], get_files(["data/zones"], True, ".pdf"))

    for obsolete in OBSOLETE_SITEMAPS:
        if os.path.exists(obsolete):
            os.remove(obsolete)

    create_sitemap_index(sitemaps)

    print("Sitemaps created successfully!")



if __name__ == "__main__":
    generate_sitemaps()
