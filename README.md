# 🐥 Chick Brooder Monitor & Controller

An ESP32 + MicroPython project that keeps baby chicks warm, dry and breathing clean air. It reads temperature, humidity and gas (ammonia/air quality), controls a heater and a ventilation fan automatically, and raises an alarm when something goes wrong.

> ⚠️ **Safety first:** This is a hobby project. A brooder failure can kill a whole batch of chicks or start a fire. Always add a mechanical backup (thermal cut-off fuse), keep mains wiring fully enclosed, and check on your chicks in person. See [Safety](#-safety).

<!-- Add a photo or screenshot of your build here -->
<!-- ![Brooder monitor](docs/images/build.jpg) -->

## ✨ Features

- **Accurate temperature sensing** with a waterproof DS18B20 probe placed at chick level
- **Manual setpoint knob** (potentiometer): choose 20–38 °C in 0.5 °C steps as the chicks grow
- **Proportional heater control**: smooth power ramp-up instead of harsh on/off switching
- **Automatic ventilation fan** that turns on for any of: overheating, high humidity, or gas/ammonia
- **Humidity monitoring** (DHT11) with "too dry" and "too humid" warnings
- **Gas / air quality monitoring** (MQ sensor) shown live on the LCD
- **Smart buzzer**
  - Continuous fast beeping while the temperature is above 35 °C
  - 3 short beeps for any other new alert, then silent
  - Optional mute button (5 minutes)
- **Fail-safe behaviour**: heater switches off if the temperature sensor fails or the brooder overheats
- **16x2 LCD** with live readings and alert messages, plus a serial log for debugging
- **Non-blocking code**: no long delays, so the buzzer and display stay responsive

## 🧰 Hardware

| Part | Purpose |
|------|---------|
| ESP32 dev board | Brain of the project |
| DS18B20 (waterproof) + 4.7 kΩ pull-up | Brooder temperature |
| DHT11 | Humidity |
| MQ-135 / MQ-137 gas sensor module | Air quality / ammonia |
| 16x2 I2C LCD | Display |
| 10 kΩ potentiometer | Temperature setpoint knob |
| Buzzer (active) | Alarm |
| Push button (optional) | Mute alarm |
| Heater: lamp, ceramic heater or heating pad | Warmth |
| Relay / SSR / MOSFET for the heater | Switches the heat source |
| Fan + MOSFET/transistor + flyback diode | Ventilation |

> Never drive a fan, heater or relay straight from an ESP32 pin. Use a MOSFET or transistor driver and share a common ground.

## 🔌 Pin Map

| Function | ESP32 GPIO |
|----------|-----------|
| LCD SCL | 26 |
| LCD SDA | 27 |
| DS18B20 data | 4 |
| DHT11 data | 14 |
| Gas sensor (analog out) | 34 |
| Setpoint potentiometer (wiper) | 35 |
| Heater output | 15 |
| Fan output | 16 |
| Buzzer | 13 |
| Mute button (to GND) | 25 |

Wiring diagram: see [`docs/`](docs/).

## 🚀 Getting Started

### 1. Install MicroPython on the ESP32

Follow the [official guide](https://docs.micropython.org/en/latest/esp32/tutorial/intro.html) to flash the firmware.

### 2. Upload the code

Using [mpremote](https://docs.micropython.org/en/latest/reference/mpremote.html), [Thonny](https://thonny.org/) or [rshell](https://github.com/dhylands/rshell):

```bash
pip install mpremote
mpremote fs mkdir lib
mpremote fs cp src/lib/lcd1602.py :lib/lcd1602.py
mpremote fs cp src/main.py :main.py
mpremote reset
```

`main.py` runs automatically at boot.

### 3. Try it without hardware

The project can be simulated in [Wokwi](https://wokwi.com/). The diagram files are in [`simulation/`](simulation/).

## 🎛️ How It Works

### Temperature control

The heater power is proportional to how far the temperature is below your setpoint:

```
heater power = (setpoint - temperature) / 2.0 °C     (limited to 0–100 %)
```

It reaches full power when the brooder is 2 °C or more under target, and drops to zero at the setpoint. If the sensor fails, or the temperature goes above the alarm limit, the heater is forced off.

### Fan logic (with hysteresis)

The fan turns on if **any** of these is true:

| Condition | On | Off |
|-----------|----|-----|
| Too warm | temp > setpoint + 1.0 °C | temp < setpoint + 0.3 °C |
| Too humid | humidity > 70 % | humidity < 65 % |
| Gas detected | gas voltage > 1.0 V | gas voltage < 0.8 V |

### Alerts

| Alert | Trigger | Buzzer |
|-------|---------|--------|
| `!HOT >35C` | temp above 35 °C (clears below 34.5 °C) | continuous fast beeping |
| `!CHICKS COLD` | temp more than 3 °C under setpoint (after 5 min warm-up) | 3 beeps |
| `!AMMONIA/GAS` | gas above threshold | 3 beeps |
| `!TOO HUMID` | humidity above 70 % | 3 beeps |
| `!TOO DRY` | humidity below 40 % | 3 beeps |
| `!TEMP SENSOR` | no valid temperature reading | 3 beeps |

### LCD layout

```
T35.0 S35.0 H55%      T = temperature, S = setpoint, H = humidity
G0.45V Fan:off        G = gas sensor voltage, fan state (alerts alternate here)
```

## 🐣 Brooding Guide

Typical brooder temperatures for chicks:

| Age | Temperature |
|-----|-------------|
| Week 1 | 35 °C |
| Week 2 | 32 °C |
| Week 3 | 29 °C |
| Week 4 | 26 °C |
| Week 5 | 23 °C |
| Week 6+ | Ambient (once fully feathered) |

- Aim for **50–60 % humidity** in the first week, and keep it between 40 % and 70 % afterwards.
- Wet litter produces ammonia, which damages chicks' lungs. Good ventilation matters.
- Watch the chicks: huddled under the heat means too cold, spread out panting means too hot.
- In week 1 the 35 °C alarm can trigger if the probe sits right under the heat source. Raise `TEMP_ALARM_C` in `main.py` or place the probe beside the heat zone.

## ⚙️ Configuration

All settings are constants at the top of `src/main.py`:

| Setting | Meaning |
|---------|---------|
| `SET_MIN_C`, `SET_MAX_C` | Range of the setpoint knob |
| `TEMP_ALARM_C` | Overheat alarm temperature (default 35 °C) |
| `HEAT_BAND_C` | Heater ramp width |
| `HUM_HIGH`, `HUM_LOW` | Humidity limits |
| `GAS_ON_V`, `GAS_OFF_V` | Gas alarm thresholds, calibrate these |
| `GAS_WARMUP_S` | Gas alarm delay after boot |

### Calibrating the gas sensor

MQ sensors need several minutes to warm up. Power the sensor in clean air, note the steady voltage, then set `GAS_OFF_V` slightly above it and `GAS_ON_V` a bit higher still.

## 🛡️ Safety

- Add a **mechanical thermal cut-off fuse** in series with the heater. Do not rely on software alone.
- Enclose all mains connections and use a properly rated relay or SSR.
- For mains lamps and heaters, use simple on/off switching through a relay, not PWM.
- Keep heat lamps well clear of bedding and anything flammable.
- Use this project as an aid, not a replacement for regular visual checks.

## 🗺️ Roadmap

- [ ] WiFi alerts via Telegram or MQTT
- [ ] Data logging and charts
- [ ] Swap DHT11 for SHT31 (better accuracy)
- [ ] Water-level and feed-weight sensing (HX711 load cell)
- [ ] Automatic light schedule
- [ ] Battery backup and power-loss alert
- [ ] ESP32-CAM live view

## 🤝 Contributing

Issues and pull requests are welcome. If you build one, share a photo!

## 📄 License

Released under the [MIT License](LICENSE).
