#!/usr/bin/env node

import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import {
  CallToolRequestSchema,
  ListToolsRequestSchema,
} from "@modelcontextprotocol/sdk/types.js";
import { ProxyAgent } from "undici";

const SEARXNG_URL = process.env.SEARXNG_URL || "http://localhost:8080";
const JINA_READER_URL = "https://r.jina.ai";

// Build proxy dispatcher only for external requests
const proxyUrl = process.env.HTTPS_PROXY || process.env.https_proxy || "";
const proxyDispatcher = proxyUrl ? new ProxyAgent(proxyUrl) : undefined;

const server = new Server(
  { name: "web-tools", version: "1.0.0" },
  { capabilities: { tools: {} } }
);

server.setRequestHandler(ListToolsRequestSchema, async () => ({
  tools: [
    {
      name: "web_search_free",
      description:
        "Search the web using SearXNG. Returns a list of results with title, URL, and snippet.",
      inputSchema: {
        type: "object",
        properties: {
          query: {
            type: "string",
            description: "Search query",
          },
          categories: {
            type: "string",
            description:
              "Comma-separated categories: general, images, news, science, it, files, music, videos, social media (default: general)",
          },
          language: {
            type: "string",
            description: "Language code: en, zh, ja, etc. (default: auto)",
          },
          limit: {
            type: "number",
            description: "Max results to return (default: 10)",
          },
        },
        required: ["query"],
      },
    },
    {
      name: "web_reader_free",
      description:
        "Fetch and convert a web page to clean markdown using Jina Reader. Useful for reading article content.",
      inputSchema: {
        type: "object",
        properties: {
          url: {
            type: "string",
            description: "URL to fetch and convert to markdown",
          },
          return_format: {
            type: "string",
            enum: ["markdown", "text", "html"],
            description: "Output format (default: markdown)",
          },
          no_cache: {
            type: "boolean",
            description: "Bypass cache (default: false)",
          },
        },
        required: ["url"],
      },
    },
  ],
}));

server.setRequestHandler(CallToolRequestSchema, async (request) => {
  const { name, arguments: args } = request.params;

  if (name === "web_search_free") {
    const params = new URLSearchParams({
      q: args.query,
      format: "json",
    });
    if (args.categories) params.set("categories", args.categories);
    if (args.language) params.set("language", args.language);

    try {
      // SearXNG is localhost, no proxy needed
      const resp = await fetch(`${SEARXNG_URL}/search?${params}`);
      if (!resp.ok) {
        return {
          content: [{ type: "text", text: `SearXNG error: HTTP ${resp.status}` }],
          isError: true,
        };
      }
      const data = await resp.json();
      const results = (data.results || []).slice(0, args.limit || 10);
      const text = results
        .map(
          (r, i) =>
            `[${i + 1}] ${r.title}\n    URL: ${r.url}\n    ${r.content || ""}`
        )
        .join("\n\n");
      return {
        content: [
          { type: "text", text: text || "No results found." },
        ],
      };
    } catch (e) {
      return {
        content: [{ type: "text", text: `Search failed: ${e.message}` }],
        isError: true,
      };
    }
  }

  if (name === "web_reader_free") {
    const headers = { Accept: "text/plain" };
    if (args.return_format === "html") headers.Accept = "text/html";
    if (args.no_cache) headers["X-No-Cache"] = "true";

    try {
      const resp = await fetch(`${JINA_READER_URL}/${args.url}`, { headers, dispatcher: proxyDispatcher });
      if (!resp.ok) {
        return {
          content: [
            { type: "text", text: `Jina Reader error: HTTP ${resp.status}` },
          ],
          isError: true,
        };
      }
      const text = await resp.text();
      // Truncate to avoid overwhelming context
      const maxLen = 50000;
      const truncated =
        text.length > maxLen
          ? text.slice(0, maxLen) + "\n\n[... truncated]"
          : text;
      return {
        content: [{ type: "text", text: truncated }],
      };
    } catch (e) {
      return {
        content: [{ type: "text", text: `Read failed: ${e.message}` }],
        isError: true,
      };
    }
  }

  return {
    content: [{ type: "text", text: `Unknown tool: ${name}` }],
    isError: true,
  };
});

const transport = new StdioServerTransport();
await server.connect(transport);
