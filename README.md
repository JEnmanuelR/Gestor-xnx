# Gestor Telegram Bot

Bot de Telegram para:

1. Configurar un **canal origen** donde se ajusta automáticamente la descripción (caption) de fotos/videos.
2. Reenviar publicaciones del canal origen a varios canales destino en una o más horas del día.

## Funciones incluidas

- Panel de administración con botones (`/start`):
  - Editar texto base de descripción.
  - Agregar canal destino.
  - Eliminar canal destino.
  - Agregar horario diario.
  - Eliminar horario.
  - Ver estado actual.
- Procesamiento de `channel_post`:
  - Cuando llega foto/video al canal origen, guarda el contenido en cola con caption ajustado.
- Envío programado diario:
  - Toma la cola pendiente y copia el mensaje a todos los canales destino.
  - Evita reenvíos duplicados mediante `dispatch_log`.

## Requisitos

- Python 3.11+
- Bot agregado como administrador en:
  - canal origen
  - canales destino

## Instalación

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Completa variables en `.env`.

## Ejecución

```bash
python bot.py
```

## Uso rápido

1. Ejecuta `/start` en el bot (como usuario admin).
2. Configura texto base, canales destino y horarios.
3. Publica foto/video en el canal origen.
4. En cada horario configurado, el bot distribuirá contenidos pendientes.
