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
