"""Display helpers for bouldering grades.

Grades are stored as typed by contributors (``7a+``, ``7A+``, ``v4-5``...).
``format_grade`` gives them one consistent look on every page:
Font grades with an uppercase letter (``7A+``) and V grades with an
uppercase ``V`` (``V4-5``). Anything else is returned unchanged.
"""
import re

_FONT = re.compile(r'(?<![A-Za-z])([1-9])([abcABC])(\+?)(?![A-Za-z])')
_V = re.compile(r'(?<![A-Za-z])[vV](\d+)')


def format_grade(grade):
    if grade is None:
        return ''
    text = str(grade).strip()
    if not text or text.lower() == 'unknown':
        return text
    text = _FONT.sub(lambda m: m.group(1) + m.group(2).upper() + m.group(3), text)
    text = _V.sub(lambda m: 'V' + m.group(1), text)
    return text


# ---- Grade order (search filters) ----
# One scale for every grade system: the Font scale. V grades and Japanese dan/kyu grades are
# placed on it with the usual conversion; a range or a slash grade (7c+/8a, V4-5) counts as its
# easier grade. Grades below 3 (2, 2+, 1B) go to the bottom of the scale. Grades that cannot be
# placed (Unknown, B grades, project...) have no index.
FONT_SCALE = [
    '3', '3+', '4', '4+', '5', '5+',
    '6A', '6A+', '6B', '6B+', '6C', '6C+',
    '7A', '7A+', '7B', '7B+', '7C', '7C+',
    '8A', '8A+', '8B', '8B+', '8C', '8C+',
    '9A',
]
_FONT_INDEX = {g: i for i, g in enumerate(FONT_SCALE)}
# V grade -> Font grade
_V_TO_FONT = {
    0: '4', 1: '5', 2: '5+', 3: '6A', 4: '6B', 5: '6C', 6: '7A', 7: '7A+', 8: '7B',
    9: '7C', 10: '7C+', 11: '8A', 12: '8A+', 13: '8B', 14: '8B+', 15: '8C', 16: '8C+', 17: '9A',
}
# Font grade -> V grade, for the labels of the filter (the V grade whose Font grade is the closest below)
FONT_TO_V = {}
for _v, _font in sorted(_V_TO_FONT.items()):
    for _i in range(_FONT_INDEX[_font], len(FONT_SCALE)):
        FONT_TO_V[FONT_SCALE[_i]] = 'V%d' % _v
# Japanese grades: kyu (級, easier as the number grows) and dan (段, harder as it grows) -> Font.
# Kyu grades easier than 6級 are not placed.
_KYU_TO_FONT = {6: '4+', 5: '5', 4: '6A', 3: '6A+', 2: '6C', 1: '7A'}
_DAN_TO_FONT = {1: '7A+', 2: '7B+', 3: '7C+', 4: '8A', 5: '8B', 6: '8B+'}
_JP_NUMBERS = str.maketrans({'一': '1', '二': '2', '三': '3', '四': '4', '五': '5', '六': '6', '初': '1'})
# the numbers before the unit: 3級, 二段, 初段, 1_2級, 2/3段
_JP = re.compile(r'^([0-9][0-9\s_/~\-]*?)\s*(級|段)')
# a Font or V grade in parentheses, as in '3級 (6A)': the grade the contributor gave
_PAREN_GRADE = re.compile(r'\(\s*((?:[1-9][abcABC]?\+?)|(?:[vV]\d+))(?![0-9A-Za-z])')
_LEAD_FONT = re.compile(r'^([1-9])([abcABC]?)(\+?)')
_LEAD_V = re.compile(r'^[vV](\d+|[bB])')


def _japanese_index(text):
    match = _JP.match(text.translate(_JP_NUMBERS))
    if not match:
        return None
    numbers = [int(n) for n in re.findall(r'\d+', match.group(1))]
    if not numbers:
        return None
    if match.group(2) == '級':
        # a range takes the easier grade: the larger kyu number
        font = _KYU_TO_FONT.get(max(numbers))
    else:
        font = _DAN_TO_FONT.get(min(numbers))
    return _FONT_INDEX[font] if font else None


def _western_index(text):
    match = _LEAD_V.match(text)
    if match:
        number = match.group(1)
        # VB (V-basic) is just below V0; a V grade that does not exist is a typo (V101/12)
        font = '4' if number in 'bB' else _V_TO_FONT.get(int(number))
        return _FONT_INDEX.get(font)
    match = _LEAD_FONT.match(text)
    if match:
        number, letter, plus = match.group(1), match.group(2).upper(), match.group(3)
        if number in '12':
            # below 3: the bottom of the scale
            return 0
        if number in '345':
            # 3 to 5 have no letter in Font; the letters there (5c, 4a...) are the old French sub-grades
            if letter:
                plus = '+' if letter == 'C' else ''
            key = number + plus
        else:
            if not letter:
                # 6, 7+ ... without a letter: its 'a'
                letter = 'A'
            key = number + letter + plus
            if number == '9':
                key = '9A'
        return _FONT_INDEX.get(key)
    return None


def grade_index(grade):
    """Position of a grade on FONT_SCALE (int), or None when it cannot be placed."""
    if grade is None:
        return None
    text = str(grade).strip()
    if not text:
        return None
    if _JP.match(text.translate(_JP_NUMBERS)):
        # a Japanese grade often carries its Font or V grade: '3級 (6A)'
        paren = _PAREN_GRADE.search(text)
        if paren:
            index = _western_index(paren.group(1))
            if index is not None:
                return index
        return _japanese_index(text)
    return _western_index(text)


# ---- The scale each grade is written in ----
V_SCALE = ['V%d' % v for v in sorted(_V_TO_FONT)]
# from 10級, the easiest kyu, to 六段
JAPANESE_SCALE = ['%d kyu' % n for n in range(10, 0, -1)] + ['%d dan' % n for n in sorted(_DAN_TO_FONT)]


def font_step(grade):
    """Position on FONT_SCALE of a grade written in Font, also next to another one: '三段 (7c+)'."""
    text = str(grade or '').strip()
    return None if _LEAD_V.match(text) else grade_index(text)


def v_step(grade):
    """Position on V_SCALE of a grade written in V, or None."""
    match = _LEAD_V.match(str(grade or '').strip())
    if not match or not match.group(1).isdigit() or int(match.group(1)) >= len(V_SCALE):
        return None
    return int(match.group(1))


def japanese_step(grade):
    """Position on JAPANESE_SCALE of a kyu or dan grade, or None. A range takes the easier grade."""
    match = _JP.match(str(grade or '').strip().translate(_JP_NUMBERS))
    numbers = [int(n) for n in re.findall(r'\d+', match.group(1))] if match else []
    if not numbers:
        return None
    name = '%d kyu' % max(numbers) if match.group(2) == '級' else '%d dan' % min(numbers)
    return JAPANESE_SCALE.index(name) if name in JAPANESE_SCALE else None


def grade_filter_label(font_grade):
    """'7A · V6': the label of a grade in the filter."""
    v = FONT_TO_V.get(font_grade)
    return font_grade + (' · ' + v if v else '')
