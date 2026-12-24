"""
Search title and description of the zone pages, and the sentence that opens their text, in each
language (TEXTS).
They only mention what the page really has. The description starts with what people search
("Chironico bouldering", "boulder en Albarracín"), which makes Google more likely to show it. When it does not, it shows the beginning of the page's
text: that is why the text opens with zone_intro.
"""
import re

from utils.grades import FONT_SCALE, FONT_TO_V, grade_index

MIN_GRADES = 10  # fewer graded videos say little about the grades of a zone

COUNTRY_SHORT_NAMES = {'United States of America': 'USA', 'Estados Unidos de América': 'EE. UU.',
                       'Vereinigte Staaten von Amerika': 'USA', 'Vereinigte Staaten': 'USA',
                       "États-Unis d'Amérique": 'États-Unis', 'États-Unis d’Amérique': 'États-Unis'}
# 'in Spanien', 'en Espagne': the countries that need something else
IN_COUNTRY_DE = {'Schweiz': 'in der Schweiz', 'Türkei': 'in der Türkei', 'USA': 'in den USA',
                 'Vereinigtes Königreich': 'im Vereinigten Königreich'}
IN_REGION_DE = {'Balearen': 'auf den Balearen', 'Baskenland': 'im Baskenland',
                'Extremadura': 'in der Extremadura', 'Kanarische Inseln': 'auf den Kanarischen Inseln',
                'Tessin': 'im Tessin', 'Valencianische Gemeinschaft': 'in der Valencianischen Gemeinschaft',
                'Wallis': 'im Wallis'}
IN_COUNTRY_FR = {'États-Unis': 'aux États-Unis',
                 **{country: f'au {country}' for country in
                    ('Brésil', 'Canada', 'Japon', 'Maroc', 'Mexique', 'Portugal', 'Royaume-Uni')}}
NBSP = '\u00a0'  # French: before a colon and inside large numbers


def rounded_count(total):
    """291 -> 290: the texts do not change with every new video."""
    return total if total < 20 else total // 10 * 10


def _title_count(total):
    count = rounded_count(total)
    return str(count) if count == total else f'{count}+'


def _subject(name):
    # "221 Boulders", "SFU Boulder": the name already says it
    return name if re.search(r'\bboulders?$', name, re.IGNORECASE) else f'{name} Bouldering'


def _rock_noun_es(rock):
    """'bloques de granito', but 'bloques de roca volcánica'."""
    return f'roca {rock}' if rock in ('volcánica', 'ígnea') else rock


def grade_range(grades):
    """
    ('6A', '7B'): the grades between which most of the problems are, leaving out the easiest 10%
    and the hardest 10%. In V grades when most of the zone uses them. None with too few grades.
    """
    placed = sorted((index, grade) for index, grade in ((grade_index(g), g) for g in grades) if index is not None)
    if len(placed) < MIN_GRADES:
        return None
    margin = len(placed) // 10
    names = [FONT_SCALE[placed[i][0]] for i in (margin, len(placed) - 1 - margin)]
    if sum(1 for _, grade in placed if re.match(r'\s*v', grade, re.IGNORECASE)) * 2 > len(placed):
        names = [FONT_TO_V.get(name, 'V0') for name in names]
    return tuple(names)


def _title_en(name, total_videos, guides_count):
    guide = 'Guidebooks' if guides_count > 1 else 'Guidebook' if guides_count else ''
    if total_videos >= 10:
        videos = f'{_title_count(total_videos)} Video Betas'
        return f'{_subject(name)}: {videos}, Map & {guide}' if guide else f'{_subject(name)}: {videos} & Map'
    return f'{_subject(name)}: Map, Weather & {guide}' if guide else f'{_subject(name)}: Map & Weather'


def _title_es(name, total_videos, guides_count):
    guide = 'guías' if guides_count > 1 else 'guía' if guides_count else ''
    if total_videos >= 10:
        videos = f'{_title_count(total_videos)} vídeos'
        return f'Boulder en {name}: {videos}, mapa y {guide}' if guide else f'Boulder en {name}: {videos} y mapa'
    return f'Boulder en {name}: mapa, tiempo y {guide}' if guide else f'Boulder en {name}: mapa y tiempo'


def _description_en(name, country, rock_type, total_videos, has_sectors, has_parking, guides_count):
    country = COUNTRY_SHORT_NAMES.get(country, country)
    place = f' ({country})' if country else ''
    count = rounded_count(total_videos)
    rock = rock_type.lower()

    extras = (['parking'] if has_parking else []) + ['map']
    if guides_count:
        extras.append('guidebooks' if guides_count > 1 else 'guidebook')
    extras = f"{', '.join(extras)} and weather forecast"
    problems = f'{rock} boulder problems'.strip()
    start = f'{_subject(name)}{place}'
    if total_videos >= 10:
        videos = f'{count} video betas' if count == total_videos else f'over {count} video betas'
        filters = 'by sector and grade' if has_sectors else 'by grade'
        return f'{start}: {videos}. Find {problems} {filters}, with {extras}.'
    return f'{start}: {problems}{" with video betas" if total_videos else ""}, {extras}.'


def _description_es(name, country, rock_type, total_videos, has_sectors, has_parking, guides_count):
    country = COUNTRY_SHORT_NAMES.get(country, country)
    place = f' ({country})' if country else ''
    count = rounded_count(total_videos)
    rock = rock_type.lower()
    extras = (['parking'] if has_parking else []) + ['mapa']
    if guides_count:
        extras.append('guías' if guides_count > 1 else 'guía')
    extras = f"{', '.join(extras)} y previsión del tiempo"
    rock = _rock_noun_es(rock)
    problems = f'bloques de {rock}' if rock else 'bloques'
    start = f'Boulder en {name}{place}'
    if total_videos >= 10:
        videos = f'{count} vídeos' if count == total_videos else f'más de {count} vídeos'
        filters = 'por sector y grado' if has_sectors else 'por grado'
        return f'{start}: {videos} de beta. Busca {problems} {filters}, con {extras}.'
    return f'{start}: {problems}{" con vídeos de beta" if total_videos else ""}, {extras}.'


def _intro_en(name, country, rock_type, total_videos, grades):
    rock = rock_type.lower()
    count = rounded_count(total_videos)
    exact = count == total_videos
    between = grade_range(grades)

    country = COUNTRY_SHORT_NAMES.get(country, country)
    if country in ('USA', 'United Kingdom', 'Czech Republic'):
        country = f'the {country}'
    kind = f'{rock} bouldering area' if rock else 'bouldering area'
    text = f'{name} is {"an" if kind[0] in "aeiou" else "a"} {kind}{" in " + country if country else ""}'
    if total_videos:
        problems = 'problem' if total_videos == 1 else 'problems'
        text += f', with {"" if exact else "over "}{count} boulder {problems} on video'
    if between:
        text += f', most of them {between[0]}' if between[0] == between[1] else f', most of them between {between[0]} and {between[1]}'
    return text + '.'


def _intro_es(name, country, rock_type, total_videos, grades):
    rock = rock_type.lower()
    count = rounded_count(total_videos)
    exact = count == total_videos
    between = grade_range(grades)
    rock = _rock_noun_es(rock)
    text = f'{name} es una zona de boulder{" de " + rock if rock else ""}{" en " + country if country else ""}'
    if total_videos:
        problems = 'bloque' if total_videos == 1 else 'bloques'
        text += f', con {"" if exact else "más de "}{count} {problems} en vídeo'
    if between:
        text += f', la mayoría de {between[0]}' if between[0] == between[1] else f', la mayoría entre {between[0]} y {between[1]}'
    return text + '.'


def _title_de(name, total_videos, guides_count):
    guide = 'Boulderführer' if guides_count else ''
    if total_videos >= 10:
        videos = f'{_title_count(total_videos)} Beta-Videos'
        return f'Bouldern in {name}: {videos}, Karte & {guide}' if guide else f'Bouldern in {name}: {videos} & Karte'
    return f'Bouldern in {name}: Karte, Wetter & {guide}' if guide else f'Bouldern in {name}: Karte & Wetter'


def _description_de(name, country, rock_type, total_videos, has_sectors, has_parking, guides_count):
    country = COUNTRY_SHORT_NAMES.get(country, country)
    place = f' ({country})' if country else ''
    count = rounded_count(total_videos)
    extras = (['Parkplatz'] if has_parking else []) + ['Karte'] + (['Boulderführer'] if guides_count else [])
    extras = f"{', '.join(extras)} und Wettervorhersage"
    rock = f' ({rock_type})' if rock_type else ''
    start = f'Bouldern in {name}{place}'
    if total_videos >= 10:
        videos = f'{count} Beta-Videos' if count == total_videos else f'über {count} Beta-Videos'
        filters = 'nach Sektor und Schwierigkeitsgrad' if has_sectors else 'nach Schwierigkeitsgrad'
        return f'{start}: {videos}. Finde Boulder{rock} {filters}, mit {extras}.'
    return f'{start}: Boulder{rock}{" mit Beta-Videos" if total_videos else ""}, {extras}.'


def _intro_de(name, country, rock_type, total_videos, grades):
    count = rounded_count(total_videos)
    between = grade_range(grades)
    country = COUNTRY_SHORT_NAMES.get(country, country)
    place = f" {IN_COUNTRY_DE.get(country, f'in {country}')}" if country else ''
    text = f'{name} ist ein Bouldergebiet{place}{f" ({rock_type})" if rock_type else ""}'
    if total_videos:
        text += f' mit {"" if count == total_videos else "über "}{count} {"Boulder" if total_videos == 1 else "Bouldern"} auf Video'
    if between:
        text += f', die meisten davon {between[0]}' if between[0] == between[1] else f', die meisten zwischen {between[0]} und {between[1]}'
    return text + '.'


def region_title(name, lang):
    """Heading of the text of a country or region, where "Bouldering in {name}" is not enough: some
    names need an article. None: use that sentence."""
    place = {**IN_COUNTRY_DE, **IN_REGION_DE}.get(name) if lang == 'de' else None
    return f'Bouldern {place}' if place else None


def _bloc_at(name, place=''):
    # "Bloc à Les Puelles", "à Val Masino", "à Pas de la Casa" or "à Happy Boulders" are not French
    if re.match(r'(Les?|Pas|Val|Vall|Valle|Monte|Mount|Lake) ', name) or re.search(r'\bBoulders?$', name):
        return f'{name}{place}, bloc'
    return f'Bloc à {name}{place}'


def _title_fr(name, total_videos, guides_count):
    guide = 'topos' if guides_count > 1 else 'topo' if guides_count else ''
    start = f'{_bloc_at(name)}{NBSP}:'
    if total_videos >= 10:
        videos = f'{_title_count(total_videos)} vidéos beta'
        return f'{start} {videos}, carte et {guide}' if guide else f'{start} {videos} et carte'
    return f'{start} carte, météo et {guide}' if guide else f'{start} carte et météo'


def _description_fr(name, country, rock_type, total_videos, has_sectors, has_parking, guides_count):
    country = COUNTRY_SHORT_NAMES.get(country, country)
    place = f' ({country})' if country else ''
    count = rounded_count(total_videos)
    extras = (['parking'] if has_parking else []) + ['carte']
    if guides_count:
        extras.append('topos' if guides_count > 1 else 'topo')
    extras = f"{', '.join(extras)} et prévisions météo"
    rock = f' ({rock_type.lower()})' if rock_type else ''
    start = f'{_bloc_at(name, place)}{NBSP}:'
    if total_videos >= 10:
        videos = f'{count} vidéos beta' if count == total_videos else f'plus de {count} vidéos beta'
        filters = 'par secteur et par cotation' if has_sectors else 'par cotation'
        return f'{start} {videos}. Trouvez vos blocs{rock} {filters}, avec {extras}.'
    return f'{start} blocs{rock}{" avec vidéos beta" if total_videos else ""}, {extras}.'


def _intro_fr(name, country, rock_type, total_videos, grades):
    count = rounded_count(total_videos)
    between = grade_range(grades)
    country = COUNTRY_SHORT_NAMES.get(country, country)
    place = f" {IN_COUNTRY_FR.get(country, f'en {country}')}" if country else ''
    text = f'{name} est un site de bloc{place}{f" ({rock_type.lower()})" if rock_type else ""}'
    if total_videos:
        text += f', avec {"" if count == total_videos else "plus de "}{count} {"bloc" if total_videos == 1 else "blocs"} en vidéo'
    if between:
        text += f', la plupart en {between[0]}' if between[0] == between[1] else f', la plupart entre {between[0]} et {between[1]}'
    return text + '.'


# The sentences of each language. A new one adds its three functions here (check_language.py asks
# for them): the word order changes too much between languages to translate them in pieces.
TEXTS = {
    'en': {'title': _title_en, 'description': _description_en, 'intro': _intro_en},
    'es': {'title': _title_es, 'description': _description_es, 'intro': _intro_es},
    'de': {'title': _title_de, 'description': _description_de, 'intro': _intro_de},
    'fr': {'title': _title_fr, 'description': _description_fr, 'intro': _intro_fr},
}


def _texts(lang):
    return TEXTS.get(lang, TEXTS['en'])


def zone_title(name, total_videos, guides_count, lang='en'):
    return _texts(lang)['title'](name, total_videos, guides_count)


def zone_description(name, country, rock_type, total_videos, has_sectors, has_parking, guides_count, lang='en'):
    """country and rock_type come in the language of the page; rock_type is '' when unknown."""
    return _texts(lang)['description'](name, country, rock_type, total_videos, has_sectors, has_parking, guides_count)


def zone_intro(name, country, rock_type, total_videos, grades, lang='en'):
    """First sentence of the zone's text: what it is, where, how many videos and which grades."""
    return _texts(lang)['intro'](name, country, rock_type, total_videos, grades)
