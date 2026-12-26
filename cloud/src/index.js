import {WorkerEntrypoint} from "cloudflare:workers";
import {chat} from "./worker.js";
import {liveToken} from "./live.js";
export {default, Room, Guard} from "./worker.js";

// Private service binding. The public Worker has no token endpoint.
export class Assistant extends WorkerEntrypoint {
  async reply(text, history, context, file=null) {
    return chat(new Request("https://assistant/chat", {
      method:"POST", body:JSON.stringify({text,history})
    }), this.env, context, file);
  }
  async live(voice, context) {
    return liveToken(this.env, voice, context);
  }
}
