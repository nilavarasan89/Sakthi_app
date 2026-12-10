from typing import List, Dict, Any, Optional
from app.core.config import settings
from app.schemas.ai import SupportedLanguage

SUPPORTED_LANGUAGES: List[SupportedLanguage] = [
    SupportedLanguage(
        code="en",
        name="English",
        native_name="English",
        tts_voice_available=True
    ),
    SupportedLanguage(
        code="ta",
        name="Tamil",
        native_name="தமிழ்",
        tts_voice_available=True
    ),
    SupportedLanguage(
        code="hi",
        name="Hindi",
        native_name="हिन्दी",
        tts_voice_available=True
    ),
    SupportedLanguage(
        code="de",
        name="German",
        native_name="Deutsch",
        tts_voice_available=True
    ),
    SupportedLanguage(
        code="es",
        name="Spanish",
        native_name="Español",
        tts_voice_available=True
    ),
]

# Industrial term dictionary for localized maintenance guidance
DICTIONARY: Dict[str, Dict[str, str]] = {
    "ta": {
        "SAFETY_WARNING": "பாதுகாப்பு எச்சரிக்கை: இயந்திரத்தை ஆய்வு செய்வதற்கு முன் பிரதான சுவிட்சை ஆஃப் செய்து லாக்-அவுட் / டேக்-அவுட் (LOTO) முறையைப் பின்பற்றவும்.",
        "NOT_FOUND": "இந்த குறிப்பிட்ட விவரம் அங்கீகரிக்கப்பட்ட கையேடுகளில் காணப்படவில்லை. தயவுசெய்து முதன்மை பொறியாளரை அணுகவும்.",
        "STEP": "படி",
        "INSPECTION_REQUIRED": "ஆய்வு தேவைப்படுகிறது",
        "SPARE_PARTS": "தேவைப்படும் உதிரி பாகங்கள்",
        "VERIFIED_DOC": "சரிபார்க்கப்பட்ட ஆவண குறிப்பு"
    },
    "hi": {
        "SAFETY_WARNING": "सुरक्षा चेतावनी: निरीक्षण करने से पहले मुख्य पावर स्विच को बंद करें और लॉक-आउट / टैग-आउट (LOTO) नियमों का पालन करें।",
        "NOT_FOUND": "यह विशिष्ट जानकारी सत्यापित तकनीकी नियमावली में उपलब्ध नहीं है। कृपया वरिष्ठ संयंत्र अभियंता से संपर्क करें।",
        "STEP": "चरण",
        "INSPECTION_REQUIRED": "निरीक्षण आवश्यक है",
        "SPARE_PARTS": "आवश्यक स्पेयर पार्ट्स",
        "VERIFIED_DOC": "सत्यापित दस्तावेज़ संदर्भ"
    },
    "de": {
        "SAFETY_WARNING": "SICHERHEITSHINWEIS: Vor der Inspektion Hauptschalter ausschalten und Lockout/Tagout (LOTO) anwenden.",
        "NOT_FOUND": "Diese spezifische Information ist in den verifizierten Handbüchern nicht dokumentiert. Bitte kontaktieren Sie den Chefingenieur.",
        "STEP": "Schritt",
        "INSPECTION_REQUIRED": "Inspektion erforderlich",
        "SPARE_PARTS": "Erforderliche Ersatzteile",
        "VERIFIED_DOC": "Verifizierte Dokumentenreferenz"
    },
    "es": {
        "SAFETY_WARNING": "ADVERTENCIA DE SEGURIDAD: Antes de la inspección, desconecte la alimentación principal y aplique bloqueo/etiquetado (LOTO).",
        "NOT_FOUND": "Esta información específica no está documentada en los manuales técnicos verificados. Consulte al ingeniero jefe.",
        "STEP": "Paso",
        "INSPECTION_REQUIRED": "Inspección requerida",
        "SPARE_PARTS": "Piezas de repuesto requeridas",
        "VERIFIED_DOC": "Referencia de documento verificado"
    }
}

class MultilingualService:
    def get_supported_languages(self) -> List[SupportedLanguage]:
        return SUPPORTED_LANGUAGES

    def get_system_prompt_for_language(self, language_code: str) -> str:
        lang_map = {
            "ta": "Respond in clear, professional Tamil (தமிழ்). Ensure technical clarity.",
            "hi": "Respond in clear, professional Hindi (हिन्दी). Ensure technical clarity.",
            "de": "Respond in clear, professional German (Deutsch). Use precise industrial terminology.",
            "es": "Respond in clear, professional Spanish (Español). Use precise industrial terminology.",
            "en": "Respond in clear, professional English."
        }
        return lang_map.get(language_code, lang_map["en"])

    def translate_industrial_guidance(self, text: str, target_lang: str) -> str:
        """
        Translates or localizes technical responses for the selected language.
        Uses OpenAI or Gemini when backend API keys are set; otherwise performs
        offline industrial terminology adaptation.
        """
        if target_lang == "en" or not text:
            return text

        provider = (settings.LLM_PROVIDER or "auto").lower()

        if settings.OPENAI_API_KEY and provider in ("auto", "openai"):
            try:
                from openai import OpenAI
                client = OpenAI(api_key=settings.OPENAI_API_KEY)
                resp = client.chat.completions.create(
                    model=settings.OPENAI_MODEL,
                    messages=[{
                        "role": "user",
                        "content": f"Translate the following industrial maintenance text accurately into language code '{target_lang}'. Keep machine IDs, part numbers, fault codes, and citations intact:\n\n{text}"
                    }],
                    temperature=0.1,
                    timeout=10
                )
                out = (resp.choices[0].message.content or "").strip()
                if out:
                    return out
            except Exception:
                pass

        if settings.GEMINI_API_KEY and provider in ("auto", "gemini"):
            try:
                import requests
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.LLM_MODEL}:generateContent?key={settings.GEMINI_API_KEY}"
                prompt = f"Translate the following industrial maintenance answer into {target_lang}. Preserve part numbers, codes, and citations exactly:\n\n{text}"
                payload = {"contents": [{"parts": [{"text": prompt}]}]}
                resp = requests.post(url, json=payload, timeout=8)
                if resp.status_code == 200:
                    candidates = resp.json().get("candidates", [])
                    if candidates:
                        parts = candidates[0].get("content", {}).get("parts", [])
                        if parts:
                            return parts[0].get("text", "").strip()
            except Exception:
                pass

        # Offline terminology mapping
        dict_lang = DICTIONARY.get(target_lang, {})
        localized = text
        if target_lang == "ta":
            replacements = [
                ("Insufficient approved documentation found", "அங்கீகரிக்கப்பட்ட தொழில்நுட்ப கையேட்டில் போதிய தகவல் கிடைக்கவில்லை"),
                ("Lockout/Tagout (LOTO)", "லாக்-அவுட் / டேக்-அவுட் (LOTO)"),
                ("Based on verified records for", "சரிபார்க்கப்பட்ட ஆவணங்களின் அடிப்படையில்:"),
                ("Diagnostic assessment for", "இயந்திர பழுது ஆய்வு:"),
                ("SAFETY WARNING:", dict_lang.get("SAFETY_WARNING", "")),
                ("Safety", "பாதுகாப்பு"),
                ("overheating", "அதிக வெப்பமடைதல்"),
                ("motor", "மோட்டார்"),
                ("coolant", "குளிரூட்டி"),
                ("bearing", "பேரிங்"),
                ("pump", "பம்ப்"),
                ("hydraulic", "ஹைட்ராலிக்"),
                ("pressure", "அழுத்தம்"),
            ]
            for src, dst in replacements:
                localized = localized.replace(src, dst)
        else:
            for en_key, trans_val in dict_lang.items():
                if en_key == "SAFETY_WARNING" and "SAFETY WARNING" in localized:
                    localized = localized.replace("SAFETY WARNING:", trans_val)
                elif en_key == "NOT_FOUND" and "not documented" in localized:
                    localized = trans_val

        return localized

multilingual_service = MultilingualService()

