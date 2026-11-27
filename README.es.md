<div align="center">

<img src="https://raw.githubusercontent.com/claudiojara/ha-mqtt-mirror/main/docs/hero.webp" alt="Dos casas, una azul y una verde, con la misma lámpara encendida, unidas por un arco de datos" width="760">

# 🪞 MQTT Mirror

**Ve y controla entidades de un Home Assistant desde otro, por MQTT.**

[![Tests](https://github.com/claudiojara/ha-mqtt-mirror/actions/workflows/tests.yml/badge.svg)](https://github.com/claudiojara/ha-mqtt-mirror/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/claudiojara/ha-mqtt-mirror?color=41BDF5)](https://github.com/claudiojara/ha-mqtt-mirror/releases)
[![HACS](https://img.shields.io/badge/HACS-repositorio%20personalizado-orange)](#-instalación)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.1%2B-41BDF5?logo=homeassistant&logoColor=white)](https://www.home-assistant.io/)
[![Licencia](https://img.shields.io/github/license/claudiojara/ha-mqtt-mirror?color=blue)](LICENSE)

[Inicio rápido](#-inicio-rápido) · [Configuración](#-configuración) · [Referencia (inglés)](README.md#-reference) · [English](README.md)

</div>

---

## 💡 ¿Qué es?

Tienes **dos casas, cada una con su Home Assistant**. MQTT Mirror se instala en una (el 🟦 **origen**) y publica las
entidades que elijas. La otra (la que 🟩 **recibe**) las ve como dispositivos normales, con el mismo nombre, colores,
íconos y unidades. Si enciendes una luz reflejada, se enciende la luz real de la otra casa.

<p align="center"><img src="https://raw.githubusercontent.com/claudiojara/ha-mqtt-mirror/main/docs/diagrams/overview.es.png" width="640" alt="La casa A corre MQTT Mirror y su Mosquitto; un bridge por VPN la une con el Mosquitto de la casa B, donde aparecen las entidades reflejadas; las órdenes vuelven por el mismo camino"></p>

En la casa que recibe no se instala nada: solo unas líneas de configuración del bridge de Mosquitto. Usa la
[integración MQTT](https://www.home-assistant.io/integrations/mqtt/) estándar que ya tienes.

## ✅ Qué se puede reflejar

| | Entidad | Desde la otra casa puedes… |
|:-:|---|---|
| 💡 | `light` | encender y apagar, brillo, color (hs, xy, rgb, rgbw, rgbww), temperatura de color, efectos |
| 🔌 | `switch`, `input_boolean` | encender y apagar |
| 🪟 | `cover` | abrir, cerrar, detener y fijar la posición (solo lo que soporte la cortina real) |
| 🎬 | `scene` | activarla |
| 🔘 | `button`, `input_button`, `script` | pulsarlo o ejecutarlo |
| 🌡️ | `sensor`, `binary_sensor` | ver el valor, con su clase de dispositivo y su unidad |
| 📍 | `device_tracker` | ver dónde está |

**Además:**

- 🔄 Publica todo al arrancar y cada vez que MQTT se reconecta, sin esperar a que cambie un estado.
- 🏷️ Prefijo opcional: `light.cocina` aparece como `light.casa_playa_cocina` y nunca choca con las tuyas.
- 📴 Si se cae el bridge o se apaga el Home Assistant de origen, las entidades pasan a **no disponible** en vez de
  mostrar estados viejos.
- 🔒 La otra casa solo puede controlar lo que reflejaste. Todo lo demás se ignora.
- 🧹 `mqtt_mirror.unpublish_all` borra todo del broker para desinstalar sin dejar restos.

## 🔍 Cómo funciona

**Qué pasa al encender una luz reflejada, paso a paso:**

<p align="center"><img src="https://raw.githubusercontent.com/claudiojara/ha-mqtt-mirror/main/docs/diagrams/light-sequence.es.png" width="784" alt="Secuencia: enciendes la luz reflejada en la casa B, la orden cruza el bridge, MQTT Mirror revisa que esté compartida, enciende la luz real y el nuevo estado vuelve"></p>

<details>
<summary><b>Cómo aparecen las entidades (discovery)</b></summary>

MQTT Mirror publica la configuración de discovery con su propio prefijo. El bridge cambia ese prefijo a `homeassistant/` en el broker que recibe, y ahí la integración MQTT crea la entidad con tu `entity_id_prefix`.

<p align="center"><img src="https://raw.githubusercontent.com/claudiojara/ha-mqtt-mirror/main/docs/diagrams/discovery.es.png" width="784" alt="Discovery: MQTT Mirror publica la configuración con su propio prefijo, el bridge lo cambia a homeassistant/ y la integración MQTT crea la entidad con prefijo"></p>

</details>

<details>
<summary><b>¿Cuándo está disponible una entidad reflejada?</b></summary>

Solo mientras el bridge está conectado **y** el Home Assistant de origen está encendido, así nunca actúas sobre un estado viejo.

<p align="center"><img src="https://raw.githubusercontent.com/claudiojara/ha-mqtt-mirror/main/docs/diagrams/availability.es.png" width="784" alt="Estados: disponible al arrancar o reconectar; no disponible si se cae el bridge o se apaga el origen; eliminada al borrar la entidad o con unpublish_all"></p>

</details>

## 🚀 Inicio rápido

El caso común: dos instalaciones de **Home Assistant OS**, cada una con el complemento oficial **Mosquitto broker** y
la integración MQTT funcionando. Estos pasos arman **una dirección** (la casa A comparte; la casa B ve y controla). Para
que la casa B también comparta, agrega después [En las dos direcciones](#-en-las-dos-direcciones).

<p align="center"><img src="https://raw.githubusercontent.com/claudiojara/ha-mqtt-mirror/main/docs/diagrams/quick-start.es.png" width="784" alt="Inicio rápido: 1 usuario del bridge y 2 MQTT Mirror en la casa A, 3 bridge y 4 comprobar en la casa B"></p>

> [!IMPORTANT]
> El Home Assistant que recibe tiene que llegar al broker de origen por el puerto 1883. Une las dos casas con una VPN,
> como **Tailscale** o **WireGuard**. Nunca abras el puerto 1883 a internet.

### 1. 🟦 Broker de origen: un usuario para el bridge

En el complemento Mosquitto → **Configuración**, agrega un login y reinicia el complemento:

```yaml
logins:
  - username: bridge_user
    password: una-contraseña-larga-y-aleatoria
```

### 2. 🟦 Home Assistant de origen: instala MQTT Mirror

Instálalo (ver [Instalación](#-instalación)) y agrega a `configuration.yaml`:

```yaml
mqtt_mirror:
  base_topic: casa_playa
  entity_id_prefix: casa_playa_
  extra_availability:
    - topic: bridge/casa_playa/connected
      payload_available: "1"
      payload_not_available: "0"
  include:
    entities:
      - light.living
      - cover.cortina_dormitorio
```

Comprueba la configuración (*Herramientas para desarrolladores → Comprobar configuración*) y reinicia Home Assistant.

### 3. 🟩 Broker que recibe: agrega el bridge

En el complemento Mosquitto → **Configuración**, activa los archivos de configuración propios:

```yaml
customize:
  active: true
  folder: mosquitto
```

Crea `/share/mosquitto/bridge-casa-playa.conf` (con el complemento File editor o Samba):

```conf
connection casa_playa
# dirección del broker de origen en tu VPN
address 100.64.0.10:1883
remote_clientid bridge_casa_playa
remote_username bridge_user
remote_password una-contraseña-larga-y-aleatoria
try_private true
cleansession false
notifications true
notifications_local_only true
notification_topic bridge/casa_playa/connected

# estados hacia acá, órdenes hacia allá
topic casa_playa/# both 1
# discovery: remoto casa_playa_discovery/... -> local homeassistant/...
topic # in 1 homeassistant/ casa_playa_discovery/
```

Reinicia el complemento. Su registro debería decir `Connecting bridge casa_playa`.

> [!WARNING]
> Mosquitto no acepta comentarios al final de una línea: cada `#` tiene que ir en su propia línea.

### 4. 🟩 Home Assistant que recibe: comprueba

Ve a *Ajustes → Dispositivos y servicios → MQTT*. Ahí están los dispositivos reflejados, con entidades que empiezan
por `casa_playa_`. Enciende una y se enciende la real. 🎉

> [!TIP]
> ¿Quieres una luz que muestre si el enlace está arriba? Agrega un `binary_sensor` MQTT con
> `state_topic: bridge/casa_playa/connected`, `payload_on: "1"`, `payload_off: "0"` y `device_class: connectivity`.

## 📦 Instalación

**HACS** (se llama *Marketplace* en las versiones recientes de Home Assistant):

1. Abre el menú **⋮ → Repositorios personalizados**.
2. Agrega `https://github.com/claudiojara/ha-mqtt-mirror` con el tipo **Integración**.
3. Instala **MQTT Mirror** y reinicia Home Assistant.

**A mano:** copia `custom_components/mqtt_mirror` a la carpeta `custom_components` de tu configuración y reinicia.

> [!NOTE]
> MQTT Mirror se configura solo en YAML, y solo en el Home Assistant de 🟦 **origen**.

> [!IMPORTANT]
> **Si vienes de la 1.0.** Desde la 1.1 los topics de discovery llevan el prefijo de la casa
> (`<disc>/<componente>/<unique_id_prefix>/<object_id>/config`, por ejemplo
> `casa_playa_discovery/light/casa_playa/living/config`; `input_boolean`, `input_button` y `script` usan
> `<dominio>_<object_id>`: `casa_playa_discovery/button/casa_playa/script_buenas_noches/config`), así dos casas u otra
> integración nunca publican en el mismo topic. Al primer arranque después de actualizar, MQTT Mirror mueve los topics
> de la 1.0 solo y una sola vez: en la otra casa las entidades conservan su `entity_id`, su registro, nombre, área y
> dispositivo. Actualiza con el bridge conectado y el Home Assistant que recibe encendido. La configuración del bridge
> no cambia. Detalles en [Upgrading from 1.0](README.md#upgrading-from-10) (inglés).

## 🔧 Configuración

| Opción | Por defecto | Para qué sirve |
|---|---|---|
| `base_topic` | *obligatoria* | Raíz de los topics MQTT, por ejemplo `casa_playa`. |
| `entity_id_prefix` | `""` | Prefijo de los `entity_id` en la otra casa (`light.casa_playa_living`). Minúsculas, números y `_`. |
| `include` / `exclude` | — | Qué entidades reflejar. Filtro estándar de Home Assistant: `domains`, `entities`, `entity_globs`. |
| `extra_availability` | `[]` | Topics de los que dependen las entidades, por ejemplo el estado del bridge. Cada uno con `topic`, `payload_available` (por defecto `online`) y `payload_not_available` (por defecto `offline`). Tienen que estar todos disponibles. |
| `discovery_prefix` | `<base_topic>_discovery` | Dónde se publica el discovery. El bridge lo cambia a `homeassistant/`. Usa `homeassistant` si las dos casas comparten un broker. |
| `unique_id_prefix` | `base_topic` | Prefijo de los `unique_id` y de los identificadores de dispositivo, y nivel de nodo de los topics de discovery (lo que no sea letra, número, `_` o `-` pasa a `_`). |
| `publish_attributes` | `false` | Publica además cada atributo en su propio topic (como `mqtt_statestream`). |
| `publish_timestamps` | `false` | Publica además `last_updated` y `last_changed`. |

> [!NOTE]
> Los sensores y sensores binarios **sin clase de dispositivo** solo se reflejan si los nombras uno por uno en
> `include: entities`, para que un filtro amplio no llene la otra casa de sensores de diagnóstico.

> [!WARNING]
> Si `include` y `exclude` quedan vacíos, **se reflejan todas las entidades soportadas**. Nombra siempre lo que
> quieres compartir.

## 🔁 En las dos direcciones

Las órdenes ya van en las dos direcciones: desde la casa B controlas lo que comparte la casa A. Para que la casa B
**también comparta entidades con la casa A**, instala MQTT Mirror también en la casa B, con su propio `base_topic`, y
agrega dos líneas al mismo bridge. En la casa A no cambia nada.

<p align="center"><img src="https://raw.githubusercontent.com/claudiojara/ha-mqtt-mirror/main/docs/diagrams/both-directions.es.png" width="537" alt="Las dos direcciones: la casa A y la casa B corren MQTT Mirror cada una con su base_topic, unidas por un solo bridge que funciona en los dos sentidos"></p>

1. 🟩 En la casa B, agrega al archivo del bridge (el bridge ya corre ahí):

   ```conf
   # entidades de la casa B, compartidas con la casa A
   topic depto/# both 1
   # discovery: local depto_discovery/... -> remoto homeassistant/...
   topic # out 1 depto_discovery/ homeassistant/
   ```

   y cambia `notifications_local_only` a `false`. Así el bridge publica su estado también en el broker de la casa A,
   con `0` como último deseo, y la casa A sabe cuándo se corta el enlace.
2. 🟩 En la casa B, configura MQTT Mirror igual que en la casa A, con `base_topic: depto`, `entity_id_prefix: depto_`
   y el mismo topic en `extra_availability` (`bridge/casa_playa/connected`, que ahora también existe en el broker de
   la casa A).
3. Reinicia el complemento Mosquitto y Home Assistant en la casa B. Las entidades aparecen en la casa A.

## ✅ Qué hacer y ❌ qué no

| | Una dirección | Las dos direcciones |
|---|---|---|
| MQTT Mirror instalado en | la casa que comparte | las dos casas |
| Bridge (en uno de los brokers) | `<a>/#` both · discovery `in` | lo mismo, más `<b>/#` both · discovery `out` |
| `notifications_local_only` | `true` | `false` (cada casa necesita saber el estado del enlace) |
| Quién controla qué | la otra casa controla lo que compartes | cada casa controla lo que comparte la otra |

**✅ Hacer**

- Unir las casas por una VPN (Tailscale, WireGuard) y darle al bridge su propio usuario MQTT.
- Darle a cada casa su propio `base_topic` y `entity_id_prefix`.
- Nombrar exactamente lo que compartes en `include: entities`.
- Poner el topic del estado del bridge en `extra_availability`, para que un enlace cortado deje las copias no disponibles.
- Ejecutar `mqtt_mirror.unpublish_all` **antes** de quitar el bridge o desinstalar.

**❌ No hacer**

- No abrir el puerto 1883 (ni el 8883) a internet.
- No dejar `include` y `exclude` vacíos: así se reflejan todas las entidades soportadas.
- No pasar por el bridge `zigbee2mqtt/#` ni todo `homeassistant/#`: cada casa conserva sus dispositivos y su discovery.
- No reflejar las copias (entidades que ya llevan el prefijo de la otra casa): las órdenes cruzarían el bridge dos veces.
- No usar `homeassistant/status` como disponibilidad, salvo que el mensaje de nacimiento sea retenido (ver la referencia en inglés).
- No poner comentarios al final de una línea en los archivos de Mosquitto.
- No ponerle el mismo nombre a un `input_button` y a un `script`: los dos terminan como `button.<prefijo><nombre>`.
- Con Tailscale, no etiquetar el dispositivo que abre el bridge si el otro broker está compartido desde otra tailnet.

## 🔐 Seguridad

El bridge entra en el broker de **origen** (🟦 casa A) con `bridge_user`. Quien tenga esa contraseña también puede
usarla fuera del bridge, así que conviene saber a qué llega:

- **Sin ACL, `bridge_user` puede leer y publicar en cualquier topic** del broker de origen, no solo en los del
  espejo: `zigbee2mqtt/#`, el resto de `homeassistant/#`, todo. El filtro de MQTT Mirror (solo obedece órdenes para
  las entidades que refleja) no sirve ahí, porque esos mensajes no pasan por él. Comparte la contraseña solo con una
  casa de confianza.
- **El complemento oficial de Mosquitto 7.x hoy no aplica las ACL**: el `acl_file` se carga pero nunca niega nada
  ([home-assistant/app-mosquitto#5](https://github.com/home-assistant/app-mosquitto/issues/5); hay un arreglo
  pendiente en el [#6](https://github.com/home-assistant/app-mosquitto/pull/6)). Con ese complemento todavía no se
  puede limitar a `bridge_user`.
- **Mientras tanto**, no abras el 1883 a internet, une las casas por una VPN y usa sus reglas de acceso (por
  ejemplo, las [ACL de Tailscale](https://tailscale.com/kb/1018/acls)) para que solo el dispositivo que abre el
  bridge llegue al 1883 del broker de origen. Eso limita quién se conecta, no lo que puede hacer la contraseña.

Donde las ACL sí funcionan (Mosquitto fuera del complemento, o el complemento cuando salga el arreglo), esto es
todo lo que necesita el bridge en el broker de origen. Se comprobó con Mosquitto 2.1 y el bridge de este README:
todo lo del [inicio rápido](#-inicio-rápido) y de [las dos direcciones](#-en-las-dos-direcciones) sigue
funcionando, y `zigbee2mqtt/#`, `homeassistant/status` y el discovery de otras casas quedan denegados.

```conf
user bridge_user
# una dirección: estados, órdenes y discovery de la casa A
topic readwrite beach_house/#
topic read beach_house_discovery/#
# solo en las dos direcciones: estados, órdenes y discovery de la casa B, y el estado del bridge
topic readwrite city_flat/#
topic write homeassistant/+/city_flat/#
topic write bridge/beach_house/connected
```

> [!IMPORTANT]
> Con un `acl_file` activo, **todo usuario sin reglas queda sin acceso**. Añade también reglas para los usuarios
> propios de la casa A (Home Assistant, Zigbee2MQTT…), o se quedan fuera. El `city_flat` de
> `homeassistant/+/city_flat/#` es el `unique_id_prefix` de la casa B, que por defecto es su `base_topic`.

## 🧹 Desinstalar

1. 🟦 Con el bridge todavía conectado, ejecuta la acción `mqtt_mirror.unpublish_all` en el origen. Las entidades
   desaparecen de la otra casa y no queda nada en el broker.
2. 🟦 Quita el bloque `mqtt_mirror:`, desinstala la integración y reinicia.
3. 🟩 Borra el archivo del bridge y reinicia el complemento Mosquitto.

## 📚 Más información

En el [README en inglés](README.md#-reference): los topics MQTT, cómo se actualiza desde la 1.0, las acciones, el bridge con TLS, por qué no usar
`homeassistant/status`, el problema de Tailscale con dispositivos etiquetados, la migración desde
`mqtt_discoverystream` y cómo correr las pruebas.

## 📜 Licencia

[Apache License 2.0](LICENSE). Créditos en [NOTICE](NOTICE).
