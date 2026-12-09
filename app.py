import os
import hmac
import hashlib
import logging
import requests

from flask import Flask, request
from openai import OpenAI
from collections import defaultdict, deque

# =====================================
# 1. BOT SETTINGS
# =====================================

# دلته خپل نوي API Keys ولیکه
OPENAI_API_KEY = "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"

WHATSAPP_TOKEN = "EAAP7pjPrIq4BTKimn8GZC38qAeB4zvb3Lt5ToZA9otquBS412zHMmOHc7639ekm4zQYKCSLQjJwZBKaKMAHozeAZCmRXqZAFGe51ZCLlbVHKypNObTh9zFNFWzuZBozzhHuiDmc9W2IefDcpxBoFd03Acj6EHKsbBK3whCAOMT3339ZC3d015dadnrwKHMl5eEzPEiimrnlZAf5UVEW1TOUlke5mTNK70AdhNyH9AxxpfXZCgL8ybScjazyYKLOM5iXvt9CchTZAZB8R9TeVCZAD3y1Hn1XMO"

PHONE_NUMBER_ID = "1612611428593254"

# خپله پټه کلمه جوړه کړه
VERIFY_TOKEN = "MyPrivateBot_Verify_2026"

# د خپل Meta Dashboard له اوسني API version سره یې برابر کړه
GRAPH_API_VERSION = "v27.0"

# د OpenAI ماډل
OPENAI_MODEL = "gpt-6.2-astra"

# Meta App Secret (اختیاري، خو د امنیت لپاره سپارښتنه کېږي)
APP_SECRET = ""

# =====================================
# 2. START BOT
# =====================================

logging.basicConfig(level=logging.INFO)

app = Flask(__name__)

ai = OpenAI(api_key=OPENAI_API_KEY)

# د کاروونکو د خبرو حافظه
chat_memory = defaultdict(lambda: deque(maxlen=20))

# د تکراري پیغامونو مخنیوی
processed_messages = set()

# =====================================
# 3. AI RESPONSE
# =====================================

def ask_ai(user_id, message):

    history = chat_memory[user_id]

    history.append({
        "role": "user",
        "content": message
    })

    response = ai.responses.create(
        model=OPENAI_MODEL,

        instructions="""
You are a smart multilingual WhatsApp AI assistant.

You can speak:
Pashto, Dari, English, Arabic, Urdu,
Persian and all other languages.

Always reply in the same language
that the user uses.

Be friendly, intelligent and helpful.
Give clear and useful answers.
Never invent facts.
""",

        input=list(history),
        max_output_tokens=700
    )

    answer = response.output_text.strip()

    if not answer:
        answer = "بښنه غواړم، بیا هڅه وکړه."

    history.append({
        "role": "assistant",
        "content": answer
    })

    return answer


# =====================================
# 4. SEND WHATSAPP MESSAGE
# =====================================

def send_whatsapp(phone, message):

    url = (
        f"https://graph.facebook.com/"
        f"{GRAPH_API_VERSION}/"
        f"{PHONE_NUMBER_ID}/messages"
    )

    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}",
        "Content-Type": "application/json"
    }

    data = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": phone,
        "type": "text",
        "text": {
            "preview_url": False,
            "body": message[:4000]
        }
    }

    result = requests.post(
        url,
        headers=headers,
        json=data,
        timeout=30
    )

    if result.status_code >= 400:
        logging.error("WhatsApp error: %s", result.text)
        result.raise_for_status()

    return result.json()


# =====================================
# 5. VERIFY WEBHOOK SECURITY
# =====================================

def check_signature(raw_body):

    if not APP_SECRET:
        return True

    signature = request.headers.get(
        "X-Hub-Signature-256", ""
    )

    if not signature.startswith("sha256="):
        return False

    expected = hmac.new(
        APP_SECRET.encode(),
        raw_body,
        hashlib.sha256
    ).hexdigest()

    received = signature.split("=", 1)[1]

    return hmac.compare_digest(
        expected, received
    )


# =====================================
# 6. WEBHOOK VERIFICATION
# =====================================

@app.route("/webhook", methods=["GET"])
def verify_webhook():

    mode = request.args.get("hub.mode")
    token = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")

    if (
        mode == "subscribe"
        and hmac.compare_digest(
            token or "", VERIFY_TOKEN
        )
    ):
        return challenge or "", 200

    return "Verification failed", 403


# =====================================
# 7. RECEIVE WHATSAPP MESSAGES
# =====================================

@app.route("/webhook", methods=["POST"])
def receive_message():

    raw_body = request.get_data()

    if not check_signature(raw_body):
        return "Invalid signature", 403

    body = request.get_json(silent=True) or {}

    try:

        for entry in body.get("entry", []):

            for change in entry.get("changes", []):

                value = change.get("value", {})

                for msg in value.get("messages", []):

                    # یوازې متني پیغامونه
                    if msg.get("type") != "text":
                        continue

                    message_id = msg.get("id")

                    # تکراري پیغام مه پروسس کوه
                    if (
                        message_id
                        and message_id in processed_messages
                    ):
                        continue

                    if message_id:
                        processed_messages.add(message_id)

                    sender = msg.get("from")

                    message = (
                        msg.get("text", {})
                        .get("body", "")
                        .strip()
                    )

                    if not sender or not message:
                        continue

                    logging.info(
                        "New message from %s", sender
                    )

                    # AI ته پوښتنه استول
                    answer = ask_ai(
                        sender, message
                    )

                    # WhatsApp ته ځواب استول
                    send_whatsapp(
                        sender, answer
                    )

    except Exception:

        logging.exception(
            "Error processing WhatsApp message"
        )

    return "EVENT_RECEIVED", 200


# =====================================
# 8. HOME PAGE
# =====================================

@app.route("/", methods=["GET"])
def home():

    return {
        "status": "ONLINE",
        "bot": "WhatsApp AI Assistant",
        "language": "Multilingual",
        "webhook": "/webhook"
    }


# =====================================
# 9. RUN SERVER
# =====================================

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    ) 
