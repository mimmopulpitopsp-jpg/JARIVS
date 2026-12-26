package it.marklviii.stanza;

public final class RoomCommandTest {
    public static void main(String[] args) {
        for(String q:new String[]{"metti la radio sul PC","computer apri le note",
                "riproduci il video sul pi ci","spegni Windows","mostra il desktop"})
            if(!RoomCommand.desktop(q))throw new AssertionError(q);
        for(String q:new String[]{"metti la radio","apri la ricetta","timer cinque minuti","computers"})
            if(RoomCommand.desktop(q))throw new AssertionError(q);
        if(!RoomCommand.powerOn("accendi il pc")||RoomCommand.powerOn("spegni il computer"))
            throw new AssertionError("Wake-on-LAN");
        byte[] pcm={0,0,0,1,0,-1,0,-128};
        float soft=RoomCommand.level(pcm,2,4);
        if(RoomCommand.level(pcm,0,2)!=0||soft<=0||soft>=1||RoomCommand.level(pcm,6,2)!=1)
            throw new AssertionError("PCM16");
        System.out.println("Comandi e livelli della voce verificati");
    }
}
