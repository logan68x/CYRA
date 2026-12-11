"""CYRA's model-facing access to installed skill instructions and references."""
from core import skill_packages as packages
from core.skills_manager import list_available_skills, set_active_skill


def skills_control(parameters, player=None, speak=None):
    action = str(parameters.get('action', 'list'))
    skill = str(parameters.get('skill', ''))
    try:
        if action == 'list':
            return {'ok': True, 'skills': list_available_skills()}
        if action == 'read':
            return {'ok': True, 'skill': skill, 'text': packages.resource(skill, parameters.get('resource') or 'SKILL.md'),
                    'integration': ('Usá rea_control para REA. La CLI instalada no equivale a un servidor MCP con todos los proveedores. '
                                    'En el cuaderno respetá la aprobación del usuario antes de guardar, modificar o borrar notas. '
                                    'El archivo CLAUDE.md es una convención de otra aplicación: CYRA carga estas instrucciones por su gestor de skills.')}
        if action == 'activate':
            return set_active_skill(skill)
        return {'ok': False, 'error': 'Acción desconocida. Usá list, read o activate.'}
    except (OSError, ValueError) as error:
        return {'ok': False, 'error': str(error)}
