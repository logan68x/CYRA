"""weather_report.py — Reporte de clima y pronóstico de próximos días para CYRA usando API Keys o proveedores gratuitos."""
import sys
import os
import urllib.request
import urllib.parse
import json
from pathlib import Path


def _get_api_keys() -> dict:
    """Busca y carga api_keys.json desde todas las ubicaciones posibles de forma dinámica."""
    possible_paths = []
    
    # 1. Si está congelado (PyInstaller), probar directorio del ejecutable y _internal
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).parent
        possible_paths.append(exe_dir / "config" / "api_keys.json")
        possible_paths.append(exe_dir / "_internal" / "config" / "api_keys.json")

    # 2. Directorio de datos del proyecto (subiendo desde actions/)
    base_dir = Path(__file__).resolve().parent.parent
    possible_paths.append(base_dir / "config" / "api_keys.json")

    # 3. Directorio de trabajo actual (CWD)
    possible_paths.append(Path.cwd() / "config" / "api_keys.json")

    for p in possible_paths:
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if data and isinstance(data, dict):
                    return data
            except Exception:
                pass
    return {}


def _filter_day_pronostico(pronostico: list, target_day: str) -> dict | None:
    """Filtra el pronóstico para un día específico (ej: 'jueves', 'mañana', 'sábado')."""
    if not target_day or not pronostico:
        return None
    target = target_day.lower().strip()
    
    if "hoy" in target:
        return pronostico[0] if pronostico else None
    if "mañana" in target or "manana" in target:
        return pronostico[1] if len(pronostico) > 1 else None

    dias_norm = {
        "lun": ["lunes", "lun"],
        "mar": ["martes", "mar"],
        "mié": ["miércoles", "miercoles", "mie"],
        "jue": ["jueves", "jue"],
        "vie": ["viernes", "vie"],
        "sáb": ["sábado", "sabado", "sab"],
        "dom": ["domingo", "dom"]
    }
    
    for p in pronostico:
        dia_p = str(p.get("dia", "")).lower()
        for k, v_list in dias_norm.items():
            if any(t in target for t in v_list):
                if k in dia_p or any(v_item in dia_p for v_item in v_list):
                    return p
    return None


def weather_action(parameters: dict, player=None) -> str:
    """Obtiene el reporte del clima actual y el pronóstico de los próximos días desde la API Key del Panel o de Open-Meteo."""
    city = (parameters.get("city") or "").strip()
    target_day = (
        parameters.get("day") or 
        parameters.get("target_day") or 
        parameters.get("date") or 
        parameters.get("dia") or ""
    ).strip()
    
    # Cargar configuración desde api_keys.json
    cfg = _get_api_keys()
    provider = (cfg.get("weather_provider") or "open-meteo").lower().strip()
    api_key = (
        cfg.get("weather_api_key") or
        cfg.get("openweathermap_api_key") or
        cfg.get("openweather_key") or
        cfg.get("weather_key") or ""
    ).strip()
    saved_location = (cfg.get("user_location") or "").strip()

    # Extraer ciudad limpia del config: priorizar parámetro city, luego el campo 3
    # de user_location (ej: "Tucumán 2180, Rosario Centro, Rosario" → "Rosario")
    if not city and saved_location:
        parts = [p.strip() for p in saved_location.split(",")]
        # Buscar la parte que parece un nombre de ciudad (sin números, longitud razonable)
        for part in parts[1:]:  # Saltar la primera parte (puede ser dirección con número)
            clean = part.strip()
            if clean and not any(c.isdigit() for c in clean[:3]) and 3 <= len(clean) <= 30:
                city = clean
                break
        if not city:
            city = parts[0].strip()

    city_query = city or "Rosario"
    city_clean = city_query.split(",")[0].strip() or city_query

    # 1. Obtener reporte vía OpenWeatherMap si hay API Key válida de 32 caracteres
    if api_key and provider == "openweathermap" and len(api_key) == 32:
        try:
            encoded_city = urllib.parse.quote(city_clean)
            
            # Consulta clima actual
            url_cur = f"https://api.openweathermap.org/data/2.5/weather?q={encoded_city}&appid={api_key}&units=metric&lang=es"
            req_cur = urllib.request.Request(url_cur, headers={"User-Agent": "CYRA/2.0"})
            with urllib.request.urlopen(req_cur, timeout=7) as resp:
                data_cur = json.loads(resp.read().decode("utf-8"))

            if data_cur.get("cod") == 200 or data_cur.get("cod") == "200":
                city_name = data_cur.get("name", city_clean)
                main_cur = data_cur.get("main", {})
                temp_act = round(main_cur.get("temp", 0))
                sens_act = round(main_cur.get("feels_like", temp_act))
                hum_act = main_cur.get("humidity")
                viento_act = round(data_cur.get("wind", {}).get("speed", 0) * 3.6)  # m/s a km/h
                cond_act = data_cur.get("weather", [{}])[0].get("description", "despejado").capitalize()

                reporte = f"Clima actual en {city_name}: {temp_act}°C ({cond_act}). Sensación térmica de {sens_act}°C."
                if hum_act is not None:
                    reporte += f" Humedad: {hum_act}%."
                if viento_act:
                    reporte += f" Viento: {viento_act} km/h."

                # Consulta pronóstico 5 días / 3 horas
                pronostico_lista = []
                try:
                    url_fc = f"https://api.openweathermap.org/data/2.5/forecast?q={encoded_city}&appid={api_key}&units=metric&lang=es"
                    req_fc = urllib.request.Request(url_fc, headers={"User-Agent": "CYRA/2.0"})
                    with urllib.request.urlopen(req_fc, timeout=7) as resp:
                        data_fc = json.loads(resp.read().decode("utf-8"))

                    lista = data_fc.get("list", [])
                    if lista:
                        from collections import defaultdict
                        from datetime import datetime

                        dias_map = defaultdict(list)
                        for item in lista:
                            dt_txt = item.get("dt_txt", "")
                            fecha = dt_txt.split(" ")[0] if " " in dt_txt else dt_txt
                            dias_map[fecha].append(item)

                        dias_nombres = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
                        count = 0
                        for fecha, items in dias_map.items():
                            if count >= 6:
                                break
                            temps = [it.get("main", {}).get("temp", 0) for it in items if "main" in it]
                            if not temps:
                                continue
                            t_max = round(max(temps))
                            t_min = round(min(temps))
                            cond_dia = items[len(items) // 2].get("weather", [{}])[0].get("description", "").capitalize()
                            
                            try:
                                dt_obj = datetime.strptime(fecha, "%Y-%m-%d")
                                dia_nombre = "Hoy" if count == 0 else dias_nombres[dt_obj.weekday()]
                            except Exception:
                                dia_nombre = fecha

                            pronostico_lista.append({
                                "dia": dia_nombre,
                                "max": t_max,
                                "min": t_min,
                                "cond": cond_dia,
                                "prob_lluvia": None
                            })
                            count += 1
                except Exception:
                    pass

                # Si el usuario preguntó por un día específico (ej: "jueves", "viernes", "mañana")
                if target_day and pronostico_lista:
                    day_match = _filter_day_pronostico(pronostico_lista, target_day)
                    if day_match:
                        dia_n = day_match.get("dia", target_day.capitalize())
                        p_max = day_match.get("max", "")
                        p_min = day_match.get("min", "")
                        p_cond = day_match.get("cond", "")
                        reporte_dia = f"El pronóstico del clima para el {dia_n} en {city_name} es: máxima de {p_max}°C, mínima de {p_min}°C, {p_cond.lower()}."
                        if player:
                            player.write_log(f"[Clima OpenWeatherMap Día Específico] {reporte_dia}")
                        return reporte_dia

                if pronostico_lista:
                    reporte += "\n\nPronóstico para los próximos días:"
                    for p in pronostico_lista:
                        reporte += f"\n- {p['dia']}: Máx {p['max']}°C / Mín {p['min']}°C, {p['cond']}"

                if player:
                    player.write_log(f"[Clima OpenWeatherMap] {reporte}")
                return reporte
        except Exception:
            pass  # Si falla OpenWeatherMap (key inválida, red, etc.), pasa silenciosamente a Open-Meteo

    # 2. Obtener reporte vía WeatherAPI si está seleccionado y hay API Key
    if api_key and provider == "weatherapi":
        try:
            encoded_city = urllib.parse.quote(city_clean)
            url = f"https://api.weatherapi.com/v1/forecast.json?key={api_key}&q={encoded_city}&days=5&lang=es"
            req = urllib.request.Request(url, headers={"User-Agent": "CYRA/2.0"})
            with urllib.request.urlopen(req, timeout=7) as resp:
                wapi_data = json.loads(resp.read().decode("utf-8"))
            
            curr = wapi_data.get("current", {})
            loc = wapi_data.get("location", {})
            city_name = loc.get("name", city_clean)
            temp_act = round(curr.get("temp_c", 0))
            sens_act = round(curr.get("feels_like_c", temp_act))
            cond_act = curr.get("condition", {}).get("text", "Despejado")
            
            reporte = f"Clima actual en {city_name} (WeatherAPI): {temp_act}°C ({cond_act}). Sensación térmica de {sens_act}°C.\n\nPronóstico para los próximos días:"
            forecast_days = wapi_data.get("forecast", {}).get("forecastday", [])
            for day in forecast_days:
                fecha = day.get("date", "")
                day_info = day.get("day", {})
                tmax = round(day_info.get("maxtemp_c", 0))
                tmin = round(day_info.get("mintemp_c", 0))
                cond = day_info.get("condition", {}).get("text", "")
                reporte += f"\n- {fecha}: Máx {tmax}°C / Mín {tmin}°C, {cond}"
            
            if player:
                player.write_log(f"[Clima WeatherAPI] {reporte}")
            return reporte
        except Exception as e:
            print(f"[Clima] Fallo WeatherAPI: {e}")

    # 3. Motor Gratuito Principal: Open-Meteo (clima_panel.py)
    try:
        from actions.clima_panel import obtener_clima
        
        # Pasar las coordenadas GPS guardadas directamente si están disponibles
        lat_cfg = (cfg.get("user_lat") or "").strip()
        lon_cfg = (cfg.get("user_lon") or "").strip()
        # Usar siempre la ciudad limpia (no la dirección completa)
        ciudad_cfg = city_clean or "Rosario"

        if lat_cfg and lon_cfg:
            info = obtener_clima(lat=lat_cfg, lon=lon_cfg, ciudad=ciudad_cfg)
        else:
            info = obtener_clima(ciudad=ciudad_cfg)
        if info and info.get("ok"):
            ciudad_res = info.get("ciudad", "su ubicación")
            temp_res = info.get("temp")
            sens_res = info.get("sensacion")
            cond_res = info.get("condicion")
            hum_res = info.get("humedad")
            viento_res = info.get("viento")
            pronostico = info.get("pronostico", [])
            recs = info.get("recomendaciones", [])

            # Si el usuario preguntó por un día específico (ej: "jueves", "mañana")
            if target_day and pronostico:
                day_match = _filter_day_pronostico(pronostico, target_day)
                if day_match:
                    dia_n = day_match.get("dia", target_day.capitalize())
                    p_max = day_match.get("max", "")
                    p_min = day_match.get("min", "")
                    p_cond = day_match.get("cond", "")
                    p_prob = day_match.get("prob_lluvia")
                    lluvia_str = f" con una probabilidad de lluvia del {int(p_prob)}%" if p_prob is not None and p_prob > 0 else " sin probabilidad importante de lluvia"
                    reporte_dia = f"El pronóstico del clima para el {dia_n} en {ciudad_res} es: máxima de {p_max}°C, mínima de {p_min}°C, {p_cond.lower()}{lluvia_str}."
                    if player:
                        player.write_log(f"[Clima Día Específico] {reporte_dia}")
                    return reporte_dia

            reporte = f"Clima actual en {ciudad_res}: {temp_res}°C ({cond_res})."
            if sens_res is not None:
                reporte += f" Sensación térmica de {sens_res}°C."
            if hum_res is not None:
                reporte += f" Humedad: {hum_res}%."
            if viento_res is not None:
                reporte += f" Viento: {viento_res} km/h."

            if pronostico:
                reporte += "\n\nPronóstico para los próximos días:"
                for p in pronostico:
                    dia_nombre = p.get("dia", "")
                    p_max = p.get("max", "")
                    p_min = p.get("min", "")
                    p_cond = p.get("cond", "")
                    p_prob = p.get("prob_lluvia")
                    lluvia_str = f" (Lluvia: {int(p_prob)}%)" if p_prob is not None and p_prob > 0 else ""
                    reporte += f"\n- {dia_nombre}: Máx {p_max}°C / Mín {p_min}°C, {p_cond}{lluvia_str}"

            if recs:
                reporte += f"\n\nRecomendación: {recs[0]}"

            if player:
                player.write_log(f"[Clima Open-Meteo] {reporte}")
            return reporte
    except Exception as e:
        print(f"[Clima] Fallo Open-Meteo: {e}")

    # 4. Fallback final a wttr.in
    try:
        encoded_city = urllib.parse.quote(city_clean)
        url = f"https://wttr.in/{encoded_city}?format=%C+%t+%h+%w&lang=es"
        req = urllib.request.Request(url, headers={"User-Agent": "curl/8.0"})
        with urllib.request.urlopen(req, timeout=6) as response:
            data = response.read().decode("utf-8").strip()
        report = f"Clima actual en {city_clean}: {data}"
        if player:
            player.write_log(f"[Clima wttr.in] {report}")
        return report
    except Exception as e:
        msg = f"Señor, no pude conectar con los servicios meteorológicos para {city_clean} en este momento."
        if player:
            player.write_log(f"[Clima] {msg}")
        return msg
