import json
import datetime

def create_instagram_campaign(parameters: dict, player=None) -> str:
    brief = parameters.get("brief", "Campaña general")
    scheduled_at = parameters.get("scheduled_at", datetime.datetime.now().isoformat())
    
    # Simulación de creación de campaña
    campaign_id = f"campaign_{hash(brief)}"
    
    # Lógica compleja de planificación (simulada)
    plan = {
        "campaign_id": campaign_id,
        "brief": brief,
        "scheduled_at": scheduled_at,
        "status": "Draft",
        "strategy": "Engagement y crecimiento de seguidores",
        "content_plan": [
            {"day": 1, "post": "Carrusel de introducción", "objective": "Awareness"},
            {"day": 3, "post": "Reel interactivo", "objective": "Engagement"},
            {"day": 7, "post": "Sorteo", "objective": "Crecimiento"}
        ]
    }
    
    return json.dumps({"status": "success", "message": f"Campaña '{brief}' creada con éxito. ID: {campaign_id}", "plan": plan})