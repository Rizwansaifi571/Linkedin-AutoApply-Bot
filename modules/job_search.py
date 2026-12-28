'''
Author:     Mohd Rizwan
License:    MIT License
            https://opensource.org/license/mit
GitHub:     https://github.com/Rizwansaifi571/Linkedin-AutoApply-Bot

Turns the Search settings into a LinkedIn jobs URL. Shared by the bot and the control panel
(which shows it as a preview), so it must not import Selenium or the config.

Measured on /jobs/search-results/ on 2026-12-28:
  * experience level, employment type and workplace type live in ONE parameter, f_SAL. The
    old f_E, f_JT and f_WT are dropped without a word.
  * `location=` is ignored: any place without a geoId fell back to the profile's country.
    "<role> in <place>" does work, and so do "at <company>" and "in <x> industry".
'''

from collections.abc import Mapping
from urllib.parse import parse_qsl, urlencode

SEARCH_URL = "https://www.linkedin.com/jobs/search-results/?"

DATE_POSTED = {"Past 24 hours": "r86400", "Past week": "r604800", "Past month": "r2592000"}
SORT_BY = {"Most recent": "DD", "Most relevant": "R"}
GEO_IDS = {"india": "102713980", "united states": "103644278"}

EXPERIENCE, JOB_TYPE, WORKPLACE = "f_SA_id_227001", "f_SA_id_226001", "f_SA_id_225001"
# "Associate" and "Mid-Senior level" are the old names; saved settings may still hold them.
FACETS = {
    "experience_level": (EXPERIENCE, {"Entry level": "276001", "Associate": "276001", "Senior": "277001",
                                      "Mid-Senior level": "277001", "Manager": "278001", "Director": "272003", "Executive": "279001"}),
    "job_type": (JOB_TYPE, {"Full-time": "272015", "Part-time": "273001", "Contract": "274001",
                            "Internship": "275001", "Volunteer": "272002"}),
    "on_site": (WORKPLACE, {"On-site": "296001", "Remote": "272001", "Hybrid": "1621001"}),
}
SWITCHES = {"easy_apply_only": "f_AL", "under_10_applicants": "f_EA", "in_your_network": "f_JIYN", "verified_jobs_only": "f_VJ"}

# The old parameters, so that ones pasted from an old URL or named in `remove_url_filters` keep working.
OLD_FACETS = {
    "f_E": (EXPERIENCE, {"2": "276001", "3": "276001", "4": "277001", "5": "272003", "6": "279001"}),
    "f_JT": (JOB_TYPE, {"F": "272015", "P": "273001", "C": "274001", "V": "272002", "I": "275001"}),
    "f_WT": (WORKPLACE, {"1": "296001", "2": "272001", "3": "1621001"}),
}
NOT_FILTERS = {"keywords", "location", "geoId", "currentJobId", "origin", "referralSearchId", "eBP", "refId", "trackingId", "start"}


def _parse_facets(value: str) -> dict[str, list[str]]:
    """'f_SA_id_1:10$f_SA_id_2:20,21' -> {'f_SA_id_1': ['10'], 'f_SA_id_2': ['20', '21']}"""
    facets = {}
    for part in value.split("$"):
        name, _, codes = part.partition(":")
        if name and codes: facets[name] = [code for code in codes.split(",") if code]
    return facets


def _chosen(options: Mapping) -> tuple[dict[str, str], dict[str, list[str]]]:
    '''The URL parameters and f_SAL facets for the options picked in the settings.'''
    params, facets = {}, {}
    if options.get("date_posted") in DATE_POSTED: params["f_TPR"] = DATE_POSTED[options["date_posted"]]
    if options.get("sort_by") in SORT_BY: params["sortBy"] = SORT_BY[options["sort_by"]]
    for key, name in SWITCHES.items():
        if options.get(key): params[name] = "true"
    for key, (facet, codes) in FACETS.items():
        picked = list(dict.fromkeys(codes[value] for value in options.get(key) or [] if value in codes))
        if picked: facets[facet] = picked
    # "Internship" moved from experience level to employment type. Filters are combined with
    # AND, so add it only where it widens the search or is all that was asked for.
    if "Internship" in (options.get("experience_level") or []) and (JOB_TYPE in facets or EXPERIENCE not in facets):
        types = facets.setdefault(JOB_TYPE, [])
        if "275001" not in types: types.append("275001")
    return params, facets


def _pasted(options: Mapping) -> tuple[dict[str, str], dict[str, list[str]]]:
    '''The same two for `linkedin_filter_query`: a whole URL, or the part after the "?".'''
    query = str(options.get("linkedin_filter_query") or "").strip()
    params, facets = {}, {}
    for key, value in parse_qsl(query.partition("?")[2] or query, keep_blank_values=True):
        if key in NOT_FILTERS: continue
        if key == "f_SAL": facets.update(_parse_facets(value))
        elif key in OLD_FACETS:
            facet, codes = OLD_FACETS[key]
            picked = list(dict.fromkeys(codes[code] for code in value.split(",") if code in codes))
            if picked: facets[facet] = picked
        else: params[key] = value
    return params, facets


def _remove(entries, params: dict[str, str], facets: dict[str, list[str]]) -> None:
    '''
    Drop the filters named in `remove_url_filters`: "f_WT" (the whole filter) or "f_WT=2"
    (just that value, so Remote can go while On-site and Hybrid stay).
    '''
    for entry in entries or []:
        name, _, value = (part.strip() for part in str(entry).partition("="))
        old = next((old for old in OLD_FACETS if old.lower() == name.lower()), None)
        if old:
            facet, codes = OLD_FACETS[old]
            kept = [code for code in facets.get(facet, []) if value and code != codes.get(value.upper())]
            if kept: facets[facet] = kept
            else: facets.pop(facet, None)
        elif name.lower() == "f_sal":
            if not value: facets.clear()
        else:
            key = next((key for key in params if key.lower() == name.lower()), None)
            if key is None: continue
            kept = [part for part in params[key].split(",") if value and part != value]
            if kept: params[key] = ",".join(kept)
            else: del params[key]


def filters(options: Mapping) -> dict[str, str]:
    '''Every filter parameter of the search. Pasted filters win over the same one picked in the settings.'''
    params, facets = _chosen(options)
    pasted_params, pasted_facets = _pasted(options)
    params.update(pasted_params)
    facets.update(pasted_facets)
    _remove(options.get("remove_url_filters"), params, facets)
    if facets: params["f_SAL"] = "$".join(f"{facet}:{','.join(codes)}" for facet, codes in facets.items())
    return params


def _any_of(names) -> str:
    return " or ".join(str(name).strip() for name in names or [] if str(name).strip())


def search_url(term: str, options: Mapping) -> str:
    '''The jobs URL for one search term.'''
    words, place = term.strip(), str(options.get("search_location") or "").strip()
    if _any_of(options.get("companies")): words += " at " + _any_of(options["companies"])
    if _any_of(options.get("industry")): words += f" in {_any_of(options['industry'])} industry"
    params = {"keywords": words}
    if place.casefold() in GEO_IDS: params["geoId"] = GEO_IDS[place.casefold()]
    elif place: params["keywords"] += " in " + place
    params.update(filters(options))
    return SEARCH_URL + urlencode(params)


def replaced_by_pasted(options: Mapping) -> list[str]:
    '''The settings that have no effect because `linkedin_filter_query` sets the same filter.'''
    params, facets = _pasted(options)
    names = {"date_posted": "f_TPR", "sort_by": "sortBy", **SWITCHES}
    return [key for key, name in names.items() if name in params] + [key for key, (facet, _) in FACETS.items() if facet in facets]


def describe(options: Mapping) -> list[str]:
    '''The filters LinkedIn will really apply, in words.'''
    params = filters(options)
    facets = _parse_facets(params.get("f_SAL", ""))
    lines = [name for name, code in DATE_POSTED.items() if params.get("f_TPR") == code]
    for key, (facet, codes) in FACETS.items():
        # Skips the old names: the first name of a code is the one LinkedIn shows today.
        names = {}
        for name, code in codes.items(): names.setdefault(code, name)
        lines += [names.get(code, f"{facet}:{code}") for code in facets.pop(facet, [])]
    labels = {"f_AL": "Easy Apply", "f_EA": "Under 10 applicants", "f_JIYN": "In my network", "f_VJ": "Verified"}
    lines += [label for name, label in labels.items() if params.get(name) == "true"]
    lines += [f"{name} first" for name, code in SORT_BY.items() if params.get("sortBy") == code]
    known = {"f_SAL", "sortBy", *labels} | ({"f_TPR"} if params.get("f_TPR") in DATE_POSTED.values() else set())
    return lines + [f"{key}={value}" for key, value in params.items() if key not in known] + \
        [f"{facet}:{','.join(codes)}" for facet, codes in facets.items()]


def company_wanted(company: str, companies) -> bool:
    '''Is this one of "Only these companies"? "Capgemini" also covers "Capgemini Engineering".'''
    wanted = [str(name).strip().casefold() for name in companies or [] if str(name).strip()]
    return not wanted or any(f" {name} " in f" {company.strip().casefold()} " for name in wanted)
