# Chick brooder controller - ESP32 + MicroPython
import machine
import time
import onewire
import ds18x20
import dht
from lcd1602 import LCD

# ======================= PINS =======================
PIN_LCD_SCL = 26
PIN_LCD_SDA = 27
PIN_DS18B20 = 4      # temperature probe (chick level, near heat)
PIN_DHT     = 14     # DHT11 data (humidity)
PIN_GAS_AO  = 34     # MQ gas sensor analog out
PIN_SET_POT = 35     # potentiometer wiper = manual temperature setpoint
PIN_HEATER  = 15
PIN_FAN     = 16
PIN_BUZZER  = 13
PIN_MUTE    = 25     # optional push button to GND: silences buzzer for 5 min

# ======================= SETTINGS =======================
SET_MIN_C, SET_MAX_C = 20.0, 38.0   # range of the setpoint knob
SET_STEP_C           = 0.5

TEMP_ALARM_C         = 35.0         # buzzer above this
TEMP_ALARM_CLEAR_C   = 34.5         # alarm stops below this (hysteresis)
HEAT_BAND_C          = 2.0          # full heater power when 2 C below setpoint
FAN_ON_ABOVE_SET     = 1.0          # fan on when temp > setpoint + 1.0
FAN_OFF_ABOVE_SET    = 0.3          # fan off when temp < setpoint + 0.3
COLD_ALARM_BELOW_SET = 3.0          # chill alarm if 3 C under setpoint
COLD_ALARM_DELAY_S   = 300          # ignore chill alarm while warming up

HUM_HIGH, HUM_HIGH_CLEAR = 70, 65   # % RH -> ventilate (wet litter, ammonia)
HUM_LOW,  HUM_LOW_CLEAR  = 40, 45   # % RH -> too dry warning

GAS_ON_V, GAS_OFF_V = 1.0, 0.8      # calibrate for your MQ sensor
GAS_WARMUP_S        = 30            # real MQ sensors need minutes to warm up

# ======================= HARDWARE =======================
lcd = LCD(scl=PIN_LCD_SCL, sda=PIN_LCD_SDA)

ow = onewire.OneWire(machine.Pin(PIN_DS18B20))
ds = ds18x20.DS18X20(ow)
roms = ds.scan()
rom = roms[0] if roms else None

dht_sensor = dht.DHT11(machine.Pin(PIN_DHT))

gas_adc = machine.ADC(machine.Pin(PIN_GAS_AO))
gas_adc.atten(machine.ADC.ATTN_11DB)

pot_adc = machine.ADC(machine.Pin(PIN_SET_POT))
pot_adc.atten(machine.ADC.ATTN_11DB)

BUZZ = machine.Pin(PIN_BUZZER, machine.Pin.OUT)
MUTE = machine.Pin(PIN_MUTE, machine.Pin.IN, machine.Pin.PULL_UP)  # pressed = 0


class PwmOut:
    """PWM output taking 0.0-1.0; works on old and new MicroPython."""
    def __init__(self, pin, freq=1000):
        self.pwm = machine.PWM(machine.Pin(pin), freq=freq)
        self.frac = 0
        self.set(0)

    def set(self, frac):
        frac = max(0.0, min(1.0, frac))
        self.frac = frac
        if hasattr(self.pwm, "duty_u16"):
            self.pwm.duty_u16(int(frac * 65535))
        else:
            self.pwm.duty(int(frac * 1023))


heater = PwmOut(PIN_HEATER)
fan = PwmOut(PIN_FAN)

# ======================= SENSOR STATE =======================
temp = None
hum = None
conv_start = None
last_good_temp = time.ticks_ms()
last_dht = time.ticks_add(time.ticks_ms(), -5000)
dht_fails = 0


def update_temp(now):
    """Non-blocking DS18B20: start conversion, read it 800 ms later."""
    global temp, conv_start, last_good_temp
    if rom is None:
        temp = None
        return
    if conv_start is None:
        try:
            ds.convert_temp()
            conv_start = now
        except Exception:
            temp = None
    elif time.ticks_diff(now, conv_start) >= 800:
        conv_start = None
        try:
            v = ds.read_temp(rom)
            if -20 < v < 80:            # rejects 85.0 power-on value / -127
                temp = v
                last_good_temp = now
        except Exception:
            pass
    if time.ticks_diff(now, last_good_temp) > 10000:
        temp = None                      # stale -> treat as sensor fault


def update_hum(now):
    global hum, last_dht, dht_fails
    if time.ticks_diff(now, last_dht) < 3000:
        return
    last_dht = now
    try:
        dht_sensor.measure()
        hum = dht_sensor.humidity()
        dht_fails = 0
    except OSError:
        dht_fails += 1
        if dht_fails >= 5:
            hum = None


def read_gas_v():
    return gas_adc.read() * 3.3 / 4095


def read_setpoint():
    raw = sum(pot_adc.read() for _ in range(8)) / 8
    frac = raw / 4095
    sp = SET_MIN_C + frac * (SET_MAX_C - SET_MIN_C)
    return round(sp / SET_STEP_C) * SET_STEP_C


beeps_left = 0
beep_start = 0
muted_until = time.ticks_ms()


def update_buzzer(now, hot, new_alert):
    """Overheating: continuous fast beeping until temp < 34.5 C.
    Any other NEW alert: 3 short beeps, then silent (alert stays on the LCD).
    Mute button: silences everything for 5 minutes."""
    global beeps_left, beep_start, muted_until

    if MUTE.value() == 0:
        muted_until = time.ticks_add(now, 300000)
    muted = time.ticks_diff(muted_until, now) > 0

    if new_alert:
        beeps_left = 3
        beep_start = now

    if muted:
        BUZZ.value(0)
    elif hot:
        beeps_left = 0
        BUZZ.value(1 if (now % 300) < 150 else 0)
    elif beeps_left > 0:
        phase = time.ticks_diff(now, beep_start)
        if phase < 200:
            BUZZ.value(1)
        elif phase < 400:
            BUZZ.value(0)
        else:
            beeps_left -= 1
            beep_start = now
    else:
        BUZZ.value(0)


def show(line1, line2):
    lcd.move_to(0, 0)
    lcd.write(line1[:16] + " " * (16 - len(line1[:16])))
    lcd.move_to(0, 1)
    lcd.write(line2[:16] + " " * (16 - len(line2[:16])))


# ======================= STARTUP =======================
lcd.clear()
lcd.write("Brooder Ready")
BUZZ.value(1); time.sleep_ms(150); BUZZ.value(0)
time.sleep(1)
lcd.clear()

hot = cold = gas = humid = dry = False
fan_heat = False
t_boot = time.ticks_ms()
last_lcd = last_print = 0
prev_alerts = set()

# ======================= MAIN LOOP =======================
while True:
    now = time.ticks_ms()
    uptime_s = time.ticks_diff(now, t_boot) // 1000

    update_temp(now)
    update_hum(now)
    setpoint = read_setpoint()
    gv = read_gas_v()

    # ---- state flags with hysteresis ----
    if temp is not None:
        if temp > TEMP_ALARM_C:
            hot = True
        elif temp < TEMP_ALARM_CLEAR_C:
            hot = False

        cold = (uptime_s > COLD_ALARM_DELAY_S and
                temp < setpoint - COLD_ALARM_BELOW_SET)

        if temp > setpoint + FAN_ON_ABOVE_SET:
            fan_heat = True
        elif temp < setpoint + FAN_OFF_ABOVE_SET:
            fan_heat = False
    else:
        hot = cold = fan_heat = False

    if gv > GAS_ON_V and uptime_s > GAS_WARMUP_S:
        gas = True
    elif gv < GAS_OFF_V:
        gas = False

    if hum is not None:
        if hum > HUM_HIGH:
            humid = True
        elif hum < HUM_HIGH_CLEAR:
            humid = False
        if hum < HUM_LOW:
            dry = True
        elif hum > HUM_LOW_CLEAR:
            dry = False
    else:
        humid = dry = False

    # ---- actuators ----
    if temp is None or hot:
        heater.set(0)                    # fail-safe: no heat without a valid reading
    else:
        heater.set((setpoint - temp) / HEAT_BAND_C)   # proportional, 0 at setpoint

    fan.set(1.0 if (fan_heat or gas or humid) else 0.0)

    # ---- alerts ----
    alerts = []
    if temp is None: alerts.append("!TEMP SENSOR")
    if hot:          alerts.append("!HOT >{:.0f}C".format(TEMP_ALARM_C))
    if cold:         alerts.append("!CHICKS COLD")
    if gas:          alerts.append("!AMMONIA/GAS")
    if humid:        alerts.append("!TOO HUMID")
    if dry:          alerts.append("!TOO DRY")

    cur_alerts = set(alerts)
    new_alert = bool(cur_alerts - prev_alerts)
    prev_alerts = cur_alerts
    update_buzzer(now, hot, new_alert)

    # ---- LCD (every 500 ms, no flicker) ----
    if time.ticks_diff(now, last_lcd) >= 500:
        last_lcd = now
        t_txt = "{:4.1f}".format(temp) if temp is not None else "--.-"
        h_txt = "{:2d}".format(int(hum)) if hum is not None else "--"
        line1 = "T{} S{:4.1f} H{}%".format(t_txt, setpoint, h_txt)
        status = "G{:.2f}V Fan:{}".format(gv, "ON" if fan.frac > 0 else "off")
        if alerts:
            # alternate every 2 s: gas/fan status, then each active alert
            pages = [status] + alerts
            line2 = pages[(now // 2000) % len(pages)]
        else:
            line2 = status
        show(line1, line2)

    # ---- serial log (every 2 s) ----
    if time.ticks_diff(now, last_print) >= 2000:
        last_print = now
        print("T={} Set={} H={} GasV={:.2f} Heat={:.0f}% Fan={} Alerts={}".format(
            temp, setpoint, hum, gv, heater.frac * 100, fan.frac, alerts))

    time.sleep_ms(50)