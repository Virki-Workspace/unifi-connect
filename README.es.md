# Herramientas para UniFi Connect (no oficiales)

*[English](README.md) · [Nederlands](README.nl.md) · Español*

Herramientas de código abierto para **cartelería digital en pantallas [UniFi Connect](https://ui.com/connect)** como la
Display Cast Pro: notas sobre la API, un cliente Python, un servidor MCP para asistentes de IA y una integración para
Home Assistant.

> **No oficial.** Sin relación con Ubiquiti Inc., que no lo respalda ni le da soporte. UniFi, UniFi Connect y Display
> Cast son marcas de Ubiquiti Inc. No incluye código ni imágenes de Ubiquiti. La API de Connect no está documentada y
> puede cambiar con cualquier actualización. Úselo bajo su propio riesgo, sin garantía. Lea **DISCLAIMER.md**.

## Qué hace

- **Home Assistant:** por pantalla, en línea o no, pantalla encendida o apagada, elegir una lista de reproducción o un
  diseño, qué se muestra ahora (nombre e imagen), volumen, reiniciar, localizar, recargar la web; acciones para cualquier
  otra acción de la pantalla y para iniciar una automatización de Connect. Un panel de ejemplo con un mosaico por pantalla.
- **Servidor MCP:** leerlo todo; cambiar pantallas, grupos, carpetas, medios, listas, diseños, fuentes y
  automatizaciones, siempre con una vista previa y solo tras una confirmación explícita.
- **Notas sobre la API:** lo que se sabe, lo que se ha probado y los problemas encontrados ([docs/API.md](docs/API.md)).

## Instalar en Home Assistant

1. Abra **HACS** (o **Marketplace**) › menú **⋮** › **Custom repositories**.
2. Pegue `https://github.com/Virki-Workspace/unifi-connect`, elija **Integration** y pulse **Add**.
3. Busque **UniFi Connect Signage**, descargue la última versión y reinicie Home Assistant.
4. *Ajustes › Dispositivos y servicios › Añadir integración* › **UniFi Connect Signage**: indique la dirección de la
   consola y una cuenta local de UniFi OS con permisos solo en Connect.

Las versiones nuevas aparecen en HACS como actualización. Más detalles (en inglés): [docs/home-assistant.md](docs/home-assistant.md).

## Agradecimientos

iamslan, danielsza y renssies (integraciones para Home Assistant) y sirkirby (UniFi MCP). Vea [CREDITS.md](CREDITS.md).

[MIT](LICENSE), © 2026 Virki.
