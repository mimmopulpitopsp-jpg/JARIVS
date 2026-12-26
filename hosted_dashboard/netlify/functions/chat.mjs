import { createClient } from "@supabase/supabase-js";

const MAX_MESSAGE_CHARS = 4000;
const HISTORY_LIMIT = 20;

function json(statusCode, body) {
  return new Response(JSON.stringify(body), {
    status: statusCode,
    headers: { "content-type": "application/json; charset=utf-8" },
  });
}

export default async (request) => {
  if (request.method !== "POST") return json(405, { error: "Method not allowed." });

  const url = process.env.SUPABASE_URL;
  const anonKey = process.env.SUPABASE_ANON_KEY;
  const serviceKey = process.env.SUPABASE_SERVICE_ROLE_KEY;
  const geminiKey = process.env.GEMINI_API_KEY;
  const model = process.env.GEMINI_MODEL || "gemini-3.5-flash-lite";
  if (!url || !anonKey || !serviceKey || !geminiKey) {
    return json(503, { error: "Chat service is not configured." });
  }

  const token = (request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
  const publicClient = createClient(url, anonKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
  const { data: userData, error: authError } = await publicClient.auth.getUser(token);
  if (authError || !userData.user) return json(401, { error: "Sign in again." });

  let body;
  try {
    body = await request.json();
  } catch {
    return json(400, { error: "Invalid request body." });
  }
  if (!body || typeof body !== "object" || Array.isArray(body)) {
    return json(400, { error: "Invalid request body." });
  }
  const conversationId = typeof body.conversationId === "string"
    ? body.conversationId
    : "";
  const text = typeof body.text === "string" ? body.text.trim() : "";
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(conversationId)) {
    return json(400, { error: "Invalid conversation." });
  }
  if (!text || text.length > MAX_MESSAGE_CHARS) {
    return json(400, { error: `Message must be 1-${MAX_MESSAGE_CHARS} characters.` });
  }

  const db = createClient(url, serviceKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
  const { data: conversation, error: conversationError } = await db
    .from("conversations")
    .select("id")
    .eq("id", conversationId)
    .eq("owner_id", userData.user.id)
    .maybeSingle();
  if (conversationError) return json(503, { error: "Could not verify conversation." });
  if (!conversation) return json(404, { error: "Conversation not found." });

  const { error: saveUserError } = await db.from("messages").insert({
    conversation_id: conversationId,
    owner_id: userData.user.id,
    role: "user",
    content: text,
  });
  if (saveUserError) return json(503, { error: "Could not save your message." });

  const { data: history, error: historyError } = await db
    .from("messages")
    .select("role, content")
    .eq("conversation_id", conversationId)
    .eq("owner_id", userData.user.id)
    .order("created_at", { ascending: false })
    .limit(HISTORY_LIMIT);
  if (historyError) return json(503, { error: "Could not load conversation." });

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 25000);
  let response;
  try {
    response = await fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:generateContent`,
      {
        method: "POST",
        headers: {
          "content-type": "application/json",
          "x-goog-api-key": geminiKey,
        },
        signal: controller.signal,
        body: JSON.stringify({
          systemInstruction: {
            parts: [{
              text: "You are JARVIS, a helpful assistant in a private hosted chat. Replies are text only. You have no access to the user's computer, files, microphone audio, or local JARVIS session, and you cannot execute actions. Never claim that you have controlled the PC. If asked to control it, explain that the hosted chat is separate and the owner must use the local QR remote control.",
            }],
          },
          contents: [...history].reverse().map((entry) => ({
            role: entry.role === "assistant" ? "model" : "user",
            parts: [{ text: entry.content }],
          })),
          generationConfig: { maxOutputTokens: 1200 },
        }),
      },
    );
  } catch {
    clearTimeout(timeout);
    return json(502, { error: "AI service could not be reached." });
  } finally {
    clearTimeout(timeout);
  }
  if (!response.ok) return json(502, { error: "AI service could not complete the reply." });

  let result;
  try {
    result = await response.json();
  } catch {
    return json(502, { error: "AI service returned an invalid response." });
  }
  const reply = (result.candidates?.[0]?.content?.parts || [])
    .map((part) => part.text || "")
    .join("")
    .trim();
  if (!reply) return json(502, { error: "AI service returned an empty reply." });

  const { error: saveReplyError } = await db.from("messages").insert({
    conversation_id: conversationId,
    owner_id: userData.user.id,
    role: "assistant",
    content: reply,
  });
  if (saveReplyError) return json(503, { error: "Reply was generated but could not be saved." });
  return json(200, { reply });
};
