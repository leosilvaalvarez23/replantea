## Decisión de integración (5-dic-2026)
- Replantea es la base. El Portal de Clientes se integra como apps dentro de `backend/`
  (empresas, ingemax, cuentas, portal); no se crea un proyecto Django nuevo.
- Si la sección "Portal de Clientes" contradice algo de Replantea (estructura, front,
  despliegue con docker-compose/Caddy), manda lo que ya existe en Replantea, salvo
  que haya una razón técnica clara; en ese caso, proponerlo antes de cambiarlo.
- Un solo cálculo de "pagado / pendiente": el de `ingemax/estado_cuenta.py`.
  El motor de Replantea (`engine/`, `engine.js`) debe consumirlo, no recalcularlo.
- Multiempresa por subdominio: el modelo `Empresa` aplica también a Replantea
  (tasas por proyecto ligadas a Empresa).

# Replantea — contexto del proyecto

App web para que los compradores de proyectos de vivienda **modifiquen su plan de pagos**, vean el **descuento** (si adelantan) o el **cargo financiero** (si aplazan), **firmen electrónicamente** y la constructora apruebe y cargue el nuevo plan en **IngeMAX**.

- Cliente inicial: **Viviendas y Proyectos (VyP)**, que usa IngeMAX Gestión Comercial (GERPRO).
- Dueño del proyecto: Leonardo Silva (consultoría). Comunicación en español, directa y estructurada.
- Reemplaza un Excel manual del cliente (`Plantilla_Liquidacion_Interes_Clientes.xlsx`).
- Prototipo funcional publicado como artifact de claude.ai ("Replantea Plan de Pagos"); el HTML está en `prototipo/replantea.html`.

## 1. API de IngeMAX (verificada en vivo)

- Base URL VyP: `https://comercial-vyp.gerpro.co/api/`
- Autenticación: header `IMX-TOKEN: <token>`. Sin token → `403 "Token error"`. **No hay restricción por IP** (probado desde el servidor de Hetzner → HTTP 200).
- El token **nunca** va en el repositorio ni en el navegador: solo en `.env` del servidor (permisos 600). El token usado en pruebas quedó expuesto en un chat: **hay que rotarlo** antes de producción.

| Endpoint | Método | Notas |
|---|---|---|
| `obtener-proyectos-ext/` | GET | 20 proyectos. ID 1 = "Pruebas" |
| `obtener-inmuebles-ext/?proyecto=ID` | GET | |
| `obtener-cliente-ext/?documento=X` | GET | |
| `obtener-negocios-ext/?proyecto=ID` | GET | Clave: `plan_pagos`, `recaudo`, `valor_venta`, `valor_credito` |
| `crear-cliente-ext/` | POST | Solo leads |
| `crear-negocio-ext/` | POST | Crea negocio nuevo. **No sirve para modificar** |

**No existe endpoint para modificar un negocio ni su plan de pagos.** El asesor carga el plan aprobado manualmente en IngeMAX; la app luego verifica contra el API que coincida. Pendiente preguntar a GERPRO si hay endpoint de actualización y si pueden exponer la tasa del proyecto.

### Hallazgos no documentados del API
- Cada cuota de `plan_pagos` trae: `fecha_pp`, `concepto`, `valor`, **`int_mora`** (mora causada), **`int_desc`** (descuento pronto pago), **`int_aplicado`** (mora ya cobrada).
- Mora pendiente de un negocio = Σ(`int_mora` − `int_aplicado`).
- `plan_pagos` = **solo cuota inicial**. El crédito va aparte en `valor_credito` (`fecha_credito` casi siempre vacía). Verificado: Σ plan_pagos + valor_credito = valor_venta.
- `fecha_escrituracion_programada` / `fecha_entrega_programada` vienen como `1900-01-01` = sin definir. Fallback: fecha de la última cuota.
- Conceptos reales: "Recursos Propios", "Cesantias", "Reformas". Al cargar en IngeMAX los conceptos deben coincidir exactamente.
- `recaudo` trae solo `fecha`, `valor`, `concepto` (no separa interés de capital).
- Negocio de referencia: **#1974** (proyecto 1, T1-602): venta 487,5 M, crédito 341,25 M, recaudo 60,4 M, mora pendiente ≈ 5,29 M. Rareza: `fecha_venta` 2026-07-24 pero plan arranca 2025-11-28 (probablemente datos de prueba; Leonardo lo está validando).

### Reglas de IngeMAX confirmadas por Leonardo
1. La tasa (mora/descuento) se define **por proyecto**, es fija y se cambia manualmente en IngeMAX.
2. La mora la calcula el sistema desde la fecha de pago pactada + un **gap (días de gracia)** configurado manualmente.
3. Los pagos se aplican **primero a intereses y luego a capital**.
4. Tasa de mora inferida en "Pruebas": ≈ 2,4 % mensual simple (inferencia, no confirmada).

## 2. Reglas de negocio de la app

- **Métodos de cálculo, seleccionables por proyecto:**
  - *Liquidación de saldo* (réplica exacta del Excel del cliente): interés simple sobre saldo de capital, DAYS360 (US/NASD), tasa A para adelantos (saldo < 0), tasa B para atrasos (saldo ≥ 0). Validado al peso contra el Excel: −6.925.145,36.
  - *VPN*: tasa fija mensual compuesta por proyecto; diferencia expresada a la fecha del último pago. (Preferencia inicial de Leonardo.)
- **El ajuste es general al plan** (premia adelantos, castiga retrasos); va como línea aparte con concepto configurable ("Descuento financiero plan de pagos").
- **Los descuentos se calculan sobre lo pendiente por pagar.** Base de comparación = cuotas pendientes (FIFO contra recaudo), con las vencidas llevadas a la fecha de corte. La mora ya causada la liquida IngeMAX y se muestra aparte (no se cobra dos veces).
- **Si la propuesta paga más que la cuota inicial pendiente, el excedente se descuenta del crédito.** Mostrar crédito original vs nuevo y advertir que debe informarse al banco. Pendiente verificar cuál es el crédito exacto en cada negocio.
- Se debe **exponer lo pagado y lo pendiente por pagar**.
- Tope de descuento (% del valor de venta) por proyecto; umbral sobre el cual aprueba gerencia.
- Validaciones de la propuesta: suma = saldo pendiente; ninguna fecha < hoy; ninguna > fecha límite; cuota mínima por proyecto (salvo abonos); crédito no editable.
- **Portal de proyectos** obligatorio: como el API no expone la tasa, la política de cada proyecto (método, tasas, días de gracia, tope, umbral, conceptos, cuota mínima) se administra en la app.
- Firma electrónica **propia**: OTP por correo + PDF + hash SHA-256 + IP/fecha + log de auditoría (Ley 527/1999, Decreto 2364/2012). Autorización de datos (Ley 1581).
- Flujo: asesor genera link (un solo uso, vence en 7 días) → comprador modela y firma → si supera umbral, aprueba gerencia → asesor carga en IngeMAX → app verifica contra API.

## 3. Arquitectura decidida

- Backend **Django + Django Ninja** (requirements pide `>=5.1`; hoy corre 6.1) (endpoints JSON) + **PostgreSQL** propio + frontend a partir del prototipo.
- **Por qué Django Ninja y no FastAPI o DRF:**
  - Django Admin integrado = portal de proyectos (tasas, topes) y gestión de usuarios/roles sin construir UI adicional.
  - Django ya lo usa Ágora → mismo stack, misma experiencia operativa.
  - Django Ninja da la misma ergonomía de FastAPI (Pydantic, type hints, OpenAPI) dentro del ecosistema Django.
- Docker Compose en `/opt/replantea` del servidor existente.
- Correo: Brevo (producción). En pruebas el OTP se muestra en pantalla.
- Motor de cálculo: módulo Python independiente (`engine/`) con sus 14 pruebas. No depende de Django.
- **Estructura del backend (`backend/`):**
  - `replantea/` — configuración Django (settings, urls, wsgi)
  - `usuarios/` — app: modelo Usuario (AbstractUser + rol fijo), admin configurado
  - `proyectos/` — app: ProyectoConfig (tasas, topes, método, activo), admin = portal de proyectos
  - `solicitudes/` — app: Solicitud + link de comprador + firma electrónica
  - `imx_client.py` — proxy al API de IngeMAX (token solo en servidor)
  - `api.py` — endpoints Django Ninja: `/api/imx/`, `/api/evaluar/`, `/api/comprador/<token>/`
- **Roles fijos** (sin UI de gestión; se ajustan por Django Admin si se requiere):
  - `administrador` — acceso total
  - `gerente` — aprueba solicitudes que superan el umbral
  - `asesor` — crea solicitudes, genera links para compradores
- **Link del comprador:** reutilizable (no de un solo uso), se cierra cuando el plan queda firmado o vence el plazo.

## 4a. Servidor de PRUEBAS de Replantea (dedicado)

- Hetzner **CX23** `replantea-test`, Nuremberg, Ubuntu 26.04, 2 vCPU, 4 GB RAM, 40 GB. IP **2.31.84.237**.
- Firewall Hetzner `replantea-fw`: entrada TCP 22/80/443 + ICMP; salida libre. (También aplicado al servidor de Ágora.)
- Llaves SSH: `mi-pc` y `Comercial2`. Llave operativa desde este PC: `~/.ssh/id_replantea` (sin passphrase).
- Stack: **Caddy** (HTTPS automático) + Django/Gunicorn + PostgreSQL en Docker Compose, todo en `/opt/replantea`.
- URL de pruebas: **https://replantea.2-31-84-237.sslip.io**
- Decisión: validar aquí; al final decidir si producción queda en servidor propio para VyP o integrada al de Ágora.

## 4b. Servidor de Ágora (Hetzner) — referencia si Replantea se integra ahí

- Hetzner CPX22, `ubuntu-4gb-nbg1-1`, IP **195.201.148.235**, Ubuntu 26.04, 2 vCPU, 3,7 GB RAM, 75 GB disco.
- Ya corre **Ágora** (stack `comercial_*`): Django `comercial_web`, `comercial_celery`, `comercial_celery_reportes`, `comercial_redis`, `comercial_db` (MySQL 5.7), `comercial_nginx` (dueño de 80/443), `comercial_certbot`.
- Nginx de Ágora: configs en host `/app/nginx/conf.d/` (montado en `/etc/nginx/conf.d`). Solo carga `*.conf`. Archivo de Ágora: `comercial.conf`. **No tocarlo.**
- Certbot: `/app/certbot/conf` → `/etc/letsencrypt`, webroot `/app/certbot/www` → `/var/www/certbot`.
- Redes Docker del Nginx: `app_frontend` (Nginx + web) y `app_backend` (MySQL/Redis/Celery).
- **Integración de Replantea:**
  - `replantea_api` se une a `app_frontend` (externa). **Nunca** a `app_backend`.
  - `replantea_db` (Postgres) en red privada propia `replantea_db`.
  - `mem_limit`: api 512m, db 256m. Contenedores sin root, sin socket de Docker.
  - Publicar agregando `/app/nginx/conf.d/replantea.conf` + `nginx -s reload` dentro de `comercial_nginx`.
  - Certificado con el certbot existente (webroot).
- (Si se integra aquí, dominio provisional sería `replantea.195-201-148-235.sslip.io`.)
- Mantenimiento hecho el 2026-10-20:
  - `docker builder prune -f` liberó 34,9 GB (disco 72 % → 27 %).
  - Swap de 2 GB creado (`/swapfile`, swappiness 10, persistente).
  - SSH endurecido: `/etc/ssh/sshd_config.d/00-seguridad.conf` (sin contraseña, root solo con llave). Verificar que el acceso con llave funciona antes de cerrar sesiones.
- Pendientes de seguridad: instalar **fail2ban**; revisar **Firewall de Hetzner** (solo 22/80/443); activar **Backups de Hetzner**; autenticación básica en Nginx para el ambiente de pruebas.

## 5. Hecho / Pendientes

### Completado
- [x] Repositorio GitHub `replantea` → `github.com/leosilvaalvarez23/replantea`. **Es PÚBLICO** (el CLAUDE.md anterior decía privado). No versionar secretos; la contraseña de `admin` estuvo publicada en el historial y debe rotarse.
- [x] Motor `engine/engine.py` (14 tests) + análisis y validación `engine/analisis.py` (25 tests): FIFO, mora, vencido, crédito, excedente al crédito, validaciones. El servidor recalcula todo; el navegador nunca es la fuente de verdad.
- [x] Backend Django + Ninja: apps `usuarios`, `proyectos`, `solicitudes`; **autenticación por sesión de Django** (cookie + CSRF, mismo dominio) con roles fijos; API de solicitudes, comprador por token, aprobaciones y proyectos. 35 tests de API.
- [x] Frontend en `prototipo/v2/` conectado a la API (sin datos de demostración): `login.html`, `comprador.html` (se sirve en `/comprador/<token>`), `asesor.html`, `proyectos.html`, `aprobaciones.html`; `api.js` (sesión + CSRF) y `motor.js` (gráfica y formato; el cálculo oficial es el del servidor). Se sirven desde `/app/`. La raíz `/` redirige al login.
- [x] Servidor pruebas: Docker, swap 2 GB, fail2ban, SSH solo llave.

### Cómo se prueba
- Motor: `pytest engine/` (desde la raíz, con `PYTHONPATH=.`).
- API: `cd backend && python manage.py test` (sqlite; IngeMAX y el correo se simulan): 39 tests.
- Extremo a extremo (2026-10-24): las páginas reales contra el backend real (Django en Pyodide, con CSRF activo) recorrieron login, comprador (evaluar, OTP, firma), asesor (crear, enviar, cargar, verificar), gerente (aprobar, devolver) y proyectos (simular, guardar). Falta repetirlo en el servidor de pruebas.
- En un PC sin Python: `./tools/e2e/iniciar.ps1` (PowerShell) y abrir `http://localhost:8768/e2e.html` (flujo completo) o `unit.html` (tests); ejecuta Django en el navegador con Pyodide. Detalle en `tools/e2e/README.md`.

### API (`/api/`)
- Sesión: `GET auth/csrf`, `POST auth/login`, `POST auth/logout`, `GET auth/yo`. Las peticiones que modifican datos envían `X-CSRFToken`.
- Asesor/gerente: `solicitudes` (listar, crear, `/{id}`, `enviar`, `reabrir`, `cargada`, `verificar`), `solicitudes/negocios/buscar`.
- Gerente: `solicitudes/{id}/aprobar`, `solicitudes/{id}/devolver`, `PATCH proyectos/{id}`.
- Comprador (sin sesión, por token): `comprador/{token}`, `/evaluar`, `/codigo`, `/firmar`. Las tasas nunca salen del servidor.
- Estados: `borrador → pendiente_firma → (pendiente_aprobacion) → firmada/aprobada → cargada → verificada`; `rechazada` = devuelta por gerencia. Vencida = `pendiente_firma` con link vencido (7 días).

### Próximos pasos
- [ ] **Rotar la contraseña de `admin`** en el servidor (estuvo en el repo público) y el token de IngeMAX antes de producción
- [ ] Desplegar y probar el flujo completo en el servidor de pruebas, con usuarios reales creados en /admin/ (las pantallas viejas `prototipo/replantea.html` y `config.html` ya no se sirven)
- [ ] Correo real del OTP (Brevo/SMTP): en pruebas se muestra en pantalla (`OTP_MOSTRAR=1`); en producción `OTP_MOSTRAR=0`
- [ ] PDF de la propuesta firmada; log de auditoría
- [ ] Con VyP: tasas por proyecto, días de gracia (los define IngeMAX), conceptos exactos (¿el cargo usa el mismo concepto del descuento?), usuarios, textos legales
- [ ] Con GERPRO: ¿endpoint para modificar pagos pactados? ¿exponer la tasa del proyecto? ¿el negocio trae el correo del cliente?
- [ ] Verificar cómo representa IngeMAX la línea de ajuste (signo y concepto) para afinar `verificar`

## 6. Comercial (propuesta preliminar)
- Implementación: COP 18–25 M. Suscripción: COP 1,2–1,8 M/mes por empresa (hasta 5 proyectos) o COP 350–500 mil por proyecto activo/mes.

Portal de Clientes + Replantea — Especificación y contexto

Documento de traspaso para continuar el desarrollo con Claude Code. Proyecto de Leonardo Silva con su socio (el mismo de SICO Contabilidad / Odoo). Fecha del análisis: 5-dic-2026.

1. Objetivo

Reemplazar desde cero el portal de clientes actual (tuportal.co/PortalClientes, hecho por SICO) por una plataforma propia, multiempresa por subdominio, que:

Le muestre al comprador de vivienda el estado de cuenta real de sus negocios (cuota inicial, crédito, mora, próximos pagos), con datos de IngeMAX (software comercial de Gerpro).
Integre Replantea: el comprador simula cambios a su plan de pagos (descuento por pronto pago en VPN), firma con código y la propuesta llega al asesor, que la ajusta a mano en IngeMAX.
Arranque con Viviendas y Proyectos (VyP) como primer cliente (vyp.<dominio>) y escale a otras constructoras que usan IngeMAX.

Interfaz: fresca, directa, sin distracciones. Lo primero que ve el cliente es el ingreso con la imagen corporativa de la empresa (foto a la izquierda) y su logo.

2. Stack decidido
Django 5.2 + PostgreSQL 16, renderizado en servidor.
HTMX para interacciones (reenviar código, pestañas, simulador) y Tailwind para el diseño (CDN en desarrollo; compilar con Tailwind CLI para producción).
Sin SPA separada: un solo proyecto para desplegar en Hetzner (mismo servidor que Ágora), detrás de Nginx + Gunicorn, con certificado wildcard *.dominio.
Replantea entra como una app Django más (replantea/) que reutiliza el motor de estado de cuenta.
3. Estado actual del código (este repositorio)
Parte	Estado
config/settings.py	✅ Variables de entorno, Postgres, caché en BD, sesión de 30 días, correo
empresas/ (modelo Empresa, middleware por subdominio, token cifrado con Fernet, admin)	✅ Escrito
ingemax/cliente.py (cliente HTTP del API, caché por cliente, descarta datos sensibles)	✅ Escrito y probado contra el API real
ingemax/estado_cuenta.py (motor: une cartera + negocio, aplica abonos, estados de cuota)	✅ Escrito y probado con ingemax/fixtures/
cuentas/ (ingreso con documento + código por correo)	⬜ Por hacer (ver §6)
portal/ (tablero, detalle de negocio)	⬜ Por hacer (ver §8)
replantea/	⬜ Por hacer (ver §9)
Migraciones, createcachetable, comando de siembra de VyP	⬜ Por hacer
Imágenes de VyP	✅ En seed/vyp/ (logo_web.png, login_web.jpg)

Primeros pasos sugeridos para Claude Code:

python manage.py makemigrations && migrate && createcachetable.
Comando sembrar_empresa (subdominio, nombre, URL IMX, token por variable de entorno, imágenes de seed/).
App cuentas (§6) → app portal (§8) → pruebas con fixtures/ → Replantea (§9).
4. Ingeniería inversa del portal actual (SICO)
Front Angular en tuportal.co/PortalClientes, backend https://www.sico.com.co/SicoApiCrmCore (proxy de SICO hacia IngeMAX). Empresa por URL: /login/23 (23 = grupo empresa VyP).
Rutas: login/:idgrupoempresa, register/:idgrupoempresa, recovery, home/main, home/detail/:idnegocio, sucess/:referencia (retorno de PlacetoPay), error.
Endpoints que usa: ValidarDocumentoIngemax, ValidarCorreoYEnviarCodigoIngemax, ValidarCodigoSeguridadIngemax, CompletarRegistroIngemax, LoginIngemax, ObtenerDatosTableroPrincipal, ObtenerNegociosIngemax, EstadoCuentaNegocio/{id}, EstadoCuentaReformasNegocio/{id}, OtrosCompromisosNegocio/{id}, stage/getInmuebleInformation/{id}, placetoPay/CreatePaymentSession | GetPaymentStatusByReference | GetClientTransactions.
Sesión en localStorage (token_portal, CRM_intIdUsuario, idgrupoempresa).

Fallas que el nuevo portal debe resolver (caso de prueba CC 1234567, negocio T1-602):

Pinta /estado-carteras/ tal cual: 21 cuotas y 2 abonos mezclados en una tabla, abonos con "compromiso $0".
No muestra el crédito ($341.250.000), aunque el API lo entrega (valor_credito). El "saldo" de $427M mezcla cuota inicial y crédito.
No dice si el cliente está al día o en mora (tiene $27,95M de capital vencido).
No hay próximo pago, avance, PDF ni agrupación por proyecto.
Por revisar en el actual: el detalle se pide por idNegocio en la URL; validar que se verifique que el negocio pertenece al usuario (el nuevo portal SIEMPRE lo verifica).
5. API de IngeMAX (Gerpro) — lo que sabemos

Documentación: "Documentación de endpoints" V.30.07.25 (incluye estado-carteras). URL base VyP: https://comercial-vyp.gerpro.co — header IMX-TOKEN: <token>. El token es fijo por empresa, lo genera el admin en IngeMAX → Configuración → Tokens, no vence. Nunca debe ir al navegador; se guarda cifrado en Empresa.imx_token_cifrado.

Endpoint	Uso
GET /api/obtener-proyectos-ext/	id + nombre del proyecto (sin tasas)
GET /api/obtener-imagen-proyecto-ext/{id}/	logo del proyecto en base64 (cachear 24 h)
GET /api/obtener-cliente-ext/?documento=	correo completo, nombre (descartar datos sensibles)
GET /api/obtener-negocios-ext/?documento=	negs[]: valor venta, valor_credito, plan_pagos, recaudo, inmueble(s), fechas
GET /api/estado-carteras/?documento=	cuota inicial: movimientos[] (pactados + abonos) con int_mora, int_anticipo, int_aplicado
POST /api/crear-cliente-ext/, POST /api/crear-negocio-ext/	No se usan en el portal

Reglas y trampas comprobadas:

id_venta (negocios) = negociacion_id (cartera) = id del negocio (1974 en la prueba).
Los filtros de estado-carteras se combinan con OR → consultar SOLO por documento; nunca combinar con proyecto (devolvería la cartera de todo el proyecto).
estado-carteras solo incluye cuota inicial (aplica_cartera y aplica_cuota_inicial), negocios activos (excluye desistidos, cedidos y pendientes de aprobación) y pagos verificados.
Fechas: estado-carteras usa DD/MM/YYYY; negocios usa YYYY-MM-DD; vacías = 1900-01-01.
Los nombres de las cuotas difieren: "CUOTA N" (cartera) vs "Recursos Propios" (negocios).
El filtro documento en negocios solo encuentra al cliente principal (codeudores: sin confirmar).
Sin paginación ni filtro por fecha de cambio.
404 = "no existe"; 403 = token inválido o método HTTP equivocado.

Cálculos de IngeMAX deducidos de los datos reales (no recalcular; mostrar los de IngeMAX):

Aplica los abonos a las cuotas por orden de vencimiento (confirmado en pantalla "Forma de pago").
Mora ≈ saldo de la cuota × ~0,0823 % diario × (días de atraso − 5 días de gracia), interés simple (~2,47 % por 30 días). Tasa: la de la negociación o, si no tiene, la del proyecto.
Anticipo (descuento pronto pago) ≈ 0,35 % por 30 días en el proyecto Pruebas (ej.: $1.000.000 aplicado 12 días antes → $1.396). Solo si el proyecto lo tiene habilitado.
La tarjeta "Cartera: Mora" de IngeMAX ($28.952.000) ≈ capital vencido ($27.952.000) + intereses de mora de cuotas abiertas ($1.009.780) = $28.961.780 → diferencia de $9.780 por cerrar.
int_aplicado vale 1,0 en cuotas ya pagadas (¿bandera?) y montos en otras: significado por confirmar.

Conceptos de pago de IngeMAX (un pago puede repartirse entre varios en una consignación): Cesantías, Corrección, Crédito, Impuestos, Intereses, Legales, Multa/Sanción por desistimiento, Recursos Propios, Reformas, Seguros, Servicios, Subsidio. "Cartera adicional" en IngeMAX = pestaña de pagos con conceptos que no son cuota inicial (ej. Reformas); trae número de consignación y aprobación. No está en el API.

6. Autenticación (diseño nuevo)

Hoy (SICO): documento → mostrar correo enmascarado y pedir que lo escriba → código de 5 dígitos por correo (soporte@sico.com.co, cae en la pestaña "Actualizaciones" de Gmail) → contraseña de 8–20 caracteres. Hallazgo: un usuario ya registrado puede volver a "registrarse" (no lo valida).

Nuevo — sin contraseña:

El cliente escribe solo su número de documento (el API no filtra por tipo).
Backend: cliente(documento); si no existe o no tiene negocios activos → mensaje genérico ("Si tu documento está registrado, te enviamos un código") para no revelar quién es cliente.
Se envía un código de 6 dígitos al correo de IngeMAX, válido 10 min. Se guarda solo el hash. En pantalla: "Enviamos un código a leo*****@gmail.com".
Código correcto → sesión Django de 30 días (cookie httpOnly/secure) con empresa_id, documento, nombre. Sin tabla de usuarios con contraseña.
Límites: máximo 5 intentos por código, 5 envíos por documento por hora, límite por IP. Registro de ingresos (fecha, IP, user-agent).
Correo mal registrado → el cliente envía una solicitud y el asesor lo corrige en IngeMAX (no se cambia por autoservicio).
Codeudores: mientras el API no los exponga, el asesor los habilita a mano desde el admin (modelo AccesoAdicional(empresa, documento, id_negocio)).
Envío del correo: SMTP/servicio transaccional con el dominio de la empresa (SPF/DKIM) para no caer en spam; remitente con el nombre de la constructora.
Bonus: el mismo código sirve como firma electrónica de la propuesta de Replantea (Ley 527/1999; validar con abogado).

Modelo sugerido: CodigoAcceso(empresa, documento, codigo_hash, correo, creado, expira, intentos, usado, ip).

7. Multiempresa
Empresa: nombre, subdominio, logo, imagen_login, colores, mensaje de bienvenida, URL IMX, token cifrado, contacto. Ver empresas/models.py.
EmpresaMiddleware resuelve request.empresa por subdominio; en desarrollo vyp.localhost:8000 (los navegadores resuelven *.localhost) o EMPRESA_POR_DEFECTO.
Todo dato (códigos, sesiones, configuraciones de Replantea) lleva empresa; una sesión de una empresa no sirve en otra.
Colores de la empresa como variables CSS (--brand) en base.html.
VyP: color primario #243F4E (azul petróleo del logo), acento gris #8C9396.
8. Pantallas del comprador

Ingreso (pantalla dividida): foto corporativa a la izquierda (en móvil, banda superior), panel derecho con logo, "Consulta el estado de cuenta de tu inmueble", campo documento, botón "Recibir código". Paso 2: código de 6 dígitos (autocomplete="one-time-code"), "Reenviar" con HTMX.

Tablero: saludo con el nombre; negocios agrupados por proyecto (logo del proyecto del API, o el de la empresa si no tiene). Tarjeta por negocio: inmueble, valor, barra de avance de cuota inicial, etiqueta Al día / En mora $X, próximo pago (fecha y valor).

Detalle del negocio:

Encabezado: inmueble, proyecto, código del negocio.
Indicadores: valor del inmueble · cuota inicial pagada / pactada (%) · saldo cuota inicial · crédito.
Alerta si hay mora: capital vencido + intereses (de IngeMAX) = total para ponerse al día.
Próximo pago destacado.
Plan de cuotas: fecha, valor, pagado, saldo, estado (Pagada / Parcial / Vencida / Pendiente), mora por cuota.
Pagos realizados (fecha, valor, concepto).
Bloque crédito hipotecario (valor, fecha), escrituración y entrega programadas.
Botones: "Replantear mi plan" (Replantea), "Descargar estado de cuenta (PDF)", "Pagar" (fase 4).
Seguridad: el id_negocio se valida contra los negocios del documento en sesión.

Valores de la prueba (CC 1234567, negocio 1974, T1-602, al 5-dic-2026) para validar pantallas: valor venta $487.500.000 · cuota inicial $146.250.000 · pagado $60.404.000 (41 %) · saldo CI $85.846.000 · capital vencido $27.952.000 (cuotas 9–12) · mora $1.009.780 · próxima: cuota 13, 31-dic-2026, $7.238.000 · crédito $341.250.000.

9. Replantea (módulo integrado)
Simulador sobre el saldo pendiente de la cuota inicial: el comprador propone un nuevo plan (adelantar pagos, cambiar fechas o montos) y ve el descuento o el sobrecosto en VPN con tasa fija por proyecto.
Las tasas NO vienen en el API → modelo ConfiguracionProyecto(empresa, proyecto_id, tasa_descuento, tasa_mora, días de gracia, permite_replanteo) administrable por la constructora.
Validar el VPN contra int_anticipo de IngeMAX en casos reales; el resultado debe coincidir.
Si se paga más que la cuota inicial, el excedente reduce el crédito (verificar cuál es el crédito).
Flujo: simular → firmar con código por correo → la propuesta (PDF + JSON) llega al asesor → el asesor la ajusta en IngeMAX (el API no permite modificar planes).
Modelo: Propuesta(empresa, id_negocio, documento, plan_actual JSON, plan_propuesto JSON, vpn_actual, vpn_propuesto, descuento, firmado_en, ip, estado: enviada/aprobada/rechazada/aplicada).
10. Fases
Fase	Entregable
F0 ✅	Ingeniería inversa, prueba del API real, motor de estado de cuenta
F1	Ingreso por código + tablero + detalle (solo lectura), multiempresa, admin
F2	PDF del estado de cuenta, avisos por correo (próxima cuota, mora), registro de accesos
F3	Replantea integrado + admin de tasas por proyecto + panel del asesor
F4	Pagos en línea (PlacetoPay ya lo usa el portal actual), cartera adicional/reformas, PQRS
11. Pendientes con el socio / Gerpro
¿De dónde salen Reformas y Otros compromisos del portal actual? Pedir que la cartera adicional (con número de consignación y aprobación) se exponga en el API.
¿Hay consulta de negocios para codeudores (cliente no principal)?
Exponer tasas de mora y de anticipo, y días de gracia, por proyecto o negociación.
Significado de int_aplicado y la diferencia de $9.780 en la mora de la tarjeta.
Paginación o filtro por fecha de cambio para sincronización masiva.
Prueba pendiente en el negocio de prueba: pactar un cobro de Reformas y registrar un pago repartido (Recursos Propios + Reformas) → ver cómo lo devuelven obtener-negocios-ext y estado-carteras.
La foto de ingreso de VyP tiene marcas de agua de Unsplash (vista previa sin licencia): pedirle a VyP la versión con licencia.
12. Seguridad
El token IMX de VyP se compartió en un chat: desactivarlo y generar uno nuevo para desarrollo, que se pone solo por variable de entorno o en el admin (se guarda cifrado).
No guardar datos sensibles del cliente (ingresos, fecha de nacimiento, estado civil).
Validar siempre la propiedad del negocio antes de mostrarlo.
Cumplir Ley 1581 de 2012 (habeas data): aviso de privacidad en el ingreso.
13. Cómo correr en desarrollo
pip install -r requirements.txt
cp .env.example .env   # completar CLAVE_CIFRADO, IMX_TOKEN_VYP
python manage.py migrate && python manage.py createcachetable
python manage.py createsuperuser
# (pendiente) python manage.py sembrar_empresa vyp
python manage.py runserver
# abrir http://vyp.localhost:8000