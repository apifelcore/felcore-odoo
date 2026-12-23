-- Una copia de la base no debe emitir facturas reales.
UPDATE res_company SET fel_token = NULL, fel_activo = false, fel_conexion = NULL;
