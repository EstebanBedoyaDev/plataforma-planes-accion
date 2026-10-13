-- BD aislada para el test de integración de migraciones (apps/api/tests/integration).
-- Solo corre al crear el volumen por primera vez; con un volumen existente, ejecútalo a mano como root.
CREATE DATABASE IF NOT EXISTS planes_test CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
GRANT ALL PRIVILEGES ON planes_test.* TO 'planes'@'%';
