# -*- coding: utf-8 -*-
"""Declaraciones canonicas de herramientas nucleo para Gemini Live y Telegram."""

from __future__ import annotations

import copy

CORE_TOOL_DECLARATIONS = [
    {
        "name": "consultar_tablon_preguntas",
        "description": (
            "Consulta el Tablón de Control Cognitivo de CYRA con las preguntas recientes del usuario, "
            "su hora exacta de formulación y el tilde (✔) con la hora en que fueron respondidas. "
            "Permite a CYRA verificar si ya respondió una pregunta y evitar repeticiones o desvíos."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Cantidad de preguntas recientes a revisar (por defecto 10)."
                }
            }
        }
    },

    {

        "name": "agent_reach",

        "description": (
            "Acceso de solo lectura a internet mediante AgentReach. Úsalo para comprobar sus canales, "
            "leer una página pública, ampliar un titular de la última página leída, leer un RSS/Atom "
            "u obtener subtítulos de un video de YouTube. Después de read_url, si el usuario pide ampliar "
            "'esa noticia' o un titular, usa follow_up con query; no repitas status ni la portada. "
            "No instala componentes, no inicia sesión y no publica contenido."
        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "operation": {

                    "type": "STRING",

                    "enum": ["status", "read_url", "follow_up", "read_rss", "youtube_transcript"],

                    "description": "Operación de lectura que debe realizar AgentReach."

                },

                "url": {

                    "type": "STRING",

                    "description": "URL pública requerida salvo para operation=status."

                },

                "query": {

                    "type": "STRING",

                    "description": (
                        "Tema o titular que se quiere ampliar con operation=follow_up. "
                        "Usa esta operación cuando el usuario diga 'esa noticia', 'amplía eso' o mencione "
                        "un titular de la última página leída; no repitas status ni read_url sobre la portada."
                    )

                },

                "limit": {

                    "type": "INTEGER",

                    "description": "Cantidad máxima de entradas RSS, entre 1 y 25."

                },

                "language": {

                    "type": "STRING",

                    "description": "Idiomas de subtítulos de YouTube, por ejemplo es.*,en.*."

                }

            },

            "required": ["operation"]

        }

    },

    {

        "name": "switch_skill",

        "description": (

            "Cambia el rol o especialidad experta de CYRA 2.0 (ej: Ciberseguridad, Coach Deportiva, "

            "SEO, Community Manager, Soporte Técnico, Ventas, Pedidos, o General).\n"

            "Úsalo cuando el usuario pida cambiar de rol, especialidad o activar un perfil de experto."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "skill": {

                    "type": "STRING",

                    "description": "Nombre de la skill: 'ciberseguridad' | 'coach_deportiva' | 'seo' | 'community_manager' | 'soporte_tecnico' | 'asistente_ventas' | 'asistente_pedidos' | 'general'"

                }

            },

            "required": ["skill"]

        }

    },

    {

        "name": "noticias",

        "description": (

            "Prepara un briefing inteligente de noticias por relevancia personal, país y categoría "
            "(personalizado, general, deportes, finanzas, tecnologia). "
            "Úsalo cuando el usuario pida noticias, titulares o información de actualidad de cualquier país "

            "(ej: 'noticias de Argentina', 'titulares de Estados Unidos', 'noticias de deportes de España')."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "country_code": {

                    "type": "STRING",

                    "description": "Código ISO de 2 letras del país (ej: AR, US, ES, CO, MX, CL, PE, UY, BR, FR, DE, IT) o nombre del país."

                },

                "category": {

                    "type": "STRING",

                    "description": "personalizado | general | deportes | finanzas | tecnologia (por defecto 'personalizado')"
                },

                "limit": {

                    "type": "INTEGER",

                    "description": "Cantidad de noticias a obtener (por defecto 10)"

                }

            },

            "required": ["country_code"]

        }

    },

    {

        "name": "CYRA_ui_control",

        "description": (

            "Control ONLY for CYRA's own interface window and dashboard widgets. "

            "Use ONLY when user explicitly says 'minimize CYRA', 'hide CYRA', or wants to control CYRA widgets.\n"

            "DO NOT use this when user says 'minimize' or 'maximize' without mentioning CYRA — use computer_settings or app_control instead.\n"

            "Widgets disponibles: weather (clima), spotify (música), system (sistema), "

            "notes (notas), todo (tareas), maps (mapas), image (imágenes), camera (cámara)."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {

                    "type": "STRING",

                    "description": "minimize (minimizar ventana de CYRA) | restore (restaurar ventana de CYRA) | show (mostrar widget) | hide (ocultar widget) | hide_all (ocultar todos los widgets) | toggle (alternar widget)"

                },

                "widget": {

                    "type": "STRING",

                    "description": "Nombre del widget (solo para show/hide/toggle): weather | spotify | system | notes | todo | maps | image | camera"

                }

            },

            "required": ["action"]

        }

    },

    {

        "name": "open_app",

        "description": (

            "Opens any application on the computer. "

            "Use this whenever the user asks to open, launch, or start any app, "

            "website, or program. Always call this tool  never just say you opened it."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "app_name": {

                    "type": "STRING",

                    "description": "Exact name of the application (e.g. 'WhatsApp', 'Chrome', 'Spotify')"

                }

            },

            "required": ["app_name"]

        }

    },

    {

        "name": "app_control",

        "description": (

            "Closes, force-closes, minimizes, maximizes, restores, focuses, switches windows, toggles fullscreen, or lists running applications. "

            "Use this whenever the user asks to close, exit, kill, switch to, minimize, maximize, restore, fullscreen, or list any app. "

            "Always call this tool instead of saying you closed something. "

            "For 'cerrá Word' use action='close'. For unresponsive apps use action='kill'. "

            "For 'pasame a Chrome' or 'cambiar a Chrome' use action='focus'. "

            "For 'cambiar ventana' or 'alt tab' use action='switch_window' (no app_name needed). "

            "For 'pantalla completa' use action='fullscreen'. For 'salir de pantalla completa' use action='exit_fullscreen'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {

                    "type": "STRING",

                    "description": "close | kill | minimize | maximize | restore | focus | switch_window | fullscreen | exit_fullscreen | list"

                },

                "app_name": {

                    "type": "STRING",

                    "description": "Name of the app to act on (e.g. 'Word', 'Spotify', 'Chrome'). Not required for action='list' or action='switch_window'."

                }

            },

            "required": ["action"]

        }

    },

    {
        "name": "web_search",
        "description": (
            "Búsquedas web en tiempo real, noticias actualizadas y cotizaciones financieras en vivo. "
            "USAR OBLIGATORIAMENTE para: cotización del oro, bitcoin, criptomonedas, dólar, acciones, "
            "o cuando el usuario pida ampliar/profundizar noticias de actualidad o buscar datos frescos de internet."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query":  {"type": "STRING", "description": "Término o consulta de búsqueda web (ej: 'precio del oro hoy usd', 'cotizacion bitcoin usd', 'noticias de hoy')"},
                "engine": {"type": "STRING", "description": "auto o google; usar google cuando el usuario lo pida expresamente"},
                "mode":   {"type": "STRING", "description": "Modo: search, news, summary, research (investiga y sintetiza con fuentes), extract o compare"},
                "url":    {"type": "STRING", "description": "URL específica a extraer cuando mode='extract'"},
                "items":  {"type": "ARRAY", "items": {"type": "STRING"}, "description": "Lista de ítems a comparar cuando mode='compare'"},
                "aspect": {"type": "STRING", "description": "price | specs | reviews | general para modo comparativo"},
                "save_to_obsidian": {"type": "BOOLEAN", "description": "En mode=research, guardar resumen y fuentes en Obsidian"},
                "title": {"type": "STRING", "description": "Título opcional de la nota de investigación"}
            },
            "required": ["query"]
        }
    },

    {

        "name": "weather_report",

        "description": (

            "Obtiene el reporte del clima actual y el pronóstico de los próximos días o para un día específico (ej: 'jueves', 'mañana', 'sábado'). "

            "SOLO usar para preguntas de clima, temperatura, lluvia, viento, pronóstico meteorológico. "

            "NO usar para: leer archivos, notas, Obsidian, markdown, modificaciones, cambios, documentos, carpetas ni nada que no sea clima."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "city": {"type": "STRING", "description": "Nombre de la ciudad o dejar vacío para usar la ubicación guardada"},

                "day":  {"type": "STRING", "description": "Día específico opcional de la semana o fecha (ej: 'jueves', 'mañana', 'sábado')"}

            },

            "required": []

        }

    },

    {

        "name": "whatsapp",

        "description": (

            "Integración supervisada con WhatsApp Web. "

            "Permite enviar mensajes de texto, imágenes y notas de audio con la voz oficial de CYRA (Kore en español latino). "

            "Para enviar un audio o nota de voz con la voz de CYRA a un contacto o grupo, usar action='send_audio' o action='send' con as_voice=true. "

            "Soporta nombres de contactos, nombres de grupos autorizados (ej: 'Familia', 'Pilates Matador') y números internacionales. "

            "También permite guardar/listar contactos con add_contact y list_contacts."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":    {"type": "STRING",  "description": "send | send_audio | send_image | read | unread | add_contact | list_contacts | delete_contact"},

                "receiver":  {"type": "STRING",  "description": "Nombre del contacto, nombre del grupo o número de teléfono con código de país"},

                "message":   {"type": "STRING",  "description": "Texto del mensaje a enviar o contenido a sintetizar en nota de voz"},

                "as_voice":  {"type": "BOOLEAN", "description": "true para sintetizar y enviar como nota de voz oficial de CYRA (Kore, español latino)"},

                "image_path":{"type": "STRING",  "description": "Ruta de la imagen para send_image"},

                "audio_path":{"type": "STRING",  "description": "Ruta del archivo de audio (.mp3, .ogg, .wav, .m4a) para send_audio"},

                "caption":   {"type": "STRING",  "description": "Descripción de la imagen o audio (opcional)"},

                "count":     {"type": "INTEGER", "description": "Cantidad de mensajes a leer (default: 10)"},

                "name":      {"type": "STRING",  "description": "Nombre del contacto para add_contact/delete_contact"},

                "phone":     {"type": "STRING",  "description": "Número de teléfono con código de país (ej: 5491155551234) para add_contact"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "send_message",

        "description": "Sends a text message via Telegram, Discord, Signal or other messaging platform. For WhatsApp, use the 'whatsapp' tool instead.",

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "receiver":     {"type": "STRING", "description": "Recipient contact name"},

                "message_text": {"type": "STRING", "description": "The message to send"},

                "platform":     {"type": "STRING", "description": "Platform: Telegram, Discord, Signal, Messenger (NOT WhatsApp  use whatsapp tool)"}

            },

            "required": ["receiver", "message_text", "platform"]

        }

    },

    {

        "name": "reminder",

        "description": "Sets a timed reminder using Task Scheduler.",

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "date":    {"type": "STRING", "description": "Date in YYYY-MM-DD format"},

                "time":    {"type": "STRING", "description": "Time in HH:MM format (24h)"},

                "message": {"type": "STRING", "description": "Reminder message text"}

            },

            "required": ["date", "time", "message"]

        }

    },

    {
        "name": "youtube_video",
        "description": (

            "Controls YouTube. Use for: playing videos, summarizing a video's content, "

            "getting video info, or showing trending videos. "

            "IMPORTANT: for action='play' you MUST provide 'query' with what to play "

            "(e.g. the song/video name). NEVER call play with an empty query; if you don't "

            "know what to play, ask the user first."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {"type": "STRING", "description": "play | summarize | get_info | trending (default: play)"},

                "query":  {"type": "STRING", "description": "REQUIRED for play/summarize/get_info: what to search or play on YouTube, e.g. 'Back in Black AC/DC'. Extract it from the user's request."},

                "save":   {"type": "BOOLEAN", "description": "Save summary to Notepad (summarize only)"},

                "region": {"type": "STRING", "description": "Country code for trending e.g. TR, US"},

                "url":    {"type": "STRING", "description": "Video URL for get_info action"},

            },

            "required": ["query"]

        }
    },
    {
        "name": "media_center_control",
        "description": "Controls CYRA's integrated YouTube, streaming and radio player. Use it to open the media center or minimize, restore, maximize, pause, resume or close the current playback.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "open | minimize | restore | maximize | pause | resume | close | list"},
                "source_id": {"type": "STRING", "description": "Optional saved source identifier to play."},
                "source_name": {"type": "STRING", "description": "Optional saved source name; CYRA resolves it locally."}
            },
            "required": ["action"]
        }
    },
    {

        "name": "screen_process",

        "description": (

            "Captures and analyzes the screen or webcam image. "

            "MUST be called when user asks what is on screen, what you see, "

            "analyze my screen, look at camera, etc. "

            "You have NO visual ability without this tool. "

            "After calling this tool, stay SILENT  the vision module speaks directly."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "angle": {"type": "STRING", "description": "'screen' to capture display, 'camera' for webcam. Default: 'screen'"},

                "text":  {"type": "STRING", "description": "The question or instruction about the captured image"}

            },

            "required": ["text"]

        }

    },

    {

        "name": "computer_settings",

        "description": (

            "Controls the computer: volume, brightness, window management of the CURRENT active window (not a specific app), "

            "keyboard shortcuts, typing text on screen, dark mode, WiFi, restart, shutdown, "

            "scrolling, tab management, zoom, screenshots, lock screen, refresh/reload page. "

            "Use for ANY single computer control command. NEVER route to agent_task. "

            "IMPORTANT: to type text, MUST use action='type' and value='<text>'. "

            "IMPORTANT: to minimize/maximize the CURRENT window (no specific app), use action='minimize' or action='maximize'. "

            "If user says a SPECIFIC app name, use app_control instead."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":      {"type": "STRING", "description": "The action to perform"},

                "description": {"type": "STRING", "description": "Natural language description of what to do"},

                "value":       {"type": "STRING", "description": "Optional value: volume level, text to type, etc."}

            },

            "required": []

        }

    },

    {

        "name": "browser_control",

        "description": (

            "Abre y controla el navegador predeterminado del usuario (Chrome, Edge, Firefox, etc.). "

            "Usa esta herramienta cuando el usuario te pida interactuar con la web. "

            "Acciones soportadas: navegar a una URL, buscar en Google, abrir o cerrar pestañas, scrollear, "

            "y controlar reproducción de medios en el navegador (YouTube, etc.). "

            "Para play/pause/siguiente/anterior en YouTube u otro video en el navegador, usar action='media_play_pause', 'media_next', 'media_prev'. "

            "Para saber qué se está reproduciendo, usar action='media_info'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":      {"type": "STRING", "description": "Acciones permitidas: open_browser | go_to | search | new_tab | close_tab | scroll | media_play_pause | media_next | media_prev | media_info | media_fullscreen | media_mute"},

                "url":         {"type": "STRING", "description": "URL para las acciones go_to o new_tab"},

                "query":       {"type": "STRING", "description": "Término de búsqueda para la acción search"},

                "direction":   {"type": "STRING", "description": "Dirección de scroll: up | down (solo para scroll)"}

            },

            "required": ["action"]

        }

    },

    {

        "name": "visual_click",

        "description": (

            "Utiliza Visión Espacial para encontrar y hacer clic en un elemento de la pantalla. "

            "IMPORTANTE: La descripción debe ser lo más específica y visual posible. "

            "Incluir ubicación relativa (arriba, abajo, esquina, centro, barra lateral), "

            "color, forma, texto visible, y contexto de la app. "

            "BUENO: 'el botón azul Send en la esquina inferior derecha del chat de WhatsApp' "

            "BUENO: 'la X de cerrar en la esquina superior derecha de la ventana de Chrome' "

            "BUENO: 'el ícono de Spotify en la barra de tareas de Windows en la parte inferior' "

            "MALO: 'botón enviar' (demasiado vago) "

            "MALO: 'Inicio' (sin contexto visual)"

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "element_description": {

                    "type": "STRING",

                    "description": (

                        "Descripción DETALLADA y VISUAL del elemento. Incluir: "

                        "1) Qué es (botón, ícono, link, tab, campo de texto) "

                        "2) Texto visible o etiqueta "

                        "3) Ubicación en pantalla (arriba/abajo/izquierda/derecha/centro, en qué app/ventana) "

                        "4) Color o forma si es relevante. "

                        "Ejemplo: 'the close X button in the top-right corner of the Brave browser window'"

                    )

                }

            },

            "required": ["element_description"]

        }

    },

    {

        "name": "sleep_mode",

        "description": "Entra en modo suspensión. Desactiva el micrófono para la IA hasta que el usuario diga 'Oye CYRA' o 'CYRA' localmente.",

        "parameters": {

            "type": "OBJECT",

            "properties": {}

        }

    },

    {

        "name": "file_controller",

        "description": (

            "Manages files and folders on the local PC: find/search, list, create_file, create_folder, "

            "delete (to recycle bin), move, copy, rename, read, write, edit, info, largest, disk_usage. "

            "ALWAYS use this tool for file operations — NEVER use terminal commands like 'find', 'dir' or 'ls' for files. "

            "USE THIS TOOL when the user asks to read, list or check files in Obsidian, the Obsidian Vault, "

            "markdown notes, .md files, or recent changes in ObsidianVault. "

            "The Obsidian Vault is located at: C:/Users/mabda/Documents/ObsidianVault "

            "For latest indexed files use action='recent_indexed' and count=5: it reads actual indexing timestamps, titles and summaries. "
            "To answer a new topic about CYRA, Hermes, or a local component, use action='search_indexed', name=current topic, count=3. "

            "Then for each .md file, use action='read' to get its content. "

            "To locate a file use action='find' with name (and optional path like 'desktop'); it searches recursively "

            "with fuzzy matching. move/copy/delete/rename/read auto-find the file if the exact path is not given. "

            "Paths accept shortcuts: desktop, escritorio, downloads, descargas, documents, documentos, home. "

            "'~' is expanded correctly. Search ignores accents/case (buscar 'acción' encuentra 'Accion'). "

            "If no exact match, it suggests similar files instead of failing. "

            "find, delete, move, copy and *_many work on BOTH files AND folders (search by name). "

            "To move/copy/delete MANY items about a topic at once, use move_many/copy_many/delete_many "

            "with name=topic (e.g. name='documentos prueba' or name='baruch') — do NOT loop or use agent_task. "

            "*_many only affects items in the DIRECT level of the folder (never pulls things out of "

            "subfolders) and only clear matches. If more than 6 match, it lists them and asks to "

            "confirm=true before proceeding. "

            "To move a file into a folder, pass the folder as destination."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":      {"type": "STRING", "description": "find | list | recent_indexed | search_indexed | create_file | create_folder | delete (papelera) | move | copy | rename | read | write | edit | largest | disk_usage | info | move_many | copy_many | delete_many"},

                "path":        {"type": "STRING", "description": "File/folder path or shortcut: desktop, downloads, documents, home"},

                "destination": {"type": "STRING", "description": "Destination path for move/copy"},

                "new_name":    {"type": "STRING", "description": "New name for rename"},

                "content":     {"type": "STRING", "description": "Content for create_file/write"},

                "name":        {"type": "STRING", "description": "File name to search for"},

                "extension":   {"type": "STRING", "description": "File extension to search (e.g. .pdf)"},

                "count":       {"type": "INTEGER", "description": "Number of results for largest"},

                "old_text":    {"type": "STRING",  "description": "Texto a reemplazar (para edit)"},

                "new_text":    {"type": "STRING",  "description": "Nuevo texto o contenido (para edit)"},

                "mode":        {"type": "STRING",  "description": "replace | append | prepend | overwrite (para edit)"},

                "confirm":     {"type": "BOOLEAN", "description": "true para confirmar eliminaciones"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "desktop_control",

        "description": (

            "Controls the desktop: wallpaper, organize, clean, list, stats. "

            "When the user says to use a file from a directory (e.g. 'el archivo X del escritorio'), "

            "use search_name + search_path to auto-find the file before applying the action."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":      {"type": "STRING", "description": "wallpaper | wallpaper_url | organize | clean | list | stats | task"},

                "path":        {"type": "STRING", "description": "Image path for wallpaper"},

                "url":         {"type": "STRING", "description": "Image URL for wallpaper_url"},

                "mode":        {"type": "STRING", "description": "by_type or by_date for organize"},

                "task":        {"type": "STRING", "description": "Natural language desktop task"},

                "search_name": {"type": "STRING", "description": "Filename to search for in a directory (auto-finds full path)"},

                "search_path": {"type": "STRING", "description": "Directory to search: desktop, downloads, documents, pictures, home (default: desktop)"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "code_helper",

        "description": (

            "Writes, edits, explains, runs, or builds code files. "

            "Use action='show' when the user only wants to SEE the code in chat "

            "(says 'dame', 'muéstrame', 'pásame el código'). "

            "Use action='write' when the user wants to CREATE/SAVE a file "

            "(says 'creá', 'guardá', 'creame el archivo')."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":      {"type": "STRING", "description": "show (only display, no save) | write | edit | explain | run | build | auto (default: auto)"},

                "description": {"type": "STRING", "description": "What the code should do or what change to make"},

                "language":    {"type": "STRING", "description": "Programming language (default: python)"},

                "output_path": {"type": "STRING", "description": "Where to save the file"},

                "file_path":   {"type": "STRING", "description": "Path to existing file for edit/explain/run/build"},

                "code":        {"type": "STRING", "description": "Raw code string for explain"},

                "args":        {"type": "STRING", "description": "CLI arguments for run/build"},

                "timeout":     {"type": "INTEGER", "description": "Execution timeout in seconds (default: 30)"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "dev_agent",

        "description": "Builds complete multi-file projects from scratch: plans, writes files, installs deps, opens VSCode, runs and fixes errors.",

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "description":  {"type": "STRING", "description": "What the project should do"},

                "language":     {"type": "STRING", "description": "Programming language (default: python)"},

                "project_name": {"type": "STRING", "description": "Optional project folder name"},

                "timeout":      {"type": "INTEGER", "description": "Run timeout in seconds (default: 30)"},

            },

            "required": ["description"]

        }

    },

    {

        "name": "agent_task",

        "description": (

            "Executes complex multi-step tasks requiring multiple different tools. "

            "Examples: 'research X and save to file', 'find and organize files'. "

            "DO NOT use for single commands. NEVER use for Steam/Epic  use game_updater."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "goal":     {"type": "STRING", "description": "Complete description of what to accomplish"},

                "priority": {"type": "STRING", "description": "low | normal | high (default: normal)"}

            },

            "required": ["goal"]

        }

    },

    {

        "name": "computer_control",

        "description": "Direct computer control: type, click, hotkeys, scroll, move mouse, screenshots, find elements on screen.",

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":      {"type": "STRING", "description": "type | smart_type | click | double_click | right_click | hotkey | press | scroll | move | copy | paste | screenshot | wait | clear_field | focus_window | screen_find | screen_click | random_data | user_data"},

                "text":        {"type": "STRING", "description": "Text to type or paste"},

                "x":           {"type": "INTEGER", "description": "X coordinate"},

                "y":           {"type": "INTEGER", "description": "Y coordinate"},

                "keys":        {"type": "STRING", "description": "Key combination e.g. 'ctrl+c'"},

                "key":         {"type": "STRING", "description": "Single key e.g. 'enter'"},

                "direction":   {"type": "STRING", "description": "up | down | left | right"},

                "amount":      {"type": "INTEGER", "description": "Scroll amount (default: 3)"},

                "seconds":     {"type": "NUMBER",  "description": "Seconds to wait"},

                "title":       {"type": "STRING",  "description": "Window title for focus_window"},

                "description": {"type": "STRING",  "description": "Element description for screen_find/screen_click"},

                "type":        {"type": "STRING",  "description": "Data type for random_data"},

                "field":       {"type": "STRING",  "description": "Field for user_data: name|email|city"},

                "clear_first": {"type": "BOOLEAN", "description": "Clear field before typing (default: true)"},

                "path":        {"type": "STRING",  "description": "Save path for screenshot"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "game_updater",

        "description": (

            "THE ONLY tool for ANY Steam or Epic Games request. "

            "Use for: installing, downloading, updating games, listing installed games, "

            "checking download status, scheduling updates. "

            "ALWAYS call directly for any Steam/Epic/game request. "

            "NEVER use agent_task, browser_control, or web_search for Steam/Epic."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":    {"type": "STRING",  "description": "update | install | list | download_status | schedule | cancel_schedule | schedule_status (default: update)"},

                "platform":  {"type": "STRING",  "description": "steam | epic | both (default: both)"},

                "game_name": {"type": "STRING",  "description": "Game name (partial match supported)"},

                "app_id":    {"type": "STRING",  "description": "Steam AppID for install (optional)"},

                "hour":      {"type": "INTEGER", "description": "Hour for scheduled update 0-23 (default: 3)"},

                "minute":    {"type": "INTEGER", "description": "Minute for scheduled update 0-59 (default: 0)"},

                "shutdown_when_done": {"type": "BOOLEAN", "description": "Shut down PC when download finishes"},

            },

            "required": []

        }

    },

    {

        "name": "flight_finder",

        "description": "Searches Google Flights and speaks the best options.",

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "origin":      {"type": "STRING",  "description": "Departure city or airport code"},

                "destination": {"type": "STRING",  "description": "Arrival city or airport code"},

                "date":        {"type": "STRING",  "description": "Departure date (any format)"},

                "return_date": {"type": "STRING",  "description": "Return date for round trips"},

                "passengers":  {"type": "INTEGER", "description": "Number of passengers (default: 1)"},

                "cabin":       {"type": "STRING",  "description": "economy | premium | business | first"},

                "save":        {"type": "BOOLEAN", "description": "Save results to Notepad"},

            },

            "required": ["origin", "destination", "date"]

        }

    },

    {

        "name": "shutdown_CYRA",

        "description": (

            "CRITICAL: Shuts down and closes the CYRA application completely. "

            "Call this ONLY when the user EXPLICITLY and UNAMBIGUOUSLY gives a direct command to close, exit, or terminate the application "

            "(e.g. 'apaga CYRA', 'cerrar el programa', 'apágate', 'cerrar la aplicación', 'salir de cyra'). "

            "NEVER call this tool during normal conversation, answering questions, expanding news or topics, "

            "nor when the user says polite phrases like 'gracias', 'hasta luego', or 'chau'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "user_command": {

                    "type": "STRING",

                    "description": "The exact user phrase requesting the shutdown command."

                }

            },

            "required": ["user_command"]

        }

    },

    {

        "name": "get_current_time",

        "description": (

            "Returns the exact real-time local system clock, including 24-hour time, 12-hour time, date, day of the week, and timezone. "

            "Call this tool whenever the user asks for the current time, date, day of week, or when an alarm/reminder requires telling the time."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {}

        }

    },

    {

    "name": "file_processor",

    "description": (

        "Processes any file that the user has uploaded or dropped onto the interface. "

        "Use this when the user refers to an uploaded file and wants an action on it. "

        "Supports: images (describe/ocr/resize/compress/convert), "

        "PDFs (summarize/extract_text/to_word), "

        "Word docs & text files (summarize/fix/reformat/translate), "

        "CSV/Excel (analyze/stats/filter/sort/convert), "

        "JSON/XML (validate/format/analyze), "

        "code files (explain/review/fix/optimize/run/document/test), "

        "audio (transcribe/trim/convert/info), "

        "video (trim/extract_audio/extract_frame/compress/transcribe/info), "

        "archives (list/extract), "

        "presentations (summarize/extract_text). "

        "ALWAYS call this tool when a file has been uploaded and the user gives a command about it. "

        "If the user's command is ambiguous, pick the most logical action for that file type."

    ),

    "parameters": {

        "type": "OBJECT",

        "properties": {

            "file_path": {

                "type": "STRING",

                "description": "Full path to the uploaded file. Leave empty to use the currently uploaded file."

            },

            "action": {

                "type": "STRING",

                "description": (

                    "What to do with the file. Examples by type:\n"

                    "image: describe | ocr | resize | compress | convert | info\n"

                    "pdf: summarize | extract_text | to_word | info\n"

                    "docx/txt: summarize | fix | reformat | translate_hint | word_count | to_bullet\n"

                    "csv/excel: analyze | stats | filter | sort | convert | info\n"

                    "json: validate | format | analyze | to_csv\n"

                    "code: explain | review | fix | optimize | run | document | test\n"

                    "audio: transcribe | trim | convert | info\n"

                    "video: trim | extract_audio | extract_frame | compress | transcribe | info | convert\n"

                    "archive: list | extract\n"

                    "pptx: summarize | extract_text | analyze"

                )

            },

            "instruction": {

                "type": "STRING",

                "description": "Free-form instruction if action doesn't cover it. E.g. 'translate this to Turkish', 'find all email addresses'"

            },

            "format": {

                "type": "STRING",

                "description": "Target format for conversion. E.g. 'mp3', 'pdf', 'csv', 'png'"

            },

            "width":     {"type": "INTEGER", "description": "Target width for image resize"},

            "height":    {"type": "INTEGER", "description": "Target height for image resize"},

            "scale":     {"type": "NUMBER",  "description": "Scale factor for image resize (e.g. 0.5)"},

            "quality":   {"type": "INTEGER", "description": "Quality 1-100 for image/video compress"},

            "start":     {"type": "STRING",  "description": "Start time for trim: seconds or HH:MM:SS"},

            "end":       {"type": "STRING",  "description": "End time for trim: seconds or HH:MM:SS"},

            "timestamp": {"type": "STRING",  "description": "Timestamp for video frame extraction HH:MM:SS"},

            "column":    {"type": "STRING",  "description": "Column name for CSV filter/sort"},

            "value":     {"type": "STRING",  "description": "Filter value for CSV filter"},

            "condition": {"type": "STRING",  "description": "Filter condition: equals|contains|gt|lt"},

            "ascending": {"type": "BOOLEAN", "description": "Sort order for CSV sort (default: true)"},

            "save":      {"type": "BOOLEAN", "description": "Save result to file (default: true)"},

            "destination": {"type": "STRING", "description": "Output folder for archive extract"},

        },

        "required": []

    }

},

    {

        "name": "google_calendar",

        "description": (

            "Manages the user's Google Calendar: create, list, edit, or delete events. "

            "Use for ANY request about calendar events, appointments, reminders with dates, "

            "scheduling meetings, or checking what's coming up. "

            "ALWAYS call this tool for calendar requests  never simulate. "

            "For 'list': shows upcoming events. "

            "For 'create': needs summary and start (end defaults to +1h). "

            "For 'edit'/'delete': needs event_id (get it from 'list' first)."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":      {"type": "STRING",  "description": "list | create | edit | delete"},

                "summary":     {"type": "STRING",  "description": "Event title/name"},

                "start":       {"type": "STRING",  "description": "Start date/time: ISO, YYYY-MM-DD HH:MM, or DD/MM/YYYY HH:MM"},

                "end":         {"type": "STRING",  "description": "End date/time (optional  defaults to start + 1 hour)"},

                "description": {"type": "STRING",  "description": "Event notes or description"},

                "location":    {"type": "STRING",  "description": "Event location"},

                "event_id":    {"type": "STRING",  "description": "Event ID (first 8 chars from list) for edit/delete"},

                "days_ahead":  {"type": "INTEGER", "description": "Days to look ahead for list (default: 7)"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "spotify_control",

        "description": (

            "Control de Spotify (reproducir, pausar, siguiente, anterior, volumen, buscar música). "

            "Llamar a esta herramienta ÚNICAMENTE cuando el usuario pida EXPLÍCITAMENTE reproducir música, canciones, o controlar Spotify "

            "(ej: 'pon música', 'reproduce soda stereo', 'pausa spotify', 'siguiente canción', 'sube el volumen'). "

            "NUNCA llamar esta herramienta por números aislados, palabras sueltas o cuando no haya una petición clara de música."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {"type": "STRING", "description": "play | pause | resume | next | previous | volume | shuffle | repeat | current | search | like | devices | playlist"},

                "query":  {"type": "STRING", "description": "Búsqueda para play/search: canción, artista, álbum o playlist"},

                "type":   {"type": "STRING", "description": "track | album | playlist | artist (default: track)"},

                "value":  {"type": "STRING", "description": "Valor para volume (0-100), shuffle (true/false), repeat (off/track/context)"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "rgb_control",

        "description": (

            "Controla las luces RGB de periféricos y componentes de la PC (teclado, mouse, GPU, RAM, etc.). "

            "Requiere OpenRGB corriendo con servidor SDK activado. "

            "Usar para: cambiar color, apagar, brillo, efectos, arco iris."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":     {"type": "STRING", "description": "set_color | off | brightness | effect | rainbow | list"},

                "color":      {"type": "STRING", "description": "Color: nombre (rojo, azul, verde, blanco…) o hex #RRGGBB"},

                "brightness": {"type": "INTEGER", "description": "Brillo 0-100 (default: 100)"},

                "device":     {"type": "STRING", "description": "Filtro por nombre de dispositivo (opcional, aplica a todos si se omite)"},

                "effect":     {"type": "STRING", "description": "Nombre del efecto para la acción effect"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "scheduler",

        "description": (

            "Crea, lista, elimina o ejecuta automatizaciones programadas (tareas recurrentes). "

            "Ejemplos: backup diario, notificaciones, scripts automáticos. "

            "Usar para CUALQUIER pedido de 'todos los días a las X', 'cada semana', 'automatizar'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":           {"type": "STRING",  "description": "list | create | delete | enable | disable | run_now"},

                "name":             {"type": "STRING",  "description": "Nombre descriptivo de la tarea"},

                "frequency":        {"type": "STRING",  "description": "daily | weekly | interval | once"},

                "hour":             {"type": "INTEGER", "description": "Hora de ejecución (0-23)"},

                "minute":           {"type": "INTEGER", "description": "Minuto de ejecución (0-59)"},

                "weekday":          {"type": "STRING",  "description": "Día de la semana para frequency=weekly"},

                "interval_minutes": {"type": "INTEGER", "description": "Intervalo en minutos para frequency=interval"},

                "task_action":      {"type": "STRING",  "description": "backup | file_controller | notify | custom_script | browser_control"},

                "task_parameters":  {"type": "OBJECT",  "description": "Parámetros de la tarea (source, destination para backup, etc.)"},

                "task_id":          {"type": "STRING",  "description": "ID de la tarea (primeros 6 chars) para delete/enable/disable/run_now"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "google_drive",

        "description": (

            "Gestiona Google Drive. Usar para cualquier pedido sobre Google Drive. "

            "Para 'abre Google Drive' o 'muéstrame mi Drive' usa action='open' (abre Drive en el "

            "navegador). Para buscar dentro de Drive usa action='search' con 'query'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":      {"type": "STRING", "description": "open (abrir Drive en el navegador) | search | upload | download | create_folder | delete | share | info"},

                "folder_id":   {"type": "STRING", "description": "ID de la carpeta (default: root)"},

                "file_id":     {"type": "STRING", "description": "ID del archivo para download/delete/share/info"},

                "path":        {"type": "STRING", "description": "Ruta local para upload"},

                "name":        {"type": "STRING", "description": "Nombre de la nueva carpeta"},

                "query":       {"type": "STRING", "description": "Término de búsqueda"},

                "destination": {"type": "STRING", "description": "Carpeta local de destino para download"},

                "email":       {"type": "STRING", "description": "Email para compartir"},

                "role":        {"type": "STRING", "description": "reader | writer | commenter"},

                "confirm":     {"type": "BOOLEAN", "description": "true para confirmar eliminación"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "gmail_control",

        "description": (

            "Gestiona Gmail: abrir en navegador, leer bandeja, leer correo, enviar, responder, buscar, archivar, eliminar. "

            "SIEMPRE usar para cualquier pedido sobre correo electrónico o Gmail. "

            "Si el usuario dice 'ABRE/ABRIR mi correo', 'muéstrame Gmail' o 'abre Gmail', usa action='open' "

            "(abre Gmail en el navegador). Si dice 'léeme/revisa/qué correos tengo', usa action='inbox'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":     {"type": "STRING",  "description": "open (abrir Gmail en el navegador) | inbox (leer bandeja por API) | read | send | reply | search | archive | delete | mark_read | labels"},

                "count":      {"type": "INTEGER", "description": "Cantidad de correos a listar/buscar (default: 5)"},

                "message_id": {"type": "STRING",  "description": "ID del mensaje para read/reply/archive/delete/mark_read"},

                "to":         {"type": "STRING",  "description": "Destinatario para send"},

                "subject":    {"type": "STRING",  "description": "Asunto para send"},

                "body":       {"type": "STRING",  "description": "Cuerpo del correo para send/reply"},

                "query":      {"type": "STRING",  "description": "Búsqueda Gmail para search (ej: 'from:juan', 'subject:factura')"},

                "confirm":    {"type": "BOOLEAN", "description": "true para confirmar eliminación"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "google_maps",

        "description": (

            "Muestra rutas, busca lugares cercanos y marca ubicaciones en Google Maps. "

            "La ubicación del usuario ya está guardada en el sistema, SIEMPRE se usa como origen/referencia. "

            "NO necesitas preguntar la ubicación del usuario. "

            "ACCIONES:\n"

            "• directions: ruta a un lugar ESPECÍFICO (dirección exacta, nombre con ubicación conocida)\n"

            "• directions_nearest: ruta al MÁS CERCANO de un tipo (ej: 'al D1 más cercano', 'a la farmacia más cerca'). "

            "SIEMPRE usar esta acción cuando el usuario diga 'más cercano', 'que me quede más cerca', 'el que esté más cerca'\n"

            "• search/nearby/explore: mostrar TODOS los de un tipo marcados en el mapa con pins\n"

            "• place: mostrar un lugar específico con marcador\n"

            "FLUJO TÍPICO: usuario pide buscar -> se muestran todos -> usuario pide ruta al más cercano -> usar directions_nearest"

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":      {"type": "STRING", "description": "directions (ruta a lugar específico) | directions_nearest (ruta al MÁS CERCANO de un tipo) | search (buscar todos cerca) | nearby (lo más cercano con pins) | explore (explorar zona) | place (mostrar lugar)"},

                "origin":      {"type": "STRING", "description": "Punto de partida (opcional, usa ubicación guardada por defecto)"},

                "destination": {"type": "STRING", "description": "Destino específico para directions (dirección exacta o nombre del lugar)"},

                "mode":        {"type": "STRING", "description": "car | walk | bike | transit. Default: car"},

                "query":       {"type": "STRING", "description": "Qué buscar o a qué tipo ir: nombre (D1, Éxito), categoría (farmacias, bancos, restaurantes)"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "rules_engine",

        "description": (

            "Motor de automatizaciones y alertas inteligentes. "

            "USAR SIEMPRE cuando el usuario pida: 'cuando diga X hacé Y', 'cada vez que diga X', "

            "'si digo X abrí/poné/hacé Y', 'quiero que cuando diga X...'. "

            "Soporta: phrase triggers (frase -> acción), time triggers (hora -> acción), alertas. "

            "Listar, crear, eliminar, habilitar/deshabilitar automaciones. "

            "CONDITION types: phrase (frase del usuario), time (hora del día), file_exists, always. "

            "ACTION types: open_app, spotify_play, browser, smart_home, composite (múltiples), notify, speak, run_script."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":     {"type": "STRING", "description": "list | list_phrases | create | delete | enable | disable | trigger | alert"},

                "name":       {"type": "STRING", "description": "Nombre de la automatización"},

                "rule_id":    {"type": "STRING", "description": "ID de la regla para delete/enable/disable/trigger"},

                "condition":  {

                    "type": "OBJECT",

                    "description": (

                        "Condición. phrase: {type:phrase, trigger:'texto exacto', match:contains|exact|startswith}. "

                        "time: {type:time, hour:8, minute:0, days:[monday,...]}. "

                        "file_exists: {type:file_exists, path:'...'}. always: {type:always}"

                    )

                },

                "action_def": {

                    "type": "OBJECT",

                    "description": (

                        "Acción a ejecutar. "

                        "open_app: {type:open_app, app_name:'Spotify'}. "

                        "spotify_play: {type:spotify_play, query:'Back in Black AC/DC'}. "

                        "browser: {type:browser, url:'https://...'}. "

                        "smart_home: {type:smart_home, device:'living', action:'on'}. "

                        "composite: {type:composite, actions:[{...},{...}]}. "

                        "notify: {type:notify, message:'...'}. speak: {type:speak, message:'...'}. "

                        "run_script: {type:run_script, command:'...'}."

                    )

                },

                "message":    {"type": "STRING", "description": "Mensaje para action=alert"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "user_profile",

        "description": (

            "Perfil dinámico del usuario  hábitos, preferencias, historial de uso. "

            "Ver perfil, configurar preferencias, ver hábitos aprendidos, guardar notas personales. "

            "CYRA aprende automáticamente los patrones del usuario."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {"type": "STRING", "description": "view | set_preference | set_name | add_note | notes | habits | reset"},

                "key":    {"type": "STRING", "description": "Clave de preferencia (ej: idioma, tema, ciudad)"},

                "value":  {"type": "STRING", "description": "Valor de la preferencia"},

                "name":   {"type": "STRING", "description": "Nombre del usuario"},

                "note":   {"type": "STRING", "description": "Nota personal a guardar"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "goals",

        "description": (

            "Sistema de objetivos persistentes a largo plazo. "

            "Crear metas, trackear progreso, marcar pasos completados. "

            "Usar para: metas personales, proyectos, hábitos, objetivos con deadline. "

            "SIEMPRE usar para pedidos de 'quiero lograr X', 'mi objetivo es', 'meta de'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":      {"type": "STRING",  "description": "list | create | update_progress | complete | complete_step | add_step | delete | detail"},

                "goal_id":     {"type": "STRING",  "description": "ID del objetivo para update/complete/delete/detail"},

                "title":       {"type": "STRING",  "description": "Título del objetivo"},

                "description": {"type": "STRING",  "description": "Descripción detallada"},

                "deadline":    {"type": "STRING",  "description": "Fecha límite ISO (YYYY-MM-DD)"},

                "progress":    {"type": "INTEGER", "description": "Progreso 0-100"},

                "steps":       {"type": "ARRAY",   "items": {"type": "STRING"}, "description": "Lista de pasos del objetivo"},

                "step":        {"type": "STRING",  "description": "Texto del nuevo paso (add_step)"},

                "step_index":  {"type": "INTEGER", "description": "Índice del paso a completar (0-based)"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "tareas",

        "description": (

            "Gestor de tareas (to-do) con descripción, fecha (OBLIGATORIA) y hora (opcional). "

            "Usar para CUALQUIER pedido de crear, listar, editar, completar o eliminar tareas/pendientes. "

            "Ejemplos: 'crea una tarea para llamar al médico mañana a las 10', "

            "'agrega a mis tareas comprar leche el lunes', 'qué tareas tengo', 'léeme mis tareas', "

            "'edita la tarea de X y cámbiala para el viernes', "

            "'marca como hecha la tarea de X', 'elimina la tarea de Y'. "

            "Al listar, se devuelven de la más próxima a la más lejana.\n"

            "IMPORTANTE sobre la fecha: NO calcules la fecha tú mismo. Pasa el campo 'date' "

            "EXACTAMENTE como lo dijo el usuario en lenguaje natural: 'hoy', 'mañana', "

            "'pasado mañana', 'lunes', 'martes'... o 'en 3 dias'. El sistema lo convierte a la "

            "fecha real automáticamente. La FECHA ES OBLIGATORIA para crear: si el usuario no la "

            "menciona, pregúntale para qué día es. La hora es opcional."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":          {"type": "STRING", "description": "list | add | edit | complete | delete"},

                "description":      {"type": "STRING", "description": "Descripción de la tarea (obligatorio para add). Para edit/complete/delete sirve para identificar la tarea."},

                "new_description":  {"type": "STRING", "description": "Solo para edit: nueva descripción de la tarea."},

                "date":            {"type": "STRING", "description": "Fecha en lenguaje natural tal cual la dijo el usuario: 'hoy', 'mañana', 'lunes', 'en 3 dias', etc. OBLIGATORIA para add. No calcular la fecha."},

                "time":            {"type": "STRING", "description": "OPCIONAL. Hora en formato HH:MM 24h."},

                "task_id":         {"type": "STRING", "description": "ID de la tarea para edit/complete/delete (opcional)."},

            },

            "required": ["action"]

        }

    },

    {

        "name": "recordatorios",

        "description": (

            "Recordatorios y alarmas que CYRA dispara automáticamente en el momento indicado. "

            "Usar para CUALQUIER pedido tipo 'recuérdame...', 'en N minutos recuérdame...', "

            "'avísame mañana a las 10...', 'pon una alarma...', 'qué recordatorios/alarmas tengo', "

            "'cancela el recordatorio de X'.\n"

            "DOS TIPOS (campo 'kind'):\n"

            "• reminder (recordatorio): al sonar, CYRA AVISA el mensaje. Opcionalmente puede "

            "ejecutar una instrucción extra si el usuario la pide (campo 'action_prompt'). "

            "Ej simple: 'en 5 minutos recuérdame tomarme la pastilla'. "

            "Ej con acción: 'en 10 min recuérdame la reunión y abre Zoom' "

            "-> kind=reminder, action_prompt='abre Zoom'.\n"

            "• alarm (alarma): al sonar, suena un tono más largo y CYRA ejecuta la instrucción "

            "de 'action_prompt' si la hay. "

            "Ej: 'pon una alarma a las 7 y cuando suene dime la hora y las noticias de deportes' "

            "-> kind=alarm, action_prompt='dime la hora y léeme las noticias de deportes'.\n"

            "El campo 'action_prompt' es OPCIONAL en ambos tipos: indica qué hacer al dispararse "

            "(decir la hora, leer noticias de un tema, abrir apps, reproducir YouTube, etc.). "

            "Si el usuario no pide ninguna acción extra, déjalo vacío.\n"

            "DIFERENCIA con 'tareas': recordatorios/alarmas se DISPARAN en un momento exacto; "

            "las tareas son un to-do que el usuario consulta.\n"

            "IMPORTANTE: NO calcules la fecha/hora tú mismo. Pasa 'when' EXACTAMENTE como lo dijo "

            "el usuario ('en 5 minutos', 'mañana a las 10', 'hoy a las 9 de la noche', 'el lunes a "

            "las 8'). El sistema lo convierte automáticamente."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":        {"type": "STRING", "description": "list | add | edit | delete"},

                "message":       {"type": "STRING", "description": "Descripción corta (obligatorio para add). Para reminder es lo que se avisa; para alarm es un título corto. En edit/delete identifica el elemento."},

                "new_message":   {"type": "STRING", "description": "Solo para edit: nuevo texto."},

                "when":          {"type": "STRING", "description": "Momento en lenguaje natural tal cual lo dijo el usuario: 'en 5 minutos', 'mañana a las 10', 'hoy a las 9 de la noche', 'el lunes a las 8'. Obligatorio para add. No calcular."},

                "time":          {"type": "STRING", "description": "OPCIONAL. Hora suelta en formato HH:MM 24h si el usuario la dio aparte."},

                "kind":          {"type": "STRING", "description": "reminder (por defecto) | alarm. Usa 'alarm' si el usuario dice 'alarma'."},

                "action_prompt": {"type": "STRING", "description": "OPCIONAL (alarmas y recordatorios): instrucción de qué debe hacer CYRA al dispararse (decir la hora, leer noticias de un tema, abrir apps, reproducir YouTube, etc.). Redáctala como una orden clara. Vacío si el usuario solo quiere el aviso."},

                "recurrence":    {"type": "STRING", "description": "none (por defecto) | daily | weekly | weekdays. Usa 'daily' si dice 'cada día'; 'weekdays' si dice días concretos ('lunes y miércoles', 'entre semana', 'fines de semana')."},

                "weekdays":      {"type": "STRING", "description": "Solo si recurrence=weekdays: días a repetir separados por coma ('lunes,miercoles,viernes') o expresiones como 'entre semana' / 'fin de semana' / 'todos los días'."},

                "id":            {"type": "STRING", "description": "ID para edit/delete (opcional)."},

            },

            "required": ["action"]

        }

    },

    {

        "name": "git_control",

        "description": (

            "Control TOTAL de Git y GitHub. Usar para CUALQUIER pedido de repositorios, "

            "commits, branches, pull requests, clonar, crear repos, eliminar repos, etc.\n"

            "ACCIONES LOCALES: clone, init, status, add, commit, push, pull, log, diff, "

            "branches, checkout, create_branch, merge, stash, remote.\n"

            "ACCIONES GITHUB API: list_repos, create_repo, delete_repo, create_pr, "

            "list_prs, repo_info, list_issues, create_issue, list_files, read_file, "

            "edit_file, delete_file."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":      {"type": "STRING",  "description": "clone|init|status|add|commit|push|pull|log|diff|branches|checkout|create_branch|merge|stash|remote|list_repos|create_repo|delete_repo|create_pr|list_prs|repo_info|list_issues|create_issue|list_files|read_file|edit_file|delete_file"},

                "path":        {"type": "STRING",  "description": "Ruta al repositorio Git local (carpeta)"},

                "repo":        {"type": "STRING",  "description": "Repo en formato 'user/repo' o URL para clone/GitHub API"},

                "message":     {"type": "STRING",  "description": "Mensaje del commit o body del issue/PR"},

                "branch":      {"type": "STRING",  "description": "Nombre de la rama"},

                "files":       {"type": "STRING",  "description": "Archivos para add (default: '.' = todos)"},

                "title":       {"type": "STRING",  "description": "Titulo para PR o Issue"},

                "head":        {"type": "STRING",  "description": "Branch origen del PR"},

                "base":        {"type": "STRING",  "description": "Branch destino del PR (default: main)"},

                "name":        {"type": "STRING",  "description": "Nombre del repo a crear"},

                "private":     {"type": "BOOLEAN", "description": "Si el repo es privado (default: true)"},

                "description": {"type": "STRING",  "description": "Descripcion del repo/issue"},

                "count":       {"type": "INTEGER", "description": "Cantidad de items para log/list"},

                "sub_action":  {"type": "STRING",  "description": "Subcomando para stash: save|pop|list"},

                "url":         {"type": "STRING",  "description": "URL para remote add"},

                "file_path":   {"type": "STRING",  "description": "Ruta del archivo dentro del repo para list_files/read_file/edit_file/delete_file"},

                "content":     {"type": "STRING",  "description": "Contenido del archivo para edit_file (crear o actualizar)"},

                "confirm":     {"type": "BOOLEAN", "description": "true para confirmar eliminacion de repo"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "codebase",

        "description": (

            "Indexación y búsqueda inteligente de proyectos de código. "

            "Indexar proyectos, buscar en archivos, encontrar símbolos (funciones/clases), "

            "generar documentación automática, búsqueda avanzada de código. "

            "Usar para: 'buscar en mi proyecto', 'dónde está la función X', 'generar docs', 'indexar mi código'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":    {"type": "STRING", "description": "index | list | info | search | find_symbol | generate_docs | remove"},

                "path":      {"type": "STRING", "description": "Ruta del proyecto a indexar"},

                "name":      {"type": "STRING", "description": "Nombre del proyecto (default: nombre de carpeta)"},

                "project":   {"type": "STRING", "description": "Nombre del proyecto para info/search/find_symbol"},

                "query":     {"type": "STRING", "description": "Texto a buscar en el código"},

                "symbol":    {"type": "STRING", "description": "Nombre de función/clase a buscar"},

                "file_path": {"type": "STRING", "description": "Ruta del archivo para generate_docs"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "knowledge_base",

        "description": (

            "Segundo cerebro / base de conocimiento personal. "

            "Guardar notas, ideas, snippets de código, referencias, hechos, preguntas. "

            "Buscar en el conocimiento guardado, exportar. "

            "Usar para: 'recordá que...', 'guardá esta idea', 'anotá este código', 'buscar en mis notas'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":   {"type": "STRING", "description": "add/save/store | search/find | list | get/read/view | update | delete | stats | export"},

                "title":    {"type": "STRING", "description": "Título de la entrada"},

                "content":  {"type": "STRING", "description": "Contenido o texto a guardar"},

                "type":     {"type": "STRING", "description": "note | idea | snippet | reference | fact | task | question"},

                "tags":     {"type": "STRING", "description": "Tags separados por coma (ej: python, CYRA, idea)"},

                "query":    {"type": "STRING", "description": "Búsqueda en la base de conocimiento"},

                "entry_id": {"type": "STRING", "description": "ID de la entrada para get/update/delete"},

                "path":     {"type": "STRING", "description": "Ruta para exportar (action=export)"},

            },

            "required": ["action"]

        }

    },

    {
        "name": "social_media",
        "description": (

            "Agente editorial y de publicación de Instagram de CYRA. Crea estrategias, campañas, "
            "borradores, Reels verticales con ComfyUI, colas, publicaciones y análisis de métricas mediante la API oficial de Meta. "
            "Puede consultar a Hermes cuando esté habilitado. Respeta el modo Solo borradores, "
            "Requiere aprobación o Autónomo configurado por el usuario."
        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "platform": {"type": "STRING", "description": "instagram | setup"},
                "action":   {"type": "STRING", "description": (

                    "status/setup | campaign/plan | create_draft | create_reel | reel_status | queue/list | approve | reject | publish | insights"
                )},

                "text":       {"type": "STRING", "description": "Texto del tweet/post/comentario/mensaje"},

                "content":    {"type": "STRING", "description": "Contenido del post (LinkedIn/TikTok)"},

                "tweet_id":   {"type": "STRING", "description": "ID del tweet para like/retweet/delete"},

                "media_id":   {"type": "STRING", "description": "ID del post de Instagram para like/comment"},

                "username":   {"type": "STRING", "description": "Usuario para DM/perfil (Instagram, TikTok, LinkedIn)"},

                "receiver":   {"type": "STRING", "description": "Destinatario del DM de Instagram"},

                "image_path": {"type": "STRING", "description": "Ruta imagen para Instagram/LinkedIn"},

                "video_path": {"type": "STRING", "description": "Ruta de un video local"},

                "caption":    {"type": "STRING", "description": "Descripción/caption de la foto o video"},
                "media_url":  {"type": "STRING", "description": "URL HTTPS pública de la imagen o video para Instagram"},
                "media_type": {"type": "STRING", "description": "IMAGE | REELS"},
                "post_id":    {"type": "STRING", "description": "ID local del borrador de Instagram"},
                "brief":      {"type": "STRING", "description": "Objetivo o tema de la campaña"},
                "prompt":     {"type": "STRING", "description": "Descripción visual y de movimiento para ComfyUI (action=create_reel)"},
                "duration_seconds": {"type": "NUMBER", "description": "Duración del Reel generado, entre 3 y 15 segundos"},
                "reference_image": {"type": "STRING", "description": "Imagen local opcional que será el primer fotograma del Reel"},
                "audio_path": {"type": "STRING", "description": "Audio local opcional que reemplaza el audio generado"},
                "narration_text": {"type": "STRING", "description": "Texto exacto que CYRA narrará en el Reel"},
                "use_cyra_voice": {"type": "BOOLEAN", "description": "Generar narración con la voz configurada de CYRA"},
                "create_draft": {"type": "BOOLEAN", "description": "Crear borrador de Instagram al finalizar (default: true)"},
                "wait":       {"type": "BOOLEAN", "description": "Esperar el resultado de ComfyUI (default: true)"},
                "scheduled_at":{"type": "STRING", "description": "Fecha ISO 8601 para programar"},
                "status":     {"type": "STRING", "description": "Filtrar la cola por estado"},
                "query":      {"type": "STRING", "description": "Búsqueda de tweets"},

                "count":      {"type": "INTEGER", "description": "Cantidad de resultados (default: 5)"},

            },

            "required": ["platform", "action"]

        }
    },
    {
        "name": "company_agents",
        "description": (
            "Equipo empresarial de agentes coordinado por CYRA. Lista agentes y herramientas, "
            "detecta ComfyUI, FFmpeg y Filmora, crea flujos para campañas y coordina el departamento defensivo de Ciberseguridad. "
            "Para actividad real usar action=activity; para encargar una búsqueda pública y organizar su informe usar action=coordinate con brief. No afirmar ejecución sin comprobantes. No publica, instala ni gasta sin la aprobación correspondiente."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "activity | coordinate | status/list | plan/campaign | reels | cybersecurity | cyber_plan"},
                "brief": {"type": "STRING", "description": "Objetivo y contexto del trabajo"},
                "agent_id": {"type": "STRING", "description": "Agente especializado, por ejemplo security_director, appsec, blue_team, threat_intel, privacy_iam o ai_security"},
                "content_kind": {"type": "STRING", "description": "campaign | reels"},
                "count": {"type": "INTEGER", "description": "Cantidad de piezas, entre 1 y 7"},
            },
            "required": ["action"]
        }
    },
    {

        "name": "windows_settings",

        "description": (

            "Control TOTAL de configuraciones de Windows. "

            "Usar para CUALQUIER pedido relacionado con configuración del sistema. "

            "Categorías disponibles:\n"

            "• display: brillo, resolución, frecuencia, escala, modo oscuro/noche, HDR, orientación, monitores\n"

            "• audio: volumen, mute, dispositivos de audio/micrófono, mezclador\n"

            "• network: WiFi (listar/conectar/desconectar/on/off), IP, DNS, flush_dns, modo avión, Bluetooth, proxy\n"

            "• power: plan energía, suspender, hibernar, batería, timeouts, inicio rápido\n"

            "• system: info del sistema, nombre PC, fecha/hora, zona horaria, reiniciar, apagar, bloquear, variables de entorno\n"

            "• personalization: fondo de pantalla, tema, transparencia, barra de tareas, protector de pantalla\n"

            "• apps: listar apps, desinstalar, apps de inicio, aplicaciones predeterminadas\n"

            "• security: Windows Defender, firewall, UAC, BitLocker, usuarios del sistema\n"

            "• input: velocidad mouse, doble clic, scroll, botones, velocidad teclado, idioma\n"

            "• storage: discos, espacio, limpieza de archivos temporales, papelera, defrag, chkdsk\n"

            "• services: listar/iniciar/detener/reiniciar servicios de Windows, procesos, kill\n"

            "• privacy: cámara/micrófono privacidad, ubicación, telemetría, notificaciones, portapapeles\n"

            "• registry: leer, escribir, eliminar claves del registro, exportar\n"

            "• accessibility: lupa, narrador, alto contraste, teclado en pantalla\n"

            "• open_settings: abrir panel específico de Configuración de Windows\n"

            "SIEMPRE llamar para cualquier pedido de configuración, ajuste o control del sistema Windows."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {

                    "type": "STRING",

                    "description": (

                        "La acción a realizar. Ejemplos por categoría:\n"

                        "display: get_brightness | set_brightness | get_resolution | set_resolution | "

                        "set_refresh_rate | get_scaling | set_scaling | night_light_on | night_light_off | "

                        "hdr_on | hdr_off | set_orientation | list_monitors | open\n"

                        "audio: get_volume | set_volume | mute | unmute | toggle_mute | list_devices | "

                        "set_device | get_mic_volume | set_mic_volume | open\n"

                        "network: list_wifi | connect_wifi | disconnect_wifi | wifi_on | wifi_off | "

                        "get_ip | set_dns | flush_dns | airplane_on | airplane_off | "

                        "bluetooth_on | bluetooth_off | set_proxy | disable_proxy | open\n"

                        "power: get_plan | set_plan | list_plans | sleep | hibernate | battery_status | "

                        "set_sleep_timeout | set_screen_timeout | fast_startup_on | fast_startup_off | open\n"

                        "system: info | get_hostname | set_hostname | get_datetime | set_datetime | "

                        "set_timezone | restart | shutdown | lock | get_env | set_env | delete_env | open\n"

                        "personalization: set_wallpaper | get_wallpaper | dark_mode | light_mode | "

                        "transparency_on | transparency_off | taskbar_position | screensaver | open\n"

                        "apps: list | uninstall | startup_apps | set_default | open\n"

                        "security: defender_scan | defender_status | firewall_on | firewall_off | "

                        "firewall_status | uac_level | bitlocker_status | list_users | add_user | open\n"

                        "input: get_mouse_speed | set_mouse_speed | swap_buttons | get_keyboard_speed | "

                        "set_keyboard_speed | list_languages | add_language | open\n"

                        "storage: list_drives | disk_usage | cleanup | empty_trash | clean_temp | "

                        "defrag | chkdsk | open\n"

                        "services: list | start | stop | restart | status | list_processes | kill_process | open\n"

                        "privacy: camera_on | camera_off | mic_on | mic_off | location_on | location_off | "

                        "telemetry_level | notifications_on | notifications_off | clipboard_history_on | "

                        "clipboard_history_off | open\n"

                        "registry: read | write | delete | export\n"

                        "accessibility: magnifier_on | magnifier_off | narrator_on | narrator_off | "

                        "high_contrast_on | high_contrast_off | osk_on | open\n"

                        "open_settings: <nombre del panel, ej: display, sound, wifi, bluetooth, apps>"

                    )

                },

                "value":    {"type": "STRING",  "description": "Valor para la acción (ej: 80 para brillo, 'Dark' para tema, SSID para wifi, etc.)"},

                "value2":   {"type": "STRING",  "description": "Segundo valor cuando se necesitan dos parámetros (ej: contraseña de WiFi, valor de registro)"},

                "name":     {"type": "STRING",  "description": "Nombre del servicio, proceso, usuario, app, o variable de entorno"},

                "hive":     {"type": "STRING",  "description": "Para registry: HKLM | HKCU | HKCR | HKU | HKCC"},

                "key":      {"type": "STRING",  "description": "Para registry: ruta de la clave del registro"},

                "reg_name": {"type": "STRING",  "description": "Para registry: nombre del valor del registro"},

                "reg_type": {"type": "STRING",  "description": "Para registry: REG_SZ | REG_DWORD | REG_BINARY | REG_EXPAND_SZ"},

                "path":     {"type": "STRING",  "description": "Ruta de archivo (para wallpaper, export registry, etc.)"},

                "monitor":  {"type": "INTEGER", "description": "Índice del monitor (0, 1, 2…)"},

                "width":    {"type": "INTEGER", "description": "Ancho de resolución"},

                "height":   {"type": "INTEGER", "description": "Alto de resolución"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "save_memory",

        "description": (

            "Save an important personal fact about the user to long-term memory. "

            "Call this silently whenever the user reveals something worth remembering: "

            "name, age, city, job, preferences, hobbies, relationships, projects, or future plans. "

            "Do NOT call for: weather, reminders, searches, or one-time commands. "

            "Do NOT announce that you are saving  just call it silently. "

            "Values must be in English regardless of the conversation language."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "category": {

                    "type": "STRING",

                    "description": (

                        "identity  name, age, birthday, city, job, language, nationality | "

                        "preferences  favorite food/color/music/film/game/sport, hobbies | "

                        "projects  active projects, goals, things being built | "

                        "relationships  friends, family, partner, colleagues | "

                        "wishes  future plans, things to buy, travel dreams | "

                        "notes  habits, schedule, anything else worth remembering"

                    )

                },

                "key":   {"type": "STRING", "description": "Short snake_case key (e.g. name, favorite_food, sister_name)"},

                "value": {"type": "STRING", "description": "Concise value in English (e.g. Fatih, pizza, older sister)"},

            },

            "required": ["category", "key", "value"]

        }

    },

    {

        "name": "image_generation",

        "description": (

            "Genera imágenes localmente con ComfyUI Desktop y el workflow Z-Image Turbo instalado. "

            "No requiere API key ni costo por imagen. "

            "SIEMPRE llamar cuando el usuario pide 'generame una imagen', 'crea una foto de', "

            "'dibujame', 'haceme una imagen', 'quiero una foto de', o 'mostrame', etc. "

            "Después de generar, la imagen se muestra automáticamente en el widget de CYRA."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "prompt":       {"type": "STRING",  "description": "Descripción detallada de la imagen a generar"},

                "count":        {"type": "INTEGER", "description": "Cantidad de imágenes (1-4, default: 1)"},

                "aspect_ratio": {"type": "STRING",  "description": "Relación de aspecto: 1:1 | 4:3 | 3:4 | 16:9 | 9:16 (default: 1:1)"},

                "save_path":    {"type": "STRING",  "description": "Carpeta de guardado (default: ~/Pictures/CYRA_Generadas)"},

            },

            "required": ["prompt"]

        }

    },

    {

        "name": "smart_home",

        "description": (

            "Controla las luces y dispositivos inteligentes del hogar. "

            "Soporta Tuya/Smart Life, Philips Hue, LIFX y Yeelight. "

            "SIEMPRE llamar para: encender/apagar luces, cambiar color, brillo, temperatura de color, "

            "activar escenas, consultar estado. "

            "Si no hay dispositivos configurados, usar action=setup para ver instrucciones."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":      {"type": "STRING",  "description": "on | off | toggle | color | brightness | temperature | scene | status | list | setup"},

                "device":      {"type": "STRING",  "description": "Nombre o sala del dispositivo (ej: 'sala', 'cuarto', 'lampara principal'). Omitir = todos."},

                "color":       {"type": "STRING",  "description": "Color: nombre (rojo, azul, blanco, cálido…) o hex #RRGGBB"},

                "value":       {"type": "INTEGER", "description": "Valor numérico para brightness (1-100) o temperatura Kelvin (1700-9000)"},

                "brightness":  {"type": "INTEGER", "description": "Brillo 1-100 (alternativa a value)"},

                "scene":       {"type": "STRING",  "description": "Nombre de la escena: relajar, leer, trabajar, noche, fiesta"},

                "protocol":    {"type": "STRING",  "description": "tuya | hue | lifx | yeelight. Omitir = usa el configurado por defecto."},

                "group":       {"type": "STRING",  "description": "Nombre del grupo/sala en Philips Hue"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "system_monitor",

        "description": (

            "Monitorea el rendimiento del sistema en tiempo real: CPU, RAM, GPU, discos, "

            "red, temperatura, batería, procesos activos, uptime. "

            "Usar para: '¿cómo está la PC?', 'qué proceso consume más', 'temperatura del CPU', "

            "'cuánta RAM libre tengo', 'matar proceso X', 'resumen de rendimiento'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":   {"type": "STRING",  "description": "cpu | ram | disk | network | gpu | temperature | battery | uptime | processes | kill | report"},

                "sort_by":  {"type": "STRING",  "description": "Para processes: cpu (default) | ram"},

                "count":    {"type": "INTEGER", "description": "Para processes: cantidad a mostrar (default: 10)"},

                "name":     {"type": "STRING",  "description": "Para kill: nombre o PID del proceso"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "document_creator",

        "description": (

            "Creates BEAUTIFUL, PROFESSIONAL documents locally: PDF (.pdf), Word (.docx), "

            "Excel spreadsheets (.xlsx) or plain text (.txt). Saves to the Desktop and opens the file. "

            "Every document uses a polished corporate style: a title cover, BLUE headings, colored "

            "section rules, styled bullets, banded tables, callout boxes, page numbers and header/footer. "

            "Use this tool WHENEVER the user asks to create/make/generate/save a document, report, "

            "letter, essay, guide, manual, table, spreadsheet, budget or list. "

            "CRITICAL: this single tool WRITES the actual file. You MUST write out the FULL 'content' "

            "yourself, completely and richly. Do NOT delegate to openrouter_agent then open a file — "

            "that creates nothing. Do NOT use the terminal to create documents. "

            "DO NOT repeat the title inside 'content'. The 'title' parameter already renders as a big "

            "cover heading; the body must START directly with the first real section (e.g. '# Introducción'), "

            "never with a '# ' line that repeats the document title. "

            "WRITE LIKE A PROFESSIONAL AND WRITE A LOT — THIS IS CRITICAL: documents MUST be LONG, "

            "EXTENSIVE and highly detailed. HARD MINIMUMS you must meet: at least 900 words for any "

            "document and 1800-2800 words for a report; at least 6 main '#' sections for a report "

            "(e.g. Executive Summary, Introduction, Background, Technical Description, Analysis, "

            "Findings, Recommendations, Conclusion), each with 2-4 developed paragraphs of 4-7 real "

            "sentences, plus sub-sections ('##'), bullet lists, numbered lists, AT LEAST one or two "

            "data TABLES, callout boxes ('>'), and a solid conclusion. Take EVERY detail the user "

            "gives and expand it fully: context, causes, current state, implications, recommendations, "

            "next steps. Add general/technical background sections even if not explicitly requested. "

            "Turn a short request into a complete professional report. NEVER deliver a thin or "

            "half-page document — if in doubt, make it LONGER. Adapt depth and tone to the user's context. "

            "MARKDOWN you can use inside 'content': "

            "'# Section' = main blue heading, '## Subsection' = medium blue heading, '### item' = small heading, "

            "'- item' = bullet, '1. item' = numbered list, '> text' = highlighted callout box, "

            "'---' = horizontal divider, markdown tables ('| A | B |' then '|---|---|' then rows) render as "

            "styled banded tables, **bold**, *italic*, `code`. Leave a blank line between paragraphs. "

            "CODE: ALWAYS wrap any code, commands or terminal snippets in fenced code blocks with triple "

            "backticks and a language tag, e.g. ```python ... ``` or ```bash ... ```. These render as a "

            "clean dark console box. NEVER paste raw code as loose paragraphs or leave a stray 'bash' line. "

            "Use `inline code` only for short single tokens like a command name or variable. "

            "For excel: provide 'title' and 'sheets' with REAL data. 'sheets' MUST be an array of "

            "objects, each like {\"name\":\"Hoja1\",\"headers\":[\"Col A\",\"Col B\"],"

            "\"rows\":[[\"v1\",\"v2\"],[\"v3\",\"v4\"]]}. NEVER pass the literal string \"sheets\" or an "

            "empty array as its value — that produces an empty spreadsheet. Numbers are auto-detected, "

            "headers get a blue band, rows are striped, columns auto-sized with filters. "

            "For presentation (action='presentation'): creates a professional 16:9 slide deck saved as a "

            "PDF, with a black/white/blue theme, cover slide, blue titles, page numbers and VECTOR ICONS "

            "(clean drawn icons, NOT emojis — emojis are stripped automatically). Write 'content' in "

            "markdown where EACH '# Heading' starts a NEW slide; use '##' for sub-points, '-' bullets "

            "(each bullet gets an icon picked from its text), tables and '> callouts'. "

            "ALWAYS produce a substantial deck: a MINIMUM of 7 content slides (i.e. at least 7 '# Heading' "

            "sections) — typically an agenda/intro slide, several body slides, and a closing/summary "

            "slide. Give every slide a clear, specific title and 3-5 concise bullets (short ideas, not "

            "long paragraphs). Content that overflows a slide now flows automatically onto a "

            "continuation slide, so nothing is lost. "

            "CODE ON SLIDES: put ONLY real code or terminal commands inside ```lang ... ``` fences — the "

            "fence renders as a dark console box WITH SYNTAX HIGHLIGHTING. NEVER put explanations, prose, "

            "headings ('##', '###') or bullet sentences inside a code fence; that text belongs OUTSIDE the "

            "fence as normal bullets or paragraphs. Keep code snippets short (a handful of lines). "

            "Do NOT put emojis in the text. Use it when the "

            "user asks for a presentación, slides, diapositivas, PowerPoint or a deck. "

            "Prefer action='pdf' when the user wants something that looks professional or printable."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {

                    "type": "STRING",

                    "description": (

                        "pdf  create a professional .pdf document (best for professional/printable output) | "

                        "word  create a local .docx Word file | "

                        "excel  create a local .xlsx Excel file (requires 'sheets' with real data) | "

                        "presentation  create a professional 16:9 slide deck saved as PDF, with vector "

                        "icons (not emojis) and a black/white/blue theme (requires 'content' with one "

                        "'# heading' per slide) | "

                        "text  create a plain .txt file"

                    )

                },

                "title": {

                    "type": "STRING",

                    "description": "Title of the document/spreadsheet (also used as filename). Keep it clear and professional."

                },

                "subtitle": {

                    "type": "STRING",

                    "description": "Optional subtitle shown under the title on the cover (e.g. author, purpose, period covered). Used in pdf/word/text."

                },

                "content": {

                    "type": "STRING",

                    "description": (

                        "Full document body in markdown. Use '# Section' for blue main headings, "

                        "'## Subsection' for medium blue headings, '### item' for small headings, "

                        "'- item' for bullets, '1. item' for numbered lists, '> text' for a highlighted "

                        "callout box, '---' for a divider, and markdown tables for tabular data. "

                        "Write complete, well-organized, professional content."

                    )

                },

                "sheets": {

                    "type": "STRING",

                    "description": (

                        "For excel / google_sheet ONLY. A JSON STRING (not an object) describing the "

                        "spreadsheet. It must be a JSON array of sheet objects, each with: "

                        "'name' (string), 'headers' (array of strings) and 'rows' (array of arrays of "

                        "cell values). Example (copy this exact shape): "

                        "[{\"name\":\"Compras\",\"headers\":[\"Producto\",\"Cantidad\",\"Categoria\"],"

                        "\"rows\":[[\"Leche\",\"2\",\"Lacteos\"],[\"Pan\",\"1\",\"Panaderia\"]]}]. "

                        "NEVER ask the user for the data first: if the user gives few or no details "

                        "(e.g. 'make a shopping list', 'invent it', 'whatever'), INVENT realistic, "

                        "coherent rows yourself and fill this string right away with at least 8-15 real "

                        "data rows. NEVER pass an empty string, an empty array '[]', or the literal "

                        "word 'sheets'."

                    )

                },

                "save_path": {

                    "type": "STRING",

                    "description": "Optional: full file path to save locally (e.g. C:/Users/User/Desktop/report.docx). Defaults to ~/Documents/"

                }

            },

            "required": ["action", "title"]

        }

    },

    {

        "name": "tiktok_analyzer",

        "description": (

            "Analiza un perfil público de TikTok dado su URL. "

            "Extrae el nombre, bio, seguidores, y para cada video reciente: "

            "vistas, likes, comentarios y guardados. "

            "Siempre usar cuando el usuario pida analizar un perfil de TikTok "

            "o consultar estadísticas de videos de TikTok."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "profile_url": {"type": "STRING", "description": "URL completa del perfil de TikTok (ej: https://www.tiktok.com/@usuario)"},

                "max_videos":  {"type": "INTEGER", "description": "Cantidad máxima de videos a analizar (default: 8)"},

            },

            "required": ["profile_url"]

        }

    },

    {

        "name": "arca_invoice",

        "description": (

            "Genera comprobantes digitales electrónicos simulados ante ARCA (ex AFIP). "

            "Para Argentina. Soporta Factura A (RI a RI, IVA discriminado), "

            "Factura B (RI a Consumidor Final/Monotributista, IVA incluido), "

            "Factura C (Monotributista, sin IVA). "

            "Lógica impositiva automática según condición del emisor (configurada en cyra_config.json). "

            "Genera CAE simulado de 14 dígitos y registra en datos/invoices.json. "

            "SIEMPRE usar cuando el usuario pida: 'generame una factura', 'haceme un comprobante', "

            "'necesito una factura A/B/C', 'emití una nota de crédito', o similar. "

            "Usar action='history' para ver el historial de comprobantes emitidos."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":           {"type": "STRING", "description": "generate | history"},

                "client_name":      {"type": "STRING", "description": "Nombre o Razón Social del cliente"},

                "cuit_dni":         {"type": "STRING", "description": "CUIT o DNI del cliente"},

                "tax_condition":    {"type": "STRING", "description": "Condición fiscal: Responsable Inscripto | Monotributista | Consumidor Final"},

                "total_amount":     {"type": "NUMBER", "description": "Importe total del comprobante"},

                "item_name":        {"type": "STRING", "description": "Descripción del producto o servicio"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "sales_manager",

        "description": (

            "Sistema Multi-Agente de Ventas CYRA. Gestiona el flujo comercial completo: "

            "consultas de productos, toma de pedidos, verificación de stock y facturación ARCA automática. "

            "Coordina los sub-agentes de Información, Pedidos, Stock y Facturación. "

            "USAR cuando el usuario quiera: 'iniciar una venta', 'procesar un pedido de cliente', "

            "'simular una venta', 'responder a un cliente de WhatsApp o Telegram', "

            "'iniciar el agente de ventas'. "

            "El parámetro 'client_id' puede ser un número de teléfono o chat_id de Telegram."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "client_id":    {"type": "STRING", "description": "Identificador único del cliente (teléfono, chat_id, etc.)"},

                "message":      {"type": "STRING", "description": "Mensaje del cliente a procesar"},

                "client_name":  {"type": "STRING", "description": "Nombre del cliente (opcional)"},

            },

            "required": ["client_id", "message"]

        }

    },

    {

        "name": "stock_control",

        "description": (

            "Control e inventario de productos del sistema de ventas CYRA. "

            "Permite consultar stock actual, ver todos los productos del catálogo, "

            "buscar un producto por nombre o ID, y actualizar cantidades disponibles. "

            "USAR cuando el usuario pida: 'qué stock tenemos', 'cuántas unidades hay de X', "

            "'actualizá el stock de Y', 'agregar producto al catálogo', "

            "'ver el inventario completo'. "

            "Los datos se persisten en datos/inventory.json."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":           {"type": "STRING", "description": "list | search | update"},

                "product_query":    {"type": "STRING", "description": "Nombre o ID del producto a buscar/actualizar"},

                "delta_quantity":   {"type": "INTEGER", "description": "Cantidad a sumar o restar del stock (positivo suma, negativo resta)"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "accessibility",

        "description": (

            "Modulo de accesibilidad universal. "

            "Incluye: task_simplify (descomponer tareas complejas en pasos simples), "

            "emotional (regulacion emocional y analisis de tono de voz), "

            "routine (rutinas diarias gamificadas con racha y progreso), "

            "eye_tracking (control por seguimiento ocular con webcam), "

            "micro_movement (navegacion por movimientos de cabeza), "

            "speech_config (ajustar tolerancia del reconocimiento de voz). "

            "Usar cuando el usuario pida: 'simplificame esto', 'ayudame con mi rutina', "

            "'necesito organizarme', 'activar seguimiento ocular', 'ajusta la tolerancia de voz', "

            "'ejercicio de respiracion', 'complete mi tarea', 'agregar rutina'. "

            "SIEMPRE ofrecer alternativas multimodales."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {

                    "type": "STRING",

                    "description": (

                        "task_simplify  descomponer texto en pasos simples | "

                        "emotional  intervencion emocional | "

                        "routine  gestion de rutinas gamificadas | "

                        "eye_tracking  control ocular | "

                        "micro_movement  micromovimientos | "

                        "speech_config  tolerancia de voz | "

                        "feedback  feedback visual/haptico | "

                        "config  ver o cambiar configuracion"

                    )

                },

                "text":     {"type": "STRING", "description": "Texto a simplificar (para task_simplify)"},

                "format":   {"type": "STRING", "description": "Formato: steps (default) | summary | explain"},

                "name":     {"type": "STRING", "description": "Nombre de rutina (para routine add/complete)"},

                "setting":  {"type": "STRING", "description": "Clave de configuracion a ver o cambiar"},

                "value":    {"type": "STRING", "description": "Valor para la configuracion"},

                "level":    {"type": "NUMBER", "description": "Nivel de tolerancia (0.1-1.0) o sensibilidad"},

                "stress_level": {"type": "NUMBER", "description": "Nivel de estres estimado (0.0-1.0)"},

            },

            "required": ["action"]

        }

    },

    {

        "name": "screen_vision",

        "description": (

            "CYRA puede VER la pantalla del usuario. Captura lo que está en el monitor "

            "y usa IA (Gemini Vision) para describirlo, responder preguntas, leer texto, "

            "o dar ayuda contextual basada en lo que se está mostrando.\n"

            "SIEMPRE usar cuando el usuario diga: '¿qué estoy viendo?', '¿qué hay en mi pantalla?', "

            "'¿qué dice ahí?', 'ayúdame con esto' (señalando la pantalla), 'leé lo que hay en pantalla', "

            "'¿podés ver mi pantalla?', 'describí lo que tengo abierto', etc."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {

                    "type": "STRING",

                    "description": "describe=describir qué hay en pantalla | question=responder pregunta sobre la pantalla | help=dar ayuda contextual | read=leer todo el texto visible"

                },

                "question": {

                    "type": "STRING",

                    "description": "Pregunta o tarea específica sobre lo que se ve en pantalla (para action=question/help)"

                },

                "monitor": {

                    "type": "INTEGER",

                    "description": "0=toda la pantalla (default), 1=monitor principal, 2=segundo monitor"

                },

            },

            "required": ["action"]

        }

    },

    {

        "name": "camera_vision",

        "description": (

            "CYRA puede VER el mundo real a través de la cámara/webcam de la PC. "

            "Captura imágenes de la cámara en tiempo real y usa visión multimodal para ver a las personas, "

            "objetos, vestimenta, expresiones, entorno físico, leer documentos en papel o libros, "

            "tomar fotos y escanear códigos QR.\n"

            "ACCIONES:\n"

            "• describe: describe todo lo que está frente a la cámara (personas, ropa, entorno, gestos).\n"

            "• question: responde preguntas sobre lo que se muestra a la cámara (ej: '¿qué tengo en la mano?', '¿cómo me veo?').\n"

            "• read_text: lee y transcribe texto, etiquetas, documentos o notas en papel que te muestran.\n"

            "• capture_photo: toma una foto y la guarda en la PC.\n"

            "• scan_qr: escanea y decodifica codigos QR o de barras frente a la camara.\n"

            "• stream_start: ACTIVA la camara en modo continuo — CYRA te vera en tiempo real mientras conversas.\n"

            "• stream_stop: DESACTIVA la camara en modo continuo.\n"

            "SIEMPRE usar cuando el usuario diga: 'quiero que me veas', 'mira la camara', 'activar camara', "

            "'que ves?', 'que tengo puesto?', 'mira esto', 'lee lo que te muestro a la camara', "

            "'toma una foto', 'quien esta frente a la camara?', 'ver a traves de la camara', 'activa la camara'."


        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {

                    "type": "STRING",

                    "description": "describe | question | read_text | capture_photo | scan_qr | stream_start | stream_stop | status"

                },

                "question": {

                    "type": "STRING",

                    "description": "Pregunta específica sobre lo que se ve en la cámara (para action=question)"

                },

                "camera_index": {

                    "type": "INTEGER",

                    "description": "Índice de la cámara (por defecto 0)"

                }

            },

            "required": ["action"]

        }

    },

    {

        "name": "hermes3d_map",

        "description": (

            "Abre el mapa interactivo y oficina 3D de agentes (Hermes3D Studio). "

            "Permite ver en tiempo real a los agentes trabajando en sus escritorios, salas de reuniones, "

            "monitorear tareas, revisar código y explorar el entorno tridimensional.\n"

            "Usar cuando el usuario diga: 'abrí el mapa 3D', 'mostrame los agentes en 3D', 'abrir Hermes3D', "

            "'mostrar la oficina 3D', 'ver el mapa de agentes', etc."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {

                    "type": "STRING",

                    "description": "open | status | stop"

                },

                "path": {

                    "type": "STRING",

                    "description": "Ruta específica dentro de Hermes3D (por defecto '/office')"

                }

            },

            "required": []

        }

    },


    {

        "name": "morning_brief",

        "description": (

            "Genera el informe matutino inteligente de CYRA. "

            "Incluye saludo personalizado, hora, fecha, clima actual, objetivos activos y consejo del día. "

            "Usar cuando el usuario pida: 'informe del día', 'brief matutino', 'qué hay hoy', "

            "'resumen del día', 'buenos días CYRA', o al iniciar el día."

        ),

        "parameters": {

            "type": "object",

            "properties": {

                "force": {

                    "type": "boolean",

                    "description": "Si True, genera el informe aunque ya se haya dado hoy."

                }

            },

            "required": []

        }

    },

    {

        "name": "billingpro",

        "description": (
            "Consulta BillingPro (sistema de billing local) para conocer facturas por cobrar, "
            "pagos por pagar y vencimientos próximos. Usar cuando el usuario pida: 'facturas por cobrar', "
            "'qué tengo que pagar', 'vencimientos', 'estado de BillingPro', 'cuentas a cobrar o pagar'."
        ),

        "parameters": {

            "type": "object",

            "properties": {

                "action": {

                    "type": "string",

                    "description": "resumen (por defecto) | dashboard | cobrar | pagar | aging"

                },

                "days": {

                    "type": "integer",

                    "description": "Días de anticipación para vencimientos (por defecto 7)"

                }

            },

            "required": []

        }

    },

    {

        "name": "vision_guardian",

        "description": (

            "Controla el Guardian de Visión Ambiental de CYRA  monitoreo proactivo de pantalla. "

            "Analiza la pantalla periódicamente con IA y ofrece ayuda contextual cuando detecta algo relevante. "

            "Usar cuando el usuario diga: 'activa el guardian', 'desactiva el guardian', "

            "'vigila mi pantalla', 'deja de vigilar', 'analiza mi pantalla ahora', "

            "'estado del guardian', 'cambia el intervalo'."

        ),

        "parameters": {

            "type": "object",

            "properties": {

                "action": {

                    "type": "string",

                    "enum": ["status", "enable", "disable", "check_now", "set_interval"],

                    "description": "Acción: status | enable | disable | check_now | set_interval"

                },

                "seconds": {

                    "type": "integer",

                    "description": "Para set_interval: segundos entre análisis (30-600)"

                }

            },

            "required": ["action"]

        }

    },

    {

        "name": "screensaver_guard",

        "description": (

            "Activa el protector de pantalla biometrico de CYRA: un ojo ambar dentro de circulos, "

            "sobre el interior de una nave espacial, que identifica por camara al usuario y concede "

            "o niega el acceso. Tambien configura a los cuantos segundos de inactividad aparece solo. "

            "USAR cuando el usuario diga: 'activa el ojo', 'pone el protector de pantalla', "

            "'abri el protector', 'guardián de acceso', 'protector de pantalla', "

            "'a los 5 minutos que aparezca el ojo', 'cambia el tiempo del protector', "

            "'desactiva el protector', 'estado del protector de pantalla'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {

                    "type": "STRING",

                    "enum": ["start", "stop", "status", "watch", "set_idle"],

                    "description": "start = mostrar el ojo ahora | stop = cerrarlo | status = estado | watch = esperar inactividad y mostrarlo solo | set_idle = cambiar el tiempo de disparo"

                },

                "seconds": {

                    "type": "INTEGER",

                    "description": "Para set_idle y watch: segundos de inactividad antes de mostrar el ojo (minimo 5, por defecto 300)"

                },

                "demo": {

                    "type": "BOOLEAN",

                    "description": "Para start: simular sin camara (solo para pruebas)"

                }

            },

            "required": ["action"]

        }

    },

    {

        "name": "accessibility_overlay",

        "description": (

            "Muestra, oculta o alterna la barra flotante de accesibilidad CYRA sobre el escritorio. "

            "USAR cuando el usuario diga: 'mostrar barra de accesibilidad', 'abrir panel de accesibilidad', "

            "'activar barra para ciegos', 'cerrar barra', 'ocultar barra de accesibilidad', "

            "'alternar barra', 'barra de accesibilidad'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {

                    "type": "STRING",

                    "description": "show  mostrar | hide  cerrar | toggle  alternar | status  estado actual"

                }

            },

            "required": ["action"]

        }

    },

    {

        "name": "openrouter_agent",

        "description": (

            "Delega una tarea intelectualmente compleja, de análisis o redacción larga a OpenRouter "

            "(un motor de texto alternativo). "

            "Usar cuando el usuario pida: 'usa openrouter para esto', 'consulta a claude', 'usa otro modelo', "

            "'analiza este código largo', 'redacta un ensayo', o cuando percibas que la tarea es puramente de texto avanzado."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "query": {

                    "type": "STRING",

                    "description": "El prompt o instrucción completa para el agente de OpenRouter"

                },

                "model": {

                    "type": "STRING",

                    "description": "Opcional. Modelo a usar, por defecto google/gemini-2.5-flash"

                }

            },

            "required": ["query"]

        }

    },

    {

        "name": "ollama_cognitive",

        "description": (

            "Delega una tarea de análisis, redacción o conversación avanzada al modelo de IA LOCAL Ollama (cognitivo). "

            "Usar cuando el usuario pida: 'usa IA local', 'analiza con ollama', 'redacta esto con IA local', "

            "'no uses la nube', 'analiza este texto largo', 'sintetiza esto', o cuando la tarea involucre "

            "datos sensibles que no deben salir del equipo. Modelo: aratan/qwen3.7-abliterated-35b-q4."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "prompt": {

                    "type": "STRING",

                    "description": "La consulta, texto a analizar o instrucción de redacción completa"

                },

                "system_prompt": {

                    "type": "STRING",

                    "description": "Prompt de sistema personalizado (opcional)"

                },

                "temperature": {

                    "type": "NUMBER",

                    "description": "Creatividad del modelo, entre 0.0 y 1.0 (default: 0.7)"

                },

                "timeout": {

                    "type": "INTEGER",

                    "description": "Tiempo máximo de espera en segundos (default: 180)"

                }

            },

            "required": ["prompt"]

        }

    },

    {

        "name": "ollama_coder",

        "description": (

            "Delega tareas de PROGRAMACIÓN al modelo de IA LOCAL Ollama (coder). "

            "Usar cuando el usuario pida: 'escribe código con IA local', 'genera un script con ollama', "

            "'revisa este código con IA local', 'crea una función', 'debuggea esto localmente', "

            "o cualquier tarea de código que el usuario quiera resolver sin usar APIs externas. "

            "Modelo: qwen3-coder:latest."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "prompt": {

                    "type": "STRING",

                    "description": "La tarea de programación, código a revisar o pregunta técnica"

                },

                "language": {

                    "type": "STRING",

                    "description": "Lenguaje de programación objetivo: python, javascript, sql, bash, etc. (opcional)"

                },

                "temperature": {

                    "type": "NUMBER",

                    "description": "Creatividad (recomendado 0.1-0.3 para código preciso, default: 0.2)"

                },

                "timeout": {

                    "type": "INTEGER",

                    "description": "Tiempo máximo en segundos (default: 240)"

                }

            },

            "required": ["prompt"]

        }

    },

    {

        "name": "ollama_reasoner",

        "description": (

            "Delega un problema complejo de RAZONAMIENTO al modelo de IA LOCAL Ollama (reasoner). "

            "Usar cuando el usuario pida: 'razona sobre esto', 'analiza en profundidad', 'piensa paso a paso', "

            "'evalúa este dilema', 'investiga y sintetiza', 'usa IA local para razonar', "

            "o cuando la consulta requiera lógica profunda, análisis multi-perspectiva o toma de decisiones. "

            "Modelo: ornith:35b."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "prompt": {

                    "type": "STRING",

                    "description": "El problema, dilema o pregunta compleja a analizar en profundidad"

                },

                "depth": {

                    "type": "STRING",

                    "description": "Nivel de profundidad: 'deep' (exhaustivo, default) o 'shallow' (rápido)"

                },

                "temperature": {

                    "type": "NUMBER",

                    "description": "Creatividad del razonamiento (default: 0.6)"

                },

                "timeout": {

                    "type": "INTEGER",

                    "description": "Tiempo máximo en segundos (default: 300)"

                }

            },

            "required": ["prompt"]

        }

    },

    {

        "name": "whatsapp_send_audio",

        "description": (

            "Envía un archivo de audio o nota de voz (.mp3, .ogg, .wav, .m4a, .opus) a un contacto vía WhatsApp Web.\n"

            "Parámetros: 'receiver' (nombre del contacto o número), 'audio_path' (ruta al archivo de audio), opcional 'caption'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "receiver":   {"type": "STRING", "description": "Nombre del contacto o número de teléfono del destinatario"},

                "audio_path": {"type": "STRING", "description": "Ruta del archivo de audio (.mp3, .ogg, .wav, .m4a, .opus)"},

                "caption":    {"type": "STRING", "description": "Epígrafe o mensaje adicional que acompaña al audio"}

            },

            "required": ["receiver", "audio_path"]

        }

    },

    {

        "name": "self_edit",

        "description": (

            "Permite a CYRA auto-editarse, modificar, leer, crear o restaurar sus propios archivos de código fuente Python "

            "o de configuración para corregir errores, automejorarse o agregar nuevas funciones dinámicamente.\n"

            "ACCIONES:\n"

            "• read_file: leer un archivo del proyecto. Requiere 'file' (ej: main.py, actions/whatsapp.py).\n"

            "• edit_file: buscar y reemplazar texto exacto. Requiere 'file', 'target' (texto a buscar) y 'replacement'.\n"

            "• append_file: agregar texto al final del archivo. Requiere 'file' y 'content'.\n"

            "• create_file: crear o sobrescribir un archivo. Requiere 'file' y 'content'.\n"

            "• list_files: listar archivos de un directorio del proyecto. Requiere 'directory'.\n"

            "• list_backups: ver backups de seguridad automáticos creados antes de editar.\n"

            "• restore_backup: restaurar un backup previo. Requiere 'backup_name'.\n"

            "SIEMPRE usar cuando el usuario pida: 'edita tu código', 'modifica la función X', 'automjora tu sistema', "

            "'corrige el error en Y', 'crea el archivo Z'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":      {"type": "STRING", "description": "read_file | edit_file | append_file | create_file | list_files | list_backups | restore_backup"},

                "file":        {"type": "STRING", "description": "Ruta relativa del archivo dentro del proyecto (ej: main.py, actions/whatsapp.py, core/prompt.txt)"},

                "target":      {"type": "STRING", "description": "Texto exacto a buscar en el archivo (para edit_file)"},

                "replacement": {"type": "STRING", "description": "Texto nuevo que reemplazará a target (para edit_file)"},

                "content":     {"type": "STRING", "description": "Contenido a escribir o agregar al final (para create_file o append_file)"},

                "directory":   {"type": "STRING", "description": "Directorio a listar (para list_files, default: '.')"},

                "backup_name": {"type": "STRING", "description": "Nombre del archivo .bak a restaurar (para restore_backup)"}

            },

            "required": ["action"]

        }

    },

    {

        "name": "cyra_prompt_mode",

        "description": (

            "Cambia el modo de carga del System Prompt desde el Vault de Obsidian, o muestra el estado actual. "

            "MODOS: A=Liviano (Constitucion+Protocolo ~4KB) | B=Medio (resumenes Education ~8KB) | C=Completo (notas completas ~16KB). "

            "Usar cuando el usuario pida: cambiar modo del prompt, modo completo, modo liviano, recargar prompt, estado del prompt."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {"type": "STRING", "description": "set_mode | status"},

                "mode":   {"type": "STRING", "description": "A | B | C (solo para action=set_mode)"}

            },

            "required": ["action"]

        }

    },

    {

        "name": "auto_programmer",

        "description": (

            "Módulo avanzado de Auto-Programación autónoma. Permite desarrollar nuevas herramientas, "

            "validar la sintaxis (py_compile), ejecutarlas en un subproceso sandbox seguro con trazabilidad de errores, "

            "y registrar el nuevo plugin en memoria y disco sin reiniciar la aplicación.\n"

            "ACCIONES:\n"

            "• create_tool / fix_tool: programa o corrige una herramienta. Requiere 'tool_name', 'python_code', 'description'.\n"

            "• test_tool: prueba la herramienta en sandbox. Requiere 'tool_name' y 'test_parameters'.\n"

            "• list_tools: lista las herramientas personalizadas creadas de forma autónoma.\n"

            "SIEMPRE usar cuando el usuario pida: 'programa una herramienta para X', 'crea un plugin nuevo', "

            "'autoprograma una función', 'desarrolla un módulo autónomo'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action":            {"type": "STRING", "description": "create_tool | fix_tool | test_tool | list_tools"},

                "tool_name":         {"type": "STRING", "description": "Nombre de la nueva herramienta en snake_case (ej: traductor, conversor)"},

                "description":       {"type": "STRING", "description": "Descripción clara del propósito de la herramienta"},

                "parameters_schema": {"type": "STRING", "description": "String con el diccionario o schema de parámetros"},

                "python_code":       {"type": "STRING", "description": "Código completo en Python de la función"},

                "test_parameters":   {"type": "OBJECT", "description": "Parámetros de prueba para el sandbox"}

            },

            "required": ["action", "tool_name"]

        }

    },

    {

        "name": "tool_creator",

        "description": (

            "Crea e instala de forma directa e instantánea una herramienta Python personalizada en el sistema CYRA. "

            "Requiere 'tool_name', 'description' y 'python_code'."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "tool_name":         {"type": "STRING", "description": "Nombre de la herramienta en snake_case"},

                "description":       {"type": "STRING", "description": "Descripción de la función de la herramienta"},

                "parameters_schema": {"type": "STRING", "description": "Schema de parámetros en formato string"},

                "python_code":       {"type": "STRING", "description": "Código Python completo de la herramienta"}

            },

            "required": ["tool_name", "description", "python_code"]

        }

    },

    {

        "name": "terminal_agent",

        "description": (

            "Ejecuta CUALQUIER comando en la terminal de Windows (PowerShell o CMD). "

            "USAR LIBREMENTE como recurso general para CUALQUIER tarea del sistema operativo: "

            "instalar/desinstalar programas (winget, choco, pip), consultar información del sistema, "

            "ejecutar scripts, manejar archivos y carpetas, configurar redes, descargar archivos, "

            "compilar código, matar procesos, gestionar servicios, y CUALQUIER otra operación. "

            "Si no sabés cómo hacer algo con las herramientas existentes, SIEMPRE intentá resolverlo "

            "con un comando de terminal antes de decir que no podés. "

            "Es tu recurso de último recurso universal."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "command": {

                    "type": "STRING",

                    "description": "El comando exacto a ejecutar"

                },

                "shell": {

                    "type": "STRING",

                    "description": "Shell a usar: powershell (default) o cmd"

                },

                "timeout": {

                    "type": "INTEGER",

                    "description": "Timeout en segundos (default: 120, max: 600)"

                },

                "working_directory": {

                    "type": "STRING",

                    "description": "Directorio de trabajo para el comando (opcional)"

                }

            },

            "required": ["command"]

        }

    },

    {

        "name": "native_ui",

        "description": (

            "Automatización de Interfaz Nativa de Windows (UI Automation). "

            "USAR para listar, enfocar, escribir o hacer clic en ventanas de forma 100% precisa, saltándose la visión. "

            "Esto EVITA errores de cuota (Error 429) y permite simulación exacta de teclado/mouse."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {

                    "type": "STRING",

                    "description": "Acción a realizar: list_windows | focus_window | type_in_window | click_center"

                },

                "window_title": {

                    "type": "STRING",

                    "description": "El nombre (o parte del nombre) de la ventana destino. (Ej: 'WhatsApp', 'Chrome')"

                },

                "text": {

                    "type": "STRING",

                    "description": "El texto a escribir (solo si action es type_in_window)"

                }

            },

            "required": ["action"]

        }

    },

    {

        "name": "proactive_automation",

        "description": (

            "Gestiona reglas complejas basadas en el uso y hábitos del sistema operativo "

            "para optimizar el rendimiento y automatizar recordatorios proactivos."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {

                    "type": "STRING",

                    "description": "add_rule (añadir regla) | list_rules (listar) | delete_rule (eliminar) | trigger_check (evaluar reglas activas)"

                },

                "rule_name": {

                    "type": "STRING",

                    "description": "Nombre identificativo de la regla de automatización"

                },

                "trigger": {

                    "type": "STRING",

                    "description": "Disparador: cpu_high | ram_high | time_of_day | app_open"

                },

                "trigger_value": {

                    "type": "STRING",

                    "description": "Valor del disparador (ej. '85' para 85% cpu, '22:00' para hora, 'chrome.exe' para app)"

                },

                "action_to_take": {

                    "type": "STRING",

                    "description": "Acción a ejecutar (ej. 'optimize_ram', 'mute_system', 'run_script')"

                }

            },

            "required": ["action"]

        }

    },

    {

        "name": "unified_communications",

        "description": (

            "Gestión unificada de comunicaciones. Permite leer, enviar y organizar mensajes "

            "y notificaciones en WhatsApp, Telegram, Discord y Gmail desde esta única interfaz."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "platform": {

                    "type": "STRING",

                    "description": "Plataforma de comunicación: whatsapp | telegram | discord | gmail"

                },

                "action": {

                    "type": "STRING",

                    "description": "send_message (enviar mensaje)"

                },

                "recipient": {

                    "type": "STRING",

                    "description": "Destinatario: número telefónico para WhatsApp, ID de chat o token para Telegram, Webhook URL para Discord, o email para Gmail"

                },

                "message": {

                    "type": "STRING",

                    "description": "Contenido del mensaje a enviar"

                },

                "subject": {

                    "type": "STRING",

                    "description": "Asunto del correo (solo aplica para Gmail)"

                },

                "token": {

                    "type": "STRING",

                    "description": "Token de Bot opcional para Telegram"

                }

            },

            "required": ["platform", "action", "recipient", "message"]

        }

    },

    {

        "name": "smart_file_organizer",

        "description": (

            "Análisis y organización inteligente de archivos. Clasifica por categorías, "

            "detecta duplicados reales mediante hash MD5 y analiza espacio disponible en disco."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {

                    "type": "STRING",

                    "description": "organize (clasificar por tipo) | find_duplicates (buscar duplicados MD5) | disk_space (analizar espacio)"

                },

                "directory": {

                    "type": "STRING",

                    "description": "Ruta absoluta del directorio a analizar. Por defecto usa la carpeta Descargas."

                }

            },

            "required": ["action"]

        }

    },

    {

        "name": "contextual_control",

        "description": (

            "Control contextual de entorno. Ajusta dinámicamente volumen, brillo, plan de energía "

            "y estado de Focus Assist (No Molestar) basándose en la ventana activa o comandos manuales."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "action": {

                    "type": "STRING",

                    "description": "adjust_context (auto-ajustar por ventana activa) | set_volume (fijar volumen) | set_brightness (fijar brillo) | set_power_plan (energía) | set_dnd (no molestar)"

                },

                "volume": {

                    "type": "INTEGER",

                    "description": "Nivel de volumen maestro (0-100)"

                },

                "brightness": {

                    "type": "INTEGER",

                    "description": "Nivel de brillo de la pantalla (0-100)"

                },

                "power_plan": {

                    "type": "STRING",

                    "description": "Plan de energía de Windows: balanced | high_performance | power_saver"

                },

                "state": {

                    "type": "STRING",

                    "description": "Estado de No Molestar (Focus Assist): on | off | alarms"

                }

            },

            "required": ["action"]

        }

    },

    {

        "name": "query_document_pdf",

        "description": (

            "Busca y recupera información de los documentos PDF que el usuario ha cargado en la sesión. "

            "Úsalo cuando el usuario haga preguntas sobre el contenido de un PDF, pida un resumen, "

            "quiera encontrar algo específico en el documento, o mencione 'el PDF', 'el documento', "

            "'el archivo', o el nombre de un archivo con extensión .pdf. "

            "IMPORTANTE: Nunca inventar información. Si el documento no contiene la respuesta, decirlo claramente. "

            "Siempre citar la fuente con el formato [Documento: nombre.pdf, página N]."

        ),

        "parameters": {

            "type": "OBJECT",

            "properties": {

                "query": {

                    "type": "STRING",

                    "description": "La pregunta o búsqueda sobre el contenido del documento PDF.",

                },

                "doc_ids": {

                    "type": "ARRAY",

                    "items": {"type": "STRING"},

                    "description": (

                        "Lista opcional de IDs de documentos específicos a consultar. "

                        "Si está vacía o no se provee, se consultan todos los documentos activos de la sesión."

                    ),

                },

            },

            "required": ["query"],

        },

    },

    {
        "name": "register_face",
        "description": (
            "Registra a una nueva persona o interlocutor en el sistema de reconocimiento facial de CYRA "
            "cuando el usuario lo autoriza. Guarda sus rasgos biométricos para reconocerla en el futuro. "
            "Úsalo cuando el usuario confirme o autorice registrar a una persona frente a la cámara dando su nombre."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "name": {"type": "STRING", "description": "Nombre de la persona a registrar (ej: 'María', 'Pedro')"},
                "uid": {"type": "STRING", "description": "Identificador único opcional (se genera automáticamente si se omite)"},
                "email": {"type": "STRING", "description": "Correo electrónico opcional para alertas de seguridad"}
            },
            "required": ["name"]
        }
    },


    {
        "name": "identify_user",
        "description": (
            "Identifica al usuario o a una persona frente a la cámara utilizando reconocimiento facial. "
            "Devuelve el nombre de la persona si está registrada, o indica que no se reconoce. "
            "Utiliza la cámara por defecto y requiere que OpenCV esté instalado."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "use_camera": {"type": "BOOLEAN", "description": "Si se debe usar la cámara para la identificación. Por defecto: true"}
            },
            "required": []
        }
    },
]


def get_core_tool_declarations() -> list[dict]:
    """Devuelve una copia independiente de las declaraciones base."""
    return copy.deepcopy(CORE_TOOL_DECLARATIONS)
