package it.marklviii.stanza;

public final class HomeAssistantHostTest {
    public static void main(String[] args) {
        for(String host:new String[]{"10.0.0.2","172.16.1.2","172.31.255.254","192.168.1.10"})
            if(!HomeAssistant.isPrivateLanHost(host))throw new AssertionError(host);
        for(String host:new String[]{"localhost","8.8.8.8","172.15.0.1","172.32.0.1",
            "192.169.1.1","192.168.001.1","10.0.0.1.example"})
            if(HomeAssistant.isPrivateLanHost(host))throw new AssertionError(host);
        System.out.println("Indirizzi LAN privati convalidati");
    }
}
