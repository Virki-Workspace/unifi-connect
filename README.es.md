# Herramientas para UniFi Connect (no oficiales)

*[English](README.md) · [Nederlands](README.nl.md) · Español*

[![Open in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Virki-Workspace&repository=unifi-connect&category=integration)

Herramientas de código abierto para **cartelería digital en pantallas [UniFi Connect](https://ui.com/connect)** como la
Display Cast Pro: notas sobre la API, un cliente Python, un servidor MCP para asistentes de IA y una integración para
Home Assistant.

> **No oficial.** Sin relación con Ubiquiti Inc., que no lo respalda ni le da soporte. UniFi, UniFi Connect y Display
> Cast son marcas de Ubiquiti Inc. No incluye código de Ubiquiti; el icono y el logotipo de la integración muestran la
> marca UniFi Connect solo para identificar el producto. La API de Connect no está documentada y
> puede cambiar con cualquier actualización. Úselo bajo su propio riesgo, sin garantía. Lea **DISCLAIMER.md**.

## Qué hace

- **Home Assistant:** por pantalla, en línea o no, pantalla encendida o apagada, elegir una lista de reproducción o un
  diseño, qué se muestra ahora (nombre e imagen), volumen, reiniciar, localizar, recargar la web; acciones para cualquier
  otra acción de la pantalla y para iniciar una automatización de Connect. **Editar desde Home Assistant:** duración,
  orden y sonido de las diapositivas, añadir y quitar diapositivas, crear y copiar listas, subir y gestionar medios,
  carpetas y automatizaciones (hora, días, contenido), con una tarjeta de edición para el panel. Un panel de ejemplo
  con un mosaico por pantalla.
- **Servidor MCP:** leerlo todo; cambiar pantallas, grupos, carpetas, medios, listas, diseños, fuentes y
  automatizaciones, siempre con una vista previa y solo tras una confirmación explícita.
- **Nuestra investigación:** cómo encontramos la API, todos los endpoints, todas las acciones con sus argumentos, lo
  aprendido y consejos para crear su propio servidor MCP ([DEVELOPERS.md](DEVELOPERS.md), en inglés). Resumen:
  [docs/API.md](docs/API.md).

## Instalar en Home Assistant

[![Open in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Virki-Workspace&repository=unifi-connect&category=integration) [![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Virki-Workspace&repository=unifi-connect&category=integration)

El primer botón abre este repositorio en el Marketplace de su propio Home Assistant (2026.11 y posteriores); el segundo hace lo mismo en HACS en versiones anteriores. Ambos pasan por my.home-assistant.io. O a mano:

1. Abra **HACS** (o **Marketplace**) › menú **⋮** › **Custom repositories**.
2. Pegue `https://github.com/Virki-Workspace/unifi-connect`, elija **Integration** y pulse **Add**.
3. Busque **UniFi Connect Signage**, descargue la última versión y reinicie Home Assistant.
4. *Ajustes › Dispositivos y servicios › Añadir integración* › **UniFi Connect Signage**: indique la dirección de la
   consola y una cuenta local de UniFi OS con permisos solo en Connect. **Deje desactivada la comprobación del
   certificado**: las consolas usan un certificado autofirmado y la conexión falla si está activada.

**Actualizar:** cada versión nueva en GitHub aparece en Home Assistant en *Ajustes › Actualizaciones*. Pulse
*Instalar* y reinicie Home Assistant. Más detalles (en inglés): [docs/home-assistant.md](docs/home-assistant.md).

## Agradecimientos

iamslan, danielsza y renssies (integraciones para Home Assistant) y sirkirby (UniFi MCP). Vea [CREDITS.md](CREDITS.md).

[MIT](LICENSE), © 2026 Virki.
