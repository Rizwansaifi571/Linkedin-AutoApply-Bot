'''
Author:     Mohd Rizwan
License:    MIT License
            https://opensource.org/license/mit

GitHub:     https://github.com/Rizwansaifi571/Linkedin-AutoApply-Bot

Rules for reading an application question: which country, pay unit or kind of answer it asks
for, and whether two questions are really the same. Plain functions without a browser, used by
runAiBot.py and runYCBot.py.
'''

import re
from functools import lru_cache


##> Are two questions the same?
def normalise_question_text(question: str) -> str:
    '''Make small LinkedIn wording changes resolve to the same local answer.'''
    text = str(question).lower()
    # Dropping the punctuation made "C", "C++" and "C#" one skill, and "$" and "₹" one currency.
    for symbol, word in ((r'\bc\+\+', 'cplusplus'), (r'\bc#', 'csharp'), (r'\.net\b', ' dotnet'),
                         (r'\$', ' usd '), ('€', ' eur '), ('£', ' gbp ')):
        text = re.sub(symbol, word, text)
    text = re.sub(r'[\W_]+', ' ', text)
    text = re.sub(r'^(the input seems invalid|please enter|please select)\s+', '', text)
    return re.sub(r'\s+', ' ', text).strip()


# Words that never change what a question asks. Everything else (a city, company, skill, number,
# "current"/"expected", "not", "from"/"to") does, so it has to be identical in both questions.
_filler_words = {'a', 'an', 'the', 'of', 'in', 'with', 'for', 'at', 'on', 'your', 'you', 'please', 'kindly', 'any', 'our'}


@lru_cache(maxsize=20000)
def question_key(question: str) -> str:
    '''
    What is left of a question without filler words and plurals. Two questions with the same key
    may share an answer. Comparing letters instead (a 90% match) gave "years with MATLAB?" the
    answer for Java, "Rust" the answer for C++ and "6+ years?" the answer for "10 years?".
    '''
    text = re.sub(r'\b(?:work|hands on) experience\b', 'experience', normalise_question_text(question))
    words = [word[:-1] if len(word) > 3 and word.endswith('s') and not word.endswith('ss') else word
             for word in text.split() if word not in _filler_words]
    return ' '.join(words) or text
#<


##> Which country?
# "us" alone is left out: "do you want to work for us?".
_countries = {
    'united states': r"united states|\busa\b|\bu\.s\b|\b(?:the|in|a|any|new) us\b|\bus (?:citizen|work|visa|employer|person|based|green)|\bin us$|green card|bay area",
    'india': r'\bindian?\b',
    'united kingdom': r'united kingdom|\buk\b|\bu\.k\b|great britain|\bengland\b|\bscotland\b',
    'canada': r'\bcanad(?:a|ian)\b',
    'australia': r'\baustralian?\b',
    'new zealand': r'new zealand',
    'germany': r'\bgerman(?:y| citizen)\b',
    'france': r'\bfrance\b',
    'ireland': r'\bireland\b',
    'netherlands': r'\bnetherlands\b',
    'spain': r'\bspain\b',
    'italy': r'\bitaly\b',
    'poland': r'\bpoland\b',
    'portugal': r'\bportugal\b',
    'sweden': r'\bsweden\b',
    'switzerland': r'\bswitzerland\b',
    'europe': r'\beurope(?:an union)?\b|\beu\b',
    'united arab emirates': r'united arab emirates|\buae\b|\bdubai\b|abu dhabi',
    'saudi arabia': r'\bsaudi\b|\bksa\b',
    'qatar': r'\bqatar\b',
    'oman': r'\boman\b',
    'kuwait': r'\bkuwait\b',
    'bahrain': r'\bbahrain\b',
    'singapore': r'\bsingapore\b',
    'malaysia': r'\bmalaysia\b',
    'philippines': r'\bphilippines\b',
    'indonesia': r'\bindonesia\b',
    'thailand': r'\bthailand\b',
    'vietnam': r'\bvietnam\b',
    'japan': r'\bjapan\b',
    'south korea': r'\bsouth korea\b',
    'china': r'\bchina\b',
    'hong kong': r'\bhong kong\b',
    'pakistan': r'\bpakistan\b',
    'bangladesh': r'\bbangladesh\b',
    'sri lanka': r'\bsri lanka\b',
    'nepal': r'\bnepal\b',
    'south africa': r'\bsouth africa\b',
    'nigeria': r'\bnigeria\b',
    'kenya': r'\bkenya\b',
    'egypt': r'\begypt\b',
    'israel': r'\bisrael\b',
    'turkey': r'\bturkey\b|\btürkiye\b',
    'brazil': r'\bbrazil\b',
    'mexico': r'(?<!new )\bmexico\b',
    'argentina': r'\bargentina\b',
}
# LinkedIn writes US jobs as "Boston, MA" or "Austin, Texas Metropolitan Area".
_us_state = re.compile(
    r',\s*(?:A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])\s*$'
    r'|\b(?:Alabama|Arizona|California|Colorado|Connecticut|Florida|Illinois|Indiana|Massachusetts|Michigan|Minnesota|'
    r'Missouri|New Jersey|New York|North Carolina|Ohio|Oregon|Pennsylvania|Tennessee|Texas|Utah|Virginia|Washington|Wisconsin|Los Angeles)\b')


def countries_in(text: str) -> set[str]:
    '''The countries named in `text`.'''
    low = str(text or '').lower().strip()
    return {name for name, pattern in _countries.items() if re.search(pattern, low)}


def job_country(work_location: str) -> str | None:
    '''The country of a job from LinkedIn's location text, or None when it does not say ("Pune", "APAC").'''
    named = countries_in(work_location)
    if len(named) == 1: return next(iter(named))
    return 'united states' if not named and _us_state.search(str(work_location or '').strip()) else None


def job_is_abroad(work_location: str, home_country: str) -> bool:
    '''True only when both countries are known and differ.'''
    home, job = job_country(home_country), job_country(work_location)
    return bool(home and job and home != job)


def asks_abroad(label: str, work_location: str, home_country: str) -> bool | None:
    '''
    Is this visa / work permit question about another country than `home_country`? The country
    named in the question decides, then the job's location. An example such as "(e.g. H-1B)" names
    no country. None when `home_country` is not a country we know.
    '''
    home = job_country(home_country)
    if not home: return None
    named = countries_in(label)
    if named: return home not in named
    if re.search(r'currently (?:reside|based|live)|you (?:reside|live)\b', label.lower()): return False
    return job_is_abroad(work_location, home_country)
#<


##> What kind of answer?
_yes_no_starts = ('do ', 'does ', 'did ', 'are ', 'is ', 'have ', 'has ', 'can ', 'could ', 'will ', 'would ',
                  'should ', 'were ', 'was ', 'may ', 'okay ', 'ok ')


def asks_yes_or_no(label: str) -> bool:
    '''"Are you fine with a salary of 15000?" yes; "Can you share your phone number?" no.'''
    low = label.lower().strip()
    if re.match(r'(?:can|could|would|will|may) (?:you|we|i)\s+(?:please\s+|kindly\s+)?(?:share|provide|tell|mention|specify|state|enter|give|have|know)\b', low):
        return False
    return low.startswith(_yes_no_starts)


def needs_a_number(label: str) -> bool:
    '''True for "How many ..." and "Number of ...".'''
    return bool(re.search(r'\bhow many\b|^\W*(?:number|no\.?) of\b', label.lower()))


def usable_answer(label: str, answer: str | None) -> str | None:
    '''`answer`, or None when it cannot be right for this question: empty, a dropdown's placeholder
    or a "How many ..." without a number.'''
    text = str(answer or '').strip()
    if not text or text.lower() == 'select an option': return None
    if needs_a_number(label) and not re.search(r'\d', text): return None
    return text


def option_for_number(number: str, option_texts: list[str]) -> int | None:
    '''Index of the option that holds `number`: "1" itself, else the range around it ("1-2 years", "0+").'''
    try: value = float(number)
    except (TypeError, ValueError): return None
    in_range = None
    for i, option in enumerate(option_texts):
        low = option.lower().replace(',', '')
        found = [float(n) for n in re.findall(r'\d+(?:\.\d+)?', low)]
        if len(found) == 1:
            if re.search(r'less than|under|below|<|up to|upto', low): fits = value < found[0]
            elif re.search(r'more than|over|above|>', low): fits = value > found[0]
            elif '+' in low or 'or more' in low or 'at least' in low: fits = value >= found[0]
            elif value == found[0]: return i
            else: fits = False
        elif len(found) == 2 and re.search(r'\d\s*(?:-|–|to|and)\s*\d', low): fits = found[0] <= value <= found[1]
        else: continue
        if fits and in_range is None: in_range = i
    return in_range


def asks_masters(label: str) -> bool:
    '''True when the question asks if you HAVE a Master's degree or higher, and only that.'''
    low = label.lower()
    if re.search(r"bachelor|b\.?\s?tech|\bb\.e\b|undergrad|pursu|willing|interested|plan", low): return False
    return bool(re.search(r"\bmaster'?s?'?\s*(?:degree|in\b|of\b|completed)|\bmaster'?s\b|\bmaster’s\b|\bm\.?\s?tech\b|\bm\.?\s?sc\b|\bmba\b|\bmca\b|post[- ]?graduat|\bph\.?\s?d\b|doctorate", low))
#<


##> Consent boxes
_consent = (r"\b(?:consents?|agree|acknowledge|certify|attest|authori[sz]e|terms|conditions|policy|privacy|accurate|accuracy|"
            r"background check|drug (?:test|screen)\w*|true and (?:complete|correct)|i (?:understand|confirm|accept))\b")
# A claim about the applicant that may be false, or a cost: agreeing in general does not cover these.
_claim_or_cost = (r"\bcitizen|\bclearance\b|\beligib|\bvisa\b|\bsponsor|authori[sz]ed to work|right to work|\bconvicted\b"
                  r"|years? of (?:\w+ )?experience|\bmyself\b|\bpersonally\b"
                  r"|\b(?:no|not|never|without)\b[^.]{0,60}\b(?:ai|artificial intelligence|chatgpt|bots?|automat\w+|assistance)\b"
                  r"|\bunpaid\b|\bfees?\b|\bdeposit\b|\bbond\b|non-?\s?compet")
_refusal = r"^\W*(?:no\b|i (?:do not|don['’]t|decline|disagree)|disagree|decline)"


def is_plain_consent(question: str, option: str = '') -> bool:
    '''"I agree to the privacy policy" or "I certify this is accurate": yes. "I certify that I am a
    U.S. citizen", "I used no AI", "I agree to pay a fee" and the option "I do not agree": no.'''
    text = f'{question} {option}'.lower()
    return bool(re.search(_consent, text)) and not re.search(_claim_or_cost, text) and not re.search(_refusal, option.lower())
#<


##> Pay
_pay_words = r'\b(?:salary|compensation|c?ctc|ectc|pay|stipend|lpa|remuneration)\b|\b(?:current|expected) package\b|\bin[- ]?hand\b'
_foreign_money = r'\$|€|£|\b(?:usd|eur|euros?|gbp|pounds?|dollars?|omr|sar|aed|qar|kwd|bhd|sgd|cad|aud|riyals?|dirhams?|dinars?)\b'


def asks_foreign_pay(label: str, work_location: str = '', home_country: str = '') -> bool:
    '''Pay in another currency than the one in the settings: named in the question, or simply
    "Expected salary?" on a job abroad. Only for people paid in rupees, whose amounts are lakhs.'''
    low = label.lower()
    if job_country(home_country) != 'india' or not re.search(_pay_words, low) or asks_yes_or_no(label): return False
    if re.search(r'\binr\b|₹|rupee|\blakhs?\b|\blacs?\b|\blpa\b', low): return False
    return bool(re.search(_foreign_money, low)) or job_is_abroad(work_location, home_country)


def pay_question(label: str) -> tuple[str, str] | None:
    '''
    ("current" or "expected", "month", "lakh" or "year") for a question about pay, else None.
    None as well when it names both or neither ("What is your annual salary?") and for bonus,
    variable pay or stock.
    '''
    low = label.lower()
    if not re.search(_pay_words, low) or re.search(r'\b(?:variable|bonus|stocks?|rsus?|esops?|equity|payroll|payment)\b', low): return None
    current = re.search(r'\b(?:current|present|existing|previous|last|cctc)\b', low)
    expected = re.search(r'\b(?:expect\w*|desired|ectc)\b', low)
    if bool(current) == bool(expected): return None
    if re.search(r'\blakhs?\b|\blacs?\b|\blpa\b', low): unit = 'lakh'
    elif re.search(r'\bannual(?:ly)?\b|\bannum\b|\byear(?:ly)?\b|\bp\.?a\b', low): unit = 'year'
    elif re.search(r'\bmonth(?:s|ly)?\b|\bstipend\b|\bin[- ]?hand\b', low): unit = 'month'
    else: unit = 'year'
    return ('current' if current else 'expected'), unit


def plain_number(amount: float) -> str:
    '''40000.0 -> "40000", 2.4 -> "2.4": forms reject "40000.0" as "not a whole number".'''
    return f'{round(amount, 2):.2f}'.rstrip('0').rstrip('.')
#<
