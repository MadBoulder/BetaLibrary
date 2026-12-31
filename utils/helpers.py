import re
import urllib.request
import urllib.parse
import json
import html
import os
import os.path
import shutil
import utils.database
import utils.zone_helpers
import utils.MadBoulderDatabase
import utils.channel
from collections import Counter
from slugify import slugify
import utils.drive
from datetime import datetime
from enum import Enum

class Case(Enum):
    lower = 1
    upper = 2
    none = 3

def load_sectors():
    playlists = utils.MadBoulderDatabase.getPlaylistsData()
    sectors = {}
    for areaCode, playlist in playlists.items():
        for sector in playlist.get('sectors', {}):
            sector_data = playlist['sectors'][sector]
            sector_data['zone_code'] = areaCode
            sector_data['zone_name'] = playlist['title']
            sectors[sector] = sector_data
    return sectors


def getLastVideosFromChannel(num_videos=6):
    response = utils.channel.fetchLastPublishedVideos(num_videos)
    video_links = [utils.channel.getEmbedUrl(item['id']['videoId']) for item in response['items']]
    return video_links


def searchVideosInChanel(videoName, results=5):
    response = utils.channel.searchForVideosByName(videoName, results)
    videos = [{
        'title': html.unescape(item['snippet']['title']),
        'video_url': utils.channel.getEmbedUrl(item['id']['videoId']),
        'url': utils.channel.getUrl(item['id']['videoId'])
    } for item in response['items']]

    return videos


def get_number_of_videos_for_zone(zone_name):
    print("get_number_of_videos_for_zone")
    """
    Given a zone name, return the number of betas of the zone
    """
    playlist_data = utils.MadBoulderDatabase.getPlaylistsData()

    for item in playlist_data:
        if item['zone_code'] == zone_name:
            return item['video_count']
            
    return 0


def getMissingAreasCount():
    print("get missing areas")
    
    zones_data = utils.MadBoulderDatabase.getAreasData()
    existing_zone_codes = set(zones_data.keys())

    # without utils.MadBoulderDatabase.getAllVideoData: its lru_cache would keep the 26 MB in memory
    videoData = utils.database.getValue('problem_data/items')

    zone_code_counts = Counter()
    for areaCode, problems in videoData.items():
        if areaCode not in existing_zone_codes:
            zone_code_counts[areaCode] += len(problems)
    
    return sorted(zone_code_counts.items(), key=lambda item: item[1], reverse=True)


def format_views(number):
    """1234567 -> '1.23M', 12000 -> '12k', 950 -> '950': three figures at most, without zeros at the end."""
    for size, suffix in ((1_000_000, 'M'), (1_000, 'k')):
        if number >= size:
            value = number / size
            if value >= 100:
                return f"{int(value)}{suffix}"
            text = f"{value:.2f}" if value < 10 else f"{value:.1f}"
            return text.rstrip('0').rstrip('.') + suffix
    return str(number)


def format_date(value, format='%d/%m/%Y %H:%M'):
    if isinstance(value, str):
        # Convert ISO formatted string to a datetime object
        value = datetime.fromisoformat(value)
    return value.strftime(format)



def find_item(items, key, value):
    for item in items:
        if item.get(key) == value:
            return item
    return None


def empty_and_create_dir(dir_path):
    if os.path.exists(dir_path):
        for filename in os.listdir(dir_path):
            file_path = os.path.join(dir_path, filename)
            try:
                if os.path.isfile(file_path) or os.path.islink(file_path):
                    os.unlink(file_path)
                elif os.path.isdir(file_path):
                    shutil.rmtree(file_path)
            except Exception as e:
                print(f'Failed to delete {file_path}. Reason: {e}')
    else:
        os.mkdir(dir_path)


def generate_download_url(area, filename):
    """
    Given a specific are and the downloadable filename,
    generate a link that navigates to the file and enables
    its download.
    """
    return '/download/' + area + '/' + filename


def normalizeZoneName(zone):
    """The zone name with straight apostrophes: "Moe\u2019s Valley" and "Moe's Valley" are the same zone,
    but slugify gives each one a different code."""
    return re.sub('[\u2018\u2019\u00b4`]', "'", html.unescape(zone or ''))


def zoneSlug(zone):
    return slugify(normalizeZoneName(zone))


def generateDescription(name, climber, grade, zone, sector=None, boulder=None, isShort=False):
    """Generate standardized video description with metadata and links"""
    zone = normalizeZoneName(zone)
    zone_code = slugify(zone)
    
    # Build metadata section
    metadata = []
    if climber:
        metadata.append(f"Climber: {climber}")
    if name:
        metadata.append(f"Name: {name}")
    if grade:
        metadata.append(f"Grade: {grade}")
    metadata.append(f"Zone: {zone}")  # Always included
    if sector:
        metadata.append(f"Sector: {sector}")
    if boulder:
        metadata.append(f"Boulder: {boulder}")
    
    # Build the full description without extra indentation
    description = f"""{chr(10).join(metadata)}

Is this not the correct line or beta? Please tell us!

Do you have a beta recorded? Share it with us and help all the community. DM us in IG @madboulder for more details or upload it here:  https://www.madboulder.org/upload

➞ {zone} Bouldering https://www.madboulder.org/{zone_code}

➞ VISIT https://www.madboulder.org and discover all our content!

➞ SUBSCRIBE to MadBoulder: https://www.youtube.com/c/MadBoulder

Do you enjoy our content? Please consider supporting what we do:
➞ Official Merch Store: https://shop.madboulder.org

#madboulder #bouldering #climbing #boulder #escalada #bloc #bloque #boulderinglife #climbingismypassion #climbinglovers #climbingworldwide #{zone_code}"""
    
    if isShort:
        description += " #shorts"
    
    return description


YOUTUBE_TAGS_MAX_LENGTH = 500


def sanitizeTags(tags):
    """
    Return the tags as a list YouTube accepts: no commas, '<', '>' or quotes inside a tag,
    no duplicates, and within the total length limit. Tags that don't fit are dropped.

    YouTube counts the comma between tags, plus two quotes around each tag with spaces.
    """
    if not isinstance(tags, str):
        tags = ",".join(tags)

    result = []
    seen = set()
    length = 0
    for tag in tags.split(","):
        tag = " ".join(re.sub(r'[<>"]', ' ', tag).split())
        if not tag or tag.lower() in seen:
            continue
        addition = len(tag) + (2 if " " in tag else 0) + (1 if result else 0)
        if length + addition > YOUTUBE_TAGS_MAX_LENGTH:
            continue
        seen.add(tag.lower())
        result.append(tag)
        length += addition
    return result


def generateTags(name, zone, grade, sector=None):
    """Generate standardized video tags"""
    # A comma separates tags, so one inside a name would split it into broken tags
    name, zone, sector = (" ".join((value or "").replace(",", " ").split()) for value in (name, zone, sector))

    tags = [
        "madboulder", "boulder", "bouldering", "escalada", "climbing", "bloc",
        "escalade", "climb", "climber", "mad boulder", "bloque", "klettern",
        "arrampicata", "boulder beta", "beta library", "escalada en roca",
        "rock climbing"
    ]

    # Always include zone-related tags
    if zone:
        tags.extend([
            f"{zone} Boulder", f"{zone} bouldering", f"{zone} climbing", f"{zone}"
        ])
        if grade:
            tags.append(f"{zone} {grade}")
        if sector:
            tags.append(f"{zone} {sector}")

    # Include name-related tags only if name is provided
    if name:
        tags.append(f"{name}")
        if grade:
            tags.append(f"{name} {grade}")
        if zone:
            tags.append(f"{name} {zone}")
            if grade:
                tags.append(f"{name} {grade} {zone}")

    return tags


def isVideoShort(file_id):
    """Determine if a video qualifies as a YouTube Short based on its metadata."""
    try:
        metadata = utils.drive.getFileMetadata(file_id)
        if metadata is None:
            print(f"Error: No metadata found for file ID {file_id}.")
            return False
        
        video_metadata = metadata.get('videoMediaMetadata', {})
        if not video_metadata:
            print(f"Error: No video media metadata found for file ID {file_id}.")
            return False
        
        duration_millis = video_metadata.get('durationMillis', 0)
        duration_seconds = int(duration_millis) / 1000
        
        width = int(video_metadata.get('width', 0))
        height = int(video_metadata.get('height', 0))
        print(f"Duration: {duration_seconds} seconds, Width: {width}, Height: {height}")
        
        aspect_ratio = (height / width) if width > 0 else 0
        is_vertical = aspect_ratio >= 1
        
        # Determine if video qualifies as a YouTube Short
        result = is_vertical and (duration_seconds > 0 and duration_seconds <= 180)
        print(f"Determined short video: {result} (is_vertical: {is_vertical}, duration: {duration_seconds} sec)")
        return result
        
    except Exception as e:
        print(f"Error determining if video is short: {e}")
        return False


def suggestUploadTime(is_short, climber, grade, zone):
    print("suggestUploadTime")
    video_data = {
        'zone': zone,
        'grade': grade,
        'is_short': is_short,
        'climber': climber
    }
    scheduled_videos = utils.channel.getScheduledVideos()
    # imported here: the Gemini library takes about 25 MB and the website itself does not use it
    from utils.ai_helper import GenerativeAI
    recommendation = GenerativeAI().get_schedule_recommendation(video_data, scheduled_videos)

    schedule_info = None
    if recommendation and 'recommended_hour' in recommendation and 'recommended_date' in recommendation:
        recommended_date = datetime.strptime(recommendation['recommended_date'], '%Y-%m-%d')
        utc_time = recommended_date.replace(
            hour=recommendation['recommended_hour'],  # Already in UTC
            minute=0,
            second=0
        )
        schedule_info = {
            'success': True,
            'scheduled_time': utc_time.strftime("%Y-%m-%d %H:%M:%S"),
            'reasoning': recommendation['reasoning']
        }
    else:
        schedule_info = {
            'success': False,
            'message': 'Could not determine schedule time'
        }

    return schedule_info


def ExtractInfoFromDescription(title, description):
    videoInfo = {
        'name': ExtractName(description),
        'grade': ExtractGrade(description),
        'grade_with_info': ExtractGradeWithInfo(description),
        'climber': ExtractClimber(description),
        'zone': ExtractZone(description),
        'sector': ExtractSector(description),
        'boulder': ExtractBoulder(description),
        'isShort': False 
    }

    # Set isShort to True if '#shorts' hashtag is found in the description
    if '#shorts' in description.lower():
        videoInfo['isShort'] = True

    videoInfo['name'] = getProblemName(title, videoInfo['name'], videoInfo['grade'], videoInfo['zone'])
    # after getProblemName, which looks for the zone in the title as it was written
    videoInfo['zone'] = normalizeZoneName(videoInfo['zone'])
    videoInfo['zone_code'] = slugify(videoInfo['zone'])
    videoInfo['partial_slug'] = slugify(videoInfo['name'] + '-'+ videoInfo['grade_with_info'])
    videoInfo['secure_slug'] = videoInfo['zone_code'] + '/' + videoInfo['partial_slug']
    videoInfo['sector_code'] = slugify(videoInfo['sector'])
    videoInfo['climber_code'] = slugify(videoInfo['climber'])
    videoInfo['boulder_code'] = slugify(videoInfo['boulder'])

    return videoInfo

def videoInfoFromTitle(title, info):
    """
    info with the name and grade of the title ("Name, grade. Zone") instead of the ones of the description,
    which sometimes are of another problem. None if the title is not written like that.
    """
    match = re.match(r'(?P<name>.+), (?P<grade>[^,.]+)\. .+$', title)
    if not match:
        return None
    name, grade = match['name'].strip(), match['grade'].strip()
    partial_slug = slugify(name + '-' + grade)
    return {
        **info,
        'name': name,
        'grade': grade.split(' ')[0],
        'grade_with_info': grade,
        'partial_slug': partial_slug,
        'secure_slug': info['zone_code'] + '/' + partial_slug
    }

def ExtractField(label, sourceStr, *, stop_at_paren=False, case=Case.none):
    """
    Unified hardened extractor for all MadBoulder YouTube fields.
    """
    if not sourceStr:
        return 'Unknown'

    if stop_at_paren:
        pattern = rf'{label}:\s*([^\s(]+)'
    else:
        pattern = rf'{label}:\s*(.*?)(?:\r?\n|$)'

    match = re.search(pattern, sourceStr)
    if not match:
        return 'Unknown'

    value = match.group(1).strip()

    if case == Case.upper:
        return value.upper()
    elif case == Case.lower:
        return value.lower()
    return value

def ExtractName(s): return ExtractField('Name', s)
def ExtractGrade(s): return ExtractField('Grade', s, stop_at_paren=True)
def ExtractGradeWithInfo(s): return ExtractField('Grade', s)
def ExtractClimber(s): return ExtractField('Climber', s)
def ExtractZone(s): return ExtractField('Zone', s)
def ExtractSector(s): return ExtractField('Sector', s)
def ExtractBoulder(s): return ExtractField('Boulder', s)


def getProblemName(title, nameDescription, grade, zone):
    name = nameDescription
    if name == 'Unknown':
        name = title.replace(
            zone, ''
        ).replace(
            grade.lower(), ''
        ).replace(
            grade.upper(), ''
        ).replace(
            '(sit)',
            ''
        ).replace(
            '(stand)',
            ''
        ).replace(
            '(crouching start)',
            ''
        ).strip()

        if name[-1] == '.':
            name = name[:-1].strip()
        if name[-1] == ',':
            name = name[:-1].strip()
    return name


def guide_store(link):
    """Name of the store of a guidebook link, for its button ('' for the rest of the sites)."""
    link = (link or '').lower()
    if 'amzn.to/' in link or 'amazon.' in link:
        return 'Amazon'
    if 'climb-europe.com/' in link:
        return 'Climb Europe'
    return ''


def is_affiliate_link(link):
    """True if the link pays MadBoulder a commission (Amazon, or Climb Europe with our code)."""
    link = (link or '').lower()
    return 'amzn.to/' in link or 'amazon.' in link or 'bg_ref=' in link
