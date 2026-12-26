import { json, requireMfaAdmin } from "../lib/admin-auth.mjs";

const isRecord = (value) => value && typeof value === "object" && !Array.isArray(value);

export function validPayload(kind, payload) {
  if (!isRecord(payload)) return false;
  if (kind === "assistant_message") {
    return typeof payload.text === "string"
      && payload.text.trim().length > 0
      && payload.text.length <= 1000;
  }
  if (kind === "screen_capture" || kind === "wake" || kind === "sleep") return true;
  if (kind === "pointer") {
    if (payload.action === "click") {
      return Number.isFinite(payload.x) && Number.isFinite(payload.y)
        && payload.x >= 0 && payload.x <= 1
        && payload.y >= 0 && payload.y <= 1;
    }
    if (payload.action === "move_relative") {
      return Number.isFinite(payload.dx) && Number.isFinite(payload.dy)
        && Math.abs(payload.dx) <= 2 && Math.abs(payload.dy) <= 2;
    }
    return payload.action === "left" || payload.action === "right";
  }
  if (kind === "volume") {
    return payload.action === "get"
      || payload.action === "mute"
      || payload.action === "unmute"
      || (payload.action === "set" && Number.isInteger(payload.level)
        && payload.level >= 0 && payload.level <= 100);
  }
  if (kind === "power") {
    return (payload.action === "shutdown" || payload.action === "restart")
      && payload.confirmed === true;
  }
  return false;
}

export default async (request) => {
  if (request.method !== "POST") return json(405, { error: "Method not allowed." });

  const auth = await requireMfaAdmin(request);
  if (auth.response) return auth.response;

  let body;
  try {
    body = await request.json();
  } catch {
    return json(400, { error: "Invalid request body." });
  }
  if (!isRecord(body) || !validPayload(body.kind, body.payload || {})) {
    return json(400, { error: "Unsupported remote command or invalid input." });
  }

  const { data, error } = await auth.adminClient
    .from("remote_commands")
    .insert({
      owner_id: auth.user.id,
      kind: body.kind,
      payload: body.payload || {},
    })
    .select("id")
    .single();
  if (error) return json(503, { error: "Could not queue remote command." });
  return json(202, { id: data.id, status: "pending" });
};
