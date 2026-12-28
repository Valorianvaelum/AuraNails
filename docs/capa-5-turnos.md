# Capa 5 — Turnos

## Estado

**Cerrada y estable.**

Commits de referencia:

```text
525d416 feat: agregar modulo de turnos
bc574fb fix: mejorar consulta y experiencia de turnos
```

## Capacidades cerradas

- Listado global de turnos, con próximos turnos priorizados.
- Filtro opcional por fecha, filtros por estado y búsqueda parcial por nombre de clienta.
- Combinación de filtros por intersección y acción para limpiarlos.
- Alta, detalle, edición y reprogramación controlada.
- Detección de superposiciones; los turnos cancelados liberan su horario.
- Snapshot histórico de servicios, duración y precio estimado.
- Aislamiento por propietaria y respuesta `404` para recursos ajenos.
- Transiciones controladas: `confirmar`, `cancelar`, `realizar` y `no_vino`.
- Estados terminales: `cancelado`, `realizado` y `no_vino`.
- Validaciones temporales: no se puede realizar ni marcar como no vino un turno futuro.
- Integración frontend con carga, errores, vacíos, filtros y acciones contextuales.
- Saludo personalizado seguro en el dashboard.
- Campo de Servicios aclarado como “Posición en la lista”.

## Reglas operativas

Un turno pertenece a una propietaria y a una clienta propia. Debe incluir uno o más servicios propios y activos al crearse. La duración y el precio estimado se derivan de los servicios, y su snapshot queda preservado aunque esos servicios cambien posteriormente.

Dos turnos no cancelados de la misma propietaria no pueden superponerse; los horarios consecutivos sí están permitidos. La reprogramación recibe únicamente `inicio`, recalcula `fin` con la duración guardada y no modifica clienta, servicios ni notas.

La correspondencia visible es Finalizado / Realizado → `realizado` y No vino → `no_vino`. `cancelado` y `no_vino` son estados distintos: el primero registra una cancelación y el segundo una ausencia.

## Validaciones registradas

- `manage.py check` — OK.
- Migraciones sin cambios pendientes.
- Tests específicos de Turnos — 9/9 OK.
- Suite backend — 42/42 OK.
- Lint frontend — OK.
- Build frontend — OK.
- `docker-compose config` — OK.
- `git diff --check` — OK.

## Riesgo no bloqueante

No se pudo completar el smoke test con contenedores en ejecución por falta de acceso local al daemon de Docker. La configuración Compose sí fue validada. Este punto queda como verificación operativa pendiente y no como defecto confirmado del módulo.

## AURA-R2 — Concurrencia de agenda

En PostgreSQL, las escrituras de la API de turnos (alta, edición, reprogramación y cambios de estado) se ejecutan en una transacción que primero bloquea la fila de la propietaria con `FOR NO KEY UPDATE`. Esto cubre incluso una agenda vacía, sin serializar agendas de distintas propietarias ni bloquear las referencias de clave foránea de los cobros. Las operaciones sobre un turno existente toman además un bloqueo de su propia fila antes de leer y validar el estado; así coordinan con el bloqueo de turnos que ya usa el registro de cobros.

Se mantienen los intervalos consecutivos, la liberación de horarios cancelados, los estados terminales, el aislamiento por propietaria y los snapshots. La reprogramación de horario y su cambio de estado quedan dentro de la misma transacción. No se introduce una migración ni se alteran datos existentes.

La prueba de concurrencia requiere PostgreSQL; SQLite no reproduce estos bloqueos. Las pruebas usan conexiones independientes y observan la espera mediante `pg_blocking_pids`. El alcance de la garantía es la API de turnos: una escritura directa por ORM, SQL o administración que no siga el protocolo no queda protegida por esta regla. El endurecimiento de la administración sigue pendiente del gate de seguridad y no se debe usar la edición directa de turnos como flujo operativo.
