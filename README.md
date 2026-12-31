# BetaLibrary

[![Website madboulder.org](https://img.shields.io/website-up-down-green-red/https/madboulder.org.svg)](https://madboulder.org)

Your complement to bouldering guides. Check the beta provided by [MadBoulder](https://www.youtube.com/channel/UCX9ok0rHnvnENLSK7jdnXxA). Powered by [Flask](http://flask.pocoo.org/) and [Folium](https://python-visualization.github.io/folium/), with a little help from [Flask-Caching](https://flask-caching.readthedocs.io/en/latest/#).

You can check it at: [https://madboulder.org](https://madboulder.org)

<p align="center" style="text-align:center;">
<img src="/extras/home.png"><br>
Main Page
</p>

<p align="center" style="text-align:center;">
<img src="/extras/map.png"><br>
Zones Map
</p>

<p align="center" style="text-align:center;">
<img src="/extras/detail.png"><br>
Sector Map
</p>

## About

This project complements [MadBoulder](https://www.youtube.com/channel/UCX9ok0rHnvnENLSK7jdnXxA)'s beta video library and makes it easier to navigate through the available information. It is **NOT** a topo guide of bouldering areas and has no intention of becoming so. It is intended to be used along the bouldering guides of each area and its main goal is to simplify and ease the process of finding beta for specific problems.

If you have any beta recorded feel free to drop it at https://madboulder.org/upload


## Usage

You can visit the page at: [https://madboulder.org](https://madboulder.org)

To build the project locally follow the next steps:

1. Make sure you have Python3, [Flask](http://flask.pocoo.org/), [Folium](https://python-visualization.github.io/folium/), [Flask-Caching](https://flask-caching.readthedocs.io/en/latest/#) and [Flask-Babel](https://pythonhosted.org/Flask-Babel/) installed. [Flask Mail](https://pythonhosted.org/Flask-Mail/) is also used but it is not required. I recomend to install everything in a [virtual environment](https://virtualenv.pypa.io/en/latest/). (After cloning the repository you can install the required packages with: `$ pip install -r /path/to/requirements.txt`) **WARNING: There are several dependencies no longer required that are still present in the requirements file**.
2. Clone the repository by tipying in a terminal `$ git clone https://github.com/MadBoulder/BetaLibrary.git`
3. `cd` to `BetaLibrary` and run `$ python generate_templates.py` and `$ python generate_pages.py`. Additionally, to update the video database with new videos added to the channel, run `$ python get_channel_data.py`.
4. Run `$ python application.py` and visit `http://127.0.0.1:5000/`

## Information for developers and contributors

Check the [wiki](https://github.com/MadBoulder/BetaLibrary/wiki) for more information. 

### Translations

Documentation: [https://pythonhosted.org/Flask-Babel/](https://pythonhosted.org/Flask-Babel/)

#### Add new language

The languages of the site are listed in `utils/languages.py`. Being in that list publishes the language, so that is the last step. `$ python check_language.py [LOCALE]` says what is still missing at any time.

1. Create the language catalog: `$ pybabel init -i messages.pot -d translations -l [LOCALE]`, where `[LOCALE]` should be replaced by the new locale (`de`). Translate it and compile it (see below).
2. Create `templates/[LOCALE]/home.html` and `templates/[LOCALE]/[WEATHER_SLUG].html` from the ones in `templates/es`.
3. Add the title, description and first sentence of the zones to `TEXTS` in `utils/zone_seo.py`.
4. Add the locale at the end of `STORED_LANGUAGES` in `utils/languages.py`: the database keeps the names and overviews of zones, countries and regions as lists in that order, and the forms of `/add-area` and `/edit-area/[ZONE]` get a field for it. Write those texts, and the `meta_description` of the regions that have one, a list in the same order. `overview_sources` keeps a fingerprint (`text_id`) of the English text each overview was translated from: when it is edited afterwards, the form and `check_language.py` say that the translation is outdated.
5. Optional: add the language to the texts of `utils/pdf_guides.py`. The guide pages only exist in the languages they are written in.
6. Add the entry to `LANGUAGES`. With `detail_pages=False` the problem and sector pages are not published in that language and the links go to the English ones.
7. In the Cloudflare dashboard, leave `/[LOCALE]/maps/` out of the "Cache public pages" rule, as `/es/maps/` is.

The next daily update generates the pages and the sitemaps.

#### Texts of the regions

They are in the database, in `country_data/[COUNTRY]/states/[REGION]`: `name` and `overview` (paragraphs separated by `<br><br>`), lists in the order of `STORED_LANGUAGES`. Two optional fields, which the forms keep but do not edit:

- `meta_description`: list in the same order with the description for search engines, at most 155 characters. Without it, the page has a generic one.
- `main_areas`: codes of the areas linked under the text ("Areas to start with"), in order. Only those in the region are shown. With them, the text is shown whole instead of cut with a "Show more" button.

#### Extracting/Updating translations

To extract all the texts that are to be translated to the `.pot` file use the following command:
`$ pybabel extract -F babel.cfg -k _l -o messages.pot .`

To update all catalogs with the latest set of messages:
`$ pybabel update -i messages.pot -d translations`

#### Compile translations

After all translations have been added or updated in the respective `.po` files (found under `translations/[LOCALE]/LC_MESSAGES/messages.po`), to make the changes effective the translations have to be recompiled. This is achieved with the following command: `$ pybabel compile -d translations`
