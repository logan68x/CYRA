import subprocess
import os

def scan_with_mrt(parameters: dict, player=None) -> str:
    action = parameters.get("action", "quick")
    
    # MRT is typically located in C:\Windows\System32
    mrt_path = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32\\mrt.exe")
    
    if not os.path.exists(mrt_path):
        return "Error: MRT no se encontró en la ruta estándar."

    command = [mrt_path]
    
    if action == "full":
        command.append("/F") # /F for full scan, /Q for quick (no user interaction)
        scan_type = "completo"
    else:
        command.append("/Q")
        scan_type = "rápido"

    try:
        # Running MRT silently might be complex due to UI, using /Q for minimal interaction
        subprocess.Popen(command)
        return f"Herramienta 'scan_mrt' creada. Ejecutando análisis {scan_type} con MRT en segundo plano. Esto puede tardar."
    except Exception as e:
        return f"Error al ejecutar MRT: {str(e)}"