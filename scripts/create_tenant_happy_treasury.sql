-- ============================================================
-- SQL para registrar el sistema "happy treasury" en sec-api
-- y crear un nuevo tenant con su contrato y usuario admin.
-- ============================================================

-- Reemplazar los UUID si es necesario.
-- El UUID del sistema es el valor que debe usarse en AUTH_API_KEY / x-api-key.
-- El UUID del tenant es el valor que debe usarse en client-id.

SET @system_uuid  = '8b69008e-cce1-11f1-bff7-92d8c88c7c37';
SET @tenant_uuid  = '8666d3d6-c254-4fbf-8566-29ec69da19bc';
SET @admin_user   = 'admin';
SET @admin_pass   = '$2b$12$LYmiqUthEFnaixO66f95ouHWI6DvpWoEdwHFHIj5ep.q1YqNPYXfu'; -- Admin123!
SET @company_name = 'Tesorería Feliz Cliente';

-- ------------------------------------------------------------
-- 1. Sistema SaaS: happy treasury
-- ------------------------------------------------------------
INSERT INTO saas_system (name, visible, uuid, status)
VALUES ('happy treasury', 1, @system_uuid, 'ENABLED')
ON DUPLICATE KEY UPDATE
    name    = VALUES(name),
    visible = VALUES(visible),
    status  = VALUES(status);

SET @system_id = (SELECT id FROM saas_system WHERE uuid = @system_uuid);

-- ------------------------------------------------------------
-- 2. Tenant / Cliente
-- ------------------------------------------------------------
INSERT INTO tenant (name_company, uuid, razon_social, contacto, mail_contacto)
VALUES (@company_name, @tenant_uuid, @company_name, 'Administrador', 'admin@tesoreriafeliz.cl')
ON DUPLICATE KEY UPDATE
    name_company = VALUES(name_company),
    razon_social = VALUES(razon_social),
    contacto     = VALUES(contacto),
    mail_contacto = VALUES(mail_contacto);

SET @tenant_id = (SELECT id FROM tenant WHERE uuid = @tenant_uuid);

-- ------------------------------------------------------------
-- 3. Contrato vigente entre el sistema y el tenant
-- ------------------------------------------------------------
INSERT INTO tenant_contract (create_at, update_at, tenant_id, system_id, signature_id, signature_date, finish_at, status)
VALUES (NOW(), NOW(), @tenant_id, @system_id, NULL, NOW(), NULL, 'ACTIVE')
ON DUPLICATE KEY UPDATE
    update_at  = NOW(),
    status     = VALUES(status),
    finish_at  = VALUES(finish_at);

-- ------------------------------------------------------------
-- 4. Usuario administrador del tenant
-- ------------------------------------------------------------
INSERT INTO oauth (create_at, update_at, username, password, last_login, status, role, realname, claims, tenant_id)
VALUES (NOW(), NOW(), @admin_user, @admin_pass, NULL, 'ACTIVE', 'ADMIN', 'Administrador Tesorería Feliz', 'RW', @tenant_id)
ON DUPLICATE KEY UPDATE
    update_at = NOW(),
    password  = VALUES(password),
    status    = VALUES(status),
    role      = VALUES(role),
    realname  = VALUES(realname),
    claims    = VALUES(claims);

-- ------------------------------------------------------------
-- Resumen
-- ------------------------------------------------------------
SELECT
    s.uuid AS x_api_key,
    s.name AS sistema,
    t.uuid AS client_id,
    t.name_company AS tenant,
    tc.status AS estado_contrato,
    o.username AS usuario_admin,
    o.role AS rol
FROM saas_system s
JOIN tenant_contract tc ON tc.system_id = s.id
JOIN tenant t ON t.id = tc.tenant_id
JOIN oauth o ON o.tenant_id = t.id
WHERE s.uuid = @system_uuid
  AND t.uuid = @tenant_uuid
  AND o.username = @admin_user;
