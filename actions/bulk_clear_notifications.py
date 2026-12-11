def bulk_clear_notifications(parameters: dict, player=None) -> str:
    """Elimina de forma masiva todos los correos de la categoría 'Notificaciones' de Gmail."""
    try:
        from actions import gmail_control
        
        # Asumo que _get_service y _bulk_clear_notifications ya están disponibles en gmail_control tras la edición anterior
        service, err = gmail_control._get_service()
        if err:
            return f"Error de autenticación para eliminar notificaciones: {err}"

        return gmail_control._bulk_clear_notifications(service, parameters)
    except Exception as e:
        return f"Error al eliminar notificaciones: {str(e)}. Intente ejecutar 'gmail_control' directamente con action='bulk_clear_notifications'."