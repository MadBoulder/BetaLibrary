import urllib.request
import urllib.parse
import json
import subprocess
from datetime import date
import re
import math
import os
import time
from tempfile import mkstemp
from os import fdopen, remove
from shutil import move, copymode
from slugify import slugify
from dotenv import load_dotenv
from functools import lru_cache
import sys
import utils.channel
import utils.MadBoulderDatabase
import utils.helpers
import utils.sectors

load_dotenv()

ENCODING = 'utf-8'
CONFIG_FILE = 'config.py'
MISSING_DAYS_BEFORE_REMOVAL = 7
MIN_VIDEOS_KEPT = 0.98  # an update that loses more videos than this is not saved


def updateData(
    retrieve_data_from_channel=True
):
    if retrieve_data_from_channel:
        retrieveAndUpdateVideoData()
        createOptimizedVideoData()
        retrieveAndUpdatePlaylistData()
    updateBoulderData()
    updateContributorsList()


def retrieveAndUpdateVideoData(dry_run=False):
    print("Updating video database")
    update = buildVideoUpdate()
    printVideoUpdate(update)
    saveDebugJson('video_data.json', update['videos'])
    saveDebugJson('video_update_report.json', {key: value for key, value in update.items() if key != 'videos'})

    if dry_run:
        print("Dry run: nothing has been written to the database")
        return update

    # The database is written only here, once the whole update is known to be right
    utils.MadBoulderDatabase.setVideoData(update['videos'])
    for old_slug, new_slug in update['moved']:
        deprecateSlug(old_slug, new_slug)
    for slug in update['disabled']:
        disableSlug(slug)
    return update


def encodeSlug(key):
    return key.replace('/', '___')

def decodeSlug(key):
    return key.replace('___', '/')


def buildVideoUpdate():
    """
    Work out the new content of the video database, without writing anything.

    Every run compares the database with the whole uploads playlist of the channel, so a video skipped one
    day is added the next one. The playlist does not list every video either: the ones that are already in
    the database are always asked for by their id.

    A video is removed only when YouTube says that it is not public, or after MISSING_DAYS_BEFORE_REMOVAL
    days without any answer about it: YouTube sometimes leaves videos out of a response.
    """
    stored = {}
    for area in (utils.MadBoulderDatabase.getAllVideoData() or {}).values():
        for video in area.values():
            stored[video['id']] = video
    if not stored:
        raise RuntimeError("No video data found in the database")

    channel_ids = utils.channel.fetchUploadedVideoIds()
    print(f"Videos in the database: {len(stored)}. In the uploads playlist: {len(channel_ids)}")

    ids = list(dict.fromkeys([*stored, *channel_ids]))
    details = utils.channel.fetchAllVideoDetails(ids)
    unanswered = [video_id for video_id in ids if video_id not in details]
    if unanswered:
        print(f"Asking again for {len(unanswered)} videos that YouTube left out")
        details.update(utils.channel.fetchAllVideoDetails(unanswered))

    today = date.today()
    placed = {}   # slug: video
    update = {'added': [], 'removed': [], 'missing': [], 'moved': [], 'disabled': [], 'repeated': []}

    for video_id in ids:
        old = stored.get(video_id)
        item = details.get(video_id)

        if item is None:
            if not old:
                continue
            since = old.get('missing_since') or str(today)
            days = (today - date.fromisoformat(since)).days
            if days >= MISSING_DAYS_BEFORE_REMOVAL:
                update['removed'].append([old['secure_slug'], video_id, 'no longer on YouTube'])
                update['disabled'].append(old['secure_slug'])
                continue
            update['missing'].append([old['secure_slug'], video_id, since])
            placeVideo(placed, {**old, 'missing_since': since}, update)
        elif item['status']['privacyStatus'] != 'public':
            if old:
                update['removed'].append([old['secure_slug'], video_id, item['status']['privacyStatus']])
                update['disabled'].append(old['secure_slug'])
        else:
            placeVideo(placed, videoFromDetails(item, old), update)

    update['merged_sectors'] = utils.sectors.merge_sectors(placed.values())

    videos = {}
    slug_by_id = {}
    for slug, video in placed.items():
        slug_by_id[video['id']] = slug
        videos.setdefault(video['zone_code'], {})[video['partial_slug']] = video

    # A slug that still has a video is not redirected nor disabled
    update['disabled'] = [slug for slug in update['disabled'] if slug not in placed]
    update['moved'] = [[old['secure_slug'], slug_by_id[video_id]] for video_id, old in stored.items()
                       if video_id in slug_by_id and slug_by_id[video_id] != old['secure_slug'] and old['secure_slug'] not in placed]
    update['added'] = [[slug, video_id] for video_id, slug in slug_by_id.items() if video_id not in stored]

    if len(placed) < len(stored) * MIN_VIDEOS_KEPT:
        raise RuntimeError(f"The update would leave {len(placed)} videos of {len(stored)}: nothing has been changed")

    update['videos'] = videos
    return update


def videoFromDetails(item, old=None):
    """Database record of a public video. It keeps the slug that it has when it comes from its title."""
    title = item['snippet']['title']
    info = utils.helpers.ExtractInfoFromDescription(title, item['snippet']['description'])
    if old and old['secure_slug'] != info['secure_slug']:
        title_info = utils.helpers.videoInfoFromTitle(title, info)
        if title_info and title_info['secure_slug'] == old['secure_slug']:
            info = title_info
    return {
        'title': title,
        'id': item['id'],
        'date': item['snippet']['publishedAt'],
        'viewCount': item['statistics'].get('viewCount', '0'),
        **info
    }


def placeVideo(placed, video, update):
    """
    Put a video in its slug. When another video has it, either the description of one of them has the name of
    another problem, and that one goes to the slug of its title, or both are the same problem: there is only
    one video per problem, the latest.
    """
    slug = video['secure_slug']
    other = placed.get(slug)
    if other is None:
        placed[slug] = video
        return

    for wrong, right in ((video, other), (other, video)):
        title_info = utils.helpers.videoInfoFromTitle(wrong['title'], wrong)
        if title_info and slugify(title_info['name']) != slugify(wrong['name']):
            placed[slug] = right
            placeVideo(placed, {**wrong, **title_info}, update)
            return

    kept, repeated = (video, other) if video['date'] > other['date'] else (other, video)
    placed[slug] = kept
    update['repeated'].append([slug, kept['id'], repeated['id'], repeated['title']])


def printVideoUpdate(update):
    total = sum(len(area) for area in update['videos'].values())
    print(f"Videos after the update: {total}")
    for key in ('added', 'removed', 'missing', 'moved', 'repeated', 'merged_sectors'):
        print(f"{key}: {len(update[key])}")
        for entry in update[key]:
            print('  ', *entry)


def createOptimizedVideoData():
    print("createOptimizedVideoData")
    
    optimizedSearchData = {}
    
    videoData = utils.MadBoulderDatabase.getAllVideoData()
    if not videoData:
        print("No video data found.")
        return {}
    optimizedSearchData['problems'] = {}
    for area in videoData.values():
        for videoCode, video in area.items():
            if videoCode == 'Unknown':
                continue
            optimizedSearchData['problems'][utils.MadBoulderDatabase.encodeSlug(video['secure_slug'])] = {
            'name': video['name']
        } 

    
    areasData = utils.MadBoulderDatabase.getAreasData()
    optimizedSearchData['areas'] = {}
    for area_code, area in areasData.items():
        optimizedSearchData['areas'][area_code] = {
            'name': area['name'],
            'country': utils.MadBoulderDatabase.getCountryData(area['country'])['name'][0]
        } 
        
    saveDebugJson('processed_data_search_optimized.json', optimizedSearchData)
    utils.MadBoulderDatabase.setVideoDataSearchOptimized(optimizedSearchData)

    

         
def retrieveAndUpdatePlaylistData():
    print("retrieveAndUpdatePlaylistData")
    
    playlists = retrieve_playlists_from_channel()
    saveDebugJson('raw_playlist_data.json', playlists)
    
    processed_playlist_data = {}
    print("retrieveAndUpdatePlaylistData Processing..")
    for playlist in playlists:
        title = playlist['snippet']['title']
        is_sector = ': Sector' in title
        zone_name, sector_name = title.split(': Sector ') if is_sector else (title, None)
        
        zone_code = utils.helpers.zoneSlug(zone_name)
        if zone_code not in processed_playlist_data:
            processed_playlist_data[zone_code] = {
                "title": zone_name,
                "zone_code": zone_code,
                "sectors": {}
            }

        if is_sector:
            sector_code = slugify(sector_name)
            processed_playlist_data[zone_code]['sectors'][sector_code] = {
                "name": sector_name,
                "sector_code": sector_code,
                "id": playlist['id'],
                "video_count": playlist['contentDetails']['itemCount'],
                "thumbnails": get_playlist_thumbnails(playlist['snippet']['thumbnails'])
            }
        # Two playlists of the same zone, one with a curly apostrophe: the one with more videos is kept
        elif playlist['contentDetails']['itemCount'] >= processed_playlist_data[zone_code].get('video_count', 0):
            processed_playlist_data[zone_code].update({
                "title": zone_name,
                "id": playlist['id'],
                "video_count": playlist['contentDetails']['itemCount'],
                "thumbnails": get_playlist_thumbnails(playlist['snippet']['thumbnails'])
            })
        
    utils.MadBoulderDatabase.setPlaylistData(processed_playlist_data)

    saveDebugJson('processed_playlist_data.json', processed_playlist_data)


def retrieve_playlists_from_channel():
    playlists = []
    next_page_token = None

    while True:
        response = utils.channel.fetchPlaylists(next_page_token)
        playlists.extend(response["items"])

        next_page_token = response.get("nextPageToken")
        if not next_page_token:
            break

    print('Playlists retrieved: ' + str(len(playlists)))
    return playlists

#deprecated
def updateAreaData():
    print("updateZoneData")
    return
    
    zone_data_path = 'data/zones/'
    zones_data = {}
    
    if os.path.exists(zone_data_path):
        zone_directories  = next(os.walk(zone_data_path))[1]
        for zone_code in zone_directories :
            data_file = f'{zone_data_path}{zone_code}/{zone_code}.json'
            print(data_file)
            with open(data_file, encoding='utf-8') as file:
                zone_data = json.load(file)

                zone_data['zone_code'] = slugify(zone_data['name'])
                zone_data['altitude'] = get_altitude_from_coordinates(zone_data['latitude'], zone_data['longitude'])
                zones_data[zone_data['zone_code']] = zone_data
        
        utils.MadBoulderDatabase.setAreaData(zones_data)

        saveDebugJson('zone_data.json', zones_data)
   

def updateContributorsList():
    print("updateContributorsList")
    videoData = utils.MadBoulderDatabase.getAllVideoData()

    contributors = {}
    slug_cache = {}
    for areaCode, area in videoData.items():
        for videoPartialSlug, videoInfo in area.items():
            video_slug = utils.MadBoulderDatabase.createEncodedSlug(areaCode, videoPartialSlug)
            print(video_slug)
            climber_name = videoInfo['climber']

            if climber_name in slug_cache:
                climber_code = slug_cache[climber_name]
            else:
                climber_code = slugify(climber_name)
                slug_cache[climber_name] = climber_code

            if climber_code not in contributors:
                contributors[climber_code] = {'name': climber_name, 'videos': {video_slug: videoInfo}, 'view_count': int(videoInfo['viewCount'])}
            else:
                contributors[climber_code]['videos'][video_slug] = videoInfo
                contributors[climber_code]['view_count'] += int(videoInfo['viewCount'])
    
    saveDebugJson('contributors.json', contributors)
    utils.MadBoulderDatabase.setContributorData(contributors)


def get_playlist_thumbnails(thumbnails):
    return {
        'maxres': thumbnails.get('maxres', {}).get('url'),
        'standard': thumbnails.get('standard', {}).get('url'),
        'high': thumbnails.get('high', {}).get('url'),
        'medium': thumbnails.get('medium', {}).get('url'),
        'default': thumbnails.get('default', {}).get('url')
    }
    
    
def get_altitude_from_coordinates(latitude, longitude):
    url = f"https://api.opentopodata.org/v1/aster30m?locations={latitude},{longitude}"
    try:
        result = subprocess.run(["curl", url], stdout=subprocess.PIPE, text=True, check=True)
        time.sleep(0.7)#in order to not overflow the free API
        data = json.loads(result.stdout)
        if "results" in data and len(data["results"]) > 0:
            elevation = data["results"][0]["elevation"]
            print(elevation)
            return elevation
        else:
            print("No elevation data found in the response.")
            return None
    except subprocess.CalledProcessError as e:
        print(f"Error while running curl: {e}")
        return None
    except Exception as e:
        print(f"An error occurred: {str(e)}")
        return None


def get_zone_code_from_name(zone_name, path = 'data/zones'):
    file_list = os.listdir(path)
    for filename in file_list:
        full_path = os.path.join(path, filename)

        if os.path.isfile(full_path) and filename.endswith('.json'):
            with open(full_path, 'r', encoding='utf-8') as file:
                json_data = json.load(file)
            if 'name' in json_data and zone_name == json_data['name']:
                return os.path.splitext(filename)[0]

        elif os.path.isdir(full_path) and not filename == 'sectors':
            result = get_zone_code_from_name(zone_name, full_path)
            if result:
                return result

    return None


def updateBoulderData():
    print("updateBoulders")
    with open('data/channel/boulder_data.json', 'r', encoding='utf-8') as f:
        data = json.load(f)

    formatted_boulder_data = {}
    for item in data['items']:
        area_code = item['area_code']
        formatted_boulder_data[area_code] = {}
        for boulder in item['boulders']:
            boulder_code = boulder['name_code']
            formatted_boulder_data[area_code][boulder_code] = {
                'name': boulder['name'],
                'coordinates': boulder['coordinates']
            }

    utils.MadBoulderDatabase.setBoulderData(formatted_boulder_data)

#deprecated
def updateCountries():
    print("updateCountries")
    return
    data = {}
    with open('data/countries.json', 'r', encoding='utf-8') as f:
        data = json.load(f)

    formatted_country_data = {}
    for item in data['items']:
        countryCode = item['code']
        formatted_country_data[countryCode] = {
            'reduced_code' : item['reduced_code'],
            'name' : item['name'],
            'overview' : item['overview'],
            'states' : {}
        }

        if item.get('states'):
            for state in item['states']:
                stateCode = state['code']
                formatted_country_data[countryCode]['states'][stateCode] = {
                    'name': state['name']
                }

    utils.MadBoulderDatabase.setCountryData(formatted_country_data)


def deprecateSlug(oldSlug, newSlug):
    utils.MadBoulderDatabase.deprecateSlug(oldSlug, newSlug)

def disableSlug(oldSlug):
    utils.MadBoulderDatabase.addDisableSlug(oldSlug)


def saveDebugJson(fileName, data):
    directory = 'data/debug'
    if not os.path.exists(directory):
        os.makedirs(directory)

    filePath = os.path.join(directory, fileName)
    with open(filePath, 'w', encoding='utf-8') as f:
        json.dump({'date': str(date.today()),
                  'items': data}, f, indent=4)
        

if __name__ == '__main__':
    if '--dry-run' in sys.argv:
        retrieveAndUpdateVideoData(dry_run=True)
    else:
        updateData()
