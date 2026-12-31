import utils.climber_stats
import utils.helpers
import utils.MadBoulderDatabase
import utils.zone_helpers
from slugify import slugify
from utils.grades import format_grade
from utils.page_environment import PageEnvironment
from markupsafe import Markup


def main():
    """
    Generate the pages of the contributors and of the medals they can win
    """
    dir_path = 'templates/contributors'
    utils.helpers.empty_and_create_dir(dir_path)

    contributors = utils.MadBoulderDatabase.getContributorsList()
    areasData = utils.MadBoulderDatabase.getAreasData()

    template_env = PageEnvironment()
    template_env.filters['format_views'] = utils.helpers.format_views
    template_env.filters['format_grade'] = format_grade
    template_env.filters['contributor_name'] = utils.climber_stats.contributor_display_name
    # numbers, texts, lists and dicts as Jinja reads them back; ascii() keeps any text on its quotes.
    # Only for a {% set %}: there Jinja reads a text as a text, whatever it has inside.
    template_env.filters['jinja_literal'] = lambda value: Markup(ascii(value))
    template_env.filters['medal_slug'] = utils.climber_stats.medal_slug

    climbers, rankings = utils.climber_stats.build(
        contributors, areasData, utils.MadBoulderDatabase.getCountriesData(), utils.zone_helpers.getRockTypeList())

    template = template_env.get_template(
        'templates/templates/contributors_list_page_template.html')
    output = template.render(
        contributors = dict(sorted(
            contributors.items(), key=lambda item: (-len(item[1]['videos']), -int(item[1].get('view_count') or 0)))),
        climbers = climbers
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

    medals_path = 'templates/medals'
    utils.helpers.empty_and_create_dir(medals_path)
    medal_template = template_env.get_template('templates/templates/medal_page_template.html')
    for medal, ranking in rankings.items():
        slug = utils.climber_stats.medal_slug(medal)
        with open(f'{medals_path}/{slug}.html', 'w', encoding='utf-8') as template:
            template.write(medal_template.render(slug=slug, ranking=ranking))

    # in the list of medals, only who leads each one
    leaders = [
        dict(ranking, rows=ranking['rows'][:1], tied=sum(row['position'] == 1 for row in ranking['rows']) - 1)
        for ranking in rankings.values()
    ]
    with open(f'{medals_path}/index.html', 'w', encoding='utf-8') as template:
        template.write(
            template_env.get_template('templates/templates/medals_list_page_template.html').render(rankings=leaders))

if __name__ == '__main__':
    main()
