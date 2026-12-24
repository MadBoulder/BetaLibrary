"""
Pages for the free PDF guides hosted on the site: /guides/<zone> and /es/guides/<zone>.

Search engines used to send people straight to the PDF, with no way into the site. A guide listed
in PDF_GUIDES has a page to read it or download it, and its old address (/download/<zone>/<file>)
redirects there. The other PDFs are still served at /download/. To take a guide back to its old
address, remove it from PDF_GUIDES.

The guides belong to their authors: only list one after checking that they share it freely, name
them, and keep ads off these pages.
"""
import math
import os

import utils.languages

PDF_GUIDES = {
    'kerlouan': {
        'file': 'kerlouan-bouldering-guide.pdf',
        'title': 'Topo Kerlouan',
        'authors': ['Emgan', 'Christophe', 'Bernard'],
        'year': 2007,
        'pages': 26,
        'cover': ('images/guides/kerlouan.webp', 584, 830),
        'language': {'en': 'French', 'es': 'Francés'},
        # language of the page the old address of the PDF goes to
        'default_lang': 'en',
        'summary': {
            'en': 'Topos of the granite boulders on the north coast of Finistère, in Brittany, with the name and '
                  'grade of each problem. It covers the sectors Menez Ham (1 to 9), Petit Paradis, Bivouac, La '
                  'Rivière and Crémiou, and explains how to get there from Brest and Morlaix and where to park.',
            'es': 'Croquis de los bloques de granito de la costa norte de Finistère, en Bretaña, con el nombre y el '
                  'grado de cada problema. Cubre los sectores Menez Ham (del 1 al 9), Petit Paradis, Bivouac, La '
                  'Rivière y Crémiou, y explica cómo llegar desde Brest y Morlaix y dónde aparcar.',
        },
        'credit': {
            'en': 'The authors published it as a free download in 2007, so there may be newer problems and changes in access.',
            'es': 'Los autores la publicaron como descarga gratuita en 2007, así que puede haber problemas nuevos y cambios en los accesos.',
        },
    },
    'can-boquet': {
        'file': 'can-boquet-bouldering-guide.pdf',
        'title': 'Boulder Can Boquet',
        'authors': ['Ferran Guerrero', 'Fèlix Obrado'],
        'year': 2008,
        'pages': 123,
        'cover': ('images/guides/can-boquet.webp', 600, 921),
        'language': {'en': 'Spanish', 'es': 'Español'},
        'default_lang': 'es',
        'summary': {
            'en': 'Topos of 23 sectors and more than 1,200 granite boulder problems between El Masnou and Argentona, '
                  'near Barcelona, with their grades. It includes Clàssic, Masia, Nou, La Font, Revolució, Pajillas, '
                  'Halley de Dalt and Transilvania, how to reach each sector, where to find water and the best season.',
            'es': 'Croquis de 23 sectores y más de 1200 problemas de granito entre El Masnou y Argentona, cerca de '
                  'Barcelona, con sus grados. Incluye Clàssic, Masia, Nou, La Font, Revolució, Pajillas, Halley de Dalt '
                  'y Transilvania, cómo llegar a cada sector, dónde encontrar agua y la mejor época.',
        },
        'credit': {
            'en': 'When the printed edition sold out, the authors put it online so that everyone could download it. It dates from 2008: there are newer sectors, and access may have changed.',
            'es': 'Al agotarse la edición impresa, los autores la colgaron en internet para que todo el mundo pudiera descargarla. Es de 2008: hay sectores más nuevos y los accesos pueden haber cambiado.',
        },
    },
}

MAX_FREE = 4
MAX_PAID = 4


def pdf_path(zone_code):
    return os.path.join('data', 'zones', zone_code, PDF_GUIDES[zone_code]['file'])


def page_paths(zone_code):
    """{language: path} of a guide's page: it exists in the languages its texts are written in."""
    guide = PDF_GUIDES.get(zone_code)
    if not guide:
        return None
    return {code: language.prefix + '/guides/' + zone_code
            for code, language in utils.languages.LANGUAGES.items() if code in guide['summary']}


def page_path(zone_code, lang='en'):
    paths = page_paths(zone_code)
    return paths.get(lang, paths[utils.languages.DEFAULT])


def zone_of_download(link):
    """
    The zone of a link to one of the PDFs of PDF_GUIDES ('/download/<zone>/<file>', with or without
    the domain), or None for any other link.
    """
    before, found, rest = (link or '').partition('/download/')
    if not found or before not in ('', 'https://madboulder.org', 'https://www.madboulder.org'):
        return None
    zone_code, _, filename = rest.partition('/')
    guide = PDF_GUIDES.get(zone_code)
    return zone_code if guide and guide['file'] == filename else None


def page_link(link, lang):
    """The guide's page in that language if the link is one of its PDFs; otherwise the same link."""
    zone_code = zone_of_download(link)
    return page_path(zone_code, lang) if zone_code else link


def _distance(area, other):
    """Good enough to sort zones by how near they are; the zones without coordinates go last."""
    try:
        lat, lng = float(area['latitude']), float(area['longitude'])
        lat2, lng2 = float(other['latitude']), float(other['longitude'])
    except (KeyError, TypeError, ValueError):
        return math.inf
    return math.hypot(lat - lat2, (lng - lng2) * math.cos(math.radians(lat)))


def related_guides(zone_code, areas, lang, is_affiliate_link):
    """
    (free, paid): the other free PDFs of the country, and the guidebooks that pay a commission, those
    of the zone first and then the ones of the nearest zones of the country.
    """
    area = areas.get(zone_code, {})
    country = area.get('country')
    others = [(code, a) for code, a in areas.items() if code != zone_code and country and a.get('country') == country]
    others.sort(key=lambda item: _distance(area, item[1]))

    free = []
    for code, other in others:
        for link in other.get('links') or []:
            url = link.get('link') or ''
            if '/download/' in url and url.endswith('.pdf'):
                free.append({'name': other.get('name', ''), 'link': page_link(url, lang)})
                break

    paid, seen = [], set()
    for code, other in [(zone_code, area)] + others:
        for guide in other.get('guides') or []:
            url = utils.languages.stored_value(guide.get('link'), lang)
            if not is_affiliate_link(url) or guide.get('name') in seen:
                continue
            seen.add(guide.get('name'))
            thumbnail = guide.get('thumbnail') or ''
            if thumbnail and not thumbnail.startswith(('http', '/')):
                thumbnail = '/' + thumbnail
            paid.append({'name': guide.get('name', ''), 'link': url, 'thumbnail': thumbnail, 'zone': other.get('name', '')})
    return free[:MAX_FREE], paid[:MAX_PAID]
