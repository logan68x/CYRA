"""clima_panel.py — Datos de clima enriquecidos para el panel visual.

Usa Open-Meteo (gratuito, sin API key) con las coordenadas del usuario para dar
temperatura, condición, humedad, viento, sensación térmica, máximas/mínimas y
pronóstico. Incluye recomendaciones generadas según las condiciones actuales.
"""
import json
import urllib.request
import urllib.parse
from datetime import datetime

_UA = "CYRA/1.0"

# Mapa de códigos WMO (Open-Meteo) a condición legible + clave de animación/ícono.
# clave: (texto español, tipo de animación)
_WMO = {
    0:  ("Despejado", "soleado"),
    1:  ("Mayormente despejado", "soleado"),
    2:  ("Parcialmente nublado", "nube-sol"),
    3:  ("Nublado", "nublado"),
    45: ("Niebla", "niebla"),
    48: ("Niebla con escarcha", "niebla"),
    51: ("Llovizna ligera", "lluvia"),
    53: ("Llovizna moderada", "lluvia"),
    55: ("Llovizna intensa", "lluvia"),
    56: ("Llovizna helada", "lluvia"),
    57: ("Llovizna helada intensa", "lluvia"),
    61: ("Lluvia ligera", "lluvia"),
    63: ("Lluvia moderada", "lluvia"),
    65: ("Lluvia fuerte", "lluvia-fuerte"),
    66: ("Lluvia helada", "lluvia"),
    67: ("Lluvia helada fuerte", "lluvia-fuerte"),
    71: ("Nieve ligera", "nieve"),
    73: ("Nieve moderada", "nieve"),
    75: ("Nieve intensa", "nieve"),
    77: ("Granos de nieve", "nieve"),
    80: ("Chubascos ligeros", "lluvia"),
    81: ("Chubascos moderados", "lluvia"),
    82: ("Chubascos violentos", "lluvia-fuerte"),
    85: ("Chubascos de nieve", "nieve"),
    86: ("Chubascos de nieve intensos", "nieve"),
    95: ("Tormenta eléctrica", "tormenta"),
    96: ("Tormenta con granizo", "tormenta"),
    99: ("Tormenta con granizo fuerte", "tormenta"),
}

_DIAS_CORTO = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]


def _condicion(code: int):
    return _WMO.get(int(code), ("Desconocido", "nube-sol"))


def _recomendaciones(temp, code, viento, humedad, uv, prob_lluvia, es_dia):
    """Genera recomendaciones tipo IA según las condiciones."""
    recs = []
    _, anim = _condicion(code)

    if anim in ("lluvia", "lluvia-fuerte", "tormenta"):
        recs.append("Lleva paraguas o impermeable, hay lluvia en el ambiente.")
    if anim == "tormenta":
        recs.append("Hay tormenta eléctrica: evita espacios abiertos y desconecta aparatos sensibles.")
    if prob_lluvia is not None and prob_lluvia >= 50 and anim not in ("lluvia", "lluvia-fuerte", "tormenta"):
        recs.append(f"Alta probabilidad de lluvia ({int(prob_lluvia)}%): mejor lleva paraguas por si acaso.")

    if temp is not None:
        if temp <= 8:
            recs.append("Hace bastante frío: abrígate bien con capas y evita salir sin chaqueta.")
        elif temp <= 15:
            recs.append("Ambiente fresco: una chaqueta ligera te vendrá bien.")
        elif temp >= 32:
            recs.append("Calor intenso: hidrátate con frecuencia y evita el sol del mediodía.")
        elif temp >= 27:
            recs.append("Hace calor: usa ropa ligera y mantente hidratado.")

    if uv is not None and uv >= 6 and es_dia:
        recs.append("Índice UV alto: aplica protector solar y usa gafas de sol.")
    if viento is not None and viento >= 35:
        recs.append("Viento fuerte: asegura objetos sueltos y conduce con precaución.")
    if humedad is not None and humedad >= 85 and (temp or 0) >= 25:
        recs.append("Humedad alta con calor: la sensación será más sofocante, busca lugares ventilados.")

    if anim in ("soleado",) and temp is not None and 18 <= temp <= 27:
        recs.append("Clima agradable: buen momento para actividades al aire libre.")

    if not recs:
        recs.append("Condiciones estables. Nada especial que tener en cuenta por ahora.")
    return recs[:4]


def obtener_clima(lat: str = "", lon: str = "", ciudad: str = "") -> dict:
    """Devuelve un dict enriquecido del clima actual + pronóstico para el panel."""
    # Resolver ubicación por geocoding si se proporcionó una ciudad sin coordenadas
    if ciudad and not (lat and lon):
        try:
            city_clean = ciudad.split(",")[0].strip()
            geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(city_clean)}&count=1&language=es"
            req = urllib.request.Request(geo_url, headers={"User-Agent": _UA})
            with urllib.request.urlopen(req, timeout=5) as resp:
                gdata = json.loads(resp.read().decode("utf-8", "replace"))
                results = gdata.get("results", [])
                if results:
                    lat = str(results[0]["latitude"])
                    lon = str(results[0]["longitude"])
                    ciudad = results[0].get("name", ciudad)
        except Exception:
            pass

    # Resolver ubicación actual si no se dieron lat/lon
    if not (lat and lon):
        try:
            from actions.geolocation import get_current_location
            info = get_current_location()
            lat = lat or info.get("lat", "")
            lon = lon or info.get("lon", "")
            ciudad = ciudad or info.get("location", "") or info.get("city", "")
        except Exception:
            pass
    if not (lat and lon):
        return {"ok": False, "error": "No pude determinar tu ubicación. Usa el botón para recalcularla."}

    try:
        params = urllib.parse.urlencode({
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,"
                       "is_day,precipitation,weather_code,wind_speed_10m",
            "hourly": "precipitation_probability,uv_index",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                     "precipitation_probability_max",
            "timezone": "auto",
            "forecast_days": 6,
            "wind_speed_unit": "kmh",
        })
        url = f"https://api.open-meteo.com/v1/forecast?{params}"
        req = urllib.request.Request(url, headers={"User-Agent": _UA})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as e:
        return {"ok": False, "error": f"No pude obtener el clima: {e}"}

    cur = data.get("current", {})
    code = cur.get("weather_code", 0)
    texto, anim = _condicion(code)
    es_dia = bool(cur.get("is_day", 1))
    temp = cur.get("temperature_2m")
    sensacion = cur.get("apparent_temperature")
    humedad = cur.get("relative_humidity_2m")
    viento = cur.get("wind_speed_10m")

    # Probabilidad de lluvia y UV de la hora actual (del array horario).
    prob_lluvia = None
    uv = None
    try:
        horas = data.get("hourly", {}).get("time", [])
        ahora_iso = datetime.now().strftime("%Y-%m-%dT%H:00")
        if ahora_iso in horas:
            i = horas.index(ahora_iso)
            prob_lluvia = data["hourly"]["precipitation_probability"][i]
            uv = data["hourly"]["uv_index"][i]
    except Exception:
        pass

    # Pronóstico diario.
    pronostico = []
    try:
        d = data.get("daily", {})
        fechas = d.get("time", [])
        for i, f in enumerate(fechas):
            dt = datetime.fromisoformat(f)
            dtxt, danim = _condicion(d["weather_code"][i])
            pronostico.append({
                "dia": "Hoy" if i == 0 else _DIAS_CORTO[dt.weekday()],
                "max": round(d["temperature_2m_max"][i]),
                "min": round(d["temperature_2m_min"][i]),
                "cond": dtxt,
                "anim": danim,
                "prob_lluvia": d.get("precipitation_probability_max", [None] * len(fechas))[i],
            })
    except Exception:
        pass

    recs = _recomendaciones(temp, code, viento, humedad, uv, prob_lluvia, es_dia)

    return {
        "ok": True,
        "ciudad": ciudad or "Tu ubicación",
        "temp": round(temp) if temp is not None else None,
        "sensacion": round(sensacion) if sensacion is not None else None,
        "condicion": texto,
        "anim": anim,
        "es_dia": es_dia,
        "humedad": humedad,
        "viento": round(viento) if viento is not None else None,
        "uv": round(uv) if uv is not None else None,
        "prob_lluvia": prob_lluvia,
        "pronostico": pronostico,
        "recomendaciones": recs,
        "actualizado": datetime.now().strftime("%I:%M %p").lstrip("0"),
    }
