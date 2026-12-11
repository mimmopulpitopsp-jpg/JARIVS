import assert from "node:assert/strict";
import test from "node:test";
import invite from "../netlify/functions/admin-invite.mjs";
import chat from "../netlify/functions/chat.mjs";
import remoteCommand from "../netlify/functions/remote-command.mjs";
import agentPoll from "../netlify/functions/agent-poll.mjs";

test("hosted API functions reject methods other than their supported method", async () => {
  const request = new Request("https://portal.example.test/.netlify/functions/chat");

  assert.equal((await chat(request)).status, 405);
  assert.equal((await invite(request)).status, 405);
  assert.equal((await remoteCommand(request)).status, 405);
  const postRequest = new Request(request.url, { method: "POST" });
  assert.equal((await agentPoll(postRequest)).status, 405);
});

test("desktop agent polling requires its private shared secret", async () => {
  const previous = process.env.JARVIS_AGENT_SECRET;
  delete process.env.JARVIS_AGENT_SECRET;
  try {
    const response = await agentPoll(
      new Request("https://portal.example.test/.netlify/functions/agent-poll"),
    );
    assert.equal(response.status, 401);
  } finally {
    if (previous === undefined) delete process.env.JARVIS_AGENT_SECRET;
    else process.env.JARVIS_AGENT_SECRET = previous;
  }
});

test("admin remote command endpoint fails closed without backend configuration", async () => {
  const names = ["SUPABASE_URL", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY"];
  const previous = new Map(names.map((name) => [name, process.env[name]]));
  for (const name of names) delete process.env[name];
  try {
    const response = await remoteCommand(
      new Request("https://portal.example.test/.netlify/functions/remote-command", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ kind: "wake", payload: {} }),
      }),
    );
    assert.equal(response.status, 503);
  } finally {
    for (const [name, value] of previous) {
      if (value === undefined) delete process.env[name];
      else process.env[name] = value;
    }
  }
});

test("chat endpoint fails closed when server secrets are not configured", async () => {
  const envNames = [
    "SUPABASE_URL",
    "SUPABASE_ANON_KEY",
    "SUPABASE_SERVICE_ROLE_KEY",
    "GEMINI_API_KEY",
  ];
  const previous = new Map(envNames.map((name) => [name, process.env[name]]));
  for (const name of envNames) delete process.env[name];

  try {
    const request = new Request("https://portal.example.test/.netlify/functions/chat", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({}),
    });
    const response = await chat(request);
    assert.equal(response.status, 503);
    assert.match((await response.json()).error, /not configured/i);
  } finally {
    for (const [name, value] of previous) {
      if (value === undefined) delete process.env[name];
      else process.env[name] = value;
    }
  }
});
