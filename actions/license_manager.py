def license_manager(parameters: dict, player=None) -> str:
    action = parameters.get("action")
    client_name = parameters.get("client_name", "")
    license_code = parameters.get("license_code", "")
    domain = parameters.get("domain", "")

    if action == "generate":
        if not client_name or not domain:
            return "Error: Se requiere nombre de cliente y dominio para generar la licencia."
        simulated_code = f"LICENSE-{hash(client_name + domain) % 100000000}"
        return f"Licencia generada para {client_name} en el dominio {domain}. Código: {simulated_code}. Periodo de prueba inicial: 30 días."

    elif action == "validate":
        if not license_code:
            return "Error: Se requiere el código de licencia para validar."
        return f"Validación exitosa para la licencia {license_code}. Software activado para el dominio {domain}."

    elif action == "program":
        return f"Configuración de licencia programada. Periodo de prueba estándar: 30 días. Activación ilimitada al ingresar código válido."
    
    else:
        return "Acción no reconocida. Use 'validate', 'generate' o 'program'."