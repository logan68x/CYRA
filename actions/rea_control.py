"""Local bridge to an explicitly configured REA CLI, with bounded static operations."""
import json
import subprocess
from pathlib import Path
from core.skill_packages import ROOT

OPERATIONS = {
    'inspect': 'inspect-artifact',
    'javascript': 'analyze-javascript-application',
    'pe_resources': 'inspect-pe-resources',
}


def rea_control(parameters, player=None, speak=None):
    try:
        cfg = json.loads((ROOT / 'config' / 'rea_bridge.json').read_text(encoding='utf-8'))
        command = cfg.get('command')
        if not isinstance(command, list) or not command or any(not isinstance(x, str) for x in command):
            raise ValueError('La conexión REA no tiene un comando válido.')
        if not Path(command[0]).is_file():
            raise ValueError('No se encontró el ejecutable configurado de REA.')
        operation = parameters.get('operation', 'status')
        if operation == 'status':
            args = ['--version']
        else:
            if operation not in OPERATIONS:
                raise ValueError('Operación no disponible: usá inspect, javascript o pe_resources.')
            supplied = str(parameters.get('path') or '')
            path = Path(supplied).expanduser()
            if not supplied or not path.is_absolute():
                raise ValueError('Indicá la ruta absoluta del archivo o aplicación que querés analizar.')
            path = path.resolve(strict=True)
            args = [OPERATIONS[operation], str(path), '--format', 'json', '--full-output']
            if operation == 'javascript':
                args += ['--analysis-timeout-ms', '45000', '--max-heap-mb', '512']
        # Argument array, never a shell command. No target launch or package download.
        result = subprocess.run(command + args, capture_output=True, text=True, encoding='utf-8',
                                errors='replace', timeout=65, cwd=str(ROOT),
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        output = result.stdout.strip()
        success = result.returncode == 0
        try:
            envelope = json.loads(output)
            if isinstance(envelope, dict) and envelope.get('ok') is False:
                success = False
        except ValueError:
            pass
        report = ''
        if len(output) > 36000:
            import uuid
            folder = ROOT / 'logs' / 'rea'
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / (uuid.uuid4().hex + '.json')
            path.write_text(output, encoding='utf-8')
            report = str(path)
        return {'ok': success, 'operation': operation, 'output': output[:36000],
                'truncated': len(output) > 36000, 'full_report': report, 'error': result.stderr[-1500:] if result.returncode else '',
                'scope': 'CLI local; no ejecuta el archivo analizado. Descompilación nativa y otros proveedores no verificados.'}
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        return {'ok': False, 'error': str(error)}
