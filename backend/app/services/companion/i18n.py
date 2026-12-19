"""Localised reply templates for the deterministic travel companion.

English, Hindi and Telugu are supported. Kannada and Tamil are not offered until
reviewed translations exist, so no unreviewed text is shown to passengers.
"""

from __future__ import annotations

LANGUAGES: list[dict[str, str]] = [
    {"code": "en", "name": "English", "native_name": "English"},
    {"code": "hi", "name": "Hindi", "native_name": "हिन्दी"},
    {"code": "te", "name": "Telugu", "native_name": "తెలుగు"},
]

QUICK_PROMPTS: dict[str, list[str]] = {
    "en": [
        "What is my connection risk?",
        "Why is my connection risky?",
        "What alternatives do I have?",
        "Show my coach and berth on the 3D navigator",
    ],
    "hi": [
        "मेरा कनेक्शन जोखिम क्या है?",
        "मेरा कनेक्शन जोखिमभरा क्यों है?",
        "मेरे पास कौन से विकल्प हैं?",
        "3D नेविगेटर में मेरा कोच और बर्थ दिखाएँ",
    ],
    "te": [
        "నా కనెక్షన్ రిస్క్ ఎంత?",
        "నా కనెక్షన్ రిస్క్ ఎందుకు ఉంది?",
        "నాకు ఏ ప్రత్యామ్నాయాలు ఉన్నాయి?",
        "3D నావిగేటర్‌లో నా కోచ్ మరియు బెర్త్ చూపండి",
    ],
}

SUGGESTIONS: dict[str, list[str]] = {
    "en": [
        "What is my connection risk?",
        "What alternatives do I have?",
        "Show my coach and berth on the 3D navigator",
    ],
    "hi": [
        "मेरा कनेक्शन जोखिम क्या है?",
        "मेरे पास कौन से विकल्प हैं?",
        "3D नेविगेटर में मेरा कोच और बर्थ दिखाएँ",
    ],
    "te": [
        "నా కనెక్షన్ రిస్క్ ఎంత?",
        "నాకు ఏ ప్రత్యామ్నాయాలు ఉన్నాయి?",
        "3D నావిగేటర్‌లో నా కోచ్ మరియు బెర్త్ చూపండి",
    ],
}

GREETING_WORDS = (
    "hi",
    "hello",
    "hey",
    "namaste",
    "नमस्ते",
    "नमस्कार",
    "నమస్తే",
    "నమస్కారం",
)

MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "provider_deterministic": "Deterministic assistant (no AI model connected)",
        "provider_bedrock": "Amazon Bedrock generative AI",
        "disclaimer": (
            "Answers use only your journey data and the backend risk engine. The companion "
            "never claims seat, berth or ticket availability, and plan changes need your "
            "explicit confirmation."
        ),
        "greeting": (
            "Hello. I can explain your journey risk, check train status, list Rescue Mode "
            "alternatives, and open the 3D boarding navigator at your coach or berth."
        ),
        "no_journey": (
            "Open a journey first, then ask me about its risk, trains, alternatives or boarding."
        ),
        "help": (
            "I can help with connection risk, why a connection is risky, train status and "
            "delays, Rescue Mode alternatives, boarding details, and highlighting your booked "
            "coach or berth on the 3D navigator. I only use your own journey data from the "
            "backend."
        ),
        "not_understood": (
            "I could not match that to one of my journey tools. I only use your journey data "
            "and fixed backend tools; I cannot change those rules. Try: connection risk, train "
            "status, alternatives, or show my berth."
        ),
        "journey_summary": (
            "Journey {name}: {route}, travel date {date}, status {status}. Worst connection "
            "risk: {risk}. {legs_sentence}"
        ),
        "leg_line": "Train {number} {from_code} to {to_code}: {status}{delay_text}.",
        "delay_phrase": ", delay {delay} min",
        "status_overview": (
            "Train {number} ({from_code} to {to_code}) is {status}. Delay: {delay}. "
            "Platform: {platform}. Data: {data_source}."
        ),
        "risk_none": (
            "This journey has no transfer connections, so there is no connection risk score. "
            "Worst train status risk: {risk}."
        ),
        "risk_overview": (
            "Connection at {interchange}: {risk} (score {score}). Required {required} min, "
            "available {available} min, remaining margin {margin} min. {action}"
        ),
        "explain_detail": (
            "At {interchange} the risk is {risk}. Required time {required} min = walking "
            "{walking} + boarding {boarding} + safety {safety}. Available time {available} min, "
            "remaining margin {margin} min. Reasons: {reasons}. {action}"
        ),
        "alternatives_none": (
            "Rescue Mode is not active right now because no connection is high risk or missed. "
            "No replan is needed."
        ),
        "alternatives_intro": (
            "Rescue Mode is active for {interchange}. Feasible alternatives: {items}"
        ),
        "alternatives_item": (
            "{rank}. {number} {name}, departing {depart} ({basis} data), buffer {buffer} min"
        ),
        "alternatives_no_alt": (
            "Rescue Mode is active for {interchange}, but no feasible alternative is available "
            "from the provider timetable. Fog Mode does not invent one."
        ),
        "replan_proposal": (
            "Best alternative: {number} {name} from {from_code} to {to_code}. Nothing changes "
            "until you confirm. Ticket availability is not checked."
        ),
        "no_booking": (
            "No coach or berth booking is saved yet. Open the Smart Boarding Navigator to "
            "choose one (3A AC 3 Tier, illustrative layout)."
        ),
        "booking_info": (
            "Booking on train {number}: coach {coach}, berth {berth} ({level}), status {status}. "
            "The layout is illustrative."
        ),
        "highlight_coach": (
            "Showing coach {coach} on the 3D boarding navigator for train {number}. The "
            "formation is illustrative, not a real platform position."
        ),
        "highlight_seat": (
            "Showing coach {coach}, berth {berth} in the 3D cutaway for train {number}. The "
            "coach layout is illustrative."
        ),
        "open_boarding": (
            "Opening the Smart Boarding Navigator for train {number}. Formation, coach layout "
            "and path are illustrative."
        ),
        "action_open_boarding": "Open 3D boarding navigator",
        "action_highlight_coach": "Highlight coach {coach} in 3D",
        "action_highlight_seat": "Show berth {berth} in 3D cutaway",
        "action_confirm_replan": "Confirm replan to {train}",
        "tool_missing_journey": "No journey is selected for this conversation.",
        "tool_unknown": "Unknown companion tool.",
        "tool_bad_coach": (
            "Coach {coach} is not a supported AC 3 Tier coach. Supported coaches: B1, B2, B3, B4."
        ),
        "tool_bad_berth": "Berth number must be between 1 and 64 for AC 3 Tier.",
        "tool_no_berth": "No berth is booked or selected for this leg.",
        "tool_no_alternative": (
            "No feasible alternative is available, so no replan can be proposed."
        ),
        "tool_no_risk": "Rescue Mode is not active, so no replan is needed.",
    },
    "hi": {
        "provider_deterministic": "नियमित सहायक (कोई AI मॉडल जुड़ा नहीं है)",
        "provider_bedrock": "Amazon Bedrock जनरेटिव AI",
        "disclaimer": (
            "उत्तर केवल आपकी यात्रा के डेटा और बैकएंड जोखिम इंजन से आते हैं। सहायक सीट, बर्थ या "
            "टिकट की उपलब्धता का दावा नहीं करता, और योजना में बदलाव के लिए आपकी स्पष्ट पुष्टि "
            "ज़रूरी है।"
        ),
        "greeting": (
            "नमस्ते। मैं आपकी यात्रा का जोखिम समझा सकता हूँ, ट्रेन की स्थिति बता सकता हूँ, "
            "Rescue Mode के विकल्प दिखा सकता हूँ, और 3D बोर्डिंग नेविगेटर में आपके कोच या बर्थ "
            "पर ले जा सकता हूँ।"
        ),
        "no_journey": (
            "पहले कोई यात्रा चुनें, फिर मुझसे उसके जोखिम, ट्रेन, विकल्प या बोर्डिंग के बारे में "
            "पूछें।"
        ),
        "help": (
            "मैं कनेक्शन जोखिम, जोखिम का कारण, ट्रेन की स्थिति और देरी, Rescue Mode के विकल्प, "
            "बोर्डिंग जानकारी, और 3D नेविगेटर में आपके कोच या बर्थ को दिखाने में मदद कर सकता "
            "हूँ। मैं केवल आपकी अपनी यात्रा का बैकएंड डेटा उपयोग करता हूँ।"
        ),
        "not_understood": (
            "मैं इस प्रश्न को अपने यात्रा टूल से नहीं जोड़ सका। मैं केवल आपकी यात्रा डेटा और तय "
            "बैकएंड टूल उपयोग करता हूँ। पूछें: कनेक्शन जोखिम, ट्रेन स्थिति, विकल्प, या मेरा "
            "बर्थ दिखाएँ।"
        ),
        "journey_summary": (
            "यात्रा {name}: {route}, यात्रा तिथि {date}, स्थिति {status}। सबसे खराब कनेक्शन "
            "जोखिम: {risk}। {legs_sentence}"
        ),
        "leg_line": "ट्रेन {number} {from_code} से {to_code}: {status}{delay_text}।",
        "delay_phrase": ", देरी {delay} मिनट",
        "status_overview": (
            "ट्रेन {number} ({from_code} से {to_code}) की स्थिति {status} है। देरी: {delay}। "
            "प्लेटफ़ॉर्म: {platform}। डेटा: {data_source}।"
        ),
        "risk_none": (
            "इस यात्रा में कोई कनेक्शन नहीं है, इसलिए कनेक्शन जोखिम स्कोर नहीं है। सबसे खराब "
            "स्थिति: {risk}।"
        ),
        "risk_overview": (
            "{interchange} पर कनेक्शन: {risk} (स्कोर {score})। आवश्यक {required} मिनट, उपलब्ध "
            "{available} मिनट, शेष अंतर {margin} मिनट। {action}"
        ),
        "explain_detail": (
            "{interchange} पर जोखिम {risk} है। आवश्यक समय {required} मिनट = चलना {walking} + "
            "बोर्डिंग {boarding} + सुरक्षा {safety}। उपलब्ध समय {available} मिनट, शेष अंतर "
            "{margin} मिनट। कारण: {reasons}। {action}"
        ),
        "alternatives_none": (
            "अभी Rescue Mode सक्रिय नहीं है क्योंकि कोई कनेक्शन उच्च जोखिम या छूटा हुआ नहीं है। "
            "बदलाव की ज़रूरत नहीं है।"
        ),
        "alternatives_intro": (
            "{interchange} के लिए Rescue Mode सक्रिय है। संभव विकल्प: {items}"
        ),
        "alternatives_item": (
            "{rank}. {number} {name}, प्रस्थान {depart} ({basis} डेटा), बफ़र {buffer} मिनट"
        ),
        "alternatives_no_alt": (
            "{interchange} के लिए Rescue Mode सक्रिय है, लेकिन प्रदाता समय-सारिणी में कोई संभव "
            "विकल्प नहीं है। Fog Mode कोई विकल्प नहीं बनाता।"
        ),
        "replan_proposal": (
            "सबसे अच्छा विकल्प: {number} {name}, {from_code} से {to_code}। आपकी पुष्टि से पहले "
            "कुछ नहीं बदलेगा। टिकट की उपलब्धता जाँची नहीं गई है।"
        ),
        "no_booking": (
            "अभी कोई कोच या बर्थ बुकिंग सेव नहीं है। 3A AC 3 Tier (उदाहरण लेआउट) चुनने के लिए "
            "Smart Boarding Navigator खोलें।"
        ),
        "booking_info": (
            "ट्रेन {number} की बुकिंग: कोच {coach}, बर्थ {berth} ({level}), स्थिति {status}। "
            "लेआउट उदाहरण है।"
        ),
        "highlight_coach": (
            "ट्रेन {number} के लिए 3D बोर्डिंग नेविगेटर में कोच {coach} दिखाया जा रहा है। यह "
            "उदाहरण है, वास्तविक प्लेटफ़ॉर्म स्थिति नहीं।"
        ),
        "highlight_seat": (
            "ट्रेन {number} के 3D कटअवे में कोच {coach}, बर्थ {berth} दिखाया जा रहा है। कोच "
            "लेआउट उदाहरण है।"
        ),
        "open_boarding": (
            "ट्रेन {number} के लिए Smart Boarding Navigator खोला जा रहा है। संरचना, कोच लेआउट "
            "और रास्ता उदाहरण हैं।"
        ),
        "action_open_boarding": "3D बोर्डिंग नेविगेटर खोलें",
        "action_highlight_coach": "3D में कोच {coach} दिखाएँ",
        "action_highlight_seat": "3D कटअवे में बर्थ {berth} दिखाएँ",
        "action_confirm_replan": "ट्रेन {train} में बदलाव की पुष्टि करें",
        "tool_missing_journey": "इस बातचीत के लिए कोई यात्रा नहीं चुनी गई है।",
        "tool_unknown": "अज्ञात सहायक टूल।",
        "tool_bad_coach": (
            "कोच {coach} समर्थित AC 3 Tier कोच नहीं है। समर्थित कोच: B1, B2, B3, B4।"
        ),
        "tool_bad_berth": "AC 3 Tier के लिए बर्थ नंबर 1 से 64 के बीच होना चाहिए।",
        "tool_no_berth": "इस लेग के लिए कोई बर्थ बुक या चयनित नहीं है।",
        "tool_no_alternative": "कोई संभव विकल्प नहीं है, इसलिए बदलाव प्रस्तावित नहीं किया जा सकता।",
        "tool_no_risk": "Rescue Mode सक्रिय नहीं है, इसलिए बदलाव की ज़रूरत नहीं है।",
    },
    "te": {
        "provider_deterministic": "నియమిత సహాయకుడు (AI మోడల్ కనెక్ట్ కాలేదు)",
        "provider_bedrock": "Amazon Bedrock జెనరేటివ్ AI",
        "disclaimer": (
            "సమాధానాలు మీ ప్రయాణ డేటా మరియు బ్యాకెండ్ రిస్క్ ఇంజిన్ నుండి మాత్రమే వస్తాయి. "
            "సహాయకుడు సీటు, బెర్త్ లేదా టికెట్ లభ్యతను చెప్పదు; ప్రణాళిక మార్పులకు మీ "
            "స్పష్టమైన నిర్ధారణ కావాలి."
        ),
        "greeting": (
            "నమస్తే. మీ ప్రయాణ రిస్క్ వివరించడం, రైలు స్థితి చూపడం, Rescue Mode "
            "ప్రత్యామ్నాయాలు ఇవ్వడం, మరియు 3D బోర్డింగ్ నావిగేటర్‌లో మీ కోచ్ లేదా బెర్త్ "
            "చూపడం నేను చేయగలను."
        ),
        "no_journey": (
            "మొదట ఒక ప్రయాణాన్ని ఎంచుకోండి, తర్వాత దాని రిస్క్, రైళ్లు, ప్రత్యామ్నాయాలు లేదా "
            "బోర్డింగ్ గురించి అడగండి."
        ),
        "help": (
            "కనెక్షన్ రిస్క్, రిస్క్ కారణం, రైలు స్థితి మరియు ఆలస్యం, Rescue Mode "
            "ప్రత్యామ్నాయాలు, బోర్డింగ్ వివరాలు, మరియు 3D నావిగేటర్‌లో మీ కోచ్ లేదా బెర్త్ "
            "చూపడంలో నేను సహాయం చేస్తాను. నేను మీ స్వంత ప్రయాణ డేటాను మాత్రమే వాడుతాను."
        ),
        "not_understood": (
            "ఈ ప్రశ్నను నా ప్రయాణ సాధనాలకు జత చేయలేకపోయాను. నేను మీ ప్రయాణ డేటా మరియు "
            "స్థిరమైన బ్యాకెండ్ సాధనాలను మాత్రమే వాడుతాను. అడగండి: కనెక్షన్ రిస్క్, రైలు "
            "స్థితి, ప్రత్యామ్నాయాలు, లేదా నా బెర్త్ చూపించు."
        ),
        "journey_summary": (
            "ప్రయాణం {name}: {route}, ప్రయాణ తేదీ {date}, స్థితి {status}. అత్యధిక కనెక్షన్ "
            "రిస్క్: {risk}. {legs_sentence}"
        ),
        "leg_line": "రైలు {number} {from_code} నుండి {to_code}: {status}{delay_text}.",
        "delay_phrase": ", ఆలస్యం {delay} నిమిషాలు",
        "status_overview": (
            "రైలు {number} ({from_code} నుండి {to_code}) స్థితి {status}. ఆలస్యం: {delay}. "
            "ప్లాట్‌ఫారమ్: {platform}. డేటా: {data_source}."
        ),
        "risk_none": (
            "ఈ ప్రయాణంలో కనెక్షన్లు లేవు, కాబట్టి కనెక్షన్ రిస్క్ స్కోర్ లేదు. అత్యధిక రైలు "
            "స్థితి రిస్క్: {risk}."
        ),
        "risk_overview": (
            "{interchange} వద్ద కనెక్షన్: {risk} (స్కోర్ {score}). అవసరం {required} నిమిషాలు, "
            "అందుబాటులో {available} నిమిషాలు, మిగిలిన వ్యవధి {margin} నిమిషాలు. {action}"
        ),
        "explain_detail": (
            "{interchange} వద్ద రిస్క్ {risk}. అవసరమైన సమయం {required} నిమిషాలు = నడక "
            "{walking} + బోర్డింగ్ {boarding} + భద్రత {safety}. అందుబాటు సమయం {available} "
            "నిమిషాలు, మిగిలిన వ్యవధి {margin} నిమిషాలు. కారణాలు: {reasons}. {action}"
        ),
        "alternatives_none": (
            "ప్రస్తుతం Rescue Mode సక్రియంగా లేదు, ఎందుకంటే ఏ కనెక్షన్ అధిక రిస్క్ లేదా "
            "తప్పిపోయినది కాదు. మార్పు అవసరం లేదు."
        ),
        "alternatives_intro": (
            "{interchange} కోసం Rescue Mode సక్రియంగా ఉంది. సాధ్యమైన ప్రత్యామ్నాయాలు: {items}"
        ),
        "alternatives_item": (
            "{rank}. {number} {name}, బయలుదేరే సమయం {depart} ({basis} డేటా), బఫర్ {buffer} "
            "నిమిషాలు"
        ),
        "alternatives_no_alt": (
            "{interchange} కోసం Rescue Mode సక్రియంగా ఉంది, కానీ ప్రొవైడర్ సమయపట్టికలో "
            "సాధ్యమైన ప్రత్యామ్నాయం లేదు. Fog Mode ఏదీ కల్పించదు."
        ),
        "replan_proposal": (
            "ఉత్తమ ప్రత్యామ్నాయం: {number} {name}, {from_code} నుండి {to_code}. మీరు "
            "నిర్ధారించే వరకు ఏదీ మారదు. టికెట్ లభ్యత తనిఖీ చేయలేదు."
        ),
        "no_booking": (
            "ఇంకా కోచ్ లేదా బెర్త్ బుకింగ్ సేవ్ కాలేదు. 3A AC 3 Tier (ఉదాహరణ లేఅవుట్) "
            "ఎంచుకోడానికి Smart Boarding Navigator తెరవండి."
        ),
        "booking_info": (
            "రైలు {number} బుకింగ్: కోచ్ {coach}, బెర్త్ {berth} ({level}), స్థితి {status}. "
            "లేఅవుట్ ఉదాహరణ మాత్రమే."
        ),
        "highlight_coach": (
            "రైలు {number} కోసం 3D బోర్డింగ్ నావిగేటర్‌లో కోచ్ {coach} చూపుతున్నాను. ఇది "
            "ఉదాహరణ, నిజమైన ప్లాట్‌ఫారమ్ స్థానం కాదు."
        ),
        "highlight_seat": (
            "రైలు {number} 3D కట్అవేలో కోచ్ {coach}, బెర్త్ {berth} చూపుతున్నాను. కోచ్ "
            "లేఅవుట్ ఉదాహరణ మాత్రమే."
        ),
        "open_boarding": (
            "రైలు {number} కోసం Smart Boarding Navigator తెరుస్తున్నాను. ఫార్మేషన్, కోచ్ "
            "లేఅవుట్ మరియు మార్గం ఉదాహరణలు."
        ),
        "action_open_boarding": "3D బోర్డింగ్ నావిగేటర్ తెరవండి",
        "action_highlight_coach": "3Dలో కోచ్ {coach} చూపించండి",
        "action_highlight_seat": "3D కట్అవేలో బెర్త్ {berth} చూపించండి",
        "action_confirm_replan": "{train}కి మార్పును నిర్ధారించండి",
        "tool_missing_journey": "ఈ సంభాషణ కోసం ప్రయాణం ఎంచుకోలేదు.",
        "tool_unknown": "తెలియని సహాయక సాధనం.",
        "tool_bad_coach": (
            "కోచ్ {coach} మద్దతు ఉన్న AC 3 Tier కోచ్ కాదు. మద్దతు ఉన్న కోచ్‌లు: B1, B2, B3, B4."
        ),
        "tool_bad_berth": "AC 3 Tier కోసం బెర్త్ సంఖ్య 1 నుండి 64 మధ్య ఉండాలి.",
        "tool_no_berth": "ఈ లెగ్‌కు బెర్త్ బుక్ లేదా ఎంపిక కాలేదు.",
        "tool_no_alternative": "సాధ్యమైన ప్రత్యామ్నాయం లేదు, కాబట్టి మార్పు ప్రతిపాదించలేము.",
        "tool_no_risk": "Rescue Mode సక్రియంగా లేదు, కాబట్టి మార్పు అవసరం లేదు.",
    },
}


def t(lang: str, key: str, **kwargs: object) -> str:
    """Return a localised template, falling back to English for unknown keys."""
    template = MESSAGES.get(lang, {}).get(key) or MESSAGES["en"].get(key) or key
    try:
        return template.format(**kwargs) if kwargs else template
    except (KeyError, IndexError, ValueError):
        return template
