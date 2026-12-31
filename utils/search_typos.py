"""
Misspelled words of a search: which words of the site's names were probably meant.

utils/site_search.py uses it only when a search finds nothing as it was written. All the words are
folded already (lowercase, no accents).
"""

# words this short are not corrected: almost any other short word is one letter away
MIN_LENGTH = 4
# a correction of the first letter is only accepted in words this long, and only if it is the only one
MIN_LENGTH_FIRST_LETTER = 6


def max_distance(word):
    """How many letters of a word can be wrong."""
    if len(word) < MIN_LENGTH or any(c.isdigit() for c in word):
        return 0
    if len(word) < 8:
        return 1
    return 2 if len(word) < 10 else 3


def distance(a, b, limit):
    """Letters added, missing, changed or swapped with the next one between two words; limit + 1 when
    there are more than limit."""
    before, previous = None, list(range(len(b) + 1))
    for i, letter in enumerate(a, 1):
        row = [i]
        for j, other in enumerate(b, 1):
            cost = min(previous[j] + 1, row[j - 1] + 1, previous[j - 1] + (letter != other))
            if i > 1 and j > 1 and letter == b[j - 2] and a[i - 2] == other:
                cost = min(cost, before[j - 2] + 1)
            row.append(cost)
        if min(row) > limit:
            return limit + 1
        before, previous = previous, row
    return min(previous[-1], limit + 1)


def _letters(word):
    """The letters of a word as bits: comparing them discards most words without measuring them."""
    bits = 0
    for c in word:
        bits |= 1 << (ord(c) % 61)
    return bits


class Vocabulary:
    def __init__(self, words):
        self._by_length = {}
        for word in set(words):
            if len(word) >= MIN_LENGTH - 1:
                self._by_length.setdefault(len(word), []).append((word, _letters(word)))

    def close_words(self, word):
        """{word of the site: distance} of the words that word could be."""
        limit = max_distance(word)
        if not limit:
            return {}
        letters = _letters(word)
        close = {}
        for length in range(len(word) - limit, len(word) + limit + 1):
            for other, other_letters in self._by_length.get(length, ()):
                # one wrong letter changes two bits at most
                if other == word or (letters ^ other_letters).bit_count() > 2 * limit:
                    continue
                found = distance(word, other, limit)
                if found > limit:
                    continue
                if other[0] != word[0] and (found > 1 or len(word) < MIN_LENGTH_FIRST_LETTER):
                    continue
                close[other] = found
        return close


def half_written(word, words):
    """{word: distance} of the words that start like word, with one mistake: what is being typed."""
    if len(word) < 5 or not max_distance(word):
        return {}
    close = {}
    for other in words:
        if len(other) > len(word) and other[0] == word[0] and any(
                distance(word, other[:length], 1) <= 1 for length in range(len(word) - 1, len(word) + 2)):
            close[other] = 1
    return close
