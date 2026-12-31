"""Sectors that are the same one, written in more than one way in the descriptions of the videos."""
from collections import Counter

# {zone: {old sector: sector}}. The page of the old one redirects to the other (application.py), so the
# daily update must never leave a video in it: its sector page could not be opened.
MERGED_SECTORS = {
    'black-mountain': {'lower-basin': 'boulder-basin', 'velvet-ridge': 'boulder-basin',
                       'summit-facemat-area': 'summit'},
    'buttermilk-country': {'main': 'buttermilks-main', 'peabody-boulders': 'buttermilks-main',
                           'get-carter-boulder': 'get-carter', 'dal-es-camp': 'dale-s-camp'},
    'cavallers': {'prat': 'el-prat'},
    'chironico': {'shattental': 'schattental'},
    'crevillente': {'hermitetes': 'ermitetes'},
    'el-cogul': {'l-albages-el-turonet': 'albages-el-turonet'},
    'fontainebleau': {'apremon-envers': 'apremont-envers'},
    'gottardo': {'ecastasy': 'ecstasy'},
    'happy-boulders': {'east-rim-area': 'east-rim', 'west-rim-area': 'west-rim',
                       'central-happiness-area': 'central-happiness',
                       'cenral-happiness': 'central-happiness'},
    'holy-boulders': {'hagle-road': 'hagler-road'},
    'joe-s-valley': {'dairy-canyon': 'right-fork', 'right-sign-area': 'left-fork',
                     'area-51': 'new-joe-s'},
    'la-jonquera': {'la-joieria-1': 'joieria', 'mon-amour': 'mont-amour'},
    'la-roca-del-valles': {'gustasso': 'gustassu'},
    'lake-tahoe': {'the-platinum-boulders': 'platinum-boulders'},
    'orlu': {'cour-de-miracles': 'cour-des-miracles', 'cours-des-miracles': 'cour-des-miracles'},
    'rmnp': {'chaos-canyon-lower': 'lower-chaos-canyon', 'chaos-canyon-upper': 'upper-chaos-canyon'},
    'rocklands': {'8-rain-day': '8-day-rain'},
    'santa-blocona': {'font-del-ferro': 'la-font-del-ferro'},
    'savassona': {'el-bosc': 'bosc'},
    'squamish': {'north-wall': 'north-walls'},
    'val-masino': {'pedra-peintada': 'preda-peintada'},
    'zarzalejo': {'cantera': 'la-cantera'},
}


def merge_sectors(videos):
    """Move the videos of an old sector to the one it was merged into, with the name most of its videos
    have. videos: database records, changed in place. Returns the ones moved, [slug, old sector, sector]."""
    names = {}
    for video in videos:
        names.setdefault((video['zone_code'], video['sector_code']), Counter())[video['sector']] += 1

    moved = []
    for video in videos:
        zone, old = video['zone_code'], video['sector_code']
        sector = MERGED_SECTORS.get(zone, {}).get(old)
        if (zone, sector) in names:
            name = names[zone, sector].most_common(1)[0][0]
            moved.append([video['secure_slug'], video['sector'], name])
            video.update(sector=name, sector_code=sector)
    return moved
