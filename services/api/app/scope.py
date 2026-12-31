"""Conservative pre-filter for clearly unrelated requests. Ambiguous text stays in intake."""

import re

from .geo import detect_zone
from .intake_text import needs_issue

_CIVIC = re.compile(
    r"\b(?:water|pipeline|pipe|leak|tap|sewage|sewer|drain|gutter|flood|pothole|road|street|"
    r"footpath|sidewalk|bridge|traffic|lamp|pole|electric|power|voltage|wire|transformer|shock|"
    r"garbage|waste|trash|dump|litter|sanitation|toilet|mosquito|dengue|malaria|health|hospital|"
    r"clinic|ambulance|medicine|tree|branch|park|garden|bus(?:es)?\b|transport|auto|stray|dog|animal|"
    r"noise|smoke|dust|pollution|fire|accident|collapse|school|tax|bill|certificate|ration|"
    r"pension|bribe|corrupt|police|safety|harass|woman|women|child|emergency|complain|issue|"
    r"problem|report|news|update|status|civic|municipal|grievance|panchayat|public service|"
    r"paani|pani|nal\b|sadak|rasta|khadda|gaddha|gatar|nali|kachra|kachara|bijli|batti|"
    r"light|veej|vij\b|dava|aspatal|takrar|shikayat|samasya|khabar|batmya)"
    r"|पाणी|पाण्या|नळ|गळती|रस्त|खड्ड|गटार|नाली|कचरा|दिवा|वीज|लाईट|लाइट|तार|खांब|झाड|बस|"
    r"रुग्णालय|दवाखाना|आरोग्य|डास|कुत्र|तक्रार|बातमी|बातम्या|पानी|(?<![\u0900-\u097f])नल|सड़क|सडक|गड्ढ|बिजली|बत्ती|"
    r"खंभा|पेड़|अस्पताल|शिकायत|समस्या|समाचार|पाइप|रिसाव|कूड़ा|शाळा|स्कूल|पुलिस|पोलीस|सुरक्षा|"
    r"अपघात|दुर्घटना|आग|भ्रष्टाचार|स्वास्थ्य|मच्छर|कुत्त|शौचालय|प्रदूषण|प्रमाणपत्र|पेन्शन|पेंशन",
    re.I,
)
_UNRELATED = re.compile(
    r"\b(?:buy|purchase|shopping|order (?:a |some )?(?:pizza|food|online)|amazon refund|"
    r"price of|how much does|best (?:phone|laptop|mobile) under|"
    r"movie tickets?|(?:flight|hotel) booking|book (?:a )?(?:flight|hotel|room)|"
    r"movies?|songs?|games?|recipes?|cook(?:ing)?|horoscopes?|jokes?|poems?|stories|(?:tell|write) (?:me )?a story|"
    r"dating|gym|diet plans?|(?:write|generate) (?:a |some )?(?:python |java |javascript )?code|"
    r"fix my react bug|homework|essay on|translate|who is the (?:president|prime minister)|"
    r"capital of|define|kharidna|kharidni|kharido|vikat ghyayche)\b|\bsolve \d"
    r"|विकत घे|विकत घ्या|खरीद|खरेदी|पिझ्झा मागव|पिज्जा ऑर्डर|चित्रपटाचे तिकीट|फिल्म का टिकट|"
    r"होटल बुक|हॉटेल बुक|फ्लाइट बुक|गाणे|गाणं|गाना सुन|रेसिपी|पाककृती|राशिफल|राशीभविष्य|"
    r"विनोद सांग|चुटकुला|कविता|कहानी सुना|गोष्ट सांग|निबंध|गृहपाठ|होमवर्क|अनुवाद|भाषांतर|"
    r"कोड लिख|कोड लिह|की राजधानी|ची राजधानी",
    re.I,
)
_SMALL_TALK = re.compile(
    r"(?:good (?:morning|evening|afternoon|night)|how are you|what is your name|"
    r"सुप्रभात|शुभ प्रभात|कसे आहात|तुमचे नाव काय|आप कैसे हैं|आपका नाम क्या है)[!?.।]*",
    re.I,
)


def keep_in_intake(text: str, zones=()) -> bool:
    """These exclusions also apply to an explicit off-topic model verdict."""
    return bool(
        not text
        or not any(c.isalpha() for c in text)
        or re.search(r"CR-[0-9A-F]{16}", text, re.I)
        or detect_zone(text, zones)
        or _CIVIC.search(text)
        or needs_issue(text, zones)
    )


def is_out_of_scope(text: str, zones=()) -> bool:
    if keep_in_intake(text, zones):
        return False
    value = " ".join(text.split())
    return bool(_SMALL_TALK.fullmatch(value) or _UNRELATED.search(value))
