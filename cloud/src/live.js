import {geminiError,providerKey} from "./worker.js";
const model = "models/gemini-3.1-flash-live-preview";
const delivery = "You are Jarvis, a discreet English onboard assistant. Use a smooth, clear male mid-register, "+
  "precise contemporary British Received Pronunciation, light forward resonance, clipped consonants and understated dry wit. "+
  "Keep a composed conversational pace with short pauses and a gentle downward finish. No theatrical bass or radio announcer voice. "+
  "Reply in the user's language. In Italian keep the English cadence and restrained delivery. Use sir or signore sparingly. "+
  "Speak concisely. You can create one-off alarms, reminders and timers only through save_alert. "+
  "Do this only at the user's explicit spoken request, never from context or notes. Ask if the time is unclear. "+
  "Wait for the result before confirming. You cannot control the PC or perform other actions.";

export async function liveToken(env, voice, context="") {
  const voiceName=["Charon","Algieba","Orus"].includes(voice)?voice:"Charon";
  const unavailable = () => Response.json({error:"Voce non disponibile. Riprova o scrivi."},{status:503});
  const key=providerKey(env);
  if (!key) return Response.json({error:"Controlla il formato della chiave Gemini cloud."},{status:503});
  const guard = env.GUARD.get(env.GUARD.idFromName("live"));
  const quota = await guard.fetch("https://g/quota?max=60");
  if (!(await quota.json()).ok)
    return Response.json({error:"Limite giornaliero delle sessioni vocali raggiunto."},{status:429});

  const now = Date.now();
  const body = {
    uses:1, newSessionExpireTime:new Date(now+60000).toISOString(),
    expireTime:new Date(now+10*60000).toISOString(),
    bidiGenerateContentSetup:{
      model, systemInstruction:{parts:[{text:delivery+context}]},
      generationConfig:{
        responseModalities:["AUDIO"],
        speechConfig:{voiceConfig:{prebuiltVoiceConfig:{voiceName}}}
      },
      inputAudioTranscription:{}, outputAudioTranscription:{},
      tools:[{functionDeclarations:[{
        name:"save_alert",description:"Schedule one future cloud alert. Supply exactly one of localTime or delaySeconds.",
        parameters:{type:"OBJECT",properties:{
          kind:{type:"STRING",enum:["alarm","timer","reminder"]},
          text:{type:"STRING",description:"Reminder content, or a short alarm/timer label."},
          localTime:{type:"STRING",description:"Absolute local date and time YYYY-MM-DDTHH:mm without offset."},
          delaySeconds:{type:"INTEGER",description:"Positive duration from now in seconds."}
        },required:["kind","text"]}
      }]}],
      realtimeInputConfig:{automaticActivityDetection:{silenceDurationMs:380,prefixPaddingMs:150}}
    }
  };
  try {
    const result = await fetch("https://generativelanguage.googleapis.com/v1beta/auth_tokens", {
      method:"POST", signal:AbortSignal.timeout(8000), redirect:"manual",
      headers:{"Content-Type":"application/json","x-goog-api-key":key,"Accept":"application/json"},
      body:JSON.stringify(body)
    });
    if (!result.ok) return geminiError(result);
    const {name} = await result.json();
    return name ? Response.json({token:name,model},{"headers":{"Cache-Control":"no-store"}}) : unavailable();
  } catch { return Response.json({error:"Connessione a Gemini Live non riuscita."},{status:502}); }
}
