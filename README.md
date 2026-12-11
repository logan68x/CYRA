# CYRA — Tu Asistente Inteligente Modular, Cercano y Multi-Entorno

## ¿Qué es CYRA y qué hace?

**CYRA** es un asistente inteligente de escritorio desarrollado en Python que te acompaña por **chat y voz** adaptándose al contexto en el que estés: **estudiando**, **conversando** o **trabajando**.

A diferencia de un chat pasajero que olvida todo al cerrar la ventana, CYRA está diseñada para **conocerte con el tiempo, entender tus objetivos y aconsejarte con criterio**, manteniendo tu información privada protegida en tu propio equipo:

- **Te escucha y habla con naturalidad:** conversación fluida por texto o voz (con IA local **Ollama** sin depender de la nube, o tus propias claves *BYOK*).
- **Aprende contigo (`Educativo` + FSRS):** modo socrático paciente que organiza repasos inteligentes de lo que estás estudiando mediante repetición espaciada (**FSRS**).
- **Te acompaña en el día a día (`Charlas`):** conversación cercana, natural y empática para intercambiar ideas o pasar el tiempo.
- **Te asiste en tu trabajo (`Laboral`):** respuestas técnicas y ejecutivas directas, recordando tus proyectos y exigiendo **confirmación humana explícita** antes de ejecutar acciones externas.
- **Memoria profunda con privacidad local (`DeepMemory`):** recuerda tus preferencias, metas y contexto en SQLite local con separación física `local_only` para que tus datos personales no salgan hacia modelos externos.
- **Conectividad estándar (`MCP` y `A2A`):** preparada para integrarse con herramientas y agentes externos mediante plantillas declarativas seguras, deshabilitadas por defecto hasta que las autorices.

---

## Descargar e instalar CYRA Free (Edición Pública Base)

Este repositorio público contiene **exclusivamente la base ejecutable pura de CYRA Free**, lista para clonar, probar y usar gratis sin muros artificiales en sus funciones base.

### Qué incluye CYRA Free
- Chat inteligente y conversación por voz base.
- Cambio automático o manual de entorno: `/modo educativo` (con repaso **FSRS**), `/modo charlas` y `/modo laboral`.
- Memoria profunda local con aislamiento `local_only`.
- Gestión diaria: abrir aplicaciones, **tareas**, **recordatorios y alarmas**, **clima**, **noticias**, centro multimedia (**YouTube**), utilidades base de **Google** / **Telegram**, visión de pantalla base y conectores **MCP / A2A** base.

### Instalación rápida en Windows / Python (`3.11+` / `3.12+`)

1. Clona el repositorio oficial de **CYRA Free**:
   ```bash
   git clone https://github.com/logan68x/CYRA.git
   cd CYRA
   ```
2. Crea tu entorno virtual e instala las dependencias base:
   ```bash
   python -m venv .venv
   # En Windows:
   .venv\Scripts\activate
   pip install -r requirements-free.txt
   ```
3. Configura tu clave API en **Configuración → Modelos & APIs** (opcionalmente copiando `.env.example` → `.env`).
4. Inicia **CYRA Free**:
   ```bash
   python main_free.py
   # O con doble clic en Windows:
   Iniciar-CYRA-Free.cmd
   ```

---

## Alcance de CYRA Pro y Enterprise (Acceso desde la Web tras instalar CYRA Free)

Una vez que instalas y pruebas **CYRA Free**, podés dar el salto a **CYRA Pro** o **CYRA Enterprise** desde la web oficial **[cyra.com.ar](https://cyra.com.ar)** (distribuido mediante **repositorio privado** e **instalador Windows comercial**).

### Lo que desbloquea CYRA Pro / Enterprise
- **Configuración integrada Multi-Modelo y Routing por tarea (`Modelos & APIs`):**
  - En lugar de usar un solo modelo fijo, **CYRA Pro** incluye panel integrado para configurar, combinar y enrutar automáticamente múltiples modelos según cada tipo de tarea (`code`, `reasoning`, `creative`, `fast`, `analysis`, `document`, `translation`):
  - **Ollama local** (perfiles cognitivo, programador y razonador sin depender de la nube).
  - **9ROUUTER / OmniRoute local** y **OpenRouter cloud** (Claude Sonnet 4.5 / Haiku 3.5, GPT-4o, DeepSeek R1, Llama 4 Maverick, Gemini Pro).
  - **Google Gemini directo**, **Groq**, **OpenAI**, **Anthropic**, **DeepSeek** y proveedores personalizados, con claves cifradas en `ConfigRegistry` y respaldo automático ante falta de cuota.
- **Orquestación Multi-Agente (`23` roles especializados) + Ecosistema de Herramientas:**
  - **Hermes** (enlace estratégico, inteligencia de amenazas y delegación coordinada).
  - **Comfy Desktop (`ComfyUI`)** local (`Z-Image Turbo`) para creación de piezas visuales sin costo por imagen en la nube, junto a **Instagram**, **Spotify** y **FFmpeg / Filmora**.
  - **Telegram** integrado y **WhatsApp Business** completo (lectura por lista blanca, resúmenes asistidos, transcripción Whisper y audios Kore en Enterprise).
  - **Segundo Cerebro (Obsidian)**, **Documentos avanzados**, **Navegador web autorizado**, **Agente Programador + GitHub**, **Edificio Cognitivo + A2A**, **Compañero Móvil**, **Ventas / Stock / Facturación ARCA** y **Ciberseguridad defensiva**.

| Área | CYRA Free (Este repo público) | CYRA Pro (Web · Repo privado) | CYRA Enterprise (Empresas) |
|---|---|---|---|
| **Base interactiva** (Chat, Voz base, Memoria Profunda, Modos FSRS/Charlas/Laboral) | Incluido | Incluido | Incluido |
| **Productividad base** (Tareas, Recordatorios, Clima, Noticias, YouTube, Google/Telegram base) | Incluido | Incluido | Incluido |
| **Panel Multi-Modelo integrado (`Modelos & APIs`):** Ollama + 9ROUUTER + OpenRouter + Groq + BYOK | — | **Incluido** | **Incluido** |
| **Multi-Agente + Herramientas:** **Hermes**, **Comfy Desktop**, Obsidian, Documentos, Dev/GitHub | — | **Incluido** | **Incluido** |
| **Navegación web autorizada, Spotify, Instagram (borradores) y Compañero Móvil** | — | **Incluido** | **Incluido** |
| **WhatsApp Business, Ventas / ARCA, Ciberseguridad defensiva y Políticas Enterprise** | — | — | **Incluido** |

Cuando dentro de **CYRA Free** solicitas una función de **Pro** o **Enterprise**, la propia aplicación te indica el plan necesario y el acceso desde **[cyra.com.ar](https://cyra.com.ar)**.

---

## Invítame un café & Asesoramiento ☕

Si **CYRA Free** te ahorra tiempo o te ayuda a estudiar o trabajar mejor, puedes apoyar el proyecto **a voluntad (el valor de un café)**:

- **Invítame un café (aporte voluntario):** `https://ko-fi.com/logan68x` *(actualizable con Ko-fi, Buy Me a Coffee o MercadoPago)*
- **Acceso a CYRA Pro, soporte técnico y asesoramiento personalizado:** a través de **[cyra.com.ar](https://cyra.com.ar)** (detalles en [SUPPORT.md](./SUPPORT.md)).

---

## Licencia

Esta base pública **CYRA Free** se distribuye bajo licencia **Apache 2.0** (ver [LICENSE](./LICENSE)).  
Los módulos avanzados, configuraciones multi-agente/multi-modelo Pro, compilaciones firmadas y código de **CYRA Pro / Enterprise** se distribuyen aparte desde su repositorio privado bajo licencia comercial.
