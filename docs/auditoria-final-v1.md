# Auditoría final v1

## Estado

Auditoría técnica local y consolidación del Bloque A ejecutadas en octubre de 2026 desde la rama `chore/final-deploy-readiness-v1`.

El repositorio tiene verdes los gates técnicos, el stack productivo local, el recorrido funcional por API y la restauración aislada. No se realizó deploy ni se utilizaron secretos o datos reales.

La declaración final permanece pendiente de dos verificaciones que no pueden producirse sólo desde el checkout:

- recorrido visual autenticado en un navegador conectado, incluyendo mobile, desktop, 200 % de zoom, teclado, contraste efectivo y consola;
- CI remoto del HEAD final una vez publicada la rama.

## Correcciones del cierre

- Aura Galaxy limita el framebuffer a cinco millones de píxeles y baja a 30 FPS desde 1440p.
- Mobile, hardware limitado y `save-data` usan perfiles reducidos.
- El movimiento procedural es autónomo y no consume eventos ni coordenadas del puntero.
- `prefers-reduced-motion` conserva el fallback CSS estático sin crear un contexto WebGL.
- El fallback animado se detiene cuando WebGL está activo y el contexto se libera en cleanup.
- Los límites del Galaxy tienen pruebas determinísticas para mobile, 1080p, 1440p y 4K.
- npm quedó sin vulnerabilidades conocidas mediante actualizaciones patch/minor compatibles.
- Backend usa un lock versionado y auditado; CI y Docker consumen el mismo lock.
- Python, Node, Nginx y PostgreSQL productivos están fijados por digest de imagen.
- Nginx incorpora CSP, Permissions-Policy, COOP y revalidación obligatoria del HTML.
- El healthcheck de Django verifica también conectividad real con PostgreSQL y responde 503 sin filtrar detalles cuando falla.

## Gates ejecutados

- `python manage.py check`: correcto.
- `python manage.py check --deploy --fail-level WARNING`: correcto con configuración simulada segura.
- `python manage.py makemigrations --check --dry-run`: sin cambios.
- `python manage.py test`: suite completa correcta, también dentro de la imagen productiva.
- `pip-audit`: 0 vulnerabilidades conocidas (djangorestframework 3.18.3, PyJWT 2.15.1).
- `npm ci`: correcto.
- `npm test`: 16 pruebas unitarias automáticas (8 de calidad Galaxy y 8 de ErrorBoundary) correctas.
- `npm run lint`: 0 errores, 0 warnings.
- `npm run build`: correcto en Vite para producción.
- `npm audit`: 0 vulnerabilidades (axios 1.21.0, vite 6.4.5 y dependencias transitivas saneadas).
- `React ErrorBoundary`: integrado a nivel de aplicación y rutas con pantalla de contingencia accesible.
- `Regla financiera de cobros`: anulación bloqueada de cobros en cajas cerradas con 99/99 tests de backend.
- Compose productivo y de restore: configuración válida.
- Build productivo sin caché: frontend, backend y verifier correctos.
- `/healthz` y `/api/health/`: HTTP 200.
- Recorrido por gateway: login, refresh JWT, sesión, Clientas, Servicios, Turnos, Agenda, Cobros y Caja correcto.
- Backup: dump custom, checksum y manifiesto generados.
- Restore: PostgreSQL aislado, 28 migraciones, 14 tablas y cuenta esperada verificados.

## Aura Galaxy

El renderer usa un único triángulo fullscreen, un programa y un draw call por frame renderizado. El loop se detiene cuando la pestaña queda oculta, se reinicia al volver, limita FPS según perfil y elimina RAF, listeners, canvas y contexto durante cleanup.

Perfiles máximos comprobados automáticamente:

| Escenario | DPR efectivo máximo | Píxeles internos | FPS máximo |
| --- | ---: | ---: | ---: |
| Mobile 390 × 844, DPR 3 | 1 | 329.160 | 30 |
| 1080p, DPR 1 | 1 | 2.073.600 | 60 |
| 1080p, DPR 2 | 1,5 | 4.665.600 | 60 |
| 1440p, DPR 2 | 1,165 | 5.000.000 | 30 |
| 4K, DPR 1 o 2 | 0,776 | 5.000.000 | 30 |

No se registraron FPS, CPU, GPU ni Core Web Vitals desde Chrome DevTools porque el entorno no tenía navegador ni servidor Chrome DevTools MCP disponibles. Los límites anteriores son verificaciones determinísticas del código, no mediciones de hardware.

## Checklist externo

- [ ] Elegir hosting.
- [ ] Configurar dominio y DNS.
- [ ] Terminar TLS en un proxy confiable.
- [ ] Configurar secretos reales fuera de Git.
- [ ] Configurar y probar SMTP real.
- [ ] Configurar backup offsite y retención.
- [ ] Conectar monitoreo externo.
- [ ] Ejecutar CI remoto para el HEAD final.
- [ ] Ejecutar recorrido visual/manual autenticado.
- [ ] Desplegar y ejecutar smoke remoto.

Los elementos externos no requieren cambios funcionales del MVP, pero el recorrido visual y el CI remoto siguen siendo gates de evidencia antes de declarar el cierre definitivo.
