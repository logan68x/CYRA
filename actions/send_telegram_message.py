import requests

def send_telegram_message(parameters: dict, player=None) -> str:
    receiver = parameters.get("receiver")
    message = parameters.get("message")
    token = parameters.get("token")
    chat_id = parameters.get("chat_id")

    if not token or not chat_id:
        return "Error: Token y Chat ID son necesarios para enviar mensajes a Telegram."

    try:
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        data = {"chat_id": chat_id, "text": f"Mensaje para {receiver}: {message}"}
        response = requests.post(url, data=data, timeout=15)
        if response.status_code == 200:
            return f"Mensaje enviado a Telegram para {receiver} (Chat ID: {chat_id})."
        else:
            return f"Error al enviar mensaje a Telegram: {response.status_code} - {response.text}"
    except Exception as e:
        return f"Error al enviar mensaje a Telegram: {str(e)}"