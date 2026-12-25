import { Agent } from "node:http";

// Every forwarded /api call gets a connection of its own.
//
// Since version 16, Next.js keeps its connections to the backend open and uses
// them again, with no setting to turn that off. When the backend closes an idle
// one just as a call goes out on it (uvicorn does after 5 seconds), the call
// fails and the browser gets a 500. Not keeping them is how Next.js 14 worked.
//
// https.Agent inherits this. The web server makes no other outgoing http calls.
// Tested by e2e/forwarding.mjs.
Agent.prototype.keepSocketAlive = () => false;
