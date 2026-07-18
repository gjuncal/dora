# Configuring the installed app

The installed app has no Settings-screen editor for API keys or model choice yet
(tracked as a future WP). Configuration is by file, same as in development:

1. Find the installed root -- the folder that contains an `agent/` subfolder
   next to the app (typically `%LOCALAPPDATA%\Programs\Dora\`).
2. Create a `.env.local` file directly in that root (NOT inside `agent/`).
3. Add cloud API keys and/or model overrides as `KEY=VALUE` lines, for example:

   OPENAI_API_KEY=sk-...
   OLLAMA_MODEL=hf.co/your-org/your-model-GGUF:Q6_K

`.env.local` always wins over `agent/env.defaults` (the bundled template with safe
local-model defaults) -- the defaults only fill in whatever `.env.local` and the
system environment leave unset.

Never commit or share `.env.local` -- it holds secrets.
