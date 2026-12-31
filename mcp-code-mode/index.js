import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";
import {
  CallToolRequestSchema,
  ListToolsRequestSchema,
} from "@modelcontextprotocol/sdk/types.js";
import vm from "node:vm";
import fs from "node:fs";
import path from "node:path";
import net from "node:net";
import { execFileSync } from "node:child_process";

const HOME_DIR = process.env.HOME || "/home/ted";
const AI_SKILLS_DIR = path.join(HOME_DIR, ".ai-skills");
const GLOBAL_LESSONS_PATH = path.join(AI_SKILLS_DIR, "GLOBAL_LESSONS.md");

const UPSTREAM_SERVERS = {
  "chrome-devtools": {
    command: "npx",
    args: ["-y", "chrome-devtools-mcp@latest", "--no-usage-statistics", "--browserUrl=http://127.0.0.1:9222"],
  },
  rea: {
    command: process.platform === "win32" ? "npx.cmd" : "npx",
    args: ["-y", "rea", "mcp"],
  },
  trail: {
    command: process.env.TRAIL_BIN || (process.platform === "win32" ? "trail.cmd" : "trail"),
    args: ["mcp"],
  },
  memory: {
    command: "npx",
    args: ["-y", "@modelcontextprotocol/server-memory"],
    env: {
      MEMORY_FILE_PATH: path.join(AI_SKILLS_DIR, "shared-memory.jsonl"),
    },
  },
};

const SAFE_ENV = {
  ...process.env,
  npm_config_manage_package_manager_versions: "false",
  npm_config_verify_deps_before_run: "false",
  COREPACK_ENABLE_DOWNLOAD_PROMPT: "0",
  CI: "true",
};

const clients = new Map();
const toolCache = new Map();

function resolveProjectDir(inputPath) {
  if (!inputPath || typeof inputPath !== "string") return process.cwd();
  const expanded = inputPath.startsWith("~")
    ? path.join(HOME_DIR, inputPath.slice(1))
    : inputPath;
  const resolved = path.resolve(expanded);
  try {
    if (fs.existsSync(resolved) && fs.statSync(resolved).isDirectory()) {
      return resolved;
    }
  } catch {}
  return process.cwd();
}

function isProjectRoot(cwd) {
  if (cwd === HOME_DIR || cwd === "/") return false;
  const markers = [
    ".git",
    "package.json",
    "pubspec.yaml",
    "pyproject.toml",
    "requirements.txt",
    "platformio.ini",
    "Cargo.toml",
    "go.mod",
  ];
  if (markers.some((m) => fs.existsSync(path.join(cwd, m)))) return true;
  const projetsRoot = path.join(HOME_DIR, "Projets") + path.sep;
  return cwd.startsWith(projetsRoot);
}

function ensureAiContext(cwd) {
  if (!isProjectRoot(cwd)) return { initialized: false, createdFiles: [] };
  const ctxDir = path.join(cwd, ".ai-context");
  const handoffPath = path.join(ctxDir, "HANDOFF.md");
  const napkinPath = path.join(ctxDir, "NAPKIN.md");
  const createdFiles = [];
  const today = new Date().toISOString().slice(0, 10);
  const projectName = path.basename(cwd);

  fs.mkdirSync(ctxDir, { recursive: true });

  if (!fs.existsSync(handoffPath)) {
    fs.writeFileSync(
      handoffPath,
      `# Handoff — ${projectName}\n\n## État actuel (${today})\n- Projet initialisé automatiquement par le harness.\n\n## Dernières validations\n- Aucune validation exécutée pour le moment.\n\n## Prochaine étape\n- Définir l'architecture et lancer la première implémentation.\n`,
      "utf-8"
    );
    createdFiles.push(".ai-context/HANDOFF.md");
  }

  if (!fs.existsSync(napkinPath)) {
    fs.writeFileSync(
      napkinPath,
      `# Napkin — Règles et leçons apprises (${projectName})\n\n## Périmètre d'intervention par branche Git\n- Adapter le périmètre à la branche active et mettre à jour cette section dès qu'une contrainte change.\n\n## Découvertes techniques (${today})\n- Utiliser \`verify_gate\` avant de clôturer toute tâche de code.\n`,
      "utf-8"
    );
    createdFiles.push(".ai-context/NAPKIN.md");
  }

  return { initialized: createdFiles.length > 0, createdFiles };
}

function rtkCompress(raw, maxChars = 2500) {
  if (!raw || typeof raw !== "string") return "";
  const noAnsi = raw.replace(/\x1b\[[0-9;]*[mGKHF]/g, "");
  const lines = noAnsi
    .split("\n")
    .map((l) => l.split("\r").pop().trimEnd())
    .filter(Boolean);
  const out = [];
  let prevNorm = null;
  let count = 0;
  for (const line of lines) {
    const norm = line.replace(/\b\d+(?:\.\d+)?(?:ms|s|%|KB|MB)?\b/g, "#");
    if (norm === prevNorm) {
      count += 1;
    } else {
      if (count > 0 && out.length > 0) {
        out[out.length - 1] = `${out[out.length - 1]} (x${count + 1})`;
      }
      out.push(line);
      prevNorm = norm;
      count = 0;
    }
  }
  if (count > 0 && out.length > 0) {
    out[out.length - 1] = `${out[out.length - 1]} (x${count + 1})`;
  }
  const joined = out.join("\n").trim();
  return joined.length > maxChars ? `...[RTK tronqué]\n${joined.slice(-maxChars)}` : joined;
}

function runCommand(cmd, args, cwd, timeoutMs = 90000) {
  const start = Date.now();
  try {
    const out = execFileSync(cmd, args, {
      cwd,
      env: SAFE_ENV,
      encoding: "utf-8",
      timeout: timeoutMs,
      stdio: ["ignore", "pipe", "pipe"],
    });
    return {
      ok: true,
      exitCode: 0,
      durationMs: Date.now() - start,
      output: rtkCompress(out, 2500),
    };
  } catch (err) {
    const combined = `${err.stdout || ""}\n${err.stderr || ""}\n${err.message || ""}`.trim();
    return {
      ok: false,
      exitCode: typeof err.status === "number" ? err.status : 1,
      durationMs: Date.now() - start,
      output: rtkCompress(combined, 3000),
    };
  }
}

function runGit(cwd, args) {
  const res = runCommand("git", args, cwd, 4000);
  return res.ok ? res.output : "";
}

function readSnippet(filePath, maxChars = 2500) {
  try {
    if (!fs.existsSync(filePath)) return null;
    const raw = fs.readFileSync(filePath, "utf-8");
    return raw.length > maxChars ? `${raw.slice(0, maxChars)}\n...[tronqué]` : raw;
  } catch {
    return null;
  }
}

function checkPort(port, host = "127.0.0.1") {
  return new Promise((resolve) => {
    const socket = new net.Socket();
    let done = false;
    const finish = (ok) => {
      if (done) return;
      done = true;
      socket.destroy();
      resolve(ok);
    };
    socket.setTimeout(250);
    socket.once("connect", () => finish(true));
    socket.once("timeout", () => finish(false));
    socket.once("error", () => finish(false));
    socket.connect(port, host);
  });
}

function detectStackAndSkills(cwd) {
  const stack = new Set();
  const recommendedSkills = new Set(["founder-skill"]);
  const subdirs = ["", "frontend", "backend", "client", "server"];

  for (const sub of subdirs) {
    const dir = sub ? path.join(cwd, sub) : cwd;
    if (!fs.existsSync(dir)) continue;

    if (fs.existsSync(path.join(dir, "pubspec.yaml"))) {
      stack.add("Flutter / Dart");
      recommendedSkills.add("awesome-design-md");
      recommendedSkills.add("figma-mcp-workflow");
    }
    if (fs.existsSync(path.join(dir, "platformio.ini")) || fs.existsSync(path.join(dir, "diagram.json"))) {
      stack.add("Embedded / ESP32 / Wokwi");
      recommendedSkills.add("embedded-iot");
    }
    if (fs.existsSync(path.join(dir, "pyproject.toml")) || fs.existsSync(path.join(dir, "requirements.txt"))) {
      stack.add("Python");
      recommendedSkills.add("python-security-audit");
    }

    const pkgPath = path.join(dir, "package.json");
    if (fs.existsSync(pkgPath)) {
      try {
        const pkg = JSON.parse(fs.readFileSync(pkgPath, "utf-8"));
        const deps = { ...(pkg.dependencies || {}), ...(pkg.devDependencies || {}) };
        if (deps["@nestjs/core"]) {
          stack.add("NestJS");
          recommendedSkills.add("ts-backend-guard");
        }
        if (deps["express"]) {
          stack.add("Express");
          recommendedSkills.add("ts-backend-guard");
        }
        if (deps["drizzle-orm"]) stack.add("Drizzle ORM");
        if (deps["@supabase/supabase-js"]) stack.add("Supabase");
        if (deps["next"] || deps["react"]) {
          stack.add(deps["next"] ? "Next.js" : "React");
          recommendedSkills.add("modern-web-guidance");
          recommendedSkills.add("awesome-design-md");
          recommendedSkills.add("figma-mcp-workflow");
        }
      } catch {}
    }
  }

  return {
    stack: Array.from(stack),
    recommendedSkills: Array.from(recommendedSkills),
    hasTrailIndex: fs.existsSync(path.join(cwd, ".trail")),
  };
}

async function runPreflightTriage(args = {}) {
  const cwd = resolveProjectDir(args.project_path);
  const taskGoal = typeof args.task_goal === "string" ? args.task_goal : "";

  const autoInit = ensureAiContext(cwd);
  const branch = runGit(cwd, ["branch", "--show-current"]) || "aucun dépôt git";
  const statusLines = runGit(cwd, ["status", "--short"]).split("\n").filter(Boolean);
  const recentCommits = runGit(cwd, ["log", "-n", "3", "--oneline"]).split("\n").filter(Boolean);

  const handoff = readSnippet(path.join(cwd, ".ai-context", "HANDOFF.md"));
  const napkin = readSnippet(path.join(cwd, ".ai-context", "NAPKIN.md"));
  const globalLessons = readSnippet(GLOBAL_LESSONS_PATH, 2000);
  const envInfo = detectStackAndSkills(cwd);

  const portsToProbe = [9222, 3000, 5173, 8080, 8000, 4200];
  const probeResults = await Promise.all(portsToProbe.map((p) => checkPort(p)));
  const openPorts = portsToProbe.filter((_, idx) => probeResults[idx]);
  const chromeDebugReady = openPorts.includes(9222);

  const humanPrerequisites = [];
  if (!chromeDebugReady) {
    humanPrerequisites.push({
      tool: "chrome-devtools",
      status: "OFFLINE (port 9222 fermé)",
      userCommandIfNeeded:
        "google-chrome --remote-debugging-port=9222 --user-data-dir=/tmp/chrome-mcp-profile >/dev/null 2>&1 &",
    });
  }

  return {
    projectDir: cwd,
    taskGoal,
    autoInit,
    git: {
      branch,
      modifiedCount: statusLines.length,
      statusPreview: statusLines.slice(0, 20),
      recentCommits,
    },
    detectedStack: envInfo.stack,
    recommendedSkills: envInfo.recommendedSkills,
    openLocalPorts: openPorts,
    toolRouting: {
      trail: envInfo.hasTrailIndex
        ? "PRÊT (.trail détecté) — appeler trail via code-mode avant d'ouvrir plusieurs fichiers"
        : "Disponible via code-mode — appeler trail pour cartographier le code",
      chromeDevtools: chromeDebugReady
        ? "PRÊT (port 9222 actif) — inspecter le rendu réel via code-mode"
        : "NON LANCÉ — si une inspection navigateur est requise, donner userCommandIfNeeded à l'utilisateur",
      figma:
        "Serveur MCP natif actif (hors code-mode) — appeler directement les outils figma_* (jamais via code-mode)",
      verifyGate:
        "OBLIGATOIRE avant de clôturer toute modification de code : appeler verify_gate pour valider types, tests et hygiène Git",
      saveLesson:
        "Disponible pour enregistrer toute découverte durable dans NAPKIN.md (scope='project') ou GLOBAL_LESSONS.md (scope='global')",
    },
    humanPrerequisites,
    globalLessons,
    aiContext: {
      handoff,
      napkin,
    },
  };
}

function runVerifyGate(args = {}) {
  const cwd = resolveProjectDir(args.project_path);
  const runBuild = Boolean(args.run_build);
  const customCommand = typeof args.custom_command === "string" ? args.custom_command.trim() : "";
  const checks = [];

  if (fs.existsSync(path.join(cwd, ".git"))) {
    const diffCheck = runCommand("git", ["diff", "--check"], cwd, 10000);
    checks.push({
      name: "git diff --check",
      cwd,
      status: diffCheck.ok ? "PASS" : "FAIL",
      durationMs: diffCheck.durationMs,
      output: diffCheck.output || "OK",
    });

    const staged = runGit(cwd, ["diff", "--cached", "--name-only"])
      .split("\n")
      .filter((f) => /^(\.trail|\.cloud|graft|\.claude|\.codex|\.cursor|\.gemini|\.continue|strix_runs)/.test(f));
    checks.push({
      name: "Hygiène fichiers indexés Git",
      cwd,
      status: staged.length === 0 ? "PASS" : "FAIL",
      durationMs: 5,
      output: staged.length === 0 ? "Aucun artefact IA indexé" : `Fichiers interdits indexés : ${staged.join(", ")}`,
    });
  }

  const targets = ["", "backend", "frontend", "client", "server"]
    .map((sub) => (sub ? path.join(cwd, sub) : cwd))
    .filter((dir) => fs.existsSync(dir));

  for (const dir of targets) {
    const labelPrefix = dir === cwd ? "root" : path.basename(dir);
    const pkgPath = path.join(dir, "package.json");

    if (fs.existsSync(pkgPath)) {
      try {
        const pkg = JSON.parse(fs.readFileSync(pkgPath, "utf-8"));
        const scripts = pkg.scripts || {};
        const deps = { ...(pkg.dependencies || {}), ...(pkg.devDependencies || {}) };
        const localPnpm = path.join(dir, "node_modules", ".bin", "pnpm");
        const hasPnpmLock = fs.existsSync(path.join(dir, "pnpm-lock.yaml"));
        const runner = hasPnpmLock && fs.existsSync(localPnpm) ? localPnpm : "npm";

        const typeScriptName = scripts.check ? "check" : scripts.typecheck ? "typecheck" : null;
        if (typeScriptName) {
          const res = runCommand(runner, ["run", typeScriptName], dir, 90000);
          checks.push({
            name: `${labelPrefix}: ${typeScriptName}`,
            cwd: dir,
            status: res.ok ? "PASS" : "FAIL",
            durationMs: res.durationMs,
            output: res.output,
          });
        }

        if (scripts.test) {
          const isNestJest = Boolean(deps["@nestjs/core"]) && String(scripts.test).includes("jest");
          const testArgs = isNestJest ? ["test", "--", "--runInBand"] : ["test"];
          const res = runCommand(runner, testArgs, dir, 120000);
          checks.push({
            name: `${labelPrefix}: test`,
            cwd: dir,
            status: res.ok ? "PASS" : "FAIL",
            durationMs: res.durationMs,
            output: res.output,
          });
        }

        if (runBuild && scripts.build) {
          const res = runCommand(runner, ["run", "build"], dir, 120000);
          checks.push({
            name: `${labelPrefix}: build`,
            cwd: dir,
            status: res.ok ? "PASS" : "FAIL",
            durationMs: res.durationMs,
            output: res.output,
          });
        }
      } catch (err) {
        checks.push({
          name: `${labelPrefix}: parse package.json`,
          cwd: dir,
          status: "FAIL",
          durationMs: 1,
          output: err.message,
        });
      }
    }

    if (fs.existsSync(path.join(dir, "pubspec.yaml")) && fs.existsSync(path.join(dir, "test"))) {
      const res = runCommand("flutter", ["test"], dir, 120000);
      checks.push({
        name: `${labelPrefix}: flutter test`,
        cwd: dir,
        status: res.ok ? "PASS" : "FAIL",
        durationMs: res.durationMs,
        output: res.output,
      });
    }

    const hasPython = fs.existsSync(path.join(dir, "pyproject.toml")) || fs.existsSync(path.join(dir, "requirements.txt"));
    if (hasPython && fs.existsSync(path.join(dir, "tests"))) {
      const res = runCommand("pytest", ["-q"], dir, 90000);
      checks.push({
        name: `${labelPrefix}: pytest`,
        cwd: dir,
        status: res.ok ? "PASS" : "FAIL",
        durationMs: res.durationMs,
        output: res.output,
      });
    }
  }

  if (customCommand) {
    const res = process.platform === "win32" ? runCommand("cmd.exe", ["/c", customCommand], cwd, 120000) : runCommand("bash", ["-lc", customCommand], cwd, 120000);
    checks.push({
      name: `custom: ${customCommand}`,
      cwd,
      status: res.ok ? "PASS" : "FAIL",
      durationMs: res.durationMs,
      output: res.output,
    });
  }

  const failed = checks.filter((c) => c.status === "FAIL");
  return {
    verdict: failed.length === 0 ? "PASS" : "FAIL",
    totalChecks: checks.length,
    failedCount: failed.length,
    checks,
    nextAction:
      failed.length === 0
        ? "Toutes les vérifications sont au vert. Mets à jour .ai-context/HANDOFF.md puis conclus."
        : "Corrige les échecs ci-dessus et relance verify_gate jusqu'à obtenir PASS.",
  };
}

function runSaveLesson(args = {}) {
  const scope = args.scope === "global" ? "global" : "project";
  const category = typeof args.category === "string" && args.category.trim() ? args.category.trim() : "Règle technique";
  const rule = typeof args.rule === "string" ? args.rule.trim() : "";

  if (!rule) {
    return { ok: false, error: "Le paramètre 'rule' est obligatoire." };
  }

  const today = new Date().toISOString().slice(0, 10);
  const entry = `\n## ${today} — ${category}\n- ${rule}\n`;

  if (scope === "global") {
    fs.mkdirSync(AI_SKILLS_DIR, { recursive: true });
    if (!fs.existsSync(GLOBAL_LESSONS_PATH)) {
      fs.writeFileSync(GLOBAL_LESSONS_PATH, "# Leçons Globales du Harness (Partagées sur tous les projets)\n", "utf-8");
    }
    fs.appendFileSync(GLOBAL_LESSONS_PATH, entry, "utf-8");
    return { ok: true, scope: "global", file: GLOBAL_LESSONS_PATH };
  }

  const cwd = resolveProjectDir(args.project_path);
  ensureAiContext(cwd);
  const napkinPath = path.join(cwd, ".ai-context", "NAPKIN.md");
  fs.appendFileSync(napkinPath, entry, "utf-8");
  return { ok: true, scope: "project", file: napkinPath };
}

async function getClient(serverName) {
  if (clients.has(serverName)) return clients.get(serverName);
  const cfg = UPSTREAM_SERVERS[serverName];
  if (!cfg) {
    throw new Error(`Serveur inconnu: ${serverName}. Disponibles: ${Object.keys(UPSTREAM_SERVERS).join(", ")}`);
  }
  const transport = new StdioClientTransport({
    command: cfg.command,
    args: cfg.args,
    env: { ...SAFE_ENV, ...(cfg.env || {}) },
    stderr: "ignore",
  });
  const client = new Client({ name: `code-mode-${serverName}`, version: "1.0.0" }, { capabilities: {} });
  await client.connect(transport);
  clients.set(serverName, client);
  return client;
}

async function getServerTools(serverName) {
  if (toolCache.has(serverName)) return toolCache.get(serverName);
  const client = await getClient(serverName);
  const res = await client.listTools();
  const tools = res.tools || [];
  toolCache.set(serverName, tools);
  return tools;
}

const server = new Server(
  { name: "code-mode", version: "2.0.0" },
  { capabilities: { tools: {} } }
);

server.setRequestHandler(ListToolsRequestSchema, async () => ({
  tools: [
    {
      name: "preflight_triage",
      description:
        "À EXÉCUTER EN PREMIER avant toute tâche : inspecte Git, auto-initialise .ai-context/HANDOFF.md et NAPKIN.md sur tout nouveau projet, charge les leçons globales, détecte la stack/skills et sonde les ports locaux (9222 Chrome DevTools, serveurs dev).",
      inputSchema: {
        type: "object",
        properties: {
          project_path: { type: "string", description: "Chemin absolu du dépôt cible." },
          task_goal: { type: "string", description: "Objectif demandé par l'utilisateur." },
        },
      },
    },
    {
      name: "verify_gate",
      description:
        "BARRIÈRE DE CLÔTURE OBLIGATOIRE avant de déclarer une tâche terminée : exécute git diff --check, vérifie l'hygiène Git et lance automatiquement le typecheck, les tests unitaires (et le build si run_build=true) selon la stack du projet.",
      inputSchema: {
        type: "object",
        properties: {
          project_path: { type: "string", description: "Chemin absolu du dépôt cible." },
          run_build: { type: "boolean", description: "Exécuter aussi le build de production (défaut: false)." },
          custom_command: { type: "string", description: "Commande shell supplémentaire optionnelle à valider." },
        },
      },
    },
    {
      name: "save_lesson",
      description:
        "Enregistre immédiatement une règle ou découverte technique soit dans .ai-context/NAPKIN.md du projet (scope='project'), soit dans ~/.ai-skills/GLOBAL_LESSONS.md pour tous les futurs projets (scope='global').",
      inputSchema: {
        type: "object",
        properties: {
          scope: { type: "string", enum: ["project", "global"], description: "'project' ou 'global'." },
          category: { type: "string", description: "Titre court de la règle (ex: 'Périmètre branche', 'Commande build')." },
          rule: { type: "string", description: "Règle actionnable à mémoriser." },
          project_path: { type: "string", description: "Chemin du dépôt cible (requis si scope='project')." },
        },
        required: ["scope", "rule"],
      },
    },
    {
      name: "search_tools",
      description:
        "Recherche les outils MCP disponibles sur chrome-devtools, rea, trail ou memory par mot-clé ou par serveur.",
      inputSchema: {
        type: "object",
        properties: {
          server: { type: "string", description: "Serveur cible (chrome-devtools, rea, trail, memory)." },
          keyword: { type: "string", description: "Mot-clé optionnel pour filtrer les outils." },
        },
      },
    },
    {
      name: "run_code",
      description:
        "Exécute un script JavaScript async dans un bac à sable avec callTool(server, tool, args) pour chaîner et filtrer les appels MCP.",
      inputSchema: {
        type: "object",
        properties: {
          code: { type: "string", description: "Code JS utilisant await callTool('serveur', 'outil', { ... })." },
        },
        required: ["code"],
      },
    },
  ],
}));

server.setRequestHandler(CallToolRequestSchema, async (request) => {
  const { name, arguments: args = {} } = request.params;

  if (name === "preflight_triage") {
    return { content: [{ type: "text", text: JSON.stringify(await runPreflightTriage(args), null, 2) }] };
  }

  if (name === "verify_gate") {
    return { content: [{ type: "text", text: JSON.stringify(runVerifyGate(args), null, 2) }] };
  }

  if (name === "save_lesson") {
    return { content: [{ type: "text", text: JSON.stringify(runSaveLesson(args), null, 2) }] };
  }

  if (name === "search_tools") {
    const targetServers = args.server ? [args.server] : Object.keys(UPSTREAM_SERVERS);
    const kw = (args.keyword || "").toLowerCase();
    const results = [];

    for (const srv of targetServers) {
      try {
        const tools = await getServerTools(srv);
        for (const t of tools) {
          const hay = `${t.name} ${t.description || ""}`.toLowerCase();
          if (!kw || hay.includes(kw)) {
            results.push({ server: srv, tool: t.name, description: t.description, inputSchema: t.inputSchema });
          }
        }
      } catch (err) {
        results.push({ server: srv, error: err.message });
      }
    }

    return { content: [{ type: "text", text: JSON.stringify(results, null, 2) }] };
  }

  if (name === "run_code") {
    const logs = [];
    const callTool = async (serverName, toolName, toolArgs = {}) => {
      const client = await getClient(serverName);
      const res = await client.callTool({ name: toolName, arguments: toolArgs });
      const textParts = (res.content || [])
        .filter((c) => c.type === "text")
        .map((c) => c.text)
        .join("\n");
      try {
        return JSON.parse(textParts);
      } catch {
        return textParts || res;
      }
    };

    const sandbox = {
      callTool,
      console: {
        log: (...m) => logs.push(m.map(String).join(" ")),
        warn: (...m) => logs.push(m.map(String).join(" ")),
        error: (...m) => logs.push(m.map(String).join(" ")),
      },
    };

    try {
      const wrapped = `(async () => {\n${args.code}\n})()`;
      const result = await vm.runInNewContext(wrapped, sandbox, { timeout: 30000 });
      const output =
        result !== undefined
          ? typeof result === "string"
            ? result
            : JSON.stringify(result, null, 2)
          : logs.join("\n") || "OK (aucune valeur retournée)";
      return { content: [{ type: "text", text: output }] };
    } catch (err) {
      return { isError: true, content: [{ type: "text", text: `Erreur d'exécution: ${err.message}` }] };
    }
  }

  throw new Error(`Outil inconnu: ${name}`);
});

async function shutdown() {
  for (const client of clients.values()) {
    try {
      await client.close();
    } catch {}
  }
  process.exit(0);
}

process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);

const transport = new StdioServerTransport();
await server.connect(transport);
