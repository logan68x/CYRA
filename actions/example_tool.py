import os
import time

def list_recent_files(file_type: str, count: int = 5) -> str:
    """Lista archivos recientes en el escritorio por tipo."""
    desktop_path = os.path.join(os.path.expanduser('~'), 'Desktop')
    files = []
    for root, _, filenames in os.walk(desktop_path):
        for filename in filenames:
            if filename.endswith(f".{file_type}"):
                filepath = os.path.join(root, filename)
                files.append((filepath, os.path.getmtime(filepath)))
    
    files.sort(key=lambda x: x[1], reverse=True)
    
    result = f"Archivos .{file_type} recientes en el escritorio:\n"
    for i, (filepath, mtime) in enumerate(files[:count]):
        timestamp = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(mtime))
        result += f"- {filename} (Modificado: {timestamp})\n"
    
    if not files:
        return f"No se encontraron archivos .{file_type} recientes en el escritorio."
    return result

def example_tool(parameters: dict, player=None) -> str:
    file_type = parameters.get("file_type", "pdf")
    count = parameters.get("count", 5)
    return list_recent_files(file_type, count)