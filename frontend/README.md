# Welcome to your Lovable project

This project was built with [Lovable](https://lovable.dev).

## Build with Lovable

Open your project in the [Lovable editor](https://lovable.dev) and keep building.

- **Ship faster**: describe what you want to build and Lovable handles the code.
- **Stay in sync**: connect the project to GitHub and every change made in Lovable is committed straight to your repository.
- **Full ownership**: this code is yours. Push to your repository and your changes sync back into Lovable, ready for your next prompt.

## Development

Prefer working locally? You need Node.js and npm — [install with nvm](https://github.com/nvm-sh/nvm#installing-and-updating).

```sh
git clone <this-repository-url>
cd <repository-name>
npm i
npm run dev
```

## Bear Docs web panel

This is the Bear Docs web panel: the landing page, signup and login, the dashboard, uploads, document review, the developer guide, API keys and team members.

- **Backend.** Every call goes to the accounts app (`../src/accounts`): `/api/*` with the user's JWT. Set `VITE_API_URL` (see `.env.example`, default `http://localhost:8001`) and start the stack with `docker compose up` from the repository root. The dev server runs on http://localhost:8080, which `ACCOUNTS_APP__CORS_ORIGINS` allows.
- **The bear.** `src/components/bear/Bear.tsx` has five poses (`read`, `scan`, `review`, `upload`, `done`, WebP files in `src/assets/bear/`) and their moments: a sweeping scanner beam, a magnifier gleam, confetti, pages flying into the stack while a file is dragged (`catching`), snoozing when the user is idle (`sleepy` with `useIdle`), and a hop with a quip when poked. `PeekingBear` peeks over the login card. Motion respects `prefers-reduced-motion`.
- **Theme.** Tokens live in `src/styles.css`: the FieldIQ violet taken deeper, gold accents, Fraunces for display type and Figtree for text.
- **Production build.** `NITRO_PRESET=node-server npm run build`, then `node .output/server/index.mjs` (about 50 MB of RAM). `Dockerfile` does this; `npm run build` alone still targets Cloudflare for Lovable.

## Tests

```sh
npm test              # vitest: API client, routing, the bear
npx tsc --noEmit
```

## Built with

- TanStack Start
- TypeScript
- React
- Tailwind CSS
