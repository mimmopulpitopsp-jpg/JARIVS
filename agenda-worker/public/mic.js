// Downsample across render boundaries. One transferable 20 ms packet at 16 kHz.
class JarvisMic extends AudioWorkletProcessor {
  constructor(){
    super();
    this.packet=new Int16Array(320);
    this.phase=this.sum=this.length=this.index=0;
  }
  process(inputs){
    const channel=inputs[0]?.[0];
    if(!channel)return true;
    for(let i=0;i<channel.length;i++){
      this.sum+=channel[i];
      this.length++;
      this.phase+=16000;
      if(this.phase<sampleRate)continue;
      this.phase-=sampleRate;
      this.packet[this.index++]=Math.max(-32768,Math.min(32767,Math.round(this.sum*32768/this.length)));
      this.sum=this.length=0;
      if(this.index===320){
        this.port.postMessage(this.packet.buffer,[this.packet.buffer]);
        this.packet=new Int16Array(320);
        this.index=0;
      }
    }
    return true;
  }
}
registerProcessor("jarvis-mic",JarvisMic);
