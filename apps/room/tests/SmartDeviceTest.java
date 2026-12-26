package it.marklviii.stanza;

import org.json.JSONObject;

public final class SmartDeviceTest {
    public static void main(String[] args) throws Exception {
        SmartDevice original = new SmartDevice(
            "lamp", "Luce", "192.168.1.20", 80, "/on", "/off", "http", "light.salone"
        );
        SmartDevice roundTrip = SmartDevice.fromJson(original.toJson());
        if (!"light.salone".equals(roundTrip.haEntity)) {
            throw new AssertionError("Home Assistant entity was not persisted");
        }

        JSONObject legacy = new JSONObject()
            .put("id", "old")
            .put("name", "Lampada")
            .put("host", "192.168.1.21")
            .put("port", 80)
            .put("pathOn", "/on")
            .put("pathOff", "/off")
            .put("type", "http");
        SmartDevice oldDevice = SmartDevice.fromJson(legacy);
        if (!oldDevice.haEntity.isEmpty()) {
            throw new AssertionError("Legacy devices should have no HA entity");
        }
    }
}
