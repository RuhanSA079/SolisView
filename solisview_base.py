#!/usr/bin/env python3
#Install kivy, pyserial and pymodbus, python-periphery

#Alarm categories:
# 0 - Modbus adapter alarm (Not found, etc) or simulator mode.
# 1 - Backlight alarm (not found, etc)
# 2 - Modbus comms failure alarm (fails to communicate to the Modbus device)
# 3 - Modbus comms exceptions

# Changelog:
# v1.0 - Initial release, basic Modbus comms and UI
# V1.1 - Changed code to pull battery SoC from Inverter and display.


import sys
import os
import subprocess

from kivy.app import App
from kivy.uix.label import Label
from kivy.uix.rst import RstDocument
from kivy.config import Config
from kivy.uix.tabbedpanel import TabbedPanel, TabbedPanelHeader, TabbedPanelItem
from kivy.uix.gridlayout import GridLayout
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.button import Button
from kivy.uix.image import Image
from kivy.uix.textinput import TextInput
from kivy.clock import Clock
from kivy.metrics import dp
from datetime import datetime
from kivy.uix.popup import Popup
from kivy.graphics import Color, Line
from kivy.core.window import Window

import pymodbus.client as modbusClient
#from pymodbus.transaction import ModbusRtuFramer

from pymodbus.exceptions import ConnectionException
from periphery import GPIO

#System specific libs
import time
import subprocess
import threading
from evdev import InputDevice, categorize, ecodes
from select import select

#Kivy App Window settings, DO NOT CHANGE!
Config.set('graphics', 'resizable', False)
Config.set('graphics', 'width', '800')
Config.set('graphics', 'height', '480')
Config.set("graphics", "show_cursor", 0)
Config.write()
#Config.set('graphics', 'fullscreen', 'auto')

modbusPort = '/dev/ttySC0'
modbusBaudrate = 9600
isModbusDetected = False
backlight_path = '/sys/class/backlight/10-0045/brightness'
cpuArch = subprocess.check_output("uname -m", shell=True).decode().strip()
loggerMessages = ""
loggerCreated = False
modbusDIO_OK = False
cpuTempAccessible = False

#print(f"cpuArch: {cpuArch}")

def isRaspberryPi():
    if (cpuArch == "aarch64" or cpuArch == "armv7l"):
        return True
    else:
        return False

if (os.path.exists("/sys/class/thermal/thermal_zone0/temp")):
    cpuTempAccessible = True

if (os.path.exists(modbusPort)):
    isModbusDetected = True
    modbusRTUClient = modbusClient.ModbusSerialClient(port=modbusPort, baudrate=modbusBaudrate, timeout=1, retries=1, stopbits=1, bytesize=8, parity='N')
else:
    isModbusDetected = False
    modbusRTUClient = ""

evdevEventPath = "/dev/input/event2"
displayInactivityTimeout = 15


class ConfirmExitPopup(Popup):
    def __init__(self, exit_action, **kwargs):
        super().__init__(**kwargs)
        self.title = "Confirm Exit"
        self.size_hint = (0.5, 0.5)
        self.auto_dismiss = False

        # Layout for popup content
        content = BoxLayout(orientation='vertical')

        # Label
        content.add_widget(Label(text="Are you sure you want to exit?\nThe program will restart automatically."))

        # OK and Cancel buttons
        button_layout = BoxLayout(size_hint_y=None, height='50dp')
        ok_button = Button(text='OK')
        cancel_button = Button(text='Cancel')

        button_layout.add_widget(ok_button)
        button_layout.add_widget(cancel_button)

        content.add_widget(button_layout)

        self.add_widget(content)

        ok_button.bind(on_release=exit_action)
        cancel_button.bind(on_release=self.dismiss)

class ConfirmRebootPopup(Popup):
    def __init__(self, exit_action, **kwargs):
        super().__init__(**kwargs)
        self.title = "Confirm system reboot?"
        self.size_hint = (0.5, 0.5)
        self.auto_dismiss = False

        # Layout for popup content
        content = BoxLayout(orientation='vertical')

        # Label
        content.add_widget(Label(text="Are you sure you want to reboot the system?"))

        # OK and Cancel buttons
        button_layout = BoxLayout(size_hint_y=None, height='50dp')
        ok_button = Button(text='Reboot')
        cancel_button = Button(text='Cancel')

        button_layout.add_widget(ok_button)
        button_layout.add_widget(cancel_button)

        content.add_widget(button_layout)

        self.add_widget(content)

        ok_button.bind(on_release=exit_action)
        cancel_button.bind(on_release=self.dismiss)

class ConfirmClearAllAlarms(Popup):
    def __init__(self, exit_action, **kwargs):
        super().__init__(**kwargs)
        self.title = "Clear all active alarms?"
        self.size_hint = (0.5, 0.5)
        self.auto_dismiss = False

        # Layout for popup content
        content = BoxLayout(orientation='vertical')

        # Label
        content.add_widget(Label(text="Are you sure you want to clear all the alarms?"))

        # OK and Cancel buttons
        button_layout = BoxLayout(size_hint_y=None, height='50dp')
        ok_button = Button(text='Yes')
        cancel_button = Button(text='No')

        button_layout.add_widget(ok_button)
        button_layout.add_widget(cancel_button)

        content.add_widget(button_layout)

        self.add_widget(content)

        ok_button.bind(on_press=exit_action, on_release=self.dismiss)
        cancel_button.bind(on_release=self.dismiss)

class IconWithLabel(BoxLayout):
    def __init__(self, icon_source, label_text, **kwargs):
        super().__init__(**kwargs)
        self.orientation = 'vertical'

        # Add the icon
        self.icon = Image(source=icon_source)
        self.add_widget(self.icon)

        # Add the label
        self.label = Label(text=label_text)
        self.add_widget(self.label)

class BorderedBoxLayout(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        with self.canvas.before:
            Color(1, 1, 1, 1)  # Set the color to white
            self.border = Line(rectangle=(self.x, self.y, self.width, self.height), width=1.5)
        self.bind(pos=self.update_border, size=self.update_border)

    def update_border(self, *args):
        self.border.rectangle = (self.x, self.y, self.width, self.height)

class SolisAlarm:
    def __init__(self, aType:str, aMessage:str, aTime:str):
        self.alarmType = aType
        self.alarmMessage = aMessage
        self.alarmTime = aTime


class mainApp(App):
    solarKW = 0
    solarUnits = 0
    batteryVoltage = 0
    batterySoC = 0
    batteryChgDchgKW = 0
    houseKW = 0
    houseUnitsUsed = 0
    batteryUnitsCharged = 0
    batteryUnitsDischarged = 0
    sysUptime = 0
    commsFailCount = 0

    BATTERY_CAPACITY = 30.72  # kWh

    def build(self):
        Window.set_system_cursor('none')
        self.title = 'EikeSolisView'
        return self.mainAppGUI()

    def on_stop(self):
        print("App on_stop()")

    def get_uptime(self):
        with open("/proc/uptime", "r") as file:
            self.sysUptime = float(file.readline().split()[0])

    # def map_value(self, x):
    #     # Formula: (x - in_min) * (out_max - out_min) / (in_max - in_min) + out_min
    #     return float((x - 44) * (100 - 0) / (56 - 44) + 0)

    def exit_app_confirm(self, instance):
        confirmExitPopup = ConfirmExitPopup(exit_action=self.exit_app)
        confirmExitPopup.open()

    def reboot_confirm(self, instance):
        rebootConfirm = ConfirmRebootPopup(exit_action=self.reboot_system)
        rebootConfirm.open()

    def clearAlarms_confirm(self, instance):
        clearAlarms = ConfirmClearAllAlarms(exit_action=self.clearAllAlarms)
        clearAlarms.open()

    def exit_app(self, instance):
        try:
            print("App exit.")
            app = App.get_running_app()
            app.stop()
        except Exception as ex:
            print(str(ex))

    def reboot_system(self, instance):
        if (isRaspberryPi()):
            subprocess.call(["reboot"])
            app = App.get_running_app()
            app.stop()

        else:
            print(f"Reboot aborted, hardware is not Raspberry Pi!")

    def update_system_time(self, dt):
        self.systemTime.text = datetime.now().strftime('%I:%M:%S %p')

    def ClearMutedAlarm(self, dt):
        if (self.isAlarmMuted == 1):
            self.isAlarmMuted = 0
            self.silenceBtn.background_normal='alarm-normal.png'

    def update_inverter_icon_text(self, x):
        if (self.isModbusCommsInProgress == 1):
            self.inverterCommsInProgressIcon(self)
            self.labelInverterComms.text = 'COM-BUSY'
        else:
            if (self.isModbusCommsOK == 1):
                self.labelInverterComms.text = 'COM-OK'

                if (len(self.alarms) > 0):
                    self.labelInverterAlarms.text = 'ALM: '+str(len(self.alarms))
                    self.inverterInAlarmIcon(self)
                else:
                    self.labelInverterAlarms.text = 'ALM: NONE'
                    self.inverterCommsOKIcon(self)
            else:
                self.labelInverterComms.text = 'COM-ERR'
                self.inverterCommsFailedIcon(self)

                if (len(self.alarms) > 0):
                    self.labelInverterAlarms.text = 'ALM: '+str(len(self.alarms))
                else:
                    self.labelInverterAlarms.text = 'ALM: N/A'

    def updateMuteBtn(self, instance):
        if (self.isAlarmMuted == 0):
            self.LogInformation(f"Alarm muted at: {time.strftime('%Y-%m-%d %H:%M:%S')}")
            self.isAlarmMuted = 1
            self.silenceBtn.background_normal='alarm-mute.png'

    def setDisplayBrightness(self, brightness):
        try:
            if (os.path.exists(backlight_path) and isRaspberryPi()):
                with open(backlight_path, 'w') as f:
                    f.write(str(brightness))
                    f.close()
            else:
                print(f"Failed to set backlight, path does not exist, or hw is not Pi.")

        except IOError as e:
            print(f"Failed to set backlight: {e}")

    def modbusCommsTask(self, instance):
        while True:
            try:
                self.isModbusCommsInProgress = 1
                #RuhanvdB -> Open serial port, talk to device, if detected.
                if (isModbusDetected):
                    modbusRTUClient.connect()
                else:
                    #Skip the Modbus part!
                    self.isModbusCommsInProgress = 0
                    self.isModbusCommsOK = 0
                    self.LogInformation(f"Modbus adapter not found! - {time.strftime('%Y-%m-%d %H:%M:%S')}")
                    self.InsertUpdateAlarm(0, "Modbus adapter not found!", time.strftime("%Y-%m-%d %H:%M:%S"))
                    return

                registerCount = 3 # Total count of registers to read.
                registerOffset = 33133 # Battery voltage
                rr = modbusRTUClient.read_input_registers(address=registerOffset, count=registerCount, slave=self.modbusSlaveAddr)

                if (rr.isError()):
                    self.isModbusCommsOK = 0
                    self.InsertUpdateAlarm(2, "Modbus Comms Error", time.strftime("%Y-%m-%d %H:%M:%S"))
                else:
                    if (len(rr.registers) == 3):
                        self.batteryVoltage = (float(rr.registers[0] / 10))
                        if (int(rr.registers[2]) == 0):
                            #This means that the inverter is charging the battery!
                            self.batteryChgDchgKW = f"{float(float(float(rr.registers[1] / 10) * self.batteryVoltage) / 1000):.3f}"
                        else:
                            #Value is 1 or more, meaning that we discharge the battery.
                            self.batteryChgDchgKW = f"{float( -1 * float(float(float(rr.registers[1] / 10) * self.batteryVoltage) / 1000)):.3f}"

                    #Read BMS SoC connected to CAN-Bus.
                    registerCount = 1 # Total count of registers to read.
                    registerOffset = 33139 # Battery SoC reported from the BMS
                    rr = modbusRTUClient.read_input_registers(address=registerOffset, count=registerCount, slave=self.modbusSlaveAddr)
                    if (rr.isError()):
                        self.isModbusCommsOK = 0
                        self.InsertUpdateAlarm(2, "Modbus Comms Error (BMS_SoC)", time.strftime("%Y-%m-%d %H:%M:%S"))
                    else:
                        if (len(rr.registers) == 1):
                            self.batterySoC = (rr.registers[0])

                    registerCount = 2 # Total count of registers to read.
                    registerOffset = 33079 # System power and others.
                    rr = modbusRTUClient.read_input_registers(address=registerOffset, count=registerCount, slave=self.modbusSlaveAddr)
                    if (rr.isError()):
                        self.isModbusCommsOK = 0
                        self.InsertUpdateAlarm(2, "Modbus Comms Error (Syspower)", time.strftime("%Y-%m-%d %H:%M:%S"))
                    else:
                        if (len(rr.registers) == 2):
                            highRegActivePower = rr.registers[0]
                            lowRegActivePower = rr.registers[1]
                            activePower = float( (highRegActivePower << 16) + lowRegActivePower / 1000)
                            self.houseKW = f"{activePower:.3f}"


                    registerCount = 1 # Total count of registers to read.
                    registerOffset = 33179 # Total energy used today
                    rr = modbusRTUClient.read_input_registers(address=registerOffset, count=registerCount, slave=self.modbusSlaveAddr)
                    if (rr.isError()):
                        self.isModbusCommsOK = 0
                        self.InsertUpdateAlarm(2, "Modbus Comms Error (EnergyUsed)", time.strftime("%Y-%m-%d %H:%M:%S"))
                    else:
                        if (len(rr.registers) == 1):
                            unitsUsed = float(rr.registers[0] / 10 )
                            self.houseUnitsUsed = f"{unitsUsed:.1f}"


                    registerCount = 2 # Total count of registers to read.
                    registerOffset = 33057 # Solar power
                    rr = modbusRTUClient.read_input_registers(address=registerOffset, count=registerCount, slave=self.modbusSlaveAddr)
                    if (rr.isError()):
                        self.isModbusCommsOK = 0
                        self.InsertUpdateAlarm(2, "Modbus Comms Error (EnergyUsed)", time.strftime("%Y-%m-%d %H:%M:%S"))
                    else:
                        if (len(rr.registers) == 2):
                            highRegSolarPower = rr.registers[0]
                            lowRegSolarPower = rr.registers[1]
                            solarPower = float( (highRegSolarPower << 16) + lowRegSolarPower / 1000)
                            self.solarKW = f"{solarPower:.3f}"

                    registerCount = 5 # Total count of registers to read.
                    registerOffset = 33163 # Today Battery charge units
                    rr = modbusRTUClient.read_input_registers(address=registerOffset, count=registerCount, slave=self.modbusSlaveAddr)
                    if (rr.isError()):
                        self.isModbusCommsOK = 0
                        self.InsertUpdateAlarm(2, "Modbus Comms Error (BatteryChgUnits)", time.strftime("%Y-%m-%d %H:%M:%S"))
                    else:
                        if (len(rr.registers) == 5):
                            self.batteryUnitsCharged = float(rr.registers[0] / 10)
                            self.batteryUnitsDischarged = float(rr.registers[4] / 10)

                    registerCount = 1 # Total count of registers to read.
                    registerOffset = 33035 # Today Battery charge units
                    rr = modbusRTUClient.read_input_registers(address=registerOffset, count=registerCount, slave=self.modbusSlaveAddr)
                    if (rr.isError()):
                        self.isModbusCommsOK = 0
                        self.InsertUpdateAlarm(2, "Modbus Comms Error (TotalEnergyGeneration)", time.strftime("%Y-%m-%d %H:%M:%S"))
                    else:
                        if (len(rr.registers) == 1):
                            solarUnitsGenerated = (float(rr.registers[0] / 10))
                            self.solarUnits = f"{solarUnitsGenerated:.1f}"

                    self.RemoveAlarm(1)
                    self.RemoveAlarm(2)
                    self.isModbusCommsOK = 1


                modbusRTUClient.close()
                self.isModbusCommsInProgress = 0
                self.commsFailCount = 0

            except Exception as ex:
                exception_message = str(ex)
                self.LogInformation(f"{exception_message} - {time.strftime('%Y-%m-%d %H:%M:%S')}")
                self.isModbusCommsInProgress = 0
                self.isModbusCommsOK = 0
                self.commsFailCount += 1

            if (self.commsFailCount > 5):

                try:
                    print("App quirk #1 - Check")
                    self.get_uptime()
                    if (self.sysUptime < 120):
                        print("App quirk #1, serial port does not work on first boot, restarting app.")
                        app = App.get_running_app()
                        app.stop()
                except Exception as ex:
                    print(str(ex))

            time.sleep(5)

    def backlightTask(self, instance):
        #Setup backlight stuff here.
        if (isRaspberryPi()):
            if (os.path.exists(evdevEventPath)):
                try:
                    device = InputDevice(evdevEventPath)
                    lastInputEventTime = time.time()
                    current_brightness = 60
                    dim_brightness = 16
                    bright_brightness = 60

                    self.setDisplayBrightness(bright_brightness)

                    while True:
                        try:
                            # Wait for input event
                            r, _, _ = select([device], [], [], 1)
                            if r:
                                for event in device.read():
                                    if event.type == ecodes.EV_ABS:
                                        # Update last touch time
                                        lastInputEventTime = time.time()
                                        if (current_brightness != bright_brightness):
                                            current_brightness = bright_brightness
                                            self.setDisplayBrightness(current_brightness)
                                        break

                            current_time = time.time()
                            if (current_time - lastInputEventTime > 60):
                                if (current_brightness != dim_brightness):
                                    current_brightness = dim_brightness
                                    self.setDisplayBrightness(current_brightness)

                                lastInputEventTime = current_time  # Reset timer after dimming
                            time.sleep(0.2)
                        except Exception as ex:
                            print(str(ex))
                except Exception as ex:
                    self.LogInformation(f"{str(ex)} - {time.strftime('%Y-%m-%d %H:%M:%S')}")
                    print(str(ex))
            else:
                self.LogInformation(f"Could not setup touch event for screen-dimming - {time.strftime('%Y-%m-%d %H:%M:%S')}")
                self.InsertUpdateAlarm(1, "Could not setup touch event for screen-dimming", time.strftime("%Y-%m-%d %H:%M:%S"))
        else:
            print(f"Could not setup screen dimming, hardware is not Raspberry Pi - {time.strftime('%Y-%m-%d %H:%M:%S')}")
            self.LogInformation(f"Could not setup screen dimming, hardware is not Raspberry Pi - {time.strftime('%Y-%m-%d %H:%M:%S')}")
            self.InsertUpdateAlarm(1, "Could not setup screen dimming, hardware is not Raspberry Pi", time.strftime("%Y-%m-%d %H:%M:%S"))
            return

    def inverterCommsThreadCreate(self, instance):
        thread = threading.Thread(target=self.modbusCommsTask, args=(self,))
        thread.daemon = True
        thread.start()

    def displayBrightnessThreadCreate(self, instance):
        thread = threading.Thread(target=self.backlightTask, args=(self,))
        thread.daemon = True
        thread.start()

    def inverterCommsOKIcon(self, instance):
        self.iconInverter.source = 'inverter-green.png'

    def inverterCommsInProgressIcon(self, instance):
        self.iconInverter.source = 'inverter-blue.png'

    def inverterCommsFailedIcon(self, instance):
        self.iconInverter.source = 'inverter-red.png'

    def inverterInAlarmIcon(self, instance):
        self.iconInverter.source='inverter-yellow.png'

    def UpdateInverterStats(self, instance):
        if (cpuTempAccessible):
            cpuTemp = float(float(open('/sys/class/thermal/thermal_zone0/temp').read().strip()) / 1000)
            self.labelCPUTemp.text = f"{cpuTemp:.2f} °C"

        self.labelBatteryV.text = f"{self.batteryVoltage} V"
        self.labelBatterySoC.text = f"{self.batterySoC} %"
        self.labelBatteryWatts.text = f"{self.batteryChgDchgKW} kW"
        self.labelHousekwhUsed.text = f"{self.houseUnitsUsed} kWh"
        self.labelHouseWatts.text = f"{self.houseKW} kW"
        self.labelSolarWatts.text = f"{self.solarKW} kW"
        self.labelSolarUnits.text = f"{self.solarUnits} kWh"
        try:
            kw = float(self.batteryChgDchgKW)
            soc = float(self.batterySoC)
            cap = self.BATTERY_CAPACITY
            if kw > 0.05:
                ttf_h = ((100 - soc) / 100 * cap) / kw
                self.labelBatTimeFull.text = f"F: {int(ttf_h)}h {int((ttf_h % 1)*60):02d}m"
                self.labelBatTimeEmpty.text = "Empty: --"
            elif kw < -0.05:
                usable_kwh = max(0.0, (soc - 20) / 100 * cap)
                self.labelBatTimeFull.text = "Full: --"
                if usable_kwh > 0:
                    tte_h = usable_kwh / abs(kw)
                    self.labelBatTimeEmpty.text = f"E: {int(tte_h)}h {int((tte_h % 1)*60):02d}m"
                else:
                    self.labelBatTimeEmpty.text = "E: --"
            else:
                self.labelBatTimeFull.text = "Full: --"
                self.labelBatTimeEmpty.text = "Empty: --"
        except Exception:
            self.labelBatTimeFull.text = "Full: --"
            self.labelBatTimeEmpty.text = "Empty: --"

    def InsertUpdateAlarm(self, aType: str, aMessage: str, aTime:str):
        try:
            alarmFound = False
            for i in range(0, len(self.alarms)):
                if (self.alarms[i].alarmType == aType):
                    alarmFound = True
                    self.alarms[i].alarmMessage = aMessage
                    self.alarms[i].alarmTime = aTime
                    break

            if not alarmFound:
                alarmInsert = SolisAlarm(aType, aMessage, aTime)
                self.alarms.append(alarmInsert)

        except Exception as ex:
            try:
                self.InsertUpdateAlarm("99", str(ex), time.strftime("%Y-%m-%d %H:%M:%S"))
            except Exception as exc:
                self.LogInformation(f"Error inserting data: {str(ex)} - {str(exc)} - {time.strftime('%Y-%m-%d %H:%M:%S')}")
                print(f"Error inserting {str(ex)} exception: {str(exc)}")

    def clearAllAlarms(self, x):
        try:
            self.alarms.clear()
            self.LogInformation(f"Alarms cleared at: {time.strftime('%Y-%m-%d %H:%M:%S')}")
            if (not isModbusDetected):
                self.InsertUpdateAlarm(0, "Modbus adapter not found!", time.strftime("%Y-%m-%d %H:%M:%S"))

        except Exception as ex:
            self.LogInformation(f"Error clearing all alarms: {str(ex)} - {time.strftime('%Y-%m-%d %H:%M:%S')}")

    def RemoveAlarm(self, alarmID: str):
        try:
            alarmIdxToDelete = -1
            for i in range(0, len(self.alarms)):
                if (self.alarms[i].alarmType == alarmID):
                    alarmIdxToDelete = i
                    break

            if (alarmIdxToDelete > -1):
                self.alarms.pop(alarmIdxToDelete)
        except Exception as ex:
            self.LogInformation(f"Error removing alarm entry: {str(ex)} - {time.strftime('%Y-%m-%d %H:%M:%S')}")

    def updateSolisAlarmListView(self, x):
        try:
            alarmTabContent = GridLayout(cols=1, rows=len(self.alarms))
            for alarmItem in self.alarms:
                alarmTabContent.add_widget(Label(text=alarmItem.alarmMessage, font_size=26))

            self.alarmsTab.content = alarmTabContent
        except Exception as ex:
            print("Error updating AlarmList "+str(ex))

    def updateLogs(self, x):
        try:
            loggerContent = GridLayout(cols=1)
            ti = ""
            for logItem in self.logItems:
                ti += f"{logItem}\r\n"
            loggerRST = RstDocument(text=ti)

            loggerContent.add_widget(loggerRST)
            self.loggerTab.content = loggerContent
        except Exception as ex:
            print(f"Error updating Logger list {str(ex)}")

    def ProcessGridFaultAlarmMessage(self, value: int):
        pass

    def LogInformation(self, message):
        if (len(self.logItems) > 15):
            self.logItems.pop(0)

        self.logItems.append(message)

    def mainAppGUI(self):

        self.alarms = []
        self.logItems = []

        self.modbusSlaveAddr = 1
        self.isAlarmMuted = 0
        self.isModbusCommsOK = 0
        self.isModbusCommsInProgress = 0
        self.root = FloatLayout()

        tabbedPanel = TabbedPanel()
        tabbedPanel.do_default_tab = False
        tabbedPanel.tab_pos = 'top_mid'
        tabbedPanel.tab_height = '50dp'
        tabbedPanel.tab_width = '110dp'

        tab_font_size=18

        # Create TabbedPanelItems for each page
        mainTab = TabbedPanelItem(text='Main', font_size=tab_font_size)
        self.alarmsTab = TabbedPanelItem(text='Alarms', font_size=tab_font_size)
        self.loggerTab = TabbedPanelItem(text='Logs', font_size=tab_font_size)
        advancedTab = TabbedPanelItem(text='Advanced', font_size=tab_font_size)

        boxOrBtnSize = 140
        mainTabFontSize = 26

        # Add widgets.
        #Battery and house info layout.
        mainTabInfoLayout = BoxLayout(orientation='horizontal', spacing=5, size_hint=(None, None), width=boxOrBtnSize * 5 + 10)

        #Solar panel info layout
        mainTabInfoSolarLayout = BoxLayout(orientation='horizontal', spacing=5, size_hint=(None, None), width=boxOrBtnSize * 5 + 10)

        #BorderedBox layout for all the info boxes.
        mainTabBorderedBoxLayout = BorderedBoxLayout(orientation='vertical', spacing=70, size_hint=(None,None), width=150 * 5 + 10, height=350, padding=[20, 10, 10, 20])

        #Anchor layout for all the infoboxes to be centered on the screen
        mainTabInfoAnchorLayout = AnchorLayout(anchor_x='center', anchor_y='center')

        #Solar info box
        mainTabSolarInfo = BorderedBoxLayout(orientation='vertical', size_hint=(None,None), width=boxOrBtnSize, height=boxOrBtnSize)
        iconSolar = Image(source='solar.png',size_hint=(None,None), size=(50, 50), pos_hint={'center_x': 0.5})
        self.labelSolarUnits = Label(size_hint=(None,None), font_size=mainTabFontSize, text="0.0 kWh", height=30, pos_hint={'center_x': 0.5})
        self.labelSolarBlankTwo = Label(size_hint=(None,None), font_size=mainTabFontSize, text="", height=30, pos_hint={'center_x': 0.5})
        self.labelSolarWatts = Label(size_hint=(None,None), font_size=mainTabFontSize, text="0.000 kW", height=30, pos_hint={'center_x': 0.5})
        mainTabSolarInfo.add_widget(iconSolar)
        mainTabSolarInfo.add_widget(self.labelSolarUnits)
        mainTabSolarInfo.add_widget(self.labelSolarWatts)
        mainTabSolarInfo.add_widget(self.labelSolarBlankTwo)

        mainTabSystemInfoBlank = BoxLayout(orientation='vertical', size_hint=(None,None), width=boxOrBtnSize, height=boxOrBtnSize)

        mainTabSysInfo = BorderedBoxLayout(orientation='vertical', size_hint=(None,None), width=boxOrBtnSize, height=boxOrBtnSize)
        iconComputer = Image(source='computer.png',size_hint=(None,None), size=(50, 50), pos_hint={'center_x': 0.5})
        self.labelCPUTemp = Label(size_hint=(None,None), font_size=mainTabFontSize, text="--°C", height=30, pos_hint={'center_x': 0.5})
        self.labelSysBlank = Label(size_hint=(None,None), font_size=mainTabFontSize, text="", height=30, pos_hint={'center_x': 0.5})
        self.labelSysBlankTwo = Label(size_hint=(None,None), font_size=mainTabFontSize, text="", height=30, pos_hint={'center_x': 0.5})
        mainTabSysInfo.add_widget(iconComputer)
        mainTabSysInfo.add_widget(self.labelSysBlank)
        mainTabSysInfo.add_widget(self.labelCPUTemp)
        mainTabSysInfo.add_widget(self.labelSysBlankTwo)

        #Battery info box
        mainTabBatteryInfo = BorderedBoxLayout(orientation='vertical', size_hint=(None,None), width=boxOrBtnSize, height=boxOrBtnSize)
        iconBattery = Image(source='battery.png',size_hint=(None,None), size=(50, 50), pos_hint={'center_x': 0.5})
        self.labelBatteryV = Label(size_hint=(None,None), font_size=mainTabFontSize, text="--.- V", height=30, pos_hint={'center_x': 0.5})
        self.labelBatterySoC = Label(size_hint=(None,None), font_size=mainTabFontSize, text="-- %", height=30, pos_hint={'center_x': 0.5})
        self.labelBatteryWatts = Label(size_hint=(None,None), font_size=mainTabFontSize, text="-.--- kW", height=30, pos_hint={'center_x': 0.5})

        mainTabBatteryInfo.add_widget(iconBattery)
        mainTabBatteryInfo.add_widget(self.labelBatteryV)
        mainTabBatteryInfo.add_widget(self.labelBatteryWatts)
        mainTabBatteryInfo.add_widget(self.labelBatterySoC)

        #Blank slot
        mainTabBatteryBlank = BoxLayout(orientation='vertical', size_hint=(None,None), width=boxOrBtnSize, height=boxOrBtnSize)

        #TODO some INFO on inverter
        mainTabSystemInfo = BorderedBoxLayout(orientation='vertical', size_hint=(None,None), width=boxOrBtnSize, height=boxOrBtnSize)
        self.iconInverter = Image(source='inverter-yellow.png',size_hint=(None,None), size=(50, 50), pos_hint={'center_x': 0.5})
        self.labelInverterAlarms = Label(size_hint=(None,None), font_size=mainTabFontSize, text="ALM: N/A", height=30, pos_hint={'center_x': 0.5})
        self.labelInverterComms = Label(size_hint=(None,None), font_size=mainTabFontSize, text="COM-STRT", height=30, pos_hint={'center_x': 0.5})
        self.labelInverterFill = Label(size_hint=(None,None), font_size=mainTabFontSize, text="", height=30, pos_hint={'center_x': 0.5})

        mainTabSystemInfo.add_widget(self.iconInverter)
        mainTabSystemInfo.add_widget(self.labelInverterAlarms)
        mainTabSystemInfo.add_widget(self.labelInverterComms)
        mainTabSystemInfo.add_widget(self.labelInverterFill)

        # House info...
        mainTabHouseInfo = BorderedBoxLayout(orientation='vertical', size_hint=(None,None), width=boxOrBtnSize, height=boxOrBtnSize)
        iconHouse = Image(source='house.png',size_hint=(None,None), size=(50, 50), pos_hint={'center_x': 0.5,'center_y': 0.1})
        self.labelHousekwhUsed = Label(size_hint=(None,None), font_size=mainTabFontSize, text="-.- kWh", height=30, pos_hint={'center_x': 0.5})
        self.labelHouseWatts = Label(size_hint=(None,None), font_size=mainTabFontSize, text="-.--- kW", height=30, pos_hint={'center_x': 0.5})
        self.labelHouseVolts = Label(size_hint=(None,None), font_size=mainTabFontSize, text="", height=30, pos_hint={'center_x': 0.5})

        mainTabHouseInfo.add_widget(iconHouse)
        mainTabHouseInfo.add_widget(self.labelHousekwhUsed)
        mainTabHouseInfo.add_widget(self.labelHouseWatts)
        mainTabHouseInfo.add_widget(self.labelHouseVolts)

        mainTabInfoLayout.add_widget(mainTabBatteryInfo)
        mainTabInfoLayout.add_widget(mainTabBatteryBlank)
        mainTabInfoLayout.add_widget(mainTabSystemInfo)
        mainTabInfoLayout.add_widget(BoxLayout(size_hint=(None,None), width=boxOrBtnSize, height=boxOrBtnSize))
        mainTabInfoLayout.add_widget(mainTabHouseInfo)

        mainTabBatTimeInfo = BorderedBoxLayout(orientation='vertical', size_hint=(None,None), width=boxOrBtnSize, height=boxOrBtnSize)
        labelBatTimeTitle = Label(size_hint=(None,None), font_size=mainTabFontSize, text="Batt Time", height=50, pos_hint={'center_x': 0.5})
        self.labelBatTimeFull = Label(size_hint=(None,None), font_size=24, text="Full: --", height=30, pos_hint={'center_x': 0.5})
        self.labelBatTimeEmpty = Label(size_hint=(None,None), font_size=24, text="Empty: --", height=30, pos_hint={'center_x': 0.5})
        labelBatTimeBlank = Label(size_hint=(None,None), font_size=mainTabFontSize, text="", height=30, pos_hint={'center_x': 0.5})
        mainTabBatTimeInfo.add_widget(labelBatTimeTitle)
        mainTabBatTimeInfo.add_widget(self.labelBatTimeFull)
        mainTabBatTimeInfo.add_widget(self.labelBatTimeEmpty)
        mainTabBatTimeInfo.add_widget(labelBatTimeBlank)

        mainTabInfoSolarLayout.add_widget(mainTabBatTimeInfo)                                                          # above battery
        mainTabInfoSolarLayout.add_widget(BoxLayout(size_hint=(None,None), width=boxOrBtnSize, height=boxOrBtnSize))  # above blank
        mainTabInfoSolarLayout.add_widget(mainTabSolarInfo)                                                           # above inverter (centre)
        mainTabInfoSolarLayout.add_widget(BoxLayout(size_hint=(None,None), width=boxOrBtnSize, height=boxOrBtnSize))  # above blank
        mainTabInfoSolarLayout.add_widget(BoxLayout(size_hint=(None,None), width=boxOrBtnSize, height=boxOrBtnSize))  # above house (right, blank)

        mainTabBorderedBoxLayout.add_widget(mainTabInfoSolarLayout)
        mainTabBorderedBoxLayout.add_widget(mainTabInfoLayout)

        mainTabInfoAnchorLayout.add_widget(mainTabBorderedBoxLayout)
        mainTab.content = mainTabInfoAnchorLayout

        alarmsTab_content = GridLayout(cols=1)
        alarmsTab_content.add_widget(Label(text='No Alarms active', font_size=mainTabFontSize))
        self.alarmsTab.content = alarmsTab_content

        logger_content = GridLayout(cols=1)
        loggerRST = RstDocument(text="")
        logger_content.add_widget(loggerRST)
        self.loggerTab.content = logger_content

        advancedTabBoxLayout = BoxLayout(orientation='horizontal', spacing=5, size_hint=(None, None), width=boxOrBtnSize * 3 + 10)
        advancedTabAnchorLayout = AnchorLayout(anchor_x='center', anchor_y='center')

        self.exitBtnAdvanced = Button(text='  Restart\nSolisView', size_hint=(None, None), size=(boxOrBtnSize, boxOrBtnSize), font_size=mainTabFontSize)
        self.exitBtnAdvanced.bind(on_release=self.exit_app)

        self.rebootBtnAdvanced = Button(text='Reboot\nsystem', size_hint=(None, None), size=(boxOrBtnSize, boxOrBtnSize), font_size=mainTabFontSize)
        self.rebootBtnAdvanced.bind(on_press=self.reboot_confirm)

        self.clearAlarmsBtnAdvanced = Button(text='Clear all\nalarms', size_hint=(None, None), size=(boxOrBtnSize, boxOrBtnSize), font_size=mainTabFontSize)
        self.clearAlarmsBtnAdvanced.bind(on_press=self.clearAlarms_confirm)

        advancedTabBoxLayout.add_widget(self.exitBtnAdvanced)
        advancedTabBoxLayout.add_widget(self.rebootBtnAdvanced)
        advancedTabBoxLayout.add_widget(self.clearAlarmsBtnAdvanced)

        advancedTabAnchorLayout.add_widget(advancedTabBoxLayout)
        advancedTab.content = advancedTabAnchorLayout

        # Add TabbedPanelItems to TabbedPanel
        tabbedPanel.add_widget(mainTab)
        # tabbedPanel.add_widget(self.alarmsTab)
        # tabbedPanel.add_widget(self.loggerTab)
        tabbedPanel.add_widget(advancedTab)

        tabbedPanel.set_def_tab(mainTab)

        self.root.add_widget(tabbedPanel)

        #UI Silence button
        self.silenceBtn = Button(background_normal='alarm-normal.png', size_hint=(None, None), size=(52, 52))
        self.silenceBtn.bind(on_release=self.updateMuteBtn)

        systemStatusAnchorLayout = AnchorLayout(anchor_x='right', anchor_y='top', padding = [0, 2, 2, 0])
        systemStatusAnchorLayout.add_widget(self.silenceBtn)
        self.root.add_widget(systemStatusAnchorLayout)

        # Create the time label and add it to an AnchorLayout
        self.systemTime = Label(size_hint=(None,None), font_size=26, text="--:--:--")
        time_label_anchor = AnchorLayout(anchor_x='left', anchor_y='top', padding=[40, -23, 0, 0])
        time_label_anchor.add_widget(self.systemTime)
        self.root.add_widget(time_label_anchor)

        Clock.schedule_interval(self.update_system_time, 1)
        Clock.schedule_interval(self.update_inverter_icon_text, 0.5)
        # Clock.schedule_interval(self.updateSolisAlarmListView, 1)
        # Clock.schedule_interval(self.updateLogs, 15)
        Clock.schedule_interval(self.UpdateInverterStats, 5)
        Clock.schedule_interval(self.ClearMutedAlarm, 300)

        self.inverterCommsThreadCreate(self)
        self.displayBrightnessThreadCreate(self)

        self.LogInformation(f"SolisView app start at {time.strftime('%Y-%m-%d %H:%M:%S')}")
        self.LogInformation(f"CPU arch: {cpuArch}")
        return self.root

if __name__ == '__main__':
    app = mainApp()
    try:
        app.run()
    except KeyboardInterrupt:
        print("Application interrupted by user. Exiting gracefully...")
        app.stop()
