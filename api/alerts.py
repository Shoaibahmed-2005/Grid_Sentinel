"""Module 7: Multilingual Alert Templates (Tamil, English, Hindi) + Twilio WhatsApp / FCM / SMS."""
from __future__ import annotations

import os
from datetime import datetime, timezone

import httpx

TEMPLATES = {
    "en": {
        "title": "Your transformer may overload {window} today",
        "body": "Help your neighbourhood stay powered! Shift heavy loads to solar hours or after 11 PM to earn ₹15 bill credit.",
        "actions": [
            "Run washing machine before 5 PM (solar hours)",
            "Set AC to 26 °C after 7 PM",
            "Charge EV / e-scooter after 11 PM",
        ],
    },
    "ta": {
        "title": "உங்கள் மின்மாற்றி இன்று {window} அதிக சுமையடைய வாய்ப்புள்ளது",
        "body": "மின் தடையைத் தவிர்க்க உதவுங்கள்! சூரிய ஒளி நேரத்தில் அல்லது இரவு 11 மணிக்குப் பிறகு கனரக சாதனங்களை இயக்கி ₹15 பில் தள்ளுபடி பெறுங்கள்.",
        "actions": [
            "மாலை 5 மணிக்குள் வாஷிங் மெஷினை இயக்கவும்",
            "இரவு 7 மணிக்குப் பிறகு AC-யை 26 °C-இல் வைக்கவும்",
            "இரவு 11 மணிக்குப் பிறகு EV சார்ஜ் செய்யவும்",
        ],
    },
    "hi": {
        "title": "आपका ट्रांसफार्मर आज {window} ओवरलोड हो सकता है",
        "body": "बिजली कटौती रोकने में मदद करें! सौर घंटों में या रात 11 बजे के बाद भारी उपकरण चलाएं और ₹15 बिल क्रेडिट पाएं।",
        "actions": [
            "शाम 5 बजे से पहले वॉशिंग मशीन चलाएं",
            "शाम 7 बजे के बाद AC को 26 °C पर रखें",
            "रात 11 बजे के बाद EV चार्ज करें",
        ],
    },
}


def render_consumer_alert(language: str, window: str = "7-10 PM") -> dict:
    lang = language if language in TEMPLATES else "en"
    tpl = TEMPLATES[lang]
    return {
        "language": lang,
        "title": tpl["title"].format(window=window),
        "body": tpl["body"],
        "suggested_actions": tpl["actions"],
    }


def dispatch_whatsapp_twilio(to_phone: str, message: str) -> dict:
    """Send WhatsApp alert via Twilio sandbox if credentials are configured, else return stub receipt."""
    sid = os.getenv("TWILIO_ACCOUNT_SID")
    token = os.getenv("TWILIO_AUTH_TOKEN")
    from_num = os.getenv("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886")
    if not sid or not token:
        return {"channel": "whatsapp_stub", "status": "sent_stub", "sent_at": datetime.now(timezone.utc).isoformat()}

    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
    try:
        resp = httpx.post(
            url,
            auth=(sid, token),
            data={"From": from_num, "To": f"whatsapp:{to_phone}", "Body": message},
            timeout=5.0,
        )
        return {"channel": "whatsapp", "status": "sent" if resp.status_code < 300 else "failed", "code": resp.status_code}
    except Exception as exc:
        return {"channel": "whatsapp", "status": "failed", "error": str(exc)}
