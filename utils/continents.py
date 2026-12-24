"""Continent of each country, by its ISO 3166-1 code (the `reduced_code` of country_data)."""

# Continent -> [english, spanish], like the names of the countries
CONTINENTS = {
    'africa': ['Africa', 'África'],
    'antarctica': ['Antarctica', 'Antártida'],
    'asia': ['Asia', 'Asia'],
    'europe': ['Europe', 'Europa'],
    'north-america': ['North America', 'Norteamérica'],
    'oceania': ['Oceania', 'Oceanía'],
    'south-america': ['South America', 'Sudamérica'],
}

# Countries in two continents go to the one where most of their area is, except Russia (Europe).
_CODES = {
    'africa': '''ao bf bi bj bw cd cf cg ci cm cv dj dz eg eh er et ga gh gm gn gq gw ke km lr ls ly ma
        mg ml mr mu mw mz na ne ng re rw sc sd sh sl sn so ss st sz td tg tn tz ug yt za zm zw''',
    'antarctica': 'aq bv gs hm tf',
    'asia': '''ae af am az bd bh bn bt cn cy ge hk id il in iq ir jo jp kg kh kp kr kw kz la lb lk mm mn mo
        mv my np om ph pk ps qa sa sg sy th tj tl tm tr tw uz vn ye''',
    'europe': '''ad al at ax ba be bg by ch cz de dk ee es fi fo fr gb gg gi gr hr hu ie im is it je li lt lu
        lv mc md me mk mt nl no pl pt ro rs ru se si sj sk sm ua uk va xk''',
    'north-america': '''ag ai aw bb bl bm bq bs bz ca cr cu cw dm do gd gl gp gt hn ht jm kn ky lc mf mq ms mx
        ni pa pm pr sv sx tc tt us vc vg vi''',
    'oceania': 'as au ck fj fm gu ki mh mp nc nf nr nu nz pf pg pn pw sb tk to tv vu wf ws',
    'south-america': 'ar bo br cl co ec fk gf gy pe py sr uy ve',
}
_CONTINENT_OF = {code: continent for continent, codes in _CODES.items() for code in codes.split()}


def continent_of(country):
    """Continent of an entry of country_data, or None (and a warning) if its code is not known."""
    code = (country.get('reduced_code') or '').lower()
    if code not in _CONTINENT_OF:
        print(f"WARNING: no continent for the country {country.get('name')} (code '{code}'), see utils/continents.py")
    return _CONTINENT_OF.get(code)
