# MQTT Mirror (resumen en español)

Integración personalizada de Home Assistant que **refleja entidades seleccionadas de un Home Assistant en otro mediante
MQTT discovery** y ejecuta los comandos que vuelven. El caso típico son dos casas, cada una con su Home Assistant y su
Mosquitto, unidas por un bridge de Mosquitto.

- Luces con los modos de color correctos (hs, xy, rgb, rgbw, rgbww, temperatura en kelvin), interruptores e
  `input_boolean`, sensores, sensores binarios, cortinas con posición, escenas, botones y scripts, `device_tracker`.
- Publica todo al arrancar y al reconectar a MQTT; prefijo de `entity_id`; temas de disponibilidad extra (por ejemplo
  el estado del bridge); marca todo `offline` cuando Home Assistant se apaga.
- Servicio `mqtt_mirror.unpublish_all` para retirarla sin dejar mensajes retenidos, y `mqtt_mirror.republish_all`.
- Solo acepta comandos para las entidades incluidas.

Configuración mínima en `configuration.yaml` del Home Assistant de origen:

```yaml
mqtt_mirror:
  base_topic: casa_playa        # discovery en casa_playa_discovery/, comandos en casa_playa/<dominio>/<id>/set
  entity_id_prefix: casa_playa_
  include:
    entities:
      - light.living
```

Pasos para el caso común (dos Home Assistant OS con el complemento Mosquitto):

1. **Red:** el Home Assistant que recibe debe llegar al broker de origen (puerto 1883) por una VPN (Tailscale o
   WireGuard), nunca abierto a internet. Con Tailscale, un dispositivo **con etiqueta** no puede entrar a máquinas
   compartidas desde otra tailnet: el Home Assistant que recibe debe pertenecer a un usuario.
2. **Broker de origen:** agrega un usuario para el bridge en `logins` del complemento Mosquitto y reinícialo.
3. **Home Assistant de origen:** instala MQTT Mirror, agrega el bloque `mqtt_mirror:` y reinicia.
4. **Broker que recibe:** activa `customize: {active: true, folder: mosquitto}` en el complemento, crea
   `/share/mosquitto/bridge-casa-playa.conf` con el ejemplo de bridge del README y reinicia el complemento.
5. **Comprueba:** las entidades aparecen en *Ajustes → Dispositivos y servicios → MQTT* con el prefijo elegido.

Opciones, temas MQTT, el ejemplo completo de bridge y pruebas: ver [README.md](README.md). Licencia Apache-2.0
([LICENSE](LICENSE), créditos en [NOTICE](NOTICE)).
