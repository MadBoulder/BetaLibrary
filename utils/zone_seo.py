"""
Search title and description of the zone pages, in English and Spanish (lang = 'en' or 'es').
They only mention what the page really has. The description starts with what people search
("Chironico bouldering", "boulder en Albarracín"), which makes Google more likely to show it.
"""
import re

COUNTRY_SHORT_NAMES = {'United States of America': 'USA', 'Estados Unidos de América': 'EE. UU.'}


def rounded_count(total):
    """291 -> 290: the texts do not change with every new video."""
    return total if total < 20 else total // 10 * 10


def _title_count(total):
    count = rounded_count(total)
    return str(count) if count == total else f'{count}+'


def _subject(name):
    # "221 Boulders", "SFU Boulder": the name already says it
    return name if re.search(r'\bboulders?$', name, re.IGNORECASE) else f'{name} Bouldering'


def zone_title(name, total_videos, guides_count, lang='en'):
    if lang == 'es':
        guide = 'guías' if guides_count > 1 else 'guía' if guides_count else ''
        if total_videos >= 10:
            videos = f'{_title_count(total_videos)} vídeos'
            return f'Boulder en {name}: {videos}, mapa y {guide}' if guide else f'Boulder en {name}: {videos} y mapa'
        return f'Boulder en {name}: mapa, tiempo y {guide}' if guide else f'Boulder en {name}: mapa y tiempo'

    guide = 'Guidebooks' if guides_count > 1 else 'Guidebook' if guides_count else ''
    if total_videos >= 10:
        videos = f'{_title_count(total_videos)} Video Betas'
        return f'{_subject(name)}: {videos}, Map & {guide}' if guide else f'{_subject(name)}: {videos} & Map'
    return f'{_subject(name)}: Map, Weather & {guide}' if guide else f'{_subject(name)}: Map & Weather'


def zone_description(name, country, rock_type, total_videos, has_sectors, has_parking, guides_count, lang='en'):
    """country and rock_type come in the language of the page; rock_type is '' when unknown."""
    country = COUNTRY_SHORT_NAMES.get(country, country)
    place = f' ({country})' if country else ''
    count = rounded_count(total_videos)
    rock = rock_type.lower()

    if lang == 'es':
        extras = (['parking'] if has_parking else []) + ['mapa']
        if guides_count:
            extras.append('guías' if guides_count > 1 else 'guía')
        extras = f"{', '.join(extras)} y previsión del tiempo"
        if rock in ('volcánica', 'ígnea'):
            rock = f'roca {rock}'
        problems = f'bloques de {rock}' if rock else 'bloques'
        start = f'Boulder en {name}{place}'
        if total_videos >= 10:
            videos = f'{count} vídeos' if count == total_videos else f'más de {count} vídeos'
            filters = 'por sector y grado' if has_sectors else 'por grado'
            return f'{start}: {videos} de beta. Busca {problems} {filters}, con {extras}.'
        return f'{start}: {problems}{" con vídeos de beta" if total_videos else ""}, {extras}.'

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
