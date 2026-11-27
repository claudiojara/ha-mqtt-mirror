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

```mermaid
flowchart LR
  subgraph A["🟦 Casa A · origen"]
    HAA["Home Assistant<br/>+ MQTT Mirror"]
    MQA[("Mosquitto")]
  end
  subgraph B["🟩 Casa B · recibe"]
    MQB[("Mosquitto<br/>+ bridge")]
    HAB["Home Assistant"]
  end
  HAA -- "estados" --> MQA
  MQA <== "bridge por una VPN" ==> MQB
  MQB -- "entidades reflejadas" --> HAB
  HAB -. "órdenes" .-> MQB
  MQA -. "órdenes" .-> HAA
  classDef src fill:#dbeafe,stroke:#2563eb,color:#0f172a
  classDef dst fill:#dcfce7,stroke:#16a34a,color:#0f172a
  class HAA,MQA src
  class HAB,MQB dst
  style A fill:#f8fafc,stroke:#2563eb,color:#0f172a
  style B fill:#f8fafc,stroke:#16a34a,color:#0f172a
```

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

```mermaid
sequenceDiagram
  autonumber
  actor You as 🙋 Tú
  participant HAB as 🟩 Home Assistant B
  participant MQB as 🟩 Mosquitto B
  participant MQA as 🟦 Mosquitto A
  participant MM as 🟦 MQTT Mirror
  participant L as 💡 Luz real
  rect rgba(22, 163, 74, 0.10)
    You->>HAB: enciende light.casa_playa_living
    HAB->>MQB: casa_playa/light/living/set
  end
  MQB->>MQA: bridge
  rect rgba(37, 99, 235, 0.10)
    MQA->>MM: orden
    MM->>MM: ¿es una entidad reflejada? ✅
    MM->>L: light.turn_on
    L-->>MM: cambió el estado: on
    MM->>MQA: casa_playa/light/living/state
  end
  MQA->>MQB: bridge
  MQB->>HAB: la copia muestra "on" 🎉
```

<details>
<summary><b>Cómo aparecen las entidades (discovery)</b></summary>

MQTT Mirror publica la configuración de discovery con su propio prefijo. El bridge cambia ese prefijo a `homeassistant/` en el broker que recibe, y ahí la integración MQTT crea la entidad con tu `entity_id_prefix`.

```mermaid
flowchart LR
  subgraph A["🟦 Casa A"]
    direction TB
    E["💡 light.living"] --> MM["MQTT Mirror"]
    MM -- "casa_playa_discovery/<br/>light/living/config" --> MQA[("Mosquitto")]
  end
  subgraph B["🟩 Casa B"]
    direction TB
    MQB[("Mosquitto")] -- "homeassistant/<br/>light/living/config" --> I["Integración MQTT"]
    I --> M["💡 light.casa_playa_living"]
  end
  MQA -- "el bridge cambia<br/>el prefijo" --> MQB
  classDef src fill:#dbeafe,stroke:#2563eb,color:#0f172a
  classDef dst fill:#dcfce7,stroke:#16a34a,color:#0f172a
  class E,MM,MQA src
  class MQB,I,M dst
  style A fill:#f8fafc,stroke:#2563eb,color:#0f172a
  style B fill:#f8fafc,stroke:#16a34a,color:#0f172a
```

</details>

<details>
<summary><b>¿Cuándo está disponible una entidad reflejada?</b></summary>

Solo mientras el bridge está conectado **y** el Home Assistant de origen está encendido, así nunca actúas sobre un estado viejo.

```mermaid
stateDiagram-v2
  direction LR
  state "Disponible" as Available
  state "No disponible" as Unavailable
  state "Eliminada" as Removed
  [*] --> Available: el origen arranca o se reconecta a MQTT
  Available --> Unavailable: se cae el bridge
  Available --> Unavailable: se apaga el Home Assistant de origen
  Unavailable --> Available: vuelven el bridge y el origen
  Available --> Removed: entidad borrada o unpublish_all
  Removed --> [*]
  classDef ok fill:#dcfce7,stroke:#16a34a,color:#0f172a
  classDef bad fill:#fee2e2,stroke:#dc2626,color:#0f172a
  classDef gone fill:#f1f5f9,stroke:#64748b,color:#0f172a
  class Available ok
  class Unavailable bad
  class Removed gone
```

</details>

## 🚀 Inicio rápido

El caso común: dos instalaciones de **Home Assistant OS**, cada una con el complemento oficial **Mosquitto broker** y
la integración MQTT funcionando.

```mermaid
flowchart LR
  S1["1️⃣ Usuario del bridge<br/>Mosquitto A"] --> S2["2️⃣ MQTT Mirror<br/>Home Assistant A"] --> S3["3️⃣ Bridge<br/>Mosquitto B"] --> S4["4️⃣ Comprobar<br/>Home Assistant B"]
  classDef src fill:#dbeafe,stroke:#2563eb,color:#0f172a
  classDef dst fill:#dcfce7,stroke:#16a34a,color:#0f172a
  class S1,S2 src
  class S3,S4 dst
```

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

## 🔧 Configuración

| Opción | Por defecto | Para qué sirve |
|---|---|---|
| `base_topic` | *obligatoria* | Raíz de los topics MQTT, por ejemplo `casa_playa`. |
| `entity_id_prefix` | `""` | Prefijo de los `entity_id` en la otra casa (`light.casa_playa_living`). Minúsculas, números y `_`. |
| `include` / `exclude` | — | Qué entidades reflejar. Filtro estándar de Home Assistant: `domains`, `entities`, `entity_globs`. |
| `extra_availability` | `[]` | Topics de los que dependen las entidades, por ejemplo el estado del bridge. Cada uno con `topic`, `payload_available` (por defecto `online`) y `payload_not_available` (por defecto `offline`). Tienen que estar todos disponibles. |
| `discovery_prefix` | `<base_topic>_discovery` | Dónde se publica el discovery. El bridge lo cambia a `homeassistant/`. Usa `homeassistant` si las dos casas comparten un broker. |
| `unique_id_prefix` | `base_topic` | Prefijo de los `unique_id` y de los identificadores de dispositivo. |
| `publish_attributes` | `false` | Publica además cada atributo en su propio topic (como `mqtt_statestream`). |
| `publish_timestamps` | `false` | Publica además `last_updated` y `last_changed`. |

> [!NOTE]
> Los sensores y sensores binarios **sin clase de dispositivo** solo se reflejan si los nombras uno por uno en
> `include: entities`, para que un filtro amplio no llene la otra casa de sensores de diagnóstico.

## 🧹 Desinstalar

1. 🟦 Con el bridge todavía conectado, ejecuta la acción `mqtt_mirror.unpublish_all` en el origen. Las entidades
   desaparecen de la otra casa y no queda nada en el broker.
2. 🟦 Quita el bloque `mqtt_mirror:`, desinstala la integración y reinicia.
3. 🟩 Borra el archivo del bridge y reinicia el complemento Mosquitto.

## 📚 Más información

En el [README en inglés](README.md#-reference): los topics MQTT, las acciones, el bridge con TLS, por qué no usar
`homeassistant/status`, el problema de Tailscale con dispositivos etiquetados, la migración desde
`mqtt_discoverystream` y cómo correr las pruebas.

## 📜 Licencia

[Apache License 2.0](LICENSE). Créditos en [NOTICE](NOTICE).
