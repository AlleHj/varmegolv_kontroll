![Version](https://img.shields.io/badge/version-2.6.1-blue.svg)
![Home Assistant](https://img.shields.io/badge/home%20assistant-2026.11.0%2B-orange.svg)

# Golvvärmekontroll (`varmegolv_kontroll`)

**Golvvärmekontroll** är en anpassad integration (Custom Component) för Home Assistant (`2026.11.0+`) som skapar en händelsestyrd virtuell termostat (`climate`) för elektrisk eller vattenburen golvvärme.

Integrationen läser av en valfri temperatursensor (`sensor` eller `input_number`) och styr en reläbrytare (`switch`) med konfigurerbar hysteres så att täta till- och frånslag undviks.

## Funktioner

* **Virtuell termostat (`ClimateEntity`):** Stödjer lägena **Värme** (`heat`) och **Av** (`off`), måltemperatur samt driftstatus (`heating`, `idle`, `off`).
* **Händelsestyrd reglering med hysteres:** Reagerar direkt på tillståndsändringar från sensor och switch utan onödig pollning (`local_push`).
* **Tillståndsåterställning (`RestoreEntity`):** Återställer senast inställda måltemperatur (`temperature`) och driftläge efter omstart av Home Assistant.
* **Flera oberoende instanser:** Skapa separata termostater för varje rum (t.ex. Badrum, Hall, Kök) med egen enhet i enhetsregistret.
* **Live-konfiguration i UI:** Ändra temperatursensor, värmeswitch, hysteres eller huvudläge direkt via **Konfigurera** utan manuell YAML.

## Krav

* **Home Assistant Core:** `2026.11.0` eller senare.
* En befintlig temperatursensor (`sensor.*` eller `input_number.*`) och en styrbar brytare (`switch.*`).

## Installation

### Alternativ 1: HACS (Rekommenderat)
1. Öppna **HACS** i Home Assistant och lägg till detta arkiv som ett anpassat arkiv (*Custom repository*) av typen **Integration**.
2. Sök efter **Golvvärmekontroll** och klicka på **Ladda ner**.
3. Starta om Home Assistant.

### Alternativ 2: Manuell installation
1. Kopiera mappen `custom_components/varmegolv_kontroll` till din Home Assistant-konfigurationskatalog under `config/custom_components/varmegolv_kontroll`.
2. Starta om Home Assistant.

## Konfiguration

1. Gå till **Inställningar** -> **Enheter & tjänster**.
2. Klicka på **Lägg till integration** och sök efter **Golvvärmekontroll**.
3. Fyll i fälten i dialogrutan:

| Inställning | Beskrivning |
| :--- | :--- |
| **Termostatens namn** | Unikt namn för rummet/zonen (t.ex. `Badrum`). Skapar enhet och unikt ID. |
| **Temperatursensor** | Entitet som mäter aktuell temperatur (`sensor` eller `input_number`). |
| **Värmare På/Av** | Brytarentitet (`switch`) som slår till/från golvvärmen. |
| **Hysteres (grader)** | Totalt dödband kring måltemperaturen (standard `0.5`). Vid måltemperatur `22.0 °C` och hysteres `0.5 °C` slås värmen **PÅ** vid `<= 21.75 °C` (`mål - hysteres/2`) och **AV** vid `>= 22.25 °C` (`mål + hysteres/2`). |
| **Initial måltemperatur** | Startvärde för måltemperatur vid nyinstallation (standard `20.0`). |
| **Aktivera termostaten initialt** | Om markerad startar termostaten i läge `heat`, annars `off`. |

## Entiteter och attribut

Varje konfigurationspost skapar en enhet i Device Registry och en `climate`-entitet (t.ex. `climate.badrum`) med bland annat följande attribut:
* `current_temperature`: Aktuell uppmätt temperatur (eller `null` om sensorn är `unavailable`/`unknown`).
* `temperature`: Inställd måltemperatur.
* `hvac_action`: `heating` när reläet är på i värmeläge, `idle` inom/över dödband och `off` när termostaten är avstängd.

## Exempel: Dashboard och Automation

### Termostatkort i Dashboard
```yaml
type: thermostat
entity: climate.badrum
name: Golvvärme Badrum
```

### Automation för nattsänkning
```yaml
automation:
  - alias: "Nattsänkning badrumsgolv"
    triggers:
      - trigger: time
        at: "23:00:00"
    actions:
      - action: climate.set_temperature
        target:
          entity_id: climate.badrum
        data:
          temperature: 19.5
```

## Felsökning

Aktivera felsökningsloggar i `configuration.yaml` vid behov:

```yaml
logger:
  default: info
  logs:
    custom_components.varmegolv_kontroll: debug
```
