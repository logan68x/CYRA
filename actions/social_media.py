"""Publicación segura y planificación de Instagram para CYRA."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config" / "api_keys.json"
DB_FILE = BASE_DIR / "storage" / "cyra_social.db"
GRAPH_VERSION = "v25.0"
_runner_started = False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_FILE, timeout=30.0)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA busy_timeout=30000")
    except Exception:
        pass
    db.execute("""
        CREATE TABLE IF NOT EXISTS instagram_posts (
            id TEXT PRIMARY KEY, caption TEXT NOT NULL, media_url TEXT NOT NULL,
            media_type TEXT NOT NULL DEFAULT 'IMAGE', status TEXT NOT NULL,
            scheduled_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            published_at TEXT, instagram_media_id TEXT, error TEXT,
            strategy_tag TEXT DEFAULT '', hermes_used INTEGER DEFAULT 0
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS instagram_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, post_id TEXT, event TEXT NOT NULL,
            detail TEXT DEFAULT '', created_at TEXT NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS instagram_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT, captured_at TEXT NOT NULL,
            followers INTEGER DEFAULT 0, media_count INTEGER DEFAULT 0,
            likes INTEGER DEFAULT 0, comments INTEGER DEFAULT 0, raw_json TEXT DEFAULT '{}'
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS instagram_campaigns (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, account TEXT NOT NULL,
            brief TEXT NOT NULL, start_date TEXT NOT NULL, days INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'active', strategy_json TEXT NOT NULL DEFAULT '{}',
            hermes_used INTEGER DEFAULT 0, hermes_advice TEXT DEFAULT '',
            obsidian_path TEXT DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS instagram_plan_items (
            id TEXT PRIMARY KEY, campaign_id TEXT NOT NULL, day_number INTEGER NOT NULL,
            scheduled_date TEXT NOT NULL, format TEXT DEFAULT '', pillar TEXT DEFAULT '',
            topic TEXT NOT NULL, hook TEXT DEFAULT '', caption TEXT DEFAULT '', cta TEXT DEFAULT '',
            hashtags_json TEXT NOT NULL DEFAULT '[]', visual_prompt TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'planned', post_id TEXT, completed_at TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            FOREIGN KEY(campaign_id) REFERENCES instagram_campaigns(id)
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS idx_instagram_plan_date ON instagram_plan_items(scheduled_date)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_instagram_plan_status ON instagram_plan_items(status)")
    db.commit()
    return db


def _config() -> dict[str, Any]:
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    defaults = {
        "enabled": False,
        "ig_user_id": "",
        "access_token": "",
        "expected_username": "",
        "autonomy": "approval_required",
        "use_hermes": True,
        "brand_voice": "Cercana, inteligente, útil y transparente",
        "audience": "Personas interesadas en productividad e inteligencia artificial",
        "topics": "CYRA, productividad, IA práctica, privacidad, automatización",
        "goal": "Construir una comunidad auténtica y demostrar capacidades reales de CYRA",
    }
    defaults.update(data.get("instagram", {}) if isinstance(data.get("instagram"), dict) else {})
    return defaults


def save_instagram_config(values: dict[str, Any]) -> dict[str, Any]:
    cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8")) if CONFIG_FILE.exists() else {}
    current = _config()
    allowed = {"enabled", "ig_user_id", "access_token", "expected_username", "autonomy", "use_hermes", "brand_voice", "audience", "topics", "goal"}
    for key in allowed:
        if key in values:
            current[key] = values[key]
    if current.get("autonomy") not in {"draft_only", "approval_required", "autonomous"}:
        current["autonomy"] = "approval_required"
    cfg["instagram"] = current
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=4), encoding="utf-8")
    safe = dict(current)
    safe["access_token"] = ""
    safe["token_configured"] = bool(current.get("access_token"))
    return {"ok": True, "instagram": safe}


def get_instagram_config() -> dict[str, Any]:
    cfg = _config()
    cfg["access_token"] = ""
    cfg["token_configured"] = bool(_config().get("access_token"))
    cfg["connected"] = bool(_config().get("ig_user_id") and _config().get("access_token"))
    return {"ok": True, "instagram": cfg}


def test_instagram_connection(ig_user_id: str = "", access_token: str = "") -> dict[str, Any]:
    """Valida el token y confirma que pertenece a la cuenta esperada."""
    cfg = _config()
    user_id = str(ig_user_id or cfg.get("ig_user_id") or "").strip()
    token = str(access_token or cfg.get("access_token") or "").strip()
    expected_username = str(cfg.get("expected_username") or "").strip().lstrip("@").lower()
    if not user_id:
        return {"ok": False, "error": "Falta el Instagram Professional User ID."}
    if not token:
        return {"ok": False, "error": "Falta el access token de Instagram."}
    try:
        profile = _graph_get(user_id, {"fields": "id,username,account_type"}, token)
        returned_id = str(profile.get("id") or "").strip()
        username = str(profile.get("username") or "").strip().lstrip("@").lower()
        if returned_id != user_id:
            return {"ok": False, "error": "El token pertenece a un ID de Instagram diferente."}
        if expected_username and username != expected_username:
            return {"ok": False, "error": f"El token corresponde a @{username or 'desconocido'}, no a @{expected_username}."}
        return {
            "ok": True,
            "ig_user_id": returned_id,
            "username": username,
            "account_type": str(profile.get("account_type") or ""),
            "message": f"Conexión verificada con @{username}.",
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _event(db: sqlite3.Connection, post_id: str, event: str, detail: str = "") -> None:
    db.execute("INSERT INTO instagram_events(post_id,event,detail,created_at) VALUES(?,?,?,?)", (post_id, event, detail[:1000], _now()))


def _post_row(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


def generate_comfyui_image_for_post(
    post_id: str,
    prompt: str = "",
    template: str = "cyra_brand",
    reference_image: str = "",
) -> dict[str, Any]:
    """Genera una imagen en ComfyUI para la publicación especificada."""
    with closing(_connect()) as db, db:
        row = db.execute("SELECT * FROM instagram_posts WHERE id=?", (post_id,)).fetchone()
        if not row:
            return {"ok": False, "error": "Borrador no encontrado."}
        post = dict(row)

    image_prompt = str(prompt or "").strip()
    if not image_prompt:
        tag = str(post.get("strategy_tag") or "").strip()
        caption = str(post.get("caption") or "").strip()
        if tag:
            image_prompt = f"High quality Instagram post artwork about {tag}. {caption[:120]}"
        else:
            image_prompt = f"High quality Instagram post visual artwork. {caption[:140]}"

    try:
        from actions.comfyui_bridge import generate_image
        res = generate_image(
            image_prompt,
            aspect_ratio="1:1",
            count=1,
            wait=True,
            template=str(template or "cyra_brand"),
            reference_image=str(reference_image or ""),
        )
        if not res.get("ok"):
            err = res.get("error") or "Error al conectar con ComfyUI."
            return {"ok": False, "error": f"ComfyUI: {err}"}

        files = res.get("files") or []
        if not files:
            return {"ok": False, "error": "ComfyUI no devolvió archivos de imagen generados."}

        generated_path = str(Path(files[0]).resolve())
        with closing(_connect()) as db, db:
            db.execute("UPDATE instagram_posts SET media_url=?, updated_at=? WHERE id=?", (generated_path, _now(), post_id))
            detail = json.dumps({
                "path": generated_path,
                "template": str(template or "cyra_brand"),
                "reference_image": str(reference_image or ""),
                "prompt": image_prompt,
            }, ensure_ascii=False)
            _event(db, post_id, "comfyui_image_generated", detail)

        return {
            "ok": True,
            "post_id": post_id,
            "media_url": generated_path,
            "prompt": image_prompt,
            "template": str(template or "cyra_brand"),
            "images": list_instagram_post_images(post_id).get("images", []),
        }
    except Exception as exc:
        return {"ok": False, "error": f"Excepción en generación ComfyUI: {str(exc)}"}


def generate_comfyui_reel_for_post(
    post_id: str,
    prompt: str = "",
    duration_seconds: float = 5,
    reference_image: str = "",
    narration_text: str = "",
    use_cyra_voice: bool = True,
) -> dict[str, Any]:
    """Genera un Reel y lo asocia al borrador existente sin duplicarlo."""
    with closing(_connect()) as db:
        row = db.execute("SELECT * FROM instagram_posts WHERE id=?", (post_id,)).fetchone()
        if not row:
            return {"ok": False, "error": "Borrador no encontrado."}
        post = dict(row)

    reel_prompt = str(prompt or "").strip()
    if not reel_prompt:
        caption = str(post.get("caption") or "").strip()
        tag = str(post.get("strategy_tag") or "").strip()
        reel_prompt = f"Vertical Instagram Reel about {tag or 'CYRA'}. {caption[:300]}"

    try:
        from actions.instagram_reels import create_instagram_reel
        result = create_instagram_reel({
            "prompt": reel_prompt,
            "caption": str(post.get("caption") or reel_prompt),
            "duration_seconds": duration_seconds,
            "reference_image": str(reference_image or ""),
            "narration_text": str(narration_text or ""),
            "use_cyra_voice": bool(use_cyra_voice),
            "create_draft": False,
            "wait": True,
        })
        if not result.get("ok"):
            return result
        generated_path = str(Path(str(result.get("file") or "")).resolve())
        if not generated_path or not Path(generated_path).is_file():
            return {"ok": False, "error": "ComfyUI no devolvió el MP4 final del Reel."}
        with closing(_connect()) as db, db:
            db.execute(
                "UPDATE instagram_posts SET media_url=?,media_type='REELS',updated_at=?,error='' WHERE id=?",
                (generated_path, _now(), post_id),
            )
            _event(db, post_id, "comfyui_reel_generated", json.dumps({
                "path": generated_path,
                "prompt": reel_prompt,
                "duration_seconds": duration_seconds,
                "reference_image": str(reference_image or ""),
                "narration_text": str(narration_text or ""),
                "voice": result.get("narration", {}),
                "provider": result.get("provider", "comfyui-minimax-h3"),
            }, ensure_ascii=False))
        return {
            **result,
            "ok": True,
            "post_id": post_id,
            "media_url": generated_path,
            "media_type": "REELS",
            "published": False,
            "message": "Reel creado y asociado al borrador actual.",
        }
    except Exception as exc:
        return {"ok": False, "error": f"Excepción en generación de Reel: {str(exc)}"}


def list_instagram_post_images(post_id: str, limit: int = 20) -> dict[str, Any]:
    """Devuelve las imágenes generadas para un borrador sin abandonar Instagram."""
    post_id = str(post_id or "").strip()
    if not post_id:
        return {"ok": False, "error": "Falta el identificador del borrador.", "images": []}
    maximum = max(1, min(int(limit or 20), 50))
    with closing(_connect()) as db:
        post = db.execute("SELECT media_url FROM instagram_posts WHERE id=?", (post_id,)).fetchone()
        if not post:
            return {"ok": False, "error": "Borrador no encontrado.", "images": []}
        rows = db.execute(
            """SELECT event,detail,created_at FROM instagram_events
               WHERE post_id=? AND event IN ('comfyui_image_generated','cyra_gallery_image_attached','instagram_image_removed')
               ORDER BY id DESC LIMIT ?""",
            (post_id, maximum),
        ).fetchall()
    current = str(post["media_url"] or "")
    images: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        detail = str(row["detail"] or "")
        template_name = "cyra_brand"
        prompt = ""
        try:
            payload = json.loads(detail)
            path = str(payload.get("path") or "")
            template_name = str(payload.get("template") or template_name)
            prompt = str(payload.get("prompt") or "")
        except (json.JSONDecodeError, AttributeError):
            path = detail
            template_name = "gallery"
        if not path or path in seen:
            continue
        seen.add(path)
        if row["event"] == "instagram_image_removed" or not Path(path).is_file():
            continue
        images.append({
            "path": path,
            "name": Path(path).name,
            "template": template_name,
            "created_at": row["created_at"],
            "selected": path == current,
            "prompt": prompt,
        })
    if current and current not in seen and Path(current).is_file():
        images.insert(0, {"path": current, "name": Path(current).name, "template": "existing", "created_at": "", "selected": True})
    return {"ok": True, "post_id": post_id, "images": images}


def select_instagram_post_image(post_id: str, image_path: str) -> dict[str, Any]:
    """Selecciona una imagen que ya pertenece al historial del borrador."""
    history = list_instagram_post_images(post_id, 50)
    if not history.get("ok"):
        return history
    allowed = {str(item.get("path") or "") for item in history.get("images", [])}
    selected = str(image_path or "")
    if selected not in allowed:
        return {"ok": False, "error": "La imagen no pertenece a este borrador."}
    with closing(_connect()) as db, db:
        db.execute("UPDATE instagram_posts SET media_url=?,updated_at=? WHERE id=?", (selected, _now(), post_id))
        _event(db, post_id, "comfyui_image_selected", selected)
    return {"ok": True, "post_id": post_id, "media_url": selected}


def remove_instagram_post_image(post_id: str, image_path: str) -> dict[str, Any]:
    """Quita una imagen del historial del post sin borrar el archivo general."""
    history = list_instagram_post_images(post_id, 50)
    if not history.get("ok"):
        return history
    selected = str(image_path or "")
    images = history.get("images", [])
    if selected not in {str(item.get("path") or "") for item in images}:
        return {"ok": False, "error": "La imagen no pertenece a esta publicación."}
    replacement = next((str(item.get("path") or "") for item in images if str(item.get("path") or "") != selected), "")
    with closing(_connect()) as db, db:
        current = db.execute("SELECT media_url FROM instagram_posts WHERE id=?", (post_id,)).fetchone()
        if not current:
            return {"ok": False, "error": "Borrador no encontrado."}
        media_url = replacement if str(current["media_url"] or "") == selected else str(current["media_url"] or "")
        db.execute("UPDATE instagram_posts SET media_url=?,updated_at=? WHERE id=?", (media_url, _now(), post_id))
        _event(db, post_id, "instagram_image_removed", json.dumps({"path": selected}, ensure_ascii=False))
    return {"ok": True, "post_id": post_id, "removed": selected, "media_url": media_url}


def attach_instagram_post_image(post_id: str, image_path: str) -> dict[str, Any]:
    """Asigna al borrador una imagen local previamente validada por la interfaz."""
    post_id = str(post_id or "").strip()
    selected = str(image_path or "").strip()
    if not post_id or not selected or not Path(selected).is_file():
        return {"ok": False, "error": "La imagen seleccionada no está disponible."}
    with closing(_connect()) as db, db:
        post = db.execute("SELECT id FROM instagram_posts WHERE id=?", (post_id,)).fetchone()
        if not post:
            return {"ok": False, "error": "Borrador no encontrado."}
        db.execute("UPDATE instagram_posts SET media_url=?,updated_at=? WHERE id=?", (selected, _now(), post_id))
        _event(db, post_id, "cyra_gallery_image_attached", selected)
    return {"ok": True, "post_id": post_id, "media_url": selected}


def update_instagram_post_caption(item_or_post_id: str, new_caption: str) -> dict[str, Any]:
    """Actualiza el texto/caption de una publicación o borrador."""
    target_id = str(item_or_post_id or "").strip()
    caption_text = str(new_caption or "").strip()
    if not target_id:
        return {"ok": False, "error": "Falta el identificador de la publicación."}
    now = _now()
    updated_post, updated_plan = False, False
    plan_row = None
    with closing(_connect()) as db, db:
        p_row = db.execute("SELECT id FROM instagram_posts WHERE id=?", (target_id,)).fetchone()
        if p_row:
            db.execute("UPDATE instagram_posts SET caption=?, updated_at=? WHERE id=?", (caption_text, now, target_id))
            updated_post = True
            _event(db, target_id, "caption_updated", caption_text[:100])
        plan_row = db.execute("SELECT id, post_id, campaign_id FROM instagram_plan_items WHERE id=? OR post_id=?", (target_id, target_id)).fetchone()
        if plan_row:
            db.execute("UPDATE instagram_plan_items SET caption=?, topic=?, updated_at=? WHERE id=?", (caption_text, caption_text[:100], now, plan_row["id"]))
            updated_plan = True
            if not updated_post and plan_row["post_id"]:
                db.execute("UPDATE instagram_posts SET caption=?, updated_at=? WHERE id=?", (caption_text, now, plan_row["post_id"]))
                updated_post = True
    if updated_plan and plan_row:
        try:
            sync_campaign_to_obsidian(str(plan_row["campaign_id"]))
        except Exception:
            pass
    if not updated_post and not updated_plan:
        return {"ok": False, "error": "No se encontró el borrador ni la planificación para actualizar el texto."}
    return {"ok": True, "id": target_id, "caption": caption_text}


def delete_instagram_post_or_item(target_id: str) -> dict[str, Any]:
    """Elimina una publicación o borrador planificado."""
    target_id = str(target_id or "").strip()
    if not target_id:
        return {"ok": False, "error": "Falta el identificador de la publicación."}
    deleted_post, deleted_plan = False, False
    campaign_id = ""
    with closing(_connect()) as db, db:
        plan_row = db.execute("SELECT id, post_id, campaign_id FROM instagram_plan_items WHERE id=? OR post_id=?", (target_id, target_id)).fetchone()
        if plan_row:
            campaign_id = str(plan_row["campaign_id"] or "")
            linked_post_id = str(plan_row["post_id"] or "")
            db.execute("DELETE FROM instagram_plan_items WHERE id=?", (plan_row["id"],))
            deleted_plan = True
            if linked_post_id:
                db.execute("DELETE FROM instagram_posts WHERE id=?", (linked_post_id,))
                db.execute("DELETE FROM instagram_events WHERE post_id=?", (linked_post_id,))
                deleted_post = True
        post_row = db.execute("SELECT id FROM instagram_posts WHERE id=?", (target_id,)).fetchone()
        if post_row:
            db.execute("DELETE FROM instagram_posts WHERE id=?", (target_id,))
            db.execute("DELETE FROM instagram_events WHERE post_id=?", (target_id,))
            deleted_post = True
    if campaign_id:
        try:
            sync_campaign_to_obsidian(campaign_id)
        except Exception:
            pass
    if not deleted_post and not deleted_plan:
        return {"ok": False, "error": "No se encontró la publicación especificada."}
    return {"ok": True, "id": target_id}


def create_draft(caption: str, media_url: str = "", media_type: str = "IMAGE", scheduled_at: str = "", strategy_tag: str = "", hermes_used: bool = False, auto_generate_image: bool = True) -> dict[str, Any]:
    caption, media_url = str(caption or "").strip(), str(media_url or "").strip()
    if not caption:
        return {"ok": False, "error": "El texto del post no puede estar vacío."}
    local_media = False
    if media_url and not media_url.startswith("https://"):
        try:
            local_media = Path(media_url).expanduser().is_file()
        except (OSError, PermissionError):
            local_media = False

    media_type = str(media_type or "IMAGE").upper()
    if media_type not in {"IMAGE", "REELS"}:
        media_type = "IMAGE"
    post_id, now = uuid.uuid4().hex[:12], _now()

    with closing(_connect()) as db, db:
        db.execute("INSERT INTO instagram_posts(id,caption,media_url,media_type,status,scheduled_at,created_at,updated_at,strategy_tag,hermes_used) VALUES(?,?,?,?,?,?,?,?,?,?)", (post_id, caption, media_url, media_type, "draft", scheduled_at or None, now, now, strategy_tag, int(hermes_used)))
        _event(db, post_id, "draft_created", strategy_tag)

    # Si no se proveyó media_url y auto_generate_image es True, intentar generar en ComfyUI
    if not media_url and auto_generate_image:
        try:
            comfy_res = generate_comfyui_image_for_post(post_id)
            if comfy_res.get("ok"):
                media_url = comfy_res.get("media_url", "")
                local_media = True
        except Exception:
            pass

    return {"ok": True, "message": f"Borrador {post_id} creado.", "post_id": post_id, "media_url": media_url, "status": "draft", "local_media": local_media, "publish_ready": not local_media}


def list_posts(status: str = "", limit: int = 25) -> dict[str, Any]:
    limit = max(1, min(int(limit or 25), 100))
    with closing(_connect()) as db, db:
        if status:
            rows = db.execute("SELECT * FROM instagram_posts WHERE status=? ORDER BY created_at DESC LIMIT ?", (status, limit)).fetchall()
        else:
            rows = db.execute("SELECT * FROM instagram_posts ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return {"ok": True, "posts": [_post_row(row) for row in rows]}


def _campaign_markdown(campaign_id: str) -> tuple[str, str]:
    with closing(_connect()) as db:
        campaign = db.execute("SELECT * FROM instagram_campaigns WHERE id=?", (campaign_id,)).fetchone()
        if not campaign:
            return "", ""
        rows = db.execute(
            """SELECT i.*, p.status AS post_status, p.published_at, p.instagram_media_id
               FROM instagram_plan_items i LEFT JOIN instagram_posts p ON p.id=i.post_id
               WHERE i.campaign_id=? ORDER BY i.day_number""",
            (campaign_id,),
        ).fetchall()
    campaign = dict(campaign)
    strategy = json.loads(campaign.get("strategy_json") or "{}")
    lines = [
        f"## Campaña {campaign['name']}", "",
        f"- **Cuenta:** {campaign['account']}",
        f"- **Inicio:** {campaign['start_date']}",
        f"- **Duración:** {campaign['days']} días",
        f"- **Estado:** {campaign['status']}",
        f"- **Hermes participó:** {'Sí' if campaign['hermes_used'] else 'No'}", "",
        "### Objetivo", "", str(strategy.get("objective") or campaign["brief"]), "",
    ]
    if campaign.get("hermes_advice"):
        lines.extend(["### Aporte de Hermes", "", str(campaign["hermes_advice"]), ""])
    lines.extend(["### Planificación diaria", "", "| Día | Fecha | Formato | Pilar | Tema | Estado |", "|---:|---|---|---|---|---|"])
    for raw in rows:
        item = dict(raw)
        effective = item.get("post_status") or item.get("status") or "planned"
        topic = str(item.get("topic") or "").replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {item['day_number']} | {item['scheduled_date']} | {item['format']} | {item['pillar']} | {topic} | {effective} |")
    lines.extend(["", "### Detalle de piezas", ""])
    for raw in rows:
        item = dict(raw)
        lines.extend([
            f"#### Día {item['day_number']} — {item['scheduled_date']} — {item['format']}", "",
            f"**Tema:** {item['topic']}", "",
            f"**Inicio:** {item.get('hook') or 'A definir'}", "",
            f"**Texto:** {item.get('caption') or 'Pendiente de redacción final'}", "",
            f"**CTA:** {item.get('cta') or 'A definir'}", "",
            f"**Estado:** {item.get('post_status') or item.get('status') or 'planned'}", "",
        ])
    title = f"Instagram - {campaign['start_date']} - {campaign['name']}"
    return title, "\n".join(lines).strip()


def sync_campaign_to_obsidian(campaign_id: str) -> dict[str, Any]:
    title, content = _campaign_markdown(campaign_id)
    if not title:
        return {"ok": False, "error": "Campaña no encontrada."}
    try:
        from actions.obsidian_brain import create_or_update_note
        result = create_or_update_note(
            title, content, folder="15-Projects/Instagram",
            tags=["cyra", "instagram", "calendario-editorial", "campana"],
        )
        if result.get("ok"):
            with closing(_connect()) as db, db:
                db.execute("UPDATE instagram_campaigns SET obsidian_path=?,updated_at=? WHERE id=?", (result.get("path", ""), _now(), campaign_id))
        return result
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def persist_campaign_plan(plan: dict[str, Any], hermes: dict[str, Any] | None = None, link_latest_published: bool = False) -> dict[str, Any]:
    calendar = plan.get("calendar") if isinstance(plan, dict) else None
    if not isinstance(calendar, list) or not calendar:
        return {"ok": False, "error": "El plan no contiene una planificación diaria."}
    campaign_id = str(plan.get("campaign_id") or uuid.uuid4().hex[:12])
    account = str(plan.get("account") or "@cyra.borg")
    brief = str(plan.get("brief") or "Plan editorial de Instagram")
    start_date = str(calendar[0].get("date") or date.today().isoformat())
    details = {int(item.get("day") or 0): item for item in (plan.get("first_week") or []) if isinstance(item, dict)}
    hermes = hermes if isinstance(hermes, dict) else (plan.get("hermes") if isinstance(plan.get("hermes"), dict) else {})
    latest_published = None
    now = _now()
    reused_campaign = False
    with closing(_connect()) as db, db:
        # Deduplicación: si ya existe una campaña activa/pausada con un
        # solapamiento alto de temas y fechas, se reutiliza en vez de crear
        # un calendario duplicado.
        if not plan.get("campaign_id"):
            new_topics = {str((item.get("topic") or "")).strip() for item in calendar if str(item.get("topic") or "").strip()}
            new_dates = {str(item.get("date") or "") for item in calendar if str(item.get("date") or "")}
            for cand in db.execute(
                "SELECT id FROM instagram_campaigns WHERE status IN ('active','paused')",
            ).fetchall():
                existing_rows = db.execute(
                    "SELECT topic, scheduled_date FROM instagram_plan_items WHERE campaign_id=?", (cand["id"],)).fetchall()
                existing_topics = {str(x["topic"] or "").strip() for x in existing_rows if str(x["topic"] or "").strip()}
                existing_dates = {str(x["scheduled_date"] or "") for x in existing_rows if str(x["scheduled_date"] or "")}
                if not existing_topics or not new_topics:
                    continue
                ratio = len(existing_topics & new_topics) / max(1, min(len(existing_topics), len(new_topics)))
                shares_date = bool(new_dates & existing_dates)
                if ratio >= 0.6 and (shares_date or ratio >= 0.9):
                    campaign_id = cand["id"]
                    reused_campaign = True
                    break
        if not campaign_id:
            campaign_id = uuid.uuid4().hex[:12]
        if link_latest_published:
            latest_published = db.execute("SELECT id FROM instagram_posts WHERE status='published' ORDER BY published_at DESC LIMIT 1").fetchone()
        db.execute(
            """INSERT OR REPLACE INTO instagram_campaigns
               (id,name,account,brief,start_date,days,status,strategy_json,hermes_used,hermes_advice,obsidian_path,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (campaign_id, str(plan.get("name") or "Calendario editorial CYRA"), account, brief, start_date, len(calendar), "active",
             json.dumps(plan.get("strategy") or {}, ensure_ascii=False), int(bool(hermes.get("used"))), str(hermes.get("advice") or "")[:8000], "", now, now),
        )
        for index, raw in enumerate(calendar, start=1):
            day_number = int(raw.get("day") or index)
            detail = {**raw, **details.get(day_number, {})}
            post_id = latest_published["id"] if latest_published and day_number == 1 else None
            status = "published" if post_id else "planned"
            item_id = f"{campaign_id}-{day_number:03d}"
            if reused_campaign:
                # El plan ya existía (calendario duplicado): no pisar ningún día
                # existente; solo agregar los que falten.
                db.execute(
                    """INSERT OR IGNORE INTO instagram_plan_items
                       (id,campaign_id,day_number,scheduled_date,format,pillar,topic,hook,caption,cta,hashtags_json,visual_prompt,status,post_id,completed_at,created_at,updated_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (item_id, campaign_id, day_number, str(detail.get("date") or start_date), str(detail.get("format") or "Post"),
                     str(detail.get("pillar") or ""), str(detail.get("topic") or "Contenido CYRA"), str(detail.get("hook") or ""),
                     str(detail.get("caption") or ""), str(detail.get("cta") or ""), json.dumps(detail.get("hashtags") or [], ensure_ascii=False),
                     str(detail.get("visual_prompt") or ""), status, post_id, now if post_id else None, now, now),
                )
                continue
            db.execute(
                """INSERT OR REPLACE INTO instagram_plan_items
                   (id,campaign_id,day_number,scheduled_date,format,pillar,topic,hook,caption,cta,hashtags_json,visual_prompt,status,post_id,completed_at,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (item_id, campaign_id, day_number, str(detail.get("date") or start_date), str(detail.get("format") or "Post"),
                 str(detail.get("pillar") or ""), str(detail.get("topic") or "Contenido CYRA"), str(detail.get("hook") or ""),
                 str(detail.get("caption") or ""), str(detail.get("cta") or ""), json.dumps(detail.get("hashtags") or [], ensure_ascii=False),
                 str(detail.get("visual_prompt") or ""), status, post_id, now if post_id else None, now, now),
            )
    obsidian = sync_campaign_to_obsidian(campaign_id)
    return {"ok": True, "campaign_id": campaign_id, "days": len(calendar), "obsidian": obsidian, "hermes_used": bool(hermes.get("used")),
            "reused": reused_campaign,
            "message": "Se reutilizó la campaña activa que ya empezaba esa fecha; se actualizó su calendario." if reused_campaign else ""}


def list_instagram_schedule(view: str = "today", date_str: str = "", limit: int = 120) -> dict[str, Any]:
    view = str(view or "today").lower()
    selected_date = str(date_str or date.today().isoformat())
    limit = max(1, min(int(limit or 120), 300))
    clauses, params = [], []
    if view == "today":
        clauses.append("i.scheduled_date=?")
        params.append(selected_date)
    elif view == "pending":
        clauses.append("COALESCE(p.status,i.status) NOT IN ('published','rejected','skipped')")
    elif view in {"completed", "done", "realized"}:
        clauses.append("COALESCE(p.status,i.status)='published'")
    with closing(_connect()) as db:
        rows = db.execute(
            f"""SELECT i.*, c.name AS campaign_name, c.account, c.obsidian_path,
                       p.caption AS post_caption, p.media_url, p.media_type, p.status AS post_status,
                       p.created_at AS post_created_at, p.published_at, p.instagram_media_id, p.error
                FROM instagram_plan_items i
                JOIN instagram_campaigns c ON c.id=i.campaign_id
                LEFT JOIN instagram_posts p ON p.id=i.post_id
                WHERE c.status <> 'archived'
                {('AND ' + ' AND '.join(clauses)) if clauses else ''}
                ORDER BY i.scheduled_date ASC, i.day_number ASC LIMIT ?""",
            (*params, limit),
        ).fetchall()
        linked = {row["post_id"] for row in rows if row["post_id"]}
        orphan_rows = db.execute("SELECT * FROM instagram_posts WHERE id NOT IN (SELECT COALESCE(post_id,'') FROM instagram_plan_items) ORDER BY COALESCE(published_at,scheduled_at,created_at) DESC").fetchall()
        counts = {
            "today": db.execute("SELECT COUNT(*) FROM instagram_plan_items i JOIN instagram_campaigns c ON c.id=i.campaign_id WHERE c.status<>'archived' AND i.scheduled_date=?", (selected_date,)).fetchone()[0],
            "pending": db.execute("""SELECT COUNT(*) FROM instagram_plan_items i JOIN instagram_campaigns c ON c.id=i.campaign_id LEFT JOIN instagram_posts p ON p.id=i.post_id WHERE c.status<>'archived' AND COALESCE(p.status,i.status) NOT IN ('published','rejected','skipped')""").fetchone()[0],
            "completed": db.execute("""SELECT COUNT(*) FROM instagram_plan_items i JOIN instagram_campaigns c ON c.id=i.campaign_id LEFT JOIN instagram_posts p ON p.id=i.post_id WHERE c.status<>'archived' AND COALESCE(p.status,i.status)='published'""").fetchone()[0],
            "all": db.execute("SELECT COUNT(*) FROM instagram_plan_items i JOIN instagram_campaigns c ON c.id=i.campaign_id WHERE c.status<>'archived'").fetchone()[0],
        }
    items = []
    for row in rows:
        item = dict(row)
        item.update({
            "record_type": "plan", "id": item["id"],
            "status": item.get("post_status") or item.get("status") or "planned",
            "caption": item.get("post_caption") or item.get("caption") or item.get("topic"),
            "created_at": item.get("post_created_at") or item.get("created_at"),
            "scheduled_at": item.get("scheduled_date"),
            "hermes_used": 0,
        })
        items.append(item)
    for row in orphan_rows:
        post = dict(row)
        day_value = str(post.get("scheduled_at") or post.get("published_at") or post.get("created_at") or "")[:10]
        include = view in {"", "all"} or (view == "today" and day_value == selected_date) or (view == "pending" and post.get("status") not in {"published", "rejected"}) or (view in {"completed", "done", "realized"} and post.get("status") == "published")
        if include and post.get("id") not in linked:
            post.update({"record_type": "post", "post_id": post["id"], "scheduled_date": day_value, "topic": post.get("strategy_tag") or "Publicación", "campaign_name": "Publicaciones anteriores"})
            items.append(post)
    counts["completed"] += sum(1 for row in orphan_rows if row["status"] == "published")
    counts["pending"] += sum(1 for row in orphan_rows if row["status"] not in {"published", "rejected"})
    counts["all"] += len(orphan_rows)
    return {"ok": True, "view": view, "date": selected_date, "items": items[:limit], "counts": counts}


def create_draft_from_plan_item(item_id: str) -> dict[str, Any]:
    with closing(_connect()) as db:
        row = db.execute("SELECT * FROM instagram_plan_items WHERE id=?", (item_id,)).fetchone()
        if not row:
            return {"ok": False, "error": "Elemento de planificación no encontrado."}
        item = dict(row)
        if item.get("post_id"):
            return {"ok": True, "post_id": item["post_id"], "status": item["status"], "existing": True}
    caption = item.get("caption") or f"{item.get('topic')}\n\n{item.get('cta') or '¿Qué función te gustaría conocer?'}"
    draft = create_draft(caption, media_url="", media_type="REELS" if str(item.get("format")).lower() == "reel" else "IMAGE", scheduled_at=f"{item['scheduled_date']}T12:00:00", strategy_tag=item.get("pillar") or "", auto_generate_image=False)
    if draft.get("ok"):
        with closing(_connect()) as db, db:
            db.execute("UPDATE instagram_plan_items SET post_id=?,status='draft',updated_at=? WHERE id=?", (draft["post_id"], _now(), item_id))
        sync_campaign_to_obsidian(item["campaign_id"])
    return draft


def _sync_plan_status_for_post(post_id: str, status: str) -> str:
    """Mantiene calendario y publicación alineados; devuelve la campaña afectada."""
    completed_at = _now() if status == "published" else None
    with closing(_connect()) as db, db:
        row = db.execute("SELECT campaign_id FROM instagram_plan_items WHERE post_id=?", (post_id,)).fetchone()
        if not row:
            return ""
        db.execute(
            "UPDATE instagram_plan_items SET status=?,completed_at=?,updated_at=? WHERE post_id=?",
            (status, completed_at, _now(), post_id),
        )
        return str(row["campaign_id"])


def _set_status(post_id: str, status: str) -> dict[str, Any]:
    if status not in {"approved", "rejected", "draft"}:
        return {"ok": False, "error": "Estado inválido."}
    with closing(_connect()) as db, db:
        row = db.execute("SELECT id FROM instagram_posts WHERE id=?", (post_id,)).fetchone()
        if not row:
            return {"ok": False, "error": "Borrador no encontrado."}
        db.execute("UPDATE instagram_posts SET status=?,updated_at=?,error='' WHERE id=?", (status, _now(), post_id))
        _event(db, post_id, status)
    campaign_id = _sync_plan_status_for_post(post_id, status)
    if campaign_id:
        sync_campaign_to_obsidian(campaign_id)
    return {"ok": True, "post_id": post_id, "status": status}


def _graph_post(path: str, values: dict[str, Any], token: str) -> dict[str, Any]:
    url = f"https://graph.instagram.com/{GRAPH_VERSION}/{path.lstrip('/')}"
    data = urllib.parse.urlencode({**values, "access_token": token}).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode("utf-8")).get("error", {}).get("message", str(exc))
        except Exception:
            detail = str(exc)
        raise RuntimeError(detail) from exc


def _graph_get(path: str, values: dict[str, Any], token: str) -> dict[str, Any]:
    query = urllib.parse.urlencode({**values, "access_token": token})
    request = urllib.request.Request(f"https://graph.instagram.com/{GRAPH_VERSION}/{path.lstrip('/')}?{query}", method="GET")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode("utf-8")).get("error", {}).get("message", str(exc))
        except Exception:
            detail = str(exc)
        raise RuntimeError(detail) from exc


def instagram_insights(limit: int = 25) -> dict[str, Any]:
    cfg = _config()
    if not cfg.get("ig_user_id") or not cfg.get("access_token"):
        return {"ok": False, "error": "Conecte la cuenta profesional de Instagram para consultar métricas."}
    try:
        profile = _graph_get(str(cfg["ig_user_id"]), {"fields": "id,username,followers_count,media_count"}, cfg["access_token"])
        media = _graph_get(f"{cfg['ig_user_id']}/media", {"fields": "id,caption,media_type,timestamp,like_count,comments_count,permalink", "limit": max(1, min(int(limit or 25), 100))}, cfg["access_token"])
        items = media.get("data", [])
        summary = {
            "followers": int(profile.get("followers_count", 0) or 0),
            "media_count": int(profile.get("media_count", 0) or 0),
            "likes": sum(int(item.get("like_count", 0) or 0) for item in items),
            "comments": sum(int(item.get("comments_count", 0) or 0) for item in items),
            "username": profile.get("username", ""), "sample_size": len(items),
        }
        with closing(_connect()) as db, db:
            db.execute("INSERT INTO instagram_metrics(captured_at,followers,media_count,likes,comments,raw_json) VALUES(?,?,?,?,?,?)", (_now(), summary["followers"], summary["media_count"], summary["likes"], summary["comments"], json.dumps({"profile": profile, "media": items}, ensure_ascii=False)))
        return {"ok": True, "summary": summary, "media": items}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def upload_local_media_to_https(file_path: str) -> str:
    path = Path(file_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"No se encontró el archivo de imagen local: {file_path}")

    # Meta Graph API requires JPEG format reliably for feed image posts.
    suffix = path.suffix.lower()
    try:
        from PIL import Image
        import io as _io
        img = Image.open(str(path))
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        buf = _io.BytesIO()
        img.save(buf, format="JPEG", quality=92)
        file_bytes = buf.getvalue()
        upload_name = f"cyra_{uuid.uuid4().hex[:8]}.jpg"
        content_type = "image/jpeg"
    except Exception:
        file_bytes = path.read_bytes()
        upload_name = path.name
        content_type = "image/jpeg" if suffix in (".jpg", ".jpeg") else "image/png"

    # Attempt 1: catbox.moe (Direct CDN URL readable by Meta Graph API crawlers)
    try:
        boundary = "----CYRABoundary" + uuid.uuid4().hex[:8]
        body = bytearray()
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(b'Content-Disposition: form-data; name="reqtype"\r\n\r\nfileupload\r\n')
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(f'Content-Disposition: form-data; name="fileToUpload"; filename="{upload_name}"\r\n'.encode("utf-8"))
        body.extend(f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"))
        body.extend(file_bytes)
        body.extend(f"\r\n--{boundary}--\r\n".encode("utf-8"))

        req = urllib.request.Request(
            "https://catbox.moe/user/api.php",
            data=bytes(body),
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
            }
        )
        with urllib.request.urlopen(req, timeout=35) as resp:
            url = resp.read().decode("utf-8").strip()
            if url.startswith("https://"):
                return url
    except Exception:
        pass

    # Attempt 2: tmpfiles.org fallback
    try:
        boundary = "----CYRAFormBoundary" + uuid.uuid4().hex[:8]
        body = bytearray()
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(f'Content-Disposition: form-data; name="file"; filename="{upload_name}"\r\n'.encode("utf-8"))
        body.extend(f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"))
        body.extend(file_bytes)
        body.extend(f"\r\n--{boundary}--\r\n".encode("utf-8"))

        req = urllib.request.Request(
            "https://tmpfiles.org/api/v1/upload",
            data=bytes(body),
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
            }
        )
        with urllib.request.urlopen(req, timeout=35) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("status") == "success":
                url = data.get("data", {}).get("url", "")
                if "tmpfiles.org/" in url and "/dl/" not in url:
                    url = url.replace("tmpfiles.org/", "tmpfiles.org/dl/")
                return url
    except Exception:
        pass

    raise RuntimeError("Falló el alojamiento público temporal de la imagen.")


def publish_post(post_id: str, force: bool = False) -> dict[str, Any]:
    cfg = _config()
    if not cfg.get("enabled") or not cfg.get("ig_user_id") or not cfg.get("access_token"):
        return {"ok": False, "error": "Conecte una cuenta profesional de Instagram en Configuración → Integraciones."}
    with closing(_connect()) as db, db:
        row = db.execute("SELECT * FROM instagram_posts WHERE id=?", (post_id,)).fetchone()
        if not row:
            plan_row = db.execute("SELECT post_id FROM instagram_plan_items WHERE id=?", (post_id,)).fetchone()
            if plan_row and plan_row["post_id"]:
                row = db.execute("SELECT * FROM instagram_posts WHERE id=?", (plan_row["post_id"],)).fetchone()
                post_id = str(plan_row["post_id"])
        if not row:
            draft_res = create_draft_from_plan_item(post_id)
            if draft_res.get("ok") and draft_res.get("post_id"):
                post_id = str(draft_res["post_id"])
                row = db.execute("SELECT * FROM instagram_posts WHERE id=?", (post_id,)).fetchone()
        if not row:
            return {"ok": False, "error": "Borrador no encontrado."}
        post = dict(row)
        media_url = str(post.get("media_url") or "").strip()
        if not media_url.startswith("https://"):
            if media_url and Path(media_url).expanduser().is_file():
                try:
                    media_url = upload_local_media_to_https(media_url)
                    db.execute("UPDATE instagram_posts SET media_url=? WHERE id=?", (media_url, post_id))
                    post["media_url"] = media_url
                except Exception as exc:
                    return {"ok": False, "error": f"No se pudo subir la imagen local a un servidor público HTTPS: {exc}"}
            else:
                return {"ok": False, "error": "La publicación debe tener una imagen o URL HTTPS pública antes de enviarse a Instagram Meta API."}
        mode = cfg.get("autonomy", "approval_required")
        if mode == "draft_only":
            return {"ok": False, "error": "Instagram está configurado en Solo borradores."}
        if mode == "approval_required" and post["status"] not in {"approved", "draft", "planned", "failed"} and not force:
            return {"ok": False, "error": "Este post necesita aprobación antes de publicarse."}
        if post["status"] == "published":
            return {"ok": True, "post_id": post_id, "media_id": post["instagram_media_id"], "status": "published"}
        try:
            db.execute("UPDATE instagram_posts SET status='approved',updated_at=? WHERE id=?", (_now(), post_id))
            values = {"caption": post["caption"]}
            url_lower = media_url.lower().split("?")[0]
            is_video = any(url_lower.endswith(ext) for ext in (".mp4", ".mov", ".avi", ".webm", ".m4v"))
            if is_video:
                post["media_type"] = "REELS"
                values.update({"media_type": "REELS", "video_url": media_url})
            else:
                post["media_type"] = "IMAGE"
                values["image_url"] = media_url
                db.execute("UPDATE instagram_posts SET media_type='IMAGE' WHERE id=?", (post_id,))

            container = _graph_post(f"{cfg['ig_user_id']}/media", values, cfg["access_token"])
            creation_id = container.get("id")
            if not creation_id:
                raise RuntimeError("Meta no devolvió el identificador del contenedor.")
            if post["media_type"] == "REELS":
                time.sleep(6)
            else:
                time.sleep(4)

            status_code = ""
            for _ in range(12):
                try:
                    c_info = _graph_get(str(creation_id), {"fields": "status_code"}, cfg["access_token"])
                    status_code = str(c_info.get("status_code") or "").upper()
                    if status_code == "FINISHED":
                        break
                    if status_code in ("ERROR", "EXPIRED"):
                        raise RuntimeError(f"El procesamiento del contenedor en Meta falló con estado: {status_code}")
                except RuntimeError:
                    raise
                except Exception:
                    pass
                time.sleep(3)

            if status_code != "FINISHED":
                try:
                    c_info = _graph_get(str(creation_id), {"fields": "status_code"}, cfg["access_token"])
                    status_code = str(c_info.get("status_code") or "").upper()
                except Exception:
                    pass

            if status_code in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Meta no pudo procesar la imagen (estado: {status_code}). Verifica que la imagen sea accesible y cumpla las especificaciones de Instagram.")
            elif status_code != "FINISHED":
                raise RuntimeError(f"Meta aún está procesando la imagen (estado: {status_code or 'IN_PROGRESS'}). Por favor, presiona 'Publicar en Instagram' nuevamente en unos segundos.")

            published = _graph_post(f"{cfg['ig_user_id']}/media_publish", {"creation_id": creation_id}, cfg["access_token"])
            media_id = published.get("id", "")
            db.execute("UPDATE instagram_posts SET status='published',published_at=?,updated_at=?,instagram_media_id=?,error='' WHERE id=?", (_now(), _now(), media_id, post_id))
            _event(db, post_id, "published", media_id)
            db.execute(
                "UPDATE instagram_plan_items SET status='published',completed_at=?,updated_at=? WHERE post_id=?",
                (_now(), _now(), post_id),
            )
            return {"ok": True, "message": "Publicación enviada a Instagram.", "post_id": post_id, "media_id": media_id, "status": "published"}
        except Exception as exc:
            db.execute("UPDATE instagram_posts SET status='failed',updated_at=?,error=? WHERE id=?", (_now(), str(exc)[:1000], post_id))
            _event(db, post_id, "publish_failed", str(exc))
            return {"ok": False, "error": str(exc), "post_id": post_id}


def _generate_campaign(parameters: dict[str, Any]) -> dict[str, Any]:
    try:
        from agent.instagram_growth_agent import build_campaign
        result = build_campaign(parameters, _config())
    except Exception as exc:
        return {"ok": False, "error": f"No se pudo crear la campaña: {exc}"}
    created = []
    for item in result.get("posts", []):
        draft = create_draft(item.get("caption", ""), item.get("media_url", parameters.get("media_url", "")), item.get("media_type", "IMAGE"), item.get("scheduled_at", ""), item.get("pillar", ""), bool(result.get("hermes_used")))
        if draft.get("ok"):
            created.append(draft)
    return {"ok": bool(created), "posts": created, "strategy": result.get("strategy", ""), "hermes_used": bool(result.get("hermes_used")), "error": "" if created else result.get("error", "No se generaron borradores.")}


def social_media(parameters: dict, player=None) -> dict[str, Any] | str:
    platform = str(parameters.get("platform", "instagram")).lower()
    action = str(parameters.get("action", "status")).lower()
    if platform not in {"instagram", "setup"}:
        return {"ok": False, "error": "La automatización disponible actualmente es Instagram."}
    if action in {"setup", "status", "profile"}:
        return get_instagram_config()
    if action in {"draft", "post", "upload_photo", "create_draft"}:
        return create_draft(parameters.get("caption") or parameters.get("text") or parameters.get("content", ""), parameters.get("media_url") or parameters.get("image_url") or parameters.get("image_path", ""), parameters.get("media_type", "IMAGE"), parameters.get("scheduled_at", ""), parameters.get("strategy_tag", ""))
    if action in {"campaign", "autopilot", "plan"}:
        return _generate_campaign(parameters)
    if action in {"queue", "list", "drafts"}:
        return list_posts(parameters.get("status", ""), parameters.get("count", 25))
    if action in {"schedule", "calendar", "planning"}:
        return list_instagram_schedule(parameters.get("view", "today"), parameters.get("date", ""), parameters.get("count", 120))
    if action in {"prepare_plan_item", "materialize"}:
        return create_draft_from_plan_item(str(parameters.get("item_id", "")))
    if action in {"insights", "metrics", "analytics"}:
        return instagram_insights(parameters.get("count", 25))
    if action in {"approve", "approved"}:
        return _set_status(str(parameters.get("post_id", "")), "approved")
    if action in {"reject", "rejected"}:
        return _set_status(str(parameters.get("post_id", "")), "rejected")
    if action in {"delete", "delete_post", "remove", "remove_post"}:
        return delete_instagram_post_or_item(str(parameters.get("post_id") or parameters.get("id") or ""))
    if action in {"update_caption", "edit_caption", "save_caption"}:
        return update_instagram_post_caption(str(parameters.get("post_id") or parameters.get("id") or ""), str(parameters.get("caption") or parameters.get("text") or ""))
    if action in {"generate_image", "comfyui", "create_image"}:
        return generate_comfyui_image_for_post(str(parameters.get("post_id", "")), str(parameters.get("prompt", "")))
    if action in {"create_reel", "generate_reel", "reel"}:
        from actions.instagram_reels import create_instagram_reel
        return create_instagram_reel(parameters)
    if action in {"reel_status", "video_status"}:
        from actions.instagram_reels import reel_capability_status
        return reel_capability_status()
    if action in {"publish", "publish_now"}:
        return publish_post(str(parameters.get("post_id", "")), bool(parameters.get("force", False)))
    if action == "configure":
        return save_instagram_config(parameters)
    return {"ok": False, "error": f"Acción de Instagram no reconocida: {action}"}


def run_due_posts() -> list[dict[str, Any]]:
    cfg = _config()
    if cfg.get("autonomy") != "autonomous" or not cfg.get("enabled"):
        return []
    now = _now()
    with closing(_connect()) as db, db:
        rows = db.execute("SELECT id FROM instagram_posts WHERE status IN ('draft','approved') AND scheduled_at IS NOT NULL AND scheduled_at<=? ORDER BY scheduled_at LIMIT 5", (now,)).fetchall()
    return [publish_post(row["id"]) for row in rows]


def start_social_runner(interval_seconds: int = 60) -> None:
    global _runner_started
    if _runner_started:
        return
    _runner_started = True
    def worker():
        while True:
            try:
                run_due_posts()
            except Exception:
                pass
            time.sleep(max(30, interval_seconds))
    threading.Thread(target=worker, daemon=True, name="CYRA-Instagram").start()
