"use strict";
const command=document.getElementById("cmd"),copy=document.getElementById("copy");
command.textContent='pkg update -y && pkg install -y python python-pip curl ca-certificates && '+
  'python -m pip install "websockets>=14,<18" && '+
  'curl --retry 3 -fsSLo ~/jarvis-wake.py.new https://jarvis-agenda-f94533b0.pulpitocosimoalessandro.workers.dev/wake_relay.py && '+
  'python -m py_compile ~/jarvis-wake.py.new && mv ~/jarvis-wake.py.new ~/jarvis-wake.py && '+
  'termux-wake-lock && python ~/jarvis-wake.py --boot';
copy.onclick=async()=>{
  try{await navigator.clipboard.writeText(command.textContent);copy.textContent="Copiato"}
  catch{copy.textContent="Seleziona il comando e copialo"}
};
