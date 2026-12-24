import re
import utils.languages
import utils.MadBoulderDatabase as MadBoulderDatabase

# (template path, thousands separator used in that language)
HOME_TEMPLATES = [
    (f'templates/{language.folder}home.html', language.thousands)
    for language in utils.languages.LANGUAGES.values()
]


def get_areas_count():
    # Count the areas that actually have a page. The stored 'areas_count'
    # value is only refreshed by setAreaData (full channel sync), so it
    # falls behind every time an area is added with addArea.
    return len(MadBoulderDatabase.getAreasData() or {})


def get_problems_count():
    # 'video_count' is the number of problems with a beta video
    # (one video per problem), summed over every area in problem_data.
    return MadBoulderDatabase.getVideoCount()


# Exact counters: <!-- STAT_KEY -->1234+
STAT_MARKERS = {
    'STAT_AREAS': get_areas_count,
    'STAT_VIDEOS': get_problems_count,
    'STAT_CONTRIBUTORS': MadBoulderDatabase.getContributorsCount,
}

# Rounded-down figures used in the title, H1 and description:
# {% set STAT_KEY_ROUNDED = "16,000" %}
ROUNDED_STATS = {
    'STAT_PROBLEMS_ROUNDED': ('STAT_VIDEOS', 1000),
    'STAT_AREAS_ROUNDED': ('STAT_AREAS', 10),
}


def round_down(value, step):
    return (int(value) // step) * step


def format_number(value, separator):
    return f"{value:,}".replace(',', separator)


def main():
    stats = {}
    for key, fn in STAT_MARKERS.items():
        stats[key] = fn()
        print(f"  {key}: {stats[key]}")

    for template_path, separator in HOME_TEMPLATES:
        with open(template_path, 'r', encoding='utf-8', newline='') as f:
            content = f.read()

        for key, value in stats.items():
            # Replace: <!-- STAT_KEY -->OLD_VALUE+ with <!-- STAT_KEY -->NEW_VALUE+
            pattern = rf'(<!-- {key} -->)\S+?\+'
            replacement = rf'\g<1>{value}+'
            content = re.sub(pattern, replacement, content)

        for key, (source, step) in ROUNDED_STATS.items():
            rounded = format_number(round_down(stats[source], step), separator)
            pattern = rf'(\{{% set {key} = ")[^"]*(" %\}})'
            content = re.sub(pattern, rf'\g<1>{rounded}\g<2>', content)

        with open(template_path, 'w', encoding='utf-8', newline='') as f:
            f.write(content)

        print(f"  Updated {template_path}")


if __name__ == '__main__':
    main()
