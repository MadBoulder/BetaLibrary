import re
from jinja2 import Environment, FileSystemLoader
import utils.climber_stats
import utils.helpers
import utils.MadBoulderDatabase
import utils.zone_helpers
from slugify import slugify
from utils.grades import format_grade


def contributor_display_name(name):
    """The name as shown: some contributors gave a link to their Instagram profile, shown as @user."""
    return re.sub(r'(?:https?://)?(?:www\.)?instagram\.com/([\w.]+)/?(?:\?\S*)?', r'@\1', name)


def main():
    """
    Generate html templates for all the countries listed in the countries file
    """
    dir_path = 'templates/contributors'
    utils.helpers.empty_and_create_dir(dir_path)

    contributors = utils.MadBoulderDatabase.getContributorsList()
    areasData = utils.MadBoulderDatabase.getAreasData()

    template_loader = FileSystemLoader(searchpath='.')
    template_env = Environment(loader=template_loader)
    template_env.filters['format_views'] = utils.helpers.format_views
    template_env.filters['format_grade'] = format_grade
    template_env.filters['contributor_name'] = contributor_display_name
    # numbers, texts, lists and dicts as Jinja reads them back; ascii() keeps any text on its quotes
    template_env.filters['jinja_literal'] = ascii

    climbers = utils.climber_stats.build(
        contributors, areasData, utils.MadBoulderDatabase.getCountriesData(), utils.zone_helpers.getRockTypeList())

    template = template_env.get_template(
        'templates/templates/contributors_list_page_template.html')
    output = template.render(
        contributors = dict(sorted(
            contributors.items(), key=lambda item: (-len(item[1]['videos']), -int(item[1].get('view_count') or 0))))
    )

    with open(f'templates/contributors/contributors-list.html', 'w', encoding='utf-8') as template:
        template.write(output)

    for contributor, details in contributors.items():
        print("generating contributor page: " + contributor)

        template = template_env.get_template('templates/templates/contributor_page_template.html')
        output = template.render(
            contributor_code = contributor,
            contributor_name = details['name'],
            problems = details['videos'].values(),
            areasData = areasData,
            climber = climbers[contributor]
        )

        with open(f'templates/contributors/{contributor}.html', 'w', encoding='utf-8') as template:
            template.write(output)

if __name__ == '__main__':
    main()
