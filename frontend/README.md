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

## Backend

The app talks to the extraction API in this repository (`../src`). Set `VITE_API_URL` (see `.env.example`, default `http://localhost:8000`) and start the backend with `docker compose up` from the repository root. The dev server runs on http://localhost:8080, which the backend's `APP__CORS_ORIGINS` allows.

## Built with

- TanStack Start
- TypeScript
- React
- Tailwind CSS
