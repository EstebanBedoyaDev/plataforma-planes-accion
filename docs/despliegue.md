# Despliegue a producción — Agroaceite en Acción

Guía paso a paso para publicar la plataforma en una VM gratuita de Oracle Cloud con un dominio de DuckDNS y HTTPS
automático. Cada bloque de comandos dice **dónde** se escribe:

- 💻 **PC**: tu computadora (PowerShell en Windows o una terminal de WSL/Linux/macOS).
- 🖥️ **Servidor**: la VM, conectado por SSH (`ssh ubuntu@<IP>`).

En esta guía, `planes-ejemplo.duckdns.org` y `203.0.113.10` son ejemplos: cámbialos por tu subdominio y tu IP
reservada. Nada de eso (ni contraseñas, correos o IP reales) va al repositorio.

**Secretos.** La contraseña de Gmail, las de la BD y `SECRET_KEY` se escriben solo en el servidor, en
`infra/.env.prod` (permisos 600). Nunca se pegan en un chat, un commit, un ticket ni en la línea de comando.

## 0. Qué se instala

Una sola VM con Docker Compose (`infra/docker-compose.prod.yml`):

| Servicio | Qué hace | Puertos |
|---|---|---|
| `caddy` | HTTPS automático (Let's Encrypt), sirve la web construida y pasa `/api` a la API; cabeceras de seguridad; log de acceso sin datos personales | **80 y 443** (los únicos publicados) |
| `api` | FastAPI (uvicorn, 2 workers), usuario sin privilegios | interno |
| `mysql` | MySQL 8.4, volumen persistente | interno (red sin salida) |

Fuera de los contenedores, en el **cron del servidor** (`infra/cron.d/planes`):

- el job de avisos cada 15 minutos;
- el respaldo diario.

Las imágenes se etiquetan con el commit, para que el rollback reuse la anterior sin reconstruir.

**Hora del servidor: UTC.** La VM queda en UTC (no la cambies). La app calcula "hoy" con `PLANT_TZ`
(America/Guatemala, UTC-6, sin horario de verano). Las horas del cron se escriben en UTC: el respaldo de las **02:30
de la planta corre a las 08:30 UTC**.

## 1. Oracle Cloud (Always Free)

### 1.1 Crear la VM
1. En la consola de Oracle: *Compute → Instances → Create instance*.
2. **Image**: Canonical Ubuntu 24.04 (la variante *aarch64*, la que ofrece para Ampere).
3. **Shape**: *Ampere → VM.Standard.A1.Flex*, **2 OCPU y 12 GB** de memoria (dentro de lo gratis).
4. **Boot volume**: 100 GB (*Specify a custom boot volume size*). Hasta 200 GB en total es gratis.
5. **SSH keys**: *Upload public key files* o *Paste public keys*. La llave la creas en tu PC:

   💻 PC
   ```bash
   ssh-keygen -t ed25519 -C "planes-servidor" -f ~/.ssh/planes_oracle
   # Sube o pega el contenido de ~/.ssh/planes_oracle.pub (la .pub; la otra no sale de tu PC)
   ```
6. **"Out of capacity"** es frecuente con A1. Prueba otro *Availability Domain* (AD-1, AD-2, AD-3) en la misma
   pantalla o reintenta más tarde (de madrugada suele haber cupo). No hay que pagar ni cambiar de región.

### 1.2 IP pública reservada
La IP efímera cambia si recreas la instancia; la reservada no.
1. *Networking → IP Management → Reserved public IPs → Reserve public IP address*.
2. En la instancia: *Attached VNICs → (VNIC) → IPv4 Addresses → (IP privada) → Edit*. Elige *No public IP* y
   guarda. Luego vuelve a editar, elige *Reserved public IP* y selecciona la reservada.

### 1.3 Abrir 80 y 443 en la Security List
*Networking → Virtual cloud networks → (tu VCN) → Security Lists → Default Security List → Add Ingress Rules*:
- Source `0.0.0.0/0`, IP Protocol TCP, Destination port `80`.
- Source `0.0.0.0/0`, IP Protocol TCP, Destination port `443`.
- (Opcional, HTTP/3) Source `0.0.0.0/0`, UDP, Destination port `443`.

El 22 (SSH) ya viene abierto. No abras 3306: MySQL no se publica.

### 1.4 Aviso: Oracle reclama instancias Always Free "inactivas"
- **Riesgo.** En cuentas *Always Free*, Oracle puede detener y recuperar una instancia que pasa 7 días con muy poco
  uso de CPU, red y memoria. Una app con pocos usuarios puede quedar por debajo de ese umbral.
- **Recomendado: pasar la cuenta a *Pay As You Go*** (*Billing → Upgrade and Manage Payment*).
  - Las instancias Always Free siguen gratis: no cobra mientras no salgas de los límites gratuitos (A1 hasta 4 OCPU y
    24 GB en total, 200 GB de disco).
  - Oracle no recupera instancias de cuentas de pago.
  - Crea un **presupuesto con alerta** (*Billing → Budgets*, p. ej. 1 USD) para enterarte de cualquier cargo.
- **No** uses scripts que consuman CPU a propósito para parecer activo: van contra las condiciones de Oracle.

## 2. Preparar el servidor

### 2.1 Primera conexión y actualizaciones
💻 PC
```bash
ssh -i ~/.ssh/planes_oracle ubuntu@203.0.113.10
```
🖥️ Servidor
```bash
sudo apt update && sudo apt -y full-upgrade
sudo apt -y install git unattended-upgrades netfilter-persistent
sudo dpkg-reconfigure -plow unattended-upgrades   # "Yes": parches de seguridad automáticos
timedatectl                                       # debe decir "Time zone: Etc/UTC": déjalo así
sudo reboot                                       # si full-upgrade instaló un kernel nuevo
```

### 2.2 iptables de la imagen de Oracle (¡importante!)
Las imágenes Ubuntu de Oracle traen reglas de iptables que **rechazan todo menos el 22**, aunque la Security List
deje pasar 80/443. Hay que insertar los ACCEPT **antes** de la regla `REJECT` y guardarlos.

🖥️ Servidor
```bash
sudo iptables -L INPUT --line-numbers -n
# Busca el número de la línea "REJECT ... reject-with icmp-host-prohibited" (p. ej. 5) y úsalo abajo:
sudo iptables -I INPUT 5 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 5 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo iptables -I INPUT 5 -m state --state NEW -p udp --dport 443 -j ACCEPT   # opcional (HTTP/3)
sudo iptables -L INPUT --line-numbers -n          # los ACCEPT deben quedar ANTES del REJECT
sudo netfilter-persistent save                    # que sobrevivan al reinicio
```

### 2.3 Docker
Del repositorio oficial de Docker (incluye arm64):

🖥️ Servidor
```bash
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt update && sudo apt -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo usermod -aG docker ubuntu     # sal y vuelve a entrar por SSH para que aplique
docker run --rm hello-world
```

### 2.4 Firewall: ufw y Docker
**Docker publica sus puertos con sus propias reglas de iptables y se salta ufw.** Si activas ufw, **no** protege
80/443 ni ningún puerto que publique un contenedor. Lo que protege el servidor es:

- la Security List de Oracle;
- que solo Caddy publique puertos (MySQL y la API no publican ninguno).

ufw es opcional. Si lo usas, permite SSH **antes** de activarlo:

🖥️ Servidor
```bash
sudo ufw allow OpenSSH && sudo ufw enable      # opcional; no cambia nada para 80/443 (los gestiona Docker)
```

### 2.5 SSH solo con llave
Haz esto **sin cerrar** la sesión actual y prueba una sesión nueva antes de salir.

🖥️ Servidor
```bash
sudo tee /etc/ssh/sshd_config.d/99-planes.conf >/dev/null <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
EOF
sudo sshd -t && sudo systemctl reload ssh
```
💻 PC (otra terminal): `ssh -i ~/.ssh/planes_oracle ubuntu@203.0.113.10`. Si entra, ya puedes cerrar la primera.

## 3. DuckDNS (dominio gratis)
1. Entra en <https://www.duckdns.org> y crea el subdominio (p. ej. `planes-ejemplo`).
2. En **current ip** pon la **IP reservada** y pulsa *update ip*.
3. **No** pongas IPv6 (AAAA).
   - Por IPv6, Docker recibe las conexiones con su proxy interno, y la API vería a todos los usuarios con la misma IP.
   - Con una sola IP compartida, el bloqueo de login por IP los bloquearía a todos juntos.
   - El paso 4.10 comprueba que esto esté bien.
4. Comprueba desde tu PC que el subdominio ya apunta a la IP reservada (puede tardar unos minutos):

   💻 PC
   ```bash
   nslookup planes-ejemplo.duckdns.org      # o: dig +short planes-ejemplo.duckdns.org
   # Debe responder 203.0.113.10 (tu IP reservada). Si no, NO levantes Caddy todavía.
   ```

## 4. Primer despliegue (en este orden)

### 4.1 Código y carpetas
- **Repo privado:** el servidor lo clona con una **deploy key de solo lectura**. Se crea en el servidor:
  - 🖥️ `ssh-keygen -t ed25519 -f ~/.ssh/github_planes -N ""`;
  - luego pegas `~/.ssh/github_planes.pub` en GitHub (*Settings → Deploy keys*, sin permiso de escritura).
- **Repo público:** basta con HTTPS.

🖥️ Servidor
```bash
sudo install -d -o ubuntu -g ubuntu /opt/planes /var/lib/planes /var/log/planes
sudo install -d -m 700 -o ubuntu -g ubuntu /var/backups/planes
git clone <URL-del-repositorio> /opt/planes      # con la deploy key: git@github.com:<cuenta>/<repo>.git
cd /opt/planes
```

### 4.2 Paso 1 — Archivo `.env`
🖥️ Servidor
```bash
cd /opt/planes
cp infra/.env.prod.example infra/.env.prod && chmod 600 infra/.env.prod
bash infra/gen-secrets.sh           # SECRET_KEY, contraseñas de MySQL y DATABASE_URL: aleatorias, sin mostrarlas
nano infra/.env.prod                # completa lo que queda (abajo)
```
En el editor completa:

- `DOMAIN` y `PUBLIC_URL` (`https://` + tu subdominio).
- Correo:
  - `SMTP_USERNAME`: la cuenta de Gmail dedicada.
  - `MAIL_FROM`: con **la misma dirección** de la cuenta, p. ej. `"Agroaceite en Acción <<cuenta>@gmail.com>"`. Si es
    otra, Gmail la reescribe o marca los correos como spam.
  - `SMTP_PASSWORD`: la **contraseña de aplicación** de Gmail. Requiere la verificación en dos pasos activa
    (*Cuenta de Google → Seguridad → Contraseñas de aplicaciones*). Pégala solo aquí.
- `LOGIN_TRUSTED_NETWORKS`: se queda **vacía** hasta tener la IP pública de la planta.

No cambies `TRUSTED_PROXIES` (es la IP fija de Caddy) ni `STORAGE_DIR`.

### 4.3 Paso 2 — Construir las imágenes
🖥️ Servidor
```bash
cd /opt/planes
TAG=$(git rev-parse --short HEAD)
IMAGE_TAG=$TAG infra/compose.sh build      # unos minutos la primera vez (arm64)
echo "$TAG" > /var/lib/planes/desplegado   # infra/compose.sh usa esta etiqueta de aquí en adelante
```

### 4.4 Paso 3 — Migraciones
Paso explícito: nunca se hacen solas al arrancar. **Nunca** se corre el seed en producción (además, se niega).

🖥️ Servidor
```bash
infra/compose.sh up -d --wait mysql
infra/compose.sh run --rm --no-deps api alembic upgrade head
```

### 4.5 Paso 4 — Levantar (y el certificado)
Antes de levantar Caddy por primera vez, confirma dos cosas:

1. Que el subdominio ya resuelve a la IP reservada (paso 3.4).
2. Que el **puerto 80 llega desde fuera**. Prueba con un servidor temporal:

   🖥️ Servidor
   ```bash
   sudo python3 -m http.server 80        # temporal; déjalo corriendo
   ```
   💻 PC
   ```bash
   curl -I http://planes-ejemplo.duckdns.org     # debe responder "HTTP/1.0 200 OK"
   ```
   🖥️ Servidor: `Ctrl+C` para cerrar el servidor temporal.

Si no responde, revisa la Security List (1.3) y las reglas de iptables (2.2) **antes** de seguir. Let's Encrypt
limita los intentos fallidos (unos 5 por hora por dominio): insistir con el puerto cerrado puede bloquear el
certificado durante horas.

🖥️ Servidor
```bash
infra/compose.sh up -d --wait
infra/compose.sh ps                                # api "healthy"; caddy "Up"
infra/compose.sh logs -f caddy                     # espera "certificate obtained successfully"; Ctrl+C para salir
```

**Si el certificado no sale**, mira el log: `infra/compose.sh logs caddy | grep -iE "error|challenge|acme"`.

- "connection refused" o "timeout": el 80 no llega (Security List o iptables).
- "NXDOMAIN" o una IP distinta: DuckDNS todavía no apunta a la IP reservada.
- "rateLimited": espera la hora que indica.

Caddy reintenta solo y, si Let's Encrypt falla, prueba con ZeroSSL. Arreglada la causa, `infra/compose.sh restart
caddy`.

### 4.6 Paso 5 — Crear el administrador
Interactivo: tú escribes correo, nombre y contraseña (mín. 12 caracteres). La contraseña no se muestra ni se registra.

🖥️ Servidor
```bash
infra/compose.sh exec api python -m app.cli.create_admin
```

### 4.7 Paso 6 — Correo de prueba (Gmail)
- Equivale a `make mail-test TO=… EXTERNO=1`, pero dentro del contenedor.
- Con `ENV=production` el envío a Gmail está permitido, así que `--servidor-externo` es inofensivo.

🖥️ Servidor
```bash
infra/compose.sh exec -T api python -m app.cli.mail_test --para tu-correo@example.com --servidor-externo
```
Si falla por autenticación, revisa:
- `SMTP_USERNAME` y `SMTP_PASSWORD` (la contraseña de aplicación, no la de la cuenta);
- que la verificación en dos pasos esté activa.

### 4.8 Paso 7 — Job de avisos en simulación y cron
🖥️ Servidor
```bash
infra/compose.sh exec -T api python -m app.cli.alerts --simular      # solo cuenta: no escribe ni envía
sudo install -m 644 infra/cron.d/planes /etc/cron.d/planes          # avisos cada 15 min y respaldo 08:30 UTC
sudo install -m 644 infra/logrotate.d/planes /etc/logrotate.d/planes
```

El cron (en UTC, ver `infra/cron.d/planes`) deja sus salidas en `/var/log/planes/`:
- `alertas.log`: solo conteos e ids. Un código 1 significa que Gmail detuvo el envío (contraseña o cuota).
- El mismo job toma las **fotos diarias de la evolución del cumplimiento** (reglas-negocio §4.2): la línea «Fotos de
  la evolución: N día(s), M fila(s)». La **primera** ejecución tras desplegar la versión con la migración
  `d5b8f2a6c4e1` reconstruye los días anteriores desde `audit_log` (sin paso manual; `--simular` muestra cuántos días
  y filas escribiría). Si algún plan no se pudo reconstruir, su id queda en `audit_log` (`snapshot_run`) y su
  evolución empieza el día anterior a esa primera ejecución (normalmente, el del despliegue).
- `respaldos.log`.

### 4.9 Paso 8 — Prueba de humo desde tu PC
Comprueba:
- HTTPS válido y que HTTP redirige a HTTPS;
- cabeceras de seguridad;
- que la página de entrada carga sin errores;
- `/api` → 401 sin sesión;
- healthcheck de la API.

💻 PC (en el repo, con `make e2e-install` hecho una vez)
```bash
make smoke URL=https://planes-ejemplo.duckdns.org
```

### 4.10 Comprobar que el bloqueo de login ve la IP real
- **Para qué.** La API solo cree la IP que le pasa Caddy, y Caddy pone la del cliente. Esta prueba confirma que no
  ves la del propio Caddy ni la de la red interna de Docker (`172.31.x.x`).
- **Cómo.** Desde el celular (fuera de la red de la planta), intenta entrar con una contraseña incorrecta y luego:

🖥️ Servidor
```bash
infra/compose.sh exec -T mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -N "$MYSQL_DATABASE" -e "SELECT ip LIKE \"172.31.%\" AS interna FROM login_attempts ORDER BY id DESC LIMIT 1"'
# Debe dar 0. Si da 1, el tráfico entra por IPv6 o por un proxy intermedio: revisa DuckDNS (sin AAAA)
```

### 4.11 Paso 9 — Prueba de restauración
🖥️ Servidor
```bash
infra/backup.sh                     # respaldo ahora (además del diario)
infra/restore.sh --prueba           # restaura el último en una BD temporal, compara conteos, comprueba que cada fila tenga su archivo, y la borra
```
Debe terminar con "Prueba de restauración OK". Anota la fecha en el registro de respaldos (sección 6).

### 4.12 Prueba de reinicio
Comprueba que todo vuelve solo después de reiniciar, y que las reglas de Oracle y las de Docker quedan en orden:
- Docker está habilitado en systemd;
- los contenedores tienen `restart: unless-stopped`;
- las reglas de iptables se guardaron con `netfilter-persistent`.

🖥️ Servidor
```bash
sudo reboot
```
💻 PC (espera 1–2 minutos)
```bash
ssh -i ~/.ssh/planes_oracle ubuntu@203.0.113.10 'cd /opt/planes && infra/compose.sh ps && sudo iptables -L INPUT --line-numbers -n | head -12'
make smoke URL=https://planes-ejemplo.duckdns.org
```
Los tres servicios deben estar arriba, los ACCEPT de 80/443 antes del REJECT y el humo en verde.

### 4.13 Primera copia al PC
Haz ya la primera copia de los respaldos a tu PC (sección 6.2).

## 5. Operación diaria

### Actualizar (nueva versión de `main`)
🖥️ Servidor
```bash
cd /opt/planes && infra/deploy.sh
```
`deploy.sh` hace, en este orden:
1. `git pull --ff-only`;
2. construye las imágenes con la etiqueta del commit;
3. **respaldo previo** (`antes-de-<commit>`);
4. migraciones;
5. `up -d`;
6. guarda la etiqueta anterior para el rollback;
7. prueba de humo, dentro de un contenedor de Playwright: no hace falta Node en el servidor.

Después, pásale también el humo desde tu PC.

### Ver logs (sin datos personales)
🖥️ Servidor
```bash
infra/compose.sh logs --tail=100 api          # errores de la API (sin log de acceso)
infra/compose.sh logs --tail=100 caddy        # Caddy (errores: sin query ni cabeceras, IP recortada)
infra/compose.sh exec caddy tail -n 50 /data/logs/access.log   # acceso: sin query string ni cabeceras, IP recortada
tail -n 50 /var/log/planes/alertas.log        # avisos: solo ids y conteos
tail -n 20 /var/log/planes/respaldos.log
```
- El log de acceso nunca guarda la query string (el enlace de invitación lleva el token), ni cookies, ni el
  navegador, y recorta la IP.
- Aun así, no compartas logs fuera del equipo.
- Todos rotan solos: Docker a 10 MB × 5, el acceso de Caddy cada 10 MB durante 14 días, y los de `/var/log/planes`
  semanalmente.

### Reiniciar
🖥️ Servidor
```bash
infra/compose.sh restart api        # solo la API
infra/compose.sh restart            # todo (MySQL incluido)
```

### Rollback
🖥️ Servidor
```bash
infra/rollback.sh
```
- Vuelve a las imágenes del despliegue anterior (siguen en disco: no reconstruye) y corre el humo.
- El repo queda en el commit nuevo: corrige y vuelve a desplegar con `deploy.sh`.
- **Si la versión que deshaces traía migraciones**, la versión anterior puede no entender la BD. Antes del rollback
  elige una opción:
  1. **Migración reversible:** con la imagen **nueva** todavía en marcha,
     `infra/compose.sh exec api alembic downgrade <revisión-anterior>` (la revisión está en
     `apps/api/migrations/versions/`); luego `infra/rollback.sh`.
  2. **No reversible:** `infra/rollback.sh` y luego `infra/restore.sh --real /var/backups/planes/<fecha>_antes-de-<commit>`.
     Se pierden los cambios hechos después del despliegue.

### Actualizar MySQL
La imagen `mysql:8.4` no se actualiza sola con `deploy.sh`. Para aplicar un parche:
1. `infra/backup.sh`;
2. `infra/compose.sh pull mysql && infra/compose.sh up -d --wait mysql`.

## 6. Respaldos

### 6.1 En el servidor (automático)
- **Cuándo:** todos los días a las **08:30 UTC = 02:30 en la planta** (`infra/cron.d/planes`), y antes de cada
  despliegue.
- **Dónde:** `/var/backups/planes/<fecha UTC>/`, con:
  - `db.sql.gz`: `mysqldump --single-transaction`;
  - `storage.tar.gz`: evidencias y archivos originales del importador;
  - `SHA256SUMS`.
- **Permisos y retención:** 600, carpetas 700. Se conservan 14 días.

### 6.2 Copia semanal al PC — OBLIGATORIA, cada lunes
- **Por qué.** Los respaldos de 6.1 están **en la misma VM**. Si la VM desaparece, **se pierde todo lo posterior a
  tu última copia en el PC: la BD (planes, acciones, historial) y todas las evidencias**. Puede pasar si:
  - Oracle la recupera (1.4);
  - se cierra la cuenta;
  - falla el disco;
  - alguien la borra por error.
- **Cada lunes**, copia el respaldo más reciente:

💻 PC
```bash
mkdir -p ~/planes-respaldos
ssh -i ~/.ssh/planes_oracle ubuntu@203.0.113.10 'ls -1 /var/backups/planes | tail -n 3'     # elige la más reciente
scp -i ~/.ssh/planes_oracle -r ubuntu@203.0.113.10:/var/backups/planes/<carpeta> ~/planes-respaldos/
cd ~/planes-respaldos/<carpeta> && sha256sum -c SHA256SUMS                # en PowerShell: Get-FileHash
echo "$(date +%F) <carpeta>" >> ~/planes-respaldos/REGISTRO.txt          # fecha de la última copia
```
- `REGISTRO.txt` dice cuándo fue la última copia. Si pasa de 7 días, haz una hoy.
- Las copias tienen **datos personales**: guárdalas en un disco cifrado (BitLocker o FileVault) y no en carpetas
  compartidas.
- Conserva al menos las últimas 4.

### 6.3 Restaurar
- **Prueba** (no toca producción): `infra/restore.sh --prueba [/var/backups/planes/<carpeta>]`. Hazla una vez al mes.
- **Real** (reemplaza la BD y los archivos): `infra/restore.sh --real /var/backups/planes/<carpeta>`.
  - Pide escribir `RESTAURAR`.
  - Toma antes un respaldo del estado actual.
  - Aplica las migraciones de la versión en marcha (un respaldo `antes-de-<commit>` tiene el esquema anterior).
  - Si el respaldo es de una versión **más nueva** que la que corre (p. ej. después de un rollback), se detiene con
    la API parada: despliega esa versión y repite.
  - Al final levanta todo y corre el humo.
- **Coherencia del respaldo:** primero se copian los archivos y luego la BD. Así toda fila tiene su archivo y
  `--prueba` lo comprueba; los archivos sin fila (subidos mientras se respaldaba) solo se informan.
- **Desde una copia del PC** (p. ej. en una VM nueva):
  1. Sigue las secciones 2–4 hasta el paso 4.4 (migraciones).
  2. 💻 `scp -r ~/planes-respaldos/<carpeta> ubuntu@<IP>:/var/backups/planes/`
  3. 🖥️ `infra/restore.sh --real /var/backups/planes/<carpeta>`

## 7. Comprobaciones de seguridad (resumen)
- `infra/.env.prod` con permisos 600 (`deploy.sh` se niega si no). Nunca en git: está en `.gitignore`.
- Solo Caddy publica puertos; ufw no los filtra (2.4).
- HSTS de 365 días **sin** `includeSubDomains` ni `preload` (duckdns.org es un dominio compartido).
- La CSP de Caddy (`infra/caddy/security-headers.caddy`) es la misma con la que corre la suite e2e: si un cambio de
  la web la viola, falla el CI.
- Con `ENV=production`, la API no publica `/docs`, `/redoc` ni `/openapi.json`.
- Tope del cuerpo en Caddy: subidas `BODY_MAX_SIZE` (11 MiB = evidencias de 10 MiB + formulario); resto de la API 1 MiB.
  - Si subes `EVIDENCE_MAX_MB`, sube también `BODY_MAX_SIZE` y reinicia Caddy.
- **Tipo de departamento (rediseño, 2026-11-29; paso manual tras la migración):** todos los departamentos existentes
  quedan como «áreas». **El admin marca Infraestructura como tipo «infraestructura» en Departamentos** (Editar →
  Tablero: Infraestructura). Sin ese paso, el tablero «Indicadores – Infraestructura» sale vacío y su entrada no
  aparece en el menú ni en el inicio.
- `EVIDENCIAS_HABILITADAS=false` (decisión del cliente, 2026-11-28): el Aprobador marca las acciones como cumplidas y
  no se suben archivos. Encenderlas (`true` en `.env.prod` y `infra/compose.sh up -d`) devuelve el flujo con
  evidencias; apagarlas no borra nada.
- Pendiente:
  - `LOGIN_TRUSTED_NETWORKS`, cuando se conozca la IP pública de la planta (se edita en `.env.prod` y luego
    `infra/compose.sh up -d`);
  - carga de datos reales.
